"""Floor stats (L3, user 2026-10-26: the AI overworlds looked "empty"): how a map's walkable floor is shaped and dressed, measured the same way
for Nintendo's maps (the floor of the baked Pikmin navmesh) and for editor projects (the reachable heightfield ground). Calibrates the editor's
checklist rows "Big features" and "Rolling ground".

    python3 -m backend.floorstats Main/Area/Area001 apex-potting-shed ...

Per map: reachable m2 | share > 6 / 10 m from a piece 3 m+ tall | share > 4 m from a piece 1 m+ tall | pieces 3 m+ per 100 m2 | floor height sd |
share flatter than 3 deg. Pieces over 15 m across are ground (slabs, cliffs, walls), not features. Measured 2026-10-26:
  Nintendo Area001/002/003/004/006: 0.7 - 1.2 big per 100 m2, 27 - 38 % flat; Area010 (house) 2.7 and 55 %
  AI overworlds (first six Apex maps): 0.2 - 1.9 big per 100 m2, 66 - 74 % flat
Caves cannot be measured: their navmesh is in the module sublevels.
"""
import sys, json, math, struct
import numpy as np
from scipy import ndimage
from . import mapgeom as MG, gamemeshes as GM, terrain as TR, aibuild as AB
C = 100.0   # 1 m cells

def verts(pkg):
    b = GM.mesh_binary(pkg); nv, nf = struct.unpack('<II', b[:8])
    v = np.frombuffer(b[8:8 + nv * 12], '<f4').reshape(-1, 3).astype(np.float64)
    o = 8 + nv * 12 * 2 + nv * 8
    f = np.frombuffer(b[o:o + nf * 12], '<u4').reshape(-1, 3).astype(np.int64)
    return v, f

def measure(H, feats, label, R=None):
    """H: floor height grid (cm, -inf = none); feats: [(x0, y0, x1, y1, h)] in cells"""
    n = H.shape[0]; ok = np.isfinite(H)
    step = C * math.tan(math.radians(50))
    # connected walkable regions (4-neighbour, step <= 50 deg)
    lab = -np.ones(H.shape, np.int64); k = 0
    if R is not None:      # the floor is given (a navmesh): no flood
        ok = np.zeros(H.shape, bool); ok[0, 0] = True
    from collections import deque
    sizes = {}
    for i0 in range(0, n, 3):
        for j0 in range(0, n, 3):
            if not ok[i0, j0] or lab[i0, j0] >= 0: continue
            q = deque([(i0, j0)]); lab[i0, j0] = k; s = 0
            while q:
                i, j = q.popleft(); s += 1
                for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    a, b = i + di, j + dj
                    if 0 <= a < n and 0 <= b < n and ok[a, b] and lab[a, b] < 0 and abs(H[a, b] - H[i, j]) <= step:
                        lab[a, b] = k; q.append((a, b))
            sizes[k] = s; k += 1
    main = max(sizes, key=sizes.get)
    if R is None: R = lab == main
    big = np.zeros(H.shape, bool); mid = np.zeros(H.shape, bool)
    for x0, y0, x1, y1, h in feats:
        if max(x1 - x0, y1 - y0) > 15: continue      # ground slabs, cliffs and walls (their box covers the floor), not features on it
        i0, i1 = max(0, int(y0)), min(n, int(math.ceil(y1)) + 1); j0, j1 = max(0, int(x0)), min(n, int(math.ceil(x1)) + 1)
        if i0 >= i1 or j0 >= j1: continue
        if h >= 300: big[i0:i1, j0:j1] = True
        if h >= 100: mid[i0:i1, j0:j1] = True
    db = ndimage.distance_transform_edt(~big); dm = ndimage.distance_transform_edt(~mid)
    r = R.sum()
    hz = H[R]; gy, gx = np.gradient(np.where(R, H, np.nan)); sl = np.hypot(gx, gy)[R]
    flat = np.nanmean(sl < 5)   # < 3 deg
    print('%-28s reach %6d m2 | >6 m from a 3 m+ piece %4.0f %% | >10 m %4.0f %% | >4 m from a 1 m+ piece %4.0f %% | big per 100 m2 %.1f | floor height sd %.1f m, flat %.0f %%' % (
        label, r, 100 * (db[R] > 6).mean(), 100 * (db[R] > 10).mean(), 100 * (dm[R] > 4).mean(),
        100 * sum(1 for f in feats if f[4] >= 300 and max(f[2] - f[0], f[3] - f[1]) <= 15) / max(r, 1), np.std(hz) / 100, 100 * flat), flush=True)

