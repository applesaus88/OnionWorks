"""Level rules (user 2026-11-16: "how we can create dandori challenges with timers and conditions ... dandori battles when enemies spawn, the roulette
with mystery balls, AI agressiveness ... mario maker style"): the Rules tab next to Build.

Where the game keeps each rule (read from the game files, not guessed):
  - the map's persistent level (<map>_P.umap) holds a game-rule actor (ACarrotGameRule*): its class decides the kind of level
      BP_CarrotGameRuleStoryCaveOtakaraCollect = Dandori Challenge, BP_CarrotGameRuleVsYYB = Dandori Battle, BP_CarrotGameRuleStory = normal cave
    and its GameSettings struct holds the time limit (Minutes + Seconds), the rival's strength (GenseiVSDifficulty), cave theme and light.
    MyWorldSettings holds PresetStartName (the DT_PresetStart row = what you start with) and, for a battle, VsPopParameterAsset (VPP_*).
  - Core/Cave/DT_UICaveInfo: the menus (Rule icon, Timer shown, TargetPikminColor + GetColorIcon01..08 = the recommended Pikmin types; icon order
    Red, Blue, Yellow, Rock, Winged, Purple, White, Ice - matched on all 30 rows that use them). Key: the cave (Cave021) or the floor (Cave003_F00_P).
  - Core/Cave/CaveOtakaraCollectRankTable: challenge medal scores, key <floor>_P.
  - a battle's VPP_* (Core/VS/Pop): bonus time windows (BonusSettingsArray); it imports its spawn tables (DT_Pop_*) and roulette tables (DT_Roul_*).
  - Core/Cave/DT_DDBHandicapTable: the rival levels you pick in a battle against the computer (game-wide).

The project keeps the choices in proj['rules']; the build turns them into data-table edits (rule_edits, merged like music_edits) and edits of the
persistent level (apply_persistent)."""
import json
import re
from functools import lru_cache
from pathlib import Path

from . import config

C4 = 'Carrot4/Content/Carrot4/'
UICAVE = 'Carrot4/Core/Cave/DT_UICaveInfo'
RANK = 'Carrot4/Core/Cave/CaveOtakaraCollectRankTable'
HANDICAP = 'Carrot4/Core/Cave/DT_DDBHandicapTable'
COLORS = ['Red', 'Blue', 'Yellow', 'Rock', 'Wing', 'Purple', 'White', 'Ice']        # GetColorIcon01..08
COLOR_NAMES = {'Wing': 'Winged'}
DIFFICULTY = ['Veryeasy', 'Easy', 'Normal', 'Hard', 'Max']
DIFF_NAMES = {'Veryeasy': 'Very easy', 'Easy': 'Easy', 'Normal': 'Normal', 'Hard': 'Hard', 'Max': 'Max'}
KIND_OF_RULE = {'BP_CarrotGameRuleStoryCaveOtakaraCollect_C': 'challenge', 'BP_CarrotGameRuleVsYYB_C': 'battle', 'BP_CarrotGameRuleVsBase_C': 'battle',
                'BP_CarrotGameRuleStory_C': 'cave', 'BP_CarrotGameRuleStoryCaveExtra_C': 'trial'}
# Sage Leaf trial floors (user 2026-11-16 "challenges ... where you have to kill all enemies or get scored based on time"): BP_CarrotGameRuleStoryCaveExtra
# + a DT_ExtraCaveThemeTable row per floor (CaveESP000_Fnn = Cave035_Fnn): the goal (EExtraCaveThemeType), what counts (CIDList), the goal radius and
# the medals by time LEFT on the clock (Platinum / Gold / Sliver [sic] / Copper timers, seconds)
THEME = 'Carrot4/Core/Cave/DT_ExtraCaveThemeTable'
TRIAL_GOALS = {'GenseiDead': 'Defeat all of these creatures', 'ActorCollect': 'Collect all of these (carry them to the base)',
               'GoalOtakara': 'Bring these treasures to the goal', 'GoalShizai': 'Bring the building materials to the goal', 'GoalGate': 'Reach the goal'}


def trial_key(slot):
    m = re.match(r'.*/Cave035_(F\d\d)$', slot or '')
    return ('CaveESP000_' + m.group(1)) if m else None


@lru_cache(maxsize=1)
def _scenes_of_levels():
    """level name -> the game scene names (SD_<scene>) that open it, read from the game's scene files. The game keys a level's Sage Leaf goal row,
    floor title and challenge texts by SCENE name, and the 12 Dandori Challenge caves have a scene name of their own (Cave003_F00 = CaveSP001_F00,
    Cave029_F00 = CaveSP003_F00 ...). Found 2026-11-19: a Cave003_F00 goal row written as 'Cave003_F00' was not found by the challenge HUD
    (ChallengeHudWidget.ExtraInfoTable FindRow -> null) and the game crashed (main+0x24de184, 1.1.1)."""
    root = config.ASSETS_JSON / C4 / 'GameScene'
    out = {}
    if not root.exists():
        return out
    pat = re.compile(r'/Game/Carrot4/Maps/[A-Za-z0-9_/]+/([A-Za-z0-9_]+?)_P\.')
    for f in root.rglob('SD_*.uasset.json'):
        sc = f.name[3:-len('.uasset.json')]
        try:
            txt = f.read_text(errors='ignore')
        except OSError:
            continue
        for lv in set(pat.findall(txt)):
            out.setdefault(lv, set()).add(sc)
    return {k: sorted(v) for k, v in out.items()}


def scene_name(slot):
    """the scene name the game knows a level by (its own name for most levels)"""
    base = _base(slot or '')
    tk = trial_key(slot)
    if tk:
        return tk
    sc = _scenes_of_levels().get(base) or []
    if not sc or base in sc:
        return base
    plain = [s for s in sc if not s.startswith('CaveLVS')]        # battles: CaveVS (the match) before CaveLVS
    return (plain or sc)[0]
