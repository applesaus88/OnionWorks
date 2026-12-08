"""Paths that objects bring with them (climbing walls, creaky boards, bridges, conveyors, tunnels ...): the game bakes the object's own
nav links (child BP_NavLinkProxyForObjTest actors) into the map's navigation at the object's position. A copy placed somewhere new would
have no path, a moved one would keep the path at the old place. This module learns, per object class, the link offsets relative to the
object from the game's own levels, and turns them into waypoints at build time (exporter step 2c)."""
import json, math
from functools import lru_cache
import numpy as np
from . import config, gameindex, mapgeom as MG


def _world_mats(d):
    ex = d['exports']
    byname = {((e.get('outer') or '') + '.' + e['name']) if e.get('outer') else e['name']: e for e in ex}
    cache = {}

    def world(e):
        k = id(e)
        if k in cache:
            return cache[k]
        props = e.get('properties') or {}
        M = MG._local(props)
        ap = props.get('AttachParent')
        cache[k] = np.eye(4)
        if isinstance(ap, dict) and ap.get('object') in byname and byname[ap['object']] is not e:
            M = world(byname[ap['object']]) @ M
        cache[k] = M
        return M
    return byname, world


@lru_cache(maxsize=1)
def templates():
    """{class path: [{'a': rel xyz, 'b': rel xyz, 'area': NavArea_*, 'bidir': bool}]} from the first placed instance of every class"""
    cp = config.CACHE / 'objlinks2.json'
    if cp.exists():
        return json.load(open(cp))
    out = {}
    for m in gameindex.list_maps():
        sub = config.MAPS_ROOT / m['id'] / 'Sublevels'
        for f in sorted(sub.glob('*Objects*.umap.json')):
            try:
                d = json.load(open(f))
            except Exception:
                continue
            byname, world = _world_mats(d)
            for e in d['exports']:
                if not e['class'].endswith('BP_NavLinkProxyForObjTest_C') or not (e.get('outer') or '').endswith('PersistentLevel'):
                    continue
                pr = e.get('properties') or {}
                par = (pr.get('ParentComponent') or {}).get('object', '')
                parts = par.split('.')
                if len(parts) < 3:
                    continue
                owner = byname.get(parts[0] + '.' + parts[1] + '.' + parts[2]) or byname.get('.'.join(parts[:2]) + '.' + parts[2])
                owner = owner or next((x for k, x in byname.items() if k.endswith('.PersistentLevel.' + parts[2]) and x['class'].endswith('_C')), None)
                if not owner:
                    continue
                cls = owner['class']
                oroot = (owner.get('properties') or {}).get('RootComponent', {}).get('object')
                root = (pr.get('RootComponent') or {}).get('object')
                if oroot not in byname or root not in byname:
                    continue
                Mo, Mp = world(byname[oroot]), world(byname[root])
                inv = np.linalg.inv(Mo)
                links = []
                for l in pr.get('PointLinks') or []:
                    wa = Mp @ np.array([l['Left']['X'], l['Left']['Y'], l['Left']['Z'], 1.0])
                    wb = Mp @ np.array([l['Right']['X'], l['Right']['Y'], l['Right']['Z'], 1.0])
                    ra, rb = inv @ wa, inv @ wb
                    links.append({'a': [round(float(v), 1) for v in ra[:3]], 'b': [round(float(v), 1) for v in rb[:3]],
                                  'area': ((l.get('AreaClass') or {}).get('object') or 'NavArea_Default').split('.')[-1],
                                  'bidir': 'BothWays' in str(l.get('Direction', ''))})
                if links:
                    rec = out.setdefault(cls, {'links': links, 'instances': []})
                    rec['instances'].append({'map': m['id'], 'pos': [round(float(v), 1) for v in Mo[:3, 3]], 'links': links})
    config.CACHE.mkdir(exist_ok=True)
    if out:                                          # no game data yet: never keep an empty table (2026-12-02 beta check)
        json.dump(out, open(cp, 'w'))
    return out


def _cls_key(cls):
    """placement class path '/Game/.../GWallFlexible.GWallFlexible_C' -> the level's class string"""
    return cls


def own_links(e, map_id):
    """links of THIS game object (matched by class + original position in its map), relative to it, else the class template.
    S93: all of its link proxies (a conveyor, a climbing wall have two: one per direction); before only the first one came along"""
    rec = templates().get(e['cls'])
    if not rec:
        return None
    ins = rec['instances']
    o = (e.get('props') or {}).get('_orig')
    if o:
        mine = [l for i in ins if i['map'] == map_id and math.dist(i['pos'], o['pos']) < 5 for l in i['links']]
        if mine:
            return mine
    return _common_links(e['cls']) or rec['links']


