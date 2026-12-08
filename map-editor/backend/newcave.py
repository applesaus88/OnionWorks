"""New levels in their own slot (feature 61; reworked 2026-11-30, user: "make it so that players can make a new level and even say that the new
level is a duplicate from an old level or just an empty plane" + "in the world area I can connect a warp to the new level, if both my level as a
game level has the same warp the mod always get priority").

A project with proj['newEntry'] builds its floor as a NEW one-floor cave Cave9NN_F00 next to the game's caves (the game's level stays untouched):
  - map files: the built floor (the stage copy, falling back to the game's files of the source floor) renamed srcCave_Fxx -> Cave9NN_F00
    (same length: no offset in any file changes). Other floors the copy points at (a hole to floor 2 of the source cave) keep pointing at the
    game's cave, so a copied floor with a hole goes on into the game's next floor.
  - scenes: the game's own SD_Cave000 / SD_Cave000_F00 (parent, map, object count - nothing else) renamed into
    GameScene/Game/Cave/CaveArea900/SD_Cave9NN + CaveArea900/Cave9NN/SD_Cave9NN_F00, parent = SD_CaveArea<area> of the area whose warp leads
    there (Rescue Command Post when none does).
  - the game finds a level only in a list it fills from its asset registry, which no mod can add to: the code extra 'new-levels'
    (codemod/mods_src/new-levels.cpp) adds the scenes listed in rom:/newlevels/<mod>.txt (written here) to that list.
  - rows in the cave tables (cave info, item info, sound, drone base, radar, save thumbnails) copied from the source cave's rows; EVERY new
    level of the hack is written by every member (members write the same tables: the last one's file wins, so each carries all rows).
  - names: MapName + MapName_RadarMap text 'Cave9NN' (the project's menu name, else its name).
  - an entrance (GMadoriRuins copy) in the Rescue Command Post's update placement file only for new levels no warp of the hack leads to.
Ids Cave100-Cave999 (user 2026-12-05 "give all the different things the space 100-999"; before: Cave900-Cave999): same length as CaveNNN (the
rename must not shift any offset), above the game's last cave (Cave035; challenges / battles are CaveSP / CaveVS / CaveLVS)."""
import json, re, shutil, sys
from pathlib import Path
from . import config
from .placements import clone, _load, _gen_list_prop, _prop, unique_id

if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit.uasset import Package      # noqa: E402
from p4kit import patch as PATCH      # noqa: E402

C4 = 'Carrot4/Content/Carrot4/'
GS = C4 + 'GameScene/Game/Cave/'
SCENE_DIR = 'CaveArea900'                 # every new level's scenes (same length as CaveArea001 ... CaveArea500)
TEMPLATE = ('Cave000', 'CaveArea500')     # the game's scenes every new level is made from (they hold only parent, map and object count)
DEFAULT_AREA = 'Area500'                  # Rescue Command Post: where the build puts an entrance when no warp of the hack leads to the level
TABLES = [  # (table, which key to copy, property holding the scene name or None)
    ('Core/Cave/DT_UICaveInfo', 'cave', None),
    ('Core/UI/DT_UICaveInfoItem_2048_512_Table', 'cave', None),
    ('Core/Audio/DT_CaveSoundInfo', 'floor', None),
    ('Core/Camera/Parameter/DT_DroneBaseCoodinate', 'floor', None),
    ('Core/UI/DT_UIRadarTextureParameter', 'floor', 'SceneName'),
    ('Core/UI/DT_SaveLoadTexture', 'prefix', None),
]


def parse_slot(slot: str):
    m = re.match(r'Madori/Cave/(Cave\d{3})/(Cave\d{3})_(F\d{2})$', slot or '')
    if not m:
        raise ValueError('a new level needs a cave floor to start from (Madori/Cave/CaveNNN/CaveNNN_FNN), got %r' % slot)
    return m.group(1), m.group(3)


def new_id(proj) -> str:
    n = proj.get('build', {}).get('newCaveId') or proj.get('newCaveId') or 'Cave900'
    check_id(n)
    return n


FIRST, LAST = 100, 999                    # new level numbers: the same room for every kind of new level (user 2026-12-05)


_GAME_IDS = None


