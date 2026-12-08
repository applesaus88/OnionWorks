"""Gameplay validation ("Pikmin-proof") of a terrain + objects, on the heightfield grid."""
import heapq, math, re
import numpy as np
from scipy import ndimage
from . import terrain as T
from . import config

# walkability classes in the returned mask
W_OK, W_STEEP, W_STEP, W_NARROW, W_WATER, W_HOLE, W_UNREACH = 0, 1, 2, 3, 4, 5, 6
CLASS_NAMES = ['walkable', 'too steep', 'step too high', 'too narrow', 'water/hazard', 'hole', 'unreachable']


def walkable_mask(h, cell, agent='pikmin', holes=None, water=None, params=None):
    """Return (class_map uint8, walkable bool). Class map marks why a cell is not walkable for the agent."""
    a = dict(config.AGENTS[agent])
    if params:
        a.update(params)
    n = h.shape[0]
    cls = np.zeros((n, n), np.uint8)
    slope = T.slope_deg(h, cell)
    steep = slope > a['max_slope_deg']
    # step height: largest neighbour height difference over one agent diameter
    k = max(1, int(round(a['radius'] / cell)))
    mx = ndimage.maximum_filter(h, size=2 * k + 1)
    mn = ndimage.minimum_filter(h, size=2 * k + 1)
    step = (mx - mn) > a['step'] + math.tan(math.radians(a['max_slope_deg'])) * (2 * k * cell)
    cls[step] = W_STEP
    cls[steep] = W_STEEP
    ok = ~(steep | step)
    if water is not None:
        w = water.astype(bool)
        cls[w & ok] = W_WATER
        ok &= ~w
    if holes is not None:
        hb = holes.astype(bool)
        cls[hb] = W_HOLE
        ok &= ~hb
    # narrow passages: the agent needs a disc of its radius inside the walkable area
    r_cells = a['radius'] / cell
    if r_cells >= 1.0:
        dist = ndimage.distance_transform_edt(ok)
        clear = dist >= r_cells
        narrow = ok & ~clear
        # keep thin-but-connected walkable cells only if the corridor reaches a clear cell within radius
        grown = ndimage.binary_dilation(clear, iterations=int(math.ceil(r_cells))) & ok
        narrow &= ~grown
        cls[narrow] = W_NARROW
        ok = ok & ~narrow
    return cls, ok


def regions(ok):
    lab, n = ndimage.label(ok, structure=np.ones((3, 3)))
    sizes = ndimage.sum(ok, lab, index=np.arange(1, n + 1)) if n else np.array([])
    return lab, n, sizes


def reachable_from(ok, start_ij):
    lab, n, sizes = regions(ok)
    i, j = start_ij
    i = int(np.clip(i, 0, ok.shape[0] - 1)); j = int(np.clip(j, 0, ok.shape[1] - 1))
    if not ok[i, j]:
        # snap to the nearest walkable cell
        d, idx = ndimage.distance_transform_edt(~ok, return_indices=True)
        i, j = int(idx[0][i, j]), int(idx[1][i, j])
    l = lab[i, j]
    return lab == l if l > 0 else np.zeros_like(ok)


def reach_links(ok, start_ij, links, origin, cell):
    """S91: the ground reachable from the start also over waypoints, clay bridges, climbing walls and ziplines (links: [{a, b, bidir, type}];
    a one-way link only from a to b). Returns (reach mask, {type: links used})."""
    lab, n, _ = regions(ok)
    reach = reachable_from(ok, start_ij)
    used = {}
    if not links or not reach.any():
        return reach, used
    d, idx = ndimage.distance_transform_edt(lab == 0, return_indices=True)

    def lab_at(p):
        i, j = world_to_cell(p[0], p[1], origin, cell)
        i = int(np.clip(i, 0, ok.shape[0] - 1)); j = int(np.clip(j, 0, ok.shape[1] - 1))
        if lab[i, j]:
            return int(lab[i, j])
        return int(lab[idx[0][i, j], idx[1][i, j]]) if d[i, j] < 4 else 0
    ends = [(lab_at(l['a']), lab_at(l['b']), bool(l.get('bidir')), l.get('type') or 'waypoint') for l in links]
    got = set(int(v) for v in np.unique(lab[reach]) if v)
    grew = True
    while grew:
        grew = False
        for k, (a, b, bi, t) in enumerate(ends):
            for x, y in ((a, b), (b, a)) if bi else ((a, b),):
                if x and y and x in got and y not in got:
                    got.add(y); grew = True; used[t] = used.get(t, 0) + 1
    return np.isin(lab, list(got)) & ok, used