_COMMON = {}


def _common_links(cls):
    """S93: the class template = the path shape most of the game's copies have (39 of 48 fences: +-60 cm; the first copy found was an odd one
    on a slope: -120 .. +120 with a 1 m drop), every link proxy of it"""
    if cls in _COMMON:
        return _COMMON[cls]
    import collections
    g = collections.OrderedDict()
    for i in templates().get(cls, {}).get('instances', []):
        g.setdefault((i['map'], round(i['pos'][0]), round(i['pos'][1]), round(i['pos'][2])), []).extend(i['links'])
    sig = lambda L: tuple(sorted(tuple(round(v / 5) for v in l['a'] + l['b']) + (l['area'],) for l in L))
    cnt = collections.Counter(sig(L) for L in g.values())
    best = None
    if cnt:
        top = cnt.most_common(1)[0][0]
        best = next(L for L in g.values() if sig(L) == top)
        seen, out = set(), []                       # the same proxy twice (two copies on one spot): once
        for l in best:
            k = (tuple(l['a']), tuple(l['b']), l['area'])
            if k not in seen:
                seen.add(k); out.append(l)
        best = out
    _COMMON[cls] = best
    return best


# S93: paths the game builds from the object's OWN settings (checked on every game copy: the baked link end = the setting): the editor bakes them
# from the object's settings (yours when you change them, e.g. 'Pick where the Pikmin land'), not from another copy's
PARAM_LINKS = (('Circulator', None, 'Nav link right end'), ('Branch_Long', None, 'Nav link right end'), ('HandleBoard', 'Nav link left', 'Nav link right'),
               ('WaterBoxNav', None, 'Right offset'), ('GYBox', 'Fall start 1 (offset)', 'Lands at 1 (offset)'))


def param_links(project, e, map_id=None):
    """(links in the object's frame from its own settings, edited?) or (None, False) for classes whose paths do not come from settings"""
    cls = e.get('cls') or ''
    rule = next((r for r in PARAM_LINKS if r[0] in cls), None)
    string = '/GString.' in cls
    if not rule and not string:
        return None, False
    tl = own_links(e, map_id)
    if not tl:
        return None, False
    try:
        from . import params
        d = params.describe(project, e)
    except Exception:
        return None, False
    vals, edited = {}, False
    for b in d.get('blocks', []):
        for f in b.get('fields', []):
            v = f['edited'] if f.get('edited') is not None else f.get('value')
            vals.setdefault(f.get('label') or '', v)
            edited |= f.get('edited') is not None
    vec = lambda k: [float(vals[k + ' ' + x]) for x in 'XYZ'] if all((k + ' ' + x) in vals for x in 'XYZ') else None
    l0 = tl[0]
    if string:                                         # a string: the way down starts its fall height under it (every game string: a z = -Fall height)
        fh = vals.get('Fall height')
        if fh is None:
            return None, False
        return [dict(l0, a=[l0['a'][0], l0['a'][1], -float(fh)])], edited
    a = vec(rule[1]) if rule[1] else l0['a']
    b = vec(rule[2])
    if a is None or b is None:
        return None, False
    return [dict(l0, a=a, b=b)], edited


def world_links(e, map_id=None, at=None, tl=None):
    """the entity's links placed at its position / yaw / scale (or at 'at' = {pos, yaw, scale}); tl = links in its frame (default: its own / the class's)"""
    tl = tl or own_links(e, map_id)
    if not tl:
        return []
    if at:
        e = dict(e, **at)
    a = math.radians(e.get('yaw') or 0.0); c, s = math.cos(a), math.sin(a)
    sc = e.get('scale') or [1, 1, 1]
    x0, y0, z0 = e['pos']
    tf = lambda p: [round(x0 + (p[0] * sc[0]) * c - (p[1] * sc[1]) * s, 1), round(y0 + (p[0] * sc[0]) * s + (p[1] * sc[1]) * c, 1), round(z0 + p[2] * sc[2], 1)]
    return [{'a': tf(l['a']), 'b': tf(l['b']), 'area': l['area'], 'bidir': l['bidir']} for l in tl]


def _rot(pitch, yaw, roll):
    """Unreal rotation matrix (columns = the object's X, Y, Z axes in the world) of an FRotator, via FRotator::Quaternion"""
    from .placements import rot_to_quat
    x, y, z, w = rot_to_quat(float(pitch or 0), float(yaw or 0), float(roll or 0))
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


OWN_FLOOR = {}           # S89: map key -> floors function of an own map (its own ground; the slot's game level is not there any more)


