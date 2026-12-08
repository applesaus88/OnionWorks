"""One play session, many answers (user 2026-10-18: "so we have to test less").

Each definition has a "testPlan": what the user does in the game and the log lines that prove each point.  After the session this reads the
Ryujinx log and says PASS / FAIL / NOT SEEN per point, so nothing has to be asked or tested twice.

  python3 -m apexfw.testplan <id> [<id> ...] --todo         the to-do list for the user (+ what must be enabled in Ryujinx)
  python3 -m apexfw.testplan <id> [<id> ...] [--log FILE] [--boot N]   check the newest log (last game start unless --boot)

testPlan item: {"id", "do": what the user does, "proves": what it shows, "check": {...}} with check kinds
  line        {"kind": "line", "re": regex, "min": 1}                     the line appears (at least min times)
  noLine      {"kind": "noLine", "re": regex}                            never appears (FAIL with the first one)
  firstBefore {"kind": "firstBefore", "actor": regex with group 1 = actor id, "want": regex, "forbid": regex, "attempt": regex}
              for some actor a "want" line comes before any of its "forbid" lines (e.g. a Chase at full life); an "attempt" line
              (the event without the condition) without any valid "want" = FAIL
  partsOnFloor{"kind": "partsOnFloor", "tolerance": cm}                    every "bulb part" mesh is no lower than its bulb (the actor stands on the floor)
Every check run also has the general points: the build stamp of each mod (= the installed build), the credit and "runtime installed"
lines, no missing game function, no crash."""
import json, re, sys
from pathlib import Path

FW = Path(__file__).resolve().parent.parent
LOGS = Path.home() / 'Library/Logs/Ryujinx'
APEX = re.compile(r'OutputDebugString: (\[apex[^\]]*\].*)$')
BOOT = 'Application Loaded:'
CRASH = re.compile(r'Unhandled exception|Guest stack trace|GuestStackTrace|InvalidMemoryRegionException|Invalid memory access|abort\(\) called|\|E\| .*Exception', re.I)


def newest_log():
    logs = sorted(LOGS.glob('*.log'), key=lambda p: p.stat().st_mtime)
    return logs[-1] if logs else None


def boots(path):
    """[[apex lines + crash lines of one game start]] - a log holds every game start of one Ryujinx session"""
    out, cur = [], None
    with open(path, 'rb') as f:
        for raw in f:
            if b'[apex' not in raw and BOOT.encode() not in raw and b'|E|' not in raw:
                continue
            ln = raw.decode('utf-8', 'replace').rstrip('\n')
            if BOOT in ln:
                cur = []; out.append(cur); continue
            if cur is None:
                continue
            m = APEX.search(ln)
            if m:
                cur.append(m.group(1))
            elif CRASH.search(ln) and 'VK_' not in ln:
                cur.append('!CRASH ' + ln[-200:])
    return out


def _first(lines, rx):
    r = re.compile(rx)
    return next((l for l in lines if r.search(l)), None)


def run_check(c, lines):
    """('PASS' | 'FAIL' | 'NOT SEEN', evidence line)"""
    k = c['kind']
    if k == 'line':
        r = re.compile(c['re']); hits = [l for l in lines if r.search(l)]
        if len(hits) >= int(c.get('min', 1)):
            return 'PASS', hits[0]
        return 'NOT SEEN', '%d of %d line(s)' % (len(hits), int(c.get('min', 1)))
    if k == 'noLine':
        h = _first(lines, c['re'])
        return ('FAIL', h) if h else ('PASS', 'none')
    if k == 'firstBefore':
        ra, rw, rf = re.compile(c['actor']), re.compile(c['want']), re.compile(c['forbid'])
        rt = re.compile(c.get('attempt') or c['want'])            # the same event without the condition (a Chase at any life)
        spoiled, tried = set(), None
        for l in lines:
            m = ra.search(l)
            if not m:
                continue
            a = m.group(1)
            if rw.search(l) and a not in spoiled:
                return 'PASS', l
            if rt.search(l):
                tried = tried or l
            if rf.search(l):
                spoiled.add(a)
        if tried:
            return 'FAIL', 'only after "%s": %s' % (c['forbid'], tried)
        return 'NOT SEEN', 'no "%s" line' % c['want']
    if k == 'partsOnFloor':
        tol = float(c.get('tolerance', 2.0))
        ra = re.compile(r'\[apex\] bulb \w+ \((\w+)\) at ([-\d.]+) ([-\d.]+) ([-\d.]+)')
        rp = re.compile(r'\[apex\] bulb part (\w+): at ([-\d.]+) ([-\d.]+) ([-\d.]+)')
        base, worst, seen = None, None, False
        for l in lines:
            m = ra.search(l)
            if m:
                base = float(m.group(4)); continue
            m = rp.search(l)
            if m and base is not None and m.group(1).startswith('Bulb') and m.group(1) not in c.get('skip', ['BulbLight']):
                seen = True
                dz = float(m.group(4)) - base
                if worst is None or dz < worst[0]:
                    worst = (dz, l)
        if not seen:
            return 'NOT SEEN', 'no "bulb part" lines (press the switch once)'
        if worst[0] < -tol:
            return 'FAIL', '%.1f cm below its bulb actor: %s' % (-worst[0], worst[1])
        return 'PASS', 'lowest part %.1f cm from the actor' % worst[0]
    return 'FAIL', 'unknown check kind %s' % k


