"""Smooth, slightly random borders between ground layers (S82, user 2026-10-23: 'some kind of post processing that can make these transitions
smooth and a bit random', screenshot of the saw-tooth moss / sand border). A ground piece wears one layer's material, so the border stays a line -
but no longer along the 50 cm grid: the paint is blurred a little (edge blur, m), each layer gets a gentle value-noise wobble (edge randomness),
and every triangle where two layers meet is cut exactly where their scores are equal (a smooth, organic curve through the triangle).
The editor's preview (ui/js/terrainview.js) does the same with the same noise, so the editor shows what the game gets."""
import numpy as np

DEFAULT = {'blur': 1.0, 'rough': 0.5, 'rim': 1.0}          # m, 0..1, 0..1 (S85: round cliff edges)


def settings(proj):
    e = dict(DEFAULT); e.update(((proj.get('settings') or {}).get('terrainEdge')) or {})
    return float(e['blur']), float(e['rough'])


def _hash(ix, iy, seed):
    """value noise lattice: the same integer hash as terrainview.js (uint32 wrap-around)"""
    h = (ix.astype(np.uint32) * np.uint32(374761393) + iy.astype(np.uint32) * np.uint32(668265263) + np.uint32(seed * 144665 + 1013904223))
    h = (h ^ (h >> np.uint32(13))) * np.uint32(1274126177)
    h = h ^ (h >> np.uint32(16))
    return h.astype(np.float64) / 4294967296.0


def noise(x, y, seed):
    """smooth noise in -1..1 at world positions (cm): two octaves, 150 cm and 60 cm"""
    out = np.zeros(np.shape(x))
    for period, amp, s in ((150.0, 0.7, 0), (60.0, 0.3, 17)):
        fx, fy = np.asarray(x) / period, np.asarray(y) / period
        ix, iy = np.floor(fx).astype(np.int64), np.floor(fy).astype(np.int64)
        tx, ty = fx - ix, fy - iy
        tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
        a, b = _hash(ix, iy, seed + s), _hash(ix + 1, iy, seed + s)
        c, d = _hash(ix, iy + 1, seed + s), _hash(ix + 1, iy + 1, seed + s)
        out += amp * ((a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty)
    return out * 2 - 1


def _box(a, r, axis):
    if r < 1:
        return a
    pad = [(0, 0)] * a.ndim; pad[axis] = (r, r)
    p = np.pad(a, pad, mode='edge')
    c = np.cumsum(p, axis=axis, dtype=np.float64)
    c = np.concatenate([np.zeros_like(np.take(c, [0], axis=axis)), c], axis=axis)
    n = a.shape[axis]
    return (np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis) - np.take(c, np.arange(0, n), axis=axis)) / (2 * r + 1)


def scores(weights, cell, origin, blur_m, rough):
    """n x n x 8 layer scores: the paint (0..255) blurred twice over blur_m, plus rough x 90 of each layer's own noise"""
    r = int(round(blur_m * 100 / cell / 2))
    s = weights.astype(np.float64)
    for _ in range(2):
        s = _box(_box(s, r, 0), r, 1)
    if rough > 0:
        n = s.shape[0]
        jj, ii = np.meshgrid(np.arange(n), np.arange(n))
        x, y = origin[0] + jj * cell, origin[1] + ii * cell
        for l in range(s.shape[2]):
            if weights[..., l].any():
                s[..., l] += rough * 90.0 * noise(x, y, 7 + l)
    return s


STEEP_NZ = 0.6                    # a triangle steeper than ~53 degrees is a wall: a border through it slides to the wall's foot (S85: sand teeth climbed the rock walls)


def split_triangle(tri, sc):
    """tri: 3 corner records; sc: 3 x 8 scores -> [(layer, [(corner_a, corner_b, t) x 3])] pieces; a point is corner_a + t (corner_b - corner_a)"""
    win = [int(np.argmax(sc[k])) for k in range(3)]
    tot = sc.sum(axis=0)
    if win[0] == win[1] == win[2]:
        return [(win[0], [(0, 0, 0.0), (1, 1, 0.0), (2, 2, 0.0)])]
    cand = sorted(set(win), key=lambda l: -tot[l])
    A, B = cand[0], cand[1]
    f = [sc[k][A] - sc[k][B] for k in range(3)]
    pos = [k for k in range(3) if f[k] >= 0]; neg = [k for k in range(3) if f[k] < 0]
    one, two, L1, L2 = (pos, neg, A, B) if len(pos) == 1 else (neg, pos, B, A)
    o = one[0]; p, q = [k for k in (0, 1, 2) if k != o]
    tp = f[o] / (f[o] - f[p]); tq = f[o] / (f[o] - f[q])
    P, Q = (o, p, tp), (o, q, tq)
    # keep the corner order (winding): o, p, q is the triangle's own order rotated
    order = [o, p, q] if (p - o) % 3 == 1 else [o, q, p]
    if order[1] == p:
        tri1 = [(o, o, 0.0), P, Q]
        quad = [P, (p, p, 0.0), (q, q, 0.0), Q]
    else:
        tri1 = [(o, o, 0.0), Q, P]
        quad = [Q, (q, q, 0.0), (p, p, 0.0), P]
    return [(L1, tri1), (L2, [quad[0], quad[1], quad[2]]), (L2, [quad[0], quad[2], quad[3]])]


