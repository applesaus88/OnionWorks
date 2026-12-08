"""Cut pieces of Pikmin 3 MAP geometry out as parts of an Apex object (user 2026-10-18 "compare it to Pikmin 3": the electrode bulb stands on
a post that is map geometry in Pikmin 3 - the cable rising from the floor (A_line) and the socket holder (battery_m) under bulb lb01).

cut(map, shapes, centre, radius) keeps every triangle whose centre lies within `radius` cm (horizontal) of `centre` (P3 x, z), drops triangles
that reach below the floor (y < floorMin), moves the pieces so the centre is the origin (y unchanged: the map floor there is y 0) and writes a
small geo json (the bfresdump layout: floats _p0 / _n0 / _u0 in rows of 4, indices) that staticobj.part_mesh reads like a model's own shapes.
usage: python3 -m apexfw.p3mapcut <map> <out.json> <cx> <cz> <radius> <shape> [<shape> ...]"""
import json, sys
from pathlib import Path
import numpy as np
_SSD = __import__('pathlib').Path(__file__).resolve().parents[3]      # the drive / folder that holds pikmin4-modkit

FW = Path(__file__).resolve().parent.parent
P3 = (_SSD / 'pikmin3/romfs/CMCmn')


def map_geo(name, work):
    """romfs/CMCmn/map/<name>.szs -> work/geo.json (+ decoded textures in work/tex), cached"""
    from . import szs, p3source
    work = Path(work); work.mkdir(parents=True, exist_ok=True)
    g = work / 'geo.json'
    if not g.exists():
        f = szs.read_szs(P3 / 'map' / (name + '.szs'))
        (work / 'model.bfres').write_bytes(f['model.bfres'])
        p3source._dn(p3source.BFRESDUMP, work / 'model.bfres', g)
    tex = work / 'tex'
    if not tex.exists() or not any(tex.glob('*.png')):
        import subprocess
        tex.mkdir(exist_ok=True)
        subprocess.run([sys.executable, str(p3source.BNTX), str(work / 'model.bfres'), str(tex)], capture_output=True)
    return json.loads(g.read_text())


def bone_offsets(geo):
    """map shapes hang on room bones (translation only in the Pikmin 3 maps): world = local + the bone chain's translation"""
    W = {}
    for i, b in enumerate(geo['bones']):
        p = np.array(b['pos'], np.float64)
        W[i] = (W[b['parent']] + p) if b['parent'] >= 0 else p
    for i, b in enumerate(geo['bones']):
        if any(abs(x) > 1e-6 for x in b['rot'][:3]) or any(abs(x - 1) > 1e-6 for x in b['scale']):
            raise ValueError('map bone %s is rotated / scaled: cut needs the full matrix' % b['name'])
    return W


def cut(geo, shapes, centre, radius, floor_min=-1.0):
    W = bone_offsets(geo)
    cx, cz = centre
    out = []
    for sn in shapes:
        s = next((x for x in geo['shapes'] if x['name'] == sn), None)
        if s is None:
            raise ValueError('no map shape %s' % sn)
        fl = s['floats']
        P = np.array(fl['_p0'], np.float64).reshape(-1, 4)[:, :3] + W[s['bone']]
        F = np.array(s['indices'], np.int64).reshape(-1, 3)
        C = P[F].mean(1)
        keep = (np.hypot(C[:, 0] - cx, C[:, 2] - cz) < radius) & (P[F][:, :, 1].min(1) >= floor_min)
        F = F[keep]
        used = np.unique(F)
        remap = -np.ones(len(P), np.int64); remap[used] = np.arange(len(used))
        Q = P[used] - np.array([cx, 0.0, cz])
        rows = lambda a: np.c_[a, np.zeros(len(a))].ravel().tolist()
        sh = {'name': sn + '__cut', 'material': s.get('material'), 'indices': remap[F].ravel().tolist(),
              'floats': {'_p0': rows(Q), '_n0': rows(np.array(fl['_n0'], np.float64).reshape(-1, 4)[used, :3])}}
        if '_u0' in fl:
            sh['floats']['_u0'] = np.array(fl['_u0'], np.float64).reshape(-1, 4)[used].ravel().tolist()
        out.append(sh)
    return {'shapes': out, 'materials': [m for m in geo['materials'] if m['name'] in {s.get('material') for s in out}],
            'cut': {'centre': [cx, cz], 'radius': radius, 'floorMin': floor_min}}