def game_ids():
    """every CaveNNN the game itself uses: its cave folders, its cave scenes and the keys of the cave tables a new level gets rows in
    (2026-12-05: DT_UICaveInfo has a leftover row 'Cave100' with no cave behind it - a new level there would get no row of its own)"""
    global _GAME_IDS
    if _GAME_IDS is None:
        out = set()
        for base in (config.LEGACY / (C4 + 'Maps/Madori/Cave'), config.LEGACY / (C4 + 'GameScene/Game/Cave')):
            if base.exists():
                for p in base.rglob('*'):
                    m = re.match(r'(?:SD_)?(Cave\d{3})(?![0-9])', p.name)
                    if m:
                        out.add(m.group(1))
        for rel, _, _ in TABLES:
            try:
                pkg = Package.load(config.LEGACY / (C4 + rel + '.uasset')).parse_exports()
                body = next(e['body'] for e in pkg.exports if getattr(e['body'], 'rows', None) is not None)
                out |= {m.group(1) for n, _ in body.rows for m in [re.match(r'(Cave\d{3})(?![0-9])', str(n))] if m}
            except Exception:
                pass
        _GAME_IDS = out
    return _GAME_IDS


def check_id(n):
    """a new level id: 'Cave' + 100..999 (three digits: the same length as the game's CaveNNN), not one the game uses"""
    if not (isinstance(n, str) and re.fullmatch(r'Cave\d{3}', n) and FIRST <= int(n[4:]) <= LAST):
        raise ValueError('a new level number must be Cave%d - Cave%d, not %r' % (FIRST, LAST, n))
    if n in game_ids():
        raise ValueError('%s is already used by the game itself: pick another number' % n)
    return n


def floor_no(proj) -> int:
    """which floor of its new cave this map is (0 = the first; user 2026-12-05 "let me chain things together even if they are different caves
    ... easily move floors around"): maps of one hack with the same number are the floors of one cave, in this order"""
    try:
        return max(0, int((proj.get('build') or {}).get('newFloor') or 0))
    except (TypeError, ValueError):
        return 0


def level_name(proj) -> str:
    """this map's own level name (CaveNNN_Fxx): its scene, its sound row, Test this level"""
    return '%s_F%02d' % (new_id(proj), floor_no(proj))


def entry_name(proj) -> str:
    """the name warps use: the first floor of the new cave"""
    return new_id(proj) + '_F00'


def is_new(proj) -> bool:
    return bool(proj.get('newEntry')) and 'Madori/Cave' in ((proj.get('slot') or {}).get('map') or '')


def taken_ids(skip=None):
    """ids used by the maps of every hack (two hacks enabled together must not share one) and by the game itself. A map that is in no hack
    (taken out of its hack, or its hack deleted) holds no number: it is free again (user 2026-12-05); it gets one back when it joins a hack"""
    out = set(game_ids())
    for d in config.all_project_dirs():
        if not (config.HACKS in d.parents and d.parent.name == 'maps'):
            continue
        try:
            p = json.load(open(d / 'project.json'))
        except Exception:
            continue
        if p.get('name') == skip or not p.get('newEntry'):
            continue
        out.add((p.get('build') or {}).get('newCaveId') or p.get('newCaveId') or 'Cave900')
    return out


def free_id(skip=None) -> str:
    used = taken_ids(skip)                # (includes the game's own CaveNNN)
    for k in range(FIRST, LAST + 1):
        if 'Cave%d' % k not in used:
            return 'Cave%d' % k
    raise RuntimeError('all %d new level numbers (Cave%d-Cave%d) are used' % (LAST - FIRST + 1, FIRST, LAST))


def area_dir(area) -> str:
    """'Main/Area/Area001' / 'Area001' -> 'CaveArea001' when the game has that cave group, else the Rescue Command Post's"""
    a = str(area or DEFAULT_AREA).split('/')[-1]
    d = 'Cave' + a
    return d if (config.LEGACY / (GS + 'SD_%s.uasset' % d)).exists() else 'Cave' + DEFAULT_AREA


