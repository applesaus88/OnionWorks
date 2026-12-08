"""The ground's texture laid without seams (user 2026-10-30: 'there are still lines that i cant disappear with the smooth function'; the Fix stretched
texture brush made a slope worse). The old way laid the texture from above and switched every steep triangle to a side view (geometry.box_uv_steep):
wherever two neighbours fell on different sides of that switch (top / x side / y side) the texture broke in a hard line - about 16000 such edges on the
Allotment - and smoothing a slope only moved the line.

Here every grid point gets one pair of texture coordinates (cm), shared by all its triangles, so there is no seam anywhere:
Cost: 2 s at 513 x 513 (the Allotment), 25 s and 2.5 GB at 1025 x 1025 (the editor asks less often on such maps).
  1. every triangle is laid flat by turning it about its level line (along the level line nothing changes, down the slope its real length goes along
     the plan's downhill direction); the coordinates are the least-squares fit of all those laid-flat triangles, each weighted by its real area
     (cotangent Laplacian - one sparse solve per coordinate);
  2. a few as-rigid-as-possible rounds: each triangle may turn its texture to fit its neighbours better, then the fit again.
Flat ground comes out exactly as the plain mapping (u = x, v = y). A mesa or a curved cliff cannot be unrolled flat; what does not fit is shared
smoothly over the ground around it instead of breaking in a line. Measured on the Allotment (texture shape kept, 1 = perfect, area-weighted):
  slope   0-20  20-35  35-45  45-60  60-75  75-90 deg
  box     .973   .892   .747   .724   .848   .883      + about 16000 seam edges
  this    .949   .953   .930   .899   .896   .853      no seams
The editor asks the backend for the same coordinates (POST /api/terrain-uv), so it shows what the build makes.
Tried and kept out (2026-10-30, measured on the Allotment): more rounds (8 / 15: same), clamping negative cotangent weights per angle or per edge
(fewer extreme spots but worse everywhere else: steep faces .87 -> .65), a minimum weight for small triangles (no change), reweighting badly stretched triangles (43 -> 24 below 1:3 on the Allotment, but +4 s per solve: the editor waits for it after every sculpt). What is left (ground doctor: 24 places vs 49 with the box mapping) are
small triangles at cliff feet where the cliff lines pull two points close together."""
import numpy as np

ROUNDS = 3              # as-rigid-as-possible rounds (measured: 3 give nearly all of 6)


def grid_faces(h):
    """the grid's triangles as the build cuts them (meshio.best_diagonal): (n-1)^2 * 2 x 3 point indices, (a, c, b) + (b, c, d) or (a, c, d) + (a, d, b)"""
    from . import meshio
    n = h.shape[0]
    idx = np.arange(n * n).reshape(n, n)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel()
    alt = meshio.best_diagonal(h).ravel()
    return np.concatenate([np.where(alt[:, None], np.stack([a, c, d], 1), np.stack([a, c, b], 1)),
                           np.where(alt[:, None], np.stack([a, d, b], 1), np.stack([b, c, d], 1))]).astype(np.int64)


def _frames(P, F):
    """per triangle: its unit normal, level line c and slope line f (in its plane, c x f = up), the plan's downhill direction p, twice its area"""
    e1, e2 = P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]
    nr = np.cross(e1, e2); a2 = np.linalg.norm(nr, axis=1); nn = nr / np.maximum(a2, 1e-12)[:, None]
    nu = np.where(nn[:, 2:3] < 0, -nn, nn)
    c = np.stack([-nu[:, 1], nu[:, 0], np.zeros(len(nu))], 1)            # z x n: the level line
    cl = np.linalg.norm(c, axis=1); flat = cl < 1e-6
    c = np.where(flat[:, None], np.array([1.0, 0.0, 0.0]), c / np.maximum(cl, 1e-12)[:, None])
    f = np.cross(nu, c)
    p = f[:, :2] / np.maximum(np.linalg.norm(f[:, :2], axis=1), 1e-12)[:, None]
    p = np.where(flat[:, None], np.array([0.0, 1.0]), p)
    return nn, c, f, p, a2


