"""Ground doctor (user 2026-10-29: "I dont want quick fixes i want a program that systematiclly can look for these flaws and fix them").

Looks for the flaws of our own ground on exactly the mesh the build sends to the game (geometry.terrain_mesh: the heights, the cut of every
cell, every sideways move, the paint pieces, the texture mapping), lists each with its place and size, and (fixers, step 2) repairs them and
measures again.

Checks (all distances in cm, places in the map's own coordinates = the editor's):
  fold     a triangle the sideways moves turned over or squeezed to (almost) nothing
  fin      a steep face whose triangle turns away from the wall's real direction (ridges on a wall, user screenshot 2026-10-28)
  tooth    a wall's rim or foot point off the smooth line through its neighbours (a zigzag edge seen from above)
  spike    a paint border on a wall that runs up and down instead of along the wall (paint teeth, user screenshot 2026-10-28)
  ptooth   a paint border (any ground) that zigzags seen from above (where a wall's paint meets the floor's), from 1 cm
  pspeck   paint thinner than 1.5 grid steps as the game draws it (5 cm raster of the cut), on flatter ground: lone specks, thin spikes
  pflip    on flatter ground a paint shown that is not the one painted there (a wall's height lines reaching onto the flat)
  stretch  a steep triangle whose texture is pulled out of shape
  shading  a triangle whose corner normals point away from its own face (dark slivers, sudden light changes)
  crack    a gap between two terrain pieces

Run:  python3 -m backend.grounddoctor <project> [--json out.json]      the report
      python3 -m backend.grounddoctor <project> --try                   fixes tried and measured, nothing written
      python3 -m backend.grounddoctor <project> --fix                   the kept fixes written (an editor snapshot first)
"""
import json, math, sys, time
import numpy as np
from . import geometry as G, meshio, project as P

BUCKET = 200.0             # cm: findings are grouped per 2 x 2 m
FIN_DEG = 30.0             # a steep triangle turned more than this from the wall's direction is a fin
TOOTH_CM = 1.0             # a crease point (flat ground meets a wall) further than this off the smooth curve through its neighbours is a tooth (user 2026-10-29: 'Count teeth of 1cm and fix them')
SPIKE_RATIO, SPIKE_CM = 2.5, 80.0   # a wall paint border going up and down: its vertical travel / its height range, and at least this much travel
PAINT_TOOTH_CM = 1.0       # a paint border point further than this off the smooth curve through its neighbours (user 2026-10-29: 1 cm)
EDGE_CELLS = 4             # the teeth checks leave out the map's outer 4 grid steps (its edge stays put; not ground you play on)
PSPECK_CELLS = 1.5         # paint thinner than this (grid steps) is a spike / speck
STRETCH = 3.0              # texture pulled more than 3 : 1 out of shape
SHADE_DOT = 0.2            # a corner normal pointing more than ~78 deg away from its face
KINDS = ('fold', 'fin', 'tooth', 'spike', 'ptooth', 'pspeck', 'pflip', 'stretch', 'shading', 'crack')
LABEL = {'fold': 'folded triangles', 'fin': 'fins on walls', 'tooth': 'teeth on wall edges', 'spike': 'paint spikes on walls', 'ptooth': 'zigzag paint borders', 'pspeck': 'paint specks and thin spikes', 'pflip': 'paint shown wrong on flat ground',
         'stretch': 'stretched texture', 'shading': 'shading jumps', 'crack': 'cracks between ground pieces'}


def _group(kind, pts, vals, unit, origin_z=None):
    """findings per 2 x 2 m: pts N x 3 (x, y, z), vals N (the size of each flaw unit); returns [{kind, x, y, z, count, worst, unit}]"""
    if len(pts) == 0:
        return []
    pts = np.asarray(pts, np.float64); vals = np.asarray(vals, np.float64)
    key = np.floor(pts[:, 0] / BUCKET).astype(np.int64) * 1000003 + np.floor(pts[:, 1] / BUCKET).astype(np.int64)
    out = []
    for k in np.unique(key):
        m = key == k; q = pts[m]; v = vals[m]; w = int(np.argmax(v))
        out.append({'kind': kind, 'x': round(float(q[w, 0]), 1), 'y': round(float(q[w, 1]), 1), 'z': round(float(q[w, 2]), 1),
                    'count': int(m.sum()), 'worst': round(float(v.max()), 1), 'unit': unit})
    return out


def _grid_positions(TM):
    n, cell, (ox, oy), h = TM['n'], TM['cell'], TM['origin'], np.asarray(TM['h'], np.float64)
    rx, ry = TM['rim'] if TM['rim'] is not None else (np.zeros((n, n)), np.zeros((n, n)))
    X = ox + np.arange(n)[None, :] * cell + rx; Y = oy + np.arange(n)[:, None] * cell + ry
    return X, Y, h


def _cell_triangles(TM):
    """both triangles of every cell with the build's cut: corner arrays (n-1 x n-1 x 3 x 3) for the first and the second triangle"""
    X, Y, h = _grid_positions(TM)
    Pp = np.stack([X, Y, h], -1)
    a, b, c, d = Pp[:-1, :-1], Pp[:-1, 1:], Pp[1:, :-1], Pp[1:, 1:]
    alt = meshio.best_diagonal(h)[..., None, None]
    T1 = np.where(alt, np.stack([a, c, d], -2), np.stack([a, c, b], -2))
    T2 = np.where(alt, np.stack([a, d, b], -2), np.stack([b, c, d], -2))
    return T1, T2


def _off_curve(Q, k, nb):
    """how far point k lies off the smooth curve through its neighbours nb (2D points Q): the neighbours' main direction, then a parabola
    d = a + b t + c t^2 across it (a smooth curved edge is 0, only a zigzag is left); returns (signed distance, unit normal) or None for a corner"""
    P_ = Q[nb]; c0 = P_.mean(0); A = P_ - c0; ev, vec = np.linalg.eigh(A.T @ A)
    if ev[1] <= 1e-9 or ev[0] / ev[1] > 0.12:
        return None                                                         # a corner: no single direction
    u, nv = vec[:, 1], vec[:, 0]
    t = A @ u; d = A @ nv
    if len(nb) >= 6:
        co = np.polyfit(t, d, 2)
    else:
        co = np.array([0.0, 0.0, d.mean()])
    tk = (Q[k] - c0) @ u; dk = (Q[k] - c0) @ nv
    return dk - np.polyval(co, tk), nv


def _pos_ids(V):
    """one id per place (to 0.01 mm: a paint cut can land 0.2 mm from a corner - 1 mm merged them and showed false cracks): the mesh splits
    corners at hard edges (meshio.crease_split), so neighbours are found by where they are"""
    q = np.round(np.asarray(V, np.float64) * 1000).astype(np.int64)
    _, ids = np.unique(q, axis=0, return_inverse=True)
    return ids.ravel()


def _edge_pairs(V, F):
    """(edges by place n x 2 sorted, first triangle, second triangle) of every edge two triangles share, and the open edges (one triangle)"""
    pid = _pos_ids(V); G_ = pid[F]
    E = np.sort(np.concatenate([G_[:, [0, 1]], G_[:, [1, 2]], G_[:, [2, 0]]]), 1); T = np.tile(np.arange(len(F)), 3)
    Ev = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    order = np.lexsort((E[:, 1], E[:, 0])); E, T, Ev = E[order], T[order], Ev[order]
    same = np.r_[(E[1:] == E[:-1]).all(1), False]
    k = np.where(same[:-1])[0]
    single = np.ones(len(E), bool); single[k] = False; single[k + 1] = False
    return Ev[k], T[k], T[k + 1], Ev[single]


