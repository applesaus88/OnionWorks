"""Night expeditions overview: every overworld area's night placements, split by the night pattern (BirthCond
NightAdventurePattern, CondInt 0 / 1 / 2) that makes them appear, plus the area's night briefing / message rows.

  overview()          [{map, name, patterns: [{n, enemies: [{cls, name, count}], objects: [...], total}], dayAndNight, files}]
  pattern_of(item)    night pattern of one placement entry (dict from the JSON assets), None when it has none
"""
import json
from collections import OrderedDict

from . import config, gameindex

PATTERN = 'EActorPlacementCondition::NightAdventurePattern'


def pattern_of(g):
    for c in (g.get('RebirthInfo') or {}).get('BirthCond') or []:
        if isinstance(c, dict) and c.get('Condition') == PATTERN:
            return int(c.get('CondInt') or 0)
    return None


def _area_maps():
    return [m for m in gameindex.list_maps() if m['kind'] == 'area' and any(a.endswith('_Night') for a in m['ap_files'])]


def area(map_id):
    from . import library
    pats = OrderedDict()
    night_only = 0
    files = []
    mdir = config.MAPS_ROOT / map_id / 'ActorPlacementInfo'
    for f in sorted(mdir.glob('AP_*.uasset.json')):
        name = f.name.replace('.uasset.json', '')
        d = json.load(open(f))
        hit = 0
        for e in d['exports']:
            for g in e['properties'].get('ActorGeneratorList') or []:
                n = pattern_of(g)
                if n is None:
                    if str((g.get('RebirthInfo') or {}).get('ActivityTime', '')).endswith('Nighttime'):
                        night_only += 1
                    continue
                hit += 1
                cls = g['SoftRefActorClass']['soft']
                short = gameindex.short_name(cls)
                cat = gameindex.category_of(cls)[0]
                p = pats.setdefault(n, {'n': n, 'enemies': {}, 'objects': {}, 'total': 0})
                bucket = p['enemies'] if cat == 'Enemy' else p['objects']
                it = bucket.setdefault(cls, {'cls': cls, 'name': library.display_name(short, cat), 'count': 0, 'category': cat})
                it['count'] += int((g.get('GenerateInfo') or {}).get('GenerateNum', 1) or 1)
                p['total'] += 1
        if hit:
            files.append(name)
    out = []
    for n in sorted(pats):
        p = pats[n]
        p['enemies'] = sorted(p['enemies'].values(), key=lambda x: (-x['count'], x['name']))
        p['objects'] = sorted(p['objects'].values(), key=lambda x: (-x['count'], x['name']))
        p['enemyCount'] = sum(x['count'] for x in p['enemies'])
        out.append(p)
    return {'patterns': out, 'nightOnly': night_only, 'files': files}


def overview():
    from .routes_v2 import _map_names
    names = _map_names(None, None, None)
    res = []
    for m in _area_maps():
        a = area(m['id'])
        a.update({'map': m['id'], 'name': names.get(m['id'], m['id'].split('/')[-1])})
        res.append(a)
    return res
