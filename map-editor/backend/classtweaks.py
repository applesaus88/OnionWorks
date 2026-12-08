"""Values the game keeps on an object TYPE (its blueprint), not on each placed object - e.g. how many Pikmin it takes to push a paper bag or a
cardboard box (PushAffordance.WorkNum, 10 in the game). A change applies to every object of the types that share that blueprint, in every map.
proj['classTweaks'] = [{'cls': class path, 'key': 'pushNum', 'value': n}]"""
import re
from pathlib import Path
from . import config, library as L

TWEAKS = {
    'pushNum': {'label': 'Pikmin needed to push it', 'export': 'PushAffordance_GEN_VARIABLE', 'prop': 'WorkNum', 'type': 'int', 'min': 1, 'max': 100},
    # paper bags: how far the Pikmin push it straight ahead before it drops off the ledge (PushGimmickAIParameter.GoalDist: 115 cm bags, 213 cm the tall bag)
    # enemies: how close Pikmin must come before a sleeping / resting enemy wakes up (TekiAIParameter.SearchAreaRest; Bulborb 60 cm). 0 = only when it
    # is attacked (user 2026-10-21: "for sleep modes do aggro when attacked or aggro when nearby"). The AI part has a different name per species.
    'wakeRadius': {'label': 'Wakes up when Pikmin are this close (cm, 0 = only when attacked)', 'export_rx': r'AI_GEN_VARIABLE$', 'path': ['TekiAIParameter', 'SearchAreaRest'],
                   'prop': 'Radius', 'also': ['SphereRadius'], 'type': 'float', 'min': 0, 'max': 3000},
    # squashable bag (GDownWall): the Pikmin weight that crushes it (RideAffordanceComponent.NeedWeight; not in the blueprint -> the C++ default 10,
    # constructor 0x34dab00: mov w9,#0xa; str w9,[x19,#0x390])
    'squashWeight': {'label': 'Weight needed to squash it', 'export': 'RideAffordance_GEN_VARIABLE', 'prop': 'NeedWeight', 'type': 'int', 'min': 1, 'max': 200, 'default': 10},
    # potted plant (GPullNekko): pulling energy before it moves (PullNekkoAIParameter.RequiredEnergyToMove; C++ default 6, constant 0x81a3720) and how
    # many Pikmin can pull at once (PullNekkoAffordance.MaxWorkNum 10)
    'pullEnergy': {'label': 'Pulling needed before it comes out', 'export': 'PullNekkoAI_GEN_VARIABLE', 'path': ['PullNekkoAIParameter'], 'prop': 'RequiredEnergyToMove', 'type': 'float', 'min': 0.5, 'max': 500, 'default': 6.0},
    'pullSlots': {'label': 'Pikmin that can pull at once', 'export': 'PullNekkoAffordance_GEN_VARIABLE', 'prop': 'MaxWorkNum', 'type': 'int', 'min': 1, 'max': 50},
    # carry Onions (GOnyonCarry*, the Onions found in caves): carry weight and most carriers (TestCarryAffordance Min / Max; Red 3/6 ... Purple
    # 100/200 in the game). The random cave's 'one random type' start lowers them so a squad of 10 can carry them home (user 2026-11-17)
    'carryMin': {'label': 'Pikmin needed to carry it', 'export': 'TestCarryAffordance_GEN_VARIABLE', 'prop': 'Min', 'type': 'int', 'min': 1, 'max': 200},
    'carryMax': {'label': 'Most Pikmin that carry it', 'export': 'TestCarryAffordance_GEN_VARIABLE', 'prop': 'Max', 'type': 'int', 'min': 1, 'max': 200},
    # Waterwraith (GAmeBozu): the levels where it can be hurt (AmeBozuAIParameter.CanAttackLevelNames; the game: Cave014_F04_P, Cave016_F15_P -
    # everywhere else it cannot be fought). The value is a level name added to that list (Colossal Caverns: its own slot, 2026-11-24)
    'attackLevel': {'label': 'Can be fought in this level too', 'export': 'AmeBozuAI_GEN_VARIABLE', 'path': ['AmeBozuAIParameter'], 'prop': 'CanAttackLevelNames', 'type': 'name_append', 'min': None, 'max': None},
    'pushDist': {'label': 'Push distance (cm)', 'export': 'PushGimmickAI_GEN_VARIABLE', 'path': ['PushGimmickAIParameter'], 'prop': 'GoalDist', 'type': 'float', 'min': 20, 'max': 2000},
}


def _get(e, t):
    p = e.get('properties') or {}
    for k in t.get('path', []):
        p = p.get(k) if isinstance(p, dict) else None
    return p.get(t['prop']) if isinstance(p, dict) else None


def _pkg(c):
    return c.split('.')[0]


def _chain(cls):
    """[(class, exports)] of the class and its parents, nearest first"""
    out, seen = [], set()
    for c, e in L._exports_up(cls):
        if c not in seen:
            seen.add(c); out.append((c, []))
        out[-1][1].append(e)
    return out


def _name(e):
    return e.get('name') or e.get('object_name') or e.get('ObjectName')


