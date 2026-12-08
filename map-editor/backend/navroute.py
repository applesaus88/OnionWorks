"""Can the Pikmin walk from A to B? (user 2026-10-20: "how can I see and use the navmesh")
A route over the game map's baked floor (navmesh triangles from navtiles.floor) and its links (the game's, minus the ones you switched off,
plus yours). Floor pieces are neighbours when they share a corner, or when a corner lies on the other's edge (tile seams). Closed floor and
closed links are only used in a second try, to say "only after something opens". An approximation of the game's own route finder."""
import collections
import heapq
import math

import numpy as np

_G = {}
FLOOR_KIND = lambda cls: 'water' if 'Water' in cls else 'closed' if ('ObstacleOff' in cls or cls.endswith('_Off')) else 'object' if 'Obstacle' in cls else 'walk'
COST = {'walk': 1.0, 'water': 1.0, 'object': 4.0, 'closed': 1.0}


def graph(map_id):
    if map_id in _G:
        return _G[map_id]
    from . import modimport as MI
    parts, kinds = [], []
    for cls, t in MI.game_floor(map_id).items():
        a = np.array(t, dtype=np.float64).reshape(-1, 3, 3)
        parts.append(a); kinds += [FLOOR_KIND(cls)] * len(a)
    if not parts:
        _G[map_id] = None
        return None
    T = np.concatenate(parts)
    n = len(T)
    nb = [set() for _ in range(n)]
    vk = collections.defaultdict(list)
    for i, tr in enumerate(T):
        for v in tr:
            vk[tuple(np.round(v / 5).astype(int))].append(i)
    for lst in vk.values():
        for i in lst:
            nb[i].update(lst)
    C = 100.0
    grid = collections.defaultdict(list)
    for i, tr in enumerate(T):
        for k in range(3):
            a, b = tr[k], tr[(k + 1) % 3]
            lo = np.floor(np.minimum(a, b)[:2] / C).astype(int); hi = np.floor(np.maximum(a, b)[:2] / C).astype(int)
            for gx in range(lo[0], hi[0] + 1):
                for gy in range(lo[1], hi[1] + 1):
                    grid[(gx, gy)].append((i, a, b))
    for i, tr in enumerate(T):
        for v in tr:
            for (j, a, b) in grid[tuple(np.floor(v[:2] / C).astype(int))]:
                if j == i or j in nb[i]:
                    continue
                ab = b[:2] - a[:2]; L = ab @ ab
                if L < 1:
                    continue
                t = min(1.0, max(0.0, (v[:2] - a[:2]) @ ab / L)); q = a + (b - a) * t
                if math.hypot(*(v[:2] - q[:2])) < 4 and abs(v[2] - q[2]) < 40:
                    nb[i].add(j); nb[j].add(i)
    for i in range(n):
        nb[i].discard(i)
    g = {'T': T, 'cen': T.mean(axis=1), 'kind': kinds, 'nb': [sorted(s) for s in nb]}
    _G[map_id] = g
    return g


_TRIS = {}


def _tris(map_id):
    """just the floor triangles + their kinds (cached) - the height lookups need no route graph (building that holds the server up for seconds)"""
    if map_id in _TRIS:
        return _TRIS[map_id]
    if map_id in _G and _G[map_id]:
        _TRIS[map_id] = {'T': _G[map_id]['T'], 'kind': _G[map_id]['kind']}
        return _TRIS[map_id]
    from . import modimport as MI
    parts, kinds = [], []
    for cls, t in MI.game_floor(map_id).items():
        a = np.array(t, dtype=np.float64).reshape(-1, 3, 3)
        parts.append(a); kinds += [FLOOR_KIND(cls)] * len(a)
    _TRIS[map_id] = {'T': np.concatenate(parts), 'kind': kinds} if parts else None
    return _TRIS[map_id]


def floor_z(map_id, x, y, near_z, within=120.0):
    """the height of the Pikmin floor (baked navmesh) right under x, y - the floor piece closest to near_z, or None"""
    g = _tris(map_id)
    if not g:
        return None
    T = g['T']
    a, b, c = T[:, 0], T[:, 1], T[:, 2]
    v0, v1 = c[:, :2] - a[:, :2], b[:, :2] - a[:, :2]
    v2 = np.array([x, y]) - a[:, :2]
    den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
    ok = np.abs(den) > 1e-9
    den = np.where(ok, den, 1.0)
    u = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / den
    w = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / den
    inside = ok & (u >= -0.001) & (w >= -0.001) & (u + w <= 1.001)
    if not inside.any():
        return None
    z = (a[:, 2] + u * (c[:, 2] - a[:, 2]) + w * (b[:, 2] - a[:, 2]))[inside]
    i = int(np.argmin(np.abs(z - near_z)))
    return float(z[i]) if abs(z[i] - near_z) <= within else None


