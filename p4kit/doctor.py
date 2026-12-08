"""p4kit doctor: check a Pikmin 4 mods folder for mods that get in each other's way (free-rein project 2026-11-20).

    python3 -m p4kit doctor MODS_FOLDER [--mods-json FILE] [--all] [--fix] [--undo] [--html report.html]

MODS_FOLDER is the folder that holds one folder per mod: Ryujinx ".../mods/contents/0100b7c00933a000", a Switch's
"atmosphere/contents/0100B7C00933A000" (layered mods: that folder itself is ONE mod, give its parent of copies instead), or any folder of
mod folders. With Ryujinx the switched-off mods are skipped: the doctor reads Ryujinx's mods.json (found by itself next to the usual
place, or given with --mods-json); --all checks every folder.

It finds:
  1. code slots   two switched-on mods with the same exefs/subsdkN: the emulator / console loads only one of them (a mod in subsdk0
                  replaces a file of the game itself);
  2. containers   two mods with a container (.utoc/.ucas/.pak) of the same name: only one copy is used;
  3. same files   game files changed by more than one mod: only the highest container wins (UE 4.26 mount order: _N_P number, then
                  name) - the other mod's change to that file is lost. `python3 -m p4kit merge` makes them work together;
  4. Switch       a code mod without exefs/main.npdm (needed on a real Switch for some code mods; harmless on emulators);
  5. names        a folder whose name starts with another folder's name (Ryujinx may give it the other mod's on/off state).
--fix moves clashing code mods to free slots (1..9; it renames exefs/subsdkN, the code inside does not depend on the number) and writes
what it did to doctor-log.json in MODS_FOLDER; --undo puts those back. Nothing else is changed.
"""
import argparse, json, re, shutil, sys, tempfile
from pathlib import Path

LOG_NAME = 'doctor-log.json'


def ryujinx_mods_json(folder):
    """Ryujinx keeps the on/off list in .../Ryujinx/games/<title>/mods.json, the mods in .../Ryujinx/mods/contents/<title>"""
    folder = Path(folder).resolve()
    title = folder.name.lower()
    for up in folder.parents:
        cand = up / 'games' / title / 'mods.json'
        if cand.exists():
            return cand
    return None


def enabled_mods(folder, mods_json, all_mods):
    dirs = sorted(d for d in Path(folder).iterdir() if d.is_dir() and not d.name.startswith('.'))
    if all_mods or not mods_json:
        return dirs, None
    data = json.loads(Path(mods_json).read_text())
    state = {m['name']: bool(m.get('enabled')) for m in data.get('mods', [])}
    # Ryujinx switches ON every folder it does not list yet
    return [d for d in dirs if state.get(d.name, True)], state


def code_files(mod):
    ex = mod / 'exefs'
    return sorted(f.name for f in ex.iterdir() if f.is_file() and re.fullmatch(r'subsdk\d|main', f.name)) if ex.is_dir() else []


def containers(mod):
    return sorted(f for f in mod.rglob('*') if f.suffix in ('.utoc', '.ucas', '.pak') and f.is_file())


def check(folder, mods, log=print):
    from . import merge as M
    report = {'slots': [], 'containers': [], 'files': [], 'switch': [], 'mods': [m.name for m in mods]}
    # 1. code slots
    slots = {}
    for m in mods:
        for f in code_files(m):
            slots.setdefault(f, []).append(m.name)
    for s, names in sorted(slots.items()):
        if s == 'subsdk0' or s == 'main':
            report['slots'].append({'slot': s, 'mods': names, 'note': 'replaces a file of the game itself'})
        elif len(names) > 1:
            report['slots'].append({'slot': s, 'mods': names, 'note': 'only one of them is loaded'})
    # 2. containers with the same name
    names = {}
    for m in mods:
        for f in containers(m):
            names.setdefault(f.name, []).append(m.name)
    for n, ms in sorted(names.items()):
        if len(set(ms)) > 1:
            report['containers'].append({'file': n, 'mods': sorted(set(ms))})
    # 3. game files changed by several mods
    if M.RETOC is None:
        log('retoc not found: the "same files" check is skipped (put retoc next to p4kit, on PATH, or set P4_RETOC)')
    else:
        tmp = Path(tempfile.mkdtemp(prefix='p4doctor-'))
        M.WORK[:] = [tmp]
        try:
            owners = {}
            for m in mods:
                if not containers(m):
                    continue
                mm = M.Mod(m, tmp)
                try:
                    mm.scan(tmp, lambda s: None)
                except Exception as e:                                  # a container retoc cannot read: say so, go on
                    log('  %s: could not read its containers (%s)' % (m.name, str(e)[:120]))
                    continue
                for stem, (u, order) in mm.assets.items():
                    owners.setdefault(stem, []).append((order, u.name, m.name))
            for stem, own in sorted(owners.items()):
                if len({o[2] for o in own}) > 1:
                    own.sort(key=lambda o: (o[0], o[1]))
                    report['files'].append({'file': stem.split('Content/', 1)[-1], 'mods': [o[2] for o in own], 'wins': own[-1][2],
                                            'containers': [o[1] for o in own]})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            for d in M.tmp_dirs:
                shutil.rmtree(d, ignore_errors=True)
            M.tmp_dirs.clear()
    # 5. Ryujinx matches a mod folder to its on/off entry by path: a folder whose name starts with another folder's full name can get
    #    THAT mod's on/off state (seen 2026-11-20: 'boss-arenas' stayed off because 'boss-arena' was off)
    report['prefix'] = []
    every = sorted(d.name for d in Path(folder).iterdir() if d.is_dir() and not d.name.startswith('.'))
    for a_ in every:
        for b_ in every:
            if a_ != b_ and b_.startswith(a_):
                report['prefix'].append({'short': a_, 'long': b_})
    # 4. code mods without main.npdm
    for m in mods:
        cf = code_files(m)
        if any(c.startswith('subsdk') for c in cf) and not (m / 'exefs' / 'main.npdm').exists():
            report['switch'].append(m.name)
    return report


