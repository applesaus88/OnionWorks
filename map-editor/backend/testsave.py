"""The test save E of 'Test this level' (user 2026-12-06: "when you click it you get loaded into the level in a new save. It is always save E
and it can be wiped every time you reload the game with the test mod ... have the character already created and skip the opening. Give the
player an onion full of every pikmin and a 100 of each colour in the onion. Oatchi is small but can be changed in the editor"; "Yes you can
use save C now").

template/  a snapshot of the player's save C (character made, opening done) + config.sav, taken once (snapshot()); never the live save.
build()    the template edited for a test (all 8 Pikmin types + Onions unlocked, 100 leaf Pikmin of each type in its Onion, Oatchi's growth
           step 1 pup / 2 middle / 3 full grown, no map generation gen/ so every map starts fresh) -> <mod>/romfs/testlevel/save/ + files.txt.
The test-level code extra (codemod/mods_src/test-level.cpp) copies it into save:/E at the first save mount of each boot and sends every
save path of the game to E while the mod is installed. Game facts: EPikminColor Red 0 Blue 1 Yellow 2 Rock 3 Wing 4 Purple 5 White 6 Ice 7
(SDK); StorySummary.OnyonPikminNum[color].Num[0..3] (leaf, bud, flower, ?); UnionPikmin / UniteOnyon[color].bFlag; GCPermanentGrowUp.GrowStep
(= DT_HappySkillGroup row: 1 pup, 2, 3). GAME-untested."""
import json, shutil, time
from pathlib import Path
from . import config

# user 2026-12-08 "use save file A to it and just remove the map saves from it": save E is now the user's save A (day 59) without gen/ (each
# map's saved state) and fow/ (each map's fog of war); hero/ (Shipwreck Tale) kept. The day starts at its beginning (StorySummary.TimeRatio 0:
# save C had 0.57 / save A 0.5 = "spawned me half way through the day"). Before (2026-12-07): save C -
# user 2026-12-07 "It was the C file, but maybe ship it as the E save with the editor": the test save E is the user's save C, shipped inside
# the editor (map-editor/testsave/save-e, copied by share/make_share.py) - every test on every computer starts from that same file; nothing is
# read from the emulator's saves any more. snapshot('C') (python3 -c "from backend import testsave; testsave.snapshot('C')") takes it again.
TEMPLATE = config.EDITOR / 'testsave' / 'save-e'
TYPES = 8                                       # Red .. Ice (Bean / Glow are not Onion Pikmin)


def _newest_slot(slot):
    from . import saves as SV
    best = None
    for c, root in SV.roots().items():
        f = root / slot / 'single.sav'
        if f.exists() and (best is None or f.stat().st_mtime > best[1].stat().st_mtime):
            best = (root, f)
    return best[0] if best else None


def info():
    m = TEMPLATE / 'meta.json'
    return json.loads(m.read_text()) if m.exists() else None


MAP_SAVES = ('gen', 'fow')                      # left out of the template: every map starts fresh, no fog of war (user 2026-12-08)


def snapshot(slot='A', log=print):
    """the player's save <slot> (newest emulator copy) + config.sav -> the template (the map saves gen/ + fow/ left out)"""
    root = _newest_slot(slot)
    if not root:
        raise RuntimeError('save %s not found in the emulator\'s saves' % slot)
    if TEMPLATE.exists():
        shutil.rmtree(TEMPLATE)
    TEMPLATE.mkdir(parents=True)
    n = 0
    for f in sorted((root / slot).rglob('*')):
        rel = f.relative_to(root / slot)
        if rel.parts[0] in MAP_SAVES or f.name.startswith('.') or not f.is_file():
            continue
        (TEMPLATE / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, TEMPLATE / rel); n += 1
    shutil.copy2(root / 'config.sav', TEMPLATE / 'config.sav')
    from p4kit.gvas import Save
    s = Save((TEMPLATE / 'single.sav').read_bytes())
    day = next((x.value for x in _find(s.props, ['StorySummary', 'Day'])), None)
    meta = {'from': slot, 'at': time.strftime('%F %T'), 'files': n + 1, 'day': day, 'shipped': True}
    (TEMPLATE / 'meta.json').write_text(json.dumps(meta, indent=1))
    log('  test save: template taken from save %s (day %s, %d files)' % (slot, day, n + 1))
    return meta