def floor_kind_z(map_id, x, y, near_z, within=150.0, kinds=('walk',)):
    """like floor_z, only floor pieces of these kinds (walk = open ground, not water / closed / under an object)"""
    g = _tris(map_id)
    if not g:
        return None
    T = g['T']
    if '_kmask' not in g:
        g['_kmask'] = {}
    km = g['_kmask'].get(kinds)
    if km is None:
        km = g['_kmask'][kinds] = np.array([k in kinds for k in g['kind']])
    a, b, c = T[:, 0], T[:, 1], T[:, 2]
    v0, v1 = c[:, :2] - a[:, :2], b[:, :2] - a[:, :2]
    v2 = np.array([x, y]) - a[:, :2]
    den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
    ok = (np.abs(den) > 1e-9) & km
    den = np.where(ok, den, 1.0)
    u = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / den
    w = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / den
    inside = ok & (u >= -0.001) & (w >= -0.001) & (u + w <= 1.001)
    if not inside.any():
        return None
    z = (a[:, 2] + u * (c[:, 2] - a[:, 2]) + w * (b[:, 2] - a[:, 2]))[inside]
    i = int(np.argmin(np.abs(z - near_z)))
    return float(z[i]) if abs(z[i] - near_z) <= within else None


def nearest_walk(map_id, x, y, z, reach=300.0, back=None):
    """the closest point of OPEN Pikmin floor (walk: not water, not closed, not under an object) to x, y, near height z - for a clay bridge's start
    (user 2026-10-21: "a button that snaps it correctly to a blue surface"). back = (dx, dy): prefer points behind the start (the bank it leaves from).
    Returns [x, y, floor z, distance] or None."""
    g = _tris(map_id)
    if not g:
        return None
    T = g['T']
    m = np.array([k == 'walk' for k in g['kind']])
    cen = T.mean(axis=1)
    d = np.hypot(cen[:, 0] - x, cen[:, 1] - y) + np.abs(cen[:, 2] - z) * 0.5
    d = np.where(m, d, np.inf)
    if back is not None:                                   # in front of the start (over the gap) costs more: the bank is behind it
        ahead = (cen[:, 0] - x) * back[0] + (cen[:, 1] - y) * back[1]
        d = d + np.where(ahead > 0, ahead * 2.0, 0.0)
    best = None
    for i in np.argsort(d)[:30]:
        if not np.isfinite(d[i]):
            break
        a, b, c = T[i]
        # the closest point of this triangle to (x, y) seen from above: try inside, else its centre
        v0, v1, v2 = c[:2] - a[:2], b[:2] - a[:2], np.array([x, y]) - a[:2]
        den = v0[0] * v1[1] - v1[0] * v0[1]
        if abs(den) > 1e-9:
            u = (v2[0] * v1[1] - v1[0] * v2[1]) / den; w = (v0[0] * v2[1] - v2[0] * v0[1]) / den
            if u >= 0 and w >= 0 and u + w <= 1:
                p = (x, y, float(a[2] + u * (c[2] - a[2]) + w * (b[2] - a[2])))
            else:
                p = tuple(float(v) for v in (a + b + c) / 3)
        else:
            p = tuple(float(v) for v in (a + b + c) / 3)
        dist = math.hypot(p[0] - x, p[1] - y)
        if dist <= reach and (best is None or dist < best[3]):
            best = [round(p[0], 1), round(p[1], 1), round(p[2], 1), round(dist, 1)]
    return best


