"""Object library for the editor: friendly English names, user-facing groups and a small picture for every placeable class.

Pictures come from (in this order):
  1. the game's own UI icons (DT_ActorTexture rows + the icon folders Gensei / Otakara / Onyon / ShopItem / BagItem), exported once with CUE4Parse
  2. a thumbnail rendered by the editor from the class's own 3D model (the UI renders it and stores the PNG here)
  3. a drawn symbol for invisible logic objects (trigger boxes, spawners, sounds ...)
Names come from the game's English text tables (GenseiName, OtakaraName, ObjectName, ItemName, PikminName, NpcName) or a readable
version of the class name. Custom creatures (Apex framework definitions and the project's own designer enemies / treasures) are added
with their own icon."""
import json, os, re, shutil, subprocess, tempfile, threading
from functools import lru_cache
from pathlib import Path
from . import config, gameindex

ICONS = config.CACHE / 'icons'                 # <short>.png (game icon or rendered thumbnail)
ICON_SRC = 'Carrot4/Content/Carrot4/UI/Common/Icon/Sourceimages'
EXPORT = config.MESHEXPORT / 'bin/Release/net10.0/meshexport.dll'
APEX = config.KIT / 'apex-framework'
_lock = threading.Lock()
_state = {'running': False, 'done': 0, 'total': 0, 'error': ''}


# ------------------------------------------------------------------------------------------------ names
@lru_cache(maxsize=1)
def _text_names():
    from . import texts
    out = {}
    for tb in ('GenseiName', 'OtakaraName', 'ItemName', 'ObjectName', 'NpcName'):
        try:
            for e in texts.entries(tb, '', 5000):
                if e['text'] and e['text'] not in ('???', 'Error'):
                    out.setdefault(e['key'].upper(), e['text'])
        except Exception:
            continue
    try:
        for e in texts.entries('PikminName', '', 100):
            out.setdefault('PIKMIN' + e['key'].upper().replace('PIKMIN', ''), e['text'])
    except Exception:
        pass
    return out


# game object classes whose ObjectName key is not their class name (checked against the ObjectName table: key -> English text)
OBJECT_KEYS = {
    'VarGateSoft': 'SOFTGATE', 'VarGateDenki': 'DENKIGATE', 'VarGateIce': 'ICEGATE', 'VarGateBomb': 'BOMBGATE', 'GateRock': 'ROCKGATE',
    'BridgeStation': 'SHIZAI', 'KinkaiStation': 'KINKAI', 'BridgeFlexible': 'BRIDGEFLEXIBLE', 'WallFlexible': 'WALLFLEXIBLE', 'SlopeBoth': 'SLOPEBOTH',
    'Geyser': 'GEYSER', 'HibaDenki': 'HIBADENKI', 'HibaIce': 'HIBAICE', 'HibaWater': 'HIBAWATER', 'HibaPoison': 'HIBAPOISON', 'HibaBubble': 'HIBABUBBLE',
    'Hiba': 'HIBA', 'YBox': 'YBOX', 'XBox': 'XBOX', 'DownWall': 'DOWNWALL', 'CrushJelly': 'CRUSHJELLY', 'CrackPot': 'CRACKPOT', 'StickyFloor': 'STICKYFLOOR',
    'Burning': 'BURNING', 'FireFloor': 'FIREFLOOR', 'TanebiStation': 'TANEBISTATION', 'Icicle': 'ICICLE', 'Tunnel': 'TUNNEL', 'Tateana': 'TATEANA',
    'RopeBranch': 'BRANCH', 'String': 'STRING', 'PullNekko': 'PULLNEKKO', 'Zipline': 'ZIPLINE', 'MoveFloor': 'MOVEFLOOR', 'RopeFishing': 'ROPEFISHING',
    'Fence': 'FENCE', 'HandleBoard': 'HANDLEBOARD', 'Conveyor': 'CONVEYOR', 'Sprinkler': 'SPRINKLER', 'Mush': 'MUSH', 'Komush': 'KOMUSH',
    'PoisonMush': 'POISONMUSH', 'PoisonKomush': 'POISONKOMUSH', 'Hikarikinoko': 'HIKARIKINOKO', 'StickyMush': 'STICKYFLOOR', 'TriggerDoor': 'DOOR',
}
# the editor's own names for objects the game never names on screen
EDITOR_NAMES = {
    # 2026-12-05 (user: "sticky mold (big) looks like a mushroom in game"): the GStickyMush* are the mushrooms that grow on sticky mold; B is 0.75 and
    # C 0.5 of the full one (the Sphere root's RelativeScale3D in their blueprints), the poison one is full size
    'GStickyMush': 'Sticky mushroom', 'GStickyMushB': 'Sticky mushroom (medium)', 'GStickyMushC': 'Sticky mushroom (small)', 'GStickyMushPoison': 'Poison sticky mushroom',
    'GPod': 'Pod (cave base)', 'GDungeonExit': 'Cave exit', 'GDownPortal': 'Hole to the next floor', 'GMadoriRuins': 'Cave entrance',
    'GMadoriPoko': 'Dandori Challenge entrance', 'GMadoriArena': 'Dandori Battle entrance',
    'GMadoriRuinsForExit': 'Cave entrance (exit side)', 'GWaterBox': 'Water volume', 'GWaterBoxNav': 'Water volume (navigation)', 'GAirWallBox': 'Invisible wall',
    'GAirWallFlick': 'Invisible wall (pushes back)', 'GAirWallJump': 'Invisible wall (jump blocker)', 'GNavMeshTrigger': 'Path blocker (opens on trigger)',
    'GNavMeshTriggerClear': 'Path opener', 'GNarrowSpaceBox': 'Camera zone (narrow space)', 'GQuestAreaBox': 'Quest area (box)', 'GQuestAreaSphere': 'Quest area (sphere)',
    'GVehicleBox': 'Squad ride-along zone', 'GVehicleBoxDanger': 'Squad ride-along zone (careful path)', 'GVehicleBoxBungee': 'Squad ride-along zone (bungee)', 'GActorSpawner': 'Spawner', 'GGroupDropManager': 'Group drop manager',
    'GWarpTrigger': 'Warp trigger', 'GKonro': 'Stove burner (fire)', 'GWaterBoxFluctuation': 'Tide water', 'GWaterBoxFluctuationDeep': 'Tide water (deep)', 'GMizunuki': 'Drain plug', 'GMizunukiAnother': 'Drain plug (another)', 'GLookTrigger': 'Look-at trigger', 'GExcavationS': 'Dig spot (small)', 'GExcavationM': 'Dig spot (medium)',
    'GExcavationL': 'Dig spot (large)', 'GOnyonCamp': 'Onion landing spot', 'GPodCamp': 'Pod landing spot', 'GAvatar': 'Player start',
    'GNavMeshTrigger': 'Path opener (opens when the leader walks in)', 'GNavMeshTriggerClear': 'Path opener (opens when what is inside is gone)',
    'GNavMeshTriggerLinkForSplash': 'Path opener (opens when a connected object finishes)',
    'GNoraSpawnerPrologue': 'Wild Pikmin spawner', 'GHoneyLevelPlacement': 'Nectar', 'GPopPlaceActor': 'Dandori Battle spawn point',
    'GPerch': 'Flying enemy perch', 'GPerchTakeOff': 'Flying enemy take-off point', 'GMoveFloor': 'Flying platform', 'GMoveFloorHover': 'Hovering platform',
    'GMoveFloorRound': 'Circling platform', 'GOnyonBootUpRed': 'Red Onion (first landing)', 'GBridgeStation': 'Bridge parts pile',
    'GKinkaiStation': 'Gold nugget pile', 'GOjamaBlock': 'Blocking block', 'GOjamaBlockAir': 'Blocking block (invisible)', 'GSwitchOff': 'Switch',
    'GSwitchOnOff': 'Switch (on / off)', 'GSwitchOnOffRed': 'Switch (on / off, red)', 'GSwitchOnOffGreen': 'Switch (on / off, green)',
    'GCirculator': 'Fan', 'GCirculatorLean': 'Fan (tilted)', 'GMizunuki': 'Drain plug', 'GPressFloor': 'Sinking sand (Meerslug sand)', 'GOnyon': 'Onion',
    'GExcavationUnder': 'Dig spot (under)', 'GExcavationUnderS': 'Dig spot (under, small)', 'GPellet1': 'Pellet 1', 'GPellet5': 'Pellet 5',
    'GGenericPoolActor': 'Generic pool actor', 'GNpcEdit': 'Rescue Corps member (NPC)', 'GNpcEditLeaf': 'Leafling castaway (NPC)', 'GNpcEditLeafPoko': 'Leafling castaway (shop)',
    'GNpcEditGuide': 'Guide NPC', 'GNpcPlaceActor': 'NPC spot', 'GSurvivorA': 'Castaway', 'GSurvivorLeaf': 'Leafling castaway', 'GSurvivorKoppai': 'Castaway (Koppai)',
    'GSurvivorOlimarLeaf': 'Leafling Olimar', 'GTsuyukusa': 'Burgeoning Spiderwort', 'GSplineNightKochappy': 'Dwarf Bulborb (night, path)',
    'GHikariStation': 'Glowcap spot (night)', 'GWasurenagusaMini': 'Lumiknoll (small)',
}


