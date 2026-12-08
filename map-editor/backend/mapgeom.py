"""Geometry of the game's own maps for the viewer: reads the sublevel umap json files (assets_json), finds mesh components
(visual SM_ / collision COL_), composes their transforms along the AttachParent chain and returns [{mesh, kind, m(16 floats, UE space)}]."""
import json, math
from functools import lru_cache
import numpy as np
from . import config

ASSETS = config.ASSETS_JSON / 'Carrot4/Content/Carrot4'
VIS_CLASSES = ('CarrotStaticMeshComponent', 'StaticMeshComponent', 'InstancedStaticMeshComponent', 'CarrotSkeletalMeshComponent', 'SkeletalMeshComponent')   # skeletal: gate pillars, bags, plugs ... (bind pose)
COL_CLASSES = ('StaticCollisionComponent',)
MAX_UMAP_MB = 120
_REL = ('RelativeLocation', 'RelativeRotation', 'RelativeScale3D')


def _mat(loc, rot, sc):
    p, y, r = [math.radians(v) for v in rot]
    cy, sy, cp, sp, cr, sr = math.cos(y), math.sin(y), math.cos(p), math.sin(p), math.cos(r), math.sin(r)
    Rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]]); Ry = np.array([[cp, 0, -sp], [0, 1, 0], [sp, 0, cp]]); Rx = np.array([[1, 0, 0], [0, cr, sr], [0, -sr, cr]])   # Unreal's roll: Y -> (0, cos r, -sin r) (FRotationMatrix; was mirrored before 2026-10-21 S30)
    M = np.eye(4); M[:3, :3] = Rz @ Ry @ Rx @ np.diag(sc); M[:3, 3] = loc
    return M


def _local(props):
    l = props.get('RelativeLocation') or {}; r = props.get('RelativeRotation') or {}; s = props.get('RelativeScale3D') or {}
    return _mat([l.get('X', 0), l.get('Y', 0), l.get('Z', 0)], [r.get('Pitch', 0), r.get('Yaw', 0), r.get('Roll', 0)], [s.get('X', 1), s.get('Y', 1), s.get('Z', 1)])


@lru_cache(maxsize=2048)
def _bp(pkg):
    f = ASSETS / (pkg[len('/Game/Carrot4/'):] + '.uasset.json') if pkg.startswith('/Game/Carrot4/') else None
    if not f or not f.exists():
        return {}
    d = json.load(open(f))
    return {e['name']: e for e in d['exports']}


@lru_cache(maxsize=8192)
def _template_props(tpl):
    """the blueprint default properties of a component template '/Game/.../BP.BP_C.COMP_GEN_VARIABLE', following the template chain into the
    parent blueprints (a child blueprint stores only what it changes: the dirt wall's end pieces / base piece are set in GVarGateBaseNoPillar)"""
    chain, t = [], tpl
    for _ in range(8):
        if not t or not t.startswith('/Game/'):
            break
        parts = t.split('.')
        if len(parts) < 3:
            break
        ex = _bp(parts[0]).get(parts[2])
        if not ex:
            break
        chain.append(ex.get('properties') or {})
        t = ex.get('template')
    out = {}
    for pr in reversed(chain):                                   # parent first, the child overrides
        out.update(pr)
    return json.dumps({k: out[k] for k in ('StaticMesh', 'SkeletalMesh', 'bHiddenInGame', 'bVisible') + _REL if k in out})


def _template_mesh(tpl):
    """StaticMesh / SkeletalMesh package path of a component template (own blueprint or a parent one)"""
    pr = json.loads(_template_props(tpl)) if tpl else {}
    sm = pr.get('StaticMesh') or pr.get('SkeletalMesh')
    return sm.get('object') if isinstance(sm, dict) else None


def _template_rel(tpl):
    """the blueprint default RelativeLocation / Rotation / Scale of a component template (a level only stores values that differ from it)"""
    pr = json.loads(_template_props(tpl)) if tpl and tpl.startswith('/Game/') else {}
    return tuple((k, json.dumps(pr[k])) for k in _REL if k in pr)


