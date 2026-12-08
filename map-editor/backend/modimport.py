"""Open a game map or an existing mod as an editable project.

  open_game_map(name, map_id)        every placement of the map (all AP_* files) becomes an editable entity that remembers its original
                                     entry (props._source), plus the map's own nav links (read from its baked navigation) as reference
  scan_mod(path)                     a mod folder / zip / .pak / .utoc: converts its containers to plain files and lists the maps it changes
  import_mod(name, path, map_id)     like open_game_map, but the mod's placement files win over the game's

The project is written in 'edit' mode: the build REPLACES the map's placement lists with the project's entities, and untouched imported
entities are written back byte-identical (exact original entry, transform and id)."""
import json, os, re, shutil, subprocess, tempfile, time, zipfile
from pathlib import Path
from . import config, gameindex, project as PRJ, placements as PL

GAME_PAKS = config.GAME_PAKS      # global.utoc of the game is needed to convert a mod's containers


def _vec(v):
    return [float(x) for x in v.values[:3]]


def _summary(item):
    """editor entity fields from a placement entry (p4kit struct)"""
    import math
    cls = str(PL._prop(item, 'SoftRefActorClass').value.asset)
    tr = PL._prop(item, 'Transform').value
    q = PL._prop(tr, 'Rotation').value.values
    pos = _vec(PL._prop(tr, 'Translation').value)
    sc = _vec(PL._prop(tr, 'Scale3D').value)
    x, y, z, w = q
    pitch, yaw, roll = PL.quat_to_rot([x, y, z, w])
    tilt = [round(pitch, 3), round(roll, 3)] if abs(pitch) > 0.05 or abs(roll) > 0.05 else None     # pins on paper bags, tilted fans
    gi = PL._prop(item, 'GenerateInfo').value
    ri = PL._prop(item, 'RebirthInfo').value
    g = lambda st, n, d=None: (lambda p: getattr(p.value, 'text', p.value))(PL._prop(st, n)) if _has(st, n) else d
    return {'cls': cls, 'pos': pos, 'yaw': round(yaw, 3), 'tilt': tilt, 'scale': sc, 'num': int(g(gi, 'GenerateNum', 1) or 1), 'radius': float(g(gi, 'GenerateRadius', 0.0) or 0.0),
            'activity': str(g(ri, 'ActivityTime', 'EActivityTime::Allday')), 'rebirth': str(g(ri, 'RebirthType', 'ERebirthType::NoRebirth')),
            'night': bool(len(PL._prop(ri, 'BirthCond').value.items)) if _has(ri, 'BirthCond') else False, 'nightPattern': _night_pattern(ri)}


def _night_pattern(ri):
    """CondInt of the NightAdventurePattern birth condition (which of the area's night expeditions spawns it), None when there is none"""
    if not _has(ri, 'BirthCond'):
        return None
    for c in PL._prop(ri, 'BirthCond').value.items:
        try:
            if 'NightAdventurePattern' in str(getattr(PL._prop(c, 'Condition').value, 'text', '')):
                return int(PL._prop(c, 'CondInt').value)
        except (KeyError, StopIteration, TypeError, ValueError):
            continue
    return None


def _has(st, n):
    try:
        PL._prop(st, n)
        return True
    except (KeyError, StopIteration):
        return False


