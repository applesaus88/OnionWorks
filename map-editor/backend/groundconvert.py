"""A game level's ground made moldable (user 2026-12-06: "I want the same terrain editor in every level as in the new levels. So with all the
stuff" -> "Convert to moldable ground but explicitly state this. Also only convert the ground and not all the other things that are placed on
the ground").

convert(project): Nintendo's ground models of the map (Terrain/Area/AreaNNN/Grounds/Bases + Hills: every material on them is ground) are
  measured into the project's own height grid (2026-12-06 second round, user: 'only convert the things that are explicitly ground ... sharp
  edges like the real ground ... dont put dirt on other things'):
    heights   the top of the ground models at every grid point (25 cm grid where it fits), plus the brush pushes made before (groundSculpt);
              the walking collision is NOT measured: Nintendo merged the collision of objects on the ground into it (planters, boards ...)
    edges     grid points next to a step slide sideways onto its exact top / foot (terrain/offset.f32, measured every 5 cm)
    paint     the material of the ground model on top at every point; the 8 most used become the paint layers (Look... = that material);
    holes     where Nintendo has no ground at all.
  proj['groundOwn'] marks it; the grid is no longer hidden; the brush field groundSculpt is folded in and dropped. A snapshot is made first.
  Everything else of the map (scenery models, plants, background, every object) stays Nintendo's.
build_step(...) (exporter, edit maps with groundOwn): the own ground is built in Unreal like a new level's into an extra sublevel of the map,
  Nintendo's ground models + the GROUND triangles of the walking collision are sunk 1 km (ground_split: the objects' triangles stay), and
  the Pikmin floor is baked again over the own ground + the map's other collision (+ those object triangles). GAME-untested."""
import json, math, re, struct, time
import numpy as np
from . import config, project as P

SINK = -100000.0                  # cm: Nintendo's ground goes 1 km down (the brush's in-place rewrite, groundsculpt)
MAX_N = 641                       # grid points per side at most (the editor's own maps go to 513); always 128 k + 1


def _ground_pieces(proj, log=None):
    """-> (map id, ground pieces): every model of Nintendo's Grounds folders (+ the walking collision) and, from the rest of the map's terrain
    models, those Nintendo marked as ground (a '_Soft' walkable top, sand / mud hills, AddLand) that enemies or objects stand on (user
    2026-12-06: 'the sandcastle ground was missed ... look at where enemies are. That is all ground')"""
    from . import mapgeom as MG, groundsculpt as GS
    map_id = proj.get('baseMap') or (proj.get('slot') or {}).get('map')
    mode = (proj.get('slot') or {}).get('mode')
    geo = [g for g in MG.map_geometry(map_id, mode) if isinstance(g, dict)]
    pieces = [g for g in geo if GS.is_ground(g.get('mesh')) and not BACKGROUND.search(g['mesh'])]
    extra, report, box = _stood_on(map_id, mode, geo)
    pieces += [g for g in geo if g.get('kind') != 'collision' and g['mesh'] in extra]
    far = set()
    if box is not None:                                                  # ground models that lie (nearly) all outside where you can play: the far
        for g in pieces:                                                 # surroundings (Blossoming Arcadia's G_GroundM50-54 reach 250 m out) stay
            if g.get('kind') == 'collision' or g['mesh'] in far:         # Nintendo's, like the FarGround
                continue
            T, _ = _visual_tris([g])
            if not len(T):
                continue
            c = T.mean(1); A = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1) / 2
            if A[((c[:, :2] >= box[0]) & (c[:, :2] <= box[1])).all(1)].sum() < 0.15 * max(A.sum(), 1e-9):
                far.add(g['mesh'])
        pieces = [g for g in pieces if g['mesh'] not in far]
    if log:
        if extra:
            log('  ground outside the Grounds folders (enemies / objects stand on it): ' + ', '.join(sorted({m.split('/')[-1] for m in extra})))
        if far:
            log('  far surroundings (outside where you can play) stay Nintendo\'s: ' + ', '.join(sorted(m.split('/')[-1] for m in far)))
        if report:
            log('  enemies / objects stand on these too - they are objects and stay Nintendo\'s: ' + ', '.join('%s (%d)' % kv for kv in report[:12]))
    return map_id, pieces


EXTRA_GROUND = re.compile(r'_Soft(Off)?$|SandHill|SandTower|SandColiseum|MudGround|AddLand', re.I)
NOT_TERRAIN = re.compile(r'/(Plants|Kakiwari)/', re.I)
_stood = {}


