"""What each object type really looks like: all its parts (static + skeletal meshes, child-actor pieces such as gate pillars and bridge pieces),
relative to the object's root, taken from one placed copy in the game's own maps (user 2026-10-20: "make the walls and gates their correct
shape and length like in the game ... same for the bridges and climbing or the hazards, 90% of all objects except the treasures").
On a game map the editor uses each object's OWN placed copy (exact length / pieces); this index is for new placements and own islands.
Built once (all maps, ~1 min) and cached in cache/assemblies.json."""
import json, math, re
import threading

import numpy as np

from . import config, mapgeom

CACHE = config.CACHE / 'assemblies.json'
VERSION = 3
_idx = None
_lock = threading.Lock()
SKIP = ('/Placeables/Teki/', '/Otakara/', '/Treasure')     # enemies (posed models) and treasures keep their own model


def _scan():
    best = {}
    for sub in sorted(config.MAPS_ROOT.glob('**/Sublevels')):
        for f in sorted(sub.glob('*.umap.json')):
            try:
                pieces = mapgeom.umap_geometry(f)
            except Exception:
                continue
            by = {}
            for g in pieces:
                if g.get('root') and g.get('cls') and not any(k in g['cls'] for k in SKIP):
                    by.setdefault(g['actor'], []).append(g)
            for actor, lst in by.items():
                cls = lst[0]['cls']
                vis = [g for g in lst if g['kind'] == 'visual']
                if not vis:
                    continue
                R = np.linalg.inv(np.array(lst[0]['root']).reshape(4, 4))
                parts = [{'mesh': g['mesh'], 'kind': g['kind'], 'm': [round(float(v), 3) for v in (R @ np.array(g['m']).reshape(4, 4)).ravel()], **({'cs': 1} if g.get('cs') else {})} for g in lst]
                cur = best.get(cls)
                if cur is None or len(vis) > cur['nvis']:              # the most complete copy (all its pieces present)
                    best[cls] = {'parts': parts, 'nvis': len(vis), 'from': f.name.replace('.umap.json', '') + ':' + actor}
    return best


def index():
    global _idx
    with _lock:
        if _idx is None:
            try:
                d = json.load(open(CACHE))
                if d.get('version') == VERSION:
                    _idx = d['classes']
            except Exception:
                pass
        if _idx is None:
            _idx = _scan()
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            json.dump({'version': VERSION, 'classes': _idx}, open(CACHE, 'w'))
    return _idx


def of(cls):
    return index().get(cls)


# ---------------------------------------------------------------- paper bags: what the game builds into every bag (user 2026-10-20: "the whole bag
# thing: the blocking navmesh zone and how it moves - a player only places it and edits its settings")
def _class_chain(cls):
    """[exports by name] of the blueprint and its parents, child first ('/Game/.../GYBox.GYBox_C')"""
    out, pkg = [], cls.split('.')[0]
    for _ in range(6):
        ex = mapgeom._bp(pkg)
        if not ex:
            break
        out.append(ex)
        sup = next((e.get('super') for e in ex.values() if e['class'].endswith('GeneratedClass')), None)
        if not sup or not sup.startswith('/Game/'):
            break
        pkg = sup.split('.')[0]
    return out


def bag_zones(cls):
    """the bag's own nav parts in its frame: obstacle boxes (closed for the Pikmin until it has fallen) + the path it makes (nav link)"""
    chain = _class_chain(cls)

    def comp(name):
        pr = {}
        for ex in reversed(chain):                                # parent first, the child overrides
            e = ex.get(name + '_GEN_VARIABLE')
            if e:
                pr.update(e.get('properties') or {})
        return pr
    boxes = []
    for n in ('Nav_BoxFrom', 'Nav_BoxTo', 'NavObstacleL', 'NavObstacleR'):
        pr = comp(n)
        if 'BoxExtent' in pr:
            l = pr.get('RelativeLocation') or {}
            boxes.append({'name': n, 'center': [l.get('X', 0), l.get('Y', 0), l.get('Z', 0)], 'extent': [pr['BoxExtent'][k] for k in 'XYZ']})
    link = None
    lk = (comp('NavLinkForAdjust').get('Links') or [None])[0]
    if lk:
        link = {'left': [lk['Left'][k] for k in 'XYZ'], 'right': [lk['Right'][k] for k in 'XYZ']}
    ai = comp('PushGimmickAI').get('PushGimmickAIParameter') or {}
    return {'boxes': boxes, 'link': link, 'pushSpeed': ai.get('WorkSpeed'), 'pushDist': ai.get('GoalDist')}


