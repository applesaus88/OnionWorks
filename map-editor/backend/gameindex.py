"""Index of the game's maps, placements and entity classes, read from the decoded asset JSON (assets_json)."""
import json, re, collections, threading
from pathlib import Path
from . import config

_lock = threading.Lock()
_cache = {}

OBJECT_GROUPS = {'Otakara': 'Treasure', 'Wasurena': 'LostItem', 'Pelplant': 'Pellet', 'OjamaBlock': 'Obstacle', 'Camp': 'Camp',
                 'Egg': 'Egg', 'Mush': 'Mushroom', 'Plants': 'Plant', 'Onyon': 'Onion', 'OnyonCarry': 'Onion'}
TOP_GROUPS = {'Teki': 'Enemy', 'Gimmicks': 'Gimmick', 'WorkObjects': 'Obstacle', 'Pod': 'Pod', 'Npc': 'NPC', 'Items': 'Item',
              'Pikmin': 'Pikmin', 'Objects': 'Object'}


def category_of(cls_path: str):
    """(category, group) from the class path, e.g. /Game/Carrot4/Placeables/Objects/Otakara/GOtaDuckM.. -> ('Treasure','Otakara')"""
    parts = cls_path.split('/')
    if 'Placeables' in parts:
        i = parts.index('Placeables')
        top = parts[i + 1] if len(parts) > i + 1 else ''
        grp = parts[i + 2] if len(parts) > i + 3 else ''
        if top == 'Objects' and grp in OBJECT_GROUPS:
            return OBJECT_GROUPS[grp], grp
        return TOP_GROUPS.get(top, 'Other'), grp
    if '/Audio/' in cls_path:
        return 'Sound', ''
    if '/Core/Actor/VS' in cls_path:
        return 'VS', ''
    return 'Other', ''


def short_name(cls_path: str) -> str:
    n = cls_path.split('/')[-1].split('.')[0]
    return n


def _classify_map(rel: str):
    parts = rel.split('/')
    if rel.startswith('Main/Area/'):
        return 'area', parts[-1]
    if rel.startswith('Madori/Cave/'):
        return 'cave', parts[-1]
    if rel.startswith('Madori/Ddb/'):
        return 'ddb', parts[-1]
    if rel.startswith('Ending/') or rel.startswith('Madori/Zukan') or rel.startswith('Madori/CharaEdit'):
        return 'special', parts[-1]                  # ending scene, Piklopedia room, character creator room
    return 'other', parts[-1]


def list_maps():
    """All maps that have placement files: [{id, kind, name, ap_files:[...], sublevels:[...]}]"""
    with _lock:
        if 'maps' in _cache:
            return _cache['maps']
    maps = {}
    for f in sorted(config.MAPS_ROOT.rglob('AP_*.uasset.json')):
        mdir = f.parent.parent
        rel = mdir.relative_to(config.MAPS_ROOT).as_posix()
        m = maps.setdefault(rel, {'id': rel, 'ap_files': []})
        m['kind'], m['name'] = _classify_map(rel)
        m['ap_files'].append(f.name.replace('.uasset.json', ''))
    for rel, m in maps.items():
        sub = config.MAPS_ROOT / rel / 'Sublevels'
        m['sublevels'] = sorted(p.name.replace('.umap.json', '') for p in sub.glob('*.umap.json')) if sub.exists() else []
        m['has_apl'] = any(a.startswith('APL_') for a in m['ap_files'])
    out = sorted(maps.values(), key=lambda m: (m['kind'], m['name']))
    if out:                       # no game data yet (asked during the first setup): ask again next time (2026-12-02 first-time test: empty object list)
        with _lock:
            _cache['maps'] = out
    return out


def _vec(d, default=0.0):
    return [float(d.get('X', default)), float(d.get('Y', default)), float(d.get('Z', default))]


def _quat_to_yaw_deg(q):
    import math
    x, y, z, w = q['X'], q['Y'], q['Z'], q['W']
    return math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


