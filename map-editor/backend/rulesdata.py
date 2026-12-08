"""Game rules window: the game-wide data tables with friendly labels (start of the game, shop, items, camera, Pikmin, Dandori
Battle, assist mode ...). Every row is shown with row_view (flat + nested values) and edited as normal project dataEdits."""
from functools import lru_cache
from . import config

GROUPS = [
    ('Start of the game & presets', [('Carrot4/Core/PresetStart/DT_PresetStart', 'Start presets (day, Pikmin, unlocks per save state)'), ('Carrot4/Core/PresetStart/DT_PresetStartItem', 'Starting items'),
                                     ('Carrot4/Core/PresetPikmin/DT_PresetPikmin', 'Pikmin presets per area'), ('Carrot4/Core/PresetStart/DT_PresetStartHappy', 'Oatchi skill presets'),
                                     ('Carrot4/Core/PresetStart/DT_PresetStartQuest', 'Quest presets')]),
    ('Shop & items', [('Carrot4/Core/Shop/DT_Shop', 'Shop (prices, unlocks)'), ('Carrot4/Core/ItemFunction/DT_ItemFunctionParameter', 'Item effects (bombs, sprays, gadgets)'),
                      ('Carrot4/Core/AssistPlay/DT_AssistPlayLotteryItem', 'Assist mode item lottery')]),
    ('Pikmin & creatures', [('Carrot4/Core/GActor/DT_PikminProperty', 'Pikmin walking / running speeds'), ('Carrot4/Core/GActor/DT_TekiParameter', 'All enemy stats'),
                            ('Carrot4/Core/GActor/DT_OtakaraParameter', 'All treasure values'), ('Carrot4/Core/GActor/DT_FreezeDropItem', 'Frozen enemy drops')]),
    ('Dandori Battle & challenges', [('Carrot4/Core/Cave/DT_DDBHandicapTable', 'Dandori Battle handicaps'), ('Carrot4/Core/Cave/DT_DDBLocalLevelTable', 'Dandori Battle stages'),
                                     ('Carrot4/Core/Cave/CaveOtakaraCollectRankTable', 'Challenge medal scores')]),
    ('Gear, Oatchi & items', [('Carrot4/Core/GActor/DT_OrimaEquipParameter', 'Captain gear upgrades (scanner, health, armour, boots, headlamp, Rescue Kit)'),
                              ('Carrot4/Core/GActor/DT_HappyEquipParameter', 'Oatchi gear upgrades (health, armour, speed)'),
                              ('Carrot4/Core/GActor/DT_PikminInsteadItem', 'Items given instead of Pikmin'), ('Carrot4/Core/GActor/DT_DropItemParameter', 'Dropped things (Pikmin heads, items): drop settings'),
                              ('Carrot4/Core/GActor/DT_MoveSpeedRate', 'Move speed on sticky floors / water / snow ...')]),
    ('People (NPCs)', [('Carrot4/Core/GActor/DT_NpcInfo', 'Rescued people: info'), ('Carrot4/Core/GActor/DT_NpcRole', 'Rescued people: roles at the base'),
                       ('Carrot4/Core/GActor/DT_NPCAIParameter', 'Rescued people: idle behaviour')]),
    ("Olimar's Shipwreck Tale", [('Carrot4/Core/PresetStart/HeroStory/DT_HeroStory', 'Shipwreck Tale days / presets'), ('Carrot4/Core/PresetStart/HeroStory/DT_HeroStoryList', 'Shipwreck Tale list')]),
    ('Camera', [('Carrot4/Core/Camera/DT_CameraParameter', 'Camera settings'), ('Carrot4/Core/Camera/Parameter/DT_DroneBaseCoodinate', 'Drone camera per map')]),
]