def analyse(h, cell, agent, start_ij, holes=None, water=None, params=None, links=None, origin=(0.0, 0.0)):
    cls, ok = walkable_mask(h, cell, agent, holes, water, params)
    reach, used = reach_links(ok, start_ij, links, origin, cell)
    cls2 = cls.copy()
    cls2[ok & ~reach] = W_UNREACH
    total = ok.size
    stats = {
        'agent': agent, 'walkable_pct': float(ok.mean() * 100), 'reachable_pct': float(reach.mean() * 100),
        'unreachable_walkable_cells': int((ok & ~reach).sum()), 'joinedBy': used,
        'counts': {CLASS_NAMES[c]: int((cls2 == c).sum()) for c in range(len(CLASS_NAMES))},
    }
    return cls2, reach, stats


# ---------------------------------------------------------------- pathfinding on the grid
_NB = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0), (-1, -1, 1.414), (-1, 1, 1.414), (1, -1, 1.414), (1, 1, 1.414)]


def astar(ok, h, cell, a_ij, b_ij, max_nodes=2_000_000):
    """A* over walkable cells, cost = distance (3D) with a small slope penalty. Returns list of (i,j) or None."""
    n = ok.shape[0]
    ai, aj = a_ij; bi, bj = b_ij
    if not (0 <= ai < n and 0 <= aj < n and 0 <= bi < n and 0 <= bj < n):
        return None
    if not ok[ai, aj] or not ok[bi, bj]:
        return None
    openh = [(0.0, 0.0, ai, aj)]
    g = {(ai, aj): 0.0}
    came = {}
    seen = 0
    while openh:
        f, gc, i, j = heapq.heappop(openh)
        if (i, j) == (bi, bj):
            path = [(i, j)]
            while (i, j) in came:
                i, j = came[(i, j)]
                path.append((i, j))
            return path[::-1]
        if gc > g.get((i, j), 1e30):
            continue
        seen += 1
        if seen > max_nodes:
            return None
        for di, dj, w in _NB:
            ni, nj = i + di, j + dj
            if 0 <= ni < n and 0 <= nj < n and ok[ni, nj]:
                if di and dj and not (ok[i, nj] and ok[ni, j]):
                    continue
                dz = float(h[ni, nj] - h[i, j])
                d = math.sqrt((w * cell) ** 2 + dz * dz)
                slope_pen = 1.0 + 0.5 * abs(dz) / (w * cell)
                ng = gc + d * slope_pen
                if ng < g.get((ni, nj), 1e30):
                    g[(ni, nj)] = ng
                    came[(ni, nj)] = (i, j)
                    hh = math.hypot((bi - ni), (bj - nj)) * cell
                    heapq.heappush(openh, (ng + hh, ng, ni, nj))
    return None


def world_to_cell(x, y, origin, cell):
    return int(round((y - origin[1]) / cell)), int(round((x - origin[0]) / cell))


def cell_to_world(i, j, origin, cell):
    return origin[0] + j * cell, origin[1] + i * cell


def _link_groups(ok, links, origin, cell):
    """walkable regions joined by waypoints (each waypoint joins the regions at its two ends): (labels, {label: group})"""
    lab, n, _ = regions(ok)
    parent = list(range(n + 1))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x

    def lab_at(p):
        i, j = world_to_cell(p[0], p[1], origin, cell)
        i = int(np.clip(i, 0, ok.shape[0] - 1)); j = int(np.clip(j, 0, ok.shape[1] - 1))
        if lab[i, j]:
            return int(lab[i, j])
        d, idx = ndimage.distance_transform_edt(lab == 0, return_indices=True)
        return int(lab[idx[0][i, j], idx[1][i, j]]) if d[i, j] < 4 else 0
    for l in links or []:
        a, b = lab_at(l['a']), lab_at(l['b'])
        if a and b:
            parent[find(a)] = find(b)
    return lab, {k: find(k) for k in range(n + 1)}