if __name__ == '__main__':
    mp, outp, cx, cz, r = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
    g = map_geo(mp, FW / 'work' / ('_map_' + mp))
    res = cut(g, sys.argv[6:], (cx, cz), r)
    Path(outp).write_text(json.dumps(res))
    for s in res['shapes']:
        P = np.array(s['floats']['_p0']).reshape(-1, 4)[:, :3]
        print('%s: %d triangles, height %.1f .. %.1f' % (s['name'], len(s['indices']) // 3, P[:, 1].min(), P[:, 1].max()))


def support_heights(geo, P, skip, anchors=(), rest=12.0, reach=80.0, smooth=15.0):
    """what each circuit vertex P (Pikmin 3 world) rests on: the highest map surface under it (any shape but `skip`: ground, rocks, walls)
    no higher than the vertex + 2 cm.  Vertices less than `rest` cm above their surface lie on it; their surface heights are averaged over
    `smooth` cm, and every vertex gets the inverse-distance mean of the resting surfaces within `reach` cm (a cable span hanging between a
    rock and the floor bends down with them instead of keeping its height).  anchors: (x, z) points that stand on the floor whatever is near
(the battery box and the copper contacts: a cable leaving a terminal keeps its height).  Returns the height to subtract per vertex (0 when nothing rests)."""
    from scipy.spatial import cKDTree
    W = bone_offsets(geo)
    lo, hi = P.min(0) - 50, P.max(0) + 50
    T = []
    for s in geo['shapes']:
        if s['name'] in skip:
            continue
        Q = np.array(s['floats']['_p0'], np.float64).reshape(-1, 4)[:, :3] + W[s['bone']]
        Tr = Q[np.array(s['indices'], np.int64).reshape(-1, 3)]
        k = (Tr[:, :, 0].max(1) >= lo[0]) & (Tr[:, :, 0].min(1) <= hi[0]) & (Tr[:, :, 2].max(1) >= lo[2]) & (Tr[:, :, 2].min(1) <= hi[2])
        T.append(Tr[k])
    T = np.concatenate(T)
    a, d1, d2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    det = d1[:, 0] * d2[:, 2] - d1[:, 2] * d2[:, 0]; ok = np.abs(det) > 1e-9
    a, d1, d2, det = a[ok], d1[ok], d2[ok], det[ok]
    bl = np.minimum(np.minimum(a, a + d1), a + d2); bh = np.maximum(np.maximum(a, a + d1), a + d2)
    sup = np.full(len(P), np.nan)
    for n, (x, y, z) in enumerate(P):
        k = (bl[:, 0] <= x) & (bh[:, 0] >= x) & (bl[:, 2] <= z) & (bh[:, 2] >= z) & (bl[:, 1] <= y + 2)
        if not k.any():
            continue
        px, pz = x - a[k, 0], z - a[k, 2]
        u = (px * d2[k, 2] - pz * d2[k, 0]) / det[k]; v = (d1[k, 0] * pz - d1[k, 2] * px) / det[k]
        h = a[k, 1] + u * d1[k, 1] + v * d2[k, 1]
        h = h[(u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (h <= y + 2)]
        if len(h):
            sup[n] = h.max()
    resting = ~np.isnan(sup) & (P[:, 1] - np.nan_to_num(sup) < rest)
    if not resting.any():
        return np.zeros(len(P))
    R = P[resting][:, [0, 2]]
    rs = sup[resting].copy()
    for i, nb in enumerate(cKDTree(R).query_ball_point(R, smooth)):
        rs[i] = sup[resting][nb].mean()
    if len(anchors):
        R = np.concatenate([R, np.asarray(anchors, np.float64)]); rs = np.concatenate([rs, np.zeros(len(anchors))])
    tr = cKDTree(R)
    out = np.zeros(len(P))
    for n, nb in enumerate(tr.query_ball_point(P[:, [0, 2]], reach)):
        if nb:
            d = np.hypot(*(R[nb] - P[n, [0, 2]]).T) + 1.0
            w = 1.0 / d ** 2
            out[n] = (w * rs[nb]).sum() / w.sum()
    return out


CIRCUIT_SHAPES = (('polySurface12_1__A_line', 'A_line', 'circuit__line'), ('polySurface12_1__copper__m', 'copper__m', 'circuit__copper'),
                  ('polySurface14_3__battery_m', 'battery_m', 'circuit__battery'))


def circuit_for_wire(geo, centre, radius, gap_a, gap_b, keep_out=(), drape=True):
    """the whole Pikmin 3 circuit of one bulb as RIGID shapes of the wire model (bone 0 = joint1): every cable (A_line), copper contact
    (copper__m) and battery piece (battery_m) within `radius` of `centre` (user 2026-10-18 "some cables are missing": the cut of 3.6 m around
    the battery left out the copper contacts and parts of the battery), minus `keep_out` [(x, z, r)] for the cables / sockets the bulb object
    brings itself (the copper contacts stay: the bulb has none).
    The gap (gap_a -> gap_b = the ends of the ConnectLine placement's spline, where the Pikmin stand) is the wire's axis: model +z along it, its
    middle at model z 50 (the grab bone joint6 / S_j000).  drape: every vertex is lowered by what it rests on in Pikmin 3, so
    the cable that runs over the rocks of map C (50-110 cm high) lies on the flat test floor instead of floating (support_heights).  joint1 is rotated -90 deg about y
    (its +x = model +z): local = R^T model.  Returns (shapes, model_of) - model_of(p) maps a Pikmin 3 world point into the wire model."""
    W = bone_offsets(geo)
    a, b = np.array(gap_a, np.float64), np.array(gap_b, np.float64)
    mid = (a + b) / 2; mid[1] = 0.0
    u = np.array([b[0] - a[0], 0.0, b[2] - a[2]]); u /= np.linalg.norm(u)
    x = np.array([u[2], 0.0, -u[0]])
    def model_of(p):
        p = np.asarray(p, np.float64)
        d = p - mid
        return np.stack([d @ x, d[..., 1], d @ u + 50.0], -1)
    Rt = np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]], np.float64).T          # joint1: EulerXYZ (0, -90 deg, 0)
    out = []
    anchors = []
    for sn, mat, name in CIRCUIT_SHAPES[1:]:                                   # the battery box + copper contacts stand on the floor
        s = next(q for q in geo['shapes'] if q['name'] == sn)
        P = np.array(s['floats']['_p0'], np.float64).reshape(-1, 4)[:, :3] + W[s['bone']]
        anchors.append(P[np.hypot(P[:, 0] - centre[0], P[:, 2] - centre[1]) < radius][:, [0, 2]])
    anchors = np.concatenate(anchors)
    for sn, mat, name in CIRCUIT_SHAPES:
        s = next(q for q in geo['shapes'] if q['name'] == sn)
        fl = s['floats']
        P = np.array(fl['_p0'], np.float64).reshape(-1, 4)[:, :3] + W[s['bone']]
        N = np.array(fl['_n0'], np.float64).reshape(-1, 4)[:, :3]
        F = np.array(s['indices'], np.int64).reshape(-1, 3)
        C = P[F].mean(1)
        keep = np.hypot(C[:, 0] - centre[0], C[:, 2] - centre[1]) < radius
        if mat != 'copper__m':
            for kx, kz, kr in keep_out:
                keep &= np.hypot(C[:, 0] - kx, C[:, 2] - kz) >= kr
        F = F[keep]
        used = np.unique(F); remap = -np.ones(len(P), np.int64); remap[used] = np.arange(len(used))
        Pu = P[used].copy()
        if drape:
            Pu[:, 1] -= support_heights(geo, Pu, {n for n, _, _ in CIRCUIT_SHAPES}, anchors)
        M = model_of(Pu); Mn = np.stack([N[used] @ x, N[used][:, 1], N[used] @ u], -1)
        L = M @ Rt.T; Ln = Mn @ Rt.T
        rows = lambda q: np.c_[q, np.zeros(len(q))].ravel().tolist()
        sh = {'name': name, 'material': mat, 'bone': 0, 'skinCount': 0, 'indices': remap[F].ravel().tolist(),
              'floats': {'_p0': rows(L), '_n0': rows(Ln)}, 'ints': {}, 'vtxCount': int(len(used))}
        if '_u0' in fl:
            sh['floats']['_u0'] = np.array(fl['_u0'], np.float64).reshape(-1, 4)[used].ravel().tolist()
        out.append(sh)
    return out, model_of