def bridge_reach(map_id, x, y, yaw, z, slope=0.0, max_slope=60.0, tol=3.0):      # no fixed slope limit (user 2026-10-21); only 3 degrees from its own
    """where a clay bridge standing at x, y, z (turned yaw, it runs along its +Y) reaches walkable ground on the other side (user 2026-10-21: "the endpoint
    snaps to the walkable ground so they are always connected" / "it doesn't need to hit the ground but the closest walkable surface within a few degrees"):
    along the bridge every 10 cm the open Pikmin floor; after the gap (water, nothing, a drop) the CLOSEST open floor the far end can reach with a slope
    within tol degrees of its own (and the game's 3 degrees at most). Returns the sections (its far pad rests 40 cm on that floor, like the game's bridges)
    and the slope that lands exactly on it, or a reason."""
    f0 = floor_kind_z(map_id, x, y, z + 23, 80, ('walk', 'closed', 'object'))      # any floor at the start (the game's own: closed until built)
    if f0 is None:
        return {'none': 'its start is not on Pikmin floor (it stands in water or in the air)'}
    a = math.radians(yaw or 0)
    dx, dy = -math.sin(a), math.cos(a)
    lo, hi = max(-max_slope, (slope or 0) - tol), min(max_slope, (slope or 0) + tol)
    t, gap, block = 40.0, None, None
    while t <= 40 * 500 + 40:                             # up to 500 sections (200 m; user 2026-10-21; the game's own bridges use 5 - 20)
        n = max(2, min(500, math.ceil((t + 70) / 40.0)))    # the far pad fully ON the floor it reaches (a post top), not on its edge
        if gap is not None and block is None:            # walkable floor well above the bridge before it lands: something in the way (a planter, a ledge)
            up = floor_kind_z(map_id, x + dx * t, y + dy * t, f0 + t * math.tan(math.radians(slope or 0)) + 160, 120, ('walk', 'object', 'closed'))
            if up is not None and up > f0 + t * math.tan(math.radians(slope or 0)) + 40:
                block = t
        L = 40.0 * n                                       # the far pad, where the slope is measured to
        zlo, zhi = f0 + L * math.tan(math.radians(lo)), f0 + L * math.tan(math.radians(hi))
        mid = (zlo + zhi) / 2
        f = floor_kind_z(map_id, x + dx * t, y + dy * t, mid, (zhi - zlo) / 2 + 15)
        if f is None and gap is None:
            gap = t
        elif f is not None and gap is not None:
            sl = math.degrees(math.atan2(f - f0, L))
            sl = max(lo, min(hi, sl))
            out = {'n': n, 'gapFrom': gap, 'land': t, 'dz': round(f - f0, 1), 'slope': round(sl, 1)}
            if block is not None:
                out['blockedAt'] = block
            return out
        t += 10.0 if t < 1200 else 40.0                  # fine steps for the first 12 m, then per section (a 200 m search stays quick)
    if gap is None:
        return {'none': 'no gap in front of it: the floor goes on'}
    return {'none': 'no open floor across the gap within %d degrees of its slope (and 200 m)' % tol}


def tri_at(g, p, reach=300.0):
    """the floor triangle under / nearest to p (game x, y, z), or None when nothing is within reach"""
    T, cen = g['T'], g['cen']
    p = np.asarray(p, dtype=np.float64)
    d = np.hypot(cen[:, 0] - p[0], cen[:, 1] - p[1]) + np.abs(cen[:, 2] - p[2]) * 0.5
    for i in np.argsort(d)[:40]:                       # inside the triangle (seen from above), height close
        a, b, c = T[i]
        v0, v1, v2 = c[:2] - a[:2], b[:2] - a[:2], p[:2] - a[:2]
        den = v0[0] * v1[1] - v1[0] * v0[1]
        if abs(den) < 1e-9:
            continue
        u = (v2[0] * v1[1] - v1[0] * v2[1]) / den; w = (v0[0] * v2[1] - v2[0] * v0[1]) / den
        if u >= -0.01 and w >= -0.01 and u + w <= 1.01 and abs(cen[i][2] - p[2]) < 250:
            return int(i)
    i = int(np.argmin(d))
    return i if d[i] < reach else None


def _search(g, s, t, links, allow_closed, seen=None):
    cen, kind, nb = g['cen'], g['kind'], g['nb']
    out = collections.defaultdict(list)
    for (a, b, k, closed) in links:
        if closed and not allow_closed:
            continue
        out[a].append((b, k))
    dist, prev = {s: 0.0}, {}
    q = [(0.0, s)]
    while q:
        d, i = heapq.heappop(q)
        if i == t:
            break
        if d > dist.get(i, 1e18):
            continue
        steps = [(j, None) for j in nb[i]] + out.get(i, [])
        for j, lk in steps:
            if kind[j] == 'closed' and not allow_closed and lk is None:
                continue
            nd = d + float(np.linalg.norm(cen[j] - cen[i])) * (1.0 if lk else COST[kind[j]])
            if nd < dist.get(j, 1e18):
                dist[j] = nd; prev[j] = (i, lk); heapq.heappush(q, (nd, j))
    if seen is not None:
        seen.update(dist)
    if t is None or t not in dist:
        return None
    path, i = [], t
    while i != s:
        path.append((i, prev[i][1])); i = prev[i][0]
    path.append((s, None))
    return path[::-1], dist[t]