def _counts(name, proj):
    """(treasures, lost Leaflings, first cave exit {level, arrive}) of one floor: placed, or carried by an enemy / container (its drop lists).
    The counts fill the cave's preview row (DT_UICaveInfo Otakara / Survivor: one number per floor); the game's own explore-rate counter is
    the floor's ActorPlacedNum file, which the build keeps in step with the placements anyway"""
    from . import gameindex, connections as CN
    from .logiccheck import _fields as LF
    try:
        cat = {c['cls']: c.get('category') for c in gameindex.build_catalog()}
    except Exception:
        cat = {}
    tr = sv = 0
    ex = None
    for e in proj.get('entities', []):
        if e.get('kind') != 'game' or not e.get('cls'):
            continue
        c = e['cls']
        if cat.get(c) == 'Treasure':
            tr += 1
        elif '/Survivor/' in c:
            sv += 1
        try:
            f = LF(name, e)
        except Exception:
            f = {}
        for v in f.values():
            if isinstance(v, str) and v.startswith('/Game/'):
                if cat.get(v) == 'Treasure':
                    tr += 1
                elif '/Survivor/' in v:
                    sv += 1
        if ex is None and 'DungeonExit' in c:
            try:
                g = CN._fields(name, e)
                if 'level' in g:
                    ex = {'level': g['level']['value'], 'arrive': (g.get('arrive') or {}).get('value')}
            except Exception:
                pass
    return tr, sv, ex


def describe(name, proj, area=None, warped=False, counts=True):
    """one floor of a new cave as the build passes it around ('floor' / 'index' / 'count' come from assign())"""
    tr, sv, ex = _counts(name, proj) if counts else (0, 0, None)
    return {'project': name, 'id': new_id(proj), 'slot': (proj.get('slot') or {}).get('map'), 'area': area or DEFAULT_AREA, 'warped': bool(warped),
            'title': proj.get('menuName') or name, 'floorNo': floor_no(proj), 'treasures': tr, 'survivors': sv, 'exit': ex}


def assign(levels):
    """the floors of every new cave in order: F00, F01 ... with no gaps whatever the stored numbers are (a floor taken out or moved: the
    build numbers them again); every floor knows its index and how many floors its cave has"""
    by = {}
    for lv in levels:
        by.setdefault(lv['id'], []).append(lv)
    for cid, fl in by.items():
        fl.sort(key=lambda x: (x.get('floorNo') or 0, x['project']))
        for i, lv in enumerate(fl):
            lv.update(floor='F%02d' % i, index=i, count=len(fl), first=fl[0]['project'])
    return levels


def wire(project, proj, lv, levels, log):
    """the build fixes the floor's ways out (user 2026-12-05 "the game fixes stuff in the background"): every hole (down portal) leads to the next
    floor of this cave, every cave exit goes where the first floor's exit goes. Edits on this build's copy of the project only."""
    from . import connections as CN
    fl = caves_of(levels).get(lv['id'], [lv])
    nxt = fl[lv['index'] + 1] if lv.get('index', 0) + 1 < len(fl) else None
    prv = fl[lv['index'] - 1] if lv.get('index', 0) > 0 else None
    back = fl[0].get('back')
    ex = back or fl[0].get('exit')            # (2026-12-08) back to the overworld beside the entrance into this cave; else sublevel 1's own exit
    holes = exits = ups = 0
    for e in proj.get('entities', []):
        if e.get('kind') != 'game' or not e.get('cls'):
            continue
        down, out = 'DownPortal' in e['cls'], 'DungeonExit' in e['cls']
        if not (down or out):
            continue
        try:
            f = CN._fields(project, e)
        except Exception:
            continue
        if 'level' not in f:
            continue
        want = []
        # (2026-12-06) the same object is also the way back UP at the landing spot (Portal type 3, Cave014 F01-F03): it goes to the floor above,
        # never to the next one
        up = down and 'portaltype' in f and int(f['portaltype'].get('value') or 0) == 3
        if up:
            if prv is None:
                log('  NOTE: %s (first sublevel of %s) has a way back up (%s): left as it was (it goes to %s)' % (lv['project'], lv['id'], e.get('name') or e['id'], f['level'].get('value')))
                continue
            want = [(f['level'], '%s_%s' % (lv['id'], prv['floor']))]
            ups += 1
        elif down:
            if nxt is None:
                log('  WARNING: %s is the last sublevel of %s but has a hole (%s): it leads nowhere - take the hole out, or add a floor after it'
                    % (lv['project'], lv['id'], e.get('name') or e['id']))
                continue
            want = [(f['level'], '%s_%s' % (lv['id'], nxt['floor']))]
            holes += 1
        elif ex and ex.get('level') and (lv.get('index') or back):
            want = [(f['level'], ex['level'])] + ([(f['arrive'], ex['arrive'])] if 'arrive' in f and ex.get('arrive') is not None else [])
            exits += 1
        if not want:
            continue
        lst = [x for x in ((e.setdefault('props', {})).get('blobEdits') or []) if not any(x.get('sec') == g['sec'] and x.get('part') == g['part'] and int(x.get('off', -1)) == g['off'] for g, _ in want)]
        for g, v in want:
            lst.append({'sec': g['sec'], 'part': g['part'], 'off': g['off'], 'type': g['type'], 'old': g['old'], 'value': v})
        e['props']['blobEdits'] = lst
    if nxt is not None and not holes:
        log('  WARNING: %s (sublevel %d of %s) has no hole: nobody gets to sublevel %d - put a hole in it' % (lv['project'], lv['index'] + 1, lv['id'], lv['index'] + 2))
    log('  sublevel %d of %d (%s_%s): %d hole(s) -> %s, %d way(s) back up -> %s, %d exit(s) -> %s' % (lv['index'] + 1, len(fl), lv['id'], lv['floor'], holes,
        ('%s_%s' % (lv['id'], nxt['floor'])) if nxt else 'none (last sublevel)', ups, ('%s_%s' % (lv['id'], prv['floor'])) if prv else '-', exits,
        ('%s beside the entrance (portal %s)' % (back['level'], back['arrive'])) if back else 'like sublevel 1\'s'))
    return {'holes': holes, 'exits': exits, 'ups': ups}