def _via_link(ok, h, cell, origin, lab, a, lc, goals, links):
    """the shortest route from cell a (in region lc) home over ONE link (either way): (length cm, goal id, cells to the link, link, cells after it)"""
    def near_cell(p):
        i, j = world_to_cell(p[0], p[1], origin, cell)
        i = int(np.clip(i, 0, ok.shape[0] - 1)); j = int(np.clip(j, 0, ok.shape[1] - 1))
        if lab[i, j]:
            return (i, j)
        d, idx = ndimage.distance_transform_edt(lab == 0, return_indices=True)
        return (int(idx[0][i, j]), int(idx[1][i, j])) if d[i, j] < 4 else None
    plen = lambda P: sum(math.hypot(P[k + 1][0] - P[k][0], P[k + 1][1] - P[k][1]) for k in range(len(P) - 1)) * cell
    best = None
    for l0 in links or []:
        for l in (l0, dict(l0, a=l0['b'], b=l0['a'])):
            ca, cb = near_cell(l['a']), near_cell(l['b'])
            if not ca or not cb or int(lab[ca]) != lc:
                continue
            pa = astar(ok, h, cell, a, ca)
            if pa is None:
                continue
            for g in goals:
                pb = astar(ok, h, cell, cb, world_to_cell(g['pos'][0], g['pos'][1], origin, cell))
                if pb is None:
                    continue
                L = plen(pa) + math.dist(l['a'][:2], l['b'][:2]) + plen(pb)
                if best is None or L < best[0]:
                    best = (L, g['id'], pa, l, pb)
    return best


def suggest_link(ok, h, cell, origin, carrier, goal_mask):
    """closest pair of cells between the carrier's walkable region and the goal's: where one waypoint would bring it home"""
    reach_c = reachable_from(ok, world_to_cell(carrier[0], carrier[1], origin, cell))
    if not reach_c.any() or not goal_mask.any():
        return None
    d, idx = ndimage.distance_transform_edt(~goal_mask, return_indices=True)
    dd = np.where(reach_c, d, np.inf)
    dmin = float(dd.min())
    ci, cj = world_to_cell(carrier[0], carrier[1], origin, cell)
    cand = np.argwhere(dd <= dmin + 0.5)                    # equally short gaps: the one nearest the treasure
    k = int(np.argmin((cand[:, 0] - ci) ** 2 + (cand[:, 1] - cj) ** 2))
    i, j = int(cand[k][0]), int(cand[k][1])
    gi, gj = int(idx[0][i, j]), int(idx[1][i, j])
    a = cell_to_world(i, j, origin, cell) + (float(h[i, j]),)
    b = cell_to_world(gi, gj, origin, cell) + (float(h[gi, gj]),)
    return {'a': [round(float(v), 1) for v in a], 'b': [round(float(v), 1) for v in b], 'gap_cm': round(float(d[i, j]) * cell, 1), 'drop_cm': round(float(a[2] - b[2]), 1)}


