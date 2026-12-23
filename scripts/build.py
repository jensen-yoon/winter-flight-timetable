"""data/raw/{kac,icn}.json + data/airports.json → site/schedule.json

사용: python3 scripts/build.py   (저장소 루트에서)
"""
import json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = Path(os.environ.get('FT_RAW') or ROOT / 'data' / 'raw')
OUT = Path(os.environ.get('FT_OUT') or ROOT / 'site' / 'schedule.json')

MAIN = ['KE', 'LJ', 'OZ', 'BX', 'RS']
PARTNERS = ('KE LJ AM NH SU AI NX A3 NZ SB AS AV UX TN AF AC AR AA OZ PX BA PG CX CI DE MU CM DL BR LY EY EK AY FJ GA '
            'GF HA AZ IB JL KQ KU KL LO LA LR ME MH OM KM OA PR QF QR BI RJ SK SV SQ UL TG TK RO TA TP UA VS VN VA WS MF').split()
AIRLINE = {'KE': '대한항공', 'LJ': '진에어', 'OZ': '아시아나항공', 'BX': '에어부산', 'RS': '에어서울', 'BR': '에바항공',
           'CI': '중화항공', 'MH': '말레이시아항공', 'MU': '중국동방항공', 'PR': '필리핀항공', 'SQ': '싱가포르항공', 'VN': '베트남항공'}
FIELDS = ['t', 'al', 'fn', 'o', 'd', 'dt', 'at', 'dy', 's', 'e', 'term', 'ck']
DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']


# 협정 항공사가 본국으로 삼는 공항(한국 노선의 상대 공항). 운항사 판정에 쓴다
_US = 'ATL BOS DFW DTW HNL IAD JFK LAS LAX MSP ORD SEA SFO SLC EWR MIA GUM IAH PDX'
HOME = {a: set(v.split()) for a, v in {
    'AA': _US, 'DL': _US, 'UA': _US, 'AS': _US, 'HA': _US, 'AC': 'YVR YYZ YUL YYC', 'WS': 'YYC YVR YYZ', 'AM': 'MEX MTY',
    'AF': 'CDG', 'KL': 'AMS', 'AY': 'HEL', 'LO': 'WAW WRO BUD', 'SK': 'CPH ARN OSL', 'VS': 'LHR', 'BA': 'LHR', 'TK': 'IST',
    'IB': 'MAD', 'UX': 'MAD', 'AZ': 'FCO MXP', 'TP': 'LIS', 'EK': 'DXB', 'EY': 'AUH', 'QR': 'DOH', 'SV': 'RUH JED',
    'AI': 'DEL BOM', 'UL': 'CMB', 'OM': 'UBN', 'SQ': 'SIN', 'MH': 'KUL BKI', 'GA': 'CGK DPS', 'BI': 'BWN', 'TG': 'BKK HKT CNX',
    'PR': 'MNL CEB CRK KLO TAG', 'VN': 'HAN SGN DAD CXR PQC', 'CX': 'HKG', 'NX': 'MFM', 'CI': 'TPE TSA KHH RMQ',
    'BR': 'TPE TSA KHH RMQ', 'QF': 'SYD BNE MEL', 'VA': 'SYD BNE MEL', 'NZ': 'AKL', 'TN': 'PPT', 'FJ': 'NAN',
    'KQ': 'NBO', 'LY': 'TLV', 'RJ': 'AMM'}.items()}


def home_of(al, ap):
    region = {'MU': '중국', 'MF': '중국', 'JL': '일본', 'NH': '일본'}.get(al)
    return {c for c, v in ap.items() if v[1] == region} if region else HOME.get(al, set())


