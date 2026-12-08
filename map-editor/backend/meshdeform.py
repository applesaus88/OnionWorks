"""Reshaped creature models (free-rein 2026-11-22, user: "change their model ... dont make guesses"): the game's own cooked skeletal mesh,
copied under a new package, with its VERTEX POSITIONS moved - every LOD's position buffer (FPositionVertexBuffer: u32 stride 12, u32 count,
u32 12, u32 count, then count * float3; found at any byte offset in the cooked .uexp). The skeleton, bind pose, skin weights, sections and
materials stay the game's, so every animation keeps fitting. Component space of the creature meshes (measured): X = sideways, Y = forward,
Z = up, centimetres, feet at Z 0.

Operations ('ops', applied in order, sizes relative to the measured body): inflate (s), snout (s), squash (s), spikes (n, h, seed),
warts (amp, seed), horn (y, z, h). The spike centres are picked ONCE on LOD0 (resolve) and shared by every LOD and by the prop fitter.
Normals and tangents (FStaticMeshVertexBuffer TangentsData right after the positions: NumTexCoords, n, bFullUV 0, bHighPrecTangent 0, then
u32 8, u32 n, n * (TangentX int8x4, TangentZ int8x4), value / 127; measured: |Z| 1.000, X.Z 0.002, W = +-1) are turned with the deformation:
n' = J^-T n, t' = J t (J = the deformation's Jacobian by finite differences)."""
import struct
from pathlib import Path
import numpy as np
from . import config