def nintendo(mp):
    """a game map: the floor = its baked Pikmin navmesh (water left out); features = its scenery meshes"""
    vis = [x for x in MG.map_geometry(mp) if x['kind'] == 'visual' and '/Terrain/' in x.get('mesh', '')]
    cache = {}
    from . import modimport as MI
    fl = MI.game_floor(mp); T = np.concatenate([np.array(v, float).reshape(-1, 3) for k_, v in fl.items() if 'Water' not in k_])
    lo = T[:, :2].min(0) - 500; hi = T[:, :2].max(0) + 500; n = int(max(hi - lo) / C) + 2
    H = TR.rasterize_mesh_to_heightfield(T, np.arange(len(T)).reshape(-1, 3), n, C, origin=tuple(lo), mode='max')
    # the rasteriser fills empty cells with the lowest height: a mask pass with z = 1 and one dummy triangle at z = 0 in a corner
    T1 = np.vstack([np.c_[T[:, :2], np.ones(len(T))], [[lo[0], lo[1], 0], [lo[0] + 50, lo[1], 0], [lo[0], lo[1] + 50, 0]]])
    R = TR.rasterize_mesh_to_heightfield(T1, np.arange(len(T1)).reshape(-1, 3), n, C, origin=tuple(lo), mode='max') > 0.5
    feats = []
    for x in vis:
        nm = x['mesh'].split('/')[-1]
        try:
            if nm not in cache: v, _ = verts(x['mesh']); cache[nm] = (v.min(0), v.max(0))
        except Exception: continue
        a, b = cache[nm]; M = np.array(x['m'], float).reshape(4, 4)
        cs = np.array([[p, q, r] for p in (a[0], b[0]) for q in (a[1], b[1]) for r in (a[2], b[2])]) @ M[:3, :3].T + M[:3, 3]
        mn, mx = cs.min(0), cs.max(0)
        feats.append(((mn[0] - lo[0]) / C, (mn[1] - lo[1]) / C, (mx[0] - lo[0]) / C, (mx[1] - lo[1]) / C, mx[2] - mn[2]))
    measure(H, feats, mp.split('/')[-1], R)

def ai(proj):
    """an editor project: the floor = ground reachable at 50 deg or less (the largest joined region); features = its props"""
    from . import project as PR
    d = PR.load_json(proj); t = d['terrain']; n0 = t['n']; c0 = t['cell']
    h0 = PR.load_height(proj).astype(np.float64)
    try:
        h0[PR.load_u8(proj, 'terrain/holes.u8', n0) > 0] = -np.inf
    except Exception: pass
    k = int(C / c0); n = n0 // k
    H = h0[:n * k, :n * k].reshape(n, k, n, k).max(axis=(1, 3))      # rows = y, cols = x (editor heightfield)
    lo = t['origin']; sz = GM.prop_sizes(); feats = []
    for e in d['entities']:
        if e.get('kind') != 'prop': continue
        s = sz.get((e.get('meshPkg') or '').split('/')[-1])
        if not s: continue
        sc = abs((e.get('scale') or [1, 1, 1])[0]); yaw = e.get('yaw') or (e.get('rot') or [0, 0, 0])[1]
        px, py = AB.pivot_for(0, 0, [s[3], s[4]], yaw, sc)
        cx, cy = e['pos'][0] - px, e['pos'][1] - py; w, dd = s[0] * 50 * sc, s[1] * 50 * sc; r = max(w, dd)
        feats.append(((cx - r - lo[0]) / C, (cy - r - lo[1]) / C, (cx + r - lo[0]) / C, (cy + r - lo[1]) / C, s[2] * 100 * sc))
    # props 1 m+ tall are obstacles, not floor
    measure(H, feats, proj)

if __name__ == '__main__':
    for a in sys.argv[1:]:
        (nintendo if a.startswith(('Main/', 'Madori/')) else ai)(a)