def umap_geometry(path):
    if path.stat().st_size > MAX_UMAP_MB * 1048576:
        return []
    d = json.load(open(path))
    ex = d['exports']
    byname = {}
    for e in ex:
        byname[((e.get('outer') or '') + '.' + e['name']) if e.get('outer') else e['name']] = e
    cache = {}

    def world(e):
        key = id(e)
        if key in cache:
            return cache[key]
        props = e.get('properties') or {}
        rel = {k: json.loads(v) for k, v in _template_rel(e.get('template'))}
        rel.update({k: props[k] for k in _REL if k in props})
        M = _local(rel) if rel or e['class'].split('.')[-1] in ('SceneComponent',) else np.eye(4)
        ap = props.get('AttachParent')
        if isinstance(ap, dict) and ap.get('object') in byname and byname[ap['object']] is not e:
            cache[key] = np.eye(4)
            M = world(byname[ap['object']]) @ M
        cache[key] = M
        return M
    # enemies are drawn by the editor itself (their own posed model, selectable); the level's copy of their meshes (the Carcass = the dead body,
    # the shadow mesh ...) would stand as an unselectable second body in the same spot (user 2026-10-20)
    top = {e['name']: e['class'] for e in ex if (e.get('outer') or '').endswith('.PersistentLevel') and '/Placeables/' in e['class']}
    teki = {n for n, c in top.items() if '/Placeables/Teki/' in c}
    # pieces the game spawns as separate child actors (bridge / wall pieces, columns ...) belong to their parent object
    parent = {}
    for e in ex:
        ca = (e.get('properties') or {}).get('ChildActor')
        o = (e.get('outer') or '').split('.')
        if isinstance(ca, dict) and len(o) >= 3 and o[1] == 'PersistentLevel' and o[2] in top:
            c = (ca.get('object') or '').split('.')
            if len(c) >= 3 and c[1] == 'PersistentLevel':
                parent[c[2]] = o[2]
    for _ in range(3):                                   # children of children
        parent = {c: parent.get(p, p) for c, p in parent.items()}
    roots = {}

    def root_of(actor):
        if actor not in roots:
            a = byname.get(path.name.split('.')[0] + '.PersistentLevel.' + actor) or next((x for x in ex if x['name'] == actor and (x.get('outer') or '').endswith('.PersistentLevel')), None)
            rc = ((a or {}).get('properties') or {}).get('RootComponent')
            r = byname.get(rc.get('object')) if isinstance(rc, dict) else None
            roots[actor] = world(r) if r is not None else None
        return roots[actor]
    out = []
    for e in ex:
        cls = e['class'].split('.')[-1]
        kind = 'visual' if cls in VIS_CLASSES else 'collision' if cls in COL_CLASSES else None
        if not kind:
            continue
        props = e.get('properties') or {}
        if 'Shadow' in e['name'] or props.get('MasterPoseComponent'):     # blob-shadow / follower copies of a skeletal mesh
            continue
        tp = json.loads(_template_props(e.get('template'))) if e.get('template') else {}
        hid = props.get('bHiddenInGame', tp.get('bHiddenInGame', False)); vis = props.get('bVisible', tp.get('bVisible', True))
        if kind == 'visual' and (hid is True or vis is False):      # editor-only / hidden in the game
            continue
        sm = props.get('StaticMesh') or props.get('SkeletalMesh')
        mesh = sm.get('object') if isinstance(sm, dict) else None
        mesh = mesh or _template_mesh(e.get('template'))
        if not mesh or not mesh.startswith('/Game/'):
            continue
        o = e.get('outer') or ''                         # the top-level actor this piece belongs to (Level.PersistentLevel.<Actor>[.comp...])
        parts = o.split('.')
        actor = parts[2] if len(parts) >= 3 and parts[1] == 'PersistentLevel' else None
        if actor in teki:
            continue
        owner = parent.get(actor, actor)
        out.append({'mesh': mesh.split('.')[0], 'kind': kind, 'm': [round(float(v), 4) for v in world(e).ravel()], 'actor': owner})
        if e['name'].startswith('NODE_Add'):
            out[-1]['cs'] = 1                             # added by the blueprint's construction script (gate segments: their number is a setting)
        if owner in top:                                  # a placeable object: the editor draws it from these pieces (relative to its root) and leaves them out of the map
            out[-1]['cls'] = top[owner]
            R = root_of(owner)
            if R is not None:
                out[-1]['root'] = [round(float(v), 4) for v in R.ravel()]
    return out


def sublevel_in_mode(level, map_id, mode):
    """does this sublevel belong to the project's version of the map? (Day / Night / Olimar's Shipwreck Tale … must not show each other's scenery)"""
    if not mode:
        return True
    base = map_id.rstrip('/').split('/')[-1]
    s = level[len(base) + 1:] if level.startswith(base + '_') else level
    hero, night, day = s.startswith('Hero_'), s.endswith('_Night'), s.endswith('_Day')
    demo = s.split('_')[0] == 'Demo' or s.startswith('Hero_Demo')            # cutscene sublevels: only in the "Cutscene objects" project
    shared = s in ('Background', 'GameArea', 'Foliage', 'Plants', 'Effects', 'Player', 'Sound', 'SoundOption')
    if mode == 'demo':
        return demo or shared
    if demo:
        return False
    if mode == 'day':
        return not hero and not night
    if mode == 'night':
        return not hero and not day
    if mode == 'hero':
        return hero or s in ('Background', 'GameArea', 'Foliage', 'Plants', 'Effects', 'Player', 'Sound', 'SoundOption')
    if mode == 'main':
        return not hero
    return True