def unwrap(h, cell, origin=(0.0, 0.0), ox=None, oy=None, rounds=ROUNDS):
    """texture coordinates in cm (U, V: n x n) of every grid point of the heights h with the sideways moves ox / oy (cm; the cliff lines);
    their mean is the plain mapping's, so flat ground keeps exactly the old texture"""
    from scipy import sparse
    import scipy.sparse.linalg as sla
    h = np.asarray(h, np.float64); n = h.shape[0]
    J, I = np.meshgrid(np.arange(n, dtype=np.float64), np.arange(n, dtype=np.float64))
    X = origin[0] + J * cell + (0 if ox is None else np.asarray(ox, np.float64).reshape(n, n))
    Y = origin[1] + I * cell + (0 if oy is None else np.asarray(oy, np.float64).reshape(n, n))
    P = np.stack([X.ravel(), Y.ravel(), h.ravel()], 1); F = grid_faces(h); nv = len(P)
    i, j, k = F[:, 0], F[:, 1], F[:, 2]

    def cot(a, b, c_):                                                    # cot of the angle at a
        u, v = P[b] - P[a], P[c_] - P[a]
        return (u * v).sum(1) / np.maximum(np.linalg.norm(np.cross(u, v), axis=1), 1e-12)
    ci, cj, ck = cot(i, j, k), cot(j, k, i), cot(k, i, j)
    W = sparse.coo_matrix((0.5 * np.concatenate([ci, ci, cj, cj, ck, ck]), (np.concatenate([j, k, k, i, i, j]), np.concatenate([k, j, i, k, j, i]))), shape=(nv, nv)).tocsr()
    L = (sparse.diags(np.asarray(W.sum(1)).ravel()) - W + sparse.identity(nv) * 1e-8).tocsc()
    solve = sla.splu(L, permc_spec='MMD_AT_PLUS_A', options=dict(SymmetricMode=True)).solve     # measured fastest for this matrix (1.2 s at 513 x 513)
    nn, c, f, p, a2 = _frames(P, F)
    gphi = (np.cross(nn, P[k] - P[j]), np.cross(nn, P[i] - P[k]), np.cross(nn, P[j] - P[i]))    # 2A grad(phi) of the three corners
    mx, my = X.mean(), Y.mean()

    def fit(gu, gv):
        out = []
        for g, m in ((gu, mx), (gv, my)):
            b = np.zeros(nv)
            for idx, gp in zip((i, j, k), gphi):
                b += np.bincount(idx, 0.5 * (g * gp).sum(1), nv)           # sum over triangles of A g . grad(phi)
            x = solve(b)
            out.append(x - x.mean() + m)
        return out
    # 1: every triangle laid flat about its level line: u(w) = (w.c) c_x + (w.f) p_x
    U, V = fit(c[:, 0:1] * c + p[:, 0:1] * f, c[:, 1:2] * c + p[:, 1:2] * f)
    # 2: each triangle's best turn of the current fit (as-rigid-as-possible), then the fit again
    for _ in range(rounds):
        Gu = sum(U[idx][:, None] * gp for idx, gp in zip((i, j, k), gphi)) / np.maximum(a2, 1e-12)[:, None]
        Gv = sum(V[idx][:, None] * gp for idx, gp in zip((i, j, k), gphi)) / np.maximum(a2, 1e-12)[:, None]
        Jm = np.stack([np.stack([(Gu * c).sum(1), (Gu * f).sum(1)], 1), np.stack([(Gv * c).sum(1), (Gv * f).sum(1)], 1)], 1)
        th = np.arctan2(Jm[:, 1, 0] - Jm[:, 0, 1], Jm[:, 0, 0] + Jm[:, 1, 1])     # the turn closest to it (2 x 2 polar decomposition, exact)
        cs, sn = np.cos(th)[:, None], np.sin(th)[:, None]
        U, V = fit(cs * c - sn * f, sn * c + cs * f)
    return U.reshape(n, n), V.reshape(n, n)


def distortion(verts, faces, uvs):
    """per triangle: (smallest / largest stretch of its texture -> ground mapping, its normal's z); 1 = the texture keeps its shape"""
    V = np.asarray(verts, np.float64); F = np.asarray(faces); T = np.asarray(uvs, np.float64)
    e1, e2 = V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]
    u1, u2 = T[F[:, 1]] - T[F[:, 0]], T[F[:, 2]] - T[F[:, 0]]
    nr = np.cross(e1, e2); ln = np.maximum(np.linalg.norm(nr, axis=1), 1e-12)
    b1 = e1 / np.maximum(np.linalg.norm(e1, axis=1), 1e-12)[:, None]; b2 = np.cross(nr / ln[:, None], b1)
    Pm = np.stack([np.stack([(e1 * b1).sum(1), (e1 * b2).sum(1)], 1), np.stack([(e2 * b1).sum(1), (e2 * b2).sum(1)], 1)], 1)
    Q = np.stack([u1, u2], 1)
    det = Pm[:, 0, 0] * Pm[:, 1, 1] - Pm[:, 0, 1] * Pm[:, 1, 0]
    ok = np.abs(det) > 1e-9
    Pi = np.zeros_like(Pm)
    Pi[ok, 0, 0], Pi[ok, 0, 1], Pi[ok, 1, 0], Pi[ok, 1, 1] = Pm[ok, 1, 1] / det[ok], -Pm[ok, 0, 1] / det[ok], -Pm[ok, 1, 0] / det[ok], Pm[ok, 0, 0] / det[ok]
    sv = np.linalg.svd(np.einsum('kij,kjl->kil', Pi, Q), compute_uv=False)
    return np.where(ok, sv[:, 1] / np.maximum(sv[:, 0], 1e-12), 1.0), np.abs(nr[:, 2]) / ln


def mode(tset):
    """'seamless' (this, the default) or 'box' (the old top / side mapping) from settings.terrainUV"""
    return 'box' if (tset or {}).get('mode') == 'box' else 'seamless'