_FOOT = {}


def nav_footprint(cls):
    """the floor an object type brings with it (user 2026-10-22: "objects that always have a special floor under them ... get placed with the
    object itself"): its CarrotNavModifier's area (pots NavArea_Off, raw material piles NavArea_Obstacle, bags / handle boards
    NavArea_ObstacleOff, Onion / pod spots and caves NavArea_ReservePaint ...) over its own nav boxes (Nav_Box, Nav_00, Nav_BoxFrom ...:
    centre, half size, turn and scale in the object's frame, plus the scene parent they hang on). Measured on Sun-Speckled Terrace: the
    game's baked floor under these objects has exactly that area. None for types without such a modifier."""
    if cls in _FOOT:
        return _FOOT[cls]
    chain = _class_chain(cls)
    merged = {}
    for ex in reversed(chain):                                    # parent first, the child overrides
        for n, e in ex.items():
            if n.endswith('_GEN_VARIABLE') or e['class'].endswith(('Component', 'SCS_Node')):
                d = merged.setdefault(n, {'class': e['class'], 'properties': {}})
                d['properties'].update(e.get('properties') or {})
                d['class'] = e['class']
    mod = next((d for n, d in merged.items() if d['class'].endswith(('CarrotNavModifierComponent', '.NavModifierComponent'))), None)
    area = ((mod or {}).get('properties', {}).get('AreaClass') or {}).get('object', '').split('.')[-1] if mod else ''
    res = None
    if area:
        parent = {}                                               # component -> the component it hangs on (scene tree)
        for n, d in merged.items():
            if d['class'].endswith('SCS_Node'):
                me = ((d['properties'].get('ComponentTemplate') or {}).get('object') or '').split('.')[-1]
                for ch in d['properties'].get('ChildNodes') or []:
                    cn = ((ch or {}).get('object') or '').split('.')[-1]
                    cd = merged.get(cn)
                    if cd:
                        kid = ((cd['properties'].get('ComponentTemplate') or {}).get('object') or '').split('.')[-1]
                        parent[kid] = me
        def rel(name):
            pr = (merged.get(name) or {}).get('properties', {})
            l = pr.get('RelativeLocation') or {}; r = pr.get('RelativeRotation') or {}; s = pr.get('RelativeScale3D') or {}
            return [l.get('X', 0.0), l.get('Y', 0.0), l.get('Z', 0.0)], float(r.get('Yaw', 0.0)), [s.get('X', 1.0), s.get('Y', 1.0), s.get('Z', 1.0)]
        boxes = []
        for n, d in merged.items():
            pr = d['properties']
            if not d['class'].endswith('BoxComponent') or not n.startswith('Nav') or 'BoxExtent' not in pr:
                continue
            if ((pr.get('AreaClass') or {}).get('object') or '').endswith('NavArea_Null'):
                continue
            c, yaw, sc = rel(n)
            ext = [pr['BoxExtent'][k] * sc[i] for i, k in enumerate('XYZ')]
            par = parent.get(n)
            for _ in range(4):                                    # add the scene parents' offsets (turn kept simple: yaw only)
                if not par or par not in merged:
                    break
                pc, pyaw, _ = rel(par)
                a = math.radians(pyaw)
                c = [pc[0] + c[0] * math.cos(a) - c[1] * math.sin(a), pc[1] + c[0] * math.sin(a) + c[1] * math.cos(a), pc[2] + c[2]]
                yaw += pyaw
                par = parent.get(par)
            boxes.append({'name': n.replace('_GEN_VARIABLE', ''), 'center': c, 'extent': ext, 'yaw': yaw})
        if boxes and re.search(r'/G(VarGate|GateRock|TriggerDoor)', cls):
            # a gate closes the floor along its whole length (measured on Sun-Speckled Terrace: 2.5 - 3.3 m along, 60 cm across), not just its
            # blueprint's 1 m nav box: the strip is taken from where its own wall pieces stand (Golden Reserve 2026-10-22: routes went round a gate)
            xs = [p['m'][3] for p in (of(cls) or {}).get('parts', []) if p.get('kind') == 'visual']
            if xs:
                b0 = boxes[0]
                x0, x1 = min(xs), max(xs) + 10.0
                boxes = [{'name': b0['name'], 'center': [(x0 + x1) / 2, 0.0, b0['center'][2]], 'extent': [(x1 - x0) / 2, 30.0, b0['extent'][2]], 'yaw': 0.0}]
        if boxes:
            res = {'area': area, 'boxes': boxes}
    _FOOT[cls] = res
    return res
