"""Bring the files of an older OnionWorks along (user 2026-12-10, option A: "Can players easily update onionworks?" - "do A").

A player's mods, maps, settings, builds, saved pictures/models and the unpacked game (about 14 GB) all live in the OnionWorks folder
(OnionWorks/map-editor). A new version unzipped somewhere else started empty: the setup again (10-60 minutes of unpacking) and the
mods stayed in the old folder. Here the player points at the old folder once and everything is moved into this one:
  - same drive: renamed (instant, nothing copied)
  - another drive: copied with a count, the old copy removed only after its copy is complete
  - settings are taken over (game files, Unreal Engine ... stay where they are), EXCEPT the mod folder (user 2026-12-10: "The mod folder
    shouldnt just be taken over when updating since players may want to change it. So dont fill it in. Unreal and the game can stay on the
    same place"): the player chooses it again in step 2. A path INTO a moved part (game/ ...) is rewritten to this folder; game files or
    Unreal inside the old OnionWorks folder are named by the check (throwing that folder away would remove them)
Checked on the way (user 2026-12-10: "Can it also check if the old files are all correct? So the person with the buggy files dont get taken to
the next version"):
  - the player's own work (mods, maps, builds) comes along; a mod or map whose file can not be read does NOT (user 2026-12-10: "make a warning
    that a mod or map cant be copied over") - it goes into this folder's damaged-from-update/ (the editor does not open it; the player throws
    the old OnionWorks away: user 2026-12-10, so leaving it there would lose it) and the check + the result name it
  - the unpacked game only when it is complete (finished notes + the number of files), else this version unpacks it again
  - from the cache only the slow-to-make pictures and models, each file checked (a whole PNG / JPG / GLB, not empty or cut off); the lists and
    indexes stay behind and are made again by this version - that is where buggy versions kept their mistakes (Windows beta 2/3: every
    picture on the 'broken' list, a 'map pictures done' note with none made, empty object lists)
Nothing in this folder is overwritten: a file this version already made (a fresh cache file) stays, the old one is left where it was.

  check(folder)  -> what the old folder holds (version, mods, maps, unpacked game) or {'ok': False, 'problem': ...}
  start(folder)  -> moves in a background thread; job() for the progress
"""
import json, os, shutil, threading, time
from pathlib import Path

from . import config

PARTS = ('game', 'hacks', 'projects', 'builds', 'cache', 'release', 'trash')      # the player's own folders inside map-editor (config.DATA)
CACHE_KEEP = ('glb', 'tex', 'icons', 'mappics')                     # cache folders worth bringing: made by the slow export tool
MIN_LEGACY, MIN_ASSETS = 140000, 66000                                            # a complete v1.1.1 unpack: 143212 / 66742 files
MOD_FOLDER_KEYS = ('install_kind', 'install_dir', 'install_name', 'ryujinx', 'ryujinx_mods')   # where mods go: not taken over, chosen again
ASIDE = 'damaged-from-update'                                                     # map-editor/<this>: damaged mods / maps, kept but not opened
JOB = {'running': False, 'done': 0, 'total': 0, 'step': '', 'error': None, 'finished': False, 'moved': [], 'notes': []}


def _good_file(f):
    """a cache picture / model that is whole: right start, right end, not empty (a cut-off export or a 0-byte file stays behind)"""
    try:
        n = f.stat().st_size
        if n < 16:
            return False
        with open(f, 'rb') as fh:
            head = fh.read(12)
            fh.seek(-12, 2)
            tail = fh.read(12)
        x = f.suffix.lower()
        if x == '.png':
            return head[:8] == b'\x89PNG\r\n\x1a\n' and b'IEND' in tail
        if x in ('.jpg', '.jpeg'):
            return head[:2] == b'\xff\xd8' and tail.rstrip(b'\x00')[-2:] == b'\xff\xd9'
        if x == '.glb':
            return head[:4] == b'glTF' and int.from_bytes(head[8:12], 'little') == n
        if x == '.json':
            json.load(open(f)); return n > 4
        return False                                   # anything else in these folders (.part leftovers, notes): made again
    except Exception:
        return False


def _damaged(ed):
    """[(folder, plain name)] of the mods / maps in an old map-editor whose hack.json / project.json can not be read"""
    out = []
    for hj in sorted((ed / 'hacks').glob('*/hack.json')):
        if _bad_json([hj]):
            out.append((hj.parent, 'mod "%s"' % hj.parent.name)); continue
        for pj in sorted(hj.parent.glob('maps/*/project.json')):
            if _bad_json([pj]):
                out.append((pj.parent, 'map "%s" (in mod "%s")' % (pj.parent.name, hj.parent.name)))
    for pj in sorted((ed / 'projects').glob('*/project.json')):
        if _bad_json([pj]):
            out.append((pj.parent, 'map "%s"' % pj.parent.name))
    return out


def _bad_json(files):
    out = []
    for f in files:
        try:
            json.load(open(f))
        except Exception:
            out.append(f)
    return out