def _stood_on(map_id, mode, geo):
    """which terrain models Nintendo's placed objects stand on -> (set of extra ground models, [(other model, count) ...] for the log,
    the play box (xy lo, hi): where enemies / treasures / gimmicks are + 15 m, None without objects)"""
    key = (map_id, mode)
    if key in _stood:
        return _stood[key]
    from . import groundsculpt as GS, gamemeshes as GM, meshio, modimport as MI
    import collections
    ents = []
    try:
        mdir = config.LEGACY / 'Carrot4/Content/Carrot4/Maps' / map_id / 'ActorPlacementInfo'
        files = {f.stem: (f, (lambda fn: lambda i: {'map': map_id, 'file': fn, 'index': i})(f.stem)) for f in sorted(mdir.glob('AP_*.uasset'))}
        ents = [e for e in MI._entities_from_files(files, map_id, 'groundconvert', lambda *a: None) if e.get('category') not in ('Sound', 'Marker', 'Other')]
    except Exception:
        ents = []
    vis = [g for g in geo if g.get('kind') != 'collision' and '/Terrain/' in g['mesh'] and not NOT_TERRAIN.search(g['mesh'])]
    paths = GM.export_glbs(sorted({g['mesh'] for g in vis}))
    inst = []
    for g in vis:
        f = paths.get(g['mesh'])
        if not f:
            continue
        try:
            m = meshio.read_glb(open(f, 'rb').read(), g['mesh'])
        except Exception:
            continue
        M = GS._mat(g['m']); W = m.verts.astype(np.float64) @ M[:3, :3].T + M[:3, 3]
        inst.append((g['mesh'], W[m.faces], W.min(0), W.max(0)))
    play = np.array([e['pos'][:2] for e in ents if e.get('category') in ('Enemy', 'Treasure', 'Pellet', 'LostItem', 'Onion', 'Camp', 'Egg', 'Gimmick')], np.float64)
    box = (play.min(0) - 1500.0, play.max(0) + 1500.0) if len(play) >= 5 else None
    if not inst or not ents:
        _stood[key] = (set(), [], box); return _stood[key]
    LO = np.array([x[2] for x in inst]); HI = np.array([x[3] for x in inst])
    on = collections.Counter()
    for e in ents:
        x, y, z = [float(v) for v in e['pos'][:3]]
        best, bz = None, -1e18
        for k in np.where((LO[:, 0] <= x) & (HI[:, 0] >= x) & (LO[:, 1] <= y) & (HI[:, 1] >= y) & (LO[:, 2] <= z + 60))[0]:
            T = inst[k][1]; a, b, c = T[:, 0], T[:, 1], T[:, 2]
            det = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1]); ok = np.abs(det) > 1e-9; d = np.where(ok, det, 1)
            l1 = ((b[:, 1] - c[:, 1]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (y - c[:, 1])) / d
            l2 = ((c[:, 1] - a[:, 1]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (y - c[:, 1])) / d
            ins = ok & (l1 >= -1e-6) & (l2 >= -1e-6) & (1 - l1 - l2 >= -1e-6)
            zz = (l1 * a[:, 2] + l2 * b[:, 2] + (1 - l1 - l2) * c[:, 2])[ins]
            zz = zz[zz <= z + 60]
            if len(zz) and zz.max() > bz:
                best, bz = inst[k][0], float(zz.max())
        if best and z - bz < 100:
            on[best] += 1
    extra = {m for m in on if EXTRA_GROUND.search(m.split('/')[-1]) and not GS.is_ground(m) and not BACKGROUND.search(m)}
    report = [(m.split('/')[-1], c) for m, c in on.most_common() if m not in extra and not GS.is_ground(m)]
    _stood[key] = (extra, report, box)
    return _stood[key]


# the far background ground (beyond where you can walk) stays Nintendo's: FarGround, its edge overlay, the VB_ ground under the view
BACKGROUND = re.compile(r'FarGround|/stg_Area\d+_VB_|_VB_Ground', re.I)
MASK = re.compile(r'_Mask_', re.I)                # edge overlays lying on the ground: hidden with it, never measured
NO_PAINT = re.compile(r'^(Black|M_Black|MI_Black)$|Mask', re.I)


def _visual_tris(pieces):
    """world triangles + their material name of the visual ground (Bases + Hills, LOD 0 as the viewer's glb)"""
    from . import gamemeshes as GM, meshio, groundsculpt as GS
    vis = [g for g in pieces if g.get('kind') != 'collision']
    paths = GM.export_glbs(sorted({g['mesh'] for g in vis}))
    tris, mats = [], []
    for g in vis:
        f = paths.get(g['mesh'])
        if not f:
            continue
        m = meshio.read_glb(open(f, 'rb').read(), g['mesh'])
        M = GS._mat(g['m'])
        W = m.verts.astype(np.float64) @ M[:3, :3].T + M[:3, 3]
        T = W[m.faces]
        name = np.empty(len(m.faces), object)
        for a, n, mat in (getattr(m, 'groups', None) or [(0, len(m.faces), '')]):
            name[a:a + n] = mat or ''
        tris.append(T); mats.append(name)
    if not tris:
        return np.zeros((0, 3, 3)), np.zeros(0, object)
    return np.concatenate(tris), np.concatenate(mats)


def _raster(T, x0, y0, cell, n, values=None):
    """top of the triangles at every grid point (NaN = none); values: the value of the top triangle there"""
    H = np.full((n, n), -np.inf)
    V = np.full((n, n), -1, np.int64) if values is not None else None
    for k in range(len(T)):
        a, b, c = T[k]
        mnx, mxx = min(a[0], b[0], c[0]), max(a[0], b[0], c[0]); mny, mxy = min(a[1], b[1], c[1]), max(a[1], b[1], c[1])
        i0, i1 = max(0, int(math.ceil((mnx - x0) / cell))), min(n - 1, int(math.floor((mxx - x0) / cell)))
        j0, j1 = max(0, int(math.ceil((mny - y0) / cell))), min(n - 1, int(math.floor((mxy - y0) / cell)))
        if i1 < i0 or j1 < j0:
            continue
        det = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(det) < 1e-9:
            continue                                                     # seen edge-on (a wall): the faces next to it give the height
        gi, gj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing='ij')
        px, py = x0 + gi * cell, y0 + gj * cell
        l1 = ((b[1] - c[1]) * (px - c[0]) + (c[0] - b[0]) * (py - c[1])) / det
        l2 = ((c[1] - a[1]) * (px - c[0]) + (a[0] - c[0]) * (py - c[1])) / det
        l3 = 1 - l1 - l2
        inside = (l1 >= -1e-6) & (l2 >= -1e-6) & (l3 >= -1e-6)
        if not inside.any():
            continue
        z = l1 * a[2] + l2 * b[2] + l3 * c[2]
        ii, jj, zz = gi[inside], gj[inside], z[inside]
        up = zz > H[ii, jj]
        if up.any():
            H[ii[up], jj[up]] = zz[up]
            if V is not None:
                V[ii[up], jj[up]] = values[k]
    H[~np.isfinite(H)] = np.nan
    return H, V


def _material_paths(map_id):
    """MI_ name -> its full object path, for the map's own terrain materials (and every area's, for shared ones)"""
    root = config.LEGACY / 'Carrot4/Content/Carrot4/Terrain'
    out = {}
    for f in root.rglob('MI_*.uasset'):
        rel = '/Game/' + f.relative_to(config.LEGACY / 'Carrot4/Content').with_suffix('').as_posix()
        out.setdefault(f.stem, rel + '.' + f.stem)
    return out


def _tag_of(name):
    s = name.lower()
    for k, t in (('grass', 'Grass'), ('lawn', 'Grass'), ('moss', 'Grass'), ('sand', 'Sand'), ('stone', 'Stone'), ('rock', 'Stone'), ('cobble', 'Stone'),
                 ('concrete', 'Stone'), ('tile', 'Stone'), ('wood', 'Wood'), ('plank', 'Wood'), ('metal', 'Metal'), ('ice', 'Ice'), ('snow', 'Snow'),
                 ('mud', 'Mud'), ('leaf', 'Leaf'), ('carpet', 'Carpet')):
        if k in s:
            return t
    return 'Soil'


SUB = 5                           # the fine measure: 5 samples per grid step (5 cm at 25 cm) find Nintendo's edges
NEAR = 15.0                       # cm: a collision point this close to Nintendo's ground models is ground (else it belongs to an object on it)


def _collision_mesh(g):
    """(world points, triangles) of a cooked collision piece, in the cooked vertex order (groundsculpt._physx moves the same points)"""
    from . import groundsculpt as GS
    d = (config.LEGACY / 'Carrot4/Content' / (g['mesh'][len('/Game/'):] + '.uexp')).read_bytes()
    o = d.find(b'NXS\x01MESH')
    if o < 0:
        return None, None
    ver, mid, flags, nv, nt = struct.unpack_from('<5I', d, o + 8)
    vo = o + 28
    V = np.frombuffer(d[vo:vo + 12 * nv], '<f4').reshape(-1, 3).astype(np.float64)
    isz = 1 if flags & 4 else 2 if flags & 8 else 4
    io = vo + 12 * nv
    I = np.frombuffer(d[io:io + 3 * nt * isz], {1: 'u1', 2: '<u2', 4: '<u4'}[isz]).reshape(-1, 3).astype(np.int64)
    M = GS._mat(g['m'])
    return V @ M[:3, :3].T + M[:3, 3], I


def _surface_points(T, step):
    """points every <step> cm over the triangles (barycentric grid per triangle)"""
    e = np.max(np.stack([np.linalg.norm(T[:, 1] - T[:, 0], axis=1), np.linalg.norm(T[:, 2] - T[:, 1], axis=1),
                         np.linalg.norm(T[:, 0] - T[:, 2], axis=1)]), axis=0)
    k = np.clip(np.ceil(e / step), 1, 300).astype(np.int64)
    out = []
    for kk in np.unique(k):
        a, b = np.meshgrid(np.arange(kk + 1), np.arange(kk + 1), indexing='ij')
        m = (a + b) <= kk
        w = np.stack([a[m], b[m], kk - a[m] - b[m]], 1).astype(np.float64) / kk
        Ts = T[k == kk]
        out.append(np.einsum('pw,twc->tpc', w, Ts).reshape(-1, 3))
    return np.concatenate(out).astype(np.float32) if out else np.zeros((0, 3), np.float32)


def walk_collision(proj):
    """every walkable / wall collision piece of the map: the walking collision (MC_Terrain_MRG), Grounds pieces and every *_G / *_W piece"""
    from . import mapgeom as MG, groundsculpt as GS
    map_id = proj.get('baseMap') or (proj.get('slot') or {}).get('map')
    mode = (proj.get('slot') or {}).get('mode')
    return [g for g in MG.map_geometry(map_id, mode) if isinstance(g, dict) and g.get('kind') == 'collision' and not re.search(r'_Air$', g['mesh'], re.I)
            and (GS.is_ground(g['mesh']) or re.search(r'_(G|W)$', g['mesh'].split('/')[-1]))]


def own_terrain(pkg, map_id):
    """a package of this area's own terrain (only those may be rewritten: stg_ gimmick / object collision is shared by every level of the game)"""
    a = re.search(r'(Area\d+)', map_id or '')
    return bool(a) and '/Terrain/Area/%s/' % a.group(1) in pkg


def ground_split(proj, log=print):
    """Nintendo's collision also holds objects standing on the ground (the walking collision MC_Terrain_MRG has planters, boards, stones ...;
    user 2026-12-06: 'Figure out which parts are real ground and which are objects placed on it'). A collision triangle is ground when all 3
    of its points lie on the ground models (_ground_pieces, within NEAR cm); the rest is an object's. Every walkable collision piece is split
    (a rock's walkable top under a converted '_Soft' top is ground too). A package placed several times sinks a point only when it is ground
    in every placement (the in-place rewrite changes the package).
    -> {package: ([world points per placement], triangles, ground triangle mask, sink point mask)}; a point sinks only when every triangle
    using it is ground"""
    from scipy.spatial import cKDTree
    map_id, pieces = _ground_pieces(proj)
    Vt, _ = _visual_tris(pieces)
    if not len(Vt):
        return {}
    tree = cKDTree(_surface_points(Vt, 8.0))
    lo, hi = Vt.reshape(-1, 3).min(0) - NEAR, Vt.reshape(-1, 3).max(0) + NEAR
    out = {}
    for g in walk_collision(proj):
        if not own_terrain(g['mesh'], map_id):
            continue                                                      # shared game pieces stay whole (they go to the Pikmin floor bake as they are)
        try:
            W, I = _collision_mesh(g)
        except Exception:
            W = None
        if W is None or not len(I):
            continue
        if (W.max(0) < lo).any() or (W.min(0) > hi).any():
            on = np.zeros(len(W), bool)
        else:
            dist, _ = tree.query(W, distance_upper_bound=NEAR + 6.0)
            on = dist <= NEAR + 4.0
        gt = on[I].all(1)
        if g['mesh'] in out:
            Ws, I0, gt0, _ = out[g['mesh']]
            Ws.append(W); gt = gt & gt0
        else:
            Ws = [W]
        obj = np.zeros(len(W), bool)
        obj[I[~gt].ravel()] = True
        out[g['mesh']] = (Ws, I, gt, ~obj & np.isin(np.arange(len(W)), I[gt].ravel()))
    moved = {k: v for k, v in out.items() if v[2].any()}
    for k, (Ws, I, gt, _) in sorted(moved.items(), key=lambda kv: -int(kv[1][2].sum()))[:8]:
        log('  %s: %d of %d collision triangles are ground, %d belong to objects (they stay)' % (k.split('/')[-1], int(gt.sum()), len(I), int((~gt).sum())))
    if len(moved) > 8:
        log('  ... + %d more collision pieces with ground in them' % (len(moved) - 8))
    return out


def _snap_edges(h, Hf, Mf, cell, sub):
    """sharp edges like Nintendo's (user 2026-12-06: 'make it exact accurate with sharp edges like the real ground it was'): a grid point next to
    a step slides sideways onto the step's exact top edge (upper side) or foot (lower side), measured on the fine raster, square to the face.
    -> (offx, offy, h, material index) with h / material at the moved spot; points in a step zone that need no move get 0.01 cm (they are
    then 'own' moves, so the editor's automatic cliff rounding leaves Nintendo's shape alone there)"""
    n = h.shape[0]; fc = cell / sub; nf = Hf.shape[0]
    offx, offy = np.zeros((n, n)), np.zeros((n, n))
    h2 = h.copy(); M2 = Mf[::sub, ::sub].copy()
    D8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    P = np.pad(h, 1, constant_values=np.nan)
    dh = np.stack([P[1 + a:n + 1 + a, 1 + b:n + 1 + b] - h for a, b in D8])               # neighbour - me
    ln = np.array([math.hypot(a, b) for a, b in D8])[:, None, None] * cell
    s = dh / ln
    zone = np.nan_to_num(np.abs(dh), nan=0.0).max(0) > 0.8 * cell
    cand = np.argwhere(np.nan_to_num(np.abs(s), nan=0.0).max(0) > 0.5)
    cap = 0.75 * cell
    moved = 0

    def fz(I, J):
        return Hf[I, J] if 0 <= I < nf and 0 <= J < nf else np.nan

    for i, j in cand:
        sd = np.nan_to_num(s[:, i, j], nan=0.0)
        kd, ku = int(np.argmin(sd)), int(np.argmax(sd))
        up = -sd[kd] >= sd[ku]                                            # biggest drop -> I am on top (rim), else at the foot
        k = kd if up else ku
        di, dj = D8[k]
        I0, J0 = i * sub, j * sub
        z0 = Hf[I0, J0]
        if not np.isfinite(z0):
            continue
        L = fc * math.hypot(di, dj)
        zb = fz(I0 - di, J0 - dj)
        sl = (z0 - zb) / L if np.isfinite(zb) else 0.0                    # slope of my own side, toward the step
        sl = float(np.clip(sl, -1.0, 1.0))
        tol = max(2.0, 0.12 * L)
        prev_dev, edge = 0.0, None
        for t in range(1, sub * max(abs(di), abs(dj)) + 1):
            z = fz(I0 + t * di, J0 + t * dj)
            if not np.isfinite(z):
                break
            dev = (z0 + sl * t * L - z) if up else (z - z0 - sl * t * L)     # how far the ground leaves my side's plane (down at a rim, up at a foot)
            if dev > tol:
                f = (tol - prev_dev) / max(1e-6, dev - prev_dev)
                edge = (t - 1 + float(np.clip(f, 0, 1)))
                break
            prev_dev = dev
        if edge is None or edge * L < 0.5:
            continue
        ex, ey = edge * L * dj / math.hypot(di, dj), edge * L * di / math.hypot(di, dj)     # [row = y, column = x]
        It, Jt = I0 + int(math.ceil(edge)) * di, J0 + int(math.ceil(edge)) * dj         # the face just past the edge: its downhill direction
        gx = (fz(It, Jt + 1) - fz(It, Jt - 1)) / (2 * fc); gy = (fz(It + 1, Jt) - fz(It - 1, Jt)) / (2 * fc)
        mx, my = ex, ey
        if np.isfinite(gx) and np.isfinite(gy) and math.hypot(gx, gy) > 0.3:
            ux, uy = (-gx, -gy) if up else (gx, gy)
            r = math.hypot(ux, uy); ux, uy = ux / r, uy / r
            dpr = ex * ux + ey * uy                                       # square onto the edge line through the found spot
            if dpr > 0.5:
                mx, my = dpr * ux, dpr * uy
        r = math.hypot(mx, my)
        if r > cap:
            mx, my = mx * cap / r, my * cap / r
        offx[i, j], offy[i, j] = mx, my
        Ie, Je = int(round(I0 + my / fc)), int(round(J0 + mx / fc))
        ze = fz(Ie, Je)
        h2[i, j] = z0 + sl * math.hypot(mx, my) if not np.isfinite(ze) or abs(ze - (z0 + sl * math.hypot(mx, my))) > tol else ze
        if 0 <= Ie < nf and 0 <= Je < nf and Mf[Ie, Je] >= 0:
            M2[i, j] = Mf[Ie, Je]
        moved += 1
    tiny = zone & (offx == 0) & (offy == 0)
    offx[tiny] = 0.01
    return offx, offy, h2, M2, moved


def measure(proj, log=print):
    """-> dict(n, cell, origin, h, offx, offy, holes, layers, splat (n x n x 8 u8), hide). Heights and paint come ONLY from Nintendo's ground
    models (G_Ground / Hills: every material on them is a ground material); the walking collision is not measured - it also holds objects"""
    map_id, pieces = _ground_pieces(proj, log)
    if not pieces:
        raise RuntimeError('no Nintendo ground models found in %s (only overworld areas have them)' % map_id)
    Vt, Vm = _visual_tris([g for g in pieces if not MASK.search(g['mesh'])])
    keep = np.array([not NO_PAINT.search(x or '') for x in Vm], bool) if len(Vm) else np.zeros(0, bool)
    Vt, Vm = Vt[keep], Vm[keep]
    if not len(Vt):
        raise RuntimeError('the ground models of %s could not be read' % map_id)
    allxy = Vt.reshape(-1, 3)[:, :2]
    lo, hi = allxy.min(0), allxy.max(0)
    ext = float(max(hi - lo))
    cell = 25.0                                                          # as fine as fits (sharp edges); 50+ on big areas
    while math.ceil(ext / cell) + 4 > MAX_N:
        cell += 25.0
    n = int(math.ceil(ext / cell)) + 3
    n = 128 * int(math.ceil((n - 1) / 128.0)) + 1                       # 129, 257, 385 ...: the build cuts the ground into chunks of 128 cells
    cx, cy = (lo + hi) / 2
    x0, y0 = cx - (n - 1) * cell / 2, cy - (n - 1) * cell / 2
    nf = (n - 1) * SUB + 1
    log('  measuring %d Nintendo ground models (%d triangles): %.0f x %.0f m, grid %d x %d at %.0f cm, edges measured every %.0f cm'
        % (len({g['mesh'] for g in pieces if g.get('kind') != 'collision'}), len(Vt), (hi - lo)[0] / 100, (hi - lo)[1] / 100, n, n, cell, cell / SUB))
    names = sorted(set(Vm.tolist()))
    idx = {m: i for i, m in enumerate(names)}
    Hf, Mf = _raster(Vt, x0, y0, cell / SUB, nf, np.array([idx[m] for m in Vm], np.int64))
    Hf, Mf = Hf.T.copy(), Mf.T.copy()                                   # the editor's grid is [row = y, column = x] (terrainview.cellAt)
    h = Hf[::SUB, ::SUB].copy()
    offx, offy, h, Mi, moved = _snap_edges(h, Hf, Mf, cell, SUB)
    from .geometry import unfold_offsets                                 # the build's + editor's fold guard: no triangle turned over
    bx, by = offx.copy(), offy.copy()
    left = unfold_offsets(offx, offy, cell, h=h)
    fc = cell / SUB
    for i, j in np.argwhere((offx != bx) | (offy != by)):               # a move pulled back: the height of where the point is now
        I, J = int(round(i * SUB + offy[i, j] / fc)), int(round(j * SUB + offx[i, j] / fc))
        if 0 <= I < nf and 0 <= J < nf and np.isfinite(Hf[I, J]):
            h[i, j] = Hf[I, J]
    del Hf, Mf
    log('  sharp edges: %d grid points slid onto the exact top or foot of Nintendo\'s steps (%d pulled back part way: a triangle would turn over%s)'
        % (moved, int(((offx != bx) | (offy != by)).sum()), ', %d left' % left if left else ''))
    holes = ~np.isfinite(h)
    # paint: the 8 most used materials (on points with ground); the rest go to the most used one
    cnt = np.bincount(Mi[(Mi >= 0) & ~holes].ravel(), minlength=len(names)) if len(names) else np.zeros(0, int)
    order = [int(i) for i in np.argsort(-cnt) if cnt[i] > 0][:8] or [0]
    paths = _material_paths(map_id)
    layers, lmap = [], np.zeros(max(1, len(names)), np.int64)
    for li, mi in enumerate(order):
        nm = names[mi] if names else 'Ground'
        tag = _tag_of(nm)
        layers.append({'name': re.sub(r'^MI_(stg_)?', '', nm)[:28] or 'Ground', 'material': tag.lower(), 'color': '#7a5c3b', 'tag': tag,
                       **({'gameMaterial': paths[nm]} if nm in paths else {})})
        lmap[mi] = li
    while len(layers) < 8:                                                # the editor always has 8 layers: unused ones keep its plain colours
        layers.append({'name': 'unused %d' % (len(layers) + 1), 'material': 'soil', 'color': '#7a5c3b', 'tag': 'Soil'})
    lay = np.where(Mi >= 0, lmap[np.clip(Mi, 0, len(lmap) - 1)], 0)
    lay = np.where(np.isin(Mi, order), lay, 0)
    splat = np.zeros((n, n, 8), np.uint8)
    splat[np.arange(n)[:, None], np.arange(n)[None, :], lay] = 255
    # holes in the middle of the ground (a gap between two models): filled from the neighbours, only the outside stays open
    if holes.any():
        from scipy import ndimage
        lab, nl = ndimage.label(holes)
        edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])).tolist()) - {0}
        inner = holes & ~np.isin(lab, list(edge))
        if inner.any():
            dist, (ii, jj) = ndimage.distance_transform_edt(holes, return_indices=True)
            h = np.where(inner, h[ii, jj], h)
            holes = holes & ~inner
    h = np.where(holes, np.nanmin(np.where(holes, np.nan, h)) if (~holes).any() else 0.0, h)
    offx[holes] = 0.0; offy[holes] = 0.0
    used = [(names[mi] if names else 'Ground', int(cnt[mi]) if len(cnt) else 0) for mi in order]
    log('  paint layers from Nintendo\'s materials: ' + ', '.join('%s (%d %%)' % (re.sub(r'^MI_(stg_)?', '', a), round(100 * b / max(1, cnt.sum()))) for a, b in used))
    return {'n': n, 'cell': cell, 'origin': [float(x0), float(y0)], 'h': h.astype(np.float32), 'offx': offx, 'offy': offy, 'holes': holes,
            'layers': layers, 'splat': splat, 'hide': sorted({g['mesh'] for g in pieces}), 'map': map_id, 'points': int((~holes).sum()), 'edges': moved}