def carry_report(ok, h, cell, origin, carriers, goals, links=None):
    """For each carriable (treasure/pellet) find a route to the nearest goal (Onion/pod/ship). Returns list of dicts.
    Waypoints (links) join walkable regions; a treasure that still cannot get home gets a suggested waypoint ('suggest')."""
    out = []
    lab, grp = _link_groups(ok, links, origin, cell)
    goal_groups = set()
    goal_mask = np.zeros_like(ok)
    for g in goals:
        gi, gj = world_to_cell(g['pos'][0], g['pos'][1], origin, cell)
        m = reachable_from(ok, (gi, gj)); goal_mask |= m
        if m.any():
            goal_groups.add(grp.get(int(lab[m][0]), 0))
    for k, v in list(grp.items()):
        if k and v in goal_groups:
            goal_mask |= (lab == k)
    for c in carriers:
        a = world_to_cell(c['pos'][0], c['pos'][1], origin, cell)
        best = None
        for g in goals:
            b = world_to_cell(g['pos'][0], g['pos'][1], origin, cell)
            p = astar(ok, h, cell, a, b)
            if p is not None:
                length = sum(math.hypot(p[k + 1][0] - p[k][0], p[k + 1][1] - p[k][1]) for k in range(len(p) - 1)) * cell
                if best is None or length < best[0]:
                    best = (length, g['id'], p)
        if best:
            pts = [cell_to_world(i, j, origin, cell) + (float(h[i, j]),) for i, j in best[2][::max(1, len(best[2]) // 80)]]
            out.append({'id': c['id'], 'name': c.get('name', ''), 'reachable': True, 'length_cm': best[0], 'goal': best[1], 'path': pts})
        else:
            ci, cj = world_to_cell(c['pos'][0], c['pos'][1], origin, cell)
            ci = int(np.clip(ci, 0, ok.shape[0] - 1)); cj = int(np.clip(cj, 0, ok.shape[1] - 1))
            m = reachable_from(ok, (ci, cj))
            lc = int(lab[m][0]) if m.any() else 0
            hop = _via_link(ok, h, cell, origin, lab, a, lc, goals, links) if lc and grp.get(lc) in goal_groups else None
            if hop:                                            # S90: the route over one bridge / waypoint: walk to it, cross, walk home
                length, gid, cells_a, l, cells_b = hop
                seg = lambda P: [cell_to_world(i, j, origin, cell) + (float(h[i, j]),) for i, j in P[::max(1, len(P) // 40)]]
                pts = seg(cells_a) + [tuple(l['a']), tuple(l['b'])] + seg(cells_b)
                out.append({'id': c['id'], 'name': c.get('name', ''), 'reachable': True, 'via': l.get('type') or 'waypoint', 'viaName': l.get('name'),
                            'length_cm': length, 'goal': gid, 'path': pts})
            elif lc and grp.get(lc) in goal_groups:
                out.append({'id': c['id'], 'name': c.get('name', ''), 'reachable': True, 'via': 'waypoint', 'length_cm': None, 'goal': None, 'path': []})
            else:
                out.append({'id': c['id'], 'name': c.get('name', ''), 'reachable': False, 'suggest': suggest_link(ok, h, cell, origin, c['pos'], goal_mask)})
    return out


# ---------------------------------------------------------------- budgets & checklist
def terrain_budget(n, cell, chunk_cells=128, lods=3, materials=4):
    """Rough render cost of the terrain exported as static mesh chunks."""
    cells = (n - 1) ** 2
    tris = cells * 2
    chunks = math.ceil((n - 1) / chunk_cells) ** 2
    verts_per_chunk = (chunk_cells + 1) ** 2
    tri_lods = int(tris * (1 + 0.25 + 0.0625)) if lods >= 3 else tris
    return {'triangles': tri_lods, 'chunks': chunks, 'verts_per_chunk': verts_per_chunk, 'draw_calls': chunks * materials,
            'index16_ok': verts_per_chunk <= config.MAX_MESH_VERTS}


def checklist(project):
    """project: dict with terrain info and entities. Returns [{id, level: ok|warn|error, text}]"""
    res = []
    ents = project.get('entities', [])
    cls = lambda e: e.get('cls', '')
    def has(sub): return [e for e in ents if sub in cls(e)]
    def add(ok, level, text, id_): res.append({'id': id_, 'level': 'ok' if ok else level, 'text': text})
    t = project.get('terrain', {})
    n = t.get('n', 0)
    add(n >= 65, 'error', 'Terrain exists', 'terrain')
    starts = [e for e in ents if e.get('marker') == 'player_start']
    add(len(starts) == 1, 'error', 'Exactly one player start (found %d)' % len(starts), 'start')
    pods = has('GPod')
    add(len(pods) >= 1, 'warn', 'Rescue pod / ship placed (%d)' % len(pods), 'pod')
    onions = [e for e in ents if e.get('category') == 'Onion' or re.search(r'/GOnyon(Camp\d*)?\.', cls(e))]      # (2026-10-30: the Allotment's GOnyon is filed as 'Other': 'no Onion' was a false alarm)
    cave = project.get('slot', {}).get('kind') == 'cave'
    if not cave:                                                     # (2026-10-30) Onions do not land in caves; the portal row is for caves only
        add(len(onions) >= 1, 'warn', 'At least one Onion placed (%d)' % len(onions), 'onion')
    portals = has('Portal')
    if cave:
        add(len(portals) >= 1, 'warn', 'Cave has an exit/entrance portal', 'portal')
    airwalls = has('AirWall')
    add(len(airwalls) >= 1 or project.get('boundary', False), 'warn', 'Map boundary (air walls or boundary wall) present', 'bounds')
    tre = [e for e in ents if e.get('category') == 'Treasure']
    add(True, 'ok', 'Treasures placed: %d' % len(tre), 'treasures')
    bud = terrain_budget(n or 1, t.get('cell', 100)) if n else None
    if bud:
        add(bud['triangles'] <= config.SWITCH_BUDGET['triangles'], 'warn', 'Terrain triangles %s of %s budget' % (format(bud['triangles'], ','), format(config.SWITCH_BUDGET['triangles'], ',')), 'budget_tris')
        add(bud['draw_calls'] <= config.SWITCH_BUDGET['draw_calls'], 'warn', 'Terrain draw calls %d of %d' % (bud['draw_calls'], config.SWITCH_BUDGET['draw_calls']), 'budget_dc')
        add(bud['index16_ok'], 'error', 'Chunk vertex count fits 16-bit indices', 'index16')
    return res


# ---------------------------------------------------------------- how wide a carried thing's way must be (2026-10-30: the carry check used the Pikmin's own
# 20 cm for every treasure; the game carries on its treasure navigations: SmallOtakara 34 cm, BigOtakara 70 cm - the agents the build bakes, read from
# Area001's navmesh actors). A blueprint says ENavMeshType::BigOTakara (94 treasures, the Aspiration-Ritual Pole among them) or inherits it; else small.
CARRY_RADIUS = {'small': 34.0, 'big': 70.0}
_nav_size = {}


def carry_size(cls):
    """'big' or 'small': the navigation a treasure / pellet of this class is carried on (its blueprint's NavMeshType, following its parents)"""
    import re as _re
    if not cls:
        return 'small'
    if cls in _nav_size:
        return _nav_size[cls]
    out, c, seen = 'small', cls, set()
    while c and c.startswith('/Game/') and c not in seen:
        seen.add(c)
        f = config.ASSETS_JSON / ('Carrot4/Content/' + c[len('/Game/'):].split('.')[0] + '.uasset.json')
        try:
            s = open(f).read()
        except OSError:
            break
        m = _re.search(r'"NavMeshType": "ENavMeshType::(\w+)"', s)
        if m:
            out = 'big' if m.group(1) == 'BigOTakara' else 'small'
            break
        sup = _re.search(r'"super": "(/Game/[^"]+)"', s)
        c = sup.group(1) if sup else None
    _nav_size[cls] = out
    return out


def carry_by_size(h, cell, origin, carriers, goals, links, holes, water, solid, agent='pikmin', params=None):
    """{carrier id: carry_report row + 'size' + '_ok' (its floor without the models)}: every carrier on its own navigation (2026-10-30), like Recast
    builds it - the walkable ground (the Pikmin's slope and step rules) narrowed by the carrier's radius: small ones 34 cm, big ones 70 cm
    (carry_size / CARRY_RADIUS), models counted as walls; the spot it lies on and the goals stay reachable (the game puts it on the nearest floor);
    a waypoint only where both its ends have that floor (the build leaves such a link out of that navigation)"""
    _, base = walkable_mask(h, cell, agent, holes, water, params)
    solid = solid if solid is not None else np.zeros_like(base)
    out = {}
    for size in ('small', 'big'):
        grp = [c for c in carriers if carry_size(c.get('cls')) == size]
        if not grp:
            continue
        r = CARRY_RADIUS[size] / cell
        def narrowed(free):
            centre = ndimage.distance_transform_edt(free) >= r
            k = int(math.ceil(r)) + 1; yy, xx = np.mgrid[-k:k + 1, -k:k + 1]; disk = (yy * yy + xx * xx) <= k * k
            seeds = np.zeros_like(free)
            for p in [c['pos'] for c in grp] + [g['pos'] for g in goals]:
                i, j = world_to_cell(p[0], p[1], origin, cell)
                if 0 <= i < free.shape[0] and 0 <= j < free.shape[1]:
                    seeds[i, j] = True
            return centre | (ndimage.binary_dilation(seeds, structure=disk) & free)
        walk = narrowed(base & ~solid)

        def on_floor(p, rr=max(30.0, cell)):
            i, j = world_to_cell(p[0], p[1], origin, cell); k = int(math.ceil(rr / cell))
            return bool(walk[max(0, i - k):i + k + 1, max(0, j - k):j + k + 1].any())
        links_s = [l for l in (links or []) if l.get('a') and l.get('b') and on_floor(l['a']) and on_floor(l['b'])]
        ok_free = narrowed(base) if solid.any() else walk
        for c, row in zip(grp, carry_report(walk, h, cell, origin, grp, goals, links_s)):
            row['size'] = size; row['_ok'] = ok_free
            out[c['id']] = row
    return out