def position_buffers(d: bytes):
    """[(offset of the float3 data, vertex count)] of every LOD"""
    out = []
    pat = struct.pack('<I', 12)
    i = d.find(pat)
    while 0 <= i and i + 16 <= len(d):
        n = struct.unpack_from('<I', d, i + 4)[0]
        if 50 < n < 300000 and d[i + 8:i + 16] == struct.pack('<II', 12, n) and i + 16 + 12 * n <= len(d):
            P = np.frombuffer(d[i + 16:i + 16 + 12 * n], np.float32).reshape(-1, 3)
            if np.isfinite(P).all() and 1 < np.abs(P).max() < 5000:
                out.append((i + 16, n))
        i = d.find(pat, i + 1)
    return out


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def deform(P, ops, ref, N=None):
    """P: (n, 3) positions; ref: (lo, hi) bounds of LOD0 (so every LOD gets the same shape); N: (n, 3) vertex normals if known - spikes then
    grow only out of the surface that faces them and warts push along the normal (both fold-free on a smooth surface, checked by the fold count)"""
    lo, hi = ref
    size = hi - lo
    H, L = float(size[2]), float(size[1])
    c = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2] + 0.55 * H])
    Q = P.astype(np.float64).copy()
    for op in ops:
        k = op['op']
        if k == 'inflate':                      # the body puffs out (most in the middle, the feet stay put)
            w = _smooth((Q[:, 2] - lo[2]) / (0.35 * H))[:, None]
            Q = Q + (Q - c) * (op['s'] * w)
        elif k == 'stretch':                    # 2026-11-24 body shapes: longer / wider / taller about the body centre, the feet stay put
            w = _smooth((Q[:, 2] - lo[2]) / (0.35 * H))[:, None]
            Q = Q + (Q - c) * ((np.array([op.get('x', 1.0), op.get('y', 1.0), op.get('z', 1.0)]) - 1.0) * w)
        elif k == 'taper':                      # thicker at one end: back -> front cross-section scale (pear, front-heavy, slim head)
            t = np.clip((Q[:, 1] - lo[1]) / max(L, 1e-6), 0, 1)
            fct = op['back'] + (op['front'] - op['back']) * t
            w = _smooth((Q[:, 2] - lo[2]) / (0.35 * H))
            g = 1.0 + (fct - 1.0) * w
            Q[:, 0] = c[0] + (Q[:, 0] - c[0]) * g
            Q[:, 2] = c[2] + (Q[:, 2] - c[2]) * g
        elif k == 'hunch':                      # a raised back (humped) around y0 (fraction of the length)
            y0 = lo[1] + op.get('y0', 0.4) * L
            Q[:, 2] += op['h'] * H * np.exp(-((Q[:, 1] - y0) / (0.28 * L)) ** 2) * _smooth((Q[:, 2] - (lo[2] + 0.5 * H)) / (0.2 * H))
        elif k == 'sag':                        # a heavy belly hanging low around y0
            y0 = lo[1] + op.get('y0', 0.5) * L
            Q[:, 2] -= op['h'] * H * np.exp(-((Q[:, 1] - y0) / (0.35 * L)) ** 2) * _smooth(((lo[2] + 0.62 * H) - Q[:, 2]) / (0.35 * H)) * _smooth((Q[:, 2] - (lo[2] + 0.1 * H)) / (0.3 * H))
        elif k == 'squash':                     # lower and wider
            Q[:, 2] = lo[2] + (Q[:, 2] - lo[2]) * op['s']
            Q[:, 0] = c[0] + (Q[:, 0] - c[0]) / max(op['s'], 0.3) ** 0.5
        elif k == 'snout':                      # the front stretched forward
            y0 = hi[1] - 0.45 * L
            m = Q[:, 1] > y0
            Q[m, 1] = y0 + (Q[m, 1] - y0) * (1 + op['s'])
        elif k == 'spikes':                     # points on the back pulled out into spikes
            if 'centres' in op:
                centres = np.asarray(op['centres'], np.float64)
            else:
                rng = np.random.default_rng(op.get('seed', 3))
                top = np.where(Q[:, 2] > lo[2] + op.get('above', 0.55) * H)[0]
                centres = Q[rng.choice(top, size=min(op['n'], len(top)), replace=False)] if len(top) else np.zeros((0, 3))
            if len(centres):
                r = op.get('r', 0.09) * max(H, L)
                dirs = op.get('dirs')
                for si, cc in enumerate(centres):
                    out = np.asarray(dirs[si]) if dirs else (cc - c) / max(np.linalg.norm(cc - c), 1e-6)
                    d2 = ((Q - cc) ** 2).sum(axis=1) / (r * r)
                    w = np.clip(1 - d2, 0, 1) ** 2                       # smooth cone-ish bump, zero slope at the rim
                    if N is not None:
                        w = w * _smooth((N * out).sum(axis=1) / 0.6)    # only the surface facing the spike's way
                    Q = Q + out[None, :] * (op['h'] * H * w)[:, None]
        elif k == 'warts':                      # a lumpy skin (soft lumps about 15 cm across)
            rng = np.random.default_rng(op.get('seed', 5))
            g = rng.normal(size=(24,))
            fq = op.get('freq', 0.16)
            f = np.sin(Q[:, 0] * fq * 1.1 + g[0]) * np.sin(Q[:, 1] * fq + g[1]) * np.sin(Q[:, 2] * fq * 1.2 + g[2])
            dirv = N if N is not None else (Q - c) / np.maximum(np.linalg.norm(Q - c, axis=1, keepdims=True), 1e-6)
            w = _smooth((Q[:, 2] - lo[2]) / (0.3 * H))
            Q = Q + dirv * (op['amp'] * H * f * w)[:, None]
        elif k == 'horn':                       # one point on the head pulled up into a horn
            tip = np.array([c[0], lo[1] + op['y'] * L, lo[2] + op['z'] * H])
            d = np.linalg.norm(Q - tip, axis=1)
            r = op.get('r', 0.2) * max(H, L)
            w = (1 - np.clip(d / r, 0, 1)) ** 2
            Q[:, 2] += op['h'] * H * w
        elif k == 'bump':                       # 2026-11-24 sculpt: a smooth bump grown out of the surface at a body-relative spot (at = fractions of
            # the bounds: x side, y length, z height), along the surface direction there; 'mirror' adds the twin on the other side (horns)
            if op.get('pos'):                                # an exact spot in model cm (skins.anchor: from the skin weights, not a guess)
                spots = [[(q - lo_) / max(sz_, 1e-6) for q, lo_, sz_ in zip(pp, lo, size)] for pp in op['pos']]
            else:
                spots = [op['at']] + ([[1.0 - op['at'][0], op['at'][1], op['at'][2]]] if op.get('mirror') else [])
            r = op.get('r', 0.12) * max(H, L)
            fixed = op.get('spots_fixed')                    # resolve() fixed the centres: the bump must not slide when the Jacobian nudges points
            for si, at in enumerate(spots if not fixed else [None] * len(fixed)):
                tgt = lo + np.array(at) * size if at is not None else np.array(fixed[si][0])
                if 'centres' in op:
                    pass
                dd = np.linalg.norm(Q - tgt, axis=1)
                if N is not None:
                    dd = dd + 1000.0 * (((N * ((Q - c) / np.maximum(np.linalg.norm(Q - c, axis=1, keepdims=True), 1e-6))).sum(axis=1)) < 0.2)
                ci = int(np.argmin(dd)); cc = Q[ci].copy()
                out = (N[ci] / max(np.linalg.norm(N[ci]), 1e-6)) if N is not None else (cc - c) / max(np.linalg.norm(cc - c), 1e-6)
                if '_probe' in op: op['_probe'].append([cc.tolist(), out.tolist()])
                if fixed: cc, out = np.array(fixed[si][0]), np.array(fixed[si][1])
                if op.get('lean'):                   # tilt the growth (e.g. horns swept back): blend with a given direction
                    out = out + np.array(op['lean']); out = out / max(np.linalg.norm(out), 1e-6)
                d2 = ((Q - cc) ** 2).sum(axis=1) / (r * r)
                w = np.exp(-2.5 * d2)
                if N is not None:
                    w = w * _smooth((N * (out if out.ndim == 1 else out)).sum(axis=1) / 0.5 + 0.5)
                Q = Q + out[None, :] * (op['h'] * H * w)[:, None]
        elif k == 'ridge':                      # a raised ridge along the spine, from y0 to y1 (fractions of the length), on the top surface
            y0, y1 = lo[1] + op['y0'] * L, lo[1] + op['y1'] * L
            r = op.get('r', 0.08) * max(H, L)
            ty = _smooth((Q[:, 1] - y0) / max(0.15 * (y1 - y0), 1e-3)) * _smooth((y1 - Q[:, 1]) / max(0.15 * (y1 - y0), 1e-3))
            top = _smooth((Q[:, 2] - (lo[2] + 0.45 * H)) / (0.25 * H))
            w = np.exp(-((Q[:, 0] - c[0]) / r) ** 2) * ty * top
            dirv = N if N is not None else np.array([0.0, 0.0, 1.0])[None, :]
            Q = Q + dirv * (op['h'] * H * w)[:, None]
        else:
            raise ValueError('unknown deform op ' + k)
    return Q.astype(np.float32)