def caves_of(levels):
    """{cave id: [its floors in order]}"""
    out = {}
    for lv in sorted(levels, key=lambda x: (x['id'], x.get('index', 0))):
        out.setdefault(lv['id'], []).append(lv)
    return out


def own_floor(levels, project):
    return next((lv for lv in levels if lv['project'] == project), None)


def levels_of(name, proj):
    """the hack's new levels (hacks.build puts them in proj['_newLevels']), else this project alone"""
    return proj.get('_newLevels') or assign([describe(name, proj)])


# ---------------------------------------------------------------- map files
def rename_floor(b: bytes, src: str, sfloor: str, dst: str, dfloor: str = 'F00') -> bytes:
    """srcCave_Fxx -> CaveNNN_Fyy in a map file: paths into the floor's folder and names of the floor; other floors untouched"""
    s_fl, d_fl = ('%s_%s' % (src, sfloor)).encode(), ('%s_%s' % (dst, dfloor)).encode()
    s, d = src.encode(), dst.encode()
    assert len(s_fl) == len(d_fl) and len(s) == len(d)
    def path(m):
        return m.group(0).replace(b'/' + s + b'/' + s_fl, b'/' + d + b'/' + d_fl).replace(s_fl, d_fl)
    b = re.sub(rb'/Game/Carrot4/Maps/Madori/Cave/' + s + rb'/' + s_fl + rb'[^\x00]*', path, b)
    b = re.sub(rb'(?<=\x00)((?:AP_|APL_|APN_|SD_|Default__)?)' + s_fl + rb'(?=_|\x00|\.)', lambda m: m.group(1) + d_fl, b)
    return b


def relocate(slot: str, proj: dict, stage: Path, log, dfloor: str = 'F00', dst=None) -> dict:
    """Move the built floor (stage copy of the source floor's files, falling back to the game's files) to CaveNNN_<dfloor>.
    dst: a game cave's number (mapswap.py, 2026-12-08: the copy takes that floor's place) - default the new level's own number"""
    src, floor = parse_slot(slot)
    dst = dst or new_id(proj)
    dname = '%s_%s' % (dst, dfloor)
    maps_rel = C4 + 'Maps/Madori/Cave/%s/%s_%s' % (src, src, floor)
    maps_src = config.LEGACY / maps_rel
    stage_dir = stage / maps_rel
    names = {p.relative_to(maps_src) for p in maps_src.rglob('*') if p.is_file()}
    if stage_dir.exists():
        names |= {p.relative_to(stage_dir) for p in stage_dir.rglob('*') if p.is_file()}
    n = 0
    for rel in sorted(names):
        f = stage_dir / rel
        f = f if f.exists() else maps_src / rel
        target = stage / (C4 + 'Maps/Madori/Cave/%s/%s' % (dst, dname)) / str(rel).replace('%s_%s' % (src, floor), dname)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = f.read_bytes()
        if f.suffix in ('.uasset', '.umap', '.uexp'):
            data = rename_floor(data, src, floor, dst, dfloor)
        target.write_bytes(data); n += 1
    if stage_dir.exists():                     # the game's floor stays the game's
        shutil.rmtree(stage_dir)
        parent = stage_dir.parent
        if parent.exists() and not any(parent.iterdir()):
            parent.rmdir()
    log('  new level %s: %d map files from %s_%s' % (dname, n, src, floor))
    return {'id': dst, 'level': dname, 'source': '%s_%s' % (src, floor), 'files': n}