def judge_partners(rows, ap):
    """인천 협정사 편을 운항사 편('op'), 확인 필요('ck'), 공동운항('cs')으로 나눈다. rows에는 전 항공사가 들어 있어야 한다.

    같은 구간·같은 시각에 요일·기간이 겹치는 다른 항공사 편이 있으면 경쟁으로 본다. 상대가 주력 5개사 운항편이거나
    편명 숫자가 더 작으면 진 것으로 친다. 진 편은 공동운항이다. 단 본국 공항 노선이고 번호가 3000 미만이며
    겹치지 않는 행이 있거나 왕복 짝(번호 ±1)에 겹치지 않는 행이 있으면, 우연히 시각이 같은 실제 운항편으로 본다.
    """
    num = lambda fn: int(''.join(c for c in fn[2:] if c.isdigit()) or 0)
    overlap = lambda a, b: a['s'] <= b['e'] and b['s'] <= a['e'] and any(x == y == '1' for x, y in zip(a['dy'], b['dy']))
    slot = {}
    for r in rows:
        for k in ('dt', 'at'):
            if r[k]:
                slot.setdefault((r['o'], r['d'], k, r[k]), []).append(r)
    target = lambda r: r['al'] in PARTNERS and r['al'] not in MAIN and 'ICN' in (r['o'], r['d'])
    info = {}
    for r in rows:
        if not target(r):
            continue
        rival = [m for k in ('dt', 'at') if r[k] for m in slot[(r['o'], r['d'], k, r[k])]
                 if m['al'] != r['al'] and overlap(r, m)
                 and not (r['al'] == 'MU' and m['fn'].startswith('FM3'))]  # FM3xxx는 중국동방 편에 붙는 자회사 편명
        lost = any((m['al'] in MAIN and (m.get('kdom') or operated(m['fn']))) or
                   (m['al'] not in MAIN and num(m['fn']) < num(r['fn'])) for m in rival)
        i = info.setdefault((r['fn'], r['o'], r['d']), {'lost': 0, 'clean': 0, 'alone': 0})
        i['lost' if lost else 'clean'] += 1
        i['alone'] += not rival
    out = {}
    for (fn, o, d), i in info.items():
        al, n, other = fn[:2], num(fn), d if o == 'ICN' else o
        home = other in home_of(al, ap)
        pair = any(info.get((f'{al}{n + k:03d}', d, o), {}).get('clean') for k in (-1, 1))
        if not home:
            out[fn, o, d] = 'ck' if not i['lost'] and i['alone'] else 'cs'
        elif i['lost']:
            own = n < 3000 or (al == 'MU' and 5000 <= n < 6000)
            out[fn, o, d] = 'op' if own and (i['clean'] or pair) else 'cs'
        else:  # 이긴 편: 5000번 이상은 대개 공동운항 번호라 확인 필요(중국동방은 5000번대도 운항 번호)
            out[fn, o, d] = 'ck' if n >= 5000 and al != 'MU' else 'op'
    return out


def operated(fn):
    """국제선에서 실제 운항사 편명만 True. 공동운항(마케팅) 편명은 False."""
    al, n = fn[:2], fn[2:]
    if not n.isdigit():
        return True
    n = int(n)
    if al == 'KE':
        return not 5000 <= n <= 7999
    if al == 'OZ':
        return n < 6000 and n not in (7251, 7473)
    return True


def restore_masters(rows, slaves):
    """인천 정기 스케줄에 공동운항 편명만 있고 운항사 편명이 없는 편(KE005 대신 DL7831 등)을 운항사 편명으로 바꾼다."""
    have, by = {(r['fn'], r['o'], r['d']) for r in rows}, {}
    for r in rows:
        k = (r['fn'], r['o'], r['d'])
        m = slaves.get('|'.join(k))
        if m and m[:2] in PARTNERS + MAIN and (m, r['o'], r['d']) not in have:
            by.setdefault((m, r['o'], r['d']), {}).setdefault(k, []).append(r)
    for (m, _, _), cands in by.items():
        for r in max(cands.values(), key=len):  # 공동운항이 여럿이면 하나만 옮긴다. 나머지는 아래 판정에서 빠진다
            r['fn'], r['al'] = m, m[:2]
    return sorted(by)


def hm(s):
    s = s.replace(':', '').strip()
    return f'{s[:2]}:{s[2:4]}' if s else ''


def kac_rows(raw, cutoff):
    for x in raw:
        if x['_t'] == 'D':
            p = 'DOMESTIC_'
            r = dict(t='D', kdom=True, fn=x[p + 'NUM'], o=x[p + 'START_CITY'], d=x[p + 'ARRIVAL_CITY'],
                     dt=hm(x[p + 'START_TIME']), at=hm(x[p + 'ARRIVAL_TIME']))
        else:
            p = 'INTERNATIONAL_'
            dom, inte, t = x.get(p + 'AIRPORT_DOME') or x['_ap'], x[p + 'AIRPORT_INTE'], hm(x[p + 'TIME'])
            out = x['_io'] == 'OUT'
            r = dict(t='I', fn=x[p + 'NUM'], o=dom if out else inte, d=inte if out else dom,
                     dt=t if out else '', at='' if out else t)
        r.update(al=x['AGENT_CD'], dy=''.join('1' if x[p + d] == 'Y' else '0' for d in DAYS),
                 s=x[p + 'STDT'].replace('.', ''), e=x[p + 'EDDT'].replace('.', ''), term='')
        if r['e'] >= cutoff:
            yield r


def icn_rows(icn, cutoff):
    for k in ('dep', 'arr'):
        for line in icn[k]:
            fn, t, ap, term, dy, per = line.split('|')
            s, e = ('20' + p for p in per.split('-'))
            if e < cutoff:
                continue
            dep = k == 'dep'
            yield dict(t='I', al=fn[:2], fn=fn, o='ICN' if dep else ap, d=ap if dep else 'ICN',
                       dt=hm(t) if dep else '', at='' if dep else hm(t), dy=dy, s=s, e=e, term=term)