def _per_cell(TM, pts, vals):
    """one entry per grid cell (the worst there): the paint cuts split triangles, counting pieces would make a paint change look like more flaws"""
    if not len(pts):
        return pts, vals
    cell, (ox, oy) = TM['cell'], TM['origin']
    key = np.floor((pts[:, 1] - oy) / cell).astype(np.int64) * 100003 + np.floor((pts[:, 0] - ox) / cell).astype(np.int64)
    order = np.lexsort((-vals, key)); key, pts, vals = key[order], pts[order], vals[order]
    first = np.r_[True, key[1:] != key[:-1]]
    return pts[first], vals[first]


def check_folds(TM):
    rx, ry = TM['rim'] if TM['rim'] is not None else (np.zeros((TM['n'],) * 2),) * 2
    f1, f2 = G.folded_triangles(np.asarray(rx, np.float64), np.asarray(ry, np.float64), TM['cell'], TM['h'])
    T1, T2 = _cell_triangles(TM)
    pts = np.concatenate([T1[f1].mean(1), T2[f2].mean(1)]) if (f1.any() or f2.any()) else np.zeros((0, 3))
    return _group('fold', pts, np.ones(len(pts)), 'triangles')


def check_fins(TM, deg=FIN_DEG, raw=False):
    """steep triangles (normal under 53 deg from level) whose facing differs from the wall's real direction (the slope of the heights blurred
    over 1.5 grid steps) by more than `deg`"""
    from scipy import ndimage
    cell = TM['cell']; h = np.asarray(TM['h'], np.float64)
    hs = ndimage.gaussian_filter(h, 1.5, mode='nearest')
    gy, gx = np.gradient(hs, cell)                                          # d/di (y), d/dj (x)
    gcx = (gx[:-1, :-1] + gx[1:, 1:] + gx[:-1, 1:] + gx[1:, :-1]) / 4; gcy = (gy[:-1, :-1] + gy[1:, 1:] + gy[:-1, 1:] + gy[1:, :-1]) / 4
    gl = np.hypot(gcx, gcy)
    pts, vals = [], []
    for T in _cell_triangles(TM):
        nr = np.cross(T[..., 1, :] - T[..., 0, :], T[..., 2, :] - T[..., 0, :]); ln = np.linalg.norm(nr, axis=-1)
        steep = (ln > 1e-6) & (np.abs(nr[..., 2]) < 0.6 * np.maximum(ln, 1e-9)) & (gl > 0.5)          # and a real wall under it (blurred slope > 27 deg)
        hz = nr[..., :2]; hl = np.maximum(np.linalg.norm(hz, axis=-1), 1e-9)
        cosang = np.abs(hz[..., 0] * gcx + hz[..., 1] * gcy) / (hl * np.maximum(gl, 1e-9))
        ang = np.degrees(np.arccos(np.clip(cosang, 0, 1)))
        m = steep & (ang > deg)
        pts.append(T[m].mean(1)); vals.append(ang[m])
    if raw:
        return np.concatenate(pts), np.concatenate(vals)
    return _group('fin', np.concatenate(pts), np.concatenate(vals), 'deg')


def check_teeth(TM, tol=TOOTH_CM, raw=False, reach=6.0, moves=None):
    """the edges you see on a wall: points where flat ground (normal within 32 deg of up) meets a steep face (more than 53 deg) in the final
    mesh - the top crease (the face lies below) and the foot crease (above), each against the line through the crease points of its kind
    within `reach` grid steps; further off than `tol` cm is a tooth (a zigzag edge seen from above). Corners (no single line) are left out."""
    from scipy.spatial import cKDTree
    n, cell = TM['n'], TM['cell']
    X, Y, h = _grid_positions(TM)
    idx = np.arange(n * n).reshape(n, n)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    alt = meshio.best_diagonal(h)
    T = np.concatenate([np.where(alt[..., None], np.stack([a, c, d], -1), np.stack([a, c, b], -1)).reshape(-1, 3),
                        np.where(alt[..., None], np.stack([a, d, b], -1), np.stack([b, c, d], -1)).reshape(-1, 3)])
    Pp = np.stack([X.ravel(), Y.ravel(), h.ravel()], 1)
    nr = np.cross(Pp[T[:, 1]] - Pp[T[:, 0]], Pp[T[:, 2]] - Pp[T[:, 0]]); ln = np.maximum(np.linalg.norm(nr, axis=1), 1e-9)
    nz = np.abs(nr[:, 2]) / ln
    flat_t, steep_t = nz > 0.85, nz < 0.6
    cz = Pp[T][:, :, 2].mean(1)
    nflat = np.zeros(n * n); nsteep = np.zeros(n * n); zst = np.zeros(n * n)
    for k in range(3):
        np.add.at(nflat, T[flat_t, k], 1); np.add.at(nsteep, T[steep_t, k], 1); np.add.at(zst, T[steep_t, k], cz[steep_t])
    crease = (nflat > 0) & (nsteep > 0)
    edge2 = np.zeros((n, n), bool); edge2[:EDGE_CELLS] = edge2[-EDGE_CELLS:] = True; edge2[:, :EDGE_CELLS] = edge2[:, -EDGE_CELLS:] = True
    crease &= ~edge2.ravel()                                                # the map's outer edge stays where it is (not ground you play on)
    below = zst / np.maximum(nsteep, 1) < Pp[:, 2]
    pts, vals = [], []
    for cls in (crease & below, crease & ~below):                       # top creases, foot creases
        ids = np.where(cls)[0]
        if len(ids) < 4:
            continue
        Q = Pp[ids, :2]; tree = cKDTree(Q)
        for k, nb in enumerate(tree.query_ball_point(Q, reach * cell)):
            if len(nb) < 4:
                continue
            r = _off_curve(Q, k, nb)
            if r is None:
                continue                                                    # a corner
            sd, nv = r; dd = abs(sd)
            if dd > tol:
                pts.append(Pp[ids[k]]); vals.append(dd)
                if moves is not None:
                    moves.append((ids[k], -sd * nv[0], -sd * nv[1]))          # onto the curve: (grid point, dx, dy) cm
    P_, V_ = np.array(pts).reshape(-1, 3), np.array(vals)
    if raw:
        return P_, V_
    return _group('tooth', P_, V_, 'cm')


def check_spikes(TM, ratio=SPIKE_RATIO, travel=SPIKE_CM):
    """paint borders on steep triangles, per 2 x 2 m and paint pair: how far the border runs up and down (its vertical travel) against how far
    it really climbs (its height range); a border along a wall travels little, a vertical end of the paint travels its height once, spikes
    travel many times their height"""
    if TM.get('blend') is not None:                                       # the Nintendo blend cuts nothing: no cut borders to judge
        return []
    groups = {}
    for c in TM['chunks']:
        vis, fm, layers = c['visual']
        V = vis.verts.astype(np.float64); F = vis.faces; L = np.asarray(layers)[fm]
        fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]); ln = np.linalg.norm(fn, axis=1)
        steep = np.abs(fn[:, 2]) < 0.7 * np.maximum(ln, 1e-9)
        Ek, t1, t2, _ = _edge_pairs(V, F)
        m = (L[t1] != L[t2]) & (steep[t1] | steep[t2]) & (ln[t1] > 1e-6) & (ln[t2] > 1e-6)
        for e, a_, b_ in zip(Ek[m], L[t1[m]], L[t2[m]]):
            p, q = V[e[0]], V[e[1]]; mid = (p + q) / 2
            key = (min(a_, b_), max(a_, b_), int(math.floor(mid[0] / BUCKET)), int(math.floor(mid[1] / BUCKET)))
            g = groups.setdefault(key, [0.0, 1e9, -1e9, mid])
            g[0] += abs(q[2] - p[2]); g[1] = min(g[1], p[2], q[2]); g[2] = max(g[2], p[2], q[2])
    out = []
    for (la, lb, gx, gy), (trav, z0, z1, mid) in groups.items():
        r = trav / (z1 - z0 + 20.0)
        if r > ratio and trav > travel:
            out.append({'kind': 'spike', 'x': round(float(mid[0]), 1), 'y': round(float(mid[1]), 1), 'z': round(float((z0 + z1) / 2), 1),
                        'count': 1, 'worst': round(float(r), 1), 'unit': 'x up and down', 'paints': [int(la), int(lb)], 'travel': round(float(trav))})
    return out