def general(ids, lines):
    """[(name, status, evidence)] for every run"""
    from .pipeline import load_definition, paks_hash
    from . import modstate
    res = []
    mods = sorted({'apex-' + i for i in ids})
    for i in ids:
        d = load_definition(i)
        mod = 'apex-' + i
        cred = _first(lines, r'Apex - (.* / )?%s( / .*)? by piook' % re.escape(d['name']))      # a mod that also runs others (the bulb + its wire) names them all
        res.append(('%s: credit line (the mod loaded)' % mod, 'PASS' if cred else 'FAIL', cred or 'not in this game start - enabled in Ryujinx? (python3 -m apexfw.modstate)'))
        host = (d.get('codeMod') or {}).get('in')
        if host:                                                   # no code part of its own: its code (and stamp) is the host mod's
            res.append(('%s: code runs in apex-%s' % (mod, host), 'PASS' if cred else 'FAIL', cred or 'the host mod did not load'))
            continue
        st = [l for l in lines if re.search(r'\[apex\] build %s ' % re.escape(mod), l)]
        inst = modstate.MODS / mod
        want = paks_hash(inst) if inst.exists() else None
        if not st:
            res.append(('%s: build stamp' % mod, 'NOT SEEN', 'no stamp line (a build from before 2026-10-18): which build ran is unknown'))
        else:
            got = st[0].rsplit(' ', 1)[-1]
            res.append(('%s: the game ran the installed build' % mod, 'PASS' if got == want else 'FAIL',
                        st[0] if got == want else '%s (installed paks %s: Ryujinx was not restarted after the install?)' % (st[0], want)))
    inst_line = _first(lines, r'\[apex\] runtime installed')
    res.append(('runtime installed', 'PASS' if inst_line else 'FAIL', inst_line or 'no "runtime installed" line'))
    bad = _first(lines, r'signature \w+: not found|could not resolve|not installed\b')
    res.append(('every game function found', 'FAIL' if bad else 'PASS', bad or 'ok'))
    cr = _first(lines, r'^!CRASH')
    res.append(('no crash in the log', 'FAIL' if cr else 'PASS', cr or 'ok'))
    return res


def todo(ids):
    from .pipeline import load_definition
    from . import modstate
    print('Before playing - Ryujinx:')
    bad = modstate.report(['apex-' + i for i in ids] + (['apex-testspawns'] if (FW / 'test-spawns.json').exists() else []))
    print('\nIn the game:')
    n = 0
    for i in ids:
        d = load_definition(i)
        for t in d.get('testPlan') or []:
            n += 1
            print('%2d. [%s] %s\n      shows: %s' % (n, d['name'], t['do'], t.get('proves', '')))
    if not n:
        print('  (no testPlan in these definitions)')
    return 1 if bad else 0


def check(ids, log=None, boot=None):
    from .pipeline import load_definition
    path = Path(log) if log else newest_log()
    B = boots(path)
    if not B:
        print('%s: no game start in this log' % path.name)
        return 1
    bi = (len(B) - 1) if boot is None else int(boot) - 1
    lines = B[bi]
    print('%s - game start %d of %d (%d Apex lines)\n' % (path.name, bi + 1, len(B), len(lines)))
    rows = general(ids, lines)
    for i in ids:
        d = load_definition(i)
        subst = {'{maxLife}': str(int((d.get('params') or {}).get('MaxLife', 0)))}
        for t in d.get('testPlan') or []:
            c = json.loads(json.dumps(t['check']))
            for k in ('re', 'want', 'forbid', 'actor'):
                for a, b in subst.items():
                    if k in c:
                        c[k] = c[k].replace(a, b)
            s, ev = run_check(c, lines)
            rows.append(('%s: %s' % (i, t.get('proves') or t['id']), s, ev))
    for name, s, ev in rows:
        print('%-8s %s\n         %s' % (s, name, ev[:220]))
    n = {k: sum(1 for r in rows if r[1] == k) for k in ('PASS', 'FAIL', 'NOT SEEN')}
    print('\n%d pass, %d fail, %d not seen' % (n['PASS'], n['FAIL'], n['NOT SEEN']))
    return 1 if n['FAIL'] else 0


if __name__ == '__main__':
    a = sys.argv[1:]
    ids = [x for x in a if not x.startswith('--') and not (a.index(x) > 0 and a[a.index(x) - 1] in ('--log', '--boot'))]
    if '--todo' in a:
        sys.exit(todo(ids))
    lg = a[a.index('--log') + 1] if '--log' in a else None
    bt = a[a.index('--boot') + 1] if '--boot' in a else None
    sys.exit(check(ids, lg, bt))