def value(proj, cls, key):
    """the value in this hack: the hack's own change for that type, else the game's"""
    inf = info(cls, key)
    if not inf:
        return None
    for tw in (proj or {}).get('classTweaks') or []:
        if tw.get('key') == key:
            o = info(tw['cls'], key)
            if o and o['owner'] == inf['owner']:
                return tw['value']
    return inf['value']


_INFO = {}


def info(cls, key):
    """the game's numbers do not change while the editor runs: worked out once per type (it read ~2000 blueprint files every time, 0.7 s per paper bag
    on each connections refresh - the editor paused after every edit)"""
    if (cls, key) not in _INFO:
        _INFO[(cls, key)] = _info(cls, key)
    r = _INFO[(cls, key)]
    return dict(r) if r else r


def _info(cls, key):
    """{label, value (the game's), owner (blueprint that gets changed), shared (object types that change with it)}"""
    t = TWEAKS[key]
    chain = _chain(cls)
    is_ex = (lambda e: re.search(t['export_rx'], _name(e) or '') and (e.get('properties') or {}).get(t['path'][0]) is not None) if t.get('export_rx') else (lambda e: _name(e) == t['export'])
    owner = next((c for c, exs in chain if any(is_ex(e) for e in exs)), None)
    if owner is None:
        return None
    exname = next(_name(e) for c, exs in chain if c == owner for e in exs if is_ex(e))
    value = next((_get(e, t) for c, exs in chain for e in exs if is_ex(e) and _get(e, t) is not None), None)
    if value is None:
        value = t.get('default')                 # not stored in any blueprint: the game's code default (read from its constructor)
    if value is None:
        return None
    shared = sorted({i['name'] for i in L.library() if any(c == owner for c, _ in _chain(i['cls']))})
    out = {'key': key, 'label': t['label'], 'value': value, 'owner': owner, 'export': exname, 'shared': shared, 'min': t['min'], 'max': t['max']}
    if key == 'wakeRadius':                     # only enemies that sleep until something wakes them (Bulborb AI family; user 2026-10-21 "like the bulborb")
        ex = next((e for c, exs in chain if c == owner for e in exs if _name(e) == exname), {})
        out['sleeps'] = _sleeps((ex.get('class') or '').split('.')[-1])
    return out


def _sleeps(ai_class):
    from . import gamedata
    classes = gamedata._reflection()[0]
    n = ai_class
    while n and n in classes:
        if n == 'ChappyBaseAIComponent':
            return True
        n = classes[n].get('super')
    return False


def export(proj, stage: Path, work: Path, log):
    from .treasures import uasset_edit
    by_owner = {}
    for tw in proj.get('classTweaks') or []:
        inf = info(tw['cls'], tw['key'])
        if not inf:
            log('  %s: no %s on this object type, skipped' % (tw['cls'].split('.')[-1], tw['key'])); continue
        t = TWEAKS[tw['key']]
        ops = by_owner.setdefault(inf['owner'], [])
        if t['type'] == 'name_append':                   # a name added to a name list (once)
            if str(tw['value']) not in (inf['value'] or []):
                ops.append({'op': 'append_name_nested', 'export': inf['export'], 'path': t.get('path', []) + [t['prop']], 'value': str(tw['value'])})
            log('  %s: %s += %s' % (inf['owner'].split('.')[-1], t['prop'], tw['value']))
            continue
        n = max(t['min'], min(t['max'], (float if t['type'] == 'float' else int)(tw['value'])))
        for prop in [t['prop']] + t.get('also', []):
            ops.append({'op': 'add_nested_prop', 'export': inf['export'], 'path': t.get('path', []), 'name': prop, 'type': t['type'], 'value': n})
        if tw['key'] == 'pushNum':                   # the Pikmin team the game sends follows the same number (paper bag: MinFormationNum 10, MaxPikminSlotNum 20)
            for c, exs in _chain(inf['owner']):
                if c == inf['owner'] and any(_name(e) == 'CarrotDestroyStrategy_GEN_VARIABLE' for e in exs):
                    ops.append({'op': 'add_nested_prop', 'export': 'CarrotDestroyStrategy_GEN_VARIABLE', 'path': [], 'name': 'MinFormationNum', 'type': 'int', 'value': n})
                    ops.append({'op': 'add_nested_prop', 'export': 'CarrotDestroyStrategy_GEN_VARIABLE', 'path': [], 'name': 'MaxPikminSlotNum', 'type': 'int', 'value': max(20, n * 2)})
        log('  %s: %s = %g (every %s)' % (inf['owner'].split('.')[-1], t['label'], n, ', '.join(inf['shared'])))
    out = {}
    for owner, ops in by_owner.items():
        rel = _pkg(owner)[len('/Game/'):] + '.uasset'
        src = config.LEGACY / 'Carrot4/Content' / rel
        dst = stage / 'Carrot4/Content' / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        ops = [o for i, o in enumerate(ops) if o not in ops[i + 1:]]
        cn = owner.split('.')[-1]                    # uasset-edit finds exports by their full path ('GYBoxBase_C.PushAffordance_GEN_VARIABLE')
        ops = [dict(o, export=o['export'] if '.' in o['export'] else cn + '.' + o['export']) for o in ops]
        uasset_edit(src, dst, ops, work / ('tweak_' + _pkg(owner).split('/')[-1]))
        out[owner] = len(ops)
    return out