def _entities_from_files(files, map_id, project, log):
    """files: {AP file name: (path to .uasset, source dict maker)} -> entities"""
    from . import library
    ents = []
    for name, (path, mk) in sorted(files.items()):
        if name.startswith('APL_'):
            continue
        suffix = name.split('_P_', 1)[1] if '_P_' in name else name.rsplit('_', 1)[-1]
        try:
            items = PL._gen_list_prop(PL._load(path)).value.items
        except Exception as ex:
            log('  %s skipped: %s' % (name, ex)); continue
        for i, it in enumerate(items):
            try:
                s = _summary(it)
            except Exception as ex:
                log('  %s #%d skipped: %s' % (name, i, ex)); continue
            short = gameindex.short_name(s['cls'])
            cat = gameindex.category_of(s['cls'])[0]
            ents.append({'id': '%s_%d_%s' % (suffix, i, re.sub(r'[^a-z0-9]', '', short.lower())[:12]), 'kind': 'game', 'cls': s['cls'], 'name': library.display_name(short, cat),
                         'category': cat, 'pos': s['pos'], 'yaw': s['yaw'], 'scale': s['scale'], **({'tilt': s['tilt']} if s['tilt'] else {}),
                         'props': {'num': s['num'], 'radius': s['radius'], 'activity': s['activity'], 'rebirth': s['rebirth'],
                                   'birthCond': ['NightAdventurePattern'] if s['night'] else [], 'notes': '', '_apFile': suffix,
                                   **({'nightMission': s['nightPattern']} if s['nightPattern'] is not None else {}),
                                   '_source': mk(i), '_orig': {'pos': s['pos'], 'yaw': s['yaw'], 'scale': s['scale'], **({'tilt': s['tilt']} if s['tilt'] else {})}}})
        log('  %s: %d objects' % (name, len(items)))
    return ents


def _game_links(map_id, level_path=None):
    """the map's baked nav links (Pikmin agent), as read-only reference lines"""
    from . import navtiles as NT
    from p4kit.uasset import Package
    base = map_id.rstrip('/').split('/')[-1]
    path = level_path or (config.LEGACY / 'Carrot4/Content/Carrot4/Maps' / map_id / (base + '_P.umap'))
    if not Path(path).exists():
        return []
    try:
        areas = NT.area_table(map_id)
    except Exception:
        areas = {}
    pkg = Package.load(path).parse_exports()
    out = []
    for e in pkg.exports:
        nm = str(e['name'])
        if nm.startswith('RecastNavMeshPikmin') and 'Hero' not in nm and e['body'].raw is None:
            ids = {v: k for k, v in (areas.get(nm) or {}).items()}
            inv = {cls: kind for kind, (cls, _) in NT.KINDS.items() if kind != 'jump'}
            seen = set()
            for l in NT.links(e['body'].tail):
                cls = ids.get(l['area'], 'NavArea_Default')
                key = tuple(round(v) for v in l['a'] + l['b'])
                if key in seen:                       # the same link is stored in every tile layer that holds its start
                    continue
                seen.add(key)
                out.append({'a': [round(v, 1) for v in l['a']], 'b': [round(v, 1) for v in l['b']], 'kind': inv.get(cls, 'walk'), 'area': cls, 'bidir': l['bidir']})
            break
    return out


def game_floor(map_id, level_path=None):
    """where the Pikmin can walk on a game map: the floor of its baked navmesh (Pikmin agent), per area class -> {cls: [triangle xyz ...]}"""
    from . import navtiles as NT
    from p4kit.uasset import Package
    base = map_id.rstrip('/').split('/')[-1]
    path = level_path or (config.LEGACY / 'Carrot4/Content/Carrot4/Maps' / map_id / (base + '_P.umap'))
    if not Path(path).exists():
        return {}
    try:
        areas = NT.area_table(map_id)
    except Exception:
        areas = {}
    pkg = Package.load(path).parse_exports()
    for e in pkg.exports:
        nm = str(e['name'])
        if nm.startswith('RecastNavMeshPikmin') and 'Hero' not in nm and e['body'].raw is None:
            ids = {v: k for k, v in (areas.get(nm) or {}).items()}
            return {ids.get(a, 'area %d' % a): tris for a, tris in NT.floor(e['body'].tail).items()}
    return {}


def _new_project(name, map_id, title):
    if config.project_dir(name).exists():
        raise ValueError('a project named "%s" already exists' % name)
    PRJ.create(name, n=129, cell=100.0)
    proj = PRJ.load_json(name)
    proj['terrain']['hidden'] = True                 # the game map's own geometry is shown instead (Game maps > Show map geometry)
    kind = 'cave' if 'Madori/' in map_id else 'area'
    proj['slot'] = {'kind': kind, 'map': map_id, 'append': False, 'edit': True}
    proj['baseMap'] = map_id
    proj['entities'] = []
    proj['notes'] = title
    return proj


