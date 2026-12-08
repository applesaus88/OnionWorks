"""Look of a game map: the level pieces that are pure decoration (plants, background scenery, light shafts, decor pieces) can be moved,
turned, scaled or removed, and the map's day / night lighting assets (EnvParamScene) edited.

Solid pieces (flowerpots, bricks, boards ... in the Map pieces mode, user 2026-10-22) can be moved too: the game's navigation is baked, so the
build closes the floor where a solid piece now stands and its old top surface (objlinks.piece_stamps); the empty spot it leaves stays a hole the
Pikmin walk around. Decoration is recognised by its sublevel (Plants, Background, Effects) or by decor class names (_DC_ / _BG_ / _ACT / Foliage)."""
import json, math, re, sys
from pathlib import Path
from . import config

if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit.uasset import Package      # noqa: E402

DECOR_LEVELS = ('Plants', 'Background', 'Effects')
FAR = -1.0e6


def _level_kind(level):
    return level.split('_', 2)[-1] if '_' in level else level


def is_decor(level, cls):
    return any(level.endswith('_' + k) for k in DECOR_LEVELS) or bool(re.search(r'_(DC|BG)_|_ACT_C$|Plants|Foliage|LightShaft|_eft_', cls or ''))


def editable(level, cls):
    """every piece can be moved now (Map pieces mode); solid ones get their floor fixed by the build"""
    return True, '' if is_decor(level, cls) else 'solid'


def _umap_json(map_id, level):
    base = map_id.rstrip('/').split('/')[-1]
    p = config.MAPS_ROOT / map_id / ('Sublevels/%s.umap.json' % level)
    if not p.exists():
        p = config.MAPS_ROOT / map_id / ('%s.umap.json' % level)
    return json.load(open(p))


def part_info(map_id, level, actor):
    d = _umap_json(map_id, level)
    ex = {e['name']: e for e in d['exports'] if (e.get('outer') or '').startswith(level + '.PersistentLevel')}
    a = next((e for e in d['exports'] if e['name'] == actor and (e.get('outer') or '') == level + '.PersistentLevel'), None)
    if not a:
        raise KeyError('no actor %s in %s' % (actor, level))
    cls = a['class'].split('.')[-1]
    root = (a.get('properties') or {}).get('RootComponent', {}).get('object', '').split('.')[-1]
    rp = (next((e for e in d['exports'] if e['name'] == root and (e.get('outer') or '').endswith('.' + actor)), None) or {}).get('properties') or {}
    l, r, s = rp.get('RelativeLocation') or {}, rp.get('RelativeRotation') or {}, rp.get('RelativeScale3D') or {}
    ok, why = editable(level, cls)
    return {'level': level, 'actor': actor, 'cls': cls, 'root': root, 'loc': [l.get('X', 0.0), l.get('Y', 0.0), l.get('Z', 0.0)],
            'rot': [r.get('Pitch', 0.0), r.get('Yaw', 0.0), r.get('Roll', 0.0)], 'scale': [s.get('X', 1.0), s.get('Y', 1.0), s.get('Z', 1.0)],
            'editable': ok, 'why': why, 'solid': not is_decor(level, cls)}


