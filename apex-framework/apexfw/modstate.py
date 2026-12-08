"""What Ryujinx will really load (2026-10-18: the Crushblat and Slurker were rebuilt and "untested" while they were switched off in Ryujinx).
For every installed mod: enabled in Ryujinx's own list (games/<title>/mods.json), the installed files = the last build, and no two ENABLED
mods share an exefs/subsdk<N> (one would silently replace the other).
usage: python3 -m apexfw.modstate [mod ...]   (exit 1 when a named mod is disabled, stale or clashes)"""
import hashlib, json, sys
from pathlib import Path

TITLE = '0100b7c00933a000'
RYU = Path.home() / 'Library/Application Support/Ryujinx'
MODS = RYU / 'mods/contents' / TITLE
LIST = RYU / 'games' / TITLE / 'mods.json'
BUILDS = Path(__file__).resolve().parent.parent.parent / 'map-editor/builds'


def enabled_map():
    """{mod name: enabled} from Ryujinx's list; a mod missing from the list is enabled (Ryujinx default for a new folder)"""
    if not LIST.exists():
        return {}
    return {m['name']: bool(m.get('enabled', True)) for m in json.loads(LIST.read_text()).get('mods', [])}


def _md5(p):
    return hashlib.md5(p.read_bytes()).hexdigest()


def _files(folder):
    return {p.relative_to(folder).as_posix(): p for p in folder.rglob('*') if p.is_file() and p.name not in ('.DS_Store', 'BUILD-INFO.json')}


def state(mod):
    """{'installed', 'enabled', 'stale': [files that differ from the build], 'build'}"""
    inst = MODS / mod
    en = enabled_map()
    out = {'mod': mod, 'installed': inst.exists(), 'enabled': en.get(mod, True) if inst.exists() else False, 'stale': [], 'build': None}
    b = BUILDS / mod / mod
    if inst.exists() and b.exists():
        out['build'] = str(b)
        fi, fb = _files(inst), _files(b)
        out['stale'] = sorted(k for k in set(fi) | set(fb) if k not in fi or k not in fb or _md5(fi[k]) != _md5(fb[k]))
    return out


def slot_clashes():
    """{subsdk name: [enabled mods]} for subsdk files used by more than one enabled mod"""
    en = enabled_map()
    use = {}
    for m in sorted(MODS.iterdir()) if MODS.exists() else []:
        if m.is_dir() and en.get(m.name, True):
            for s in (m / 'exefs').glob('subsdk*'):
                use.setdefault(s.name, []).append(m.name)
    return {k: v for k, v in use.items() if len(v) > 1}


def report(mods, log=print):
    """log one line per mod; returns the problems"""
    bad = []
    cl = slot_clashes()
    for mod in mods:
        s = state(mod)
        if not s['installed']:
            bad.append('%s is not installed' % mod)
        elif not s['enabled']:
            bad.append('%s is DISABLED in Ryujinx (Manage Mods): the game will not load it' % mod)
        if s['stale']:
            bad.append('%s: installed files differ from the last build: %s' % (mod, ', '.join(s['stale'][:4])))
        for k, v in cl.items():
            if mod in v:
                bad.append('%s: exefs/%s is also used by enabled %s - only one of them loads' % (mod, k, ', '.join(x for x in v if x != mod)))
        if s['installed'] and s['enabled'] and not s['stale']:
            log('  ryujinx: %s installed = last build, enabled' % mod)
    for b in bad:
        log('  WARNING ryujinx: ' + b)
    return bad


if __name__ == '__main__':
    names = sys.argv[1:] or sorted(m.name for m in MODS.iterdir() if m.is_dir() and m.name.startswith('apex-'))
    bad = report(names)
    en = enabled_map()
    print('enabled: ' + ', '.join(sorted(k for k, v in en.items() if v)))
    print('disabled: ' + ', '.join(sorted(k for k, v in en.items() if not v)))
    sys.exit(1 if bad and sys.argv[1:] else 0)