def use_own_floor(key, project, proj):
    from . import zipline
    OWN_FLOOR[key] = zipline._floors_fn(project, proj)


def floor_kind_z(map_id, x, y, near_z, within=150.0, kinds=('walk',)):
    """navroute.floor_kind_z, or an own map's own ground when one is registered for this map key"""
    fn = OWN_FLOOR.get(map_id)
    if fn is None:
        from . import navroute
        return navroute.floor_kind_z(map_id, x, y, near_z, within, kinds)
    got = [z for z, k in fn(x, y) if k in kinds]
    best = min(got, key=lambda z: abs(z - near_z), default=None)
    return best if best is not None and abs(best - near_z) <= within else None


def bridge_sections(e, map_id=None):
    n = (e.get('props') or {}).get('_bridgeN')
    if n:
        return int(n)
    tl = own_links(e, map_id) or []
    return max(2, round((tl[0]['b'][1] - 160) / 40)) if tl else 8


def bridge_path(e, map_id=None):
    """a clay bridge's Pikmin path (user 2026-10-22: "when the new bridge is built it doesn't get set as walkable path"): every game bridge has ONE
    closed link (NavArea_Off, one way, opened when it is built) baked into its map, from its 'Path start' to its 'Path end' - in the bridge's own
    (turned + tilted) frame (0, -175, 0) and (0, 40 x sections + 160, 0); on its steep one (Cave024 F03, 15 deg) the game set the ends onto the
    floor. Here: the same two points, each put onto the Pikmin floor right there when there is floor (within 1.2 m up / down).
    Returns (world a, world b, local a, local b)."""
    p0 = np.array([float(v) for v in e['pos']])
    t = e.get('tilt') or [0.0, 0.0]
    R = _rot(t[0], e.get('yaw') or 0.0, t[1])
    n = bridge_sections(e, map_id)
    pts = []
    # (user 2026-10-22: "they can walk over it in my squad, but they can't choose the bridge when they walk themselves") the ends keep the game's exact
    # spots ALONG the bridge (X 0, Y -175 / 40 n + 160, like every game bridge) and only move up / down in the bridge's own frame onto the floor - snapping
    # straight down in the world shifted them along a tilted bridge (up to 9 cm), so the game may not find the link it opens when the bridge is built
    up = R @ np.array([0.0, 0.0, 1.0])
    for loc in ((0.0, -175.0, 0.0), (0.0, 40.0 * n + 160.0, 0.0)):
        w = p0 + R @ np.array(loc)
        if map_id and abs(up[2]) > 0.2:
            try:
                f = floor_kind_z(map_id, float(w[0]), float(w[1]), float(w[2]), 120.0, ('walk', 'closed', 'object'))
                if f is not None:
                    w = w + up * ((f - w[2]) / up[2])
            except Exception:
                pass
        pts.append(w)
    la, lb = (R.T @ (pts[0] - p0)), (R.T @ (pts[1] - p0))
    r = lambda v: [round(float(x), 1) for x in v]
    return r(pts[0]), r(pts[1]), r(la), r(lb)


def bridge_changed(e, map_id=None):
    """a clay bridge that is new, moved, turned, tilted or made longer / shorter (its baked path does not fit any more)"""
    pr = e.get('props') or {}
    o = pr.get('_orig')
    if not pr.get('_source') or not o:
        return True
    if any(abs(float(a) - float(b)) > 0.5 for a, b in zip(list(e['pos']) + [e.get('yaw') or 0], list(o['pos']) + [o.get('yaw') or 0])):
        return True
    if any(abs(float(a) - float(b)) > 0.01 for a, b in zip(e.get('tilt') or [0, 0], o.get('tilt') or (e.get('tilt') or [0, 0]))):
        return True
    if pr.get('_bridgeN'):                               # made longer / shorter than its own baked path (game bridge: path end Y = 40 x sections + 160)
        tl = own_links(e, map_id) or []
        if tl and round((tl[0]['b'][1] - 160) / 40) != int(pr['_bridgeN']):
            return True
    return False


