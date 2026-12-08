"""New OVERWORLD levels in their own slot (user 2026-12-06: "I want to see the ingame technical name of the level even for new levels. So I can make
a warp to all new cave or overworld levels" + "Yes do it"). The cave version is newcave.py; this is the same idea for an overworld area.

A project with proj['newEntry'] whose slot is an overworld area (Main/Area/AreaNNN) builds as a NEW area Area1NN next to the game's (the game's
area stays untouched):
  - map files: the whole area folder Maps/Main/Area/<src>/ (the built stage copy, falling back to the game's files) renamed into
    Maps/Main/Area/<new>/ - only paths INTO the map folder and the names of the map folder's own packages (Area001_P, Area001_GameArea,
    AP_Area001_P_Objects ...) change; the shared assets the level uses (Terrain/Area/Area001/..., plants, foliage, lighting) stay the game's.
    Same length (Area001 -> Area1NN): no offset in any file changes.
  - scene: GameScene/Game/Area/SD_<new> from the game's SD_<src> (parent SD_Area, OpenLevel, LoadAssets: the APN count file in the map folder
    is renamed, the cutscene list stays the source area's).
  - the code extra 'new-levels' adds the scene to the game's level list (rom:/newlevels/<mod>.txt), as for new caves.
  - rows copied from the source area: drone camera, radar map (SceneName), save thumbnails, base camp names, area info (cave info table's
    '<src>_P' row), rules text, loading slide show. Music / sound rows are found by the music NAME (Area001) and need no copy.
  - names: MapName '<new>_00' (the game makes this key from the area number, "Area%03d_00") + MapName_RadarMap '<new>'.
Game facts (Ghidra 1.0 pseudo C + SDK 1.1.1): an area is recognised by its name starting with "Area"; the six story areas are a fixed list
[1, 2, 3, 10, 4, 6] (EAreaType) and Area011 / Area500 already live outside it; save data per area is a map keyed by name (FAreaInfo, with its
GameScene); per-area lookups by list index fall back to 0 when out of range (FUN_02859c40). Whether the game runs a new area smoothly
(ship landing, night, day end) is GAME-untested."""
import re, shutil
from pathlib import Path
from . import config
from .placements import clone
from .newcave import Package, PATCH, C4

AREAS = C4 + 'Maps/Main/Area/'
GS = C4 + 'GameScene/Game/Area/'
FIRST, LAST = 100, 999                    # the same number room as new caves (user 2026-12-05 "give all the different things the space 100-999")
TABLES = [  # (table, how the source row is found: 'exact' key == src, 'prefix' key starts with src + '_', 'p' key == src + '_P'; scene property)
    ('Core/Audio/DT_AreaSoundInfo', 'exact', None),          # music + ambience, found by the AREA name (its MusicName stays: same music)
    ('Core/Camera/Parameter/DT_DroneBaseCoodinate', 'exact', None),
    ('Core/UI/DT_UIRadarTextureParameter', 'exact', 'SceneName'),
    ('Core/UI/DT_SaveLoadTexture', 'prefix', None),
    ('Core/UI/DT_UIAreaNameData', 'prefix', None),
    ('Core/Cave/DT_UICaveInfo', 'p', None),
    ('Core/UI/DT_UIAreaRuleExplanationTable', 'exact', None),
    ('Core/UI/FastTravel/DT_FastTravelSlideShow', 'exact', None),
]


def parse_slot(slot):
    m = re.match(r'Main/Area/(Area\d{3})$', slot or '')
    if not m:
        raise ValueError('a new overworld level starts from a game area (Main/Area/AreaNNN), got %r' % slot)
    return m.group(1)


def is_new(proj) -> bool:
    return bool(proj.get('newEntry')) and bool(re.match(r'Main/Area/Area\d{3}$', (proj.get('slot') or {}).get('map') or ''))


_GAME_IDS = None