def route(map_id, a, b, game_links, edits, my_links):
    g = graph(map_id)
    if g is None:
        return {'ok': False, 'reason': 'this map has no baked floor to read'}
    s, t = tri_at(g, a), tri_at(g, b)
    if s is None or t is None:
        return {'ok': False, 'reason': ('the start' if s is None else 'the end') + ' is not on (or near) the floor the Pikmin walk on', 'start': g['kind'][s] if s is not None else None, 'end': g['kind'][t] if t is not None else None}
    same = lambda p, q: all(abs(p[k] - q[k]) < 1 for k in range(3))
    L = []
    for l0 in game_links:
        ed = next((e for e in edits if same(e['a0'], l0['a']) and same(e['b0'], l0['b'])), None)
        if ed and ed.get('off'):
            continue
        la, lb = (ed['a'], ed['b']) if ed else (l0['a'], l0['b'])
        L.append((la, lb, l0.get('kind', 'walk'), l0.get('kind') == 'off', l0.get('bidir')))
    for l in my_links:
        L.append((l['a'], l['b'], l.get('type', 'walk'), False, l.get('bidir')))
    links = []
    for la, lb, k, closed, bidir in L:
        ta, tb = tri_at(g, la, 200), tri_at(g, lb, 200)
        if ta is None or tb is None:
            continue
        links.append((ta, tb, k, closed))
        if bidir:
            links.append((tb, ta, k, closed))
    walkable = [x for x in links if x[2] not in ('fly',)]           # plain Pikmin: no flights
    res = {'start': g['kind'][s], 'end': g['kind'][t]}
    cen = g['cen']
    pts = lambda path: [[round(float(v), 1) for v in cen[i]] for i, _ in path]
    reached = set()
    r = _search(g, s, t, walkable, False, reached)
    if r:
        res['ok'] = True
    else:
        r2 = _search(g, s, t, walkable, True)
        r3 = None if r2 else _search(g, s, t, links, False)
        if r2:
            res.update(ok=False, needsOpening=True, reason='only after something opens the way (a closed floor or a red path on the way)'); r = r2
        elif r3:
            res.update(ok=False, onlyWinged=True, reason='only Winged Pikmin can fly there (a flight on the way)'); r = r3
        else:
            # Pikmin do not walk UP to raised spots: the Captain throws them up there (the game's links there only lead down)
            R = np.array(sorted(reached))
            d = np.hypot(cen[R, 0] - cen[t, 0], cen[R, 1] - cen[t, 1])
            k = int(R[int(np.argmin(d))])
            dz = float(cen[t, 2] - cen[k, 2])
            res.update(ok=False, throw=True, throwFrom=[round(float(v), 1) for v in cen[k]], throwDist_m=round(float(d.min()) / 100, 1), throwUp_m=round(dz / 100, 1),
                       reason=('Pikmin do not walk up there by themselves: throw them up (%.1f m higher, %.1f m from the floor they can reach)' % (dz / 100, d.min() / 100)) if dz > 20
                       else 'no walking route: the floor does not connect here (%.1f m from the floor they can reach)' % (d.min() / 100))
    if r:
        path, dd = r
        res['path'] = pts(path); res['length_m'] = round(dd / 100, 1)
        res['uses'] = dict(collections.Counter(k for _, k in path if k))
        res['water'] = any(g['kind'][i] == 'water' for i, _ in path)
    back = _search(g, t, s, walkable, False)                            # the way back (carrying a treasure home)
    res['back'] = {'ok': bool(back), 'path': pts(back[0]) if back else None, 'length_m': round(back[1] / 100, 1) if back else None,
                   'uses': dict(collections.Counter(k for _, k in back[0] if k)) if back else {}}
    return res