def paint_raster(TM, k=4, S=None):
    """the paint exactly as the build cuts it, sampled k x k times per grid cell (every triangle: the paint whose score, interpolated from its
    corners' whole-map scores S2g, is the highest - what _argmax_pieces cuts): rows x cols of paint numbers, -1 in holes"""
    n = TM['n']; S2 = np.asarray(TM['S2g'] if S is None else S).reshape(n, n, -1); h = np.asarray(TM['h'], np.float64)
    alt = meshio.best_diagonal(h); holes = np.asarray(TM['holes'])[:-1, :-1] > 0
    o = (np.arange(k) + 0.5) / k
    out = np.full(((n - 1) * k, (n - 1) * k), -1, np.int8)
    a, b, c, d = S2[:-1, :-1], S2[:-1, 1:], S2[1:, :-1], S2[1:, 1:]
    for si, v in enumerate(o):                                              # v: down the cell (i), u: across (j)
        for sj, u in enumerate(o):
            if u + v <= 1:                                                  # usual cut, triangle (a, c, b)
                s1 = a * (1 - u - v) + b * u + c * v
            else:                                                           # (b, c, d)
                s1 = d * (u + v - 1) + b * (1 - v) + c * (1 - u)
            if v >= u:                                                      # other cut, triangle (a, c, d)
                s2 = a * (1 - v) + c * (v - u) + d * u
            else:                                                           # (a, d, b)
                s2 = a * (1 - u) + d * v + b * (u - v)
            w = np.where(alt, np.argmax(s2, axis=2), np.argmax(s1, axis=2)).astype(np.int8)
            w[holes] = -1
            out[si::k, sj::k] = w
    return out


def _steep_cells(TM, k=4):
    """the paint raster's samples on steep cells (a height step over 35 deg across the cell): there the paint follows height lines on purpose -
    seen from above a band 50 cm tall is a 20 cm strip - so the from-above paint checks leave them to the wall spike check"""
    h = np.asarray(TM['h'], np.float64)
    d = np.maximum.reduce([np.abs(h[:-1, :-1] - h[1:, 1:]), np.abs(h[:-1, 1:] - h[1:, :-1]), np.abs(h[:-1, :-1] - h[1:, :-1]), np.abs(h[:-1, :-1] - h[:-1, 1:]),
                           np.abs(h[1:, 1:] - h[1:, :-1]), np.abs(h[1:, 1:] - h[:-1, 1:])])
    steep = d > 0.7 * TM['cell']
    return np.repeat(np.repeat(steep, k, 0), k, 1)


def check_paint_specks(TM, width=PSPECK_CELLS, raw=False, k=4):
    """paint thinner than `width` grid steps as the game draws it: lone specks, thin spikes sticking out of a painted area (user picture
    2026-10-29) - on the paint raster (paint_raster, 5 cm), every bit of a paint that a round brush of that width could not paint"""
    if TM.get('blend') is not None:                                       # the Nintendo blend cuts nothing: no cut borders to judge
        return (np.zeros((0, 3)), np.zeros(0)) if raw == True else ((np.zeros((0, 3)), np.zeros(0), []) if raw == 'pairs' else [])
    from scipy import ndimage
    n, cell, (ox, oy) = TM['n'], TM['cell'], TM['origin']
    R = paint_raster(TM, k)
    rr = width * k / 2.0; r = int(math.ceil(rr)); yy, xx = np.mgrid[-r:r + 1, -r:r + 1]; disk = (xx * xx + yy * yy) <= rr * rr + 0.01
    bad = np.zeros(R.shape, bool)
    for l in np.unique(R):
        if l < 0:
            continue
        m = R == l
        bad |= m & ~ndimage.binary_opening(m, structure=disk, border_value=1)
    e = EDGE_CELLS * k; bad[:e] = bad[-e:] = False; bad[:, :e] = bad[:, -e:] = False
    bad &= ~_steep_cells(TM, k)                                            # flatter ground only (walls: the spike check)
    ii, jj = np.where(bad)
    gi, gj = (ii + 0.5) / k, (jj + 0.5) / k
    h = np.asarray(TM['h'])
    P_ = np.stack([ox + gj * cell, oy + gi * cell, h[np.clip(gi.astype(int), 0, n - 1), np.clip(gj.astype(int), 0, n - 1)]], 1) if len(ii) else np.zeros((0, 3))
    P_, V_ = _per_cell(TM, P_, np.ones(len(P_)))
    if raw:
        return P_, V_
    return _group('pspeck', P_, V_, 'cells')


def check_paint_flips(TM, raw=False, k=4):
    """paint shown on flatter ground that is not the paint painted there: the walls' height lines decide the paint on a wall, and where they
    reach onto the flat ground beside it they can show another paint (the wedges of bed soil cut into a paved top, ground doctor 2026-10-29) -
    the 5 cm raster of what the build shows (S2g) against the raster of the paint as painted (the plain scores)"""
    if TM.get('blend') is not None:                                       # the Nintendo blend cuts nothing: no cut borders to judge
        return (np.zeros((0, 3)), np.zeros(0)) if raw == True else ((np.zeros((0, 3)), np.zeros(0), []) if raw == 'pairs' else [])
    n, cell, (ox, oy) = TM['n'], TM['cell'], TM['origin']
    shown = paint_raster(TM, k); painted = paint_raster(TM, k, S=np.asarray(TM['sc']).reshape(n * n, -1))
    h = np.asarray(TM['h'], np.float64)
    d = np.maximum.reduce([np.abs(h[:-1, :-1] - h[1:, 1:]), np.abs(h[:-1, 1:] - h[1:, :-1]), np.abs(h[:-1, :-1] - h[1:, :-1]), np.abs(h[:-1, :-1] - h[:-1, 1:])])
    flat = np.repeat(np.repeat(d < 0.36 * cell, k, 0), k, 1)                # under 20 deg
    bad = flat & (shown != painted) & (shown >= 0) & (painted >= 0)
    e = EDGE_CELLS * k; bad[:e] = bad[-e:] = False; bad[:, :e] = bad[:, -e:] = False
    ii, jj = np.where(bad); gi, gj = (ii + 0.5) / k, (jj + 0.5) / k
    P_ = np.stack([ox + gj * cell, oy + gi * cell, h[np.clip(gi.astype(int), 0, n - 1), np.clip(gj.astype(int), 0, n - 1)]], 1) if len(ii) else np.zeros((0, 3))
    P_, V_ = _per_cell(TM, P_, np.ones(len(P_)))
    if raw:
        return P_, V_
    return _group('pflip', P_, V_, 'cells')