def apply(proj, stage: Path, log):
    """proj.levelEdits [{level, actor, loc?, rot?, scale?, removed?}] -> edited sublevel files of the map"""
    from .levels_edit import _paths, _vec_prop_template, _set_native
    slot = (proj.get('slot') or {}).get('map')
    edits = [e for e in (proj.get('levelEdits') or []) if e.get('level') and e.get('actor')]
    if not slot or not edits:
        return {}
    by = {}
    for e in edits:
        by.setdefault(e['level'], []).append(e)
    n = 0
    for level, lst in by.items():
        rel = 'Carrot4/Content/Carrot4/Maps/%s/Sublevels/%s.umap' % (slot, level)
        if not (config.LEGACY / rel).exists():
            rel = 'Carrot4/Content/Carrot4/Maps/%s/%s.umap' % (slot, level)
        src = stage / rel if (stage / rel).exists() else config.LEGACY / rel
        pkg = Package.load(src).parse_exports()
        paths = _paths(pkg)
        tpl_loc = _vec_prop_template(paths, 'RelativeLocation', None)
        tpl_rot = _vec_prop_template(paths, 'RelativeRotation', None)
        tpl_sc = None
        try:
            tpl_sc = _vec_prop_template(paths, 'RelativeScale3D', None)
        except KeyError:
            from .placements import clone
            tpl_sc = clone(tpl_loc); tpl_sc.name = 'RelativeScale3D'
        for e in lst:
            info = part_info(slot, level, e['actor'])
            if not info['editable']:
                log('  level piece %s skipped: %s' % (e['actor'], info['why'])); continue
            for path, val in (e.get('props') or {}).items():          # {"Component.Property": value} (tsuchi 'set', 2026-11-10)
                comp, _, pname = path.rpartition('.')
                ck = '%s.PersistentLevel.%s.%s' % (level, e['actor'], comp) if comp else '%s.PersistentLevel.%s' % (level, e['actor'])
                pb = paths.get(ck, {}).get('body')
                pr = next((q for q in (pb.props or []) if q.name == pname), None) if pb is not None and pb.raw is None else None
                if pr is None:
                    log('  level piece %s: %s not found (only properties the game file already stores can be set)' % (e['actor'], path)); continue
                old = pr.value
                if pr.type in ('IntProperty', 'Int64Property', 'UInt32Property', 'Int16Property', 'Int8Property', 'UInt16Property', 'UInt64Property'):
                    pr.value = int(val)
                elif pr.type in ('FloatProperty', 'DoubleProperty'):
                    pr.value = float(val)
                elif pr.type == 'BoolProperty':
                    pr.value = bool(val)
                elif pr.type == 'ByteProperty' and isinstance(old, int):
                    pr.value = int(val)
                else:
                    log('  level piece %s: %s is a %s (not set)' % (e['actor'], path, pr.type)); continue
                log('  %s.%s: %s -> %s' % (e['actor'], path, old, pr.value))
            if not (e.get('removed') or e.get('loc') or e.get('rot') or e.get('scale')):
                n += 1
                continue
            key = '%s.PersistentLevel.%s.%s' % (level, e['actor'], info['root'])
            if key not in paths:
                log('  level piece %s: root component not found' % e['actor']); continue
            body = paths[key]['body']
            if e.get('removed'):
                _set_native(body, 'RelativeLocation', [info['loc'][0], info['loc'][1], FAR], tpl_loc)
            else:
                if e.get('loc'):
                    _set_native(body, 'RelativeLocation', e['loc'], tpl_loc)
                if e.get('rot'):
                    _set_native(body, 'RelativeRotation', e['rot'], tpl_rot)
                if e.get('scale'):
                    _set_native(body, 'RelativeScale3D', e['scale'], tpl_sc)
            n += 1
        out = stage / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        pkg.save(out)
        log('  %s: %d map pieces changed' % (level, len(lst)))
    return {'pieces': n}


# ------------------------------------------------------------------------------------------------ lighting (EnvParamScene assets)
def look_assets(map_id):
    """the day / night lighting assets the map's environment controller uses"""
    base = map_id.rstrip('/').split('/')[-1]
    d = json.load(open(config.MAPS_ROOT / map_id / (base + '_P.umap.json')))
    out = {}
    for e in d['exports']:
        if 'EnvController' in e['class'] and (e.get('outer') or '').endswith('PersistentLevel'):
            pr = e.get('properties') or {}
            for k, label in (('EnvParamSceneDay', 'Day'), ('EnvParamSceneNight', 'Night')):
                o = (pr.get(k) or {}).get('object')
                if o:
                    out[label] = o.split('.')[0].replace('/Game/', '')
    return out


def look_settings(map_id):
    """[{label: 'Day · Lighting', asset, export, cls, shared, rows}] for every lighting section of the map's day and night scenes"""
    from . import enemydata as ED, gamedata as GD
    res = []
    for label, asset in look_assets(map_id).items():
        scene = GD._exports(asset)
        top = scene.get(asset.split('/')[-1]) or next(iter(scene.values()))
        for sec, ref in (top.get('properties') or {}).items():
            o = (ref or {}).get('object') if isinstance(ref, dict) else None
            if not o or not o.startswith('/Game/'):
                continue
            a = o.split('.')[0].replace('/Game/', '')
            try:
                ex = GD._exports(a)
            except FileNotFoundError:
                continue
            e = ex.get(a.split('/')[-1]) or next(iter(ex.values()))
            cls = e['class'].split('.')[-1]
            rows = []
            ED._walk(cls, e.get('properties') or {}, [], [], '', 1, rows, {})
            if rows:
                res.append({'label': '%s · %s' % (label, sec.replace('EnvParam', '')), 'asset': a, 'export': e['name'], 'cls': cls,
                            'shared': 'Common' in a, 'rows': rows})
    return res