def _fit(proj):
    xs = [e['pos'][0] for e in proj['entities']] or [0.0]
    ys = [e['pos'][1] for e in proj['entities']] or [0.0]
    ext = max(max(xs) - min(xs), max(ys) - min(ys), 2000.0) * 1.15
    n = proj['terrain']['n']
    proj['terrain']['cell'] = cell = round(ext / (n - 1), 1)
    proj['terrain']['origin'] = [(min(xs) + max(xs)) / 2 - (n - 1) * cell / 2, (min(ys) + max(ys)) / 2 - (n - 1) * cell / 2]


# a game map can hold several games, one placement list (APL_<map>_P[_X]) each: the main game (overworld areas: day + night together, the game
# picks by ActivityTime / night pattern), Olimar's Shipwreck Tale (_Hero) and, on Dandori Battle arenas, the second battle list (_LVS, update 1.1).
# A project can hold one of them; the other lists' files stay untouched. Files a side list shares with the main list (Sound) stay with the main game.
MODES = {'day': 'Day', 'night': 'Night', 'main': 'Main game', 'hero': "Olimar's Shipwreck Tale", 'lvs': 'Second battle list (LVS)', 'demo': 'Cutscene objects'}
_is_demo = lambda x: x.replace('_C4Upd110', '').split('_')[0] == 'Demo' or x.replace('_C4Upd110', '').startswith('Hero_Demo')   # cutscene-only actors (user 2026-10-19: not in the day map)


def file_suffix(stem):
    return stem.split('_P_', 1)[1] if '_P_' in stem else stem.rsplit('_', 1)[-1]


def _lists(map_id):
    """{'main' | 'hero' | 'lvs' | other: set of AP file suffixes} read from the map's APL_* files (the game's own lists)"""
    mdir = config.LEGACY / 'Carrot4/Content/Carrot4/Maps' / map_id / 'ActorPlacementInfo'
    base = map_id.rstrip('/').split('/')[-1]
    out = {}
    for f in sorted(mdir.glob('APL_*.uasset')):
        tail = f.stem[len('APL_%s_P' % base):].lstrip('_')
        key = {'': 'main', 'Hero': 'hero', 'LVS': 'lvs'}.get(tail, tail.lower())
        out[key] = {m.decode() for m in re.findall(rb'AP_' + re.escape(base.encode()) + rb'_P_(\w+?)(?=\x00)', f.read_bytes())}
    return out


def mode_files(map_id, mode):
    """the AP file suffixes a project of this mode owns (None = all files)"""
    if not mode:
        return None
    L = _lists(map_id)
    main = L.get('main', set())
    if mode == 'demo':
        return {x for lst in L.values() for x in lst if _is_demo(x)}
    if mode == 'day':
        return {x for x in main if not x.replace('_C4Upd110', '').endswith('_Night') and not _is_demo(x)}
    if mode == 'night':
        return {x for x in main if not x.replace('_C4Upd110', '').endswith('_Day') and not _is_demo(x)}
    if mode == 'main':
        return {x for x in main if not _is_demo(x)}
    if mode in L:
        return {x for x in L[mode] - main if not _is_demo(x)}
    raise ValueError('unknown mode ' + str(mode))


def file_in_mode(suffix, mode, map_id='Main/Area/Area001'):
    return mode is None or suffix in mode_files(map_id, mode)


def modes_of(map_id):
    """the games a map holds: ['day', 'night', 'hero'] for most overworld areas, ['main', 'hero'] for the Rescue Command Post,
    ['main', 'lvs'] for Dandori Battle arenas, [] when there is only one"""
    L = _lists(map_id)
    has_demo = any(_is_demo(x) for lst in L.values() for x in lst)
    if len(L) <= 1 and not any(x.replace('_C4Upd110', '').endswith('_Night') for x in L.get('main', ())):
        return ['main', 'demo'] if has_demo else []                # caves etc.: the cutscene objects can still be kept apart
    out = ['day', 'night'] if any(x.replace('_C4Upd110', '').endswith('_Night') for x in L.get('main', ())) else ['main']
    out += [k for k in ('hero', 'lvs') if k in L and L[k] - L.get('main', set())]
    if any(_is_demo(x) for lst in L.values() for x in lst):
        out.append('demo')
    return out