INTERVAL = {'Always': 'all the time', 'IfEmpty': 'only when all of them are gone', 'IfChip': 'whenever one is missing'}   # IfChip: read from the game's rows (always max 2-4, IfEmpty always max 1; 'chip' = a piece missing), not proven in code
KIND_NAMES = {'Candy': 'Mystery ball', 'Gensei': 'Creature', 'Otakara': 'Treasure', 'SPBomb': 'Special bomb / falling star'}
HANDICAP_NAMES = {'nonbiri': 'Relaxed', 'hodohodo': 'Moderate', 'dotabata': 'Hectic', 'zenryoku': 'All out', 'maji': 'Serious'}
ITEM_NAMES = {'TrapBikkuri': 'Surprise trap', 'Gekikara': 'Ultra-spicy spray', 'BirthPikminHead10': '10 Pikmin sprouts', 'HomingBomb': 'Homing bomb',
              'Mabiki': 'Pikmin thinning', 'Kachikoti': 'Ultra-bitter spray', 'SensorBomb': 'Mine', 'Bomb': 'Bomb rock', 'IceBomb': 'Ice blast',
              'Photon': 'Glow', 'Kinkai': 'Gold nugget', 'Shuffle': 'Shuffle', 'Doping': 'Spray'}


def _json(rel):
    p = config.ASSETS_JSON / rel
    return json.load(open(p)) if p.exists() else None


def _base(slot):
    return slot.rstrip('/').split('/')[-1]


def persistent_rel(slot):
    return C4 + 'Maps/%s/%s_P.umap' % (slot, _base(slot))


@lru_cache(maxsize=64)
def _persistent(slot):
    j = _json(persistent_rel(slot) + '.json')
    out = {'rule': None, 'ruleExport': None, 'settings': {}, 'world': {}}
    if not j:
        return out
    for e in j['exports']:
        cls = (e.get('class') or '').split('.')[-1]
        if cls in KIND_OF_RULE or ('GameRule' in cls and e['name'].startswith('ACarrotGameRule')):
            out['rule'], out['ruleExport'] = cls, e['name']
            out['settings'] = (e.get('properties') or {}).get('GameSettings') or {}
        elif cls == 'MyWorldSettings':
            out['world'] = e.get('properties') or {}
    return out


def _rows(rel):
    from . import datatables as DT
    try:
        return DT._rows(rel)
    except Exception:
        return {}


def ui_row_key(slot):
    """the DT_UICaveInfo row that describes this map in the menus: the floor's own row (challenges, battles) or the cave's"""
    rows = _rows(UICAVE)
    b = _base(slot)
    for k in (trial_key(slot), b + '_P', b, b.split('_')[0]):
        if k and k in rows:
            return k
    return None


def _strip(v):
    return str(v).split('::')[-1] if v is not None else None


def battle_tables(slot):
    """the spawn tables and roulette tables a battle map uses (its VPP_* imports them)"""
    vpp = ((_persistent(slot)['world'].get('VsPopParameterAsset') or {}).get('object') or '')
    if not vpp:
        return None, [], []
    rel = 'Carrot4/' + vpp.split('/Game/Carrot4/')[-1].split('.')[0]
    j = _json('Carrot4/Content/' + rel + '.uasset.json')
    if not j:
        return rel, [], []
    imps = sorted({i.split('.')[0] for i in j.get('imports', []) if isinstance(i, str) and '/DT_' in i})
    pops = ['Carrot4/' + i.split('/Game/Carrot4/')[-1] for i in imps if '/VS/Pop/' in i]
    roul = ['Carrot4/' + i.split('/Game/Carrot4/')[-1] for i in imps if '/Roulette/' in i]
    return rel, pops, roul


@lru_cache(maxsize=1)
def _battle_users():
    """table -> the battle maps that use it (a shared table changes every battle that uses it)"""
    from . import gameindex
    out = {}
    for m in gameindex.list_maps():
        if m['kind'] != 'ddb':
            continue
        vpp, pops, roul = battle_tables(m['id'])
        for t in ([vpp] if vpp else []) + pops + roul:
            out.setdefault(t, []).append(_base(m['id']))
    return out


def _vpp_props(rel):
    j = _json('Carrot4/Content/' + rel + '.uasset.json')
    if not j:
        return {}
    for e in j['exports']:
        if e.get('properties') and 'BonusSettingsArray' in e['properties']:
            return e['properties']
    return {}


def _class_names(row):
    from . import library
    out = []
    for c in row.get('GenerateClassArray') or []:
        o = (c or {}).get('object') if isinstance(c, dict) else None
        if o:
            cls = o.split('.')[-1]
            out.append(library.display_name(cls.rstrip('_C') if cls.endswith('_C') else cls) or cls)
    return out