def _editor_of(folder):
    """the old map-editor folder inside what the player picked (the OnionWorks folder, map-editor itself, or the Mac app inside it)"""
    p = Path(folder).expanduser()
    if p.suffix == '.app':
        p = p.parent
    for cand in (p / 'map-editor', p, p.parent / 'map-editor'):
        if (cand / 'backend').is_dir() and (cand / 'ui').is_dir():
            return cand.resolve()
    return None


def _version(ed):
    try:
        return json.load(open(ed / 'app' / 'package.json')).get('version') or '?'
    except Exception:
        return '?'


def _unpacked(ed):
    g = ed / 'game'
    return (g / 'legacy111' / '.p4-done').exists() and (g / 'assets_json' / '.p4-done').exists()


def check(folder):
    if not folder:
        return {'ok': False, 'problem': 'no folder chosen'}
    ed = _editor_of(folder)
    if ed is None:
        return {'ok': False, 'problem': 'This is not an OnionWorks folder. Choose the folder of your older OnionWorks (the one with map-editor inside).'}
    me = config.EDITOR.resolve()
    if ed == me:
        return {'ok': False, 'problem': 'That is this OnionWorks itself. Choose the folder of your older OnionWorks.'}
    hacks = sorted(d.name for d in (ed / 'hacks').iterdir() if (d / 'hack.json').exists()) if (ed / 'hacks').is_dir() else []
    maps = [d for d in (ed / 'projects').iterdir() if d.is_dir()] if (ed / 'projects').is_dir() else []
    maps += [d for h in hacks for d in (ed / 'hacks' / h / 'maps').glob('*') if d.is_dir()]
    game = _unpacked(ed)
    game_full = game and _count(ed / 'game' / 'legacy111') >= MIN_LEGACY and _count(ed / 'game' / 'assets_json') >= MIN_ASSETS   # a few seconds
    settings = (ed / 'settings.json').exists()
    dmg = _damaged(ed)
    broken = [name for _, name in dmg]
    bad = {d for d, _ in dmg}                        # the counts name only what really comes over
    hacks = [h for h in hacks if ed / 'hacks' / h not in bad]
    maps = [d for d in maps if d not in bad and d.parent.parent not in bad]
    if not (hacks or maps or game or settings):
        return {'ok': False, 'problem': 'This older OnionWorks has nothing to bring along (no mods, maps, settings or unpacked game).'}
    try:
        same = os.stat(ed).st_dev == os.stat(me).st_dev
    except OSError:
        same = False
    stays = []                                       # settings folders inside the old OnionWorks folder that are not moved
    try:
        for k, v in json.load(open(ed / 'settings.json')).items():
            if k in ('ue_root', 'game_paks', 'apex', 'exefs') and v:
                try:
                    rel = Path(str(v)).resolve().relative_to(ed.parent.resolve())
                except (ValueError, OSError, RuntimeError):
                    continue
                if not (rel.parts and rel.parts[0] == ed.name and len(rel.parts) > 1 and rel.parts[1] in PARTS):
                    stays.append(str(v))
    except Exception:
        pass
    return {'ok': True, 'editor': str(ed), 'version': _version(ed), 'mods': hacks, 'maps': len(maps), 'game': game, 'settings': settings,
            'gameFull': game_full, 'sameDrive': same, 'gameHere': _unpacked(me), 'stays': stays, 'broken': broken}


def job():
    return dict(JOB)


def start(folder):
    c = check(folder)
    if not c['ok']:
        raise ValueError(c['problem'])
    if JOB['running']:
        return job()
    JOB.update(running=True, done=0, total=0, step='start', error=None, finished=False, moved=[], notes=[])
    threading.Thread(target=_run, args=(Path(c['editor']),), daemon=True).start()
    return job()


def _count(p):
    if p.is_file():
        return 1
    return sum(len(fs) for _, _, fs in os.walk(p))


