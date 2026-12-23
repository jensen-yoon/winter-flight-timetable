"""매일 자동 갱신: 수집 → 가공 → 검증 → 배포. 검증을 통과하지 못하면 올리지 않고 알린다.

사용: python3 scripts/update.py             오늘 이미 갱신했으면 건너뛴다
      python3 scripts/update.py --again      오늘 갱신했어도 다시 한다
      python3 scripts/update.py --no-deploy  올리지 않고 검증까지만(파일도 바꾸지 않는다)
      python3 scripts/update.py --force      편수 급변 검증을 무시하고 올린다(형식 검증은 유지)
기록: logs/update.log, 마지막 결과: logs/last.json
"""
import fcntl, hashlib, json, os, re, shutil, ssl, subprocess, sys, tempfile, time, urllib.request
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import build, daily

ROOT = Path(__file__).resolve().parent.parent
RAW, SITE, LOGS, PREV = ROOT / 'data' / 'raw', ROOT / 'site' / 'schedule.json', ROOT / 'logs', ROOT / 'data' / 'prev'
URL = 'https://winter-flight-timetable.vercel.app'
NODE = Path.home() / '.local' / 'node' / 'bin'  # 이 Mac의 Node 위치. GitHub에서는 PATH에 있는 vercel을 쓴다
SEASON_END = date(2027, 3, 27)
MAIN, HUBS = ('KE', 'LJ', 'OZ', 'BX', 'RS'), ('ICN', 'GMP', 'PUS', 'CJU')
LOW, HIGH = 0.85, 1.25  # 같은 날짜끼리 비교한 편수가 이 범위를 벗어나면 멈춘다
CTX = ssl.create_default_context(cafile='/etc/ssl/cert.pem' if os.path.exists('/etc/ssl/cert.pem') else None)


class Stop(Exception):
    pass