def info(slot, project=None, ents=None):
    """everything the Rules tab shows for a map slot (the game's values; the project's changes are applied in the UI)"""
    if not slot:
        return {'kind': None}
    if project:
        from . import project as PJ
        try:
            out = info(slot)
            pj = PJ.load_json(project)
            out['kindInfo'] = kind_info(pj, slot)
            if out.get('kind') == 'battle':                     # 2026-12-05 the rows follow the spawn points (spawn_sync)
                pts = spawn_points(project, ents)
                out['spawnSync'] = spawn_sync(out, pts, pj.get('rules'))
                out['spawns'] = merged_spawns(out, out['spawnSync'])
                out['points'] = pts
            return out
        except FileNotFoundError:
            pass
    P = _persistent(slot)
    kind = KIND_OF_RULE.get(P['rule'] or '', 'cave' if 'Madori/Cave' in slot else 'area' if 'Main/Area' in slot else None)
    if '/Ddb/' in slot:
        kind = 'battle'
    S = P['settings']
    out = {'slot': slot, 'kind': kind, 'rule': P['rule'], 'theme': _strip(S.get('CaveThemeType')), 'light': _strip(S.get('CaveLightMode')),
           'timerOff': bool(S.get('bDisableTimer')), 'preset': P['world'].get('PresetStartName')}
    # falling into the abyss (user 2026-11-17): the game's own switch + fall depths in GameSettings (FGameSettings 0x66..0x6c); 24 of the game's
    # cave floors set bHellKill = true with FallZLimit -1500 / FallZLimitForPlayer -700; a map without them uses the code's defaults
    out['fall'] = {'hellKill': S.get('bHellKill'), 'depth': S.get('FallZLimit'), 'playerDepth': S.get('FallZLimitForPlayer'), 'navRespawn': S.get('bRespawnFromNavMeshTrigger')}
    m, s = S.get('Minutes'), S.get('Seconds')
    key = ui_row_key(slot)
    ui = _rows(UICAVE).get(key) or {}
    shown = ui.get('Timer') or 0
    if m is None and s is None:
        out['timer'] = {'seconds': int(shown) if shown else (240 if kind == 'battle' else 0), 'stored': False}
    else:
        out['timer'] = {'seconds': int(round(float(m or 0) * 60 + float(s or 0))), 'stored': True}
    pics = _rows('Carrot4/Core/UI/DT_UICaveInfoItem_2048_512_Table')
    out['pictureKey'] = next((k for k in (_base(slot) + '_P', _base(slot), _base(slot).split('_')[0]) if k in pics), None)
    out['ui'] = {'key': key, 'rule': _strip(ui.get('Rule')), 'timer': shown,
                 'recommend': [c for i, c in enumerate(COLORS) if ui.get('GetColorIcon%02d' % (i + 1))] or [_strip(x) for x in ui.get('TargetPikminColor') or []],
                 'shared': key is not None and not key.endswith('_P') and '_F' in _base(slot)}      # a cave-wide row: every floor of that cave shows it
    if out['preset']:
        try:
            out['start'] = preset_info(out['preset'])
            out['startShared'] = [x for x in preset_users().get(out['preset'], []) if x != _base(slot)]
        except Exception as ex:
            out['start'] = None; out['startError'] = str(ex)
    if kind == 'trial':
        tk = scene_name(slot)
        row = _rows(THEME).get(tk) or {}
        out['trial'] = {'key': tk, 'goal': _strip(row.get('ExtraCaveThemeType')), 'cids': list(row.get('CIDList') or []), 'radius': row.get('NpcGoalRadius'),
                        'medals': {'Platinum': row.get('PlatinumTimer'), 'Gold': row.get('GoldTimer'), 'Silver': row.get('SliverTimer'), 'Copper': row.get('CopperTimer')},
                        'goals': TRIAL_GOALS}
    if kind == 'challenge':
        rk = _base(slot) + '_P'
        out['medals'] = {'key': rk, **{k: v for k, v in (_rows(RANK).get(rk) or {}).items() if k in ('Gold', 'Silver', 'Copper')}}
    if kind == 'battle':
        out['difficulty'] = _strip(S.get('GenseiVSDifficulty')) or 'Normal'
        out['difficultyStored'] = S.get('GenseiVSDifficulty') is not None
        vpp, pops, roul = battle_tables(slot)
        users = _battle_users()
        out['vpp'] = vpp
        out['spawns'] = []
        for t in pops:
            for rn, r in _rows(t).items():
                if not isinstance(r, dict):
                    continue
                kind = t.split('/')[-2]
                out['spawns'].append({'table': t, 'row': rn, 'what': ', '.join(_class_names(r)) or KIND_NAMES.get(kind, kind), 'start': r.get('StartTime'), 'end': r.get('EndTime'),
                                      'trigger': _strip(r.get('IntervalType')), 'interval': r.get('Interval'), 'jitter': r.get('IntervalJitter'),
                                      'groups': r.get('TargetGroupIds') or [], 'max': r.get('MaxPopObjectNum'), 'buried': bool(r.get('bIsForcePopBuriedPoint')),
                                      'classes': [(c or {}).get('object') for c in r.get('GenerateClassArray') or [] if isinstance(c, dict) and (c or {}).get('object')],
                                      'kind': kind, 'kindName': KIND_NAMES.get(kind, kind), 'sharedWith': [x for x in users.get(t, []) if x != _base(slot)]})
        vp = _vpp_props(vpp) if vpp else {}
        out['bonus'] = [{'i': i, 'start': b.get('StartTime'), 'end': b.get('EndTime'), 'count': b.get('ThemeCount'),
                         'themes': [(_strip(t.get('ThemeType')), t.get('CID')) for t in b.get('BonusThemeArray') or []],
                         'rate': (b.get('DefaultBonusRate') or [None])[0]} for i, b in enumerate(vp.get('BonusSettingsArray') or [])]
        out['bonusShared'] = [x for x in users.get(vpp, []) if x != _base(slot)]
        out['roulette'] = []
        for t in roul:
            items = [{'table': t, 'row': rn, 'item': _strip(r.get('ItemType')), 'name': ITEM_NAMES.get(_strip(r.get('ItemType')), _strip(r.get('ItemType'))),
                      'rarity': r.get('Rarity'), 'behind': r.get('UnfavorableRate'), 'delay': r.get('TimeDelay'), 'off': bool(r.get('Exclude'))}
                     for rn, r in _rows(t).items() if isinstance(r, dict)]
            out['roulette'].append({'table': t, 'name': t.split('/')[-1].replace('DT_Roul_Rarity_GenseiVS_', ''), 'items': items,
                                    'sharedWith': [x for x in users.get(t, []) if x != _base(slot)]})
    if kind in ('battle', 'challenge'):
        out['handicap'] = [{'row': k, 'name': HANDICAP_NAMES.get(k, k), 'cpu': _strip(v.get('CpuDifficulty')), 'candy': v.get('CandyNum'), 'pikmin': v.get('PikminNum'),
                            'rush': bool(v.get('IsTotugeki')), 'oatchi': v.get('HappyCarryLevel')} for k, v in _rows(HANDICAP).items() if isinstance(v, dict)]
    return out


_SLOTS = {}


def slots_of(kind):
    """the game's map slots of one kind (challenge / battle / cave / area), with their names, for 'make it a ...'; kept once found (the game's
    maps do not change while the editor runs; 3-4 s to find, 2026-12-02 map chooser)"""
    if _SLOTS.get(kind):
        return _SLOTS[kind]
    # (2026-12-06) also kept on disk: working it out takes 3-4 s of the server's time (it slowed every other request while the map chooser's
    # Dandori Challenges tab was filled); the game's maps never change
    from . import config
    f = config.CACHE / 'level_slots.json'
    try:
        d = json.load(open(f))
    except Exception:
        d = {}
    if d.get(kind):
        _SLOTS[kind] = d[kind]
        return d[kind]
    out = _slots_of(kind)
    if out:
        _SLOTS[kind] = out
        d[kind] = out
        try:
            config.CACHE.mkdir(exist_ok=True)
            json.dump(d, open(f, 'w'))
        except Exception:
            pass
    return out