# ---------------------------------------------------------------- S85: round cliff edges (user 2026-10-23: 'yes add the automatic rim smoothing')
# A cliff's rim and foot follow the 50 cm height grid: in plan view they zig-zag. The points on a rim slide sideways along it towards the mean of
# their rim neighbours (same level, also on a cliff); heights never change, a point moves at most RIM_MAX of a grid step, and a triangle that
# would turn over keeps its points (no holes). The visual mesh, the collision and the editor's preview (terrainview.js) use the same offsets.
RIM_MAX = 0.35
RIM_DH = 0.9                      # a 'cliff' step: more than 0.9 grid steps of height between neighbours (~42 degrees)


def rim_strength(proj):
    e = ((proj.get('settings') or {}).get('terrainEdge')) or {}
    return float(e.get('rim', 1.0))


def _tri_normals(x, y, h, cell):
    """normals of the grid's two triangles per cell (a c b), (b c d) for the point positions x, y (cm) and heights h"""
    P = np.stack([x, y, h], -1)
    a, b, c, d = P[:-1, :-1], P[:-1, 1:], P[1:, :-1], P[1:, 1:]
    n1 = np.cross(c - a, b - a); n2 = np.cross(c - b, d - b)
    return n1, n2


def rim_offsets(h, cell, strength=1.0, passes=2):
    """(dx, dy) in cm per grid point (n x n)"""
    n = h.shape[0]
    dx = np.zeros((n, n)); dy = np.zeros((n, n))
    if strength <= 0:
        return dx, dy
    H = np.pad(h.astype(np.float64), 1, mode='edge')
    nb = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    diffs = np.stack([H[1 + a:n + 1 + a, 1 + b:n + 1 + b] - h for a, b in nb])          # 8 x n x n
    D = np.abs(diffs).max(axis=0)
    cliff = D > RIM_DH * cell
    C = np.pad(cliff, 1)
    for _ in range(passes):
        sx = np.zeros((n, n)); sy = np.zeros((n, n)); cnt = np.zeros((n, n))
        for k, (a, b) in enumerate(nb):
            same = (np.abs(diffs[k]) < 0.5 * np.maximum(D, 1e-6)) & C[1 + a:n + 1 + a, 1 + b:n + 1 + b]   # a rim neighbour: same level, on a cliff
            ndx = np.pad(dx, 1, mode='edge')[1 + a:n + 1 + a, 1 + b:n + 1 + b]; ndy = np.pad(dy, 1, mode='edge')[1 + a:n + 1 + a, 1 + b:n + 1 + b]
            sx += np.where(same, b * cell + ndx, 0); sy += np.where(same, a * cell + ndy, 0); cnt += same
        m = cliff & (cnt >= 2)
        tx = np.where(m, sx / np.maximum(cnt, 1), dx); ty = np.where(m, sy / np.maximum(cnt, 1), dy)
        dx = dx + (tx - dx) * 0.5 * strength * m; dy = dy + (ty - dy) * 0.5 * strength * m
        r = np.hypot(dx, dy); lim = RIM_MAX * cell; f = np.where(r > lim, lim / np.maximum(r, 1e-9), 1.0)
        dx *= f; dy *= f
    # no triangle may turn over: points of a triangle whose normal turned by more than 60 degrees go back (halfway, then fully)
    jj, ii = np.meshgrid(np.arange(n) * cell, np.arange(n) * cell)
    o1, o2 = _tri_normals(jj, ii, h, cell)
    for k in range(5):
        n1, n2 = _tri_normals(jj + dx, ii + dy, h, cell)
        def bad(nn, oo):
            return (nn * oo).sum(-1) < 0.5 * np.linalg.norm(nn, axis=-1) * np.linalg.norm(oo, axis=-1)
        b1, b2 = bad(n1, o1), bad(n2, o2)
        if not (b1.any() or b2.any()):
            break
        fix = np.zeros((n, n), bool)
        fix[:-1, :-1] |= b1; fix[1:, :-1] |= b1; fix[:-1, 1:] |= b1
        fix[:-1, 1:] |= b2; fix[1:, :-1] |= b2; fix[1:, 1:] |= b2
        s = 0.5 if k < 3 else 0.0
        dx[fix] *= s; dy[fix] *= s
    return dx, dy