_EN = [('Pelplant10', 'pellet posies (10)'), ('Pelplant5', 'pellet posies (5)'), ('Pelplant1', 'pellet posies (1)'), ('CrackPot', 'pots'), ('DenkiGate', 'electric gates'),
       ('SoftGate', 'soft gates'), ('ICeGate', 'ice gates'), ('HandleBoard', 'handle boards'), ('HibaWater', 'water spouts'), ('Burning', 'fire'), ('Ybox', 'boxes'),
       ('OtaVSGLD', 'golden treasure'), ('SuperStrongGensei', 'very strong creatures'), ('StrongGensei', 'strong creatures'), ('EasyGensei', 'easy creatures'), ('Gensei', 'creatures'), ('Otakara', 'treasures'),
       ('Kinkai', 'gold nuggets'), ('Tanebi', 'fire seeds'), ('Seijin', 'leaflings'), ('Happy', 'Oatchi'), ('Carcass', 'carcasses'), ('Excavation', 'dig spots'),
       ('Pellet', 'pellets'), ('Candy', 'candy'), ('SPBomb', 'special bombs'), ('DropStar', 'falling stars'), ('Destroy', 'breaking'), ('Photon', ' Glow'), ('SensorBomb', ' sensor bombs'), ('BombMore', ' more bombs')]


def _en(n):
    for a, b in _EN:
        n = n.replace(a, ' ' + b + ' ')
    return ' '.join(n.split())


def _vs_groups():
    """Dandori Battle tables found on disk: what spawns (per stage / rival), roulette odds, the rival AI's choices"""
    root = config.ASSETS_JSON / 'Carrot4/Content'
    pick = [('Dandori Battle: what appears', 'Carrot4/Core/VS/Pop/SettingTable', lambda n: _en(n.replace('DT_Pop_', '').replace('AI', ' vs rival, stage ').replace('_', ' ')).replace('s 0', 's, stage 0').replace('s 1', 's, stage 1')),
            ('Dandori Battle: roulette odds', 'Carrot4/Core/Roulette/Parameter', lambda n: 'rival ' + _en(n.replace('DT_Roul_Rarity_GenseiVS_', '').replace('_', ' '))),
            ('Dandori Battle: rival AI choices', 'Carrot4/Core/GenseiVSAIData', lambda n: _en(n.replace('DT_', '').replace('Evaluation', '').replace('_', ' ')) + ': how much the rival wants it')]
    out = []
    for g, folder, nice in pick:
        tabs = []
        for f in sorted((root / folder).rglob('DT_*.uasset.json')):
            rel = f.relative_to(root).as_posix().replace('.uasset.json', '')
            tabs.append((rel, nice(f.name.replace('.uasset.json', ''))))
        if tabs:
            out.append((g, tabs))
    return out


def groups():
    from . import datatables as DT
    out = []
    for g, tabs in GROUPS + _vs_groups():
        for t, label in tabs:
            try:
                n = len(DT.rows(t))
            except Exception:
                continue
            out.append({'group': g, 'table': t, 'label': label, 'rows': n})
    return out


def _classes_in(v, out):
    import re
    if isinstance(v, str):
        for m in re.finditer(r'\.(G?[A-Za-z0-9]+)_C\b', v):
            out.append(m.group(1))
    elif isinstance(v, dict):
        for x in v.values():
            _classes_in(x, out)
    elif isinstance(v, (list, tuple)):
        for x in v:
            _classes_in(x, out)
    return out


def _title(raw):
    """English title for a row with a Japanese name: the objects it spawns / names"""
    from . import library
    names = []
    for c in _classes_in(raw, []):
        n = 'Golden treasure (Dandori Battle)' if 'OtaVSGLD' in c else library.display_name(c)
        if n and n not in names:
            names.append(n)
    return ', '.join(names[:3]) + (' …' if len(names) > 3 else '')


def table(t):
    from . import datatables as DT, enemydata as ED
    raw = DT._rows(t)
    out = []
    for r in DT.rows(t):
        v = ED.row_view(t, r)
        if any(ord(ch) > 127 for ch in str(r)):
            v['title'] = _title(raw.get(r)) or None
        out.append(v)
    return out