def _find(props, path):
    from . import saves as SV
    try:
        return [SV._walk(props, path)]
    except Exception:
        return []


# user 2026-12-07 "make a full backpack unlocked and give 99 of each item": every gear piece in Inventory (Map<EItemTypeIDEditor, SaveNumAndFlag
# {Num, bFlag}>; the template - save C, New Game+ - has all but CarryArm) and 99 of every carried item in Bag (Map<EItemTypeIDEditor, int>; the
# items of DT_YMenuBagItem that are not gear). Both maps are raw bytes in p4kit: read and written here (count, then key FString + value).
BAG_ITEMS = ['Gekikara', 'Bomb', 'IceBomb', 'ThunderAll', 'SensorBomb', 'HomingBomb', 'RecoveryKit', 'DogFood', 'YuudouEsa', 'PhotonBall',
             'BirthPikminHead10', 'BirthPikminPhotonType', 'FallingRock', 'TrapBikkuri', 'Warp', 'Honey']
GEAR = ['Drone', 'VitalSystem3', 'MetalSystem3', 'AntiElectric', 'FlareGuard', 'IceGuard', 'AntiNoroNoro', 'AntiWind', 'DashBoots1', 'RocketPunch',
        'HeadLamp2', 'TotsugekiFue', 'ShugoFlag', 'TairetsuFue', 'ShugoExFlag', 'NukiFue', 'WideFue', 'NewOtakaraSensorPlus', 'VitalSystem3Happy',
        'MetalSystem3Happy', 'AntiElectricHappy', 'FlareGuardHappy', 'IceGuardHappy', 'PoisonGuardHappy', 'HimajinCounter', 'CarryArm']
GEAR_NUM = {'VitalSystem3': 3, 'MetalSystem3': 3, 'VitalSystem3Happy': 3, 'MetalSystem3Happy': 3, 'HeadLamp2': 2, 'NewOtakaraSensorPlus': 2}


def _fstr(d, o):
    import struct
    n = struct.unpack_from('<i', d, o)[0]; o += 4
    if n < 0:
        return d[o:o - 2 * n].decode('utf-16-le')[:-1], o - 2 * n
    return d[o:o + n - 1].decode(), o + n


def _wstr(t):
    import struct
    b = t.encode() + b'\0'
    return struct.pack('<i', len(b)) + b


def _inv_entries(d):
    """Inventory raw -> [(key, entry bytes)] (each entry = key + its property list up to None)"""
    import struct
    o = 8; out = []
    for _ in range(struct.unpack_from('<i', d, 4)[0]):
        st = o
        k, o = _fstr(d, o)
        while True:
            nm, o = _fstr(d, o)
            if nm == 'None':
                break
            ty, o = _fstr(d, o); size = struct.unpack_from('<q', d, o)[0]; o += 8
            o += (2 if ty == 'BoolProperty' else 1 + size)
        out.append((k, d[st:o]))
    if o != len(d):
        raise RuntimeError('Inventory map not read to its end (%d of %d)' % (o, len(d)))
    return out


def _gear_and_items(s):
    import struct
    from . import saves as SV
    from p4kit import properties as PR
    inv = SV._walk(s.props, ['Inventory'])
    ents = _inv_entries(inv.value.data)
    have = {k.split('::')[-1] for k, _ in ents}
    sample = ents[0][1]; k0, o0 = _fstr(sample, 0)
    added = []
    for g in GEAR:
        if g in have:
            continue
        body = bytearray(sample[o0:])
        i = body.find(b'IntProperty\0') + len(b'IntProperty\0') + 8 + 1          # the Num value (after its size and guid byte)
        body[i:i + 4] = struct.pack('<i', GEAR_NUM.get(g, 1))
        ents.append(('EItemTypeIDEditor::' + g, _wstr('EItemTypeIDEditor::' + g) + bytes(body)))
        added.append(g)
    inv.value = PR.Raw(struct.pack('<ii', 0, len(ents)) + b''.join(e for _, e in ents))
    bag = SV._walk(s.props, ['Bag'])
    d = bag.value.data; o = 8; items = {}
    for _ in range(struct.unpack_from('<i', d, 4)[0]):
        k, o = _fstr(d, o); items[k] = struct.unpack_from('<i', d, o)[0]; o += 4
    for it in BAG_ITEMS:
        items['EItemTypeIDEditor::' + it] = 99
    bag.value = PR.Raw(struct.pack('<ii', 0, len(items)) + b''.join(_wstr(k) + struct.pack('<i', v) for k, v in items.items()))
    return added, len(items)