# ---------------------------------------------------------------- scenes
def write_scenes(lv, stage: Path, log):
    """SD_CaveNNN (parent: the area's cave group) + SD_CaveNNN_Fxx (this floor's map; parent SD_CaveNNN) from the game's Cave000 scenes.
    The game's caves are built the same way: the cave scene holds only its parent, each floor scene names the cave scene as its parent."""
    tcave, tarea = TEMPLATE
    dst, adir, fl = lv['id'], area_dir(lv.get('area')), lv.get('floor') or 'F00'
    pairs = [(GS + '%s/SD_%s' % (tarea, tcave), GS + '%s/SD_%s' % (SCENE_DIR, dst), True),
             (GS + '%s/%s/SD_%s_F00' % (tarea, tcave, tcave), GS + '%s/%s/SD_%s_%s' % (SCENE_DIR, dst, dst, fl), False)]
    for a, b, is_cave in pairs:
        for ext in ('.uasset', '.uexp'):
            sf = config.LEGACY / (a + ext)
            if not sf.exists():
                raise RuntimeError('game scene file missing: %s' % sf)
            data = sf.read_bytes()
            data = data.replace(('%s_F00' % tcave).encode(), ('%s_%s' % (dst, fl)).encode())          # the floor's map, its count file, its own name
            data = data.replace(tcave.encode(), dst.encode()).replace(('/%s/' % tarea).encode(), ('/%s/' % SCENE_DIR).encode())
            if is_cave:
                data = data.replace(b'SD_Cave' + DEFAULT_AREA.encode(), b'SD_' + adir.encode())
            out = stage / (b + ext)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
    log('  scenes SD_%s (in the cave group of %s) + SD_%s_%s (sublevel %d of %d)' % (dst, adir.replace('Cave', ''), dst, fl, (lv.get('index') or 0) + 1, lv.get('count') or 1))


def scene_paths(lv):
    d, fl = lv['id'], lv.get('floor') or 'F00'
    return ['/Game/Carrot4/GameScene/Game/Cave/%s/SD_%s.SD_%s' % (SCENE_DIR, d, d),
            '/Game/Carrot4/GameScene/Game/Cave/%s/%s/SD_%s_%s.SD_%s_%s' % (SCENE_DIR, d, d, fl, d, fl)]


def write_list(levels, mod_folder: Path, mod: str, log):
    """rom:/newlevels/<mod>.txt for the code extra (one file per mod: several hacks side by side)"""
    out = mod_folder / 'romfs' / 'newlevels' / (re.sub(r'[^A-Za-z0-9_-]+', '-', mod) + '.txt')
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = list(dict.fromkeys(p for lv in levels for p in scene_paths(lv)))       # the cave scene once
    out.write_text('\n'.join(lines) + '\n')
    log('  level list for the game: romfs/newlevels/%s (%d scenes)' % (out.name, len(lines)))
    return out


# ---------------------------------------------------------------- tables, names
def clone_rows(levels, stage: Path, log):
    done = 0
    for rel, mode, sceneprop in TABLES:
        full = C4 + rel
        out = stage / (full + '.uasset')
        srcp = out if out.exists() else config.LEGACY / (full + '.uasset')
        pkg = Package.load(srcp).parse_exports()
        body = next(e['body'] for e in pkg.exports if e['body'].raw is None and getattr(e['body'], 'rows', None) is not None)
        have = {str(n) for n, _ in body.rows}
        add = []
        for lv in levels:
            if mode in ('cave', 'prefix') and lv.get('index'):
                continue                                   # one cave row / thumbnail per cave: from its first floor's cave
            src, floor = parse_slot(lv['slot'])
            dst = lv['id']
            sfloor, dfloor = '%s_%s' % (src, floor), '%s_%s' % (dst, lv.get('floor') or 'F00')
            for n, rp in body.rows:
                k = str(n)
                if mode == 'cave' and k == src:
                    nk = dst
                elif mode == 'floor' and k == sfloor:
                    nk = dfloor
                elif mode == 'prefix' and k.startswith(src + '_00_'):          # save thumbnails: the first floor's
                    nk = dst + k[len(src):]
                else:
                    continue
                if nk in have:
                    continue
                props = clone(rp)
                if mode == 'cave' and rel.endswith('DT_UICaveInfo'):          # one number per floor of THIS cave (the source cave's row has its own floors)
                    fl = [x for x in levels if x['id'] == dst]
                    fl.sort(key=lambda x: x.get('index') or 0)
                    for prop_name, key in (('Otakara', 'treasures'), ('Survivor', 'survivors')):
                        try:
                            PATCH.set_path(props, prop_name, {'value': [int(x.get(key) or 0) for x in fl]})
                        except Exception as ex:
                            log('  note: %s %s per floor not set (%s)' % (dst, prop_name, ex))
                if sceneprop:
                    try:
                        PATCH.set_path(props, sceneprop, {'value': dfloor})
                    except Exception:
                        pass
                add.append((nk, props)); have.add(nk)
        if not add:
            continue
        body.rows.extend(add)
        out.parent.mkdir(parents=True, exist_ok=True)
        pkg.save(out)
        done += len(add)
        log('  %s: +%d row(s)' % (rel.split('/')[-1], len(add)))
    return done