def open_game_map(name, map_id, log=print, mode=None):
    """new project that edits a game map: all of its objects (or one mode: day / night / hero), editable, written back exactly when untouched"""
    if mode and mode not in modes_of(map_id):
        raise ValueError('%s has no %s mode' % (map_id, mode))
    proj = _new_project(name, map_id, '')     # (2026-12-08: no 'Edit of the game map Main/Area/...' note - the notes are the player's)
    mdir = config.LEGACY / 'Carrot4/Content/Carrot4/Maps' / map_id / 'ActorPlacementInfo'
    own = mode_files(map_id, mode)
    files = {f.stem: (f, (lambda fn: lambda i: {'map': map_id, 'file': fn, 'index': i})(f.stem)) for f in sorted(mdir.glob('AP_*.uasset'))
             if own is None or file_suffix(f.stem) in own}
    if mode:
        proj['slot']['mode'] = mode
        proj['slot']['files'] = sorted(file_suffix(k) for k in files)          # the placement files this project owns; the rest stay as in the game
    proj['entities'] = _entities_from_files(files, map_id, name, log)
    proj['gameLinks'] = _game_links(map_id)
    _fit(proj)
    PRJ.save_json(name, proj)
    log('project "%s": %d objects, %d existing waypoints of the map (shown as reference)' % (name, len(proj['entities']), len(proj['gameLinks'])))
    return {'project': name, 'entities': len(proj['entities']), 'links': len(proj['gameLinks'])}


# ------------------------------------------------------------------------------------------------ mods
def _find_containers(root: Path):
    return sorted(root.rglob('*.utoc')), sorted(p for p in root.rglob('*.pak'))


def _link(src: Path, dst: Path, log):
    """the file in another folder without copying it: a symlink, on Windows (no symlinks without admin rights / Developer Mode) a hard link
    (same drive), else a copy (the game's 7.5 GB container: slow, logged)"""
    try:
        dst.symlink_to(src)
        return
    except OSError:
        pass
    try:
        os.link(src, dst)
        return
    except OSError:
        pass
    if src.stat().st_size > 200_000_000:
        log('  copying %s (%.1f GB) - put the work folder on the same drive as the game files to skip this' % (src.name, src.stat().st_size / 1e9))
    shutil.copy2(src, dst)


UNPACK_FAILED = []                                              # files the last _unpack could not convert (the importers report them)