def bridge_plan(map_id, a, b, fk=None):
    """a clay bridge from the point you click first (a) to the point you click second (b) (user 2026-10-21: "click the start and the end of a bridge and
    they make the bridge in between and make sure Pikmin can walk from point A to point B just before and just after the bridge"):
    the bridge goes exactly where you click (no snap to the Pikmin floor), starts 23 cm under a (like the game's bridges), turns towards b, gets the
    sections that reach b and the slope that lands its far pad there. Checks: open floor just before
    a and just after b, and nothing higher in the way along it. Returns {pos, yaw, slope, n, checks: [[ok, text]], a, b} or {error}."""
    fk = fk or (lambda *q: floor_kind_z(map_id, *q))                 # S89: an own map hands in its own ground
    ax, ay, az = a; bx, by, bz = b
    dx, dy = bx - ax, by - ay
    flat = math.hypot(dx, dy)
    if flat < 80:
        return {'error': 'the two points are too close (click the start, then the end on the other side)'}
    ux, uy = dx / flat, dy / flat
    # the bridge goes exactly where you click (user 2026-10-21: no snap to the Pikmin floor, it put the bridge wrong)
    fa, fb = az, bz
    dx, dy = bx - ax, by - ay
    flat = math.hypot(dx, dy); ux, uy = dx / flat, dy / flat
    dz = fb - fa
    n = max(2, min(500, round(math.hypot(flat, dz) / 40.0)))
    slope = math.degrees(math.atan2(dz, flat))
    yaw = math.degrees(math.atan2(-ux, uy))                 # the bridge runs along its +Y: (-sin yaw, cos yaw)
    checks = []
    before = next((f for d in (60, 100, 150) for f in [fk(ax - ux * d, ay - uy * d, fa, 60, ('walk',))] if f is not None), None)
    after = next((f for d in (60, 100, 150) for f in [fk(bx + ux * d, by + uy * d, fb, 60, ('walk',))] if f is not None), None)
    L = 40.0 * n
    # both ways (user 2026-10-21: "they have to walk off the start and up the end"): at each end open floor to step on / off, and the floor there no
    # higher / lower than the bridge's end by more than a Pikmin step (the game's bridges sit 23 cm under the floor; the end ramp covers that)
    deck_a, deck_b = fa - 23.0, fa - 23.0 + L * math.sin(math.radians(slope))
    step_a = before is not None and abs(before - (deck_a + 23)) < 45
    step_b = after is not None and abs(after - (deck_b + 23)) < 45
    checks.append([step_a, 'start (A): Pikmin walk on and off it both ways' if step_a else
                   ('start (A): no open floor next to it - Pikmin cannot get on or off there' if before is None else 'start (A): the floor next to it is %d cm higher / lower than the bridge - too big a step' % round(before - deck_a - 23))])
    checks.append([step_b, 'end (B): Pikmin walk on and off it both ways' if step_b else
                   ('end (B): no open floor next to it - Pikmin cannot get on or off there' if after is None else 'end (B): the floor next to it is %d cm higher / lower than the bridge - too big a step' % round(after - deck_b - 23))])
    steep = abs(slope) > 30
    checks.append([not steep, 'not too steep: Pikmin walk up and down it (%.0f degrees)' % abs(slope) if not steep else
                   'steep (%.0f degrees; the game\'s own bridges go up to 15): Pikmin may not walk up it' % abs(slope)])
    block = None
    for t in range(60, int(flat) - 60, 20):                # walkable / object floor clearly above the deck before it lands (a ledge, a planter)
        deck = fa - 23 + t * math.tan(math.radians(slope))
        up = fk(ax + ux * t, ay + uy * t, deck + 160, 120, ('walk', 'object'))
        if up is not None and up > deck + 60:
            block = t; break
    checks.append([block is None, 'nothing in the way along it' if block is None else 'something higher is in the way %.1f m along it' % (block / 100.0)])
    return {'pos': [round(ax, 1), round(ay, 1), round(fa - 23, 1)], 'yaw': round(yaw, 1), 'slope': round(slope, 1), 'n': n, 'length_m': round((L + 160) / 100, 1),
            'a': [round(ax, 1), round(ay, 1), round(fa, 1)], 'b': [round(bx, 1), round(by, 1), round(fb, 1)], 'checks': checks}


def bridge_plan_project(name, a, b):
    """bridge_plan for a project: a game map's baked floor, or an own map's own ground (S89: Draw a bridge did not work on own maps)"""
    from . import project as P, objlinks as OL
    proj = P.load_json(name)
    if proj.get('baseMap'):
        return bridge_plan(proj['baseMap'], a, b)
    key = 'own:' + name
    OL.use_own_floor(key, name, proj)
    return bridge_plan(key, a, b, fk=lambda *q: OL.floor_kind_z(key, *q))