def log(msg):
    line = f'{datetime.now():%Y-%m-%d %H:%M:%S} {msg}'
    print(line, flush=True)
    with open(LOGS / 'update.log', 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def notify(msg):
    if sys.platform != 'darwin':  # GitHub에서는 실패한 실행을 GitHub가 메일로 알린다
        return
    esc = msg.replace('\\', '').replace('"', "'")
    subprocess.run(['osascript', '-e', f'display notification "{esc}" with title "항공 시간표 갱신"'], capture_output=True)


def run(cmd, env=None, timeout=600, cwd=ROOT):
    p = subprocess.run(cmd, cwd=cwd, env={**os.environ, **(env or {})}, capture_output=True, text=True,
                       timeout=timeout, stdin=subprocess.DEVNULL)
    if p.returncode:
        raise Stop(f'{Path(cmd[1]).name} 실패: {(p.stderr or p.stdout).strip()[-300:]}')
    return p.stdout + p.stderr


def per_day(d, days):
    """날짜별 편수를 항공사·공항별로 더한다. 편명·구간이 같은 행은 하루 한 편으로 센다."""
    c = Counter()
    for day in days:
        ds, wd, seen = f'{day:%Y%m%d}', day.weekday(), set()
        for t, al, fn, o, de, dt, at, dy, s, e, term in (r[:11] for r in d['rows']):
            if s <= ds <= e and dy[wd] == '1' and (fn, o, de, dt, at) not in seen:
                seen.add((fn, o, de, dt, at))
                c[al if al in MAIN else 'OAL'] += 1
                for h in HUBS if al in MAIN else ():
                    c[h] += (o == h) + (de == h)
    return c


def carry_last_day(new, olds, today):
    """인천공항 자료는 종료일이 오늘인 기간을 당일에 미리 뺀다. 오늘까지 운항하는 인천 편을 직전 자료에서 이어 붙인다."""
    ds, wd = f'{today:%Y%m%d}', today.weekday()
    running = {(r[2], r[3], r[4]) for r in new['rows'] if r[8] <= ds <= r[9] and r[7][wd] == '1'}
    have, add, fns = {tuple(r[:11]) for r in new['rows']}, [], {r[2] for r in new['rows']}
    for d in olds:
        for r in d['rows']:
            if (r[9] == ds and 'ICN' in (r[3], r[4]) and r[7][wd] == '1' and tuple(r[:11]) not in have and (r[1] in MAIN or r[2] in fns)
                    and (r[2], r[3], r[4]) not in running):
                have.add(tuple(r[:11]))
                add.append(r[:11] + [r[11] if len(r) > 11 else ''])
    new['rows'] += add
    return add


def check_format(new, today):
    if new['fetched'] != today.isoformat():
        raise Stop(f"수집일이 오늘이 아님: {new['fetched']}")
    hm, ymd, dy7 = re.compile(r'([01]\d|2[0-3]):[0-5]\d'), re.compile(r'20\d{6}'), re.compile(r'[01]{7}')
    for r in new['rows']:
        t, al, fn, o, d, dt, at, dy, s, e, term = r[:11]
        ok = (t in 'DI' and fn.startswith(al) and len(o) == len(d) == 3 and (dt or at) and
              all(not x or hm.fullmatch(x) for x in (dt, at)) and dy7.fullmatch(dy) and
              ymd.fullmatch(s) and ymd.fullmatch(e) and s <= e)
        if not ok:
            raise Stop(f'형식이 이상한 행: {r}')


def check_counts(old, new, today):
    """같은 7일을 이전 자료와 새 자료로 각각 세어 비교한다(12/17 편명 전환 같은 예정된 변화는 양쪽에 다 있다)."""
    days = [d for d in (today + timedelta(n) for n in range(7)) if d <= SEASON_END]
    a, b = per_day(old, days), per_day(new, days)
    bad = [f'{k} {a[k]}→{b[k]}' for k in MAIN + HUBS + ('OAL',) if a[k] >= 20 and not LOW <= b[k] / a[k] <= HIGH]
    return bad, {k: [a[k], b[k]] for k in MAIN + HUBS + ('OAL',)}


def public_hash():
    req = urllib.request.Request(f'{URL}/schedule.json?t={int(time.time())}', headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
        return hashlib.sha256(r.read()).hexdigest()


def deploy():
    path = f"{NODE}:{os.environ.get('PATH', '/usr/bin:/bin:/usr/sbin:/sbin')}"
    cmd = [shutil.which('vercel', path=path) or 'vercel', 'deploy', 'site', '--prod', '--yes', '--verify']
    if os.environ.get('VERCEL_TOKEN'):  # GitHub Actions: 비밀값 토큰, 팀·프로젝트는 VERCEL_ORG_ID·VERCEL_PROJECT_ID
        cmd += ['--token', os.environ['VERCEL_TOKEN']]
    else:
        cmd += ['--project', 'winter-flight-timetable']
    run(cmd, env={'PATH': path})
    want = hashlib.sha256(SITE.read_bytes()).hexdigest()
    for _ in range(12):
        try:
            if public_hash() == want:
                return
        except OSError:
            pass
        time.sleep(5)
    raise Stop('배포 명령은 끝났지만 공개 주소가 새 자료로 바뀌지 않음')


def update(args):
    today = date.today()
    if today > SEASON_END:
        raise Stop('동계 시즌이 끝남. 하계 시간표로 바꿔야 함')
    last = LOGS / 'last.json'
    if not {'--again', '--no-deploy', '--force'} & set(args) and last.exists():
        j = json.loads(last.read_text())
        if j.get('ok') and j.get('date') == today.isoformat():
            return None
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        env = {'FT_RAW': str(tmp), 'FT_OUT': str(tmp / 'schedule.json')}
        for attempt in range(3):
            try:
                run([sys.executable, str(ROOT / 'scripts' / 'fetch_icn.py')], env)
                run([sys.executable, str(ROOT / 'scripts' / 'fetch_kac.py')], env)
                run([sys.executable, str(ROOT / 'scripts' / 'fetch_daily.py')], env)
                break
            except (Stop, subprocess.TimeoutExpired) as e:
                if attempt == 2:
                    raise Stop(str(e))
                time.sleep(60)
        out = run([sys.executable, str(ROOT / 'scripts' / 'build.py')], env)
        new, old = json.loads((tmp / 'schedule.json').read_text()), json.loads(SITE.read_text())
        prev = json.loads((PREV / 'schedule.json').read_text()) if (PREV / 'schedule.json').exists() else {'rows': []}
        kept = carry_last_day(new, [old, prev], today)
        if kept:
            log(f'오늘 종료되는 인천 편 {len(kept)}행 유지')
        now, scope = json.loads((tmp / 'daily.json').read_text()), set(build.PARTNERS) | set(build.MAIN)
        for k, v in daily.apply(new, now, scope).items():
            log(f"날짜별 현황 대조: {k} {len(v)}개 {', '.join('-'.join(x) for x in v)}")
        miss, ghost, total = daily.diff(new, now, scope)
        log(f'날짜별 현황과 최종 비교: 실제 운항 {total}편 중 누락·시각 다름 {len(miss)}, 뜨지 않는 편 {len(ghost)}')
        if miss or ghost:
            raise Stop(f'날짜별 현황과 맞지 않음: {(miss + ghost)[:5]}')
        (tmp / 'schedule.json').write_text(json.dumps(new, ensure_ascii=False, separators=(',', ':')))
        check_format(new, today)
        bad, counts = check_counts(old, new, today)
        log(f'7일 편수(이전→새) {counts}')
        if bad and '--force' not in args:
            raise Stop('편수가 갑자기 달라져 올리지 않음: ' + ', '.join(bad))
        nameless = sorted({c for r in new['rows'] for c in r[3:5]} - new['ap'].keys())
        warn = [f'경고: data/airports.json에 없는 공항코드 {nameless}'] if nameless else []
        for line in out.splitlines():
            if line.startswith('운항사 편명으로'):
                log(line)
        if '--no-deploy' in args:
            return f"검증 통과(올리지 않음) {len(old['rows'])}→{len(new['rows'])}행 {' '.join(warn)}"
        PREV.mkdir(parents=True, exist_ok=True)
        RAW.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SITE, PREV / 'schedule.json')
        for f in ('icn.json', 'kac.json', 'daily.json'):
            shutil.copy2(tmp / f, RAW / f)
        staged = SITE.with_suffix('.new')
        shutil.copy2(tmp / 'schedule.json', staged)
        os.replace(staged, SITE)
    try:
        deploy()
    except Exception as e:
        shutil.copy2(PREV / 'schedule.json', SITE)  # 다음 실행이 다시 비교·배포하도록 되돌린다
        raise Stop(f'배포 실패: {e}')
    if warn:
        notify('새 취항지 이름을 추가해야 해요: ' + warn[0])
    return f"갱신 완료 {len(old['rows'])}→{len(new['rows'])}행 {' '.join(warn)}"


def main():
    LOGS.mkdir(exist_ok=True)
    with open(LOGS / '.lock', 'w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        args, code = sys.argv[1:], 0
        try:
            msg = update(args)
            if msg is None:
                return 0
            ok = True
        except Exception as e:
            ok, code, msg = False, 1, f'{e}' if isinstance(e, Stop) else f'{type(e).__name__}: {e}'
            notify('갱신하지 못했어요. ' + msg[:140])
        log(('성공 ' if ok else '중단 ') + msg)
        if '--no-deploy' not in args:
            (LOGS / 'last.json').write_text(json.dumps({'date': date.today().isoformat(), 'ok': ok, 'msg': msg}, ensure_ascii=False))
        return code


if __name__ == '__main__':
    sys.exit(main())