def convert(project, log=print):
    proj = P.load_json(project)
    if not (proj.get('slot') or {}).get('edit'):
        raise RuntimeError('only a game map you edit can be converted (your own maps already have moldable ground)')
    P.make_snapshot(project, 'before-moldable-ground')
    m = measure(proj, log)
    n = m['n']
    h = m['h'].astype(np.float64)
    gs = proj.get('groundSculpt') or {}
    if gs.get('d'):                                                      # the brush pushes made on Nintendo's ground stay
        from . import groundsculpt as GS
        F = GS.Field(gs)
        gx = m['origin'][0] + np.arange(n)[None, :] * m['cell']; gy = m['origin'][1] + np.arange(n)[:, None] * m['cell']      # [row = y, column = x]
        h = h + F.dz(np.broadcast_to(gx, (n, n)), np.broadcast_to(gy, (n, n)))
        log('  your earlier pushes of the ground are kept (%d brush cells)' % len(gs['d']))
    from . import terrain as T
    d = P._dir(project)
    # height grid as the editor stores it: [i, j] = (x = origin x + i * cell, y = origin y + j * cell) like project.create / load_height
    (d / 'terrain/height.f32').write_bytes(T.serialize(h.astype(np.float32)))
    (d / 'terrain/holes.u8').write_bytes(m['holes'].astype(np.uint8).tobytes())
    (d / 'terrain/tags.u8').write_bytes(np.zeros(n * n, np.uint8).tobytes())
    (d / 'terrain/offset.f32').write_bytes(np.concatenate([np.ravel(m['offx']), np.ravel(m['offy'])]).astype(np.float32).tobytes())   # the sharp edges
    (d / 'terrain/splat0.rgba').write_bytes(m['splat'][:, :, :4].tobytes())
    (d / 'terrain/splat1.rgba').write_bytes(m['splat'][:, :, 4:].tobytes())
    zmin, zmax = float(np.nanmin(h)), float(np.nanmax(h))
    proj['terrain'] = {'n': n, 'cell': m['cell'], 'origin': m['origin'], 'zmin': min(-2000.0, zmin - 500), 'zmax': max(6000.0, zmax + 500)}
    proj['layers'] = m['layers']
    proj['groundOwn'] = {'from': m['map'], 'at': time.strftime('%F %T'), 'hide': m['hide'], 'cell': m['cell']}
    proj.pop('groundSculpt', None)
    P.save_json(project, proj)
    log('  done: %d x %d grid, %d points of ground, %d on Nintendo\'s step edges; %d Nintendo ground models will be hidden in the game'
        % (n, n, m['points'], m['edges'], len(m['hide'])))
    return {'n': n, 'cell': m['cell'], 'layers': [l['name'] for l in m['layers'] if not l['name'].startswith('unused')], 'hide': len(m['hide'])}