# ------------------------------------------------------------------------------------------------ climbing walls (S88, user 2026-10-23: "How are the
# climbable clay walls did you merge them with the things they need just like the clay bridges?"). All 13 game walls (GWallFlexible / Cave):
#  - two nav links (Upper / LowerNavLinkProxy): up (0, -80, 50) -> (0, 80, 50 + 40 n) NavArea_Branch, one way, and the same back down
#    (NavArea_DefaultLowCost in 9 walls, Branch in 2); n = NeedColumnNum ('Sections to build', 1..7)
#  - closed floor (its CarrotNavModifier: NavArea_Off) baked in front of its foot (x +-105, y -107..-10) and on the cliff top behind it
#    (x +-105, y 18..62), measured in the game's nav data around Cave032 / Cave021 / Area010 / Area001
#  - the top pad (BP_Wall_To) at (0, 20, 40 n + 37.5) in every game level; the climbing columns (SM_stg_Wall_Line, 40 cm each) from z 50;
#    the cliff face at local y +20 (the columns' and the front pad's back); the top floor 3..14 cm over the columns' top
WALL_FOOT = (105.0, -107.0, -10.0)          # half width, y from, y to (closed floor in front of the wall)
WALL_TOP = (105.0, 18.0, 62.0)              # the same on the cliff top
_wall_default = {}


def wall_default(cls):
    """the sections a new wall of this class gets from its template (GWallFlexible 3, GWallFlexibleCave 2)"""
    if cls not in _wall_default:
        n = 3
        try:
            from . import params, placements as PL, ddtlayout as D
            b = params.blocks_of_struct(PL.template_struct(cls)).get(('AI', 'Static'))
            f, _ = D.describe_named(cls.split('/')[-1].split('.')[0][1:], 'AI', 'Static', b)
            n = int(next(x['value'] for x in f if x['label'] == 'Sections to build'))
        except Exception:
            pass
        _wall_default[cls] = n
    return _wall_default[cls]


def wall_sections(e, map_id=None):
    """how many sections high the Pikmin build this wall: props._wallN (the editor's Height), else its own baked links, else the template's"""
    n = (e.get('props') or {}).get('_wallN')
    if n:
        return int(n)
    if (e.get('props') or {}).get('_source'):
        tl = own_links(e, map_id) or []
        up = [l for l in tl if l['a'][1] < 0]
        if up:
            return max(1, round((up[0]['b'][2] - 50) / 40))
    return wall_default(e['cls'])


def wall_links(e, map_id=None):
    """the wall's two links in the world (like every game wall)"""
    n = wall_sections(e, map_id)
    a = math.radians(e.get('yaw') or 0.0); c, s = math.cos(a), math.sin(a)
    x0, y0, z0 = (float(v) for v in e['pos'])
    w = lambda x, y, z: [round(x0 + x * c - y * s, 1), round(y0 + x * s + y * c, 1), round(z0 + z, 1)]
    lo, hi = w(0, -80, 50), w(0, 80, 50 + 40 * n)
    return [{'a': lo, 'b': hi, 'area': 'NavArea_Branch', 'bidir': False}, {'a': hi, 'b': lo, 'area': 'NavArea_DefaultLowCost', 'bidir': False}]


def carry_links(project, proj):
    """S90: the paths treasure carriers can use on an own map besides your waypoints: every clay bridge (once built Pikmin carry over it),
    from its path start to its path end on your own ground; climbing walls and ziplines are not for carrying"""
    out = []
    bridges = [e for e in proj.get('entities', []) if e.get('kind') == 'game' and 'BridgeFlexible' in (e.get('cls') or '')]
    if not bridges:
        return out
    key = 'own:' + project
    use_own_floor(key, project, proj)
    for e in bridges:
        try:
            a, b, _, _ = bridge_path(e, key)
            out.append({'a': a, 'b': b, 'type': 'bridge', 'name': e.get('name') or 'clay bridge', 'id': e.get('id')})
        except Exception:
            continue
    return out


def geyser_links(proj):
    """user 2026-10-28: 'Make the geyser create a path to the place where it sends you': every geyser with a picked landing spot (props.linkB,
    an offset in its own frame: connections.js setLinkEnd) is a one-way path from the geyser to that spot (the build already writes it as the
    geyser's own nav link end, S93); used by 'reachable from the start' and the walk test"""
    out = []
    for e in proj.get('entities', []):
        lb = (e.get('props') or {}).get('linkB')
        if '/GGeyser' not in (e.get('cls') or '') or not lb or len(lb) < 3:
            continue
        a = math.radians(e.get('yaw') or 0.0); c, s = math.cos(a), math.sin(a)
        p = e['pos']
        b = [p[0] + lb[0] * c - lb[1] * s, p[1] + lb[0] * s + lb[1] * c, p[2] + lb[2]]
        out.append({'a': list(p), 'b': b, 'bidir': False, 'type': 'geyser', 'name': e.get('name') or 'geyser', 'id': e.get('id')})
    return out