def check_stretch(TM, limit=STRETCH, raw=False):
    """steep triangles of the final mesh (with the build's mapping: the seamless one, or the old box mapping on steep faces): how far the texture is pulled out of shape (the ratio of
    the two stretch directions of the texture -> ground mapping)"""
    tset = TM['tset'] or {}; uv_cm = float(tset.get('cm', 1000.0))
    pts, vals = [], []
    for c in TM['chunks']:
        vis = c['visual'][0]
        if tset.get('box', True) is not False and TM.get('uvw') is None:     # the old mapping; the seamless one is in the mesh already
            vis = G.box_uv_steep(vis, None, None, uv_cm)[0]
        V = vis.verts.astype(np.float64); F = vis.faces; U = vis.uvs.astype(np.float64)
        e1, e2 = V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]
        u1, u2 = U[F[:, 1]] - U[F[:, 0]], U[F[:, 2]] - U[F[:, 0]]
        det = u1[:, 0] * u2[:, 1] - u1[:, 1] * u2[:, 0]
        nr = np.cross(e1, e2); ln = np.linalg.norm(nr, axis=1)
        # only real triangles: at least 10 % of a grid triangle (the paint cuts leave slivers whose texture shape means nothing) and steep
        # (flat ground is mapped from above and cannot stretch)
        cell = TM['cell']; e3 = V[F[:, 2]] - V[F[:, 1]]
        width = ln / np.maximum(np.maximum(np.maximum(np.linalg.norm(e1, axis=1), np.linalg.norm(e2, axis=1)), np.linalg.norm(e3, axis=1)), 1e-9)     # its height over the longest side
        ok = (width > 0.15 * cell) & (np.abs(nr[:, 2]) < 0.85 * np.maximum(ln, 1e-9)) & (np.abs(det) > 1e-3 * (cell / uv_cm) ** 2)
        # J = [e1 e2] [u1 u2]^-1 (3 x 2): the ground per texture step; its two singular values
        inv = np.stack([np.stack([u2[:, 1], -u2[:, 0]], 1), np.stack([-u1[:, 1], u1[:, 0]], 1)], 1) / np.where(ok, det, 1)[:, None, None]      # [u1 u2]^-1 (rows)
        J = np.einsum('nik,nkj->nij', np.stack([e1, e2], 2), inv)
        s = np.linalg.svd(J[ok], compute_uv=False); r = s[:, 0] / np.maximum(s[:, 1], 1e-9)
        idx = np.where(ok)[0]; m = r > limit
        pts.append(V[F[idx[m]]].mean(1)); vals.append(r[m])
    P_, V_ = (np.concatenate(pts) if pts else np.zeros((0, 3))), (np.concatenate(vals) if vals else np.zeros(0))
    P_, V_ = _per_cell(TM, P_, V_)
    if raw:
        return P_, V_
    return _group('stretch', P_, V_, ': 1')


def check_shading(TM, dot=SHADE_DOT):
    pts, vals = [], []
    for c in TM['chunks']:
        vis = c['visual'][0]; V = vis.verts.astype(np.float64); F = vis.faces; N = vis.normals.astype(np.float64)
        fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]); ln = np.linalg.norm(fn, axis=1); ok = ln > 1.0
        fn = fn / np.maximum(ln, 1e-9)[:, None]
        nm = N[F].mean(1); fn = np.where(((fn * nm).sum(1) < 0)[:, None], -fn, fn)          # the face turned to its corners' side
        worst = np.min(np.einsum('nkj,nj->nk', N[F], fn), axis=1)
        m = ok & (worst < dot)
        pts.append(V[F[m]].mean(1)); vals.append(np.degrees(np.arccos(np.clip(worst[m], -1, 1))))
    P_, V_ = _per_cell(TM, np.concatenate(pts), np.concatenate(vals))
    return _group('shading', P_, V_, 'deg')


def check_cracks(TM):
    """the open edges of every chunk (edges with one triangle): where such an edge lies on a border two chunks share, its two ends must be
    points of the neighbour's open edges too (same place to 1 mm); an end the neighbour does not have is a crack"""
    n, cell, (ox, oy) = TM['n'], TM['cell'], TM['origin']
    x1, y1 = ox + (n - 1) * cell, oy + (n - 1) * cell
    per = []
    for c in TM['chunks']:
        vis = c['visual'][0]; V = vis.verts.astype(np.float64); F = vis.faces
        _, _, _, op = _edge_pairs(V, F)
        per.append(V[np.unique(op.ravel())] if len(op) else np.zeros((0, 3)))
    keys = [set(map(tuple, np.round(P_ * 1000).astype(np.int64).tolist())) for P_ in per]
    pts = []
    for k_, P_ in enumerate(per):
        others = set().union(*[keys[q] for q in range(len(keys)) if q != k_])
        for p_ in P_:
            if min(p_[0] - ox, x1 - p_[0], p_[1] - oy, y1 - p_[1]) < 1.7 * cell:
                continue                                                    # the map's own edge (its points may slide along it)
            if tuple(np.round(p_ * 1000).astype(np.int64).tolist()) not in others:
                pts.append(p_)
    # an open edge inside one chunk (the rim of a hole) has no partner either: keep only the points on the lines between chunks
    pts = [p_ for p_ in pts if _on_chunk_line(p_, TM)]
    return _group('crack', np.array(pts).reshape(-1, 3), np.ones(len(pts)), 'points')


def _on_chunk_line(p_, TM):
    """a point on a line between two chunks, give or take the sideways moves (up to 1.6 grid steps)"""
    cell, (ox, oy) = TM['cell'], TM['origin']; chunk = TM.get('chunk_cells', 128)
    fx, fy = (p_[0] - ox) / cell / chunk, (p_[1] - oy) / cell / chunk
    return min(fx % 1, 1 - fx % 1) * chunk < 1.7 or min(fy % 1, 1 - fy % 1) * chunk < 1.7


def check_paint_teeth(TM, tol=PAINT_TOOTH_CM, reach=120.0, raw=False):
    """every border between two paints (flat ground and walls), seen from above: each border point against the line through the border points
    of the same two paints within `reach` cm; further off than `tol` cm is a tooth (the zigzag where a wall's paint meets the floor's, user
    pictures 2026-10-29). Corners of the paint (no single line) are left out."""
    if TM.get('blend') is not None:                                       # the Nintendo blend cuts nothing: no cut borders to judge
        return (np.zeros((0, 3)), np.zeros(0)) if raw == True else ((np.zeros((0, 3)), np.zeros(0), []) if raw == 'pairs' else [])
    from scipy.spatial import cKDTree
    by_pair = {}
    x0_, y0_ = TM['origin']; x1_, y1_ = x0_ + (TM['n'] - 1) * TM['cell'], y0_ + (TM['n'] - 1) * TM['cell']
    for c in TM['chunks']:
        vis, fm, layers = c['visual']
        V = vis.verts.astype(np.float64); F = vis.faces; L = np.asarray(layers)[fm]
        Ek, t1, t2, _ = _edge_pairs(V, F)
        fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]); flat = np.abs(fn[:, 2]) >= 0.7 * np.maximum(np.linalg.norm(fn, axis=1), 1e-9)
        # flatter ground only: on a wall the border follows the height on purpose (seen from above it copies the wall's own waviness - the fin /
        # tooth checks' business) and the spike check judges it there
        m = (L[t1] != L[t2]) & flat[t1] & flat[t2]
        for e, a_, b_ in zip(Ek[m], L[t1[m]], L[t2[m]]):
            mid = (V[e[0]] + V[e[1]]) / 2
            if min(mid[0] - x0_, x1_ - mid[0], mid[1] - y0_, y1_ - mid[1]) < EDGE_CELLS * TM['cell']:
                continue                                                    # the map's outer edge
            by_pair.setdefault((min(a_, b_), max(a_, b_)), []).append(mid)
    pts, vals, pairs = [], [], []
    for pair, P_ in by_pair.items():
        P_ = np.array(P_)
        if len(P_) < 5:
            continue
        tree = cKDTree(P_[:, :2])
        Q2 = P_[:, :2]
        for i, nb in enumerate(tree.query_ball_point(Q2, reach)):
            if len(nb) < 5:
                continue
            r = _off_curve(Q2, i, nb)
            if r is None:
                continue
            d = abs(r[0])
            if d > tol:
                pts.append(P_[i]); vals.append(d); pairs.append(pair)
    if raw == 'pairs':
        return np.array(pts).reshape(-1, 3), np.array(vals), pairs
    if raw:
        return np.array(pts).reshape(-1, 3), np.array(vals)
    return _group('ptooth', np.array(pts).reshape(-1, 3), np.array(vals), 'cm')