def show(report, log=print):
    log('Checked %d switched-on mods.' % len(report['mods']))
    if report['slots']:
        log('\nCODE SLOTS')
        for s in report['slots']:
            log('  %-8s %s: %s' % (s['slot'], ', '.join(s['mods']), s['note']))
    if report['containers']:
        log('\nCONTAINERS WITH THE SAME NAME (only one copy is used)')
        for c in report['containers']:
            log('  %-34s %s' % (c['file'], ', '.join(c['mods'])))
    if report['files']:
        log('\nGAME FILES CHANGED BY MORE THAN ONE MOD (only the last one counts; `python3 -m p4kit merge` combines them)')
        by = {}
        for f in report['files']:
            by.setdefault(tuple(f['mods']), []).append(f)
        for mods, fs in sorted(by.items(), key=lambda kv: -len(kv[1])):
            log('  %s -> %s wins, %d file(s): %s%s' % (' + '.join(mods), fs[0]['wins'], len(fs), ', '.join(f['file'].rsplit('/', 1)[-1] for f in fs[:6]),
                                                       ' ...' if len(fs) > 6 else ''))
    if report['switch']:
        log('\nCODE MODS WITHOUT exefs/main.npdm (fine on emulators; some need it on a real Switch)')
        log('  ' + ', '.join(report['switch']))
    if report.get('prefix'):
        log('\nFOLDER NAMES THAT START WITH ANOTHER MOD\'S NAME (Ryujinx may give the longer one the shorter one\'s on/off state - rename one)')
        for x in report['prefix']:
            log('  %-28s starts with %s' % (x['long'], x['short']))
    if not (report['slots'] or report['containers'] or report['files']):
        log('\nNo clashes.')


def html(report, out):
    """the report as one plain HTML page (no scripts, no external files)"""
    import html as H
    e = H.escape
    rows = []
    def sec(title, items, cols, fn):
        rows.append('<h2>%s</h2>' % e(title))
        if not items:
            rows.append('<p class="ok">None.</p>'); return
        rows.append('<table><tr>%s</tr>' % ''.join('<th>%s</th>' % e(c) for c in cols))
        for it in items:
            rows.append('<tr>%s</tr>' % ''.join('<td>%s</td>' % e(str(v)) for v in fn(it)))
        rows.append('</table>')
    sec('Code slots', report['slots'], ['slot', 'mods', 'what it means'], lambda s: (s['slot'], ', '.join(s['mods']), s['note']))
    sec('Containers with the same name (only one copy is used)', report['containers'], ['file', 'mods'], lambda c: (c['file'], ', '.join(c['mods'])))
    sec('Game files changed by more than one mod (only the last one counts)', report['files'], ['file', 'mods', 'wins'],
        lambda f: (f['file'], ' + '.join(f['mods']), f['wins']))
    sec('Code mods without exefs/main.npdm (fine on emulators)', [[m] for m in report['switch']], ['mod'], lambda m: m)
    sec('Folder names that start with another mod\'s name (Ryujinx may mix up their on/off)', report.get('prefix', []), ['folder', 'starts with'], lambda x: (x['long'], x['short']))
    page = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mod doctor report</title><style>
