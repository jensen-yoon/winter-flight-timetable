"""날짜별 운항 현황으로 시간표를 바로잡는다(update.py가 쓴다).

apply(): 현황이 있는 날짜만 고친다. 없는 편은 더하고(ck='2'), 시각이 바뀐 날은 그날만 바꾸고, 목록에서 사라진 편은 그날만 뺀다.
diff():  고친 뒤에도 남은 차이를 센다. 하나라도 남으면 update.py가 배포를 멈춘다.
"""
import re
from collections import defaultdict
from datetime import date, timedelta

KEEP_RATIO = 0.8  # 현황 편수가 정기 스케줄의 이 비율보다 적은 날·공항은 자료가 덜 올라온 것으로 보고 아무 편도 빼지 않는다


def _d(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:]))


def _s(d):
    return f'{d:%Y%m%d}'


def _pieces(days):
    """날짜 모음을 (시작, 끝, 요일비트) 여러 개로 나눈다. 한 조각은 7일을 넘지 않아 요일이 겹치지 않는다."""
    out, days = [], sorted(days)
    while days:
        chunk = [d for d in days if d < days[0] + timedelta(7)]
        bits = {d.weekday() for d in chunk}
        out.append((_s(chunk[0]), _s(chunk[-1]), ''.join('1' if i in bits else '0' for i in range(7))))
        days = days[len(chunk):]
    return out


def _runs(r, ds):
    return r[8] <= ds <= r[9] and r[7][_d(ds).weekday()] == '1'


def _observed(daily, scope):
    """{(날짜, 편명, 출발, 도착): {'dt': {시각}, 'at': {시각}, 'term', 'off'}}. 전날 지연편(끝이 영문자)은 뺀다."""
    obs = {}
    for ds, fn, o, d, side, t, term, off in daily['ops']:
        if fn[:2] in scope and re.fullmatch(r'..\d+', fn):
            x = obs.setdefault((ds, fn, o, d), {'dt': set(), 'at': set(), 'term': '', 'off': False})
            x[side].add(t)
            x['term'] = x['term'] or term
            x['off'] |= off
    return obs


def _index(rows, dates):
    idx = defaultdict(list)
    for r in rows:
        for ds in dates:
            if _runs(r, ds):
                idx[ds, r[2], r[3], r[4]].append(r)
    return idx


def _full(idx, obs, seen):
    """빼도 될 만큼 자료가 충분한 (날짜, 공항, 방향)."""
    have, plan = defaultdict(int), defaultdict(int)
    for (ds, _, o, d), x in obs.items():
        have[ds, o, 'dt'] += bool(x['dt'])
        have[ds, d, 'at'] += bool(x['at'])
    for ds, _, o, d in idx:
        plan[ds, o, 'dt'] += 1
        plan[ds, d, 'at'] += 1
    return {k for k in seen if have[k] >= KEEP_RATIO * plan[k]}


def _gone(k, seen, full):
    """현황을 볼 수 있는 쪽(출발·도착 공항) 모두에서 사라졌고, 그 자료가 충분하면 운항하지 않는 편이다."""
    ds, _, o, d = k
    sides = [x for x in ((ds, o, 'dt'), (ds, d, 'at')) if x in seen]
    return bool(sides) and all(x in full for x in sides)


def _same(r, x):
    return all(not x[k] or not r[i] or r[i] in x[k] for k, i in (('dt', 5), ('at', 6)))


def apply(new, daily, scope):
    ap, seen = new['ap'], {tuple(x) for x in daily['seen']}
    dates = sorted({x[0] for x in daily['seen']})
    obs = _observed(daily, scope)
    idx = _index(new['rows'], dates)
    full = _full(idx, obs, seen)
    cut, extra = defaultdict(set), defaultdict(set)  # id(행) → 뺄 날짜, 새 행의 나머지 값 → 날짜
    n = {'추가': set(), '시각 변경': set(), '제외': set()}
    for k, x in obs.items():
        ds, fn, o, d = k
        if x['off'] or any(_same(r, x) for r in idx.get(k, [])):
            continue
        base = idx.get(k, [])
        for r in base:
            cut[id(r)].add(_d(ds))
        dt = min(x['dt']) if x['dt'] else base[0][5] if base else ''
        at = min(x['at']) if x['at'] else base[0][6] if base else ''
        dom = all(ap.get(c, ['', ''])[1] == '국내' for c in (o, d))
        extra['D' if dom else 'I', fn[:2], fn, o, d, dt, at, x['term'], base[0][11] if base else '2'].add(_d(ds))
        n['시각 변경' if base else '추가'].add((fn, o, d))
    for k, rs in idx.items():
        if k not in obs and _gone(k, seen, full):
            for r in rs:
                cut[id(r)].add(_d(k[0]))
            n['제외'].add(k[1:])
    rows = []
    for r in new['rows']:
        x = cut.get(id(r))
        if not x:
            rows.append(r)
            continue
        a, b, s, e = min(x), max(x), _d(r[8]), _d(r[9])
        keep = [q for q in (a + timedelta(i) for i in range((b - a).days + 1)) if q not in x and _runs(r, _s(q))]
        parts = [(_s(s), _s(a - timedelta(1)), r[7])] if s < a else []
        parts += _pieces(keep)
        parts += [(_s(b + timedelta(1)), _s(e), r[7])] if b < e else []
        rows += [r[:7] + [dy, p, q, r[10], r[11]] for p, q, dy in parts]
    for (t, al, fn, o, d, dt, at, term, ck), days in extra.items():
        rows += [[t, al, fn, o, d, dt, at, dy, p, q, term, ck] for p, q, dy in _pieces(days)]
    rows.sort(key=lambda r: (r[1], r[3], r[4], r[5] or r[6], r[2], r[8], r[9], r[7]))
    new['rows'] = rows
    for a in {r[1] for r in rows}:
        new['airline'].setdefault(a, a)
    return {k: sorted(v) for k, v in n.items()}


def diff(new, daily, scope):
    """실제로 뜨는데 시간표에 없거나 시각이 다른 편, 뜨지 않는데 시간표에 있는 편."""
    seen, obs = {tuple(x) for x in daily['seen']}, _observed(daily, scope)
    idx = _index(new['rows'], sorted({x[0] for x in daily['seen']}))
    full = _full(idx, obs, seen)
    miss = [k for k, x in obs.items() if not x['off'] and not any(_same(r, x) for r in idx.get(k, []))]
    ghost = [k for k in idx if k not in obs and _gone(k, seen, full)]
    return miss, ghost, sum(not x['off'] for x in obs.values())