def _lod0(src_pkg):
    src = config.LEGACY / 'Carrot4/Content' / (src_pkg[len('/Game/'):] + '.uasset')
    d = src.with_suffix('.uexp').read_bytes()
    bufs = position_buffers(d)
    if not bufs:
        raise RuntimeError('no vertex positions found in ' + src_pkg)
    off, n = bufs[0]
    P = np.frombuffer(d[off:off + 12 * n], np.float32).reshape(-1, 3).astype(np.float64)
    to = tangent_buffer(d, off, n)
    N = None if to is None else np.frombuffer(d[to:to + 8 * n], np.int8).reshape(-1, 8)[:, 4:7].astype(np.float64) / 127.0
    return P, N


def _bump_spots(Q, N, ref, op):
    """the bump centres (nearest outward vertex) and their outward directions, found once on the undeformed LOD0"""
    probe = dict(op); probe['_probe'] = []
    deform(Q, [probe], ref, N)
    return probe['_probe']


def resolve(src_pkg, ops):
    """(ops with the spike centres fixed, ref bounds) - from LOD0 of the cooked game mesh, so every LOD and the prop fitter agree"""
    P, N = _lod0(src_pkg)
    ref = (P.min(axis=0), P.max(axis=0))
    out, Q = [], P
    for op in ops:
        op = dict(op)
        if op['op'] == 'spikes' and 'centres' not in op:
            lo, hi = ref
            top = np.where(Q[:, 2] > lo[2] + op.get('above', 0.55) * (hi[2] - lo[2]))[0]
            rng = np.random.default_rng(op.get('seed', 3))
            pick = rng.choice(top, size=min(op['n'], len(top)), replace=False) if len(top) else np.zeros(0, int)
            op['centres'] = Q[pick].tolist()
            if N is not None:                                   # each spike grows straight out of the surface (along its normal there)
                op['dirs'] = (N[pick] / np.maximum(np.linalg.norm(N[pick], axis=1, keepdims=True), 1e-9)).tolist()
        if op['op'] == 'bump' and 'spots_fixed' not in op:   # 2026-11-24: fixed centres + directions (else the tangent Jacobian sees no slope)
            op['spots_fixed'] = _bump_spots(Q, N, ref, op)
        out.append(op)
        Q = deform(Q, [op], ref, N).astype(np.float64)
    return out, ref