def reach_links(project, proj):
    """S91: everything that takes Pikmin / the Captain from one piece of ground to another on an own map, for 'reachable from the start':
    your waypoints (one way unless both ways), clay bridges (both ways), climbing walls (up and down), ziplines (from the block to the end)"""
    out = [{'a': l['a'], 'b': l['b'], 'bidir': bool(l.get('bidir')), 'type': 'waypoint'} for l in proj.get('navlinks') or [] if l.get('a') and l.get('b')]
    out += [dict(l, bidir=True) for l in carry_links(project, proj)]
    out += geyser_links(proj)
    for e in proj.get('entities', []):
        cls = e.get('cls') or ''
        try:
            if e.get('kind') == 'game' and 'WallFlexible' in cls:
                up = wall_links(e)[0]
                out.append({'a': up['a'], 'b': up['b'], 'bidir': True, 'type': 'wall', 'name': e.get('name')})
            elif '/GZipline' in cls:
                from . import params
                pts = (e.get('props') or {}).get('path') or (params.path_of(project, e) or {}).get('points')
                if pts and len(pts) >= 2:
                    out.append({'a': list(e['pos']), 'b': list(pts[-1]), 'bidir': False, 'type': 'zipline', 'name': e.get('name')})
        except Exception:
            continue
    return out


def wall_changed(e, map_id=None):
    """a wall that is new, moved, turned or made higher / lower than its baked links"""
    pr = e.get('props') or {}
    o = pr.get('_orig')
    from .placements import is_copy
    if not pr.get('_source') or not o or is_copy(e):
        return True
    if any(abs(float(a) - float(b)) > 0.5 for a, b in zip(list(e['pos']) + [e.get('yaw') or 0], list(o['pos']) + [o.get('yaw') or 0])):
        return True
    if pr.get('_wallN'):
        up = [l for l in (own_links(e, map_id) or []) if l['a'][1] < 0]
        return not up or round((up[0]['b'][2] - 50) / 40) != int(pr['_wallN'])
    return False


def wall_rects(pos, yaw, n):
    """the wall's closed floor: [(4 corners x / y, zmin, zmax)] in front of its foot and on the cliff top"""
    a = math.radians(yaw or 0.0); c, s = math.cos(a), math.sin(a)
    out = []
    for (hw, y0, y1), zc in ((WALL_FOOT, 0.0), (WALL_TOP, 40.0 * n + 37.5)):
        pts = [(pos[0] + x * c - y * s, pos[1] + x * s + y * c) for x, y in ((-hw, y0), (hw, y0), (hw, y1), (-hw, y1))]
        out.append((pts, pos[2] + zc - 50.0, pos[2] + zc + 60.0))
    return out


def project_links(proj, map_id=None):
    """(links to add, points whose old baked links must go) for new and moved objects of a project"""
    add, remove = [], []
    for e in proj.get('entities', []):
        if e.get('kind') != 'game' or not e.get('cls'):
            continue
        pr = e.get('props') or {}
        o = pr.get('_orig')
        from .placements import is_copy
        own = bool(pr.get('_source')) and not is_copy(e)         # the game object itself (a copy carries the original's _source / _orig: its old place is not ours)
        if 'WallFlexible' in e['cls']:                    # climbing walls: up + down links as high as their sections (wall_links)
            if not wall_changed(e, map_id):
                continue
            add += [dict(l, id=e.get('id')) for l in wall_links(e, map_id)]
            if own and o:                                  # both of its baked links (one per link proxy: the class template holds only the first)
                a_ = math.radians(o.get('yaw') or 0.0); c_, s_ = math.cos(a_), math.sin(a_)
                tf = lambda p: [round(o['pos'][0] + p[0] * c_ - p[1] * s_, 1), round(o['pos'][1] + p[0] * s_ + p[1] * c_, 1), round(o['pos'][2] + p[2], 1)]
                for i in templates().get(e['cls'], {}).get('instances', []):
                    if i['map'] == map_id and math.dist(i['pos'], o['pos']) < 5:
                        remove += [(tf(l['a']), tf(l['b'])) for l in i['links']]
            continue
        if 'BridgeFlexible' in e['cls']:                  # clay bridges: their own path, from their length and tilt (bridge_path)
            if not bridge_changed(e, map_id):
                continue
            a, b, _, _ = bridge_path(e, map_id)
            add.append({'a': a, 'b': b, 'area': 'NavArea_Off', 'bidir': False, 'rad': 30.0, 'id': e.get('id')})       # like every game bridge: two links, one from its link proxy
            add.append({'a': a, 'b': b, 'area': 'NavArea_Off', 'bidir': False, 'rad': 15.0, 'id': e.get('id')})       # (snap radius 30) and one from NavLinkForAdjust (15)
            if own and o:
                remove += [(l['a'], l['b']) for l in world_links(e, map_id, at={'pos': o['pos'], 'yaw': o.get('yaw'), 'scale': o.get('scale')})]
            continue
        moved = not own or (o and any(abs(float(a) - float(b)) > 0.5 for a, b in zip(list(e['pos']) + [e.get('yaw') or 0], list(o['pos']) + [o.get('yaw') or 0])))
        ptl, pedit = param_links(proj.get('name') or '', e, map_id) if (moved or (e.get('props') or {}).get('blobEdits')) else (None, False)
        if pr.get('linkB') and own_links(e, map_id):        # S93: a landing you picked (geysers: every game geyser's is placed by hand, no setting holds it)
            ptl, pedit = [dict(own_links(e, map_id)[0], b=[float(v) for v in pr['linkB']])], True
        if not moved and not pedit:
            continue
        wl = world_links(e, map_id, tl=ptl)
        if not wl:
            continue
        if '/GFence' in e['cls'] and map_id:                 # S93: a fence's way over it ends on the ground both sides (173 of 206 game fence path ends
            for l in wl:                                     # within 15 cm of the floor; a new one on a slope kept the fence's own height)
                for k in ('a', 'b'):
                    f = floor_kind_z(map_id, l[k][0], l[k][1], l[k][2], 120.0, ('walk', 'closed', 'object'))
                    if f is not None:
                        l[k] = [l[k][0], l[k][1], round(f, 1)]
        add += [dict(l, id=e.get('id')) for l in wl]             # id: whose path it is (the editor draws it with a dotted line to its object)
        if own and o:
            old = world_links(e, map_id, at={'pos': o['pos'], 'yaw': o.get('yaw'), 'scale': o.get('scale')})
            remove += [(l['a'], l['b']) for l in old]
    return add, remove