def readable(short):
    n = re.sub(r'^G(?=[A-Z])', '', short)
    n = re.sub(r'(\d+)uu$', r' \1', n)
    n = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', n).replace('_', ' ')
    return n.strip()


def _keys(short):
    """lookup keys for icon rows / text tables, most specific first"""
    k = re.sub(r'^G(?=[A-Z])', '', short)
    up = k.upper()
    c = [up]
    c.append(re.sub(r'^SPLINE', '', up))
    c.append(re.sub(r'^BURROW', '', up))
    c.append(re.sub(r'^NPC', '', up)); c.append(re.sub(r'^NPC|DDB$|LAST$|LEAF$|LEAFPOKO$', '', up))
    if 'NIGHT' in up:
        c += [up.replace('NIGHT', '') + '_NIGHT', up.replace('NIGHT', '')]
    c.append(re.sub(r'(DDB|REVIVE|REVIVEFORHERO|FORHERO|CLOSE|_.*)$', '', up))
    c.append(re.sub(r'[SML]$', '', up))
    c.append(re.sub(r'(\d+UU|PARTS.*|NOPILLAR|CAVE|ANOTHER|B|C|FEW|POISON)$', '', up))
    c.append(up.replace('BOOTUP', 'CARRY'))
    c.append(up.replace('PELPLANT', 'PELPLANT'))
    if up.startswith('PIKMIN'):
        c.append(up)
    seen, out = set(), []
    for x in c:
        if x and x not in seen:
            seen.add(x); out.append(x)
    return out


def _cap(t):
    return t[:1].upper() + t[1:] if t else t


def display_name(short, category=''):
    return _cap(re.sub(r'\[[A-Za-z]+:[^\]]*\]', '', _display_name(short, category)).strip())     # the game's text markup ([Npc:EmphasisStart ...]Moss[...]) is not part of the name


def _display_name(short, category=''):
    if short in EDITOR_NAMES:
        return EDITOR_NAMES[short]
    T = _text_names()
    for k in _keys(short):
        if k in T:
            return T[k]
    base = re.sub(r'^G', '', short)
    for frag, key in sorted(OBJECT_KEYS.items(), key=lambda kv: -len(kv[0])):
        if base.startswith(frag) and key in T:
            extra = base[len(frag):]
            t = T[key]
            t = t[0].upper() + t[1:]
            return t + (' (' + (tell_words(extra) or readable('G' + extra)) + ')' if extra and not re.fullmatch(r'\d+uu', extra) else (' ' + extra.replace('uu', ' cm') if extra else ''))
    return _friendly(short, category) or readable(short)