def game_ids():
    """every AreaNNN the game uses: map folders, scenes, the rows of the tables a new area gets rows in, the area id lists of the SDK"""
    global _GAME_IDS
    if _GAME_IDS is None:
        out = {'Area%03d' % i for i in range(0, 12)} | {'Area500'}        # EAreaBaseCampAreaId: Area000 - Area011, Area500
        for base in (config.LEGACY / AREAS, config.LEGACY / GS):
            if base.exists():
                for p in base.iterdir():
                    m = re.match(r'(?:SD_)?(Area\d{3})(?![0-9])', p.name)
                    if m:
                        out.add(m.group(1))
        for rel, _, _ in TABLES:
            try:
                pkg = Package.load(config.LEGACY / (C4 + rel + '.uasset')).parse_exports()
                body = next(e['body'] for e in pkg.exports if getattr(e['body'], 'rows', None) is not None)
                out |= {m.group(1) for n, _ in body.rows for m in [re.search(r'(Area\d{3})(?![0-9])', str(n))] if m}
            except Exception:
                pass
        _GAME_IDS = out
    return _GAME_IDS


def check_id(n):
    if not (isinstance(n, str) and re.fullmatch(r'Area\d{3}', n) and FIRST <= int(n[4:]) <= LAST):
        raise ValueError('a new overworld level number must be Area%d - Area%d, not %r' % (FIRST, LAST, n))
    if n in game_ids():
        raise ValueError('%s is already used by the game itself: pick another number' % n)
    return n


def new_id(proj) -> str:
    n = (proj.get('build') or {}).get('newAreaId') or 'Area900'
    check_id(n)
    return n


def taken_ids(skip=None):
    import json
    out = set(game_ids())
    for d in config.all_project_dirs():
        if not (config.HACKS in d.parents and d.parent.name == 'maps'):
            continue
        try:
            p = json.load(open(d / 'project.json'))
        except Exception:
            continue
        if p.get('name') == skip or not is_new(p):
            continue
        out.add((p.get('build') or {}).get('newAreaId') or 'Area900')
    return out


def free_id(skip=None) -> str:
    used = taken_ids(skip)
    for k in range(FIRST, LAST + 1):
        if 'Area%d' % k not in used:
            return 'Area%d' % k
    raise RuntimeError('all new overworld numbers (Area%d-Area%d) are used' % (FIRST, LAST))


def describe(name, proj):
    return {'project': name, 'id': new_id(proj), 'slot': (proj.get('slot') or {}).get('map'), 'title': proj.get('menuName') or name, 'kind': 'area'}


# ---------------------------------------------------------------- map files
def _stems(*dirs):
    out = set()
    for d in dirs:
        if d.exists():
            out |= {p.name.split('.')[0] for p in d.rglob('*') if p.is_file()}
    return out


def rename_area(b: bytes, src: str, dst: str, stems) -> bytes:
    """src -> dst in one map file: paths into the area's map folder, and the names of the folder's own packages (whole names, their _C class and
    Default__ object); 'stg_Area001_...' meshes, Terrain/Area/Area001 paths and every other shared asset stay"""
    s, d = src.encode(), dst.encode()
    assert len(s) == len(d)
    b = re.sub(rb'/Game/Carrot4/Maps/Main/Area/' + s + rb'/[^\x00]*', lambda m: m.group(0).replace(s, d), b)
    own = sorted({x.encode() for x in stems if src in x} | {b'SD_' + s}, key=len, reverse=True)
    if own:
        alt = b'|'.join(re.escape(x) for x in own)
        b = re.sub(rb'(?<=\x00)(Default__)?(' + alt + rb')(_C)?(?=\x00|\.)', lambda m: (m.group(1) or b'') + m.group(2).replace(s, d) + (m.group(3) or b''), b)
    return b


def relocate(slot, proj, stage: Path, log, dst=None) -> dict:
    """dst: another game area's number (mapswap.py, 2026-12-08: the copy takes that area's place) - default the new level's own number"""
    src = parse_slot(slot)
    dst = dst or new_id(proj)
    src_dir, stage_dir = config.LEGACY / (AREAS + src), stage / (AREAS + src)
    names = {p.relative_to(src_dir) for p in src_dir.rglob('*') if p.is_file()}
    if stage_dir.exists():
        names |= {p.relative_to(stage_dir) for p in stage_dir.rglob('*') if p.is_file()}
    stems = _stems(src_dir, stage_dir)
    n = 0
    for rel in sorted(names):
        f = stage_dir / rel
        f = f if f.exists() else src_dir / rel
        target = stage / (AREAS + dst) / str(rel).replace(src, dst)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = f.read_bytes()
        if f.suffix in ('.uasset', '.umap', '.uexp'):
            data = rename_area(data, src, dst, stems)
        target.write_bytes(data); n += 1
    if stage_dir.exists():                     # the game's area stays the game's
        shutil.rmtree(stage_dir)
    log('  %s %s: %d map files from %s (shared models, plants and lighting stay the game\'s)' % ('new overworld level' if dst == new_id(proj) else 'in the place of', dst, n, src))
    return {'id': dst, 'level': dst, 'source': src, 'files': n}