# ---------------------------------------------------------------- the ground's data (what the fixers change) ------------------------------------
def load_ground(name, proj):
    """the project's terrain data the fixers may change: heights, paint (n x n x 8, 0..255), the brushes' sideways moves, the texture fix and
    the level paint edges"""
    n = proj['terrain']['n']
    h = np.asarray(P.load_height(name), np.float64).copy()
    splat = G.load_weights(name, proj).astype(np.uint8)
    off = np.frombuffer(P.read_file(name, 'terrain/offset.f32'), np.float32) if P.file_path(name, 'terrain/offset.f32').exists() else np.zeros(2 * n * n, np.float32)
    off = off[:2 * n * n] if len(off) >= 2 * n * n else np.zeros(2 * n * n, np.float32)
    uvfix = P.load_u8(name, 'terrain/uvfix.u8', n).copy() if P.file_path(name, 'terrain/uvfix.u8').exists() else np.zeros((n, n), np.uint8)
    ez = np.frombuffer(P.read_file(name, 'terrain/edgez.f32'), np.float32)[:n * n].reshape(n, n).astype(np.float64) if P.file_path(name, 'terrain/edgez.f32').exists() else np.full((n, n), np.nan)
    tuv = dict((proj.get('settings') or {}).get('terrainUV') or {})
    return {'h': h, 'splat': splat, 'offx': off[:n * n].reshape(n, n).astype(np.float64), 'offy': off[n * n:].reshape(n, n).astype(np.float64), 'uvfix': uvfix, 'edgez': ez, 'terrainUV': tuv}


def _put(name, rel, data_bytes, at=0):
    """write data_bytes into the project's file at byte `at`, keeping whatever the file has before / after it (headers, trailing bytes)"""
    fp = P.file_path(name, rel)
    old = fp.read_bytes() if fp.exists() else b''
    new = old[:at] + data_bytes + old[at + len(data_bytes):] if len(old) >= at + len(data_bytes) else old[:at] + data_bytes
    P.write_file(name, rel, new)


def save_ground(name, proj, data, keys, label='ground doctor'):
    """an editor snapshot first (History can bring it back), then the changed files"""
    snap = P.make_snapshot(name, label)
    n = proj['terrain']['n']
    moved = []
    if 'h' in keys:
        from . import terrain as T_
        old = np.asarray(P.load_height(name), np.float64)
        P.write_file(name, 'terrain/height.f32', T_.serialize(np.asarray(data['h'], np.float32)))
        moved = _follow_ground(name, proj, old, np.asarray(data['h'], np.float64))
    if 'splat' in keys:
        w = np.asarray(data['splat'], np.uint8)
        _put(name, 'terrain/splat0.rgba', np.ascontiguousarray(w[:, :, :4]).tobytes()); _put(name, 'terrain/splat1.rgba', np.ascontiguousarray(w[:, :, 4:]).tobytes())
    if 'offx' in keys or 'offy' in keys:
        _put(name, 'terrain/offset.f32', np.concatenate([np.ravel(data['offx']), np.ravel(data['offy'])]).astype(np.float32).tobytes())
    if 'uvfix' in keys:
        _put(name, 'terrain/uvfix.u8', np.asarray(data['uvfix'], np.uint8).tobytes())
    if 'edgez' in keys:
        _put(name, 'terrain/edgez.f32', np.asarray(data['edgez'], np.float32).tobytes())
    if 'terrainUV' in keys:
        pj = P.load_json(name); pj.setdefault('settings', {})['terrainUV'] = data['terrainUV']; P.save_json(name, pj)
    return snap, moved


def _ground_at(h, proj, x, y):
    t = proj['terrain']; n, cell, (ox, oy) = t['n'], t['cell'], t['origin']
    fi, fj = (y - oy) / cell, (x - ox) / cell
    i, j = int(np.clip(math.floor(fi), 0, n - 2)), int(np.clip(math.floor(fj), 0, n - 2)); ti, tj = min(max(fi - i, 0), 1), min(max(fj - j, 0), 1)
    return h[i, j] * (1 - ti) * (1 - tj) + h[i, j + 1] * (1 - ti) * tj + h[i + 1, j] * ti * (1 - tj) + h[i + 1, j + 1] * ti * tj


def _follow_ground(name, proj, old, new, near=80.0):
    """objects that stood on the ground (within `near` cm of it) move up / down with it where the fixers changed the heights; objects in the
    air stay. Writes project.json; returns [{'id', 'dz'}] for the editor"""
    pj = P.load_json(name); out = []
    for e in pj.get('entities', []):
        p_ = e.get('pos')
        if not p_ or len(p_) < 3:
            continue
        g0 = _ground_at(old, proj, p_[0], p_[1])
        if abs(p_[2] - g0) > near:
            continue
        dz = _ground_at(new, proj, p_[0], p_[1]) - g0
        if abs(dz) > 0.5:
            p_[2] = round(p_[2] + dz, 2); out.append({'id': e.get('id'), 'dz': round(float(dz), 2)})
    if out:
        P.save_json(name, pj)
    return out


def _grid_ij(TM, pts):
    """grid row / column (float) of map points"""
    cell, (ox, oy) = TM['cell'], TM['origin']
    return (np.asarray(pts)[:, 1] - oy) / cell, (np.asarray(pts)[:, 0] - ox) / cell


def _mask_around(TM, pts, radius):
    """n x n weight 0..1: 1 within `radius` grid steps of the points, fading to 0 one step further out"""
    from scipy import ndimage
    n = TM['n']; M = np.zeros((n, n), bool)
    if len(pts):
        gi, gj = _grid_ij(TM, pts); gi = np.clip(np.round(gi).astype(int), 0, n - 1); gj = np.clip(np.round(gj).astype(int), 0, n - 1)
        M[gi, gj] = True
    d = ndimage.distance_transform_edt(~M)
    return np.clip(radius + 1 - d, 0, 1)


# ---------------------------------------------------------------- the fixers: each returns (new data, changed keys, note) or None ------------
def _blend_pairs(W, TM, pts, pairs, sigma, radius):
    """around each point only its pair's two paints are blended (blurred over `sigma` grid steps, their sum kept at every point, every other
    paint untouched): a border between them runs along a smooth line, a thin bit of one inside the other melts away, no third paint comes up"""
    from scipy import ndimage
    for pair in sorted(set(pairs)):
        sel = np.array([p_ == pair for p_ in pairs])
        M = _mask_around(TM, pts[sel], radius)
        if not M.any():
            continue
        a_, b_ = pair; S = W[..., a_] + W[..., b_]
        fa, fb = ndimage.gaussian_filter(W[..., a_], sigma, mode='nearest'), ndimage.gaussian_filter(W[..., b_], sigma, mode='nearest')
        frac = np.where(fa + fb > 1e-9, fa / np.maximum(fa + fb, 1e-9), W[..., a_] / np.maximum(S, 1e-9))
        na = S * frac; nb = S - na
        W[..., a_] = W[..., a_] * (1 - M) + na * M; W[..., b_] = W[..., b_] * (1 - M) + nb * M
    return W