def _fs(t):
    from p4kit import properties as PR
    return PR.Raw(_wstr(t))


def _start_area(s, scene):
    """user 2026-12-07 "it load the sunspeckeled terrace loading screen and not the right screen of the level": the template (save C) has a
    pending fast travel Area500 -> Area001 (PortalMoveInfo.ToLevelName, GameFlowReserveInfo FastTravel / DayAreaStart) and the game picks its
    loading screen from it before the test code swaps the level. For an overworld test level (Area001..Area011) the fast travel goes to that
    area, and its first landing site (AreaBaseCampSaveData.Areas[n].AreaBaseCamps[0]) is Current + visited, as an area the game has been to.
    Caves keep the swap (the game has no fast travel into a cave). Returns what was changed."""
    import re
    from . import saves as SV
    done = _day_start(s, scene)
    m = re.fullmatch(r'Area0(0[1-9]|1[01])', scene or '')
    if not m:
        return done
    n = int(m.group(1))
    areas = SV._walk(s.props, ['AreaBaseCampSaveData', 'Areas']).value.items
    camp = next(x for x in areas[n].props if x.name == 'AreaBaseCamps')
    first = camp.value if not hasattr(camp.value, 'items') else camp.value.items[0]
    for x in first.props:
        if x.name == 'CampState':
            x.value = _fs('EAreaBaseCampState::Current')
        elif x.name == 'bVisitedThisBaseCamp':
            x.value = True
    return done + ['its first landing site current']


def _day_start(s, scene):
    """user 2026-12-08 "no objects or enemies loaded. Only the standard map": save A was saved on the way to the title (GameFlowReserveInfo
    ToTitleSave, PortalMoveInfo bInitialGameLevel, AreaStartLocation bForced at Area500) - the game started it in the base (log: "the game
    asked for SD_Area500 - Area006 instead") and the swapped-in level got the base's start, without the area's objects. The 2026-12-06
    template had the game's own start of a day instead - used here for every template, as in that save:
      PortalMoveInfo      {MoveTargetType FastTravel, bPortalMove, FromLevelName Area500_P, FromSubLevelName Area500, ToLevelName <area>, ToCurrentBaseCamp}
      GameFlowReserveInfo {GameFlowReserveType FastTravel, FastTravelGameFlowType DayAreaStart}
      AreaStartLocation   at Area500 (base), not forced
    <area> = the test area (Area001..011); a cave test keeps Area001 (the game asks for it, the swap turns it into the cave)."""
    import re
    from p4kit import properties as PR
    to = scene if re.fullmatch(r'Area0(0[1-9]|1[01])', scene or '') else 'Area001'
    def struct(name):
        return next(x for x in s.props if x.name == name)
    def enum(name, enum_name, text):
        return PR.Prop(name, 'EnumProperty', _fs(text), enum_name=enum_name)
    pm = struct('PortalMoveInfo')
    pm.value.props = [enum('MoveTargetType', 'EMoveTargetType', 'EMoveTargetType::FastTravel'),
                      PR.Prop('bPortalMove', 'BoolProperty', True),
                      PR.Prop('FromLevelName', 'NameProperty', _fs('Area500_P')),
                      PR.Prop('FromSubLevelName', 'NameProperty', _fs('Area500')),
                      PR.Prop('ToLevelName', 'NameProperty', _fs(to)),
                      PR.Prop('ToCurrentBaseCamp', 'BoolProperty', True)]
    g = [x for x in s.props if x.name == 'GameFlowReserveInfo']
    gv = [enum('GameFlowReserveType', 'EGameFlowReserveType', 'EGameFlowReserveType::FastTravel'),
          enum('FastTravelGameFlowType', 'EFastTravelGameFlowType', 'EFastTravelGameFlowType::DayAreaStart')]
    if g:
        g[0].value.props = gv
    else:
        i = next(k for k, x in enumerate(s.props) if x.name == 'PortalMoveInfo') + 1
        s.props.insert(i, PR.Prop('GameFlowReserveInfo', 'StructProperty', PR.StructValue(gv), struct_name='GameFlowReserveInfo'))
    asl = struct('AreaStartLocation')
    asl.value.props = [x for x in asl.value.props if x.name != 'bForced']
    for x in asl.value.props:
        if x.name == 'LevelName':
            x.value = _fs('Area500_P')
        elif x.name == 'SubLevelName':
            x.value = _fs('Area500')
    return ['day start: fast travel from the base to %s (DayAreaStart)' % to]