def write_scene(proj, slot, stage: Path, log):
    src, dst = parse_slot(slot), new_id(proj)
    for ext in ('.uasset', '.uexp'):
        sf = config.LEGACY / (GS + 'SD_%s%s' % (src, ext))
        if not sf.exists():
            raise RuntimeError('game scene file missing: %s' % sf)
        data = rename_area(sf.read_bytes(), src, dst, {'APN_%s_P' % src, '%s_P' % src})
        data = data.replace(('/Game/Carrot4/GameScene/Game/Area/SD_%s' % src).encode(), ('/Game/Carrot4/GameScene/Game/Area/SD_%s' % dst).encode())   # its own package
        out = stage / (GS + 'SD_%s%s' % (dst, ext))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    log('  scene SD_%s (opens %s_P; cutscene list of %s)' % (dst, dst, src))


def scene_paths(proj):
    d = new_id(proj)
    return ['/Game/Carrot4/GameScene/Game/Area/SD_%s.SD_%s' % (d, d)]


def write_list(proj, mod_folder: Path, mod: str, log):
    out = mod_folder / 'romfs' / 'newlevels' / (re.sub(r'[^A-Za-z0-9_-]+', '-', mod) + '.txt')
    out.parent.mkdir(parents=True, exist_ok=True)
    have = out.read_text().split() if out.exists() else []
    lines = list(dict.fromkeys(have + scene_paths(proj)))
    out.write_text('\n'.join(lines) + '\n')
    log('  level list for the game: romfs/newlevels/%s (%d scenes)' % (out.name, len(lines)))
    return out


# ---------------------------------------------------------------- tables, names
def clone_rows(proj, slot, stage: Path, log):
    src, dst = parse_slot(slot), new_id(proj)
    done = 0
    for rel, mode, sceneprop in TABLES:
        full = C4 + rel
        out = stage / (full + '.uasset')
        srcp = out if out.exists() else config.LEGACY / (full + '.uasset')
        pkg = Package.load(srcp).parse_exports()
        body = next(e['body'] for e in pkg.exports if e['body'].raw is None and getattr(e['body'], 'rows', None) is not None)
        have = {str(n) for n, _ in body.rows}
        add = []
        for n, rp in body.rows:
            k = str(n)
            if mode == 'exact' and k == src:
                nk = dst
            elif mode == 'p' and k == src + '_P':
                nk = dst + '_P'
            elif mode == 'prefix' and k.startswith(src + '_'):
                nk = dst + k[len(src):]
            else:
                continue
            if nk in have:
                continue
            props = clone(rp)
            if sceneprop:
                try:
                    PATCH.set_path(props, sceneprop, {'value': dst})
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


def texts(proj, name):
    d, t = new_id(proj), proj.get('menuName') or name
    return [{'table': 'MapName', 'key': d + '_00', 'text': t}, {'table': 'MapName_RadarMap', 'key': d, 'text': t}]


def add_entrance(proj, project, stage: Path, log):
    """no automatic door (the Rescue Command Post's door file is the new caves'): a warning when no warp of the mod leads to this level"""
    aid = new_id(proj)
    try:
        from . import hacks as H, project as PJ
        hk = H.hack_of(project)
        for m in (H.info(hk)['members'] if hk else []):
            if m['name'] == project:
                continue
            pj = PJ.load_json(m['name'])
            if any(str(x.get('value')) == aid for e in pj.get('entities', []) for x in ((e.get('props') or {}).get('blobEdits') or [])):
                log('  a warp in "%s" leads to %s' % (m['name'], aid))
                return 0
    except Exception:
        pass
    log('  WARNING: no warp of this mod leads to %s yet: pick it under Connections > Leads to on a cave exit (or a cave entrance) in another map of the mod' % aid)
    return 0