def _unpack(src: Path, out: Path, log):
    """mod (folder, zip, .pak, .utoc) -> plain legacy files under out"""
    UNPACK_FAILED.clear()
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    tmps = []                                                   # converted copies of containers (zenfix), removed at the end
    try:
        if src.is_file() and src.suffix.lower() == '.zip':
            with zipfile.ZipFile(src) as z:
                for m in z.namelist():
                    if m.startswith('/') or '..' in Path(m).parts:
                        raise ValueError('unsafe path in zip: ' + m)
                z.extractall(tmp / 'zip')
            root = tmp / 'zip'
        elif src.is_file():
            root = src.parent
        else:
            root = src
        utocs, paks = _find_containers(root)
        if src.is_file() and src.suffix.lower() in ('.utoc', '.pak'):
            utocs = [src.with_suffix('.utoc')] if src.with_suffix('.utoc').exists() else []
            paks = [src] if src.suffix.lower() == '.pak' else []
        n = 0
        for u in utocs:
            if not u.with_suffix('.ucas').exists():
                continue
            # packed with another tool (container format PartitionSize, e.g. Plucked): converted into a readable copy first (backend/zenfix.py)
            from . import zenfix
            u, ztmp = zenfix.prepare(u, log)
            if ztmp:
                tmps.append(ztmp)
            lst = subprocess.run([str(config.RETOC), 'list', '--path', str(u)], capture_output=True, text=True).stdout
            stems = sorted({re.sub(r'\.[^.]+$', '', l.split()[-1].split('/')[-1]) for l in lst.splitlines() if l.strip() and '/Content/' in l})
            d = tmp / ('in_%d' % n); d.mkdir()
            for f in ('global.utoc', 'global.ucas', 'Carrot4-Switch.utoc', 'Carrot4-Switch.ucas'):      # the game's containers resolve the mod's imports;
                if not (GAME_PAKS / f).exists():                                                             # the mod's own copy of a file wins
                    raise RuntimeError('the game\'s container is missing: %s' % (GAME_PAKS / f))
                _link(GAME_PAKS / f, d / f, log)
            _link(u.resolve(), d / u.name, log)
            _link(u.with_suffix('.ucas').resolve(), d / u.with_suffix('.ucas').name, log)
            ok, failed = 0, []
            prog = getattr(log, 'progress', None)               # the import's progress bar (server.start_job): converting is most of the time
            conv = lambda st: subprocess.run([str(config.RETOC), 'to-legacy', '--version', 'UE4_26', '--no-shaders', '-f', '/%s.' % st, str(d), str(out)],
                                             capture_output=True, text=True)
            for k, st in enumerate(stems):
                if prog and k % 5 == 0:
                    prog(10 + 75 * k / max(len(stems), 1), 'converting the mod\'s files: %d of %d' % (k, len(stems)))
                p = conv(st)
                if p.returncode == 0 and 'Extracted' in (p.stdout + p.stderr):
                    ok += 1
                else:
                    failed.append(st)
            # one more try for each that failed (2026-11-10: an import running next to another one / a short drive drop-out left 209 of 685 files out,
            # the mod's level among them, and the import went on as if it were complete)
            still = []
            for st in failed:
                p = conv(st)
                if p.returncode == 0 and 'Extracted' in (p.stdout + p.stderr):
                    ok += 1
                else:
                    still.append(st)
                    log('  %s: could not convert %s' % (u.name, st))
            UNPACK_FAILED.extend(still)
            log('  %s: %d of %d files converted%s' % (u.name, ok, len(stems), '' if not still else '  !! %d NOT converted (see above)' % len(still)))
            n += 1
        from .treasures import REPAK
        for pk in paks:
            if pk.with_suffix('.utoc').exists() and pk.stat().st_size < 4096:
                continue                                           # the small companion .pak of an IoStore container
            p = subprocess.run([str(REPAK), 'unpack', '-o', str(out), str(pk)], capture_output=True, text=True)
            if p.returncode:
                log('  %s: %s' % (pk.name, (p.stderr or p.stdout).strip()[-200:]))
            else:
                log('  %s: unpacked' % pk.name); n += 1
        if not n:
            raise ValueError('no game containers (.utoc/.ucas or .pak) found in ' + str(src))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        for t in tmps:
            shutil.rmtree(t, ignore_errors=True)


def scan_mod(path, log=print):
    """lists the maps whose placements / levels a mod changes (converted into the scratch area of the cache)"""
    src = Path(path).expanduser()
    if not src.exists():
        raise FileNotFoundError(str(src))
    from . import tsuchi                                        # a tsuchi mod (instructions for the tsuchi loader): its own importer
    if tsuchi.is_tsuchi(src):
        return tsuchi.scan(src, log)
    work = config.CACHE / 'modscan' / re.sub(r'[^A-Za-z0-9_.-]', '_', src.name)
    if work.exists():
        shutil.rmtree(work)
    _unpack(src, work, log)
    maps = {}
    for f in work.rglob('*.uasset'):
        rel = f.relative_to(work).as_posix()
        m = re.search(r'Content/Carrot4/Maps/(.+)/ActorPlacementInfo/(AP_[^/]+)\.uasset$', rel)
        if m:
            maps.setdefault(m.group(1), {'id': m.group(1), 'ap': [], 'level': False})['ap'].append(m.group(2))
    for f in work.rglob('*_P.umap'):
        rel = f.relative_to(work).as_posix()
        m = re.search(r'Content/Carrot4/Maps/(.+)/[^/]+_P\.umap$', rel)
        if m:
            maps.setdefault(m.group(1), {'id': m.group(1), 'ap': [], 'level': False})['level'] = True
    other = sum(1 for f in work.rglob('*.uasset') if '/Maps/' not in f.as_posix())
    names = {m['id']: m['name'] for m in gameindex.list_maps()}
    out = [dict(v, name=names.get(k, k.split('/')[-1])) for k, v in sorted(maps.items())]
    return {'path': str(src), 'work': str(work), 'maps': out, 'otherAssets': other}


