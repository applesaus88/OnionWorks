"""Mesh reading/writing: OBJ, glTF/GLB (read), OBJ + ASCII FBX (write), terrain -> chunk meshes. Units: cm, Z up (Unreal)."""
import json, struct, math, base64, io
import numpy as np
from . import terrain as T
from . import config


class Mesh:
    def __init__(self, verts, faces, normals=None, uvs=None, name='mesh', material='default'):
        self.verts = np.asarray(verts, np.float32).reshape(-1, 3)
        self.faces = np.asarray(faces, np.int32).reshape(-1, 3)
        self.normals = None if normals is None else np.asarray(normals, np.float32).reshape(-1, 3)
        self.uvs = None if uvs is None else np.asarray(uvs, np.float32).reshape(-1, 2)
        self.name = name
        self.material = material

    def bounds(self):
        return self.verts.min(0), self.verts.max(0)

    def compute_normals(self):
        v, f = self.verts.astype(np.float64), self.faces
        fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        n = np.zeros_like(v)
        for k in range(3):
            np.add.at(n, f[:, k], fn)
        ln = np.linalg.norm(n, axis=1, keepdims=True)
        self.normals = (n / np.maximum(ln, 1e-12)).astype(np.float32)
        return self.normals

    def triangle_count(self):
        return len(self.faces)

    def transform(self, scale=1.0, offset=(0, 0, 0), swap_yz=False):
        v = self.verts.copy()
        if swap_yz:
            v = np.stack([v[:, 0], -v[:, 2], v[:, 1]], 1)
        self.verts = (v * scale + np.asarray(offset, np.float32)).astype(np.float32)
        self.normals = None
        return self


# ---------------------------------------------------------------- readers
def read_obj(data: bytes, name='obj', up='z'):
    """OBJ is right-handed. up='z': (x, y, z) -> Unreal (x, -y, z); up='y': (x, y, z) -> Unreal (x, z, y). Winding is kept (the mirror makes it Unreal's clockwise)."""
    vs, vts, fs, fuv = [], [], [], []
    for line in data.decode('utf-8', 'ignore').splitlines():
        if line.startswith('v '):
            vs.append([float(x) for x in line.split()[1:4]])
        elif line.startswith('vt '):
            vts.append([float(x) for x in line.split()[1:3]])
        elif line.startswith('f '):
            idx = []
            for tok in line.split()[1:]:
                p = tok.split('/')
                vi = int(p[0]); vi = vi - 1 if vi > 0 else len(vs) + vi
                ti = (int(p[1]) - 1 if int(p[1]) > 0 else len(vts) + int(p[1])) if len(p) > 1 and p[1] else -1
                idx.append((vi, ti))
            for k in range(1, len(idx) - 1):
                fs.append([idx[0][0], idx[k][0], idx[k + 1][0]])
                fuv.append([idx[0][1], idx[k][1], idx[k + 1][1]])
    V = np.asarray(vs, np.float32)
    V = np.stack([V[:, 0], V[:, 2], V[:, 1]], 1) if up == 'y' else np.stack([V[:, 0], -V[:, 1], V[:, 2]], 1)
    F = np.asarray(fs, np.int32)
    uvs = None
    if vts and fuv and all(t >= 0 for tri in fuv for t in tri):
        # re-index to per-vertex uvs (first uv wins)
        uvs = np.zeros((len(V), 2), np.float32)
        for tri, tuv in zip(fs, fuv):
            for a, b in zip(tri, tuv):
                uvs[a] = vts[b]
    return Mesh(V, F, uvs=uvs, name=name)


_COMP = {5120: ('b', 1), 5121: ('B', 1), 5122: ('h', 2), 5123: ('H', 2), 5125: ('I', 4), 5126: ('f', 4)}
_NCOMP = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def _accessor(gltf, bufs, i):
    a = gltf['accessors'][i]
    bv = gltf['bufferViews'][a['bufferView']]
    fmt, sz = _COMP[a['componentType']]
    nc = _NCOMP[a['type']]
    off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    stride = bv.get('byteStride', sz * nc)
    buf = bufs[bv['buffer']]
    count = a['count']
    if stride == sz * nc:
        arr = np.frombuffer(buf, np.dtype('<' + fmt), count * nc, off)
        return arr.reshape(count, nc) if nc > 1 else arr
    out = np.empty((count, nc), np.dtype('<' + fmt))
    for k in range(count):
        out[k] = np.frombuffer(buf, np.dtype('<' + fmt), nc, off + k * stride)
    return out if nc > 1 else out[:, 0]