:root{--bg:#fbfaf7;--fg:#1d1d1b;--mut:#6b6b66;--line:#e2dfd8;--ok:#2e7d32}
@media (prefers-color-scheme:dark){:root{--bg:#171715;--fg:#ecebe6;--mut:#a3a29c;--line:#34332f;--ok:#81c784}}
body{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;max-width:980px;margin:24px auto;padding:0 16px}
h1{font-size:22px}h2{font-size:17px;margin-top:28px}table{border-collapse:collapse;width:100%%}
th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top;font-size:14px}th{color:var(--mut);font-weight:600}
.ok{color:var(--ok)}p.m{color:var(--mut)}</style></head><body>
<h1>Mod doctor report</h1><p class="m">%d switched-on mods checked: %s</p>%s
<p class="m">Made by p4kit doctor. Combine mods that change the same files with: python3 -m p4kit merge</p></body></html>""" % (
        len(report['mods']), e(', '.join(report['mods'])), '\n'.join(rows))
    Path(out).write_text(page, encoding='utf-8')
    return out


def fix(folder, report, mods, log=print):
    used = {f for m in mods for f in code_files(m)}
    free = [s for s in ('subsdk%d' % i for i in range(9, 0, -1)) if s not in used]
    done = []
    for s in report['slots']:
        if s['slot'] in ('subsdk0', 'main'):
            log('  %s in %s: not moved (it replaces the game\'s own file; remove it if you did not mean that)' % (s['slot'], ', '.join(s['mods'])))
            continue
        for name in s['mods'][1:]:                                  # the first mod keeps the slot
            if not free:
                log('  no free code slot left for %s' % name)
                break
            to = free.pop(0)
            src = Path(folder) / name / 'exefs' / s['slot']
            dst = src.with_name(to)
            src.rename(dst)
            done.append({'mod': name, 'from': s['slot'], 'to': to})
            log('  %s: %s -> %s' % (name, s['slot'], to))
    if done:
        logf = Path(folder) / LOG_NAME
        old = json.loads(logf.read_text()) if logf.exists() else []
        logf.write_text(json.dumps(old + done, indent=1))
        log('written to %s (undo with --undo)' % logf)
    return done


def undo(folder, log=print):
    logf = Path(folder) / LOG_NAME
    if not logf.exists():
        log('nothing to undo (%s not found)' % logf)
        return
    for d in reversed(json.loads(logf.read_text())):
        src = Path(folder) / d['mod'] / 'exefs' / d['to']
        dst = src.with_name(d['from'])
        if src.exists() and not dst.exists():
            src.rename(dst)
            log('  %s: %s -> %s' % (d['mod'], d['to'], d['from']))
        else:
            log('  %s: could not put %s back (changed since?)' % (d['mod'], d['to']))
    logf.unlink()


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python3 -m p4kit doctor', description=__doc__.split('\n\n')[0])
    ap.add_argument('folder', help='the folder with one folder per mod')
    ap.add_argument('--mods-json', help="Ryujinx's mods.json (found by itself when the folder is Ryujinx's)")
    ap.add_argument('--all', action='store_true', help='check every mod folder, switched on or not')
    ap.add_argument('--fix', action='store_true', help='move clashing code mods to free slots')
    ap.add_argument('--undo', action='store_true', help='put back what --fix moved')
    ap.add_argument('--json', action='store_true', help='print the report as JSON')
    ap.add_argument('--html', metavar='FILE', help='also write the report as one HTML page')
    a = ap.parse_args(argv)
    folder = Path(a.folder).expanduser()
    if not folder.is_dir():
        raise SystemExit('%s is not a folder' % folder)
    if a.undo:
        undo(folder)
        return
    mj = a.mods_json or ryujinx_mods_json(folder)
    mods, _ = enabled_mods(folder, mj, a.all)
    if mj and not a.all:
        print('Using %s for which mods are switched on.' % mj)
    rep = check(folder, mods)
    if mj and not a.all:                                                  # folders Ryujinx does not list yet: it switches them ON by itself
        data = json.loads(Path(mj).read_text())
        listed = {m['name'] for m in data.get('mods', [])}
        rep['unlisted'] = [d.name for d in sorted(folder.iterdir()) if d.is_dir() and not d.name.startswith('.') and d.name not in listed
                           and d.name != 'cheats' and any(d.glob('*fs'))]
    if a.json:
        print(json.dumps(rep, indent=1))
    else:
        show(rep)
    if rep.get('unlisted') and not a.json:
        print('\nNOT IN RYUJINX\'S LIST (Ryujinx switches these ON by itself at the next start - open its mod manager to set them):')
        for n in rep['unlisted']:
            print('  ' + n)
    if a.html:
        print('report page: %s' % html(rep, a.html))
    if a.fix:
        print('\nFixing code slots:')
        if not fix(folder, rep, mods):
            print('  nothing to move')


if __name__ == '__main__':
    main()