def _entry_summary(map_id, file, idx, g):
    cls = g['SoftRefActorClass']['soft']
    tr = g.get('Transform') or g.get('InitTransform') or {}
    loc = _vec(tr.get('Translation', {}))
    rot = tr.get('Rotation', {'X': 0, 'Y': 0, 'Z': 0, 'W': 1})
    sc = _vec(tr.get('Scale3D', {}), 1.0)
    gi = g.get('GenerateInfo', {})
    rb = g.get('RebirthInfo', {})
    return {
        'map': map_id, 'file': file, 'index': idx, 'cls': cls, 'name': short_name(cls), 'category': category_of(cls)[0], 'group': category_of(cls)[1],
        'pos': loc, 'yaw': _quat_to_yaw_deg(rot), 'scale': sc,
        'num': gi.get('GenerateNum', 1), 'radius': gi.get('GenerateRadius', 0.0),
        'uid': gi.get('DebugUniqueId'), 'activity': rb.get('ActivityTime', ''), 'rebirth': rb.get('RebirthType', ''),
        'birthCond': [str(c) for c in (rb.get('BirthCond') or [])][:4],
    }


def load_placements(map_id: str):
    """Placement entries of one map: [{... summary ...}], read from every AP_*.json of the map (not the APL list)."""
    mdir = config.MAPS_ROOT / map_id / 'ActorPlacementInfo'
    out = []
    for f in sorted(mdir.glob('AP_*.uasset.json')):
        d = json.load(open(f))
        name = f.name.replace('.uasset.json', '')
        for e in d['exports']:
            for i, g in enumerate(e['properties'].get('ActorGeneratorList') or []):
                out.append(_entry_summary(map_id, name, i, g))
    return out


def raw_entry(map_id: str, file: str, index: int):
    d = json.load(open(config.MAPS_ROOT / map_id / 'ActorPlacementInfo' / f'{file}.uasset.json'))
    for e in d['exports']:
        lst = e['properties'].get('ActorGeneratorList') or []
        if lst:
            return lst[index]
    raise KeyError('no generator list')


def build_catalog(force=False):
    """Every entity class used by the game with counts and a template (the most common raw entry) to clone."""
    cp = config.CACHE / 'catalog.json'
    if cp.exists() and not force:
        return json.load(open(cp))
    cat = {}
    for m in list_maps():
        mdir = config.MAPS_ROOT / m['id'] / 'ActorPlacementInfo'
        for f in sorted(mdir.glob('AP_*.uasset.json')):
            d = json.load(open(f))
            name = f.name.replace('.uasset.json', '')
            for e in d['exports']:
                for i, g in enumerate(e['properties'].get('ActorGeneratorList') or []):
                    cls = g['SoftRefActorClass']['soft']
                    c = cat.setdefault(cls, {'cls': cls, 'name': short_name(cls), 'category': category_of(cls)[0], 'group': category_of(cls)[1],
                                             'count': 0, 'maps': set(), 'files': collections.Counter(), 'template': None})
                    c['count'] += 1
                    c['maps'].add(m['id'])
                    suffix = re.sub(r'^AP_.*?_P_?', '', name) or 'Main'
                    c['files'][suffix] += 1
                    # the template is the first normal placement; one from a cutscene file only while there is no other (user 2026-10-29: a placed Spotty
                    # Bulbear never appeared - its template was Giant's Hearth's day-end one, DemoBindName DayEndEnnmy01, which waits for that cutscene)
                    if c['template'] is None or ('Demo' in c['template']['file'] and 'Demo' not in name):
                        c['template'] = {'map': m['id'], 'file': name, 'index': i}
    out = []
    for c in cat.values():
        c['maps'] = sorted(c['maps'])[:6]
        c['files'] = dict(c['files'])
        out.append(c)
    out.sort(key=lambda c: (c['category'], -c['count']))
    if out:                                          # no game data yet (first start before setup): never keep an empty list (2026-12-02 beta check)
        config.CACHE.mkdir(exist_ok=True)
        json.dump(out, open(cp, 'w'))
    return out


def catalog_lookup():
    return {c['cls']: c for c in build_catalog()}


def template_for(cls: str):
    c = catalog_lookup().get(cls)
    if not c:
        raise KeyError(cls)
    t = c['template']
    return raw_entry(t['map'], t['file'], t['index'])