def revert(project, log=print):
    """back to Nintendo's ground: the own grid is hidden again (its files stay, so converting again starts fresh from Nintendo's)"""
    proj = P.load_json(project)
    if not proj.get('groundOwn'):
        return {'ok': True}
    P.make_snapshot(project, 'before-nintendo-ground-back')
    proj.pop('groundOwn', None)
    proj['terrain']['hidden'] = True
    P.save_json(project, proj)
    log('  Nintendo\'s ground is back; the moldable ground is put away (a snapshot keeps it)')
    return {'ok': True}


# ------------------------------------------------------------------------------------------------ build (edit maps with groundOwn)
def nav_scenery(proj, slot, mod, fbx_dir, work, log):
    """Nintendo's other collision of the map (every collision triangle that is not ground: rocks, walls, houses, fences, planters ...), joined
    in world space into one mesh and imported for the Pikmin floor bake only (it is not put into any level). -> extra bake actors"""
    from . import groundsculpt as GS, gamemeshes as GM, meshio, cookbridge
    split = ground_split(proj, lambda *_: None)
    cols = [g for g in walk_collision(proj) if g['mesh'] not in split and not GS.is_ground(g['mesh'])]     # unreadable cooked data: the model data
    glbs = GM.export_glbs(sorted({g['mesh'] for g in cols}))
    V, F, off, used = [], [], 0, 0
    for g in cols:
        f = glbs.get(g['mesh'])
        if not f:
            continue
        try:
            m = meshio.read_glb(open(f, 'rb').read(), g['mesh'])
        except Exception:
            continue
        M = GS._mat(g['m'])
        W = m.verts.astype(np.float64) @ M[:3, :3].T + M[:3, 3]
        fc = m.faces.astype(np.int64)
        if np.linalg.det(M[:3, :3]) < 0:                                       # a mirrored copy: keep the faces pointing out
            fc = fc[:, [0, 2, 1]]
        V.append(W); F.append(fc + off); off += len(W); used += 1
    kept = 0
    for pkg, (Ws, I, gt, _) in split.items():
        if not (~gt).any():
            continue
        for W in Ws:
            fc = I[~gt][:, [0, 2, 1]]                                           # cooked winding is the other way round than the model data
            V.append(W); F.append(fc + off); off += len(W); kept += len(fc)  # (measured: brick _G pieces)
        used += 1
    if not V:
        log('  Pikmin floor: no other collision of Nintendo\'s found (only your ground is baked)')
        return []
    mesh = meshio.Mesh(np.concatenate(V).astype(np.float32), np.concatenate(F).astype(np.int32), name='NavNintendo')
    mesh.compute_normals()
    fb = fbx_dir / 'NavNintendo.fbx'
    meshio.write_fbx_ascii(mesh, fb)
    dest = '/Game/Carrot4/Maps/Custom/%s/Nav' % mod
    r = cookbridge.run_script('import_meshes.py', {'meshes': [{'name': mod + '_NavNintendo', 'fbx': str(fb), 'dest': dest, 'materials': [], 'collision': 'complex',
                                                               'nav': True, 'lods': 0}], 'stub_meshes': []}, work, log, 'navnintendo_' + mod)
    if r.get('errors'):
        log('  Pikmin floor: Nintendo\'s collision could not be imported (%s) - only your ground is baked' % r['errors'][0].splitlines()[0]); return []
    log('  Pikmin floor: baked over your ground + %d collision pieces of Nintendo\'s objects (%d triangles)' % (used, len(mesh.faces)))
    return [{'label': 'NavNintendo', 'mesh': dest + '/' + mod + '_NavNintendo', 'role': 'collision', 'kind': 'wall'}]


