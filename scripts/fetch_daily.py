"""공항별 날짜별 운항 현황(인천은 오늘~6일 뒤, 나머지 공항은 7일 뒤까지) 수집 → data/raw/daily.json

정기 스케줄 목록에는 증편·편명 변경이 빠지고, 어떤 편은 공동운항 편명만 올라온다. 이 현황은 실제로 뜨는 편과
운항사(Master)/공동운항(Slave) 구분을 담고 있어 build.py와 daily.py가 정기 스케줄을 바로잡는 데 쓴다.
사용: python3 scripts/fetch_daily.py
ops: [날짜, 편명, 출발, 도착, 'dt'|'at', 시각, 터미널, 결항 여부], seen: 자료가 있는 [날짜, 공항, 'dt'|'at'],
slaves: {'편명|출발|도착': 운항사 편명}
"""
import json, os, ssl, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

CTX = ssl.create_default_context(cafile='/etc/ssl/cert.pem' if os.path.exists('/etc/ssl/cert.pem') else None)
ICN = {'dt': ('https://www.airport.kr/dep/ap_ko/getDepPasSchList.do', '61705f6b6f40403836394040666e637431'),
       'at': ('https://www.airport.kr/arr/ap_ko/getArrPasSchList.do', '61705f6b6f40403837324040666e637432')}
KAC = 'https://www.airport.co.kr/gimhae/ajaxf/frPryInfoSvc/getPryInfoList.do'
KAC_AIRPORTS = 'GMP PUS CJU TAE CJJ KWJ MWX YNY USN RSU KPO WJU KUV HIN'.split()
DAYS = 7
OUT = Path(os.environ.get('FT_RAW') or Path(__file__).resolve().parent.parent / 'data' / 'raw') / 'daily.json'


def post(url, form):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode(), headers={'User-Agent': 'Mozilla/5.0'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                return json.load(r)
        except Exception:  # 간헐 오류 재시도
            if attempt == 2:
                raise
            time.sleep(3)


def hm(s):
    s = (s or '').replace(':', '')
    return f'{s[:2]}:{s[2:4]}'


def icn(day, side):
    url, layout = ICN[side]
    ds, ops, slaves = f'{day:%Y%m%d}', [], {}
    L = post(url, dict(layout=layout, siteId='ap_ko', langSe='ko', daySel=ds, curDate=ds, fromTime='0000', toTime='2359',
                       startTime='0000', endTime='2359', termId='', airport='', airline='', airplane=''))['scheduleList']
    for x in L:
        fn, ap = x['fnumber'].strip(), x['p1code']
        o, d = ('ICN', ap) if side == 'dt' else (ap, 'ICN')
        if x.get('codeshare') == 'Slave':
            slaves[f'{fn}|{o}|{d}'] = x['masterflight'].strip()
        else:
            ops.append([ds, fn, o, d, side, hm(x['stime']), x.get('terminal') or '', '결항' in (x.get('stattxt') or '')])
    return 'ICN', ds, side, ops, slaves


def kac(day, ap, side):
    ds, ops = f'{day:%Y%m%d}', []
    L = post(KAC, dict(pText='', pInoutGbn='O' if side == 'dt' else 'I', pAirport=ap, pGbn='', pActDate=day.isoformat(),
                       pSthourMin='00:00', pEnhourMin='23:59', pCity='', pAirline='', pAirlinenum='', langCd='ko'))['data']['list'] or []
    for x in L:
        if x['CDSR_YN'] == 'Y' and x['CDSR_MST_FL_NM'] != x['AIR_FLN']:
            continue
        o, d = (ap, x['CITY']) if side == 'dt' else (x['CITY'], ap)
        ops.append([ds, x['AIR_FLN'].strip(), o, d, side, hm(x['STD']), '', '결항' in (x['RMK_KOR'] or '')])
    return ap, ds, side, ops, {}


def main():
    today = date.today()
    days = [today + timedelta(n) for n in range(DAYS)]
    with ThreadPoolExecutor(4) as ex:
        jobs = [ex.submit(icn, d, s) for d in days for s in ('dt', 'at')]
        jobs += [ex.submit(kac, d, a, s) for d in days + [today + timedelta(DAYS)] for a in KAC_AIRPORTS for s in ('dt', 'at')]
        res = [j.result() for j in jobs]
    ops, seen, slaves = [], [], {}
    for ap, ds, side, o, s in res:
        ops += o
        slaves.update(s)
        if o:
            seen.append([ds, ap, side])
    if sum(ap == 'ICN' for _, ap, _ in seen) < 2 * DAYS:
        raise SystemExit('인천공항 날짜별 현황이 비어 있음')
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({'fetched': today.isoformat(), 'ops': ops, 'seen': seen, 'slaves': slaves}, ensure_ascii=False))
    print(f'saved {OUT} ops={len(ops)} slaves={len(slaves)}')


if __name__ == '__main__':
    main()