def _edit(raw: bytes, oatchi: int, scene=None):
    from . import saves as SV
    from p4kit.gvas import Save, unpack
    from p4kit import properties as PR
    s = Save(raw)
    done = []
    def put(path, value):
        node = SV._walk(s.props, path)
        if isinstance(node, PR.Prop):
            node.value = SV._convert(node, value)
        else:
            parent = SV._walk(s.props, path[:-1])
            parent.value.items[int(path[-1].strip('[]'))] = SV._convert(PR.Prop('', parent.inner_type, node), value)
        done.append('/'.join(path))
    for c in range(TYPES):
        put(['StorySummary', 'OnyonPikminNum', '[%d]' % c, 'Num', '[0]'], 100)
        for k in (1, 2):
            put(['StorySummary', 'OnyonPikminNum', '[%d]' % c, 'Num', '[%d]' % k], 0)
        put(['UnionPikmin', '[%d]' % c, 'bFlag'], True)
        put(['UniteOnyon', '[%d]' % c, 'bFlag'], True)
    put(['StorySummary', 'PlayerGameInfo', 'GCPermanentGrowUp', 'GrowStep'], int(oatchi))
    try:
        put(['StorySummary', 'TimeRatio'], 0.0)                   # the start of the day (user 2026-12-08)
    except Exception:
        pass                                                      # (not in the save = the game's default)
    done += _start_area(s, scene)        # gear + items: own extra 'Every gear piece, 99 of every item' (user 2026-12-07), not in save E
    new = s.bytes()
    if unpack(Save(new).bytes()) != unpack(new):
        raise RuntimeError('the test save would not read back identically')
    return new, len(done)


def build(mod_dir: Path, opts: dict, log):
    """the edited template into the mod (romfs/testlevel/save + files.txt); the shipped save E (the user's save C) - only if the editor
    folder lost it, a new copy of save C is taken"""
    if not info():
        log('  NOTE: the editor\'s own save E (testsave/save-e) is missing - a copy of this computer\'s save A is used instead')
        snapshot('A', log)
    oatchi = max(1, min(3, int(opts.get('oatchi') or 1)))
    out = Path(mod_dir) / 'romfs' / 'testlevel' / 'save'
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    lines = []
    for f in sorted(TEMPLATE.rglob('*')):
        rel = f.relative_to(TEMPLATE)
        if rel.name == 'meta.json':
            continue
        if f.is_dir():
            (out / rel).mkdir(parents=True, exist_ok=True); lines.append(rel.as_posix() + '/'); continue
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        if rel.as_posix() == 'single.sav':
            data, n = _edit(f.read_bytes(), oatchi, opts.get('scene'))
            (out / rel).write_bytes(data)
        else:
            shutil.copy2(f, out / rel)
        lines.append(rel.as_posix())
    lines.sort(key=lambda x: (x.count('/') - (1 if x.endswith('/') else 0), not x.endswith('/'), x))   # folders before their files
    (out / 'files.txt').write_text('\n'.join(lines) + '\n')
    m = info()
    log('  test save E: from save %s (day %s, no map saves, start of the day): 100 of each of the 8 Pikmin types in the Onions, Oatchi %s; the game\'s saves A-C are not used while this mod is on'
        % (m['from'], m['day'], {1: 'small (pup)', 2: 'middle', 3: 'full grown'}[oatchi]))
    return {'files': len([l for l in lines if not l.endswith('/')]), 'oatchi': oatchi, 'from': m}