class SinkField:
    """the brush field that moves everything down by SINK (groundsculpt's in-place rewrite of the game's packages)"""
    empty = False
    box = (np.array([-1e9, -1e9]), np.array([1e9, 1e9]))

    def dz(self, x, y):
        return np.full(np.broadcast(np.asarray(x), np.asarray(y)).shape, SINK)

    def slope(self, x, y, e=5.0):
        z = np.zeros(np.broadcast(np.asarray(x), np.asarray(y)).shape)
        return z, z


def sink(proj, slot, stage, log):
    """Nintendo's ground models (play ground, hills, their edge overlays) + the walking collision, 1 km down: out of sight, nothing to walk on"""
    from . import mapgeom as MG, groundsculpt as GS
    hide = set((proj.get('groundOwn') or {}).get('hide') or [])
    map_id = proj.get('baseMap') or slot
    pieces = [g for g in MG.map_geometry(map_id, (proj.get('slot') or {}).get('mode')) if isinstance(g, dict) and g.get('mesh') in hide and g.get('kind') != 'collision']
    F = SinkField()
    split = ground_split(proj, log)                                       # the collision: only its ground triangles go down
    done, seen, cols = 0, set(), 0
    wc = {x['mesh']: x for x in walk_collision(proj)}
    for pkg, (Ws, I, gt, mask) in split.items():
        if not mask.any():
            continue
        g = wc[pkg]
        src = config.LEGACY / 'Carrot4/Content' / (pkg[len('/Game/'):] + '.uexp')
        d = bytearray(src.read_bytes())
        try:
            GS._physx(d, F, GS._mat(g['m']), lambda *a: None, dzv=lambda W, mask=mask: np.where(mask, SINK, 0.0) if len(W) == len(mask) else np.zeros(len(W)))
        except Exception as ex:
            log('    WARNING: %s collision not lowered (%s)' % (pkg.split('/')[-1], ex)); continue
        dst = stage / 'Carrot4/Content' / (pkg[len('/Game/'):] + '.uexp')
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(bytes(d))
        dst.with_suffix('.uasset').write_bytes(src.with_suffix('.uasset').read_bytes())
        cols += 1
    for g in pieces:
        pkg = g['mesh']
        if pkg in seen:
            continue
        seen.add(pkg)
        src = config.LEGACY / 'Carrot4/Content' / (pkg[len('/Game/'):] + '.uexp')
        if not src.exists():
            continue
        d = bytearray(src.read_bytes())
        M = GS._mat(g['m'])
        try:
            nb, big, lo0, hi0, lo1, hi1 = GS._push_positions(d, F, M)
            if lo0 is not None:
                GS._patch_bounds(d, lo0, hi0, lo1, hi1)
        except Exception as ex:
            log('    WARNING: %s not hidden (%s)' % (pkg.split('/')[-1], ex)); continue
        dst = stage / 'Carrot4/Content' / (pkg[len('/Game/'):] + '.uexp')
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(bytes(d))
        dst.with_suffix('.uasset').write_bytes(src.with_suffix('.uasset').read_bytes())
        done += 1
    hide = {m for m in hide if not m.split('/')[-1].startswith('COL_')}
    log('  Nintendo\'s ground hidden: %d of %d models + the ground part of %d collision pieces moved 1 km down (scenery, plants, objects and their collision stay)' % (done, len(hide), cols))
    return done