def _slots_of(kind):
    from . import gameindex
    want = {'challenge': 'challenge', 'battle': 'battle', 'cave': 'cave', 'trial': 'trial'}.get(kind)
    out = []
    for m in gameindex.list_maps():
        if kind == 'area':
            if m['kind'] == 'area':
                out.append(m['id'])
            continue
        if m['kind'] not in ('cave', 'ddb'):
            continue
        k = info(m['id'])['kind']
        if k == want:
            out.append(m['id'])
    return out


# ------------------------------------------------------------------ build
def rule_edits(proj):
    """the project's rule choices as data-table edits (datatables.apply merges them like music_edits); the project's own dataEdits of the same
    field win"""
    R = proj.get('rules') or {}
    slot = (proj.get('slot') or {}).get('map')
    if not slot or (not R and '/Ddb/' not in slot):
        return []
    I = info(slot)
    out = kind_edits(proj, slot) if R else []
    sync = {'add': [], 'drop': [], 'trim': {}}
    if I.get('kind') == 'battle' and proj.get('name'):          # 2026-12-05 the spawn table follows the spawn points
        try:
            sync = spawn_sync(I, spawn_points(proj['name'], proj.get('entities') or []), R)
        except Exception as ex:
            print('spawn sync skipped: %s' % ex)
    for a in sync['add']:
        out.append({'asset': a['table'], 'addRow': a['row'], 'from': a['from']})
        out.append({'asset': a['table'], 'row': a['row'], 'prop': 'TargetGroupIds', 'value': list(a['groups'])})
    for k in sync['drop']:
        t_, row_ = k.split('|', 1)
        out.append({'asset': t_, 'delRow': row_})
    for k, gs in sync['trim'].items():
        t_, row_ = k.split('|', 1)
        out.append({'asset': t_, 'row': row_, 'prop': 'TargetGroupIds', 'value': list(gs)})
    t = target_rule(R)
    lv, scene = level_ident(proj, slot)

    def ed(asset, row, prop, value, **kw):
        out.append({'asset': asset, 'row': row, 'prop': prop, 'value': value, **kw})
    key = (lv + '_P') if t == 'treasure' else (I.get('ui') or {}).get('key')
    if key and R.get('timer') is not None:
        ed(UICAVE, key, 'Timer', int(R['timer']))
    if key and R.get('recommend') is not None:
        cols = [c for c in COLORS if c in R['recommend']]
        ed(UICAVE, key, 'TargetPikminColor', ['EPikminColor::' + c for c in cols])
        for i, c in enumerate(COLORS):
            ed(UICAVE, key, 'GetColorIcon%02d' % (i + 1), c in cols)
    tr = dict(R.get('trial') or {})
    if t == 'trial' and R.get('goal') and R.get('goal') != 'Treasure':
        tr.setdefault('goal', R['goal'])
    if (t == 'trial' or (t is None and I.get('kind') == 'trial')) and tr:
        tk = scene
        if tr.get('goal'):
            ed(THEME, tk, 'ExtraCaveThemeType', 'EExtraCaveThemeType::' + tr['goal'], type='EnumProperty', enum='EExtraCaveThemeType')
        if tr.get('cids') is not None:
            ed(THEME, tk, 'CIDList', [str(c) for c in tr['cids']])
        if tr.get('radius') is not None:
            ed(THEME, tk, 'NpcGoalRadius', float(tr['radius']))
        for k, prop in (('Platinum', 'PlatinumTimer'), ('Gold', 'GoldTimer'), ('Silver', 'SliverTimer'), ('Copper', 'CopperTimer')):
            if (tr.get('medals') or {}).get(k) is not None:
                ed(THEME, tk, prop, int(tr['medals'][k]))
    med = R.get('medals') or {}
    if (t == 'treasure' or (t is None and I.get('kind') == 'challenge')) and med:
        for k in ('Gold', 'Silver', 'Copper'):
            if med.get(k) is not None:
                ed(RANK, lv + '_P', k, int(med[k]))
    for k, v in (R.get('spawns') or {}).items():
        if k in sync['drop']:
            continue                                            # its spawn points are gone: the row is removed
        t, row = k.split('|', 1)
        for f, prop in (('start', 'StartTime'), ('end', 'EndTime'), ('interval', 'Interval'), ('jitter', 'IntervalJitter')):
            if v.get(f) is not None:
                ed(t, row, prop, float(v[f]))
        if v.get('max') is not None:
            ed(t, row, 'MaxPopObjectNum', int(v['max']))
        if v.get('classes'):
            ed(t, row, 'GenerateClassArray', None, classes=list(v['classes']))
        if v.get('trigger'):
            ed(t, row, 'IntervalType', 'EVsPopIntervalType::' + v['trigger'], type='EnumProperty', enum='EVsPopIntervalType')
    for k, v in (R.get('roulette') or {}).items():
        t, row = k.split('|', 1)
        if v.get('rarity') is not None:
            ed(t, row, 'Rarity', float(v['rarity']))
        if v.get('off') is not None:
            ed(t, row, 'Exclude', bool(v['off']))
    vpp = I.get('vpp')
    for i, v in (R.get('bonus') or {}).items():
        for f, prop in (('start', 'StartTime'), ('end', 'EndTime')):
            if vpp and v.get(f) is not None:
                out.append({'asset': vpp, 'prop': 'BonusSettingsArray[%d].%s' % (int(i), prop), 'value': float(v[f])})
    for row, v in (R.get('handicap') or {}).items():
        for f, prop in (('pikmin', 'PikminNum'), ('candy', 'CandyNum'), ('oatchi', 'HappyCarryLevel')):
            if v.get(f) is not None:
                ed(HANDICAP, row, prop, int(v[f]))
        if v.get('rush') is not None:
            ed(HANDICAP, row, 'IsTotugeki', bool(v['rush']))
        if v.get('cpu'):
            ed(HANDICAP, row, 'CpuDifficulty', 'EGenseiVSDifficulty::' + v['cpu'])
    own = {(e.get('asset'), e.get('row'), e.get('prop')) for e in proj.get('dataEdits') or []}
    return [e for e in out if e.get('addRow') or e.get('delRow') or (e['asset'], e.get('row'), e.get('prop')) not in own]