def _friendly(short, category=''):
    """plain names for families that only have a class name (pellet posies, landing spots, sounds, path variants of enemies …)"""
    b = re.sub(r'^G', '', short)
    m = re.fullmatch(r'Pelplant(\d+)?(DDB)?(Revive)?(ForHero)?', b)
    if m:
        t = 'Pellet posy' + (' (' + m.group(1) + ')' if m.group(1) else '')
        extra = [x for x, on in (('grows back', m.group(3)), ('Dandori Battle', m.group(2)), ("Shipwreck Tale", m.group(4))) if on]
        return t + (' - ' + ', '.join(extra) if extra else '')
    m = re.fullmatch(r'(Pod|Onyon)Camp(Simple|Cave(\d+)|(\d+))', b)
    if m:
        what = 'simple' if m.group(2) == 'Simple' else 'cave ' + str(int(m.group(3)) + 1) if m.group(3) else str(int(m.group(4)) + 1)
        return ('Pod' if m.group(1) == 'Pod' else 'Onion') + ' landing spot (' + what + ')'
    if b == 'OnyonVS':
        return 'Onion (Dandori Battle)'
    m = re.fullmatch(r'BP_AmbientSound(Multi)?_?(.*)', short)
    if m:
        return 'Background sound' + ('s' if m.group(1) else '') + (' (' + readable('G' + m.group(2)).lower() + ')' if m.group(2) else '')
    m = re.fullmatch(r'Spline(.+)', b)
    if m:
        inner = _display_name('G' + m.group(1), category)
        if inner and inner != readable('G' + m.group(1)):
            return inner + ' (walks a path)'
    m = re.fullmatch(r'NoraSpawner(\w*?)(Lock)?', b)
    if m:      # user 2026-11-16: the Pongashi one is a flower (Candypop Bud), the Head one is the real Pikmin spawner (sprouts to pluck)
        k = m.group(1)
        if k == 'Pongashi':
            return 'Candypop Bud'
        if k == 'Head':
            return 'Pikmin sprouts (pluck them)'
        if k == 'Pikmin':
            return 'Wild Pikmin (standing)'
        return 'Wild Pikmin spawner' + (' (' + readable('G' + k).lower() + ')' if k else '')
    plain = {'Charcoal': 'Hot charcoal', 'ExcavationOnyon': 'Dig spot (buried Onion)', 'DemoAreaBox': 'Cutscene area', 'FormationAlignBox': 'Pikmin line-up area',
             'HiddenBoxRoom': 'Hiding spot (room)', 'OjamaBlockRoom': 'Blocking block (room)', 'OjamaBlockRoom02': 'Blocking block (room 2)', 'OjamaBlockRoomDuo': 'Blocking block (double room)',
             'InvisibleWallForWarpCarry': 'Invisible wall (carry tunnel)', 'NavModifierVolumeForSwampBox': 'Swamp path area', 'AffordanceArea': 'Pikmin work area',
             'NarrowSpaceBoxLinkObj': 'Camera zone link', 'WarpTriggerLinkObj': 'Warp trigger link', 'WarpCarryFloorCave': 'Carry tunnel floor (cave)', 'WarpCarryWallCave': 'Carry tunnel wall (cave)',
             'WarpCarryWall': 'Carry tunnel wall', 'PiecePick': 'Raw material', 'KinkaiPick': 'Gold nugget', 'TrampolineOneway': 'Trampoline (one way)', 'TrampolineWideAngle': 'Trampoline (wide)'}
    return plain.get(b)


# ------------------------------------------------------------------------------------------------ user-facing groups
GROUPS = [
    ('Treasures', '#e0b341'), ('Enemies', '#e5604f'), ('Pikmin & Onions', '#ff8f6b'), ('Pellets & nectar', '#4aa3df'), ('Items', '#ffd36b'),
    ('Walls & gates', '#9aa6b2'), ('Bridges & climbing', '#b48a5a'), ('Moving parts', '#4fd0c0'), ('Hazards', '#ff5a36'),
    ('Containers & dig spots', '#c9a36b'), ('Plants & mushrooms', '#6fbf5a'), ('Bases, exits & caves', '#7fd1ff'), ('Survivors & NPCs', '#d0a0ff'),
    ('Logic & triggers', '#b074d8'), ('Enemy paths & points', '#e88fb0'), ('Sound', '#80ffd4'), ('Other', '#888888'), ('Custom', '#39d98a'),
]
GROUP_COLOR = dict(GROUPS)
_RULES = [
    (r'^GSpline|Perch|RestPoint|JumpPoint|TargetPoint|CapturePoint|CaptureThrowPoint|DemoWarpPoint|HideArea', 'Enemy paths & points'),
    (r'Hiba|Burning|FireFloor|StickyFloor|StickyMush|Sprinkler|Tanebi|Icicle|Coldfloor|ColdBox|Charcoal|Elec|Denki(?!Gate)', 'Hazards'),
    (r'VarGate|GateRock|OjamaBlock|Fence|DownWall|TriggerDoor|Door|Wall(?!Flexible)|YBox|XBox|HandleBoard(?!Yellow)', 'Walls & gates'),
    (r'Bridge|WallFlexible|SlopeBoth|RopeBranch|String|Zipline|Valve|Tunnel|Tateana|KinkaiStation|PiecePick|Shizai', 'Bridges & climbing'),
    (r'Conveyor|MoveFloor|HandleBoard|Geyser|PullNekko|RopeFishing|Trampoline|Switch|Circulator|Mizunuki|PressFloor|Neji', 'Moving parts'),
    (r'CrackPot|CrushJelly|Egg|Excavation|HiddenBox|GroupDrop|CrackPlanter', 'Containers & dig spots'),
    (r'^GOnyon(?!Camp)|^GPikmin', 'Pikmin & Onions'),
    (r'^GPellet', 'Pellets & nectar'),
    (r'Tsuyukusa|Bikkuri|AshibaKinoko|Kinoko', 'Plants & mushrooms'),
    (r'Pod|Camp|DungeonExit|DownPortal|MadoriRuins|MadoriPoko|MadoriArena|Dolphin|SpaceBus|Avatar', 'Bases, exits & caves'),
    (r'NoraSpawnerPongashi', 'Plants & mushrooms'),
    (r'NoraSpawner', 'Pikmin & Onions'),
    (r'Box$|Box[A-Z]|Sphere$|Trigger|Spawner|Affordance|NavMesh|NavModifier|QuestArea|PopPlace|Warp|Look', 'Logic & triggers'),
    (r'Survivor|Npc|Lucky|Happy|Wasurenagusa|HikariStation', 'Survivors & NPCs'),
    (r'Honey|Pelplant', 'Pellets & nectar'),
]
_CAT_GROUP = {'Treasure': 'Treasures', 'Enemy': 'Enemies', 'Onion': 'Pikmin & Onions', 'Pikmin': 'Pikmin & Onions', 'Pellet': 'Pellets & nectar',
              'Item': 'Items', 'Plant': 'Plants & mushrooms', 'Mushroom': 'Plants & mushrooms', 'Egg': 'Containers & dig spots', 'Camp': 'Bases, exits & caves',
              'Pod': 'Bases, exits & caves', 'NPC': 'Survivors & NPCs', 'LostItem': 'Survivors & NPCs', 'Sound': 'Sound', 'VS': 'Logic & triggers'}


def group_of(c):
    short, cat = c['name'], c.get('category', '')
    if cat == 'Treasure':
        return 'Treasures'
    if cat == 'Sound':
        return 'Sound'
    if cat == 'Enemy' and not re.search(r'^GSpline|Perch|Point|Burrow|HideArea|GenericPool', short):
        return 'Enemies'
    for rx, g in _RULES:
        if re.search(rx, short):
            return g
    return _CAT_GROUP.get(cat, 'Other')


