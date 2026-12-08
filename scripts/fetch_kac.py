"""한국공항공사(KAC) 운항 스케줄 수집 → data/raw/kac.json

사용: python3 scripts/fetch_kac.py   (저장소 루트에서)
표준 라이브러리만 사용. 인증 불필요.
"""
import json, os, ssl, sys, time, urllib.parse, urllib.request
from datetime import date
from pathlib import Path

# python.org 설치본은 CA 묶음이 없을 수 있어 macOS 시스템 묶음으로 대체(검증은 유지)
CTX = ssl.create_default_context(cafile='/etc/ssl/cert.pem' if os.path.exists('/etc/ssl/cert.pem') else None)

BASE = 'https://www.airport.co.kr/gimhae/ajaxf/frFlightSchSvc/'
DOM_AIRPORTS = ['GMP', 'PUS', 'CJU', 'TAE', 'CJJ', 'KWJ', 'MWX', 'YNY', 'USN', 'RSU', 'KPO', 'WJU', 'KUV', 'HIN']
INT_AIRPORTS = ['GMP', 'PUS', 'CJU', 'CJJ', 'TAE', 'MWX', 'YNY']
# 주력 5개사 + 대한항공 협정사(scripts/build.py PARTNERS와 같게 유지)
KEEP = set('KE LJ OZ BX RS'.split()) | set((
    'KE LJ AM NH SU AI NX A3 NZ SB AS AV UX TN AF AC AR AA OZ PX BA PG CX CI DE MU CM DL BR LY EY EK AY F'
    'J GA GF HA AZ IB JL KQ KU KL LO LA LR ME MH OM KM OA PR QF QR BI RJ SK SV SQ UL TG TK RO TA TP UA VS VN VA WS MF').split())
OUT = Path(os.environ.get('FT_RAW') or Path(__file__).resolve().parent.parent / 'data' / 'raw') / 'kac.json'


def post(endpoint, airport, io):
    body = urllib.parse.urlencode({'pSelType': '', 'pAirport': airport, 'pAirline': '',
                                   'pIotype': io, 'pAgent': '', 'pFightNum': ''}).encode()
    req = urllib.request.Request(BASE + endpoint, data=body, headers={'User-Agent': 'Mozilla/5.0'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                d = json.load(r)['data']
            return d.get('outList' if io == 'OUT' else 'inList') or []
        except Exception as e:  # 간헐 오류 재시도
            if attempt == 2:
                raise
            print(f'  retry {endpoint} {airport} {io}: {e}', file=sys.stderr)
            time.sleep(3)


def main():
    kac, pus_out, pus_in = [], [], []
    for ap in DOM_AIRPORTS:  # 국내선은 각 공항 OUT만 모으면 전 구간이 한 번씩 잡힌다
        L = post('getFilghtSchDomestic.do', ap, 'OUT')
        kac += [dict(x, _t='D', _ap=ap, _io='OUT') for x in L if x['AGENT_CD'] in KEEP]
        print(f'D {ap} OUT {len(L)}')
    for ap in INT_AIRPORTS:
        for io in ('OUT', 'IN'):
            L = post('getFilghtSchInternational.do', ap, io)
            kac += [dict(x, _t='I', _ap=ap, _io=io) for x in L if x['AGENT_CD'] in KEEP]
            if ap == 'PUS':  # 김해 국제선은 협정사 필터용으로 전 항공사 보관
                (pus_out if io == 'OUT' else pus_in).extend(L)
            print(f'I {ap} {io} {len(L)}')
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({'fetched': date.today().isoformat(), 'kac': kac,
                               'pusOut': pus_out, 'pusIn': pus_in}, ensure_ascii=False, indent=0))
    print(f'saved {OUT} kac={len(kac)} pusOut={len(pus_out)} pusIn={len(pus_in)}')


if __name__ == '__main__':
    main()