def fix_paint_teeth(data, TM, sigma=3.0, radius=5):
    """zigzag paint borders: around each zigzag point the border's two paints blended over `sigma` grid steps (_blend_pairs) - wide enough for
    staircases of 2 - 3 grid steps (the Allotment's paint)"""
    pts, _, pairs = check_paint_teeth(TM, raw='pairs')
    if not len(pts):
        return None
    W = _blend_pairs(data['splat'].astype(np.float64).copy(), TM, pts, pairs, sigma, radius)
    return dict(data, splat=_to_u8_255(W)), ('splat',), 'the two paints blended %.1f grid steps around %d zigzag points (%d borders)' % (sigma, len(pts), len(set(pairs)))


def _to_u8_255(W):
    """weights to 0..255 with every point's sum exactly 255 (the editor's paint)"""
    W = np.clip(W, 0, None); S = W.sum(2, keepdims=True); W = np.where(S > 0, W * 255.0 / np.maximum(S, 1e-9), W)
    U = np.floor(W).astype(np.int32); rest = 255 - U.sum(2)
    fr = W - U; order = np.argsort(-fr, axis=2)
    for k in range(8):
        add = rest > k
        idx = order[..., k]
        U[np.arange(U.shape[0])[:, None], np.arange(U.shape[1])[None, :], idx] += add
    return np.clip(U, 0, 255).astype(np.uint8)


def fix_paint_specks(data, TM, k=4, longest=8.0, sigma=1.5, radius=2):
    """paint specks / thin spikes shorter than `longest` grid steps (longer thin lines may be drawn on purpose and stay): the thin paint and the
    paint around it blended (_blend_pairs, every other paint untouched) - the thin bit melts into its surroundings"""
    from scipy import ndimage
    if TM.get('blend') is not None:                                       # the Nintendo blend cuts nothing (2026-10-30: 'Fix everything' crashed here on the Allotment)
        return None
    n, cell, (ox, oy) = TM['n'], TM['cell'], TM['origin']; R = paint_raster(TM, k)
    rr = PSPECK_CELLS * k / 2.0; r = int(math.ceil(rr)); yy, xx = np.mgrid[-r:r + 1, -r:r + 1]; disk = (xx * xx + yy * yy) <= rr * rr + 0.01
    e = EDGE_CELLS * k; pts, pairs = [], []; steepR = _steep_cells(TM, k)
    for l in np.unique(R):
        if l < 0:
            continue
        m = R == l; thin = m & ~ndimage.binary_opening(m, structure=disk, border_value=1)
        thin[:e] = thin[-e:] = False; thin[:, :e] = thin[:, -e:] = False
        thin &= ~steepR
        lab, nl = ndimage.label(thin, structure=np.ones((3, 3)))
        for q, sl in enumerate(ndimage.find_objects(lab), 1):
            if sl is None or max(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start) / k >= longest:
                continue
            a0, a1, b0, b1 = max(0, sl[0].start - 2 * k), sl[0].stop + 2 * k, max(0, sl[1].start - 2 * k), sl[1].stop + 2 * k
            ring = R[a0:a1, b0:b1]; ring = ring[(ring >= 0) & (ring != l)]
            if not len(ring):
                continue
            o = int(np.bincount(ring.astype(np.int64)).argmax())               # the paint around it
            ii, jj = np.where(lab[sl] == q); ci, cj = (ii.mean() + sl[0].start + 0.5) / k, (jj.mean() + sl[1].start + 0.5) / k
            pts.append((ox + cj * cell, oy + ci * cell, 0.0)); pairs.append((min(int(l), o), max(int(l), o)))
    if not pts:
        return None
    W = _blend_pairs(data['splat'].astype(np.float64).copy(), TM, np.array(pts), pairs, sigma, radius)
    return dict(data, splat=_to_u8_255(W)), ('splat',), 'thin paint melted into the paint around it: %d pieces shorter than %.0f grid steps' % (len(pts), longest)


def fix_spikes(data, TM):
    """paint spikes on walls: a level paint edge (the Level paint edge brush's data) at the border's own middle height on that stretch of wall"""
    sp = check_spikes(TM)
    if not sp:
        return None
    n, cell = TM['n'], TM['cell']; h = np.asarray(data['h'], np.float64); ez = data['edgez'].copy()
    lim = 0.9 * cell; steep = np.zeros((n, n), bool)
    for a, b in G.TRI_NB:
        sh = np.full((n, n), np.nan); sh[max(0, -a):n - max(0, a), max(0, -b):n - max(0, b)] = h[max(0, a):n - max(0, -a), max(0, b):n - max(0, -b)]
        steep |= np.nan_to_num(np.abs(sh - h)) > lim
    k = 0
    for f in sp:
        gi, gj = _grid_ij(TM, [[f['x'], f['y'], f['z']]]); gi, gj = int(round(gi[0])), int(round(gj[0]))
        r = int(BUCKET / cell)
        a0, a1, b0, b1 = max(0, gi - r), min(n, gi + r + 1), max(0, gj - r), min(n, gj + r + 1)
        m = steep[a0:a1, b0:b1]
        ez[a0:a1, b0:b1][m] = f['z']; k += int(m.sum())
    return dict(data, edgez=ez), ('edgez',), 'level paint edges on %d spike stretches (%d points)' % (len(sp), k)


def fix_stretch(data, TM):
    """stretched texture: on the Allotment every stretched triangle lay on the Fix stretched texture brush (its smooth mapping collapsed the
    texture to a line) and the rest came from the old 'cliff' mapping (texture shifted by slope x height); since 2026-10-28 the build maps
    every steep face from the side (box_uv_steep), which both were made for - so both are taken off"""
    tuv = dict(data.get('terrainUV') or {})
    from . import terrainuv
    if terrainuv.mode(tuv) == 'seamless':                                  # the seamless mapping uses neither (2026-10-30: it was tried and undone twice per treat)
        return None
    if not data['uvfix'].any() and not tuv.get('cliff'):
        return None
    k = int((data['uvfix'] > 0).sum()); tuv['cliff'] = False
    return dict(data, uvfix=np.zeros_like(data['uvfix']), terrainUV=tuv), ('uvfix', 'terrainUV'), 'Fix stretched texture taken off (%d points) and the old cliff mapping switched off; steep faces are mapped from the side by the build' % k


def _crease_mask(TM, ring=1):
    """grid points on (or `ring` steps from) a wall's top or foot edge: where flat ground meets a steep face in the final mesh"""
    n = TM['n']; X, Y, h = _grid_positions(TM)
    idx = np.arange(n * n).reshape(n, n)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    alt = meshio.best_diagonal(h)
    T = np.concatenate([np.where(alt[..., None], np.stack([a, c, d], -1), np.stack([a, c, b], -1)).reshape(-1, 3),
                        np.where(alt[..., None], np.stack([a, d, b], -1), np.stack([b, c, d], -1)).reshape(-1, 3)])
    Pp = np.stack([X.ravel(), Y.ravel(), h.ravel()], 1)
    nr = np.cross(Pp[T[:, 1]] - Pp[T[:, 0]], Pp[T[:, 2]] - Pp[T[:, 0]]); nz = np.abs(nr[:, 2]) / np.maximum(np.linalg.norm(nr, axis=1), 1e-9)
    nf = np.zeros(n * n); ns = np.zeros(n * n)
    for k in range(3):
        np.add.at(nf, T[nz > 0.85, k], 1); np.add.at(ns, T[nz < 0.6, k], 1)
    m = ((nf > 0) & (ns > 0)).reshape(n, n)
    from scipy import ndimage
    return ndimage.binary_dilation(m, iterations=ring) if ring else m