# symbols for objects without a picture of their own (the UI draws them): (glyph, colour)
GLYPHS = [
    (r'Water', ('≈', '#3b78c9')), (r'AirWall', ('W', '#dfe6ee')), (r'NavMesh|NavModifier', ('⇢', '#2fbf8a')), (r'NarrowSpace|Camera', ('◉', '#4aa3df')),
    (r'Quest', ('!', '#ffb300')), (r'Vehicle', ('!', '#ff7043')), (r'Spawner|GroupDrop', ('+', '#b074d8')), (r'Warp', ('»', '#7e57c2')),
    (r'Look', ('◉', '#90a4ae')), (r'Trigger(?!Door)', ('T', '#ffd54f')), (r'Sound', ('S', '#80ffd4')), (r'Spline|Point|Perch|HideArea', ('~', '#e88fb0')),
    (r'Affordance', ('H', '#a1887f')), (r'PopPlace', ('▲', '#ef5350')), (r'Avatar', ('A', '#ffffff')),
    (r'Excavation', ('▲', '#c9a36b')), (r'Portal', ('◎', '#7fd1ff')), (r'Demo', ('▶', '#90a4ae')), (r'Formation', ('⋯', '#90a4ae')),
    (r'Pool|NpcPlace', ('P', '#888888')), (r'OjamaBlockAir', ('B', '#9aa6b2')),
]


def glyph_for(short):
    for rx, g in GLYPHS:
        if re.search(rx, short):
            return g
    return None


# ------------------------------------------------------------------------------------------------ pictures
@lru_cache(maxsize=1)
def _icon_rows():
    p = config.ASSETS_JSON / 'Carrot4/Content/Carrot4/Core/GActor/DT_ActorTexture.uasset.json'
    try:
        rows = json.load(open(p))['exports'][0]['rows']
    except Exception:
        return {}
    out = {}
    for k, v in rows.items():
        soft = ((v or {}).get('Texture2D') or {}).get('soft') or ''
        if soft:
            out[k.upper()] = soft.split('.')[0]          # /Game/Carrot4/UI/.../T_ui_Icon_Gensei_CHAPPY_D
    return out


@lru_cache(maxsize=1)
def _icon_files():
    root = config.LEGACY / ICON_SRC
    out = {}
    for d in ('Gensei', 'Otakara', 'Onyon', 'ShopItem', 'BagItem'):
        for f in (root / d).glob('*.uasset') if (root / d).exists() else []:
            stem = f.stem
            key = re.sub(r'^T_ui_Icon_(Gensei|Otakara|Onyon|ShopItem|BagItem)_', '', stem)
            key = re.sub(r'_D$', '', key).upper()
            out.setdefault(key, '/Game/Carrot4/UI/Common/Icon/Sourceimages/%s/%s' % (d, stem))
    return out


def game_icon(short):
    """/Game path of the game's own UI icon for this class, or None"""
    rows, files = _icon_rows(), _icon_files()
    for k in _keys(short):
        if k in rows:
            return rows[k]
        if k in files:
            return files[k]
    return None


def _bp_json(cls_or_pkg):
    pkg = cls_or_pkg.split('.')[0]
    p = config.ASSETS_JSON / (pkg.replace('/Game/', 'Carrot4/Content/') + '.uasset.json')
    try:
        return json.load(open(p))
    except Exception:
        return None


# objects drawn with another class's model (user 2026-11-16: the Candypop Bud spawner shows the bud; the sprout spawner shows a sprout)
LOOK_AS = {'GNoraSpawnerPongashi': '/Game/Carrot4/Placeables/Objects/Pongashi/GPongashi.GPongashi_C',
           'GNoraSpawnerPongashiLock': '/Game/Carrot4/Placeables/Objects/Pongashi/GPongashi.GPongashi_C',
           'GNoraSpawnerHead': '/Game/Carrot4/Placeables/Pikmin/GPikminHead.GPikminHead_C',
           'GNoraSpawnerHeadLock': '/Game/Carrot4/Placeables/Pikmin/GPikminHead.GPikminHead_C'}


def _look_as(cls):
    return LOOK_AS.get((cls or '').split('.')[-1].replace('_C', ''))


def mesh_for(cls, depth=0):
    """the main 3D model of a placeable class (skeletal mesh preferred, shadows / collision helpers skipped), following parent classes"""
    if _look_as(cls) and depth == 0:
        return mesh_for(_look_as(cls), 1)
    d = _bp_json(cls)
    if not d or depth > 5:
        return None
    ims = [i for i in d.get('imports', []) if isinstance(i, str)]
    good = lambda i: not re.search(r'(?i)shadow|collision|cylinder|_col\b|/Common/|Dummy|Debug|Silhouette', i)   # Silhouette: the black shadow body
                                                                                                                # (Orange Bulborb, night enemies) - their real model is the other one / the parent's
    # the mesh on the class's MAIN mesh part, when it is visible (the cave entrance: not the hidden 'completed' flag listed first)
    for want in ('CarrotSkeletalMesh_GEN_VARIABLE', 'CarrotStaticMesh_GEN_VARIABLE'):
        for e in d.get('exports', []):
            pr = e.get('properties') or {}
            ref = pr.get('SkeletalMesh') or pr.get('StaticMesh')
            if e.get('name') == want and isinstance(ref, dict) and ref.get('object') and good(ref['object']) and not pr.get('bHiddenInGame') and pr.get('bVisible') is not False:
                return ref['object'].split('.')[0]
    hidden = {str((e.get('properties') or {}).get('SkeletalMesh', {}).get('object', '')).split('.')[0] for e in d.get('exports', [])
              if isinstance((e.get('properties') or {}).get('SkeletalMesh'), dict) and ((e.get('properties') or {}).get('bHiddenInGame') or (e.get('properties') or {}).get('bVisible') is False)}
    sk = [i.split('.')[0] for i in ims if '/SK_' in i and good(i) and i.split('.')[0] not in hidden]
    sm = [i.split('.')[0] for i in ims if '/SM_' in i and good(i) and i.split('.')[0] not in hidden]
    if sk or sm:
        return (sk or sm)[0]
    me = cls.split('.')[0]
    short = me.split('/')[-1]
    twin = short.replace('Night', '', 1) if short.startswith('GNight') else None      # GNightChappy -> GChappy (night enemies reuse the day model)
    cand = [i for i in ims if re.search(r'/Placeables/.*/G[A-Za-z0-9_]+$', i) and i != me]
    cand.sort(key=lambda i: (i.split('/')[-1] != twin, ('/Teki/' in me) != ('/Teki/' in i)))   # the day twin, then the same kind (enemy parents first)
    for i in cand:                                  # parent blueprint class
        m = mesh_for(i + '.' + i.split('/')[-1] + '_C', depth + 1)
        if m:
            return m
    return None


def _exports_up(cls, depth=0):
    """(class, export) of the class and its parent blueprints, nearest first"""
    d = _bp_json(cls)
    if not d or depth > 6:
        return
    for e in d.get('exports', []):
        yield cls, e
    me = cls.split('.')[0]
    for i in d.get('imports', []):
        if isinstance(i, str) and re.search(r'/Placeables/.*/G[A-Za-z0-9_]+$', i) and i != me:
            yield from _exports_up(i + '.' + i.split('/')[-1] + '_C', depth + 1)


