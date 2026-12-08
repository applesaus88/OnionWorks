"""Nintendo ground made moldable (user 2026-12-06: "just try to push the points"). The editor's Terrain brush on a game overworld paints one
height change field (project 'groundSculpt': {cell: cm, d: {'i,j': cm}}, game coordinates, bilinear between cell corners - ui/js/gsculpt.js
dzAt). The build pushes the points of the game's own files by that field, in place (same sizes, nothing else in them changes):

- ground models (Terrain/Area/AreaNNN/Grounds/Bases = ground + painted edge overlays, Grounds/Hills = hill models): every LOD's positions
  (FPositionVertexBuffer: u32 12, u32 n, u32 12, u32 n, n * float3), their normals / tangents (int8, turned by the field's slope) and the
  mesh bounds (FBoxSphereBounds origin, extent, radius - every copy found in the .uexp);
- the walking collision (MergeCollisions/..._MC_Terrain_MRG): the PhysX 3.4 cooked triangle mesh ('NXS' 1 'MESH' v14, midphase 0 = RTree):
  vertices (little-endian float3), its AABB after the tree, the RTree (big-endian, 112-byte pages minx[4] miny[4] minz[4] maxx[4] maxy[4]
  maxz[4] ptr[4]; ptr bit 0 = leaf, (ptr >> 5) first triangle, ((ptr >> 1) & 15) + 1 triangles; else byte offset of the child page) refitted
  bottom-up, its overall bounds; plus the mesh's draw copy (render positions + bounds). Measured on Area001 2026-12-06: every leaf box holds
  its triangles exactly, children always after their parent, 67,828 triangles in 19,414 leaves;
- the baked navigation (levels_edit.add_nav_links -> shift_nav): polygon + detail vertices, each tile's height range, the BV tree.

Objects are not moved. Game-untested."""
import math, struct
import numpy as np
from . import config

GROUND_RE = r'/Terrain/Area/Area\d+/(Rooms/)?Grounds?/(?!stg_Area\d+_(Ceiling|Wall))|/MergeCollisions/[^/]*MC_Terrain_MRG'   # every Grounds folder (2026-12-06: Serene Shores' SandCastles were missed)


def is_ground(pkg):
    import re
    return bool(pkg) and bool(re.search(GROUND_RE, pkg)) and not re.search(r'_Air$', pkg, re.I)


class Field:
    """the height change field: dz(x, y) bilinear between cell corners (the editor's dzAt)"""
    def __init__(self, gs):
        self.cell = float((gs or {}).get('cell') or 50)
        d = (gs or {}).get('d') or {}
        ij = np.array([[int(a) for a in k.split(',')] for k in d], dtype=np.int64).reshape(-1, 2)
        self.empty = not len(ij)
        if self.empty:
            return
        self.i0, self.j0 = ij[:, 0].min() - 1, ij[:, 1].min() - 1
        w, h = ij[:, 0].max() - self.i0 + 3, ij[:, 1].max() - self.j0 + 3
        self.g = np.zeros((w, h), np.float64)
        for (i, j), v in zip(ij, d.values()):
            self.g[i - self.i0, j - self.j0] = float(v)
        lo = np.array([self.i0 * self.cell, self.j0 * self.cell]); hi = lo + np.array([w - 1, h - 1]) * self.cell
        self.box = (lo, hi)

    def dz(self, x, y):
        x = np.asarray(x, np.float64); y = np.asarray(y, np.float64)
        if self.empty:
            return np.zeros(np.broadcast(x, y).shape)
        fx, fy = x / self.cell - self.i0, y / self.cell - self.j0
        i, j = np.floor(fx).astype(np.int64), np.floor(fy).astype(np.int64)
        tx, ty = fx - i, fy - j
        W, H = self.g.shape
        def at(a, b):
            ok = (a >= 0) & (a < W) & (b >= 0) & (b < H)
            return np.where(ok, self.g[np.clip(a, 0, W - 1), np.clip(b, 0, H - 1)], 0.0)
        return (at(i, j) * (1 - tx) * (1 - ty) + at(i + 1, j) * tx * (1 - ty) + at(i, j + 1) * (1 - tx) * ty + at(i + 1, j + 1) * tx * ty)

    def slope(self, x, y, e=5.0):
        return (self.dz(x + e, y) - self.dz(x - e, y)) / (2 * e), (self.dz(x, y + e) - self.dz(x, y - e)) / (2 * e)