def texts(levels):
    """the cave's name (entrance, radar map) for every new level"""
    out = {}
    for lv in sorted(levels, key=lambda x: x.get('index') or 0):
        out.setdefault(lv['id'], lv.get('caveTitle') or lv.get('title') or lv['id'])        # the cave's name (Caves window), else its first floor's
    return [{'table': tb, 'key': cid, 'text': t} for cid, t in out.items() for tb in ('MapName', 'MapName_RadarMap')]


# ---------------------------------------------------------------- the default entrance
def add_entrances(levels, stage: Path, log, area='Main/Area/Area500'):
    """Entrances (GMadoriRuins copies) in the Rescue Command Post's update placement file (the only one the game merges into existing saves)
    for the new levels no warp of the hack leads to. Position: beside the area's first cave entrance, 4 m apart."""
    by = caves_of(levels)
    want = [fl[0] for fl in by.values() if not any(x.get('warped') for x in fl)]          # one door per cave, into its first floor
    if not want:
        log('  every new level has a warp of the hack leading to it: no entrance added')
        return 0
    base = area.split('/')[-1]
    adir = config.LEGACY / (C4 + 'Maps/%s/ActorPlacementInfo' % area)
    vanilla = _load(adir / ('AP_%s_P_Objects.uasset' % base))
    entr = next((it for it in _gen_list_prop(vanilla).value.items if str(_prop(it, 'SoftRefActorClass').value.asset).endswith('GMadoriRuins.GMadoriRuins_C')), None)
    if entr is None:
        log('  WARNING: no cave entrance in %s to copy: the new levels have no door - put a warp in an area that leads to them' % base)
        return 0
    from .placements import move_portal_trigger
    upd = adir / ('AP_%s_P_Objects_C4Upd110.uasset' % base)
    out = stage / (C4 + 'Maps/%s/ActorPlacementInfo/AP_%s_P_Objects_C4Upd110.uasset' % (area, base))
    pkg = Package.load(out if out.exists() else upd).parse_exports()
    lst = _gen_list_prop(pkg)
    old = [float(v) for v in _prop(_prop(entr, 'InitTransform').value, 'Translation').value.values]
    n = 0
    for i, lv in enumerate(want):
        item = clone(entr)
        pt = next(q for q in _prop(item, 'ActorSerializeParameter').value.props if q.name == 'PortalTrigger').value
        st = next(q for q in pt.props if q.name == 'Static')
        raw = bytes(int(x) for x in st.value.items)
        m = re.search(rb'Cave\d{3}_F\d{2}', raw)
        if not m:
            log('  WARNING: the entrance to copy holds no level name: %s gets no door' % lv['id']); continue
        raw = raw[:m.start()] + (lv['id'] + '_F00').encode() + raw[m.end():]
        st.value.items = list(raw)
        pos = [old[0] + 400.0 * (i + 1), old[1], old[2]]
        for tn in ('InitTransform', 'Transform'):
            _prop(_prop(item, tn).value, 'Translation').value.values[:] = pos
        move_portal_trigger(item, old, 0.0, pos, 0.0)
        p = _prop(_prop(item, 'GenerateInfo').value, 'DebugUniqueId')
        p.value = unique_id(lv['project'], 'entrance_' + lv['id'])
        lst.value.items.append(item); n += 1
        log('  entrance to %s_F00 ("%s") in %s at (%.0f, %.0f, %.0f): no warp of the hack leads there' % (lv['id'], lv.get('title'), base, pos[0], pos[1], pos[2]))
    out.parent.mkdir(parents=True, exist_ok=True)
    pkg.save(out)
    return n