def _comp_transform(cls, comp):
    """RelativeLocation / Rotation / Scale3D of the component 'comp' as the parent blueprints set it"""
    loc = rot = sc = None
    for c, e in _exports_up(cls):
        if c == cls or (e.get('name') or e.get('object_name') or e.get('ObjectName')) != comp:
            continue
        pr = e.get('properties') or {}
        loc = loc if loc is not None else pr.get('RelativeLocation')
        rot = rot if rot is not None else pr.get('RelativeRotation')
        sc = sc if sc is not None else pr.get('RelativeScale3D')
    return loc, rot, sc


def _stand_turn(cls):
    """Paper bags (GYBoxBase): the model file is the FALLEN bag; the game stands it up with the turn its collision parts (Col_C, modelled lying
    exactly like the model) carry: Roll 270. Returns [pitch, yaw, roll] of that turn, or None."""
    return None      # user 2026-10-20: "it is on its side and the Pikmin push it so it slides into place" - the bag LIES as stored (level + model file); no stand-up turn
    ups = list(_exports_up(cls))
    if not any(c.split('.')[0].endswith('/GYBoxBase') for c, _ in ups):
        return None                                      # only checked for paper bags (moving floors / the cube: not measured)
    for c, e in ups:
        if (e.get('name') or e.get('object_name') or e.get('ObjectName')) == 'Col_C_GEN_VARIABLE':
            r = (e.get('properties') or {}).get('RelativeRotation')
            if r and any(abs(float(r.get(k, 0))) > 1 for k in ('Pitch', 'Roll')):
                return [float(r.get(k, 0.0)) for k in ('Pitch', 'Yaw', 'Roll')]
    return None


def model_for(cls):
    """{mesh, loc, rot, scale} of the class's main model for the 3D view: the mesh (mesh_for; path objects GSpline* have none)
    plus the mesh component's own offset / turn / size from the blueprint (most have none)"""
    if _look_as(cls):
        out = model_for(_look_as(cls))
        if out and 'Head' in cls.split('.')[-1]:
            out['scale'] = [2.0, 2.0, 2.0]            # a sprout is a few cm: shown twice its size so the spawner is easy to find
        return out
    mesh = mesh_for(cls)
    if not mesh:
        short = cls.split('.')[-1].replace('_C', '')
        # path objects (GSpline*) get no model (user 2026-12-05 "why is there an extra bulbear model for the path ... can we remove it"): all 15 game
        # kinds are RouteSplineActor / GSplineChaserBase with only a spline + scene root - no mesh, they never spawn the enemy; the walker is its own object
        return None
    out = {'mesh': mesh, 'loc': [0.0, 0.0, 0.0], 'rot': [0.0, 0.0, 0.0], 'scale': [1.0, 1.0, 1.0]}
    seen, todo = set(), [cls]
    while todo:
        c = todo.pop(0)
        d = _bp_json(c)
        if not d or c in seen or len(seen) > 6:
            continue
        seen.add(c)
        for e in d.get('exports', []):
            pr = e.get('properties') or {}
            ref = (pr.get('SkeletalMesh') or pr.get('StaticMesh') or {}).get('object', '') if isinstance(pr.get('SkeletalMesh') or pr.get('StaticMesh'), dict) else ''
            if ref.split('.')[0] == mesh:
                comp = e.get('name') or e.get('object_name') or e.get('ObjectName')
                v = pr.get('RelativeLocation'); r = pr.get('RelativeRotation'); sc = pr.get('RelativeScale3D')
                if v is None or r is None or sc is None:             # a child class that only swaps the model keeps the base class's offset (paper bags)
                    bv, br, bs = _comp_transform(c, comp)
                    v = v if v is not None else bv; r = r if r is not None else br; sc = sc if sc is not None else bs
                v, r, sc = v or {}, r or {}, sc or {}
                out['loc'] = [float(v.get(k, 0.0)) for k in 'XYZ']
                out['rot'] = [float(r.get(k, 0.0)) for k in ('Pitch', 'Yaw', 'Roll')]
                out['scale'] = [float(sc.get(k, 1.0)) for k in 'XYZ']
                if comp == 'CarrotSkeletalMesh_GEN_VARIABLE':      # creatures (GTekiBase): the model hangs under the root 'Sphere'; a size set on that root
                    for _c, _e in _exports_up(cls):                # sizes the model too (2026-12-05: GStickyMushB 0.75 / C 0.5, GMushL 1.2, GKomushS 0.8 ... drawn full size)
                        if (_e.get('name') or _e.get('object_name')) == 'Sphere_GEN_VARIABLE' and (_e.get('properties') or {}).get('RelativeScale3D'):
                            rs = _e['properties']['RelativeScale3D']; f = [float(rs.get(k, 1.0)) for k in 'XYZ']
                            out['scale'] = [a * b for a, b in zip(out['scale'], f)]; out['loc'] = [a * b for a, b in zip(out['loc'], f)]
                            break
                stand = _stand_turn(c)
                if stand is not None and '/SK_' in mesh and not any(out['rot']):
                    out['stand'] = stand
                return out
        me = c.split('.')[0]
        todo += [i + '.' + i.split('/')[-1] + '_C' for i in d.get('imports', []) if isinstance(i, str) and re.search(r'/Placeables/.*/G[A-Za-z0-9_]+$', i) and i != me]
    return out


def icon_path(short):
    p = ICONS / (re.sub(r'[^A-Za-z0-9_]', '_', short) + '.png')
    return p


def export_game_icons(shorts, log=lambda m: None):
    """export the game UI icons of these classes to cache/icons (one CUE4Parse run)"""
    ICONS.mkdir(parents=True, exist_ok=True)
    todo = {}
    for s in shorts:
        if icon_path(s).exists():
            continue
        g = game_icon(s)
        if g:
            todo.setdefault(g, []).append(s)
    if not todo:
        return 0
    tmp = Path(tempfile.mkdtemp())
    (tmp / 'list.txt').write_text('\n'.join('legacy111/Carrot4/Content/Carrot4' + g[len('/Game/Carrot4'):] for g in todo))
    env = dict(os.environ, DOTNET_ROLL_FORWARD='Major')
    _state['total'] = len(todo)
    subprocess.run([str(config.DOTNET), str(EXPORT), str(config.LEGACY), '@' + str(tmp / 'list.txt'), '.'], cwd=tmp, env=env, capture_output=True, text=True, timeout=3600)
    n = 0
    from . import gamemeshes as GM
    for f, name in GM.exported(tmp, '.png'):        # Mac: one long name with backslashes; Windows: real folders (2026-12-09)
        stem = name.split('/')[-1][:-4]
        for g, ss in todo.items():
            if g.split('/')[-1].lower() == stem.lower():
                for s in ss:
                    n += GM.place(f, icon_path(s))             # retried while Windows keeps it locked; a locked one is skipped, not the rest (2026-12-10)
    shutil.rmtree(tmp, ignore_errors=True)
    log('library: %d game icons exported' % n)
    return n