def map_geometry(map_id, mode=None):
    sub = config.MAPS_ROOT / map_id / 'Sublevels'
    res = []
    for f in sorted(sub.glob('*.umap.json')):
        if not sublevel_in_mode(f.name.replace('.umap.json', ''), map_id, mode):
            continue
        try:
            for g in umap_geometry(f):
                g['level'] = f.name.replace('.umap.json', '')
                res.append(g)
        except Exception as ex:
            res.append({'error': f.name + ': ' + str(ex)})
    try:
        _tag_placed(map_id, res)
    except Exception as ex:
        print('[mapgeom] placement copies of %s not tagged: %s' % (map_id, ex))
    return res


_placed_cache = {}


def _game_placements(map_id):
    """(class, x, y, z) of every entry in the game's own placement files of the map"""
    if map_id not in _placed_cache:
        from . import placements as PL
        d = config.LEGACY / 'Carrot4/Content/Carrot4/Maps' / map_id / 'ActorPlacementInfo'
        out = []
        for f in sorted(d.glob('AP_*.uasset')):
            try:
                items = PL._gen_list_prop(PL._load(f)).value.items
            except Exception:
                continue
            for it in items:
                try:
                    cls = str(PL._prop(it, 'SoftRefActorClass').value.asset)
                    t = PL._prop(PL._prop(it, 'Transform').value, 'Translation').value.values
                    out.append((cls, float(t[0]), float(t[1]), float(t[2])))
                except Exception:
                    continue
        _placed_cache[map_id] = out
    return _placed_cache[map_id]


def _tag_placed(map_id, pieces):
    """a level actor that is the level's copy of a placement entry (same class, same spot) gets 'placed': True. The game makes these objects
    from the placement files; on an edited map the editor hides such a copy when no object of the project takes it (user 2026-11-12: a
    Dandori Desktop cave changed both dirt walls to the pillar type, the level's no-pillar walls stayed on screen as unclickable twins)"""
    ents = [p for p in pieces if p.get('cls') and p.get('root')]
    if not ents:
        return
    by = {}
    for cls, x, y, z in _game_placements(map_id):
        by.setdefault(cls.split('.')[-1], []).append((x, y, z))
    for p in ents:
        r = p['root']
        if any(abs(x - r[3]) < 50 and abs(y - r[7]) < 50 and abs(z - r[11]) < 50 for x, y, z in by.get(p['cls'].split('.')[-1], ())):
            p['placed'] = True


# ---------------------------------------------------------------- cave module kit (CMA_* blueprint actors)
MODULE_ROOT = ASSETS / 'Terrain/Cave/Type'


def list_modules(q='', theme='', all=False):
    """the cave kit's blueprint actors. all=True (Cave tiles, 2026-11-17): also the ones in sub-folders (Garden's whole floors, the team-coloured
    battle pieces, plants) and the pieces made for one cave floor (_CaveNNN_)"""
    res = []
    q = q.lower()
    for f in sorted(MODULE_ROOT.glob('*/BlueprintActor/**/CMA_*.uasset.json' if all else '*/BlueprintActor/CMA_*.uasset.json')):
        name = f.name[:-len('.uasset.json')]
        if not all and ('_Cave0' in name or '_Cave1' in name):
            continue
        rel = f.relative_to(MODULE_ROOT)
        th = rel.parts[0]
        if theme and th != theme or (q and q not in name.lower()):
            continue
        parts = name.split('_')
        res.append({'pkg': '/Game/Carrot4/Terrain/Cave/Type/' + '/'.join(rel.parts[:-1]) + '/' + name, 'name': name, 'theme': th, 'kind': parts[2] if len(parts) > 2 else '', 'size': parts[3] if len(parts) > 3 else ''})
    return res


def module_themes():
    return sorted({p.parent.name for p in MODULE_ROOT.glob('*/BlueprintActor')})


def module_parts(pkg):
    ex = _bp(pkg)
    parts, conns = [], []
    for e in ex.values():
        cls = e['class'].split('.')[-1]
        props = e.get('properties') or {}
        if cls in VIS_CLASSES or cls in COL_CLASSES:
            sm = props.get('StaticMesh')
            if isinstance(sm, dict) and sm.get('object'):
                parts.append({'mesh': sm['object'].split('.')[0], 'kind': 'visual' if cls in VIS_CLASSES else 'collision', 'm': [round(float(v), 4) for v in _local(props).ravel()], 'name': e['name']})
        elif cls == 'ChildActorComponent' and 'CaveConnect' in json.dumps(props.get('ChildActorClass')):
            M = _local(props)
            conns.append({'loc': [float(M[0, 3]), float(M[1, 3]), float(M[2, 3])], 'yaw': math.degrees(math.atan2(M[1, 0], M[0, 0]))})
    return {'pkg': pkg, 'parts': parts, 'connectors': conns}