def bridge_deck(e, map_id=None, width=60.0, lift=28.0):
    """the walkable floor along a clay bridge's deck that the game bakes into its map (every game bridge: area NavArea_ObstacleOff along the
    deck, 21 - 32 cm above the bridge's own height, opened by the bridge when it is built; user 2026-10-22 "my bridges don't have the closed
    floor"): a flat quad in the bridge's turned + tilted frame from 90 cm behind it to 80 cm past the last section, plus two short open links
    from the ground at its path start / end onto the deck. Returns ({'pts', 'area'}, [links])."""
    p0 = np.array([float(v) for v in e['pos']])
    t = e.get('tilt') or [0.0, 0.0]
    R = _rot(t[0], e.get('yaw') or 0.0, t[1])
    n = bridge_sections(e, map_id)
    y0, y1 = -90.0, 40.0 * n + 80.0
    w = lambda x, y, z: [round(float(v), 2) for v in (p0 + R @ np.array([x, y, z]))]
    quad = {'pts': [w(-width, y0, lift), w(width, y0, lift), w(width, y1, lift), w(-width, y1, lift)], 'area': 'NavArea_ObstacleOff'}
    a, b, _, _ = bridge_path(e, map_id)
    links = [{'a': a, 'b': w(0, -40.0, lift), 'area': 'NavArea_Default', 'bidir': True, 'rad': 30.0},
             {'a': w(0, 40.0 * n + 40.0, lift), 'b': b, 'area': 'NavArea_Default', 'bidir': True, 'rad': 30.0}]
    return quad, links


def project_decks(proj, map_id=None):
    """deck floors + their links for every new / moved / resized / tilted clay bridge"""
    quads, links = [], []
    for e in proj.get('entities', []):
        if e.get('kind') == 'game' and 'BridgeFlexible' in (e.get('cls') or '') and bridge_changed(e, map_id):
            q, l = bridge_deck(e, map_id)
            quads.append(q); links += l
    return quads, links


_OWN_FLOOR_SKIP = ('BridgeFlexible', 'WallFlexible', '/GString')      # their boxes move with their length in the game: bridges get their own deck floor


def _foot_rects(pos, yaw, scale, fp):
    """the object's nav boxes in the world: [(4 corners x / y, zmin, zmax)]"""
    out = []
    a = math.radians(yaw or 0.0)
    ca, sa = math.cos(a), math.sin(a)
    sc = scale or [1, 1, 1]
    for b in fp['boxes']:
        c = [b['center'][0] * sc[0], b['center'][1] * sc[1], b['center'][2] * sc[2]]
        ex = [b['extent'][0] * abs(sc[0]), b['extent'][1] * abs(sc[1]), b['extent'][2] * abs(sc[2])]
        bb = math.radians(b.get('yaw') or 0.0)
        pts = []
        for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            lx = c[0] + (dx * ex[0]) * math.cos(bb) - (dy * ex[1]) * math.sin(bb)
            ly = c[1] + (dx * ex[0]) * math.sin(bb) + (dy * ex[1]) * math.cos(bb)
            pts.append((pos[0] + lx * ca - ly * sa, pos[1] + lx * sa + ly * ca))
        out.append((pts, pos[2] + c[2] - ex[2], pos[2] + c[2] + ex[2]))
    return out