def prepare_icons_async():
    """start exporting every game icon in the background (first run only; ~1 minute)"""
    with _lock:
        if _state['running']:
            return dict(_state)
        _state.update(running=True, error='')

    def run():
        try:
            export_game_icons([c['name'] for c in gameindex.build_catalog()])
        except Exception as ex:
            _state['error'] = str(ex)
        finally:
            _state['running'] = False
            _state['done'] = 1
            library.cache_clear()
    threading.Thread(target=run, daemon=True).start()
    return dict(_state)


def icon_status():
    return dict(_state, cached=len(list(ICONS.glob('*.png'))) if ICONS.exists() else 0)


def save_thumbnail(short, data: bytes):
    """a thumbnail the UI rendered from the class's model"""
    if not data.startswith(b'\x89PNG'):
        raise ValueError('not a PNG')
    ICONS.mkdir(parents=True, exist_ok=True)
    p = icon_path(short)
    if p.exists() and game_icon(short):
        return {'kept': 'game icon'}
    p.write_bytes(data)
    library.cache_clear()
    return {'saved': p.name}


# ------------------------------------------------------------------------------------------------ custom creatures
def apex_creatures():
    """Apex framework creatures (apex-framework/enemies/*.enemy.json) as library entries. Placing one needs its own mod (apex-<id>) enabled."""
    out = []
    d = APEX / 'enemies'
    if not d.exists():
        return out
    try:
        from . import enemies as EN, gates as GT
    except Exception:
        return out
    for f in sorted(d.glob('*.enemy.json')):
        try:
            de = json.load(open(f))
        except Exception:
            continue
        host = (de.get('host') or {}).get('class')
        if not host or not de.get('id'):
            continue
        if de.get('bulb'):
            cls = GT.static_class_path({'cls': de.get('assetName') or de['id'], 'base': host})
            GT.CUSTOM_CLASS[cls] = (de.get('host') or {}).get('placementTemplate') or host
        else:
            cls = EN.class_path({'id': de['id'], 'base': host})
            EN.CUSTOM_CLASS[cls] = host
        icon = None
        for cand in (d / ('%s.ddt-icon.png' % de['id']), APEX / str(de.get('icon') or '_none_')):
            if cand.exists() and cand.suffix == '.png':
                icon = cand
                break
        if icon:
            ICONS.mkdir(parents=True, exist_ok=True)
            dst = icon_path('apex_' + de['id'])
            if not dst.exists() or dst.stat().st_mtime < icon.stat().st_mtime:
                shutil.copy2(icon, dst)
        hshort = host.split('.')[-1].replace('_C', '')
        out.append({'cls': cls, 'name': de.get('name') or de['id'], 'short': cls.split('.')[-1].replace('_C', ''), 'category': 'Enemy',
                    'group': 'Custom', 'color': GROUP_COLOR['Custom'], 'custom': 'apex', 'apexId': de['id'], 'base': host,
                    'icon': ('apex_' + de['id']) if icon else (hshort if icon_path(hshort).exists() else None),
                    'mesh': None if icon else mesh_for(host), 'model': model_for(host), 'thumbKey': None if icon else hshort, 'glyph': None, 'requires': 'apex-' + de['id'], 'count': 0, 'maps': [],
                    'desc': 'Custom creature (Apex framework). Its own mod "apex-%s" must be enabled in the emulator too.' % de['id']})
    return out


# ------------------------------------------------------------------------------------------------ the library
_FAMILY = None
# the game's family table lists the Dwarf Bulborb lines as Breadbug; the Piklopedia shows them as Grub-Dog
FAMILY_FIX = {'KOCHAPPY': 'Grub-Dog', 'TENKOCHAPPY': 'Grub-Dog'}


def family_of(short):
    """the Piklopedia family of a creature (GenseiFamilyName: Grub-Dog, Blowhog, Dweevil ...), None for everything else"""
    global _FAMILY
    if _FAMILY is None:
        _FAMILY = {}
        try:
            from . import texts
            for e in texts.entries('GenseiFamilyName', '', 1000):
                if e['text'] and e['text'] not in ('???', 'Error'):
                    _FAMILY[e['key'].upper()] = re.sub(r'\[[A-Za-z]+:[^\]]*\]', '', e['text']).strip()
        except Exception:
            pass
        _FAMILY.update(FAMILY_FIX)
    for k in _keys(short):
        if k in _FAMILY:
            return _FAMILY[k]
    return None


@lru_cache(maxsize=1)
def library():
    out = []
    for c in gameindex.build_catalog():
        short = c['name']
        grp = group_of(c)
        has_icon = icon_path(short).exists()
        gi = game_icon(short)
        gl = None if (gi or has_icon or _look_as(c['cls'])) else glyph_for(short)
        mesh = None if (gi or gl) else mesh_for(c['cls'])
        if not (gi or has_icon or gl or mesh):
            gl = ('•', GROUP_COLOR.get(grp, '#888'))
        out.append({'cls': c['cls'], 'short': short, 'name': display_name(short, c['category']), 'category': c['category'], 'group': grp,
                    'color': GROUP_COLOR.get(grp, '#888'), 'icon': short if has_icon else None, 'gameIcon': bool(gi), 'mesh': mesh,
                    'glyph': gl, 'count': c['count'], 'maps': c['maps'], 'files': c.get('files', {}), 'model': model_for(c['cls']),
                    'family': family_of(short) if grp in ('Enemies', 'Custom') else None})
    out += apex_creatures()
    _tell_apart(out + list(extra_items()))       # with the treasures only enemies carry: Olimar's ship parts are spread over both lists
    return out


# words in class names that tell same-named things apart (the night copy of an enemy, the small jug, the cave clay bridge ...)
TELL_WORDS = {'Night': 'night', 'Burrow': 'buried', 'Cave': 'cave', 'DDB': 'Dandori Battle', 'Last': 'last', 'Another': 'other kind', 'Npc': 'NPC',
              'S': 'small', 'M': 'medium', 'L': 'large', 'B': 'big', 'Few': 'few', 'Poison': 'poison', 'Mush': 'mushroom', 'Parts': 'piece',
              'Ota': 'treasure', 'Madori': 'cave', 'Close': 'close', 'Floor': '', 'Nav': 'path helper'}