def main():
    kac = json.loads((RAW / 'kac.json').read_text())
    icn = json.loads((RAW / 'icn.json').read_text())
    ap = json.loads((ROOT / 'data' / 'airports.json').read_text())
    fetched = kac['fetched']
    cutoff = fetched.replace('-', '')  # 이미 끝난 기간(종료일 < 수집일) 제외

    rows = list(kac_rows(kac['kac'], cutoff)) + list(icn_rows(icn, cutoff))
    # 국내 공항끼리는 국내선(인천 연결 내항기 포함)
    for r in rows:
        if ap.get(r['o'], ['', ''])[1] == '국내' and ap.get(r['d'], ['', ''])[1] == '국내':
            r['t'] = 'D'
    daily = json.loads((RAW / 'daily.json').read_text())
    restored = restore_masters(rows, daily['slaves'])
    if restored:
        print('운항사 편명으로 되돌림', restored)
    verdict = judge_partners(rows, ap)
    # 날짜별 현황에 운항사/공동운항 구분이 있는 편은 추정 대신 그대로 따른다
    verdict.update({tuple(k.split('|')): 'cs' for k in daily['slaves']})
    verdict.update({(x[1], x[2], x[3]): 'op' for x in daily['ops']})
    # 코드셰어 제외 규칙은 공항공사 국내선 목록에는 적용하지 않는다(국내선 LJ 6xxx·7xxx, OZ 8xxx는 자사 운항 편명).
    # 인천 연결 내항기(KE14xx 등)에 붙는 OZ 97xx 같은 코드셰어는 인천·국제선 자료에서 걸러진다
    rows = [r for r in rows if (r['al'] in PARTNERS or r['al'] in MAIN) and r['fn'][:2] == r['al']
            and (r.get('kdom') or operated(r['fn']))]

    # 중복 병합: 편명·구간·기간·요일이 같으면 한 행으로, 비어 있는 시각·터미널을 서로 채운다
    merged = {}
    for r in rows:
        k = (r['fn'], r['o'], r['d'], r['s'], r['e'], r['dy'])
        m = merged.setdefault(k, r)
        if m is not r:
            for f in ('dt', 'at', 'term'):
                m[f] = m[f] or r[f]
    rows = list(merged.values())

    # 기간 분할이 서로 다른 경우: 인천 쪽 행(터미널 있음)을 기준으로, 기간·요일을 포함하는 공항공사 행에서 시각을 채우고
    # 채워 준 공항공사 행은 버린다
    side = lambda r: bool(r['term'])
    kac_by = {}
    for r in rows:
        if not side(r):
            kac_by.setdefault((r['fn'], r['o'], r['d']), []).append(r)
    used = set()
    for r in rows:
        if side(r) and not (r['dt'] and r['at']):
            for m in kac_by.get((r['fn'], r['o'], r['d']), []):
                if m['s'] <= r['s'] and r['e'] <= m['e'] and all(b == '1' for a, b in zip(r['dy'], m['dy']) if a == '1'):
                    r['dt'], r['at'] = r['dt'] or m['dt'], r['at'] or m['at']
                    used.add(id(m))
    rows = [r for r in rows if id(r) not in used]

    # 협정사(OAL) 운항사 판정: 공항공사 자료는 운항사 편명만 있으므로 인천 편에만 적용한다
    for r in rows:
        v = verdict.get((r['fn'], r['o'], r['d']), 'op')
        r['ck'] = '1' if v == 'ck' else ''
        r['cs'] = v == 'cs' and r['al'] not in MAIN
    rows = [r for r in rows if not r['cs']]

    missing = sorted({c for r in rows for c in (r['o'], r['d'])} - ap.keys())
    if missing:
        print('경고: data/airports.json에 없는 공항코드', missing, file=sys.stderr)

    rows.sort(key=lambda r: (r['al'], r['o'], r['d'], r['dt'] or r['at'], r['fn'], r['s'], r['e'], r['dy']))
    names = {**icn.get('airlines', {}), **{x['AGENT_CD']: x['AIRLINE_KOREAN'] for x in kac['kac']}, **AIRLINE}
    airline = {a: names.get(a, a) for a in sorted({r['al'] for r in rows})}
    out = {'fields': FIELDS, 'rows': [[r[f] for f in FIELDS] for r in rows], 'ap': ap, 'airline': airline,
           'partners': sorted(PARTNERS), 'fetched': fetched}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')))

    from collections import Counter
    c = Counter(r['al'] for r in rows)
    print(f'{len(rows)} rows', ' '.join(f'{a} {c[a]}' for a in MAIN), 'OAL', sum(v for a, v in c.items() if a not in MAIN))


if __name__ == '__main__':
    main()