def _mat(m):
    return np.array(m, np.float64).reshape(4, 4)          # row-major UE matrix: world = M @ [x, y, z, 1]


def position_buffers(d: bytes):
    """[(offset of the float3 data, n)] of every FPositionVertexBuffer (any coordinate range; meshdeform's finder stops at 50 m)"""
    out, pat, i = [], struct.pack('<I', 12), d.find(struct.pack('<I', 12))
    while 0 <= i and i + 16 <= len(d):
        n = struct.unpack_from('<I', d, i + 4)[0]
        if 3 <= n < 4000000 and d[i + 8:i + 16] == struct.pack('<II', 12, n) and i + 16 + 12 * n <= len(d):
            P = np.frombuffer(d, '<f4', 3 * n, i + 16)
            if np.isfinite(P).all() and np.abs(P).max() < 1e6:
                out.append((i + 16, n)); i += 16 + 12 * n; continue
        i = d.find(pat, i + 1)
    return out


def _bounds_spots(d: bytes, lo, hi):
    """offsets of FBoxSphereBounds (origin3, extent3, radius) that match the box lo..hi (within 1 cm)"""
    org, ext = (lo + hi) / 2, (hi - lo) / 2
    out = []
    for s in range(4):
        A = np.frombuffer(d, '<f4', (len(d) - s) // 4, s)
        with np.errstate(invalid='ignore'):
            cand = np.where(np.abs(A[:-7] - org[0]) < 1.0)[0]
        for k in cand:
            if np.allclose(A[k:k + 3], org, atol=1.0) and np.allclose(A[k + 3:k + 6], ext, atol=1.0) and A[k + 6] > 0:
                out.append(s + 4 * int(k))
    return out


def _patch_bounds(d: bytearray, old_lo, old_hi, new_lo, new_hi):
    spots = _bounds_spots(bytes(d), old_lo, old_hi)
    lo, hi = np.minimum(old_lo, new_lo), np.maximum(old_hi, new_hi)
    for o in spots:
        r0 = struct.unpack_from('<f', d, o + 24)[0]
        org, ext = (lo + hi) / 2, (hi - lo) / 2
        struct.pack_into('<7f', d, o, *org, *ext, max(r0, float(np.linalg.norm(ext))))
    return len(spots)


def _tangent_buffer(d: bytes, off: int, n: int):
    """offset of the TangentsData right after a position buffer (meshdeform.tangent_buffer layout), or None"""
    from . import meshdeform as MD
    try:
        return MD.tangent_buffer(d, off, n)
    except Exception:
        return None


def _push_positions(d: bytearray, F: Field, M, turn=True):
    """every position buffer of a mesh file pushed by the field (M: the mesh's world matrix); -> (buffers changed, largest move, box before, after)"""
    A = M[:3, :3]; Ai = np.linalg.inv(A); t = M[:3, 3]
    nb, big, lo0, hi0, lo1, hi1 = 0, 0.0, None, None, None, None
    for off, n in position_buffers(bytes(d)):
        P = np.frombuffer(bytes(d[off:off + 12 * n]), '<f4').reshape(-1, 3).astype(np.float64)
        Wp = P @ A.T + t
        dz = F.dz(Wp[:, 0], Wp[:, 1])
        if np.abs(dz).max() < 0.5:
            continue
        Q = P + (Ai @ np.array([0.0, 0.0, 1.0]))[None, :] * dz[:, None]
        d[off:off + 12 * n] = Q.astype('<f4').tobytes()
        nb += 1; big = max(big, float(np.abs(dz).max()))
        if lo0 is None or n > 0:
            lo0 = P.min(0) if lo0 is None else np.minimum(lo0, P.min(0)); hi0 = P.max(0) if hi0 is None else np.maximum(hi0, P.max(0))
            lo1 = Q.min(0) if lo1 is None else np.minimum(lo1, Q.min(0)); hi1 = Q.max(0) if hi1 is None else np.maximum(hi1, Q.max(0))
        to = _tangent_buffer(bytes(d), off, n) if turn else None
        if to is not None:                                        # normal n' = J^-T n, tangent t' = J t (J: world z += dz(x, y))
            raw = np.frombuffer(bytes(d[to:to + 8 * n]), np.int8).reshape(-1, 8).astype(np.float64) / 127.0
            a, b = F.slope(Wp[:, 0], Wp[:, 1])
            moved = (np.abs(a) + np.abs(b)) > 1e-4
            if moved.any():
                Nw = raw[:, 4:7] @ np.linalg.inv(A)              # local normal -> world (inverse transpose)
                Nw = np.stack([Nw[:, 0] - a * Nw[:, 2], Nw[:, 1] - b * Nw[:, 2], Nw[:, 2]], 1)
                Nl = Nw @ A                                         # world -> local
                Tw = raw[:, 0:3] @ A.T
                Tw = np.stack([Tw[:, 0], Tw[:, 1], Tw[:, 2] + a * Tw[:, 0] + b * Tw[:, 1]], 1)
                Tl = Tw @ Ai.T
                Nl /= np.maximum(np.linalg.norm(Nl, axis=1, keepdims=True), 1e-9); Tl /= np.maximum(np.linalg.norm(Tl, axis=1, keepdims=True), 1e-9)
                out = np.frombuffer(bytes(d[to:to + 8 * n]), np.int8).reshape(-1, 8).copy()
                out[moved, 0:3] = np.clip(np.round(Tl[moved] * 127), -127, 127).astype(np.int8)
                out[moved, 4:7] = np.clip(np.round(Nl[moved] * 127), -127, 127).astype(np.int8)
                d[to:to + 8 * n] = out.tobytes()
    return nb, big, lo0, hi0, lo1, hi1


def _physx(d: bytearray, F: Field, M, log, dzv=None):
    """the cooked PhysX triangle mesh of a collision mesh: vertices pushed, AABB + RTree refitted; -> moved vertices
    dzv: callable(world points k x 3) -> dz per point (instead of F.dz by x, y: groundconvert sinks only the ground's own points)"""
    o = bytes(d).find(b'NXS\x01MESH')
    if o < 0:
        raise RuntimeError('no PhysX triangle mesh in the collision file')
    ver, mid, flags, nv, nt = struct.unpack_from('<5I', d, o + 8)
    if ver != 14 or mid != 0:
        raise RuntimeError('PhysX mesh version %d / midphase %d is not the measured 14 / 0' % (ver, mid))
    vo = o + 28
    V = np.frombuffer(bytes(d[vo:vo + 12 * nv]), '<f4').reshape(-1, 3).astype(np.float64)
    A = M[:3, :3]; Ai = np.linalg.inv(A); t = M[:3, 3]
    Wp = V @ A.T + t
    dz = np.asarray(dzv(Wp), np.float64) if dzv is not None else F.dz(Wp[:, 0], Wp[:, 1])
    if np.abs(dz).max() < 0.5:
        return 0
    V2 = V + (Ai @ np.array([0.0, 0.0, 1.0]))[None, :] * dz[:, None]
    d[vo:vo + 12 * nv] = V2.astype('<f4').tobytes()
    V2 = np.frombuffer(bytes(d[vo:vo + 12 * nv]), '<f4').reshape(-1, 3).astype(np.float64)       # what is stored (float32)
    io = vo + 12 * nv
    isz = 1 if flags & 4 else 2 if flags & 8 else 4
    I = np.frombuffer(bytes(d[io:io + 3 * nt * isz]), {1: 'u1', 2: '<u2', 4: '<u4'}[isz]).reshape(-1, 3).astype(np.int64)
    T = V2[I]; tmin, tmax = T.min(1), T.max(1)
    r = bytes(d).find(b'RTRE', io)
    if r < 0:
        raise RuntimeError('no RTree after the PhysX mesh')
    q = r + 8
    bmin = np.array(struct.unpack_from('>4f', d, q)); bmax = np.array(struct.unpack_from('>4f', d, q + 16))
    ps, nroot, nlev, nnodes, npages, _ = struct.unpack_from('>6I', d, q + 64)
    if ps != 4:
        raise RuntimeError('RTree page size %d is not the measured 4' % ps)
    P0 = q + 64 + 24
    pg = np.frombuffer(bytes(d[P0:P0 + 112 * npages]), '>f4').reshape(npages, 28)[:, :24].reshape(npages, 6, 4).astype(np.float64).copy()
    ptr = np.frombuffer(bytes(d[P0:P0 + 112 * npages]), '>u4').reshape(npages, 28)[:, 24:28].astype(np.int64)
    for k in range(npages - 1, -1, -1):                      # children always come after their parent: bottom-up in reverse order
        for s in range(4):
            if pg[k, 0, s] > 1e30:
                continue
            p = int(ptr[k, s])
            if p & 1:
                n, t0 = ((p >> 1) & 15) + 1, p >> 5
                lo, hi = tmin[t0:t0 + n].min(0), tmax[t0:t0 + n].max(0)
            else:
                c = p // 112
                if c <= k or c >= npages:
                    raise RuntimeError('RTree child page %d before its parent %d' % (c, k))
                live = pg[c, 0, :] < 1e30
                lo = pg[c, 0:3, :][:, live].min(1); hi = pg[c, 3:6, :][:, live].max(1)
            pg[k, 0:3, s] = np.minimum(pg[k, 0:3, s], lo); pg[k, 3:6, s] = np.maximum(pg[k, 3:6, s], hi)
    raw = np.frombuffer(bytes(d[P0:P0 + 112 * npages]), '>u4').reshape(npages, 28).copy()
    raw[:, :24] = pg.reshape(npages, 24).astype('>f4').view('>u4')
    d[P0:P0 + 112 * npages] = raw.astype('>u4').tobytes()
    lo, hi = np.minimum(bmin[:3], V2.min(0)), np.maximum(bmax[:3], V2.max(0))
    struct.pack_into('>4f', d, q, *lo, 0.0); struct.pack_into('>4f', d, q + 16, *hi, 0.0)
    struct.pack_into('>4f', d, q + 48, *((hi - lo) / 65535.0), 0.0)            # diagonal scaler (measured = (max - min) / 65535)
    e = P0 + 112 * npages                                     # geomEpsilon + mesh AABB (little-endian)
    amin = np.array(struct.unpack_from('<3f', d, e + 4)); amax = np.array(struct.unpack_from('<3f', d, e + 16))
    struct.pack_into('<6f', d, e + 4, *np.minimum(amin, V2.min(0)), *np.maximum(amax, V2.max(0)))
    log('    collision: %d of %d points moved (up to %.0f cm), %d tree pages refitted' % (int((np.abs(dz) >= 0.5).sum()), nv, float(np.abs(dz).max()), npages))
    return int((np.abs(dz) >= 0.5).sum())


def build_step(proj: dict, slot: str, stage, log):
    """the changed ground models + collision of the map into the stage (same packages as the game's)"""
    F = Field(proj.get('groundSculpt'))
    if F.empty:
        return {'models': 0}
    from . import mapgeom as MG
    map_id = proj.get('baseMap') or slot
    mode = (proj.get('slot') or {}).get('mode')
    pieces = [g for g in MG.map_geometry(map_id, mode) if is_ground(g.get('mesh'))]
    lo, hi = F.box
    done, colls = 0, 0
    seen = set()
    for g in pieces:
        pkg = g['mesh']
        if pkg in seen:
            log('    NOTE: %s is used twice in this map - only its first copy follows the brush' % pkg.split('/')[-1]); continue
        seen.add(pkg)
        src = config.LEGACY / 'Carrot4/Content' / (pkg[len('/Game/'):] + '.uexp')
        if not src.exists():
            log('    NOTE: %s not found in the game files' % pkg); continue
        dst = stage / 'Carrot4/Content' / (pkg[len('/Game/'):] + '.uexp')
        base = dst if dst.exists() else src
        d = bytearray(base.read_bytes())
        M = _mat(g['m'])
        try:
            if g['kind'] == 'collision':
                n = _physx(d, F, M, log)
                if not n:
                    continue
                nb, big, lo0, hi0, lo1, hi1 = _push_positions(d, F, M, turn=False)        # its draw copy
                if lo0 is not None:
                    _patch_bounds(d, lo0, hi0, lo1, hi1)
                colls += 1
            else:
                nb, big, lo0, hi0, lo1, hi1 = _push_positions(d, F, M)
                if not nb:
                    continue
                nbnd = _patch_bounds(d, lo0, hi0, lo1, hi1)
                log('    %s: %d LODs, up to %.0f cm%s' % (pkg.split('/')[-1], nb, big, '' if nbnd else ' (its bounds were not found: it may vanish at the edge of the view)'))
        except Exception as ex:
            log('    WARNING: %s not changed (%s)' % (pkg.split('/')[-1], ex)); continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(bytes(d))
        ua = src.with_suffix('.uasset')
        if not dst.with_suffix('.uasset').exists():
            dst.with_suffix('.uasset').write_bytes(ua.read_bytes())
        for ext in ('.ubulk', '.uptnl'):
            if src.with_suffix(ext).exists() and not dst.with_suffix(ext).exists():
                dst.with_suffix(ext).write_bytes(src.with_suffix(ext).read_bytes())
        done += 1
    log('  ground: %d ground models changed (%d walking collision)%s' % (done, colls, '' if colls else ' - WARNING: the walking collision did not change'))
    return {'models': done, 'collision': colls}


def shift_nav(tail: bytes, gs: dict):
    """the baked navigation pushed by the field: polygon + detail vertices, off-mesh link ends, each tile's height range and its BV tree
    (dtBVNode: u16 bmin[3], u16 bmax[3], i32 i - leaf: poly index, else -escape; quantized against the tile's bmin by bvQuantFactor)"""
    from . import navtiles as NT
    F = Field(gs)
    if F.empty:
        return tail, {'tiles': 0, 'verts': 0}
    t = bytearray(tail)
    ver, size, ntiles = struct.unpack_from('<IIi', t, 0)
    p = 12 + 12 + 8 + 8
    ntile, nvert = 0, 0
    for _ in range(ntiles):
        ref, dsize = struct.unpack_from('<Qi', t, p); p += 12
        if ref == 0xFFFFFFFFFFFFFFFF or dsize == 0:
            continue
        vc, pc, mlc, dmc, dvc, dtc, bvc, omc, osc, clc = struct.unpack_from('<10i', t, p); p += 40
        p += 60
        hb = p                                          # walkable h/r/climb, bmin, bmax, bvQuant
        bmin_o, bmax_o, q_o = hb + 12, hb + 24, hb + 36
        p += 12 + 12 + 12 + 4 + 4 + 12
        verts_o = p; p += 12 * vc
        polys_o = p; p += 32 * pc
        dm_o = p; p += 10 * dmc
        dv_o = p; p += 12 * dvc
        dt_o = p; p += 4 * dtc
        bv_o = p; p += 16 * bvc
        om_o = p; p += 36 * omc
        if ver >= 11:
            p += 4 * omc
        p += 60 * osc + 12 * clc + 2 * dmc
        cs = struct.unpack_from('<i', t, p)[0]; p += 4 + max(cs, 0)
        Vr = np.frombuffer(bytes(t[verts_o:verts_o + 12 * vc]), '<f4').reshape(-1, 3).astype(np.float64)
        Dr = np.frombuffer(bytes(t[dv_o:dv_o + 12 * dvc]), '<f4').reshape(-1, 3).astype(np.float64)
        dv = F.dz(-Vr[:, 0], -Vr[:, 2]) if vc else np.zeros(0)        # Recast (x, y, z) = Unreal (-x, z, -y)
        dd = F.dz(-Dr[:, 0], -Dr[:, 2]) if dvc else np.zeros(0)
        if (not len(dv) or np.abs(dv).max() < 0.5) and (not len(dd) or np.abs(dd).max() < 0.5):
            continue
        Vr[:, 1] += dv; Dr[:, 1] += dd
        t[verts_o:verts_o + 12 * vc] = Vr.astype('<f4').tobytes()
        if dvc:
            t[dv_o:dv_o + 12 * dvc] = Dr.astype('<f4').tobytes()
        for k in range(omc):
            a = list(struct.unpack_from('<6f', t, om_o + 36 * k))
            a[1] += float(F.dz(-a[0], -a[2])); a[4] += float(F.dz(-a[3], -a[5]))
            struct.pack_into('<6f', t, om_o + 36 * k, *a)
        bmin = list(struct.unpack_from('<3f', t, bmin_o)); bmax = list(struct.unpack_from('<3f', t, bmax_o)); qf = struct.unpack_from('<f', t, q_o)[0]
        ys = np.concatenate([Vr[:, 1], Dr[:, 1]]) if dvc else Vr[:, 1]
        bmin[1] = min(bmin[1], float(ys.min())); bmax[1] = max(bmax[1], float(ys.max()))
        struct.pack_into('<3f', t, bmin_o, *bmin); struct.pack_into('<3f', t, bmax_o, *bmax)
        if bvc:                                         # each polygon's height range (its corners + its detail points), then the parents
            ymin = np.full(pc, np.inf); ymax = np.full(pc, -np.inf)
            for i in range(pc):
                q = polys_o + 32 * i
                n = t[q + 30]
                idx = struct.unpack_from('<6H', t, q + 4)[:n]
                ys_i = [Vr[j, 1] for j in idx]
                if i < dmc:
                    vb, tb, vcn, tcn = struct.unpack_from('<IIBB', t, dm_o + 10 * i)
                    ys_i += list(Dr[vb:vb + vcn, 1])
                if ys_i:
                    ymin[i], ymax[i] = min(ys_i), max(ys_i)
            B = np.frombuffer(bytes(t[bv_o:bv_o + 16 * bvc]), np.uint8).reshape(bvc, 16)
            box = np.frombuffer(B[:, :12].tobytes(), '<u2').reshape(bvc, 6).astype(np.int64).copy()
            ii = np.frombuffer(B[:, 12:16].tobytes(), '<i4').astype(np.int64)
            for k in range(bvc):
                if ii[k] >= 0 and ii[k] < pc and np.isfinite(ymin[ii[k]]):
                    box[k, 1] = max(0, int(math.floor((ymin[ii[k]] - bmin[1]) * qf)))
                    box[k, 4] = min(0xFFFF, int(math.ceil((ymax[ii[k]] - bmin[1]) * qf)))
            for k in range(bvc):
                if ii[k] < 0:
                    sub = slice(k + 1, min(bvc, k - int(ii[k])))
                    leaf = ii[sub] >= 0
                    if leaf.any():
                        box[k, 1] = box[sub][leaf, 1].min(); box[k, 4] = box[sub][leaf, 4].max()
            out = B.copy(); out[:, :12] = np.frombuffer(box.astype('<u2').tobytes(), np.uint8).reshape(bvc, 12)
            t[bv_o:bv_o + 16 * bvc] = out.tobytes()
        ntile += 1; nvert += int((np.abs(dv) >= 0.5).sum())
    return bytes(t), {'tiles': ntile, 'verts': nvert}