def carry_game_links(proj, slot, stage, log):
    """Nintendo's own paths (jump-downs, climbs, flights, Oatchi jumps ...) of every navmesh, from the game's baked data into the newly baked one
    (a fresh bake has none); the ones you switched off or moved (Pikmin paths mode) are left to the waypoint step like before"""
    from p4kit.uasset import Package
    from . import navtiles as NT
    base = slot.rstrip('/').split('/')[-1]
    rel = 'Carrot4/Content/Carrot4/Maps/%s/%s_P.umap' % (slot, base)
    if not (stage / rel).exists():
        return {}
    van = {str(e['name']): e['body'].tail for e in Package.load(config.LEGACY / rel).parse_exports().exports
           if str(e['name']).startswith('RecastNavMesh') and e['body'].raw is None}
    pkg = Package.load(stage / rel).parse_exports()
    areas = NT.area_table(slot)
    gle = [g for g in proj.get('gameLinkEdits') or [] if g.get('a0') and g.get('b0')]
    near = lambda p, q: math.dist(p, q) < 45.0
    out = {}
    for e in pkg.exports:
        nm = str(e['name'])
        if not nm.startswith('RecastNavMesh') or e['body'].raw is not None or not van.get(nm) or not areas.get(nm):
            continue
        inv = {v: k for k, v in areas[nm].items()}                       # the baked data holds the area's id, the writer wants its class
        want = [dict(l, area=inv.get(l['area'], 'NavArea_Default'), rad=30.0, snapHeight=60.0) for l in NT.links(van[nm])
                if not any(near(l['a'], g['a0']) and near(l['b'], g['b0']) for g in gle)]
        new, r = NT.add_links(e['body'].tail, want, areas[nm])
        e['body'].tail = new
        out[nm] = r['placed']
        log('  Nintendo\'s paths -> %s: %d of %d back in the new floor' % (nm.split('-')[-1], r['placed'], len(want)))
    pkg.save(stage / rel)
    return out