def fix_along_walls(data, TM, pts, k=0.5, passes=3, radius=2, label='fins', cap=40.0, keep_creases=False):
    """fins / teeth: the heights smoothed ALONG the wall only (each point towards the mean of the ground one grid step either way along the
    wall's level line, from the heights blurred over 1.5 steps); across the wall nothing changes, so it keeps its height and steepness.
    Hard steps (one-step walls, straight_steps) are left alone"""
    from scipy import ndimage
    if not len(pts):
        return None
    n, cell = TM['n'], TM['cell']; h = np.asarray(data['h'], np.float64).copy()
    _, _, hard = G.straight_steps(h, cell)
    href = np.array(TM['_h0'] if TM.get('_h0') is not None else h, np.float64)        # (a copy) the map as it was before the doctor: the limits hold over every round
    # cliff edges and corners stay as they are: no top or foot of a cliff (a 1 m+ drop one side, flat ground the other; the first
    # run cut a 2.4 m cliff top's corner from 240 to 135 cm), and no point changes by more than `cap` cm
    lo = np.zeros((n, n)); hi = np.zeros((n, n))
    for a_, b_ in G.TRI_NB:
        sh = np.full((n, n), np.nan); sh[max(0, -a_):n - max(0, a_), max(0, -b_):n - max(0, b_)] = href[max(0, a_):n - max(0, -a_), max(0, b_):n - max(0, -b_)]
        dd = np.nan_to_num(sh - href); lo = np.minimum(lo, dd); hi = np.maximum(hi, dd)
    big = ((-lo > 100.0) & (hi < 20.0)) | ((hi > 100.0) & (-lo < 20.0))      # a cliff's top or foot: a drop of 1 m+ one side, flat ground (under 20 cm) the other
    h0 = h.copy()
    M = _mask_around(TM, pts, radius) * (~hard) * (~big)
    if keep_creases:                                                       # the wall's top and foot edges stay: smoothing them moved the edge and
        M = M * (~_crease_mask(TM))                                        # made new teeth (603 -> 1005 on the Allotment)
    idx = np.where(M > 0)
    if not len(idx[0]):
        return None
    for _ in range(passes):
        hs = ndimage.gaussian_filter(h, 1.5, mode='nearest'); gy, gx = np.gradient(hs)
        gl = np.hypot(gx, gy); ti = -gx / np.maximum(gl, 1e-9); tj = gy / np.maximum(gl, 1e-9)       # the level line's direction (i, j)
        I, J = idx
        a = ndimage.map_coordinates(h, [I + ti[I, J], J + tj[I, J]], order=1, mode='nearest')
        b = ndimage.map_coordinates(h, [I - ti[I, J], J - tj[I, J]], order=1, mode='nearest')
        h[I, J] = h[I, J] + k * M[I, J] * ((a + b) / 2 - h[I, J])
    h = href + np.clip(h - href, -cap, cap)
    h[big] = href[big]
    ox, oy = data['offx'].copy(), data['offy'].copy(); own = (ox != 0) | (oy != 0); keys = ('h',)
    if own.any():                                                          # the brushes' moves give way where the new heights fold a triangle
        rx, ry = G.auto_cliff_offsets(h, cell); fx, fy = np.where(own, ox, rx), np.where(own, oy, ry)
        G.unfold_offsets(fx, fy, cell, fixed=~own, h=h)
        ch = own & ((fx != ox) | (fy != oy))
        if ch.any():
            ox[ch] = fx[ch]; oy[ch] = fy[ch]; z = ch & (ox == 0) & (oy == 0); ox[z] = 1e-4; keys = ('h', 'offx', 'offy')
    return dict(data, h=h, offx=ox, offy=oy), keys, 'heights smoothed along the wall at %d %s points (%d grid points)' % (len(pts), label, len(idx[0]))


def _final_unfold(nd, cell):
    """the sideways moves exactly as the build will make them for these heights (automatic lines, the brushes' moves over them, the automatic
    ones giving way where a triangle would fold), then the brushes' moves giving way too where one still folds - so a fixer never hands the build
    a folded triangle (the fin fixer did: its new heights cut some cells the other way and two stored moves crossed)"""
    h = np.asarray(nd['h'], np.float64); ox, oy = nd['offx'].copy(), nd['offy'].copy(); own = (ox != 0) | (oy != 0)
    if not own.any():
        return nd
    rx, ry = G.auto_cliff_offsets(h, cell)
    fx, fy = np.where(own, ox, rx), np.where(own, oy, ry)
    G.unfold_offsets(fx, fy, cell, fixed=own, h=h)
    G.unfold_offsets(fx, fy, cell, fixed=~own, h=h)
    ch = own & ((fx != ox) | (fy != oy))
    if ch.any():
        ox[ch] = fx[ch]; oy[ch] = fy[ch]; z = ch & (ox == 0) & (oy == 0); ox[z] = 1e-4
        nd = dict(nd, offx=ox, offy=oy)
    return nd


def fix_fins(data, TM):
    """fins: the heights smoothed along the wall, then the wall edges that moved straightened again (fix_teeth) - one step, measured as one"""
    pts, _ = check_fins(TM, raw=True)
    res = fix_along_walls(data, TM, pts, label='fin')
    if res is None or '_ctx' not in TM:
        return res
    nd, keys, note = res
    name, proj = TM['_ctx']
    # the smoothing moves the walls' edges: straighten them again, as long as that keeps helping (once was not enough: teeth 603 -> 788)
    last = None; k_all = set(keys) | {'offx', 'offy'}; did = 0
    for _ in range(4):
        TM1 = G.terrain_mesh(name, proj, data=nd); TM1['_ctx'] = TM['_ctx']; TM1['_h0'] = TM.get('_h0')
        cnt = len(check_teeth(TM1, raw=True)[0])
        if last is not None and cnt >= last:
            break
        last = cnt
        r2 = fix_teeth(nd, TM1)
        if r2 is None:
            break
        nd = r2[0]; did += 1
    return _final_unfold(nd, TM['cell']), tuple(sorted(k_all)), note + (', then wall edges straightened %d times' % did if did else '')


def fix_teeth(data, TM, passes=3):
    """teeth on wall edges: every crease point off its line slides sideways onto it (an automatic Straight wall along every edge, curves too);
    stored as the brushes' sideways moves (terrain/offset.f32), on top of where the point is now; the build's fold guard still holds"""
    n = TM['n']; rx, ry = TM['rim'] if TM['rim'] is not None else (np.zeros((n, n)), np.zeros((n, n)))
    ox = np.where((data['offx'] != 0) | (data['offy'] != 0), data['offx'], rx).astype(np.float64).copy()
    oy = np.where((data['offx'] != 0) | (data['offy'] != 0), data['offy'], ry).astype(np.float64).copy()
    touched = np.zeros((n, n), bool); TMx = dict(TM)
    for _ in range(passes):
        mv = []
        check_teeth(dict(TMx, rim=(ox, oy)), moves=mv)
        if not mv:
            break
        for gid, dx, dy in mv:
            i, j = divmod(int(gid), n)
            ox[i, j] += 0.8 * dx; oy[i, j] += 0.8 * dy; touched[i, j] = True
    if not touched.any():
        return None
    G.unfold_offsets(ox, oy, TM['cell'], fixed=~touched, h=data['h'])          # its own moves give way where a triangle would fold
    nx_, ny_ = data['offx'].copy(), data['offy'].copy()
    nx_[touched] = ox[touched]; ny_[touched] = oy[touched]
    zero = touched & (nx_ == 0) & (ny_ == 0); nx_[zero] = 1e-4              # stays a moved point (0, 0 would hand it back to the automatic lines)
    return _final_unfold(dict(data, offx=nx_, offy=ny_), TM['cell']), ('offx', 'offy'), 'wall edges straightened: %d crease points slid onto their line' % int(touched.sum())


FIXERS = [('stretch', fix_stretch), ('tooth', fix_teeth), ('fin', fix_fins), ('pspeck', fix_paint_specks), ('ptooth', fix_paint_teeth), ('spike', fix_spikes)]