def apply_persistent(slot, proj, stage: Path, log):
    """the time limit and the rival's strength into the map's game-rule actor (persistent level); starts from the copy the build already wrote"""
    R = proj.get('rules') or {}
    t = target_rule(R)
    F = R.get('fall') or {}
    if not slot or (R.get('timer') is None and not R.get('difficulty') and not t and not any(v is not None for v in F.values())):
        return None
    import sys
    if str(config.KIT) not in sys.path:
        sys.path.insert(0, str(config.KIT))
    from p4kit.uasset import Package
    from p4kit import patch as PATCH
    rel = persistent_rel(slot)
    out = stage / rel
    src = out if out.exists() else config.LEGACY / rel
    if not src.exists():
        log('  rules: no level file for %s - time limit / rival not written' % slot)
        return None
    P = _persistent(slot)
    if not P['ruleExport']:
        log('  rules: %s has no game-rule actor - time limit / rival not written' % _base(slot))
        return None
    pkg = Package.load(src).parse_exports()
    body = None
    for i, e in enumerate(pkg.exports):
        if str(e['name']) == P['ruleExport'] and e['body'].raw is None:
            body = e['body']
    if body is None:
        log('  rules: game-rule actor %s not readable - not written' % P['ruleExport'])
        return None
    done = []
    gs = lambda f, v, **kw: PATCH.set_path(body.props, 'GameSettings.' + f, dict({'value': v}, **kw))
    if t and RULE_OF.get(P['rule'] or '') != t:
        swap_rule(pkg, P['ruleExport'], t, log)
        done.append({'cave': 'normal level', 'treasure': 'Dandori Challenge (treasure hunt)', 'trial': 'Dandori Challenge (goal)'}.get(t, t))
    if t == 'treasure':
        gs('GameRule', 'EGameRule::StoryCaveOtakaraCollection', type='EnumProperty', enum='EGameRule'); gs('bDisableTimer', False, type='BoolProperty')
    elif t == 'trial':
        gs('GameRule', 'EGameRule::StoryCaveExtra', type='EnumProperty', enum='EGameRule'); gs('bDisableTimer', False, type='BoolProperty')
        gs('bDontLockToCarcass', True, type='BoolProperty')
    elif t == 'cave':
        gs('GameRule', 'EGameRule::StoryOnTheGround', type='EnumProperty', enum='EGameRule'); gs('bDisableTimer', True, type='BoolProperty')
    tm = R.get('timer')
    if tm is None and t in ('treasure', 'trial') and not (P['settings'].get('Minutes') or P['settings'].get('Seconds')):
        tm = 300 if t == 'treasure' else 240                     # a level that had no timer: the game's usual challenge / trial length
    if tm is not None and t != 'cave':
        tt = max(0, int(tm))
        gs('Minutes', float(tt // 60), type='FloatProperty'); gs('Seconds', float(tt % 60), type='FloatProperty')
        done.append('time limit %d:%02d' % (tt // 60, tt % 60))
    if R.get('difficulty') and (t or info(slot)['kind']) == 'battle':
        PATCH.set_path(body.props, 'GameSettings.GenseiVSDifficulty', {'value': 'EGenseiVSDifficulty::' + R['difficulty'], 'type': 'EnumProperty',
                                                                       'enum': 'EGenseiVSDifficulty'})
        done.append('rival ' + DIFF_NAMES.get(R['difficulty'], R['difficulty']))
    if F.get('hellKill') is not None:
        gs('bHellKill', bool(F['hellKill']), type='BoolProperty'); done.append('abyss: ' + ('killed' if F['hellKill'] else 'put back'))
    if F.get('depth') is not None:
        gs('FallZLimit', float(F['depth']), type='FloatProperty'); done.append('fall depth %d cm' % F['depth'])
    if F.get('playerDepth') is not None:
        gs('FallZLimitForPlayer', float(F['playerDepth']), type='FloatProperty'); done.append('player fall depth %d cm' % F['playerDepth'])
    out.parent.mkdir(parents=True, exist_ok=True)
    pkg.save(out)
    log('  rules: ' + ', '.join(done))
    return done


SPAWN_KIND = {1: 'Otakara', 2: 'Candy', 3: 'Pellet', 4: 'Spotcap', 5: 'Happy nut', 6: 'Gensei', 7: 'Star', 8: 'SPBomb'}   # a spawn point's 'Spawns' -> its table kind
SYNC_KINDS = ('Gensei', 'Otakara')          # each arena has its own creature / treasure table: rows follow the points (the others are shared by all arenas)


def spawn_points(project, ents=None):
    """the level's Dandori Battle spawn points (GPopPlaceActor): entity id, group id (the spawn rules' TargetGroupIds), what it spawns (kind) and
    whether it was added in the editor (new: placed, pasted or duplicated). ents: the editor's current objects (else the saved project)"""
    from . import project as PJ, params as PA
    from .placements import is_copy
    proj = PJ.load_json(project) if ents is None else {'entities': ents}
    out = []
    for e in proj.get('entities', []):
        if 'GPopPlaceActor' not in (e.get('cls') or ''):
            continue
        g, what = None, None
        try:
            for b in PA.describe(project, e).get('blocks', []):
                for f in b.get('fields', []):
                    v = f['edited'] if f.get('edited') is not None else f.get('value')
                    if f.get('label') == 'Group id':
                        g = v
                    elif f.get('label') == 'Spawns':
                        what = v
        except Exception:
            pass
        src = (e.get('props') or {}).get('_source')
        out.append({'id': e['id'], 'group': g, 'spawns': what, 'kind': SPAWN_KIND.get(what), 'new': not src or is_copy(e), 'pos': e.get('pos')})
    return out


def spawn_sync(I, points, R=None):
    """the spawn table follows the spawn points (user 2026-12-05: "when I spawn an extra spawn point add it to the table and a removed spawn point
    get also removed from the table"), only for the arena's own creature / treasure tables:
      drop - a row whose groups have no spawn point left is removed; trim - a row that lost some of its groups keeps the others;
      add  - a group of a new point (or one asked for in R.spawnGroups) that no row targets gets its own row 'OW_G<n>', a copy of the table's row
             that runs longest (the user changes it on the spawn point or in the Rules tab)"""
    rows = [x for x in I.get('spawns') or [] if x['kind'] in SYNC_KINDS and not x['sharedWith']]
    grp = lambda p: int(p['group']) if p.get('group') is not None else None
    present = {(p['kind'], grp(p)) for p in points if p.get('kind') in SYNC_KINDS and grp(p) is not None}
    wanted = {(p['kind'], grp(p)) for p in points if p.get('kind') in SYNC_KINDS and grp(p) is not None and p.get('new')}
    wanted |= {(k, int(g)) for k, g in ((R or {}).get('spawnGroups') or []) if (k, int(g)) in present}
    drop, trim, add = [], {}, []
    for x in rows:
        gs = [int(g) for g in x['groups']]
        keep = [g for g in gs if (x['kind'], g) in present]
        if not keep:
            drop.append(x['table'] + '|' + x['row'])
        elif len(keep) < len(gs):
            trim[x['table'] + '|' + x['row']] = keep
    covered = {(x['kind'], int(g)) for x in rows for g in x['groups']}
    for k, g in sorted(wanted - covered):
        tabs = [x for x in rows if x['kind'] == k]
        if not tabs:
            continue
        tpl = max(tabs, key=lambda x: ((x.get('end') or 0) - (x.get('start') or 0), -tabs.index(x)))
        add.append({'table': tpl['table'], 'row': 'OW_G%d' % g, 'from': tpl['row'], 'groups': [g], 'kind': k})
    return {'add': add, 'drop': drop, 'trim': trim}


def merged_spawns(I, sync):
    """the Rules tab's rows with the sync applied: removed rows marked dropped, trimmed rows with their groups left, new rows added"""
    out = []
    for x in I.get('spawns') or []:
        k = x['table'] + '|' + x['row']
        y = dict(x)
        if k in sync['drop']:
            y['dropped'] = True
        if k in sync['trim']:
            y['groups'] = sync['trim'][k]
        out.append(y)
    for a in sync['add']:
        tpl = next((x for x in I.get('spawns') or [] if x['table'] == a['table'] and x['row'] == a['from']), None)
        if tpl:
            out.append(dict(tpl, row=a['row'], groups=a['groups'], added=True, copyOf=a['from']))
    return out


# ------------------------------------------------------------------ start Pikmin (DT_PresetStart row PresetPikmin)
PRESET = 'Carrot4/Core/PresetStart/DT_PresetStart'
STAGES = ('leaf', 'bud', 'flower')        # FPresetLeavesNum.Num[0..2]


def _leaves_decode(pkg, raw):
    """TMap<EPikminColor, FPresetLeavesNum> as the cooked file stores it: i32 removed, i32 count, per entry the key FName (index, number) and the value's
    tagged properties (Num IntProperty, array index 0..2) up to None -> {colour: [leaf, bud, flower]}"""
    import struct
    o = 8
    n = struct.unpack_from('<i', raw, 4)[0]
    out = {}
    nm = lambda i, k: pkg.names[i] + ('_%d' % (k - 1) if k else '')
    for _ in range(n):
        ki, kn = struct.unpack_from('<ii', raw, o); o += 8
        col = nm(ki, kn).split('::')[-1]
        v = [0, 0, 0]
        while True:
            ni, nn = struct.unpack_from('<ii', raw, o); o += 8
            if pkg.names[ni] == 'None':
                break
            o += 8                                           # type name
            size, idx = struct.unpack_from('<ii', raw, o); o += 8
            o += 1                                           # property guid flag
            if size == 4 and 0 <= idx < 3:
                v[idx] = struct.unpack_from('<i', raw, o)[0]
            o += size
        out[col] = v
    return out, o


def _leaves_encode(pkg, d):
    import struct
    w = bytearray(struct.pack('<ii', 0, len(d)))
    for col, v in d.items():
        w += struct.pack('<ii', *pkg.name_ref('EPikminColor::' + col))
        for i in range(3):
            w += struct.pack('<ii', *pkg.name_ref('Num')) + struct.pack('<ii', *pkg.name_ref('IntProperty')) + struct.pack('<ii', 4, i) + b'\x00' + struct.pack('<i', int(v[i]))
        w += struct.pack('<ii', *pkg.name_ref('None'))
    return bytes(w)


def _preset_pkg(src):
    import sys
    if str(config.KIT) not in sys.path:
        sys.path.insert(0, str(config.KIT))
    from p4kit.uasset import Package
    return Package.load(src).parse_exports()


def _preset_maps(pkg, row):
    from p4kit import patch as PATCH
    body = PATCH.pick_export(pkg, None)
    props = next((rp for n, rp in body.rows if str(n) == row), None)
    if props is None:
        return None
    pp = next(p for p in props if str(p.name) == 'PresetPikmin')
    return {q.name: q for q in pp.value.props}


@lru_cache(maxsize=64)
def preset_info(row):
    """the start-Pikmin of a DT_PresetStart row: {follow: {colour: [leaf, bud, flower]}, onion: {...}, max} (None when the row has none)"""
    if not row:
        return None
    pkg = _preset_pkg(config.LEGACY / ('Carrot4/Content/' + PRESET + '.uasset'))
    m = _preset_maps(pkg, row)
    if not m:
        return None
    out = {'row': row, 'max': getattr(m.get('MaxPikmins'), 'value', None)}
    for k, key in (('follow', 'FollowPikminNum'), ('onion', 'OnyonPikminNum')):
        p = m.get(key)
        out[k] = _leaves_decode(pkg, bytes(p.value.data))[0] if p is not None and hasattr(p.value, 'data') else {}
    return out


@lru_cache(maxsize=1)
def preset_users():
    """preset row -> the maps that start with it (a shared row changes all of them)"""
    from . import gameindex
    out = {}
    for m in gameindex.list_maps():
        r = _persistent(m['id'])['world'].get('PresetStartName')
        if r:
            out.setdefault(r, []).append(_base(m['id']))
    return out


def apply_preset(slot, proj, stage: Path, log):
    """the Rules tab's start Pikmin into the map's DT_PresetStart row (after the data-table step: starts from its copy if it wrote one)"""
    R = (proj.get('rules') or {}).get('start')
    if not R or not slot:
        return None
    row = _persistent(slot)['world'].get('PresetStartName')
    if not row:
        log('  rules: %s names no start preset - start Pikmin not written' % _base(slot))
        return None
    rel = 'Carrot4/Content/' + PRESET + '.uasset'
    out = stage / rel
    pkg = _preset_pkg(out if out.exists() else config.LEGACY / rel)
    m = _preset_maps(pkg, row)
    if not m:
        log('  rules: no start preset row %s - not written' % row)
        return None
    from p4kit import properties as PR
    done = []
    for k, key in (('follow', 'FollowPikminNum'), ('onion', 'OnyonPikminNum')):
        if not R.get(k) or m.get(key) is None:
            continue
        cur, _ = _leaves_decode(pkg, bytes(m[key].value.data))
        for col, v in R[k].items():
            cur[col] = [int(x) for x in (v + [0, 0, 0])[:3]]
        m[key].value = PR.Raw(_leaves_encode(pkg, cur))
        done.append('%s %s' % (k, ', '.join('%s %d' % (c, sum(v)) for c, v in cur.items() if sum(v))))
    if R.get('max') is not None and m.get('MaxPikmins') is not None:
        m['MaxPikmins'].value = int(R['max']); done.append('max %d' % int(R['max']))
    out.parent.mkdir(parents=True, exist_ok=True)
    pkg.save(out)
    log('  rules: start preset %s: %s' % (row, '; '.join(done) or 'unchanged'))
    return done


# ------------------------------------------------------------------ any level can be any kind (user 2026-11-16: "I dont want replacements ... every level can become a
# vs, dandori challenge or normal level. And the sage leaf stuff should all be under dandori challenge"): the game-rule object INSIDE the level is given another class
RULE_CLS = {'cave': 'BP_CarrotGameRuleStory', 'treasure': 'BP_CarrotGameRuleStoryCaveOtakaraCollect', 'trial': 'BP_CarrotGameRuleStoryCaveExtra',
            'battle': 'BP_CarrotGameRuleVsYYB'}
RULE_OF = {'BP_CarrotGameRuleStory_C': 'cave', 'BP_CarrotGameRuleStoryCaveOtakaraCollect_C': 'treasure', 'BP_CarrotGameRuleStoryCaveExtra_C': 'trial',
           'BP_CarrotGameRuleVsYYB_C': 'battle', 'BP_CarrotGameRuleVsBase_C': 'battle'}
ROW_TPL = {'ui': 'Cave003_F00_P', 'rank': 'Cave003_F00_P', 'theme': 'CaveESP000_F00', 'sp': 'NewRow'}      # game rows new ones start from
SPLIST = 'Carrot4/GameScene/DT_CaveSPLevels'


def target_rule(R):
    """the rule the project asks for: 'cave' / 'treasure' / 'trial' (/ 'battle' later), None = keep the level's own"""
    k = (R or {}).get('kind')
    if k == 'cave':
        return 'cave'
    if k == 'challenge':
        return 'treasure' if ((R or {}).get('goal') or 'Treasure') == 'Treasure' else 'trial'
    return None


def level_ident(proj, slot):
    """(level name, scene name) the game knows this level by: the replaced / edited map's own, or the new entry's (Cave9NN) when built as a new cave"""
    base = _base(slot)
    if proj.get('newEntry') and 'Madori/Cave' in (slot or ''):
        from . import newcave
        base = newcave.level_name(proj)
        return base, base
    if proj.get('newEntry') and 'Main/Area/' in (slot or ''):          # a new overworld level (2026-12-06)
        from . import newarea
        base = newarea.new_id(proj)
        return base, base
    return base, scene_name(slot)


def level_path(proj, slot):
    lv, _ = level_ident(proj, slot)
    d = slot
    if proj.get('newEntry') and 'Madori/Cave' in (slot or ''):
        from . import newcave
        d = 'Madori/Cave/%s/%s' % (newcave.new_id(proj), lv)
    elif proj.get('newEntry') and 'Main/Area/' in (slot or ''):
        d = 'Main/Area/%s' % lv
    return '/Game/Carrot4/Maps/%s/%s_P.%s_P' % (d, lv, lv)


def kind_info(proj, slot):
    """what the Rules tab shows for 'What kind of level is this?': the level's own kind and the rows its challenge settings use (game values or templates)"""
    P = _persistent(slot)
    own = RULE_OF.get(P['rule'] or '', 'battle' if '/Ddb/' in (slot or '') else 'cave')
    lv, scene = level_ident(proj, slot)
    rank = _rows(RANK).get(lv + '_P') or _rows(RANK).get(ROW_TPL['rank']) or {}
    th = _rows(THEME).get(scene) or _rows(THEME).get(ROW_TPL['theme']) or {}
    return {'own': own, 'level': lv, 'scene': scene, 'hasRank': (lv + '_P') in _rows(RANK), 'hasTheme': scene in _rows(THEME),
            'medals': {k: rank.get(k) for k in ('Gold', 'Silver', 'Copper')},
            'trial': {'goal': _strip(th.get('ExtraCaveThemeType')), 'cids': list(th.get('CIDList') or []), 'radius': th.get('NpcGoalRadius'),
                      'medals': {'Platinum': th.get('PlatinumTimer'), 'Gold': th.get('GoldTimer'), 'Silver': th.get('SliverTimer'), 'Copper': th.get('CopperTimer')},
                      'goals': TRIAL_GOALS}}


def kind_edits(proj, slot):
    """data-table edits a kind change needs: new rows (menu card, medals, challenge list, Sage Leaf goal) and their values"""
    R = proj.get('rules') or {}
    t = target_rule(R)
    if not t or not slot:
        return []
    lv, scene = level_ident(proj, slot)
    out = []
    ui = _rows(UICAVE)
    if t == 'treasure':
        key = lv + '_P'
        if key not in ui:
            out.append({'asset': UICAVE, 'addRow': key, 'from': ROW_TPL['ui']})
        out.append({'asset': UICAVE, 'row': key, 'prop': 'Rule', 'value': 'EUICaveRule::Poko', 'type': 'EnumProperty', 'enum': 'EUICaveRule'})
        if key not in _rows(RANK):
            out.append({'asset': RANK, 'addRow': key, 'from': ROW_TPL['rank']})
        lp = level_path(proj, slot)
        if not any(((r or {}).get('OpenLevel') or {}).get('soft') == lp for r in _rows(SPLIST).values()):
            out.append({'asset': SPLIST, 'addRow': 'Mod_' + lv, 'from': ROW_TPL['sp']})
            out.append({'asset': SPLIST, 'row': 'Mod_' + lv, 'prop': 'OpenLevel', 'soft': lp})
    if t == 'trial' and scene not in _rows(THEME):
        out.append({'asset': THEME, 'addRow': scene, 'from': ROW_TPL['theme']})
    return out


def swap_rule(pkg, export_name, target, log):
    """give the level's game-rule object the class + template of another rule blueprint (imports added like the game's own levels hold them)"""
    bp = RULE_CLS[target]
    path = '/Game/Carrot4/Placeables/GameRule/' + bp
    idx = next(i for i, e in enumerate(pkg.exports) if str(e['name']) == export_name) + 1
    e = pkg.exports[idx - 1]
    old_c, old_t = e['class_index'], e['template_index']
    pk = pkg.add_import('/Script/CoreUObject', 'Package', 0, path)
    ci = pkg.add_import('/Script/Engine', 'BlueprintGeneratedClass', pk, bp + '_C')
    ti = pkg.add_import(path, bp + '_C', pk, 'Default__' + bp + '_C')
    if (old_c, old_t) == (ci, ti):
        return False
    deps = [list(d) for d in pkg.preload_deps(idx)]
    deps = [[ci if x == old_c else ti if x == old_t else x for x in d] for d in deps]
    e['class_index'], e['template_index'], e['class_changed'] = ci, ti, True
    e['deps'], e['deps_changed'] = deps, True
    log('  rules: game rule of the level is now %s (was %s)' % (bp, pkg.object_path(old_c).split('.')[-1]))
    return True


# ------------------------------------------------------------------ a goal challenge's own texts (its info screen: title, rule, the intro, the counter)
# the game keys them by scene name: MapName <scene> (floor title), ChallengeCaveUI <scene>_Info / _Outline / _ActiveMission_Title / _ActiveMission;
# a converted level gets its own keys (texts of the game's floor with the same goal unless the Rules tab has its own title / intro)
GOAL_TEXT_FROM = {'GenseiDead': 'CaveESP000_F00', 'GoalShizai': 'CaveESP000_F01', 'ActorCollect': 'CaveESP000_F02', 'GoalOtakara': 'CaveESP000_F03', 'GoalGate': 'CaveESP000_F05'}
GOAL_INTRO = {'GenseiDead': 'Let us see your Dandori. Defeat all of the creatures\nbefore the time runs out.',
              'ActorCollect': 'Let us see your Dandori. Collect everything you are\nasked for before the time runs out.',
              'GoalOtakara': 'Let us see your Dandori. Bring the treasures to the\ngoal before the time runs out.',
              'GoalShizai': 'Let us see your Dandori. Bring the materials to the\ngoal before the time runs out.',
              'GoalGate': 'Let us see your Dandori. Reach the goal before the\ntime runs out.'}
TEXT_PARTS = (('FloorTitleLabelId', 'MapName', ''), ('RuleLabelId', 'ChallengeCaveUI', '_Info'), ('InformationLabelId', 'ChallengeCaveUI', '_Outline'),
              ('InformationTitleLabelId', 'ChallengeCaveUI', '_ActiveMission_Title'), ('InformationMessageLabelId', 'ChallengeCaveUI', '_ActiveMission'))


def prepare(proj, log=lambda m: None):
    """a copy of the project with the goal challenge's texts and label ids added (None when nothing to add)"""
    R = proj.get('rules') or {}
    slot = (proj.get('slot') or {}).get('map')
    t = target_rule(R)
    tr = R.get('trial') or {}
    if not slot or not (t == 'trial' or (t is None and tr.get('title') or tr.get('outline'))):
        return None
    import copy
    from . import texts as TX
    lv, scene = level_ident(proj, slot)
    goal = R.get('goal') if t == 'trial' else (kind_info(proj, slot)['trial'].get('goal') or 'GenseiDead')
    src = GOAL_TEXT_FROM.get(goal, 'CaveESP000_F00')
    P = copy.deepcopy(proj)
    P.setdefault('texts', []); P.setdefault('dataEdits', [])
    own = scene in _rows(THEME) and not (t == 'trial' and RULE_OF.get(_persistent(slot)['rule'] or '') != 'trial')
    def text_of(table, key):
        try:
            return next((e['text'] for e in TX.entries(table, key, 50) if e['key'] == key), '')
        except Exception:
            return ''
    n = 0
    for prop, table, suf in TEXT_PARTS:
        key = scene + suf
        txt = None
        if prop == 'FloorTitleLabelId' and tr.get('title'):
            txt = tr['title']
        elif prop == 'FloorTitleLabelId' and text_of(table, key):
            txt = None                                   # no title typed: the level keeps its own name (MapName <scene> exists)
        elif prop == 'FloorTitleLabelId':                # no title typed and no MapName row: the level's own display name ("Doppelganger's Den - floor 4")
            try:
                from .routes_v2 import _map_names
                txt = _map_names(None, None, None).get(slot) or (proj.get('menuName') or lv)
            except Exception:
                txt = proj.get('menuName') or lv
        elif prop == 'InformationLabelId' and tr.get('outline'):
            txt = '[Npc:Icon chara="%s"/]' % (tr.get('outlineBy') or 'LeafHermit') + tr['outline']
        elif prop == 'InformationLabelId' and (not own or tr.get('outlineBy')):      # no text typed: the made-up intro, said by who was picked
            txt = '[Npc:Icon chara="%s"/]' % (tr.get('outlineBy') or 'LeafHermit') + GOAL_INTRO.get(goal, GOAL_INTRO['GenseiDead'])
        elif not own:
            txt = text_of(table, src + suf)
        if txt is None and not own:                      # the label still points at this level's key
            P['dataEdits'].append({'asset': THEME, 'row': scene, 'prop': prop, 'value': key})
            continue
        if txt is None:
            continue
        P['texts'] = [x for x in P['texts'] if not (x['table'] == table and x['key'] == key)] + [{'table': table, 'key': key, 'text': txt}]
        if not own:
            P['dataEdits'].append({'asset': THEME, 'row': scene, 'prop': prop, 'value': key})
        n += 1
    log('  rules: %d challenge text(s) for %s' % (n, scene))
    return P