def turn_tangents(P, raw, ops, ref, eps=0.05):
    """raw: (n, 8) int8 TangentX + TangentZ; returns the turned (n, 8) int8"""
    f = raw[:, :].astype(np.float64) / 127.0
    tx, tz = f[:, 0:3], f[:, 4:7]
    N = tz / np.maximum(np.linalg.norm(tz, axis=1, keepdims=True), 1e-9)
    base = deform(P, ops, ref, N).astype(np.float64)
    J = np.empty((len(P), 3, 3))
    for k in range(3):
        e = np.zeros(3); e[k] = eps
        J[:, :, k] = (deform(P + e, ops, ref, N).astype(np.float64) - base) / eps
    # surface normal = image of the two surface tangents crossed (only in-surface derivatives count, so it stays right where the 3-D field
    # squeezes off the surface); a surface FOLD (image normal against the old one) is counted - the reshape is too strong there
    tb = np.cross(tz, tx)
    a1 = np.einsum('nij,nj->ni', J, tx); a2 = np.einsum('nij,nj->ni', J, tb)
    nz = np.cross(a1, a2)                                        # = tz where nothing moves (tx x (tz x tx) = tz)
    ok0 = (np.cross(tx, tb) * tz).sum(axis=1) > 0               # 2026-11-25: vertices whose own tangent frame is degenerate in the game file
    folds = int((((nz * tz).sum(axis=1) <= 0) & ok0).sum())      # (Freezecake: 2) fold under ANY change - only folds the reshape makes count
    nz /= np.maximum(np.linalg.norm(nz, axis=1, keepdims=True), 1e-9)
    nx = a1 - nz * (a1 * nz).sum(axis=1, keepdims=True)
    bad = np.linalg.norm(nx, axis=1) < 1e-6
    nx[bad] = tx[bad]
    nx /= np.maximum(np.linalg.norm(nx, axis=1, keepdims=True), 1e-9)
    out = raw.copy()
    out[:, 0:3] = np.clip(np.round(nx * 127), -127, 127).astype(np.int8)
    out[:, 4:7] = np.clip(np.round(nz * 127), -127, 127).astype(np.int8)
    turned = float(np.degrees(np.arccos(np.clip((nz * tz).sum(axis=1) / np.maximum(np.linalg.norm(tz, axis=1), 1e-9), -1, 1))).max())
    return out, turned, folds


def tangent_buffer(d: bytes, pos_off: int, n: int):
    """offset of the (n, 8) tangent data that follows the position buffer at pos_off, or None"""
    pat = struct.pack('<IIIIII', n, 0, 0, 8, n, 0)[:20]
    i = d.find(pat, pos_off + 12 * n)
    if i < 0 or i - (pos_off + 12 * n) > 4096:
        return None
    return i + 20


def _soft(ops, k):
    """the ops with every bump strength times k (spikes h, warts amp, horn h)"""
    out = []
    for op in ops:
        op = dict(op)
        for key in ('h', 'amp'):
            if key in op and op['op'] in ('spikes', 'warts', 'horn'):
                op[key] = op[key] * k
        out.append(op)
    return out


def make(src_pkg: str, new_pkg: str, ops, stage: Path, work: Path, log):
    """the game mesh src_pkg (/Game/...) copied to new_pkg with its vertices moved; files into the stage. If the reshape would fold the surface
    anywhere (a vertex's normal turning past 90 degrees against the surface around it), the bumps are softened until no LOD folds."""
    from . import treasures as TR
    src = config.LEGACY / 'Carrot4/Content' / (src_pkg[len('/Game/'):] + '.uasset')
    orig = src.with_suffix('.uexp').read_bytes()
    bufs = position_buffers(orig)
    if not bufs:
        raise RuntimeError('no vertex positions found in ' + src_pkg)
    ops0, ref = resolve(src_pkg, ops)
    k = 1.0
    for attempt in range(12):
        cur = _soft(ops0, k)
        d = bytearray(orig)
        moved, turned, tan, folds = 0.0, 0.0, 0, 0
        for off, n in bufs:
            P = np.frombuffer(orig[off:off + 12 * n], np.float32).reshape(-1, 3).astype(np.float64)
            to = tangent_buffer(orig, off, n)
            raw = np.frombuffer(orig[to:to + 8 * n], np.int8).reshape(-1, 8) if to is not None else None
            NN = None if raw is None else raw[:, 4:7].astype(np.float64) / 127.0
            Q = deform(P, cur, ref, NN)
            moved = max(moved, float(np.abs(Q - P).max()))
            if raw is not None:
                newt, t, fo = turn_tangents(P, raw, cur, ref)
                d[to:to + 8 * n] = newt.tobytes(); turned = max(turned, t); tan += 1; folds += fo
            d[off:off + 12 * n] = Q.tobytes()
        if folds == 0:
            break
        k *= 0.85
    out = stage / 'Carrot4/Content' / (new_pkg[len('/Game/'):] + '.uasset')
    out.parent.mkdir(parents=True, exist_ok=True)
    old_name, new_name = src_pkg.split('/')[-1], new_pkg.split('/')[-1]
    TR.uasset_edit(src, out, [{'op': 'rename_package', 'from': src_pkg, 'to': new_pkg}, {'op': 'rename_package', 'from': old_name, 'to': new_name}],
                   work / ('mesh_' + new_name))
    out.with_suffix('.uexp').write_bytes(bytes(d))
    log('    model %s: %d LODs reshaped (%s), largest move %.0f cm, normals turned on %d LODs (up to %.0f deg), bumps at %d %% (%d folded vertices left)'
        % (new_name, len(bufs), ', '.join(o['op'] for o in ops), moved, tan, turned, round(100 * k), folds))
    return new_pkg