def import_mod(name, path, map_id, log=print):
    """new project from a mod's version of a map (the mod's placement files, the game's for files the mod does not change)"""
    from . import tsuchi
    if tsuchi.is_tsuchi(Path(path).expanduser()):
        return tsuchi.import_map(name, path, map_id, log)
    info = scan_mod(path, log)
    work = Path(info['work'])
    from . import shaderstore                             # a mod with a shader library of its own: kept in work folder/shaders/<mod>
    shaderstore.save(work, Path(path).name, Path(path).name, None, log)
    if not any(m['id'] == map_id for m in info['maps']):
        raise ValueError('the mod does not change ' + map_id)
    proj = _new_project(name, map_id, 'Imported from the mod ' + Path(path).name)
    dst = config.project_dir(name) / 'imported' / time.strftime('%Y%m%d-%H%M%S')
    mrel = 'Carrot4/Content/Carrot4/Maps/%s' % map_id
    shutil.copytree(work / mrel, dst / mrel)
    files = {}
    gdir = config.LEGACY / mrel / 'ActorPlacementInfo'
    for f in sorted(gdir.glob('AP_*.uasset')):
        files[f.stem] = (f, (lambda fn: lambda i: {'map': map_id, 'file': fn, 'index': i})(f.stem))
    for f in sorted((dst / mrel / 'ActorPlacementInfo').glob('AP_*.uasset')):
        rel = f.relative_to(config.project_dir(name)).as_posix()
        files[f.stem] = (f, (lambda r: lambda i: {'path': r, 'index': i, 'map': map_id})(rel))
    proj['entities'] = _entities_from_files(files, map_id, name, log)
    base = map_id.rstrip('/').split('/')[-1]
    lvl = dst / mrel / (base + '_P.umap')
    vanilla = _game_links(map_id)
    if lvl.exists():                                  # links the mod added to the game's navigation become editable waypoints again
        vk = {tuple(round(v) for v in l['a'] + l['b']) for l in vanilla}
        mine = [l for l in _game_links(map_id, lvl) if tuple(round(v) for v in l['a'] + l['b']) not in vk]
        proj['navlinks'] = [{'id': 'm%d' % i, 'type': l['kind'], 'a': l['a'], 'b': l['b'], 'bidir': l['bidir']} for i, l in enumerate(mine)]
        if mine:
            log('  %d waypoints added by the mod' % len(mine))
    proj['gameLinks'] = vanilla
    _fit(proj)
    proj['importedFrom'] = {'path': str(path), 'at': time.strftime('%F %T'), 'files': sorted(info['maps'][0]['ap']) if info['maps'] else []}
    PRJ.save_json(name, proj)
    log('project "%s" from %s: %d objects' % (name, Path(path).name, len(proj['entities'])))
    if info['otherAssets']:
        log('  note: the mod also changes %d other game files (data tables, models ...); only its map placements were imported' % info['otherAssets'])
    return {'project': name, 'entities': len(proj['entities']), 'otherAssets': info['otherAssets']}


def installed_mods():
    """mod folders in the Ryujinx mods directory (to pick from)"""
    d = config.RYUJINX_MODS
    if not d.exists():
        return []
    return [{'name': p.name, 'path': str(p)} for p in sorted(d.iterdir()) if p.is_dir()]


def new_data_project(name, log=print):
    """a project for game-wide changes only (quests, enemies, Pikmin, dialogue, data tables): no map, no terrain shown"""
    if config.project_dir(name).exists():
        raise ValueError('a project named "%s" already exists' % name)
    PRJ.create(name, n=129, cell=100.0)
    proj = PRJ.load_json(name)
    proj['terrain']['hidden'] = True
    proj['slot'] = {'kind': None, 'map': None, 'dataOnly': True}
    proj['notes'] = 'Game changes only (quests, enemies, Pikmin, dialogue, tables)'
    PRJ.save_json(name, proj)
    return {'project': name}