SIZE_CODES = {'S', 'M', 'L', 'B'}


def _tokens(short):
    """class name -> words: GStickyFloorPoisonFew -> Sticky Floor Poison Few, GCrushJelly_M -> Crush Jelly M, GFireFloor175uu -> Fire Floor 175uu"""
    s = re.sub(r'^G(?=[A-Z])', '', short)
    head, *tail = s.split('_')                 # a part after '_' is one word / phrase (_LivingRoom = living room, _Heuchera02)
    return re.findall(r'\d+uu|\d+|[A-Z]+(?![a-z])|[A-Z][a-z]+|[a-z]+', head) + [t for t in tail if t]


def _word(t):
    m = re.fullmatch(r'(\d+)uu', t)
    if m:
        return '%g m' % (int(m.group(1)) / 100)
    if t in TELL_WORDS:
        return TELL_WORDS[t]
    if t.isdigit():
        return str(int(t))
    m = re.fullmatch(r'([A-Za-z]+?)0*(\d+)', t)
    if m:
        return _word(m.group(1)) + ' ' + m.group(2)
    return readable('G' + t).lower() if not t.isupper() else t


def tell_words(extra):
    """the rest of a class name after its family (YBox + SmallAnother, VarGateSoft + NoPillar) as one phrase: 'small other kind', 'no pillar'"""
    return ' '.join(dict.fromkeys(w for w in (_word(t) for t in _tokens('G' + extra)) if w))


def _tell_apart(items):
    """cards with the same name in the same group get a short difference from their class names, so a player can tell them apart without the
    class name (round 2026-10-22: 29 names were shared by 79 cards: 'Bulborb' twice (one is the night copy), 'Hydro jelly' S / M / L ...)"""
    from collections import defaultdict
    same = defaultdict(list)
    for it in items:                           # from the game's own name: the cached drop-only list meets a rebuilt library again
        it.setdefault('gameName', it.get('name'))
        it['name'] = it['gameName']
        same[(it.get('group'), it.get('name'))].append(it)
    for (_, name), its in same.items():
        if len(its) < 2 or not name:
            continue
        toks = {id(it): _tokens(it.get('short') or '') for it in its}
        common = set.intersection(*(set(t) for t in toks.values()))
        left = {k: [t for t in v if t not in common] for k, v in toks.items()}
        codes = all(len(v) == 1 and re.fullmatch(r'[A-Z]{1,2}', v[0]) for v in left.values())
        if codes and not all(v[0] in SIZE_CODES for v in left.values()):      # Olimar's ship parts: GOtaHeroPartsAA / W / X - letters, no meaning: numbered
            for n, it in enumerate(sorted(its, key=lambda i: (len(i['short']), i['short'])), 1):
                it['name'] = '%s %d' % (name, n)
            continue
        tell = {}
        for it in its:
            words = [w for w in (_word(t) for t in left[id(it)]) if w]
            tell[id(it)] = ', '.join(dict.fromkeys(words))
        seen = defaultdict(list)
        for it in its:
            seen[tell[id(it)]].append(it)
        for t, grp in seen.items():
            for n, it in enumerate(sorted(grp, key=lambda i: i['short']), 1):
                extra = t + (' %d' % n if len(grp) > 1 else '')
                if extra.strip():
                    it['name'] = '%s (%s)' % (name, extra.strip())
    again = defaultdict(list)                  # a name made here that another card already had (Sticky mold (poison) = GStickyFloorPoison and GStickyMushPoison)
    for it in items:
        again[(it.get('group'), it.get('name'))].append(it)
    for (_, name), its in again.items():
        if len(its) > 1 and name:
            for n, it in enumerate(sorted(its, key=lambda i: i['short']), 1):
                it['name'] = '%s %d' % (name, n)


@lru_cache(maxsize=1)
def extra_items():
    """things the game uses but never places in a map (treasures only enemies carry, Pikmin and nectar as drops ...): names and pictures for the pickers,
    not placeable (user 2026-10-21: drop lists showed GOtaLaFrance_C without a picture). Missing game icons are exported in the background."""
    from . import params, treasures
    cat = gameindex.catalog_lookup()
    out, need = [], []
    placed = sorted((c for c in gameindex.build_catalog() if c['name'].startswith('GOta')), key=lambda c: -c['count'])
    def base_for(short):                # the placed treasure it is written from: the closest name (same family, e.g. GOtaHeroParts*), else the most placed one
        best = max(placed, key=lambda c: (len(os.path.commonprefix([c['name'], short])), c['count']))
        return best['cls'] if len(os.path.commonprefix([best['name'], short])) > 4 else placed[0]['cls']
    for c in params.drop_choices():
        cls = c['cls']
        if not cls or cls in cat or '.' not in cls:
            continue
        short = cls.split('.')[-1][:-2] if cls.endswith('_C') else cls.split('.')[-1]
        category = 'Treasure' if short.startswith('GOta') else 'Pikmin' if short.startswith('GPikmin') else 'Item'
        has_icon = icon_path(short).exists()
        if not has_icon and game_icon(short):
            need.append(short)
        out.append({'cls': cls, 'short': short, 'name': display_name(short, category), 'category': category, 'group': 'Treasures' if category == 'Treasure' else 'Other',
                    'color': GROUP_COLOR.get('Treasures', '#888'), 'icon': short if (has_icon or game_icon(short)) else None, 'gameIcon': bool(game_icon(short)), 'mesh': None,
                    'glyph': None if (has_icon or game_icon(short)) else ('•', '#888'), 'count': 0, 'maps': [], 'model': model_for(cls),
                    'noPlace': category != 'Treasure', 'onlyDropped': True})
        if category == 'Treasure':      # placeable like any treasure (user 2026-10-21): written from a placed treasure's entry with this class
            treasures.CUSTOM_CLASS.setdefault(cls, base_for(short)); out[-1]['base'] = treasures.CUSTOM_CLASS[cls]
    # (2026-11-24 Colossal Caverns, user: "There are 239 unique treasures in the game"): treasures with a model that no map places and no drop list
    # names (GOtaJoyConR, GOtaYamashinju ...) - placeable the same way; the *UNI rows have no model of their own (combined sets) and stay out
    try:
        rows = None
        d = json.load(open(config.ASSETS_JSON / 'Carrot4/Content/Carrot4/Core/GActor/DT_OtakaraParameter.uasset.json'))
        rows = next(e.get('rows') or (e.get('properties') or {}).get('Rows') for e in d['exports'] if (e.get('rows') or (e.get('properties') or {}).get('Rows')))
        have = {o['cls'] for o in out}
        for v in (rows or {}).values():
            short = v.get('ActorName') or ''
            if not short.startswith('GOta') or re.search(r'HeroParts|VS|Kinkai', short):
                continue
            if not (config.ASSETS_JSON / ('Carrot4/Content/Carrot4/Placeables/Objects/Otakara/%s.uasset.json' % short)).exists():
                continue
            cls = '/Game/Carrot4/Placeables/Objects/Otakara/%s.%s_C' % (short, short)
            if cls in cat or cls in have:
                continue
            has_icon = icon_path(short).exists()
            if not has_icon and game_icon(short):
                need.append(short)
            out.append({'cls': cls, 'short': short, 'name': display_name(short, 'Treasure'), 'category': 'Treasure', 'group': 'Treasures', 'color': GROUP_COLOR.get('Treasures', '#888'),
                        'icon': short if (has_icon or game_icon(short)) else None, 'gameIcon': bool(game_icon(short)), 'mesh': None, 'glyph': None if (has_icon or game_icon(short)) else ('•', '#888'),
                        'count': 0, 'maps': [], 'model': model_for(cls), 'noPlace': False, 'onlyDropped': True})
            treasures.CUSTOM_CLASS.setdefault(cls, base_for(short)); out[-1]['base'] = treasures.CUSTOM_CLASS[cls]
    except Exception:
        pass
    if need:
        import threading
        threading.Thread(target=lambda: export_game_icons(need), daemon=True).start()
    return out