def gate_length(e, project=''):
    """a gate's length in 25 cm units (AddWallNum): your 'wallNum', else the one in its own settings (byte 63 of ActorParameter / Static)"""
    n = (e.get('props') or {}).get('wallNum')
    if n:
        return int(n)
    try:
        import struct
        from . import placements as PL, params
        pr = e.get('props') or {}
        s = PL.source_struct(pr['_source'], project) if pr.get('_source') else PL.template_struct(e['cls'])
        raw = params.blocks_of_struct(s).get(('ActorParameter', 'Static'))
        if raw and len(raw) == 71:
            return struct.unpack_from('<i', raw, 63)[0]
    except Exception:
        pass
    return None


def gate_footprint(fp, cls, n):
    """S93: a gate's closed floor as long as the gate (every game gate: Nav_Box half length 12.5 n + 50, centre 12.5 n + 32.5 (soft / bomb) or
    + 25 (electric / ice)); the blueprint's own box fits no game gate. Doors (GTriggerDoor, AddWallNum 1 .. 12 in the game) follow the soft rule"""
    if not fp or not n:
        return fp
    c0 = 25.0 if any(k in cls for k in ('Denki', 'Ice')) else 32.5
    boxes = [dict(b, center=[12.5 * n + c0] + list(b['center'][1:]), extent=[12.5 * n + 50.0] + list(b['extent'][1:])) if b.get('name') == 'Nav_Box' else b for b in fp['boxes']]
    return dict(fp, boxes=boxes)


def project_stamps(proj, map_id=None, deleted=True):
    """the special floor objects bring with them (assembly.nav_footprint), for the build: new / moved / turned / resized objects get it at their
    place, a moved or deleted game object's old place goes back to normal floor. [{'rects': [...], 'area': class, 'only': class or None}]"""
    from . import assembly
    out = []
    present = set()
    for e in proj.get('entities', []):
        cls = e.get('cls') or ''
        pr = e.get('props') or {}
        src, o = pr.get('_source'), pr.get('_orig')
        from .placements import is_copy
        if src and is_copy(e):
            src, o = None, None                                       # a copy: a new object (its original stays where it is)
        if src:
            present.add((src.get('file'), int(src.get('index', -1))))
        if e.get('kind') == 'game' and 'WallFlexible' in cls:          # S88: a climbing wall's closed floor (foot + cliff top), as high as its sections
            if wall_changed(e, map_id):
                if src and o:
                    ou = [l for l in (own_links(e, map_id) or []) if l['a'][1] < 0]
                    on = max(1, round((ou[0]['b'][2] - 50) / 40)) if ou else wall_sections(e, map_id)
                    out.append({'rects': wall_rects(o['pos'], o.get('yaw'), on), 'area': 'NavArea_Default', 'only': 'NavArea_Off', 'id': e['id'], 'old': True})
                out.append({'rects': wall_rects(e['pos'], e.get('yaw'), wall_sections(e, map_id)), 'area': 'NavArea_Off', 'only': None, 'id': e['id']})
            continue
        if e.get('kind') != 'game' or not cls or any(k in cls for k in _OWN_FLOOR_SKIP):
            continue
        fp = assembly.nav_footprint(cls)
        if not fp:
            continue
        moved = not src or not o or any(abs(float(a) - float(b)) > 0.5 for a, b in zip(list(e['pos']) + [e.get('yaw') or 0], list(o['pos']) + [o.get('yaw') or 0])) \
            or any(abs(float(a) - float(b)) > 0.01 for a, b in zip(e.get('scale') or [1, 1, 1], o.get('scale') or [1, 1, 1]))
        fp_old = fp
        if 'VarGate' in cls or 'TriggerDoor' in cls:                  # S93: as long as the gate / door (also when only its length changed)
            n_now = gate_length(e, proj.get('name') or '')
            n_was = gate_length(dict(e, props={k: v for k, v in (e.get('props') or {}).items() if k != 'wallNum'}), proj.get('name') or '') if src else None
            fp, fp_old = gate_footprint(fp, cls, n_now), gate_footprint(fp, cls, n_was or n_now)
            moved = moved or (src and n_was and n_now != n_was)
        if not moved:
            continue
        if src and o:
            out.append({'rects': _foot_rects(o['pos'], o.get('yaw'), o.get('scale'), fp_old), 'area': 'NavArea_Default', 'only': fp['area'], 'id': e['id'], 'old': True})
        out.append({'rects': _foot_rects(e['pos'], e.get('yaw'), e.get('scale'), fp), 'area': fp['area'], 'only': None, 'id': e['id']})
    slot = proj.get('slot') or {}
    if deleted and slot.get('edit') and map_id:                       # game objects deleted in the editor: their floor goes back to normal
        import json as _json
        base = map_id.rstrip('/').split('/')[-1]
        for f in slot.get('files') or []:
            name = 'AP_%s_P_%s' % (base, f)
            path = config.MAPS_ROOT / map_id / 'ActorPlacementInfo' / (name + '.uasset.json')
            try:
                d = _json.load(open(path))
            except Exception:
                continue
            k = 0
            for ex in d.get('exports', []):
                for g in (ex.get('properties') or {}).get('ActorGeneratorList') or []:
                    idx = k; k += 1
                    if (name, idx) in present:
                        continue
                    cls = (g.get('SoftRefActorClass') or {}).get('soft') or ''
                    if any(x in cls for x in _OWN_FLOOR_SKIP):
                        continue
                    fp = assembly.nav_footprint(cls)
                    if not fp:
                        continue
                    if 'VarGate' in cls or 'TriggerDoor' in cls:      # its old floor as long as it was
                        try:
                            import struct as _st
                            raw = bytes(int(x) & 0xFF for x in g['ActorSerializeParameter']['ActorParameter']['Static'])
                            fp = gate_footprint(fp, cls, _st.unpack_from('<i', raw, 63)[0] if len(raw) == 71 else None)
                        except Exception:
                            pass
                    tr = g.get('Transform') or g.get('InitTransform') or {}
                    t = tr.get('Translation') or {}
                    r = tr.get('Rotation') or {}
                    s3 = tr.get('Scale3D') or {}
                    qx, qy, qz, qw = (r.get(c, 0.0) for c in 'XYZW')
                    yaw = math.degrees(math.atan2(2 * (qw * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz))) if r else 0.0
                    out.append({'rects': _foot_rects([t.get('X', 0.0), t.get('Y', 0.0), t.get('Z', 0.0)], yaw, [s3.get('X', 1.0), s3.get('Y', 1.0), s3.get('Z', 1.0)], fp),
                                'area': 'NavArea_Default', 'only': fp['area'], 'old': True})
    return out + piece_stamps(proj, map_id)