def treat(name, log=print, write=False, kinds=None, rounds=2, bundles=4):
    """the whole doctor: measure, then for each fixer: try it, measure again, keep it only when its own count and all flaws together drop, no other
    kind grows by more than 10 % or 10 flaws (never a new fold or crack); `rounds` times. write: the kept changes go into the project (an editor snapshot first).
    Returns {'before', 'after', 'steps': [...], 'snapshot'}"""
    proj = P.load_json(name)
    data = load_ground(name, proj)
    TM = G.terrain_mesh(name, proj, data=data); TM['_ctx'] = (name, proj); h_start = np.asarray(data['h'], np.float64).copy(); TM['_h0'] = h_start
    rep0 = examine(TM, KINDS, lambda m: None); cur = rep0
    log('ground doctor: ' + ', '.join('%s %d' % (k, cur['summary'][k]['units']) for k in KINDS))
    steps, changed = [], set()
    for rnd in range(rounds):
        for kind, fx in FIXERS:
            if kinds and kind not in kinds:
                continue
            if cur['summary'][kind]['units'] == 0:
                continue
            res = fx(data, TM)
            if res is None:
                continue
            nd, keys, note = res
            TM2 = G.terrain_mesh(name, proj, data=nd); TM2['_ctx'] = (name, proj); TM2['_h0'] = h_start
            rep2 = examine(TM2, KINDS, lambda m: None)
            b, a = cur['summary'][kind]['units'], rep2['summary'][kind]['units']
            worse = [k for k in KINDS if k != kind and rep2['summary'][k]['units'] > cur['summary'][k]['units']]
            tot_b = sum(cur['summary'][k]['units'] for k in KINDS); tot_a = sum(rep2['summary'][k]['units'] for k in KINDS)
            # kept when its own count and all flaws together drop, no other kind grows by more than 10 % or 10 flaws, and never a new fold or crack
            ok = a < b and tot_a < tot_b and not any(rep2['summary'][k]['units'] > max(cur['summary'][k]['units'] * 1.1, cur['summary'][k]['units'] + 10) for k in worse) \
                and not any(k in ('fold', 'crack') for k in worse)
            steps.append({'round': rnd + 1, 'kind': kind, 'note': note, 'before': b, 'after': a, 'kept': ok, 'worse': {k: [cur['summary'][k]['units'], rep2['summary'][k]['units']] for k in worse}})
            log('  %s %-16s %5d -> %5d  %s%s' % ('KEPT ' if ok else 'undone', LABEL[kind], b, a, note, (' (made worse: ' + ', '.join('%s %d -> %d' % (k, *steps[-1]['worse'][k]) for k in worse) + ')') if worse else ''))
            if ok:
                data, TM, cur = nd, TM2, rep2; changed |= set(keys)
    # bundles (user 2026-10-29: 'you can detect them but you dont fix them all?'): fixers get in each other's way - smoothing fins adds a few
    # paint zigzags, blending paint a few specks - so alone each is refused although the next one cleans up after it. Every fixer in turn on
    # one copy, measured once at the end: kept when ALL flaws together drop (and no new fold or crack); again while it helps
    for rnd in range(bundles):
        nd, keys_all, notes = data, set(), []
        TMb = TM
        for kind, fx in FIXERS:
            if kinds and kind not in kinds:
                continue
            res = fx(nd, TMb)
            if res is None:
                continue
            nd, keys, note = res; keys_all |= set(keys); notes.append(note)
            TMb = G.terrain_mesh(name, proj, data=nd); TMb['_ctx'] = (name, proj); TMb['_h0'] = h_start
        if not notes:
            break
        rep2 = examine(TMb, KINDS, lambda m: None)
        tot_b = sum(cur['summary'][k]['units'] for k in KINDS); tot_a = sum(rep2['summary'][k]['units'] for k in KINDS)
        bad = [k for k in ('fold', 'crack') if rep2['summary'][k]['units'] > cur['summary'][k]['units']]
        bad += [k for k in KINDS if k not in ('fold', 'crack') and rep2['summary'][k]['units'] > max(cur['summary'][k]['units'] * 1.1, cur['summary'][k]['units'] + 10)]   # no trading one flaw for another
        ok = tot_a < tot_b and not bad
        steps.append({'round': 'bundle %d' % (rnd + 1), 'kind': 'all', 'note': '; '.join(notes), 'before': tot_b, 'after': tot_a, 'kept': ok,
                      'worse': {k: [cur['summary'][k]['units'], rep2['summary'][k]['units']] for k in KINDS if rep2['summary'][k]['units'] > cur['summary'][k]['units']}})
        log('  %s all fixers together  %5d -> %5d  (%s)%s' % ('KEPT ' if ok else 'undone', tot_b, tot_a, ', '.join('%s %d' % (k, rep2['summary'][k]['units']) for k in KINDS), (' (new: ' + ', '.join(bad) + ')') if bad else ''))
        if not ok:
            break
        data, TM, cur = nd, TMb, rep2; changed |= keys_all
    snap, moved = None, []
    if write and changed:
        snap, moved = save_ground(name, proj, data, changed)
        log('ground doctor: written (%s); snapshot %s%s' % (', '.join(sorted(changed)), snap, '; %d objects moved with the ground' % len(moved) if moved else ''))
    log('ground doctor after: ' + ', '.join('%s %d' % (k, cur['summary'][k]['units']) for k in KINDS))
    settings = {'terrainUV': data['terrainUV']} if 'terrainUV' in changed else {}
    return {'before': rep0['summary'], 'after': cur['summary'], 'steps': steps, 'snapshot': snap, 'findings': cur['findings'], 'settings': settings, 'moved': moved}


CHECKS = {'pflip': check_paint_flips, 'pspeck': check_paint_specks, 'ptooth': check_paint_teeth, 'fold': check_folds, 'fin': check_fins, 'tooth': check_teeth, 'spike': check_spikes, 'stretch': check_stretch, 'shading': check_shading, 'crack': check_cracks}


def examine(TM, kinds=KINDS, log=lambda m: None):
    """{'findings': [...], 'summary': {kind: {'places', 'units'}}} for the ground TM (geometry.terrain_mesh)"""
    out, summ = [], {}
    for k in kinds:
        t0 = time.time(); f = CHECKS[k](TM)
        out += f; summ[k] = {'places': len(f), 'units': int(sum(x['count'] for x in f))}
        log('  ground doctor: %-28s %4d places (%d) in %.1f s' % (LABEL[k], len(f), summ[k]['units'], time.time() - t0))
    out.sort(key=lambda f: (KINDS.index(f['kind']), -f['worst']))
    return {'findings': out, 'summary': summ}


def run(name, log=print, kinds=KINDS):
    proj = P.load_json(name)
    TM = G.terrain_mesh(name, proj, lambda m: None)
    return examine(TM, kinds, log)


if __name__ == '__main__':
    name = sys.argv[1] if len(sys.argv) > 1 else 'allotment'
    if '--fix' in sys.argv or '--try' in sys.argv:
        res = treat(name, write='--fix' in sys.argv)
        if '--json' in sys.argv:
            open(sys.argv[sys.argv.index('--json') + 1], 'w').write(json.dumps({k: v for k, v in res.items() if k != 'findings'}, indent=1))
        sys.exit(0)
    rep = run(name)
    if '--json' in sys.argv:
        open(sys.argv[sys.argv.index('--json') + 1], 'w').write(json.dumps(rep, indent=1))
    for k in KINDS:
        top = [f for f in rep['findings'] if f['kind'] == k][:5]
        for f in top:
            print('    %-8s at x %7.0f y %7.0f z %5.0f: %3d, worst %s %s' % (k, f['x'], f['y'], f['z'], f['count'], f['worst'], f['unit']))