def read_glb(data: bytes, name='glb'):
    """Read all triangle primitives of a .glb or .gltf (embedded buffers) into one Mesh (node transforms applied)."""
    if data[:4] == b'glTF':
        ln = struct.unpack_from('<I', data, 8)[0]
        pos, js, binchunk = 12, None, b''
        while pos < ln:
            clen, ctype = struct.unpack_from('<II', data, pos)
            chunk = data[pos + 8:pos + 8 + clen]
            if ctype == 0x4E4F534A:
                js = json.loads(chunk)
            elif ctype == 0x004E4942:
                binchunk = chunk
            pos += 8 + clen
        bufs = [binchunk]
    else:
        js = json.loads(data)
        bufs = []
        for b in js.get('buffers', []):
            uri = b.get('uri', '')
            if uri.startswith('data:'):
                bufs.append(base64.b64decode(uri.split(',', 1)[1]))
            else:
                raise ValueError('external glTF buffers are not supported; use .glb')
    allv, allf, allu, off = [], [], [], 0
    groups = []                                  # (first face, face count, glTF material index) per primitive, in face order
    nface = [0]

    def node_matrix(nd):
        if 'matrix' in nd:
            return np.array(nd['matrix'], np.float64).reshape(4, 4).T
        m = np.eye(4)
        s = nd.get('scale', [1, 1, 1]); r = nd.get('rotation', [0, 0, 0, 1]); t = nd.get('translation', [0, 0, 0])
        x, y, z, w = r
        R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        m[:3, :3] = R * np.array(s)
        m[:3, 3] = t
        return m

    def walk(ni, parent):
        nonlocal off
        nd = js['nodes'][ni]
        M = parent @ node_matrix(nd)
        if 'mesh' in nd:
            for prim in js['meshes'][nd['mesh']]['primitives']:
                if prim.get('mode', 4) != 4:
                    continue
                P = _accessor(js, bufs, prim['attributes']['POSITION']).astype(np.float64)
                P = (np.c_[P, np.ones(len(P))] @ M.T)[:, :3]
                if 'indices' in prim:
                    I = _accessor(js, bufs, prim['indices']).astype(np.int64)
                else:
                    I = np.arange(len(P))
                allv.append(P); allf.append(I.reshape(-1, 3) + off)
                groups.append((nface[0], len(I) // 3, prim.get('material', -1))); nface[0] += len(I) // 3
                if 'TEXCOORD_0' in prim['attributes']:
                    allu.append(_accessor(js, bufs, prim['attributes']['TEXCOORD_0']).astype(np.float32))
                else:
                    allu.append(np.zeros((len(P), 2), np.float32))
                off += len(P)
        for c in nd.get('children', []):
            walk(c, M)
    scene = js['scenes'][js.get('scene', 0)]
    for ni in scene['nodes']:
        walk(ni, np.eye(4))
    V = np.vstack(allv)
    # glTF is right-handed Y-up metres; Unreal is left-handed Z-up centimetres: (x, y, z) -> (x, z, y) (a mirror, so the winding stays correct)
    V = np.stack([V[:, 0], V[:, 2], V[:, 1]], 1) * 100.0
    m = Mesh(V.astype(np.float32), np.vstack(allf).astype(np.int32), uvs=np.vstack(allu), name=name)
    m.groups = [(a, n, (js.get('materials') or [{}] * (k + 1))[k].get('name', '') if k >= 0 else '') for a, n, k in groups]
    return m


# ---------------------------------------------------------------- FBX reader (binary 7.x and ASCII), geometry only
def _fbx_binary(data):
    import struct, zlib
    ver = struct.unpack_from('<I', data, 23)[0]
    wide = ver >= 7500
    pos = 27

    def node(pos):
        if wide:
            end, nprops, plen = struct.unpack_from('<QQQ', data, pos); pos += 24
        else:
            end, nprops, plen = struct.unpack_from('<III', data, pos); pos += 12
        nl = data[pos]; pos += 1
        if end == 0:
            return None, pos
        name = data[pos:pos + nl].decode('latin1'); pos += nl
        props = []
        for _ in range(nprops):
            t = chr(data[pos]); pos += 1
            if t in 'YCFDIL':
                fmt, sz = {'Y': ('<h', 2), 'C': ('<B', 1), 'F': ('<f', 4), 'D': ('<d', 8), 'I': ('<i', 4), 'L': ('<q', 8)}[t]
                props.append(struct.unpack_from(fmt, data, pos)[0]); pos += sz
            elif t in 'fdilb':
                n, enc, clen = struct.unpack_from('<III', data, pos); pos += 12
                raw = data[pos:pos + clen]; pos += clen
                if enc == 1:
                    raw = zlib.decompress(raw)
                dt = {'f': '<f4', 'd': '<f8', 'i': '<i4', 'l': '<i8', 'b': 'u1'}[t]
                props.append(np.frombuffer(raw, dt, n))
            elif t in 'SR':
                n = struct.unpack_from('<I', data, pos)[0]; pos += 4
                props.append(bytes(data[pos:pos + n])); pos += n
            else:
                raise ValueError('bad FBX property type ' + t)
        kids = []
        while pos < end:
            k, pos = node(pos)
            if k is None:
                break
            kids.append(k)
        return (name, props, kids), end

    out = []
    while pos < len(data) - 32:
        n, np_ = node(pos)
        if n is None:
            break
        out.append(n); pos = np_
    return out


def _fbx_ascii(text):
    import re
    toks = re.findall(r'"[^"]*"|[{}:,]|[^\s{}:,"]+', re.sub(r';[^\n]*', '', text))
    i = 0

    def val(t):
        if t.startswith('"'):
            return t[1:-1].encode()
        try:
            return int(t)
        except ValueError:
            try:
                return float(t)
            except ValueError:
                return t

    def parse(i, stop_on_close):
        nodes = []
        while i < len(toks):
            t = toks[i]
            if t == '}':
                return nodes, i + 1
            if i + 1 < len(toks) and toks[i + 1] == ':':
                name = t; i += 2
                props = []; kids = []
                while i < len(toks) and toks[i] not in ('{', '}') and not (i + 1 < len(toks) and toks[i + 1] == ':'):
                    if toks[i] != ',':
                        props.append(val(toks[i]))
                    i += 1
                if i < len(toks) and toks[i] == '{':
                    kids, i = parse(i + 1, True)
                # ASCII arrays: "*N { a: v,v,v }"
                if kids and kids[0][0] == 'a':
                    props = [np.array(kids[0][1], np.float64)]
                    kids = []
                nodes.append((name, props, kids))
            else:
                i += 1
        return nodes, i

    # arrays are written as `Vertices: *12 { a: 1,2,3 }`; the '*12' token becomes a property, the a: node holds the numbers
    nodes, _ = parse(0, False)
    return nodes


def read_fbx(data: bytes, name='fbx'):
    nodes = _fbx_binary(data) if data[:18] == b'Kaydara FBX Binary' else _fbx_ascii(data.decode('latin1'))

    def find(ns, nm):
        return [n for n in ns if n[0] == nm]

    def child(n, nm):
        return find(n[2], nm)

    up = 2
    gs = find(nodes, 'GlobalSettings')
    if gs:
        for pr in child(child(gs[0], 'Properties70')[0], 'P') if child(gs[0], 'Properties70') else []:
            if pr[1] and pr[1][0] in (b'UpAxis', 'UpAxis') and len(pr[1]) > 4:
                up = int(pr[1][4])
    verts_all, faces_all, uvs_all = [], [], []
    off = 0
    objs = find(nodes, 'Objects')
    for g in (child(objs[0], 'Geometry') if objs else []):
        vn = child(g, 'Vertices'); pn = child(g, 'PolygonVertexIndex')
        if not vn or not pn:
            continue
        V = np.asarray(vn[0][1][0], np.float64).reshape(-1, 3)
        idx = np.asarray(pn[0][1][0], np.int64)
        tris = []; poly = []; poly_pv = []; pv = 0; pv_tri = []
        for k, i in enumerate(idx):
            end = i < 0
            poly.append(~i if end else i); poly_pv.append(k)
            if end:
                for a in range(1, len(poly) - 1):
                    tris.append((poly[0], poly[a], poly[a + 1])); pv_tri.append((poly_pv[0], poly_pv[a], poly_pv[a + 1]))
                poly = []; poly_pv = []
        F = np.asarray(tris, np.int64).reshape(-1, 3)
        U = np.zeros((len(V), 2), np.float32)
        lu = child(g, 'LayerElementUV')
        if lu and child(lu[0], 'UV'):
            uv = np.asarray(child(lu[0], 'UV')[0][1][0], np.float64).reshape(-1, 2)
            ui = child(lu[0], 'UVIndex')
            ui = np.asarray(ui[0][1][0], np.int64) if ui else None
            mapping = child(lu[0], 'MappingInformationType')
            mapping = (mapping[0][1][0] if mapping else b'ByPolygonVertex')
            mapping = mapping.decode() if isinstance(mapping, bytes) else str(mapping)
            if mapping == 'ByVertice' or mapping == 'ByVertex':
                U = uv[:len(V)].astype(np.float32)
            else:
                allpv = np.asarray(pv_tri, np.int64).reshape(-1)
                for fi, face in enumerate(F):
                    for c in range(3):
                        k = pv_tri[fi][c]
                        j = ui[k] if ui is not None and k < len(ui) else k
                        if j < len(uv):
                            U[face[c]] = uv[j]
        verts_all.append(V); faces_all.append(F + off); uvs_all.append(U); off += len(V)
    if not verts_all:
        raise ValueError('no mesh geometry found in the FBX file')
    V = np.vstack(verts_all)
    if up == 1:
        V = np.stack([V[:, 0], V[:, 2], V[:, 1]], 1)           # Y-up right-handed -> Z-up left-handed (same as glTF)
    else:
        V = np.stack([V[:, 0], -V[:, 1], V[:, 2]], 1)          # Z-up right-handed -> Unreal's left-handed space (mirror Y like OBJ)
    return Mesh(V.astype(np.float32), np.vstack(faces_all).astype(np.int32), uvs=np.vstack(uvs_all), name=name)


def read_mesh(data: bytes, filename: str, up='z'):
    ext = filename.lower().rsplit('.', 1)[-1]
    if ext == 'fbx':
        return read_fbx(data, filename)
    if ext == 'obj':
        return read_obj(data, filename, up)
    if ext in ('glb', 'gltf'):
        return read_glb(data, filename)
    raise ValueError('unsupported mesh format .%s (use .obj, .fbx, .glb or .gltf)' % ext)


# ---------------------------------------------------------------- terrain -> chunks
CLIFF_UV = dict(s0=20.0, s1=45.0, dir_sigma=2.5, mid_size=15, mid_sigma=4.0)      # the same numbers as ui/js/terrainview.js cliffOffsets()


def cliff_offsets(h, cell):
    """sideways texture shift on steep faces (cm), so a cliff's texture is not stretched down it (2026-10-27, user screenshot of a sculpted face:
    chevrons). The old mapping shifted by the face direction x the ABSOLUTE height; on a sculpted / curved face the direction flips from cell to
    cell and the texture jumped. Now: the direction is averaged over ~0.5 m (weighted by steepness), the height counts from the middle of the
    face (not from 0), and the shift fades in from 20 to 45 deg. Flat ground keeps plain top-down texture."""
    from scipy import ndimage
    P = CLIFF_UV
    h = h.astype(np.float64)
    gy, gx = np.gradient(h, cell)
    nz = 1.0 / np.sqrt(gx * gx + gy * gy + 1.0)
    a, b = gx * nz, gy * nz
    sd = np.degrees(np.arctan(np.hypot(gx, gy)))
    t = np.clip((sd - P['s0']) / (P['s1'] - P['s0']), 0, 1); w = t * t * (3 - 2 * t)
    G = lambda v, sg: ndimage.gaussian_filter(v, sg, mode='nearest', truncate=4.0)
    gw = G(w, P['dir_sigma'])
    A = G(w * a, P['dir_sigma']) / np.maximum(gw, 1e-6); B = G(w * b, P['dir_sigma']) / np.maximum(gw, 1e-6)
    mid = G((ndimage.minimum_filter(h, P['mid_size'], mode='nearest') + ndimage.maximum_filter(h, P['mid_size'], mode='nearest')) / 2, P['mid_sigma'])
    k = gw * (h - mid)
    return A * k, B * k


CREASE_DEG = 55.0         # faces meeting at a sharper angle than this do not share their corner normals


def crease_split(m, deg=CREASE_DEG):
    """corner normals from the faces around each corner that face nearly the same way (within `deg`), the corner split where they do not:
    a hard edge keeps a flat top lit as a top and a wall lit as a wall (ground doctor 2026-10-29: 408 triangles on the Allotment whose corner
    normals pointed 78+ deg away from their own face - dark rims, walls lit like flat ground). Keeps the mesh's own facing (its normals decide
    which side is up). Returns a new Mesh (corners shared again wherever their normals agree)."""
    V = m.verts.astype(np.float64); F = m.faces.astype(np.int64); N0 = m.normals.astype(np.float64)
    if len(F) == 0:
        return m
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])                 # area-weighted
    ref = N0[F].sum(1); fn = np.where(((fn * ref).sum(1) < 0)[:, None], -fn, fn)
    fu = fn / np.maximum(np.linalg.norm(fn, axis=1), 1e-12)[:, None]
    cv = F.ravel(); cf = np.repeat(np.arange(len(F)), 3)                           # corners: their vertex and face
    order = np.argsort(cv, kind='stable'); sv = cv[order]; sf = cf[order]
    starts = np.r_[0, np.flatnonzero(np.diff(sv)) + 1]; deg_ = np.diff(np.r_[starts, len(sv)])
    gstart = np.repeat(starts, deg_); gdeg = np.repeat(deg_, deg_)                  # per sorted corner: its vertex group
    tot = gdeg.sum()
    ii = np.repeat(np.arange(len(sv)), gdeg)                                        # every (corner, other corner of the same vertex)
    jj = np.repeat(gstart, gdeg) + (np.arange(tot) - np.repeat(np.cumsum(gdeg) - gdeg, gdeg))
    same = (fu[sf[ii]] * fu[sf[jj]]).sum(1) > np.cos(np.radians(deg))
    acc = np.zeros((len(sv), 3)); np.add.at(acc, ii[same], fn[sf[jj[same]]])
    cn = acc / np.maximum(np.linalg.norm(acc, axis=1), 1e-12)[:, None]
    bad = np.linalg.norm(acc, axis=1) < 1e-12; cn[bad] = N0[sv[bad]]
    q = np.round(cn * 64).astype(np.int64)                                         # corners with (about) the same normal stay one vertex
    key = np.stack([sv, q[:, 0], q[:, 1], q[:, 2]], 1)
    uk, inv = np.unique(key, axis=0, return_inverse=True); inv = inv.ravel()
    nn = np.zeros((len(uk), 3)); np.add.at(nn, inv, cn); nn /= np.maximum(np.linalg.norm(nn, axis=1), 1e-12)[:, None]
    vid = uk[:, 0]
    newF = np.empty(len(cv), np.int64); newF[order] = inv
    out = Mesh(m.verts[vid], newF.reshape(-1, 3).astype(np.int32), nn.astype(np.float32), m.uvs[vid], name=m.name, material=getattr(m, 'material', 'terrain'))
    if getattr(m, 'extra', None) is not None:                                      # per-vertex data that travels with the corners (the ground blend's grid ids)
        out.extra = np.asarray(m.extra)[vid]
    return out


