"""인천공항 여객 정기운항편 수집 → data/raw/icn.json

화면(ap_ko/870·873 subview.do)이 내부적으로 호출하는 JSON 엔드포인트를 그대로 쓴다.
브라우저 자동화 불필요. 사용: python3 scripts/fetch_icn.py
dep/arr 항목: '편명|HHMM|공항|터미널|요일비트(월~일)|YYMMDD-YYMMDD'
"""
import json, os, ssl, urllib.parse, urllib.request
from datetime import date
from pathlib import Path

# python.org 설치본은 CA 묶음이 없을 수 있어 macOS 시스템 묶음으로 대체(검증은 유지)
CTX = ssl.create_default_context(cafile='/etc/ssl/cert.pem' if os.path.exists('/etc/ssl/cert.pem') else None)

SRC = {  # 종류: (엔드포인트, 페이지 layout 값)
    'dep': ('https://www.airport.kr/depReg/ap_ko/getPasRegSchList.do', '61705f6b6f40403837304040666e637431'),
    'arr': ('https://www.airport.kr/arrReg/ap_ko/getPasRegSchList.do', '61705f6b6f40403837334040666e637431'),
}
DAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
OUT = Path(os.environ.get('FT_RAW') or Path(__file__).resolve().parent.parent / 'data' / 'raw') / 'icn.json'


def fetch(url, layout):
    body = urllib.parse.urlencode({'layout': layout, 'airportCode': 'ALL'}).encode()
    req = urllib.request.Request(url, data=body, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=120, context=CTX) as r:
        return json.load(r)['scheduleList']


def main():
    res = {'fetched': date.today().isoformat(), 'dep': [], 'arr': [], 'names': {}, 'airlines': {}}
    for k, (url, layout) in SRC.items():
        L = fetch(url, layout)
        for x in L:
            fn = x['fnumber'].strip()
            if fn[:2] != x['alnTwoCd']:  # 운항사 판정에 비교할 상대가 필요해 전 항공사를 남긴다
                continue
            s, e = (p.replace('.', '')[2:] for p in x['gigan'].split('~'))
            dy = ''.join('1' if x[d] == 'Y' else '0' for d in DAYS)
            res[k].append('|'.join([fn, x['stime'].replace(':', ''), x['p1Code'], x['terminal'] or '', dy, f'{s}-{e}']))
            res['names'][x['p1Code']] = x['airportKname']
            res['airlines'][x['alnTwoCd']] = x['airlineNameKo']
        print(f'{k}: {len(L)} total, {len(res[k])} kept')
    res['dep'].sort(); res['arr'].sort()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=0))
    print(f'saved {OUT}')


if __name__ == '__main__':
    main()