def piece_stamps(proj, map_id=None):
    """solid map pieces moved / turned / resized / removed in the Map pieces mode (levelEdits with 'box' = the piece's box in the world as the game
    placed it, 8 corners): the floor where it now stands is closed (NavArea_Off, like a pot), and the top of it where it stood is closed (Pikmin would
    walk on air there). The floor under its old spot is not baked (a hole in the game's navigation), so Pikmin walk around that spot."""
    from .mapgeom import _mat
    out = []
    for ed in proj.get('levelEdits') or []:
        b = ed.get('box')
        if not ed.get('solid') or not b or not ed.get('orig'):
            continue
        o = ed['orig']
        M0 = _mat(o['loc'], o['rot'], o['scale'])
        lo, hi = b['min'], b['max']
        corners = [np.array([x, y, z, 1.0]) for z in (lo[2], hi[2]) for x, y in ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1]))]
        old_rect = [(c[0], c[1]) for c in corners[:4]]
        changed = ed.get('removed') or any(ed.get(k) and any(abs(float(a) - float(c)) > 0.01 for a, c in zip(ed[k], o[k])) for k in ('loc', 'rot', 'scale'))
        if not changed:
            continue
        pid = 'piece:' + ed.get('actor', '')
        if hi[2] - lo[2] > 30:                                           # its old top: nothing to stand on any more
            out.append({'rects': [(old_rect, lo[2] + 25, hi[2] + 40)], 'area': 'NavArea_Off', 'only': None, 'id': pid})
        if ed.get('removed'):
            continue
        D = _mat(ed.get('loc') or o['loc'], ed.get('rot') or o['rot'], ed.get('scale') or o['scale']) @ np.linalg.inv(M0)
        w = [D @ c for c in corners]
        zs = [c[2] for c in w]
        out.append({'rects': [([(c[0], c[1]) for c in w[:4]], min(zs) - 30, max(zs) + 40)], 'area': 'NavArea_Off', 'only': None, 'id': pid})
    return out