DIAG_EPS = 1.0            # cm: the other diagonal only where it is clearly better (flat ground keeps the old cut)


def best_diagonal(h):
    """per cell (rows-1 x cols-1 of the heights h): True = cut along (i, j)-(i+1, j+1) - its ends differ less in height than the usual
    (i, j+1)-(i+1, j), so the fold runs along the slope's level lines (cliffline.js bestDiagonal is the same). Triangles then: (a, c, d), (a, d, b)
    instead of (a, c, b), (b, c, d); a = (i, j), b = (i, j+1), c = (i+1, j), d = (i+1, j+1) - the same winding"""
    h = np.asarray(h, np.float64)
    return np.abs(h[:-1, :-1] - h[1:, 1:]) + DIAG_EPS < np.abs(h[:-1, 1:] - h[1:, :-1])


def terrain_chunks(h, cell, origin=(0.0, 0.0), chunk_cells=128, stride=1, material='terrain', uv_cm=1000.0, cliff_uv=False, uvfix=None, uvw=None):
    """Split the heightfield into chunk meshes. Every chunk has (chunk_cells/stride + 1)^2 vertices (<= 65535 for 16-bit indices).
    UVs are world-space tiled in 1 uv = 1000 cm so textures stay continuous across chunks. Returns [Mesh]."""
    n = h.shape[0]
    nrm = T.normals(h, cell)
    # the 'Fix stretched texture' brush (user 2026-10-27: "a tool that can fix it"): where it painted (uvfix 0..1) the smooth cliff mapping above,
    # elsewhere the project's own mapping as before
    fix = uvfix.astype(np.float64) / 255.0 if uvfix is not None and np.any(uvfix) else None
    if fix is not None:
        OX, OY = cliff_offsets(h, cell)
    chunks = []
    step = chunk_cells
    for ci in range(0, n - 1, step):
        for cj in range(0, n - 1, step):
            i1, j1 = min(ci + step, n - 1), min(cj + step, n - 1)
            ii = np.arange(ci, i1 + 1, stride)
            jj = np.arange(cj, j1 + 1, stride)
            if ii[-1] != i1: ii = np.append(ii, i1)
            if jj[-1] != j1: jj = np.append(jj, j1)
            J, I = np.meshgrid(jj, ii)
            x = origin[0] + J * cell; y = origin[1] + I * cell; z = h[I, J]
            V = np.stack([x, y, z], -1).reshape(-1, 3).astype(np.float32)
            Nn = nrm[I, J].reshape(-1, 3)
            if cliff_uv:                 # steep faces: the height runs across the texture (no long streaks down a cliff); flat ground unchanged
                ou, ov = -Nn[..., 0].reshape(x.shape) * z, -Nn[..., 1].reshape(y.shape) * z
            else:
                ou, ov = np.zeros_like(x, dtype=np.float64), np.zeros_like(y, dtype=np.float64)
            if fix is not None:
                f = fix[I, J]; ou = (1 - f) * ou + f * OX[I, J]; ov = (1 - f) * ov + f * OY[I, J]
            UV = np.stack([(x + ou) / uv_cm, (y + ov) / uv_cm], -1).reshape(-1, 2).astype(np.float32)
            if uvw is not None:          # the seamless mapping (terrainuv.unwrap): every point's own texture coordinates, no seams
                UV = np.stack([uvw[0][I, J] / uv_cm, uvw[1][I, J] / uv_cm], -1).reshape(-1, 2).astype(np.float32)
            rows, cols = len(ii), len(jj)
            idx = np.arange(rows * cols).reshape(rows, cols)
            a = idx[:-1, :-1].ravel(); b = idx[:-1, 1:].ravel(); c = idx[1:, :-1].ravel(); d = idx[1:, 1:].ravel()
            # every cell cut along the diagonal that follows the slope (best_diagonal; user 2026-10-28 screenshot of a 4 m wall full of fins:
            # the fixed (i, j+1)-(i+1, j) cut folded steep ramps at 45 deg into ridges, 45 deg off the wall; this way 12 at worst)
            alt = best_diagonal(V[:, 2].reshape(rows, cols)).ravel()
            F = np.concatenate([np.where(alt[:, None], np.stack([a, c, d], 1), np.stack([a, c, b], 1)),
                                np.where(alt[:, None], np.stack([a, d, b], 1), np.stack([b, c, d], 1))]).astype(np.int32)
            m = Mesh(V, F, Nn, UV, name='Terrain_%d_%d' % (ci // step, cj // step), material=material)
            chunks.append(m)
    return chunks


# ---------------------------------------------------------------- writers
def write_obj(meshes, path):
    with open(path, 'w') as f:
        off = 1
        for m in meshes:
            f.write('o %s\n' % m.name)
            for v in m.verts:
                f.write('v %.4f %.4f %.4f\n' % tuple(v))
            if m.uvs is not None:
                for t in m.uvs:
                    f.write('vt %.5f %.5f\n' % tuple(t))
            if m.normals is not None:
                for n in m.normals:
                    f.write('vn %.5f %.5f %.5f\n' % tuple(n))
            for a, b, c in m.faces + off:
                if m.uvs is not None and m.normals is not None:
                    f.write('f %d/%d/%d %d/%d/%d %d/%d/%d\n' % (a, a, a, b, b, b, c, c, c))
                else:
                    f.write('f %d %d %d\n' % (a, b, c))
            off += len(m.verts)


def write_fbx_ascii(mesh, path, materials=None, face_mats=None, colors=None, uv2=None, uv3=None):
    """ASCII FBX 7.4 with one mesh (positions, normals, uv) and N materials (one section each) that Unreal's importer reads.
    materials: list of material names (slot names); face_mats: int array, material index per triangle (default: all 0);
    colors: N x 4 vertex colours 0..1 (rgba); uv2: N x 2 second UV set (the game's ground meshes all have both: S75);
    uv3: F x 3 x 2 third UV set per triangle corner (lightmap charts, see box_uv; written only with uv2)."""
    # Unreal's FBX importer mirrors Y (FBX is right-handed, Unreal left-handed): write y negated so the mesh lands as authored
    V = mesh.verts.astype(np.float64) * np.array([1.0, -1.0, 1.0])
    F = mesh.faces
    if mesh.normals is None:
        mesh.compute_normals()
    N = mesh.normals.astype(np.float64) * np.array([1.0, -1.0, 1.0])
    mats = list(materials) if materials else [mesh.material]
    fm = np.zeros(len(F), np.int32) if face_mats is None else np.asarray(face_mats, np.int32)
    idx = []
    for a_, b_, c_ in F:
        idx += [int(a_), int(b_), ~int(c_)]
    uvs = mesh.uvs if mesh.uvs is not None else np.zeros((len(V), 2), np.float32)
    def arr(a_, fmt='%.6g'): return ','.join(fmt % x for x in np.asarray(a_).ravel())
    nm = len(mats)
    lines = []
    w = lines.append
    w('; FBX 7.4.0 project file')
    w('FBXHeaderExtension:  {\n\tFBXHeaderVersion: 1003\n\tFBXVersion: 7400\n\tCreator: "OnionWorks"\n}')
    w('GlobalSettings:  {\n\tVersion: 1000\n\tProperties70:  {\n\t\tP: "UpAxis", "int", "Integer", "",2\n\t\tP: "UpAxisSign", "int", "Integer", "",1\n\t\tP: "FrontAxis", "int", "Integer", "",1\n\t\tP: "FrontAxisSign", "int", "Integer", "",-1\n\t\tP: "CoordAxis", "int", "Integer", "",0\n\t\tP: "CoordAxisSign", "int", "Integer", "",1\n\t\tP: "UnitScaleFactor", "double", "Number", "",1\n\t}\n}')
    w('Definitions:  {\n\tVersion: 100\n\tCount: %d\n\tObjectType: "Model" {\n\t\tCount: 1\n\t}\n\tObjectType: "Geometry" {\n\t\tCount: 1\n\t}\n\tObjectType: "Material" {\n\t\tCount: %d\n\t}\n}' % (2 + nm, nm))
    w('Objects:  {')
    w('\tGeometry: 1000, "Geometry::%s", "Mesh" {' % mesh.name)
    w('\t\tVertices: *%d {\n\t\t\ta: %s\n\t\t}' % (len(V) * 3, arr(V, '%.5f')))
    w('\t\tPolygonVertexIndex: *%d {\n\t\t\ta: %s\n\t\t}' % (len(idx), ','.join(str(i) for i in idx)))
    w('\t\tGeometryVersion: 124')
    w('\t\tLayerElementNormal: 0 {\n\t\t\tVersion: 101\n\t\t\tName: ""\n\t\t\tMappingInformationType: "ByVertice"\n\t\t\tReferenceInformationType: "Direct"\n\t\t\tNormals: *%d {\n\t\t\t\ta: %s\n\t\t\t}\n\t\t}' % (len(N) * 3, arr(N, '%.5f')))
    w('\t\tLayerElementUV: 0 {\n\t\t\tVersion: 101\n\t\t\tName: "UVMap"\n\t\t\tMappingInformationType: "ByVertice"\n\t\t\tReferenceInformationType: "Direct"\n\t\t\tUV: *%d {\n\t\t\t\ta: %s\n\t\t\t}\n\t\t}' % (len(uvs) * 2, arr(uvs, '%.5f')))
    if uv2 is not None and uv3 is not None:
        w('\t\tLayerElementUV: 2 {\n\t\t\tVersion: 101\n\t\t\tName: "UVMap3"\n\t\t\tMappingInformationType: "ByPolygonVertex"\n\t\t\tReferenceInformationType: "Direct"\n\t\t\tUV: *%d {\n\t\t\t\ta: %s\n\t\t\t}\n\t\t}' % (np.asarray(uv3).size, arr(uv3, '%.4f')))
    if uv2 is not None:
        w('\t\tLayerElementUV: 1 {\n\t\t\tVersion: 101\n\t\t\tName: "UVMap2"\n\t\t\tMappingInformationType: "ByVertice"\n\t\t\tReferenceInformationType: "Direct"\n\t\t\tUV: *%d {\n\t\t\t\ta: %s\n\t\t\t}\n\t\t}' % (len(uv2) * 2, arr(uv2, '%.5f')))
    if colors is not None:
        w('\t\tLayerElementColor: 0 {\n\t\t\tVersion: 101\n\t\t\tName: "Col"\n\t\t\tMappingInformationType: "ByVertice"\n\t\t\tReferenceInformationType: "Direct"\n\t\t\tColors: *%d {\n\t\t\t\ta: %s\n\t\t\t}\n\t\t}' % (len(colors) * 4, arr(colors, '%.4f')))
    if nm == 1:
        w('\t\tLayerElementMaterial: 0 {\n\t\t\tVersion: 101\n\t\t\tName: ""\n\t\t\tMappingInformationType: "AllSame"\n\t\t\tReferenceInformationType: "IndexToDirect"\n\t\t\tMaterials: *1 {\n\t\t\t\ta: 0\n\t\t\t}\n\t\t}')
    else:
        w('\t\tLayerElementMaterial: 0 {\n\t\t\tVersion: 101\n\t\t\tName: ""\n\t\t\tMappingInformationType: "ByPolygon"\n\t\t\tReferenceInformationType: "IndexToDirect"\n\t\t\tMaterials: *%d {\n\t\t\t\ta: %s\n\t\t\t}\n\t\t}' % (len(fm), ','.join(str(int(x)) for x in fm)))
    w('\t\tLayer: 0 {\n\t\t\tVersion: 100\n\t\t\tLayerElement:  {\n\t\t\t\tType: "LayerElementNormal"\n\t\t\t\tTypedIndex: 0\n\t\t\t}\n\t\t\tLayerElement:  {\n\t\t\t\tType: "LayerElementMaterial"\n\t\t\t\tTypedIndex: 0\n\t\t\t}\n\t\t\tLayerElement:  {\n\t\t\t\tType: "LayerElementUV"\n\t\t\t\tTypedIndex: 0\n\t\t\t}' + (
        '\n\t\t\tLayerElement:  {\n\t\t\t\tType: "LayerElementColor"\n\t\t\t\tTypedIndex: 0\n\t\t\t}' if colors is not None else '') + '\n\t\t}')
    if uv2 is not None:
        w('\t\tLayer: 1 {\n\t\t\tVersion: 100\n\t\t\tLayerElement:  {\n\t\t\t\tType: "LayerElementUV"\n\t\t\t\tTypedIndex: 1\n\t\t\t}\n\t\t}')
    if uv2 is not None and uv3 is not None:
        w('\t\tLayer: 2 {\n\t\t\tVersion: 100\n\t\t\tLayerElement:  {\n\t\t\t\tType: "LayerElementUV"\n\t\t\t\tTypedIndex: 2\n\t\t\t}\n\t\t}')
    w('\t}')
    w('\tModel: 2000, "Model::%s", "Mesh" {\n\t\tVersion: 232\n\t\tProperties70:  {\n\t\t\tP: "DefaultAttributeIndex", "int", "Integer", "",0\n\t\t}\n\t\tShading: T\n\t\tCulling: "CullingOff"\n\t}' % mesh.name)
    for k, mname in enumerate(mats):
        w('\tMaterial: %d, "Material::%s", "" {\n\t\tVersion: 102\n\t\tShadingModel: "phong"\n\t\tMultiLayer: 0\n\t}' % (3000 + k, mname))
    w('}')
    conn = ['\tC: "OO",1000,2000'] + ['\tC: "OO",%d,2000' % (3000 + k) for k in range(nm)] + ['\tC: "OO",2000,0']
    w('Connections:  {\n' + '\n'.join(conn) + '\n}')
    open(path, 'w').write('\n'.join(lines) + '\n')


def box_uv(mesh, scale_cm=100.0):
    """per-corner UVs (F x 3 x 2) by box projection: each triangle on the plane of its main normal axis, in metres. Neighbours on the same plane
    share corner UVs, so Unreal's lightmap packer (FLayoutUV) sees them as one chart; cliffs get their own charts instead of being squashed
    like in the top-down UV1. Source for the generated lightmap layout (light bake, 2026-10-28)."""
    V = np.asarray(mesh.verts, np.float64)
    F = np.asarray(mesh.faces)
    tri = V[F]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ax = np.argmax(np.abs(n), axis=1)
    keep = np.array([[1, 2], [0, 2], [0, 1]])[ax]                          # x-facing -> (y, z), y-facing -> (x, z), z-facing -> (x, y)
    uv = np.take_along_axis(tri, np.repeat(keep[:, None, :], 3, axis=1), axis=2) / scale_cm
    uv[ax == 0, :, 0] += 1.0e4; uv[ax == 1, :, 0] += 2.0e4                 # planes far apart in UV: no accidental joins between axes
    return uv.astype(np.float32)


def index_ok(mesh):
    return len(mesh.verts) <= config.MAX_MESH_VERTS