GROUP_HELP = {
    'Treasures': 'Things the Pikmin carry back to the ship: put them somewhere a little hard to reach.',
    'Enemies': 'Creatures that fight the Pikmin. Their territory ring shows how far they chase.',
    'Pikmin & Onions': 'Wild Pikmin to pluck, Onions and Pikmin sprouts.',
    'Pellets & nectar': 'Pellets (more Pikmin), pellet posies and nectar.',
    'Items': 'Bombs, ice blasts and other things the Captain can pick up.',
    'Walls & gates': 'Gates to break, paper bags to push, boxes and blocks: they close a way until the Pikmin deal with them.',
    'Bridges & climbing': 'Bridges to build, climbing walls, ropes, ziplines and tunnels.',
    'Moving parts': 'Buttons, moving walkways, platforms, fans and geysers. Connect buttons to what they move (Connections).',
    'Hazards': 'Fire, electricity, water spouts, ice and sticky floors: only the right Pikmin type gets through.',
    'Containers & dig spots': 'Pots, jellies and dirt mounds that hide something inside (choose what in "Contents").',
    'Plants & mushrooms': 'Plants and mushrooms that drop nectar, seeds or spicy spray.',
    'Bases, exits & caves': 'Landing spots, cave entrances, exits and holes to the next floor. To connect a cave entrance to a cave: select it, then Connections ▸ "Leads to" (which cave floor) and "You come out at".',
    'Survivors & NPCs': 'Castaways to rescue and other people.',
    'Logic & triggers': 'Invisible helpers: path openers, quest areas, warps. They make things happen.',
    'Enemy paths & points': 'Paths and points enemies walk along or wait at.',
    'Sound': 'Background sounds of the map.', 'Other': 'Everything else (rarely needed).', 'Custom': 'Your own copies of enemies and treasures, and Apex creatures.'}


def groups():
    return [{'name': g, 'color': c, 'help': GROUP_HELP.get(g, '')} for g, c in GROUPS]


def lookup(cls):
    for e in library():
        if e['cls'] == cls:
            return e
    return None


# ------------------------------------------------------------------------------------------------ "what is this?" (hover card, inspector)
@lru_cache(maxsize=1)
def _descs():
    from . import texts
    out = {}
    for tb, who in (('OtakaraDescOlimar', "Olimar's notes"), ('OtakaraDesc', 'Treasure notes'), ('GenseiDescOlimar', "Olimar's notes"), ('GenseiDesc', 'Piklopedia'), ('ItemDescription', 'Item')):
        try:
            for e in texts.entries(tb, '', 5000):
                t = re.sub(r'\s*\r?\n\s*', ' ', e['text'] or '').strip()
                if t and t not in ('???', 'Error'):
                    out.setdefault(e['key'].upper(), (t, who))
        except Exception:
            continue
    return out


# what one kind of object does, in plain words (from its game data; GAME-unchecked where it says so)
CLASS_HELP = {
    'GWarpTrigger': 'A warp: when the Captain walks into this box he is moved to its target spot (purple arrow), with Oatchi and the Pikmin close by. '
                    'The game uses it for small hops (up a step, onto a shelf). Select it and use "Pick where it takes you" to change the target.',
    'GWarpTriggerLinkObj': 'A warp that belongs to an object (a pipe, a hole): the Captain enters it by pressing the button there and comes out at the target. '
                           'Its target and linked object are in its settings.',
    'GKonro': 'The kitchen stove\'s burner ("konro" = gas stove): the fire on the stove. In Hero\'s Hideaway a cave entrance sits right on top of it. '
              '(From its name and place; what turns its flame on and off is not checked in the game yet.)',
    'GWaterBoxFluctuation': 'The tide (Serene Shores): water whose level rises and falls with the time of day. Main settings: how many cm it rises, how many seconds a rise '
                            'or fall takes, and whether it follows the time of day. Put more of them where the beach should flood.',
    'GWaterBoxFluctuationDeep': 'The tide in deep water: rises and falls with the time of day (usually less). Same settings as the tide water.',
    'GMizunuki': 'A drain plug: when the Pikmin pull it, the water box with the same water id goes down by its "water level change" (Serene Shores pools).',
    'GVehicleBox': 'Where the Captain is carried along (fan wind, ropes, bungees), the Pikmin and Oatchi ride along in formation instead of being left behind. '
                   'These boxes sit in chains along such routes. (Read from its settings: line up, follow the path; not yet checked in the game.)',
    'GVehicleBoxBungee': 'Like the ride-along zone, for bungee jumps: the squad comes along on the bungee. (From its settings; not yet checked in the game.)',
    'GVehicleBoxDanger': 'Like the ride-along zone, but the squad follows the Captain\'s path exactly (careful spots, narrow ledges). (From its settings; not yet checked in the game.)',
}


@lru_cache(maxsize=4096)
def describe(cls):
    """{name, group, help (what this kind of thing does), note (the game's own text for treasures / creatures / items), noteFrom}"""
    short = str(cls).split('/')[-1].split('.')[0]
    it = next((i for i in library() if i.get('short') == short), None) or {}
    D = _descs()
    note = next((D[k] for k in _keys(short) if k in D), None)
    return {'name': it.get('name') or display_name(short), 'group': it.get('group'), 'help': CLASS_HELP.get(short) or GROUP_HELP.get(it.get('group'), ''),
            'note': note[0] if note else None, 'noteFrom': note[1] if note else None}