def _move(src, dst, same):
    """src -> dst (dst does not exist): renamed on the same drive, else copied file by file (counted) and the old copy removed afterwards"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if same:
        os.replace(src, dst)
        JOB['done'] += 1
        return
    if src.is_file():
        shutil.copy2(src, dst); os.remove(src); JOB['done'] += 1
        return
    def cp(a, b):
        shutil.copy2(a, b); JOB['done'] += 1
    shutil.copytree(src, dst, copy_function=cp)
    shutil.rmtree(src, ignore_errors=True)


def _move_part(src, dst, same, skip):
    """like _move / _merge, but the folders in skip (damaged mods / maps) stay where they are"""
    if src in skip:
        return
    if not any(s == src or src in s.parents for s in skip):
        if not dst.exists():
            _move(src, dst, same)
        elif src.is_dir() and dst.is_dir():
            _merge(src, dst, same)
        return
    dst.mkdir(parents=True, exist_ok=True)
    for s in sorted(src.iterdir()):
        _move_part(s, dst / s.name, same, skip)


def _merge(src, dst, same):
    """a folder into a folder that already exists here: what this version does not have yet is moved, what it has stays (never overwritten)"""
    for s in sorted(src.iterdir()):
        d = dst / s.name
        if not d.exists():
            _move(s, d, same)
        elif s.is_dir() and d.is_dir():
            _merge(s, d, same)


def _run(old):
    me = config.EDITOR
    try:
        same = os.stat(old).st_dev == os.stat(me).st_dev
        parts = [p for p in PARTS if (old / p).exists()]
        if 'game' in parts and not _unpacked(me):
            JOB['step'] = 'checking the unpacked game'
            nl, na = _count(old / 'game' / 'legacy111'), _count(old / 'game' / 'assets_json')
            if not _unpacked(old) or nl < MIN_LEGACY or na < MIN_ASSETS:
                parts.remove('game')
                JOB['notes'].append('The unpacked game of the older OnionWorks is not complete (%d + %d files): press Set up to unpack it again.' % (nl, na))
        elif 'game' in parts:
            parts.remove('game')                                       # this one is unpacked already: keep it
        if 'cache' in parts:
            parts.remove('cache')                                      # only its checked pictures and models (_bring_cache)
            cache_files = [f for d in CACHE_KEEP if (old / 'cache' / d).is_dir() for f in (old / 'cache' / d).rglob('*') if f.is_file()]
        else:
            cache_files = []
        # settings: taken over; a path into a part that moves (old map-editor/game/...) follows it, every other path stays as it is
        old_set = {}
        try:
            old_set = json.load(open(old / 'settings.json'))
        except Exception:
            pass
        new_set = {}
        for k, v in old_set.items():
            if k in MOD_FOLDER_KEYS:
                continue                                               # the mod folder is chosen again in this version's setup
            try:
                rel = Path(str(v)).resolve().relative_to(old.resolve())
                new_set[k] = str(me / rel) if rel.parts and rel.parts[0] in PARTS else v
            except (ValueError, OSError, RuntimeError, TypeError):
                new_set[k] = v
        JOB.update(step='counting', total=0)
        JOB['total'] = (len(parts) if same else sum(_count(old / p) for p in parts)) + len(cache_files)
        JOB['step'] = 'moving'
        damaged = _damaged(old)
        skip = {d for d, _ in damaged}
        for p in parts:
            src, dst = old / p, me / p
            if dst.exists() and p == 'game':
                shutil.rmtree(dst, ignore_errors=True)                # a half unpacked game here: the old complete one replaces it
            _move_part(src, dst, same, skip)
            JOB['moved'].append(p)
        if damaged:
            for d, _ in damaged:                                       # kept, not lost when the old OnionWorks is thrown away
                dst = me / ASIDE / d.relative_to(old)
                if d.exists() and not dst.exists():
                    _move(d, dst, same)
            JOB['notes'].append('Damaged, so the editor does not open them: %s. They are kept in the folder "%s" of this OnionWorks (map-editor/%s).'
                                % (', '.join(n for _, n in damaged), ASIDE, ASIDE))
            print('[update] damaged, put aside in %s: %s' % (ASIDE, ', '.join(n for _, n in damaged)), flush=True)
        if cache_files:
            JOB['step'] = 'pictures and models'
            kept = skipped = 0
            for f in cache_files:
                d = me / 'cache' / f.relative_to(old / 'cache')
                if not d.exists() and _good_file(f):
                    d.parent.mkdir(parents=True, exist_ok=True)
                    if same:
                        os.replace(f, d)
                    else:
                        shutil.copy2(f, d)
                    kept += 1
                else:
                    skipped += 1
                JOB['done'] += 1
            JOB['moved'].append('pictures and models')
            if skipped:
                JOB['notes'].append('%d saved pictures / models were not whole or not needed: they are made again.' % skipped)
            print('[update] pictures and models: %d brought, %d left behind' % (kept, skipped), flush=True)
        if old_set:
            cur = dict(config.SETTINGS)
            merged = dict(new_set); merged.update(cur)                # what this version was already told wins; the rest comes from the old one
            config.SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = config.SETTINGS_FILE.with_suffix('.tmp')
            tmp.write_text(json.dumps(merged, indent=1)); tmp.replace(config.SETTINGS_FILE)
            config.SETTINGS.clear(); config.SETTINGS.update(merged)
            JOB['moved'].append('settings')
        (me / 'cache').mkdir(parents=True, exist_ok=True)
        (me / 'cache' / 'brought-from.txt').write_text('%s  %s (OnionWorks %s)\n' % (time.strftime('%Y-%m-%d %H:%M'), old, _version(old)))
        JOB.update(step='done', finished=True)
        print('[update] brought along from %s: %s' % (old, ', '.join(JOB['moved'])), flush=True)
    except PermissionError as e:
        JOB['error'] = 'A file of the older OnionWorks is in use. Close the older OnionWorks and press Bring them over again (what was brought over stays). (%s)' % e
        print('[update] bringing files along failed: %s' % e, flush=True)
    except Exception as e:
        JOB['error'] = str(e)
        print('[update] bringing files along failed: %s' % e, flush=True)
    finally:
        JOB['running'] = False
