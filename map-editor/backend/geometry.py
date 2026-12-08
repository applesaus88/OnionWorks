"""Terrain geometry export: chunk meshes (visual per material + ground/wall collision) -> FBX -> Unreal import + cook on this Mac ->
collision settings of the game's own pieces -> a replacement GameArea level (engine StaticMeshActors + sun/sky) -> stage."""
import hashlib, json, math, re, shutil
from pathlib import Path
import numpy as np
from . import config, cookbridge, materials, meshio, project as P, terrain as T, collision, textures, propcollision, terraintags

BLANK_DEFAULT = ['Background', 'Effects', 'Foliage', 'Plants', 'Objects']      # vanilla sublevels emptied for a new cave floor


def _safe(s):
    return re.sub(r'[^A-Za-z0-9_]', '_', s)


def load_arrays(project, proj):
    n = proj['terrain']['n']
    h = P.load_height(project)
    def u8(rel, size):
        try:
            return P.load_u8(project, rel, n)
        except Exception:
            return np.zeros((n, n), np.uint8)
    holes = u8('terrain/holes.u8', n)
    raw0 = np.frombuffer(P.read_file(project, 'terrain/splat0.rgba'), np.uint8)[:n * n * 4].reshape(n, n, 4)
    raw1 = np.frombuffer(P.read_file(project, 'terrain/splat1.rgba'), np.uint8)[:n * n * 4].reshape(n, n, 4)
    dom = np.argmax(np.concatenate([raw0, raw1], 2), axis=2).astype(np.int32)
    return h, holes, dom


def load_weights(project, proj):
    """the paint weights of the 8 ground layers per grid point (n x n x 8, 0..255)"""
    n = proj['terrain']['n']
    raw0 = np.frombuffer(P.read_file(project, 'terrain/splat0.rgba'), np.uint8)[:n * n * 4].reshape(n, n, 4)
    raw1 = np.frombuffer(P.read_file(project, 'terrain/splat1.rgba'), np.uint8)[:n * n * 4].reshape(n, n, 4)
    return np.concatenate([raw0, raw1], 2).astype(np.float32)


def layer_materials(proj):
    out = []
    for i, l in enumerate(proj['layers']):
        gm = l.get('gameMaterial')
        if not gm:
            s = materials.suggest(l.get('tag') or l.get('name') or 'Grass')
            gm = s['path'] if s else None
        out.append(gm)
    return out


def _sub_mesh(mesh, face_idx, name):
    f = mesh.faces[face_idx]
    used, inv = np.unique(f.ravel(), return_inverse=True)
    m = meshio.Mesh(mesh.verts[used], inv.reshape(-1, 3), mesh.normals[used] if mesh.normals is not None else None,
                    mesh.uvs[used] if mesh.uvs is not None else None, name=name)
    return m


def MT_main(ref):
    """the main texture of a game material as it is (before any twin swap)"""
    from . import modeltex
    n = (ref or '').split('.')[-1].split('/')[-1]
    tx = modeltex._layer_textures(n)
    return tx.get('Diffuse_%02d' % modeltex.main_layer(n)) if tx else modeltex.color_texture(n)


def terrain_layer(ref, proj=None):
    """(material reference the build uses for a ground layer, its vertex colour): a game material the game does not draw on our ground is
    swapped for its Soft ground twin (groundmat.twin, S77); own materials keep their reference (their base is swapped in textures.post_cook)"""
    from . import groundmat
    if not ref or ref.startswith('custom:'):
        return ref, section_color(ref, proj)
    n, slot = groundmat.twin(ref)
    if not n:
        return ref, section_color(ref, proj)
    pkg = groundmat.package(n) or ref
    return pkg, section_color(pkg, proj, slot)


def section_color(ref, proj=None, slot=None):
    """the vertex colour a game material needs on our meshes (S75): a two-layer ground material (M_stg_Ground_Layer_*: Diffuse_01 + Diffuse_02,
    blended by vertex alpha, with an opacity mask) -> rgb 127 + alpha of its main texture (255 = Diffuse_02, 0 = Diffuse_01); one texture
    (rock walls, cliffs: those game meshes are white or uncoloured) -> white. 'custom:<id>' (a clone of a game material with your texture
    in some slots, S76) follows the slot your texture is in."""
    from . import modeltex
    if ref and ref.startswith('custom:'):
        m = next((x for x in (proj or {}).get('materials', []) if x.get('id') == ref[7:]), None)
        if not m:
            return [1.0] * 4
        nm = (m.get('base') or '').split('.')[-1].split('/')[-1]
        from . import groundmat
        if nm and not groundmat.draws(nm):                              # its base is swapped for the Soft twin in the build (S77)
            nm, slot = groundmat.twin(nm)
        own = set((m.get('params') or {}).keys())
        main = 1 if 'Diffuse_01' in own and 'Diffuse_02' not in own else 2 if 'Diffuse_02' in own and 'Diffuse_01' not in own else None
    else:
        nm = (ref or '').split('.')[-1].split('/')[-1]
        main = None
    if not nm or len(modeltex._layer_textures(nm)) < 2:
        return [1.0] * 4
    main = main or slot or modeltex.main_layer(nm)
    return [127.5 / 255.0] * 3 + [1.0 if main == 2 else 0.0]           # Unreal truncates: 127.5 -> 127


def ground_vertex_data(vis, face_mats, mat_refs, proj=None):
    """the game's look data for one of our visual meshes (terrain chunk, imported prop, gate tile; S75): every game mesh with a two-layer
    ground material has vertex colours and a second UV set; without colours the game drew almost none of our ground. Vertices are split
    per section so each section gets its own colour (section_color). mat_refs: the material reference of each section (game path or custom:<id>).
    returns (mesh, face_mats, colors N x 4, uv2 N x 2)"""
    fm = np.asarray(face_mats, np.int32)
    key = fm[:, None].repeat(3, 1).ravel().astype(np.int64) * len(vis.verts) + vis.faces.ravel()
    used, inv = np.unique(key, return_inverse=True)
    vi = (used % len(vis.verts)).astype(np.int64)
    vmat = (used // len(vis.verts)).astype(np.int32)
    m = meshio.Mesh(vis.verts[vi], inv.reshape(-1, 3), vis.normals[vi] if vis.normals is not None else None,
                    vis.uvs[vi] if vis.uvs is not None else None, name=vis.name)
    per = [r[1] if isinstance(r, tuple) else section_color(r, proj) for r in mat_refs]         # (ref, colour) pairs from terrain_layer, or refs
    col = np.array(per, np.float32)[vmat] if per else np.ones((len(vi), 4), np.float32)
    lo, hi = m.verts[:, :2].min(0), m.verts[:, :2].max(0)
    uv2 = (m.verts[:, :2] - lo) / np.maximum(hi - lo, 1e-3)
    return m, fm, col, uv2.astype(np.float32)


def _nintendo_visual(m, fidx, i0, j0, cols, blend, n):
    """the chunk's triangles as they are (none cut), each with the material of its two strongest paints (groundblend): returns (Mesh with .extra =
    every corner's grid id, face_mats, sections [{'kind': 'single', 'paint'} | {'kind': 'pair', 'la', 'lb'}])"""
    from . import groundblend
    F = m.faces[fidx]
    vi = np.arange(len(m.verts)); gid = (i0 + vi // cols) * n + (j0 + vi % cols)
    Wb = blend['W'].reshape(n * n, -1); slots = blend['slots']
    a, b = groundblend.face_pairs(Wb[gid[F]])
    secs, key_of, fm = [], {}, np.empty(len(F), np.int32)
    for code in np.unique(a * 16 + (b + 1)):
        pa, pb = int(code // 16), int(code % 16) - 1
        if pb < 0 or slots[pa] is None or slots[pb] is None:
            spec = ('single', pa, -1)
        else:
            spec = ('pair', min(pa, pb), max(pa, pb))
        if spec not in key_of:
            key_of[spec] = len(secs)
            secs.append({'kind': spec[0], 'paint': spec[1]} if spec[0] == 'single' else {'kind': 'pair', 'la': spec[1], 'lb': spec[2]})
        fm[(a * 16 + (b + 1)) == code] = key_of[spec]
    vis = meshio.Mesh(m.verts, F, m.normals, m.uvs, name=m.name)
    vis.extra = gid
    return vis, fm, secs


def ground_vertex_data_blend(vis, face_mats, secs, Wb, tl, pair_slots):
    """ground_vertex_data for the Nintendo blend: corners split per section, every colour RGB 255 (as on Nintendo's ground) and ALPHA = the share
    of the paint in the material's slot 2 (0 = slot 1); a one-paint section the alpha of that paint's slot"""
    fm = np.asarray(face_mats, np.int32)
    key = fm[:, None].repeat(3, 1).ravel().astype(np.int64) * len(vis.verts) + vis.faces.ravel()
    used, inv = np.unique(key, return_inverse=True)
    vi = (used % len(vis.verts)).astype(np.int64); vmat = (used // len(vis.verts)).astype(np.int32)
    m = meshio.Mesh(vis.verts[vi], inv.reshape(-1, 3), vis.normals[vi] if vis.normals is not None else None, vis.uvs[vi] if vis.uvs is not None else None, name=vis.name)
    W = np.asarray(Wb).reshape(-1, np.asarray(Wb).shape[-1])[np.asarray(vis.extra)[vi]]
    A = np.zeros(len(vi), np.float64)
    for k, sc in enumerate(secs):
        sel = vmat == k
        if sc['kind'] == 'single':
            A[sel] = tl[sc['paint']][1][3] if tl[sc['paint']][1] else 0.0
        else:
            la, lb = sc['la'], sc['lb']; sa, sb = pair_slots[k]
            wa, wb = W[sel, la], W[sel, lb]; share_b = wb / np.maximum(wa + wb, 1e-9)
            A[sel] = share_b if sb == 2 else 1.0 - share_b
    col = np.concatenate([np.ones((len(vi), 3)), A[:, None]], 1).astype(np.float32)
    lo, hi = m.verts[:, :2].min(0), m.verts[:, :2].max(0)
    uv2 = (m.verts[:, :2] - lo) / np.maximum(hi - lo, 1e-3)
    return m, fm, col, uv2.astype(np.float32)


def _blended_visual(m, fidx, i0, j0, cols, scores, name, edgez=None, raw=None, S2g=None):
    """S82: the chunk's triangles with the borders between ground layers cut along the smooth, slightly random line where two layers' scores
    are equal (terrainedge); returns (Mesh, face_mats, layers)"""
    from . import terrainedge as TE
    nv = len(m.verts)
    vi = np.arange(nv)
    Sv = scores[i0 + vi // cols, j0 + vi % cols]
    win = np.argmax(Sv, axis=1)
    Ev = edgez[i0 + vi // cols, j0 + vi % cols] if edgez is not None else None      # Level paint edge heights (NaN = none)
    Wv = raw[i0 + vi // cols, j0 + vi % cols] if raw is not None else None             # the paint as painted (no blur / randomness): wall lines
    F = m.faces[fidx]
    wf = win[F]
    uni = (wf[:, 0] == wf[:, 1]) & (wf[:, 1] == wf[:, 2])
    V, N, U = [m.verts], [m.normals], [m.uvs]
    extra, cache = [], {}
    faces, lay = [F[uni]], [wf[uni, 0]]
    wf_of = lambda f: win[f]
    def point(a, b, t):
        if t <= 1e-6 or a == b:
            return a
        if t >= 1 - 1e-6:
            return b
        k = (a, b, round(t, 5)) if a < b else (b, a, round(1 - t, 5))
        if k not in cache:
            cache[k] = nv + len(extra); extra.append(k)
        return cache[k]
    def inner(f, w):                                              # a point inside triangle f (weights w of its corners), shared by its pieces
        k = ('i', int(f[0]), int(f[1]), int(f[2]), round(float(w[0]), 5), round(float(w[1]), 5))
        if k not in cache:
            cache[k] = nv + len(extra); extra.append(('i', int(f[0]), int(f[1]), int(f[2]), float(w[0]), float(w[1]), float(w[2])))
        return cache[k]
    bf, bl = [], []
    if S2g is not None:                                                      # the whole map's scores (wall_scores_global): chunks agree on shared edges
        S2 = S2g[(i0 + vi // cols) * scores.shape[1] + j0 + vi % cols]
    else:
        S2 = _wall_scores(m.verts, F, win, Sv, Ev, AUTO_NZ, Wv)              # on slopes: paint by height against the smooth border lines
    win2 = np.argmax(S2, axis=1)
    if Ev is not None and S2g is None:                                       # (per-chunk scores only) Level paint edge corners keep their own paint
        mk = np.isfinite(Ev); win2[mk] = win[mk]
    wf2 = win2[F]                                                            # one paint or not: by the new scores, the same as the cutting below
    uni2 = (wf2[:, 0] == wf2[:, 1]) & (wf2[:, 1] == wf2[:, 2])
    faces, lay = [F[uni2]], [wf2[uni2, 0]]
    for f in F[~uni2]:
        tv = m.verts[f]; nrm = np.cross(tv[1] - tv[0], tv[2] - tv[0])
        if S2g is not None or Ev is None or not np.isfinite(Ev[f]).any():     # the whole map's scores hold the level edges too: one cut for all
            for L, pp in _argmax_pieces(f, S2, win2, point, inner):
                if len(set(pp)) == 3:
                    bf.append(pp); bl.append(L)
            continue
        if Ev is not None and np.isfinite(Ev[f]).any():
            for L, pp in _level_cut(f, tv, wf_of(f), Ev[f], point):
                if len(set(pp)) == 3:
                    bf.append(pp); bl.append(L)
            continue
        steep = abs(nrm[2]) < TE.STEEP_NZ * max(np.linalg.norm(nrm), 1e-9)     # a wall: its border slides to the foot, the wall takes its top's layer (S85)
        for L, pts in TE.split_triangle(None, Sv[f]):
            pp = []
            for a, b, t in pts:
                if steep and a != b and 0 < t < 1:
                    t = 0.0 if tv[a][2] <= tv[b][2] else 1.0
                pp.append(point(int(f[a]), int(f[b]), float(t)))
            if len(set(pp)) == 3:
                bf.append(pp); bl.append(L)
    if extra:                                                     # edge points (a, b, t) and inner points ('i', c0, c1, c2, w0, w1, w2)
        ids = np.array([[e[0], e[1], e[1]] if e[0] != 'i' else [e[1], e[2], e[3]] for e in extra])
        wts = np.array([[1 - e[2], e[2], 0.0] if e[0] != 'i' else [e[4], e[5], e[6]] for e in extra])[:, :, None]
        V.append((m.verts[ids] * wts).sum(1))
        nn = (m.normals[ids] * wts).sum(1)
        N.append(nn / np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-9))
        U.append((m.uvs[ids] * wts).sum(1))
    if bf:
        faces.append(np.array(bf, np.int32)); lay.append(np.array(bl, np.int32))
    allf = np.concatenate(faces).astype(np.int32); alll = np.concatenate(lay).astype(np.int32)
    full = meshio.Mesh(np.concatenate(V).astype(np.float32), allf, np.concatenate(N).astype(np.float32), np.concatenate(U).astype(np.float32), name=name)
    used, inv = np.unique(allf.ravel(), return_inverse=True)              # drop the vertices of hole cells
    vis = meshio.Mesh(full.verts[used], inv.reshape(-1, 3), full.normals[used], full.uvs[used], name=name)
    layers = sorted(set(alll.tolist()))
    return vis, np.array([layers.index(l) for l in alll], np.int32), layers


AUTO_NZ = 0.85                     # faces steeper than ~32 degrees get the smooth border lines (user 2026-10-28: teeth also on less steep bed walls)


def _auto_edge_heights(verts, F, win, Sv, Ev, steep_nz, radius=120.0):
    """user 2026-10-28: 'permanently remove all the triangles ever in the game for ground stuff' / 'Nothing has fixed?': on sloped faces the border
    between two paints followed the long triangles and came out as teeth. The height where two paints really cross is taken from their scores on
    every edge of a sloped triangle (no Level paint edge there) and kept PER PAINT PAIR (a low bed wall has two borders close together: brown top /
    dark wall and dark wall / dirt - averaged together they broke both). Returns {'r': radius, pair: {cell: [(x, y, z)]}} for _line_z."""
    lines = {'r': radius}
    seen = set()
    for f in F:
        tv = verts[f]
        nrm = np.cross(tv[1] - tv[0], tv[2] - tv[0]); ln = np.linalg.norm(nrm)
        if ln < 1e-9 or abs(nrm[2]) >= steep_nz * ln or (Ev is not None and np.isfinite(Ev[f]).any()):
            continue
        for k in range(3):
            a, b = int(f[k]), int(f[(k + 1) % 3])
            key = (min(a, b), max(a, b))
            if win[a] == win[b] or key in seen:
                continue
            seen.add(key)
            la, lb = win[a], win[b]
            da, db = Sv[a, la] - Sv[a, lb], Sv[b, la] - Sv[b, lb]
            t = 0.5 if da == db else min(max(da / (da - db), 0.0), 1.0)
            p = verts[a] + (verts[b] - verts[a]) * t
            pair = (int(min(la, lb)), int(max(la, lb)))
            hi_p = int(la) if verts[a][2] >= verts[b][2] else int(lb)
            lines.setdefault(pair, {}).setdefault((int(p[0] // radius), int(p[1] // radius)), []).append((float(p[0]), float(p[1]), float(p[2]), hi_p))
            vote = lines.setdefault('votes', {}).setdefault(pair, {}); vote[hi_p] = vote.get(hi_p, 0) + 1
    votes = lines.pop('votes', {})
    lines['top'] = {pr: max(v, key=v.get) for pr, v in votes.items()}
    return lines


def _line_z(lines, pair, x, y):
    """the smoothed height of a paint pair's border line at (x, y): the mean of its crossings within the radius (then twice the radius), else None"""
    g = lines.get(pair)
    if not g:
        return None
    r = lines['r']; gx, gy = int(x // r), int(y // r)
    for reach, cells in ((r, 1), (2 * r, 2)):
        sm = c = 0.0
        for dx in range(-cells, cells + 1):
            for dy in range(-cells, cells + 1):
                for px, py, pz, _ in g.get((gx + dx, gy + dy), ()):
                    if (px - x) ** 2 + (py - y) ** 2 <= reach * reach:
                        sm += pz; c += 1
        if c:
            return sm / c
    return None


def _line_top(lines, pair, x, y, default):
    """which paint of the pair is on top HERE: the majority of the crossings near (x, y) (the same reach as _line_z). A map-wide vote (ground
    doctor 2026-10-29, once the paint scores were worked out for the whole map) turned the paint upside down wherever a pair is the other way
    round - bed soil above paving on raised beds, paving above bed soil elsewhere: dark wedges cut into a paved top"""
    g = lines.get(pair)
    if not g:
        return default
    r = lines['r']; gx, gy = int(x // r), int(y // r)
    for reach, cells in ((r, 1), (2 * r, 2)):
        cnt = {}
        for dx in range(-cells, cells + 1):
            for dy in range(-cells, cells + 1):
                for px, py, _, hp in g.get((gx + dx, gy + dy), ()):
                    if (px - x) ** 2 + (py - y) ** 2 <= reach * reach:
                        cnt[hp] = cnt.get(hp, 0) + 1
        if cnt:
            return max(cnt, key=cnt.get)
    return default


WALL_ONLY = False          # tried 2026-10-29: specks 267 -> 85 but fins 373 -> 705, teeth 517 -> 649, 21 wall paint spikes - kept off


def _hs(dz):
    """a height score: 0.5 at the line, 1 per metre (unclamped). Tried on the paint's own 0..255 scale (ground doctor 2026-10-29) to stop mixed
    triangles pressing their cut onto the height-scored corner: worse at 2.55 / cm (zigzags 3252 -> 3383, specks 267 -> 459, 5 new spikes) and at
    25.5 / cm (24 spikes, 643 specks) - the height scores then tie with blended paint. Kept as it was"""
    return 0.5 + dz / 100.0


def _wall_scores(verts, F, win, Sv, Ev, steep_nz, Wr=None, radius=120.0):
    """paint scores per corner, with the corners of sloped triangles scored by HEIGHT against the smooth border lines (user 2026-10-28: 'permanently
    remove all the triangles ever in the game for ground stuff' / 'Nothing has fixed?'): every paint pair that meets on a slope gets a line (the
    heights where their scores cross, averaged over `radius` cm, per pair so the two borders of a low bed wall stay apart) and knows which of the
    two is on top; a corner there scores each paint by how far it is above the lines it must be above / below the lines it must be below. The
    pieces (_argmax_pieces) are then cut where these scores are equal: one smooth line per border, bands that run through or end in a triangle,
    no teeth, no cracks. Corners with a Level paint edge or on flat ground keep their scores."""
    # the lines come from the paint as painted (Wr): the blurred, randomised scores smeared where a narrow wall's paint begins (the editor test
    # wandered 34 - 70 cm for a border at 60); flat ground keeps the soft borders
    winr = np.argmax(Wr, axis=1) if Wr is not None else win
    lines = _auto_edge_heights(verts, F, winr, Wr if Wr is not None else Sv, Ev, steep_nz, radius)
    S2 = np.array(Sv, np.float64, copy=True)
    if len(lines) <= 2:
        return S2
    tops = lines.pop('top', {})
    sloped = set()
    for f in F:
        if winr[f[0]] == winr[f[1]] == winr[f[2]] and win[f[0]] == win[f[1]] == win[f[2]]:
            continue
        tv = verts[f]; nrm = np.cross(tv[1] - tv[0], tv[2] - tv[0]); ln = np.linalg.norm(nrm)
        if ln > 1e-9 and abs(nrm[2]) < steep_nz * ln and not (Ev is not None and np.isfinite(Ev[f]).any()):
            sloped.update(int(v) for v in f)
    if WALL_ONLY:
        # points that also touch flatter ground keep their own paint scores: there a border decided by centimetres of height wobbled along
        # every wall foot (ground doctor 2026-10-29: 684 of 878 big zigzags next to height-scored paint)
        fl = set()
        for f in F:
            tv = verts[f]; nrm = np.cross(tv[1] - tv[0], tv[2] - tv[0]); ln = np.linalg.norm(nrm)
            if ln > 1e-9 and abs(nrm[2]) >= steep_nz * ln:
                fl.update(int(v) for v in f)
        sloped -= fl
    for v in sloped:
        x, y, z = float(verts[v][0]), float(verts[v][1]), float(verts[v][2])
        cons = {}
        for pair in lines:
            if pair == 'r':
                continue
            zl = _line_z(lines, pair, x, y)
            if zl is None:
                continue
            tp = _line_top(lines, pair, x, y, tops.get(pair, pair[0])); lp = pair[1] if tp == pair[0] else pair[0]
            cons.setdefault(tp, ([], []))[0].append(z - zl); cons.setdefault(lp, ([], []))[1].append(zl - z)
        if not cons:
            continue
        row = np.minimum(S2[v], 0.0) - 1.0                           # paints without a line here step back
        for p_, (ups, downs) in cons.items():
            # straight-line functions of height, so interpolating along an edge is exact: a top paint rises with height, a bottom paint falls, a band
            # paint between two lines stays level (scoring it by 'distance to both lines' peaked mid-wall and pinched the band on long edges)
            row[p_] = _hs(0.0) if (ups and downs) else _hs(min(ups) if ups else min(downs))
        S2[v] = row
    return S2


def _argmax_pieces(f, S, win, point, inner):
    """the pieces of triangle f: each paint takes the part where its score (interpolated from the corners) is the highest - the triangle clipped by
    S_p >= S_q for every other paint q. They fill it exactly (no holes, no overlaps), and a point on an edge depends only on that edge's two
    corners, so both triangles on an edge cut it at the same place (no cracks)."""
    Sc = [np.asarray(S[int(v)], np.float64) for v in f]
    NP = len(Sc[0])                                               # every paint that can win somewhere in it: not beaten by one other paint at all 3 corners
    C = [p_ for p_ in range(NP) if not any(all(Sc[k][q] > Sc[k][p_] for k in range(3)) for q in range(NP) if q != p_)]
    out = []
    for p_ in C:
        poly = [np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])]
        for q in C:
            if q == p_:
                continue
            g = lambda w: sum(w[k] * (Sc[k][p_] - Sc[k][q]) for k in range(3))
            # an exact tie goes to the lower paint number (ground doctor 2026-10-29: two paints tied at all three corners both took the whole
            # triangle - two copies on top of each other, flickering); the same rule everywhere, so neighbours still cut shared edges alike
            ins = (lambda v: v >= 0) if p_ < q else (lambda v: v > 0)
            res = []
            for i_ in range(len(poly)):
                P, Q = poly[i_], poly[(i_ + 1) % len(poly)]
                gp, gq = g(P), g(Q)
                if ins(gp):
                    res.append(P)
                if ins(gp) != ins(gq):
                    s_ = gp / (gp - gq)
                    res.append(P + (Q - P) * s_)
            poly = res
            if len(poly) < 3:
                break
        if len(poly) < 3:
            continue
        ids = []
        for w in poly:
            w = np.where(np.abs(w) < 1e-6, 0.0, w)                     # on an edge give or take rounding: an edge point, shared with the neighbour
            w = w / w.sum()
            nz = [k for k in range(3) if w[k] > 0.0]
            if len(nz) == 1:
                ids.append(int(f[nz[0]]))
            elif len(nz) == 2:
                a, b = nz
                ids.append(point(int(f[a]), int(f[b]), float(w[b] / (w[a] + w[b]))))
            else:
                ids.append(inner(f, w / w.sum()))
        # a point twice in a row (a cut that lands on a corner where two paints tie gives that corner again): dropped first, or the fan below
        # threw away real area of the piece - small holes in the ground (ground doctor 2026-10-29: 2-5 cracks after a paint blur)
        ids = [x for k, x in enumerate(ids) if x != ids[k - 1]] if len(ids) > 1 else ids
        if len(set(ids)) < 3:
            continue
        for k in range(1, len(ids) - 1):
            out.append((p_, [ids[0], ids[k], ids[k + 1]]))
    return out


def box_uv_steep(m, col, uv2, uv_cm, nz_max=0.7):
    """user 2026-10-28 ('fix texture doesnt work', screenshots of smeared cliffs): the ground's texture is laid from above (x, y), so on a steep face
    it stretches; the 'cliff' mapping shifted it by slope x height and smeared it at rims. Here every steep triangle (normal z under nz_max) gets
    its own corners with the texture projected from the side it faces (y-z or x-z, like a box), so walls show it undistorted; flat ground keeps
    its mapping. Returns (mesh, colours, uv2) with the steep corners split off."""
    V, F = m.verts.astype(np.float64), m.faces
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    ln = np.maximum(np.linalg.norm(fn, axis=1), 1e-9)
    steep = np.abs(fn[:, 2]) / ln < nz_max
    if not steep.any():
        return m, col, uv2
    old = F[steep].ravel()
    side = np.repeat(np.abs(fn[steep, 0]) > np.abs(fn[steep, 1]), 3)        # facing x: project on y-z, else x-z
    pv = V[old]
    uv_new = np.stack([np.where(side, pv[:, 1], pv[:, 0]) / uv_cm, -pv[:, 2] / uv_cm], 1).astype(np.float32)
    F2 = F.copy(); F2[steep] = (len(V) + np.arange(len(old))).reshape(-1, 3)
    mm = meshio.Mesh(np.concatenate([m.verts, m.verts[old]]).astype(np.float32), F2.astype(np.int32),
                     np.concatenate([m.normals, m.normals[old]]).astype(np.float32), np.concatenate([m.uvs, uv_new]).astype(np.float32), name=m.name)
    used, inv = np.unique(F2.ravel(), return_inverse=True)                   # drop the corners no triangle uses any more
    mm = meshio.Mesh(mm.verts[used], inv.reshape(-1, 3).astype(np.int32), mm.normals[used], mm.uvs[used], name=m.name)
    col2 = np.concatenate([col, col[old]])[used] if col is not None else None
    uv22 = np.concatenate([uv2, uv2[old]])[used] if uv2 is not None else None
    return mm, col2, uv22


CLIFF_R, CLIFF_CAP = 3, 1.45           # line fit radius (grid steps) and the most a point may move (grid steps); the same in cliffline.js. 1.45: a face
                                       # corner joined by the grid's long diagonal is up to 1.41 steps off (0.9 left 22 cm teeth); fold guard: unfold_offsets
TRI_NB = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, 1), (1, -1))    # a point's triangle neighbours (cells are cut along (i, j+1)-(i+1, j))


def _cliff_step(h, cell, offx, offy, ci, cj, R=CLIFF_R, k=0.35, cap=CLIFF_CAP):
    """one Smooth cliff line step around grid point (ci, cj) - the same math as ui/js/cliffline.js cliffSmoothStep (the editor shows what the game
    gets): a line through the rim points around it (with their moves so far), rim / foot points slide k of the way onto it"""
    n = h.shape[0]; lim = 0.9 * cell; cap_cm = cap * cell             # lim: how big a drop is a cliff; cap: how far a point may move
    i0, i1, j0, j1 = max(0, ci - R), min(n - 1, ci + R), max(0, cj - R), min(n - 1, cj + R)
    pts = []
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            if (i - ci) ** 2 + (j - cj) ** 2 > R * R:
                continue
            z = h[i, j]; lo = hi = 0.0
            for a, b in TRI_NB:
                ii, jj = i + a, j + b
                if 0 <= ii < n and 0 <= jj < n:
                    dz = h[ii, jj] - z; lo = min(lo, dz); hi = max(hi, dz)
            # a rim: a big drop on one side and much flatter on the other; a foot the other way round. An even steep slope has no staircase and is
            # left alone (the old rule took every 42+ deg slope for a cliff and folded 4628 triangles on the Allotment, user 2026-10-28)
            if -lo > lim and hi <= -lo * 0.5:
                pts.append((i, j, True))
            elif hi > lim and -lo <= hi * 0.5:
                pts.append((i, j, False))
    tops = [p for p in pts if p[2]]
    if len(tops) < 3:
        return
    mi = sum(i + offy[i, j] / cell for i, j, _ in tops) / len(tops); mj = sum(j + offx[i, j] / cell for i, j, _ in tops) / len(tops)
    sii = sjj = sij = 0.0
    for i, j, _ in tops:
        a_, b_ = i + offy[i, j] / cell - mi, j + offx[i, j] / cell - mj; sii += a_ * a_; sjj += b_ * b_; sij += a_ * b_
    ang = 0.5 * math.atan2(2 * sij, sii - sjj); ui, uj = math.cos(ang), math.sin(ang)
    z0 = h[tops[0][0], tops[0][1]]
    hs = sum(((i - mi) * uj - (j - mj) * ui) * (h[i, j] - z0 + 1) for i, j, _ in pts)
    hp = -1.0 if hs >= 0 else 1.0
    for i, j, top in pts:
        pi, pj = i + offy[i, j] / cell, j + offx[i, j] / cell
        side = ((pi - mi) * uj - (pj - mj) * ui) * hp
        if abs(side) > cap + 0.3:
            continue
        mv = ((0.02 if top else -0.06) - side) * hp * k
        x, y = offx[i, j] - mv * ui * cell, offy[i, j] + mv * uj * cell
        r = math.hypot(x, y); f = cap_cm / r if r > cap_cm else 1.0
        offx[i, j], offy[i, j] = x * f, y * f


def _rim_classes(h, cell):
    """per grid point 1 rim, 2 foot, 0 neither - _cliff_step's rule, for every point at once"""
    n = h.shape[0]; lim = 0.9 * cell
    lo = np.zeros((n, n)); hi = np.zeros((n, n))
    for a, b in TRI_NB:
        sh = np.full((n, n), np.nan)
        sh[max(0, -a):n - max(0, a), max(0, -b):n - max(0, b)] = h[max(0, a):n - max(0, -a), max(0, b):n - max(0, -b)]
        dz = np.nan_to_num(sh - h, nan=0.0)
        lo = np.minimum(lo, dz); hi = np.maximum(hi, dz)
    return np.where((-lo > lim) & (hi <= -lo * 0.5), 1, np.where((hi > lim) & (-lo <= hi * 0.5), 2, 0)).astype(np.int8)


def _smooth_fast(h, cell, offx, offy, pts, passes, R=CLIFF_R, k=0.35, cap=CLIFF_CAP):
    """passes x _cliff_step around every point of pts, the same numbers in the same order (2026-10-30: 9.4 of the 15.5 s of terrain_mesh on the
    Allotment - every step classified the same points again and read single numpy elements): classes worked out once, flat Python lists"""
    n = h.shape[0]; cap_cm = cap * cell
    cls = _rim_classes(h, cell).ravel().tolist(); H = h.ravel().tolist(); OX = offx.ravel().tolist(); OY = offy.ravel().tolist()
    disk = [(a, b) for a in range(-R, R + 1) for b in range(-R, R + 1) if a * a + b * b <= R * R]
    cos, sin, atan2, hypot = math.cos, math.sin, math.atan2, math.hypot
    for _ in range(passes):
        for ci, cj in pts:
            P = []
            for a, b in disk:
                i, j = ci + a, cj + b
                if 0 <= i < n and 0 <= j < n:
                    c = cls[i * n + j]
                    if c:
                        P.append((i, j, c == 1))
            tops = [q for q in P if q[2]]
            if len(tops) < 3:
                continue
            mi = sum(i + OY[i * n + j] / cell for i, j, _ in tops) / len(tops); mj = sum(j + OX[i * n + j] / cell for i, j, _ in tops) / len(tops)
            sii = sjj = sij = 0.0
            for i, j, _ in tops:
                a_, b_ = i + OY[i * n + j] / cell - mi, j + OX[i * n + j] / cell - mj; sii += a_ * a_; sjj += b_ * b_; sij += a_ * b_
            ang = 0.5 * atan2(2 * sij, sii - sjj); ui, uj = cos(ang), sin(ang)
            z0 = H[tops[0][0] * n + tops[0][1]]
            hs = sum(((i - mi) * uj - (j - mj) * ui) * (H[i * n + j] - z0 + 1) for i, j, _ in P)
            hp = -1.0 if hs >= 0 else 1.0
            for i, j, top in P:
                q = i * n + j
                pi, pj = i + OY[q] / cell, j + OX[q] / cell
                side = ((pi - mi) * uj - (pj - mj) * ui) * hp
                if abs(side) > cap + 0.3:
                    continue
                mv = ((0.02 if top else -0.06) - side) * hp * k
                x, y = OX[q] - mv * ui * cell, OY[q] + mv * uj * cell
                r = hypot(x, y); f = cap_cm / r if r > cap_cm else 1.0
                OX[q], OY[q] = x * f, y * f
    offx[:] = np.asarray(OX).reshape(n, n); offy[:] = np.asarray(OY).reshape(n, n)


def auto_cliff_offsets(h, cell, passes=4):
    """(dx, dy) cm per grid point: every cliff's rim and foot slid onto smooth lines (cliffline.js autoCliffs: 4 passes of the step around every rim
    point); replaced terrainedge.rim_offsets, which moved rim points at most a third of a grid step and pulled cliffs inwards"""
    h = np.asarray(h, np.float64); n = h.shape[0]; lim = 0.9 * cell
    offx, offy = np.zeros((n, n)), np.zeros((n, n))
    c = h[1:-1, 1:-1]
    rim = (h[1:-1, :-2] < c - lim) | (h[1:-1, 2:] < c - lim) | (h[:-2, 1:-1] < c - lim) | (h[2:, 1:-1] < c - lim) | (h[:-2, 2:] < c - lim) | (h[2:, :-2] < c - lim)
    pts = [(int(i) + 1, int(j) + 1) for i, j in np.argwhere(rim)]
    _smooth_fast(h, cell, offx, offy, pts, passes)                       # = passes x _cliff_step around every rim point, 4x faster
    sx, sy, hard = straight_steps(h, cell)                               # hard steps: their corners exactly on the step's line (replaces the creep above)
    near = hard.copy()                                                     # next to a straightened step only its own corners move (the creep moved
    near[1:] |= hard[:-1]; near[:-1] |= hard[1:]; near[:, 1:] |= near[:, :-1].copy(); near[:, :-1] |= near[:, 1:].copy()   # points the real cut does not join
    offx[near & ~hard] = 0.0; offy[near & ~hard] = 0.0                     # across the step: teeth, ground doctor 2026-10-29)
    offx[hard] = sx[hard]; offy[hard] = sy[hard]
    unfold_offsets(offx, offy, cell, h=h)
    return offx, offy


FOLD = 0.005              # fold guard: a triangle squeezed below 0.5 % of its area counts as folded (2 % also caught real wall faces: 12 cm teeth)
STEP_GROW, STEP_LONG, STEP_TOL, STEP_LTOL, STEP_FLAT = (4, 6, 9, 13, 18, 25), 9, 0.8, 0.72, 0.12
EDGES3 = ((0, 1), (1, 0), (1, -1))       # every triangle edge once


def straight_steps(h, cell, i0=0, i1=None, j0=0, j1=None):
    """automatic Straight wall on every hard step (user 2026-10-28: 'I want a global fix, that it automatically does it'): the middles of the
    triangle edges from a step's top to its foot lie on the step's line. For each corner the biggest patch (4..25 grid steps) whose middles stay
    within 0.72 of one line (a sampled straight edge: all within 0.71) gives that line - a long straight wall gets ONE line, no wobble; on a curve
    or near a corner a weighted local line (5 steps); where that is no line either (a corner) the point stays. Top corners go +0.02, foot corners
    -0.06 grid steps from it (like the brush). Test grids (tmp sim): straight steps 0.6 cm teeth (the creep left 14.6), round plateaus 8-9 (17),
    turned boxes 4 (16), even slopes untouched, 0 folded. cliffline.js straightSteps is the same. Returns (dx, dy, moved) for rows i0..i1 x j0..j1."""
    h = np.asarray(h, np.float64); n = h.shape[0]; lim = 0.9 * cell
    i1 = n - 1 if i1 is None else i1; j1 = n - 1 if j1 is None else j1
    lo = np.zeros((n, n)); hi = np.zeros((n, n))
    for a, b in TRI_NB:
        sh = np.full((n, n), np.nan); sh[max(0, -a):n - max(0, a), max(0, -b):n - max(0, b)] = h[max(0, a):n - max(0, -a), max(0, b):n - max(0, -b)]
        d = np.nan_to_num(sh - h); lo = np.minimum(lo, d); hi = np.maximum(hi, d)
    top = (-lo > lim) & (hi <= -lo * 0.5); foot = (hi > lim) & (-lo <= hi * 0.5) & ~top
    ox = np.zeros((n, n)); oy = np.zeros((n, n)); hard = np.zeros((n, n), bool); mids = []
    # the edges the mesh really has (each cell's cut, meshio.best_diagonal): the usual diagonal (i, j)-(i+1, j-1) only where that cell is not
    # cut the other way, the other one (i, j)-(i+1, j+1) only where it is (ground doctor 2026-10-29: assuming the usual cut moved points that
    # were not joined across the step - a flat triangle squeezed to nothing, the fold guard pulled the moves back, 157 teeth on a test step)
    alt = meshio.best_diagonal(h)
    has_ = {(1, -1): np.zeros((n, n), bool), (1, 1): np.zeros((n, n), bool)}
    has_[(1, -1)][:-1, 1:] = ~alt                                            # edge from (i, j) to (i+1, j-1): cell (i, j-1)
    has_[(1, 1)][:-1, :-1] = alt                                             # edge from (i, j) to (i+1, j+1): cell (i, j)
    for a, b in EDGES3 + ((1, 1),):
        ia, ib = max(0, -a), n - max(0, a); ja, jb = max(0, -b), n - max(0, b)
        P_ = (slice(ia, ib), slice(ja, jb)); Q_ = (slice(ia + a, ib + a), slice(ja + b, jb + b))
        m = ((top[P_] & foot[Q_]) | (foot[P_] & top[Q_])) & (np.abs(h[P_] - h[Q_]) > lim)
        if (a, b) in has_:
            m &= has_[(a, b)][P_]
        for i, j in zip(*np.where(m)):
            i += ia; j += ja; sg = -1.0 if top[i, j] else 1.0                # (foot -> top) along the edge
            mids.append((i + a / 2.0, j + b / 2.0, sg * a, sg * b)); hard[i, j] = True; hard[i + a, j + b] = True
    out = np.zeros((n, n), bool)
    if not mids:
        return ox, oy, out
    mids = np.array(mids); B = 8; buck = {}
    for k, (mi, mj, _, _) in enumerate(mids):
        buck.setdefault((int(mi) // B, int(mj) // B), []).append(k)
    Rmax = STEP_GROW[-1]
    for i, j in zip(*np.where(hard)):
        if not (i0 <= i <= i1 and j0 <= j <= j1) or i in (0, n - 1) or j in (0, n - 1):
            continue                                                         # (the map's outer edge stays where it is)
        ks = []
        for bi in range((i - Rmax) // B, (i + Rmax) // B + 1):
            for bj in range((j - Rmax) // B, (j + Rmax) // B + 1):
                ks += buck.get((bi, bj), [])
        M = mids[ks]; d2 = (M[:, 0] - i) ** 2 + (M[:, 1] - j) ** 2
        line = None; R_ok = 0
        for R in STEP_GROW:                                                  # grow the patch while it stays one straight line
            ok = d2 <= R * R
            if ok.sum() < 3:
                continue
            Mo = M[ok]; c = Mo[:, :2].mean(0); A = Mo[:, :2] - c
            ev, vec = np.linalg.eigh(A.T @ A); u = vec[:, 1]; nv = np.array([u[1], -u[0]])
            if ev[0] / max(ev[1], 1e-9) > STEP_FLAT or np.abs(A @ nv).max() > (STEP_LTOL if R >= STEP_LONG else STEP_TOL):
                break
            line = (c, nv, Mo[:, 2:], None); R_ok = R
        if R_ok < STEP_LONG:                                                 # a curve or near a corner: the weighted local line
            ok = d2 <= 25
            if ok.sum() < 3:
                continue
            Mo = M[ok]; W = np.exp(-d2[ok] / 8.0); c = (Mo[:, :2] * W[:, None]).sum(0) / W.sum(); A = (Mo[:, :2] - c) * np.sqrt(W)[:, None]
            ev, vec = np.linalg.eigh(A.T @ A)
            if ev[0] / max(ev[1], 1e-9) > STEP_FLAT:
                continue                                                     # a corner: no single line
            u = vec[:, 1]; line = (c, np.array([u[1], -u[0]]), Mo[:, 2:], W)
        c, nv, dirs, W = line
        if ((dirs @ nv) * (1.0 if W is None else W)).sum() < 0:
            nv = -nv                                                         # towards the top
        mv = (0.02 if top[i, j] else -0.06) - (np.array([i, j]) - c) @ nv
        if abs(mv) > 1.6:
            continue
        oy[i, j] = mv * nv[0] * cell; ox[i, j] = mv * nv[1] * cell; out[i, j] = True
    return ox, oy, out


def unfold_offsets(offx, offy, cell, fixed=None, rounds=12, h=None):
    """fold guard (cliffline.js unfoldCliffs): a triangle the moves turned over or squeezed to (almost) nothing shows as a shading / texture triangle
    (user 2026-10-28); the moves of its corners are halved until none is left (at most `rounds` times). fixed: points whose move stays (in place)"""
    n = offx.shape[0]
    for _ in range(rounds):
        f1, f2 = folded_triangles(offx, offy, cell, h)
        if not (f1.any() or f2.any()):
            return 0
        m = np.zeros((n, n), bool)                                        # all four corners of a cell with a folded triangle give way
        for f in (f1, f2):
            ii, jj = np.where(f); m[ii, jj] = True; m[ii + 1, jj] = True; m[ii, jj + 1] = True; m[ii + 1, jj + 1] = True
        if fixed is not None:
            m &= ~fixed
        if not m.any():
            break
        offx[m] *= 0.5; offy[m] *= 0.5
    f1, f2 = folded_triangles(offx, offy, cell, h)
    return int(f1.sum() + f2.sum())                                        # the folds left (only fixed points in them)


def folded_triangles(offx, offy, cell, h=None):
    """per cell: its triangle (a, c, b) / (b, c, d) turned over or squeezed below FOLD of its area by the moves (unmoved: -cell^2, the grid's winding)"""
    n = offx.shape[0]
    X = np.arange(n)[None, :] * cell + offx; Y = np.arange(n)[:, None] * cell + offy
    def ar(p, q, r):
        return (X[q] - X[p]) * (Y[r] - Y[p]) - (Y[q] - Y[p]) * (X[r] - X[p])
    A, B, C, D = np.s_[:-1, :-1], np.s_[:-1, 1:], np.s_[1:, :-1], np.s_[1:, 1:]
    f1, f2 = ar(A, C, B) >= -FOLD * cell * cell, ar(B, C, D) >= -FOLD * cell * cell
    if h is not None:                                                      # cells cut the other way (meshio.best_diagonal): (a, c, d), (a, d, b)
        alt = meshio.best_diagonal(h)
        f1 = np.where(alt, ar(A, C, D) >= -FOLD * cell * cell, f1); f2 = np.where(alt, ar(A, D, B) >= -FOLD * cell * cell, f2)
    return f1, f2


def shape_normals(verts, faces, ref):
    """vertex normals from the real shape, each triangle's normal turned to the side of the grid normals `ref` (the editor's shapeNormals): the grid
    winds the other way and triangles folded where cliff points were pulled together faced down; a point without a usable direction keeps ref"""
    v = verts.astype(np.float64); f = faces
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    r = ref[f[:, 0]].astype(np.float64) + ref[f[:, 1]] + ref[f[:, 2]]
    fn = np.where(((fn * r).sum(1) < 0)[:, None], -fn, fn)
    acc = np.zeros_like(v)
    for k in range(3):
        np.add.at(acc, f[:, k], fn)
    ln = np.linalg.norm(acc, axis=1, keepdims=True)
    ok = (ln > 1e-9) & np.isfinite(ln)
    return np.where(ok, acc / np.maximum(ln, 1e-12), ref).astype(np.float32)


def _level_cut(f, tv, wl, ez, point):
    """Level paint edge (user 2026-10-28: the paint border on cliffs came out as triangle teeth - the S85 rule slides it to a corner of each
    steep triangle, and on a cliff those corners alternate high / low): the triangle is cut along the brush's height instead. Above it the paint
    of the triangle's highest corner, below it the paint of its lowest corner. The cut point on an edge uses that edge's own height (the mean of
    its two corners'), so neighbouring triangles share it (no cracks). Returns [(layer, [3 vertex ids])]."""
    z = tv[:, 2].astype(np.float64)
    top, low = int(wl[int(np.argmax(z))]), int(wl[int(np.argmin(z))])
    fin = np.isfinite(ez)
    zt = float(np.mean(ez[fin]))
    zv = np.where(fin, ez, zt)                                     # a corner without a mark takes the triangle's height
    if top == low:
        return [(top, [int(f[0]), int(f[1]), int(f[2])])]
    up = z >= zv
    if up.all():
        return [(top, [int(f[0]), int(f[1]), int(f[2])])]
    if not up.any():
        return [(low, [int(f[0]), int(f[1]), int(f[2])])]
    above, below = [], []
    for k in range(3):
        a, b = k, (k + 1) % 3
        (above if up[a] else below).append(int(f[a]))
        if up[a] != up[b]:
            ze = (zv[a] + zv[b]) / 2.0                                  # the edge's own height: both triangles on this edge agree
            t = 0.5 if abs(z[b] - z[a]) < 1e-6 else min(max((ze - z[a]) / (z[b] - z[a]), 0.0), 1.0)
            p = point(int(f[a]), int(f[b]), float(t))
            above.append(p); below.append(p)
    out = []
    for L, poly in ((top, above), (low, below)):
        for k in range(1, len(poly) - 1):
            out.append((L, [poly[0], poly[k], poly[k + 1]]))
    return out


def wall_scores_global(h, holes, cell, origin, scores, rim, edgez, raw):
    """the wall paint scores (_wall_scores) of the WHOLE map at once (ground doctor 2026-10-29: each chunk found its own border lines from its
    own triangles, so two chunks cut a shared edge at different places - T-junctions, cracks on slopes): n*n x 8, by grid point"""
    n = h.shape[0]
    X = origin[0] + np.arange(n)[None, :] * cell + (rim[0] if rim is not None else 0.0)
    Y = origin[1] + np.arange(n)[:, None] * cell + (rim[1] if rim is not None else 0.0)
    verts = np.stack([np.broadcast_to(X, (n, n)), np.broadcast_to(Y, (n, n)), np.asarray(h, np.float64)], -1).reshape(-1, 3)
    idx = np.arange(n * n).reshape(n, n)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    alt = meshio.best_diagonal(h)
    keep = holes[:-1, :-1] == 0
    T1 = np.where(alt[..., None], np.stack([a, c, d], -1), np.stack([a, c, b], -1))[keep]
    T2 = np.where(alt[..., None], np.stack([a, d, b], -1), np.stack([b, c, d], -1))[keep]
    F = np.concatenate([T1, T2]).astype(np.int64)
    Sv = scores.reshape(n * n, -1)
    Ev = edgez.reshape(-1) if edgez is not None else None
    Wv = raw.reshape(n * n, -1) if raw is not None else None
    S2 = _wall_scores(verts, F, np.argmax(Sv, axis=1), Sv, Ev, AUTO_NZ, Wv)
    if edgez is not None:
        _level_edge_scores(S2, np.asarray(h, np.float64), raw if raw is not None else scores, edgez)
    return S2


def _level_edge_scores(S2, h, W, edgez):
    """the Level paint edge brush as paint scores (ground doctor 2026-10-29: its own cut of a triangle did not meet the score cut of the triangle
    next to it - holes on their shared edge): at a marked point the paint of the highest of it and its triangle neighbours wins above the mark's
    height, the paint of the lowest below it (both straight in height, so every edge is cut where the height passes the mark, the same from both
    sides); the other paints step back. terrainview.js does the same"""
    n = h.shape[0]; winr = np.argmax(W.reshape(n, n, -1), axis=2)
    for i, j in zip(*np.where(np.isfinite(edgez))):
        best_hi, best_lo = (h[i, j], winr[i, j]), (h[i, j], winr[i, j])
        for a, b in TRI_NB:
            ii, jj = i + a, j + b
            if 0 <= ii < n and 0 <= jj < n:
                if h[ii, jj] > best_hi[0]:
                    best_hi = (h[ii, jj], winr[ii, jj])
                if h[ii, jj] < best_lo[0]:
                    best_lo = (h[ii, jj], winr[ii, jj])
        top, low = int(best_hi[1]), int(best_lo[1])
        if top == low:
            continue
        v = i * n + j; z = h[i, j]; ez = edgez[i, j]
        row = np.minimum(S2[v], 0.0) - 1.0
        row[top] = _hs(z - ez); row[low] = _hs(ez - z)
        S2[v] = row


def build_chunks(h, holes, dom, cell, origin, chunk_cells, slope_deg, log, uv_cm=1000.0, cliff_uv=False, weights=None, scores=None, rim=None, uvfix=None, edgez=None, own=None, raw=None, S2g=None, blend=None, uvw=None):
    """returns [{name, visual:(Mesh, face_mats, layers), ground:Mesh|None, wall:Mesh|None, bounds}]
    weights (n x n x 8 paint weights): each triangle takes the layer with the most paint at its 3 corners (S81: diagonal, smoother borders and
    blended paint shows; without it both triangles of a cell take the cell's strongest layer - staircase borders along the 50 cm cells)"""
    chunks = meshio.terrain_chunks(h, cell, origin, chunk_cells, uv_cm=uv_cm, cliff_uv=cliff_uv, uvfix=uvfix, uvw=uvw)
    if S2g is None and scores is not None and blend is None:
        S2g = wall_scores_global(h, holes, cell, origin, scores, rim, edgez, raw)
    cz = math.cos(math.radians(slope_deg))
    out = []
    for m in chunks:
        ci, cj = [int(x) for x in m.name.split('_')[1:3]]
        rows = cols = int(round(math.sqrt(len(m.verts))))
        nc = (rows - 1) * (cols - 1)
        i0, j0 = ci * chunk_cells, cj * chunk_cells
        if rim is not None:                               # S85: round cliff edges - the rim points slide sideways (visual, collision and borders alike)
            vv = np.arange(len(m.verts)); gi_, gj_ = i0 + vv // cols, j0 + vv % cols
            m.verts[:, 0] += rim[0][gi_, gj_].astype(np.float32); m.verts[:, 1] += rim[1][gi_, gj_].astype(np.float32)
            moved = (rim[0] != 0) | (rim[1] != 0)         # moved points (automatic cliff lines and the brushes) and their neighbours: shading from
            if moved.any():                               # the real shape (the grid's height-step normals kept the staircase stripes, user 2026-10-28)
                from scipy import ndimage
                near = ndimage.binary_dilation(moved, iterations=1)[gi_, gj_]
                if near.any():
                    old = m.normals.copy(); new = shape_normals(m.verts, m.faces, old)      # each triangle turned to the ground's side (folded ones went black)
                    m.normals = np.where(near[:, None], new, old).astype(np.float32)
        ii, jj = np.meshgrid(np.arange(rows - 1), np.arange(cols - 1), indexing='ij')
        gi = np.minimum(i0 + ii.ravel(), h.shape[0] - 1)
        gj = np.minimum(j0 + jj.ravel(), h.shape[1] - 1)
        cell_hole = holes[gi, gj] > 0
        cell_layer = dom[gi, gj]
        keep = np.concatenate([~cell_hole, ~cell_hole])
        layer_of_face = np.concatenate([cell_layer, cell_layer])
        if weights is not None:                           # faces: first (a, c, b) of every cell, then (b, c, d) - or (a, c, d), (a, d, b) where the cell is cut the other way (meshio.best_diagonal)
            g1, h1 = np.minimum(gi + 1, h.shape[0] - 1), np.minimum(gj + 1, h.shape[1] - 1)
            wa, wb, wc, wd = weights[gi, gj], weights[gi, h1], weights[g1, gj], weights[g1, h1]
            alt = (np.abs(h[gi, gj] - h[g1, h1]) + meshio.DIAG_EPS < np.abs(h[gi, h1] - h[g1, gj]))[:, None]
            layer_of_face = np.concatenate([np.argmax(np.where(alt, wa + wc + wd, wa + wc + wb), axis=1), np.argmax(np.where(alt, wa + wd + wb, wb + wc + wd), axis=1)]).astype(np.int32)
        if not keep.any():
            continue
        fidx = np.nonzero(keep)[0]
        if blend is not None:                             # Nintendo's way (groundblend): pair materials mixed by vertex alpha, nothing cut
            vis, face_mats, layers = _nintendo_visual(m, fidx, i0, j0, cols, blend, h.shape[0])
            vis = meshio.crease_split(vis)                    # hard edges lit as hard edges (the grid ids travel with the corners)
        elif scores is not None:                          # S82: smooth, slightly random layer borders cut through the triangles
            vis, face_mats, layers = _blended_visual(m, fidx, i0, j0, cols, scores, m.name, edgez=edgez, raw=raw, S2g=S2g)
            vis = meshio.crease_split(vis)                    # hard edges: the top lit as a top, the wall as a wall (ground doctor 2026-10-29)
        else:
            layers = sorted(set(layer_of_face[fidx].tolist()))
            vis = _sub_mesh(m, fidx, m.name)
            face_mats = np.array([layers.index(l) for l in layer_of_face[fidx]], np.int32)
        # collision: split by triangle normal
        tri = m.verts[m.faces[fidx]]
        nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        nz = -nrm[:, 2] / np.maximum(np.linalg.norm(nrm, axis=1), 1e-9)      # our winding is clockwise seen from above in Unreal's left-handed space
        gmask = nz >= cz
        ground = _sub_mesh(m, fidx[gmask], m.name + '_G') if gmask.any() else None
        wall = _sub_mesh(m, fidx[~gmask], m.name + '_W') if (~gmask).any() else None
        out.append({'name': m.name, 'visual': (vis, face_mats, layers), 'ground': ground, 'wall': wall})
    log('  %d terrain chunks (%d triangles)' % (len(out), sum(c['visual'][0].triangle_count() for c in out)))
    return out


def _game_mesh(pkg):
    """a game static mesh (LOD 0, Unreal units) as a Mesh, from the editor's model cache"""
    import struct
    from . import gamemeshes
    b = gamemeshes.mesh_binary(pkg)
    nv, nf = struct.unpack('<II', b[:8])
    v = np.frombuffer(b, '<f4', nv * 3, 8).reshape(-1, 3)
    f = np.frombuffer(b, '<u4', nf * 3, 8 + nv * 32).reshape(-1, 3)
    return meshio.Mesh(v.copy(), f.astype(np.int32), name=pkg.split('/')[-1])               # already wound like our terrain (tops split as ground)


def load_asset_mesh(project, mesh_id):
    d = P.read_file(project, 'assets/%s.mesh' % mesh_id)
    nv, nf = np.frombuffer(d[:8], '<u4')
    o = 8
    v = np.frombuffer(d, '<f4', nv * 3, o).reshape(-1, 3); o += nv * 12
    nrm = np.frombuffer(d, '<f4', nv * 3, o).reshape(-1, 3); o += nv * 12
    uv = np.frombuffer(d, '<f4', nv * 2, o).reshape(-1, 2); o += nv * 8
    f = np.frombuffer(d, '<u4', nf * 3, o).reshape(-1, 3)
    return meshio.Mesh(v.copy(), f.astype(np.int32), nrm.copy(), uv.copy())


def rot_matrix(pitch, yaw, roll):
    """Unreal's rotation (degrees) as a matrix whose columns are the turned X / Y / Z axes (FRotationMatrix); pitch = roll = 0: a plain yaw turn"""
    p, y, r = (math.radians(v) for v in (pitch, yaw, roll))
    sp, cp, sy, cy, sr, cr = math.sin(p), math.cos(p), math.sin(y), math.cos(y), math.sin(r), math.cos(r)
    X = [cp * cy, cp * sy, sp]
    Y = [sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp]
    Z = [-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp]
    return np.array([X, Y, Z], np.float32).T


def bake_entity_mesh(mesh, ent):
    """Apply scale, yaw and position of an entity (Unreal space, centimetres) to the mesh vertices and normals."""
    sc = np.array(ent.get('scale') or [1, 1, 1], np.float32)
    R = rot_matrix(float((ent.get('tilt') or [0, 0])[0]), float(ent.get('yaw') or 0.0), float((ent.get('tilt') or [0, 0])[1]))
    v = (mesh.verts * sc) @ R.T + np.array(ent['pos'], np.float32)
    n = (mesh.normals / np.where(sc == 0, 1, sc)) @ R.T if mesh.normals is not None else None
    if n is not None:
        n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    m = meshio.Mesh(v, mesh.faces.copy(), n, mesh.uvs, name=mesh.name)
    if np.prod(sc) < 0:
        m.faces = m.faces[:, ::-1].copy()
    return m


def mesh_units(proj):
    """the own models to build: [(entity, None)] for a normal model; [(first piece, [pieces])] for the pieces of a split model (S101) with the same
    model, material, collision, surface and hidden setting - they are joined again so a split castle builds like the unsplit one"""
    units, groups = [], {}
    for e in proj.get('entities', []):
        if e.get('kind') != 'mesh' or not e.get('meshId'):
            continue
        pr = e.get('props') or {}
        if pr.get('splitFrom'):
            key = (pr['splitFrom'], pr.get('material') or '', pr.get('collision', 'complex'), bool(pr.get('hidden')), pr.get('terrainTag') or '')
            groups.setdefault(key, []).append(e)
        else:
            units.append((e, None))
    units += [(es[0], es) for es in groups.values()]
    return units


def join_meshes(parts, name='joined'):
    """one mesh from several (already in world space)"""
    vs, fs, ns, us, off = [], [], [], [], 0
    for m in parts:
        if m.normals is None:
            m.compute_normals()
        vs.append(m.verts); fs.append(m.faces + off); ns.append(m.normals)
        us.append(m.uvs if m.uvs is not None else np.zeros((len(m.verts), 2), np.float32)); off += len(m.verts)
    return meshio.Mesh(np.concatenate(vs), np.concatenate(fs), np.concatenate(ns), np.concatenate(us), name=name)


def camera_guard_mesh(h, holes, cell, origin, lift=50.0, blur_cm=120.0, step_cm=150.0, name='CameraGuard'):
    """S95 (user 2026-10-23: "make it so the main camera can never clip inside terrain ... it doesnt move into walls but gently slides against it"):
    the game keeps its camera out of the ground only with separate invisible camera shells (COL_stg_Area001_Camera02_Air ...: CP_Obstruct, only
    CH_Camera blocks; its own ground lets the camera through). For your ground: one smooth shell over it - the ground blurred (no edges or corners
    to catch on), never lower than the real ground, lifted, sampled coarsely. Faces like the ground collision. Returns a Mesh or None."""
    from scipy import ndimage
    n = h.shape[0]
    hb = ndimage.gaussian_filter(h.astype(np.float64), sigma=max(blur_cm / cell, 0.5), mode='nearest')
    top = np.maximum(hb, ndimage.maximum_filter(h, size=3, mode='nearest')) + lift     # above the real ground everywhere (also between grid points)
    k = max(1, int(round(step_cm / cell)))
    idx = np.unique(np.r_[np.arange(0, n, k), n - 1])
    if k > 1:                                          # the coarse grid keeps the highest point of the cells it stands for: still above the ground
        top = ndimage.maximum_filter(top, size=k + 1, mode='nearest')
    g = top[np.ix_(idx, idx)]
    hole = holes[np.ix_(idx, idx)] > 0 if holes is not None else np.zeros(g.shape, bool)
    m = len(idx)
    jj, ii = np.meshgrid(idx, idx)
    verts = np.c_[origin[0] + jj.ravel() * cell, origin[1] + ii.ravel() * cell, g.ravel()].astype(np.float32)
    faces = []
    for i in range(m - 1):
        for j in range(m - 1):
            if hole[i, j] and hole[i + 1, j + 1]:
                continue
            a, b, c, d = i * m + j, i * m + j + 1, (i + 1) * m + j, (i + 1) * m + j + 1
            faces += [[a, c, b], [b, c, d]]
    if not faces:
        return None
    F = np.array(faces, np.int32)
    t = verts[F]
    if np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])[:, 2].mean() > 0:   # the same way round as the ground collision (build_chunks)
        F = F[:, [0, 2, 1]]
    mesh = meshio.Mesh(verts, F, name=name)
    mesh.compute_normals()
    return mesh


def split_ground_wall(mesh, slope_deg, name):
    """Ground / wall triangle split (Unreal space, triangles wound clockwise seen from above like the terrain chunks)."""
    cz = math.cos(math.radians(slope_deg))
    tri = mesh.verts[mesh.faces]
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    nz = -nrm[:, 2] / np.maximum(np.linalg.norm(nrm, axis=1), 1e-9)
    g = np.nonzero(nz >= cz)[0]; w = np.nonzero(nz < cz)[0]
    return (_sub_mesh(mesh, g, name + '_G') if len(g) else None), (_sub_mesh(mesh, w, name + '_W') if len(w) else None)


# ---------------------------------------------------------------- light bake (user 2026-10-27: "For the custom level no light gets baked but it
# does look nice in the nintendo levels" + "only bake it once for the changes"). Static ground with generated lightmap UVs, a stationary sun,
# Lightmass after the level is built (cookbridge.bake_lighting), the level + its _BuiltData cached by a hash of everything that goes into it.
BAKE_VERSION = 3          # 2: game props static + volumetric only (fps); 3: Nintendo's bake light (static, straight down, bounce x5)


def slot_has_env_rig(slot):
    """the slot's persistent level holds Nintendo's lighting rig (BP_EnvController: a live sun, a bake-only straight-down sun, sky light, fog,
    post process). Our own sun / sky / fog on top of it lit the map twice: white and washed out (user 2026-10-28 screenshot)"""
    try:
        from p4kit.uasset import Package
        base = slot.rstrip('/').split('/')[-1]
        pers = Package.load(config.LEGACY / ('Carrot4/Content/Carrot4/Maps/%s/%s_P.umap' % (slot, base)))
        return any('EnvController' in str(e['class']) for e in pers.exports)
    except Exception:
        return False


def bake_settings(proj, opts):
    st = proj.get('settings') or {}
    on = st.get('bakeLighting') is True and not opts.get('noBake')       # off unless ticked (user 2026-10-28: 'let the editor be unbaked, that is more easy to see stuff')
    return {'on': on, 'quality': st.get('bakeQuality', 'Medium'), 'density': float(st.get('bakeDensity', 8.0))}


def lightmap_res(mesh, density):
    """lightmap size of a mesh: about `density` texels per metre of surface, a power of two between 64 and 1024"""
    tri = np.asarray(mesh.verts, np.float64)[np.asarray(mesh.faces)]
    area = float(np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1).sum()) / 2.0 / 1.0e4
    want = math.sqrt(max(area, 1.0)) * density
    return int(min(1024, max(64, 2 ** math.ceil(math.log2(want)))))


def _bake_key(level, meshes, bk):
    h_ = hashlib.sha1(json.dumps([BAKE_VERSION, bk['quality'], bk['density'], level], sort_keys=True).encode())
    for m in meshes:
        if m.get('fbx') and Path(m['fbx']).exists():
            h_.update(m['name'].encode()); h_.update(Path(m['fbx']).read_bytes())
    return h_.hexdigest()


def bake_level(level, meshes, sub_dir, base_sub, mod, bk, log):
    """Lightmass for the GameArea level, or the cached result when nothing that goes into it changed. Returns the BuiltData rel path (for
    collect) or None when the bake failed / was skipped."""
    ga = cookbridge.PROJECT_DIR / 'Content' / sub_dir / (base_sub + '_GameArea.umap')
    built = ga.with_name(ga.stem + '_BuiltData.uasset')
    key = _bake_key(level, meshes, bk)
    cache = config.CACHE / 'lightbake' / mod
    if (cache / 'key.txt').exists() and (cache / 'key.txt').read_text().strip() == key and (cache / ga.name).exists() and (cache / built.name).exists():
        shutil.copy2(cache / ga.name, ga); shutil.copy2(cache / built.name, built)
        log('  light bake: nothing changed since the last bake, the baked light is reused (%s)' % key[:10])
        return '%s/%s_GameArea_BuiltData' % (sub_dir, base_sub)
    log('  light bake: Lightmass, quality %s, about %g texels per metre (the first bake compiles shaders and takes longer)' % (bk['quality'], bk['density']))
    cookbridge.bake_lighting('/Game/%s/%s_GameArea' % (sub_dir, base_sub), ga, log, quality=bk['quality'], tag='bake_' + mod)
    cache.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ga, cache / ga.name); shutil.copy2(built, cache / built.name)
    (cache / 'key.txt').write_text(key)
    log('  light bake: done, %.1f MB of light data (cached for the next build)' % (built.stat().st_size / 1048576))
    return '%s/%s_GameArea_BuiltData' % (sub_dir, base_sub)


def slot_names(slot: str):
    base = slot.rstrip('/').split('/')[-1]
    return base, 'Carrot4/Maps/%s/Sublevels' % slot


def bake_navigation(proj, slot, mod, actors, work, out_root, opts, slope, log):
    """the game's maps use STATIC navigation (baked into the persistent level): bake the new map's navigation so objects / Pikmin / the Captain use the new floor"""
    if opts.get('bakeNav') is False:
        log('  navigation bake is OFF (option bakeNav=false): the ORIGINAL map\'s walkable surface stays in the level, pods / exits / the Captain follow the original heights')
        return {'skipped': True}
    if not ('Madori/Cave' in slot or 'Main/Area' in slot or 'Madori/Ddb' in slot):      # 2026-11-22: battle arenas too (same 3 agents)
        return {'skipped': True}
    try:
        from . import navbake
        from p4kit.uasset import Package
        base = slot.rstrip('/').split('/')[-1]
        pers = Package.load(config.LEGACY / ('Carrot4/Content/Carrot4/Maps/%s/%s_P.umap' % (slot, base))).parse_exports()
        agents = navbake.agents_of(pers)
        if not agents:
            log('  note: the map has no RecastNavMesh actors, navigation not baked')
            return {'skipped': True}
        nav_actors = [dict(a) for a in actors if a.get('role') == 'collision']
        game_cols = sorted({a['mesh'] for a in actors if a.get('role') == 'game_col'})
        if game_cols:
            specs, names = navbake.nav_standins(game_cols, mod, out_root / 'fbx', log)
            if specs:
                r = cookbridge.run_script('import_meshes.py', {'meshes': specs, 'stub_meshes': []}, work, log, 'navimport_' + mod)
                if r['errors']:
                    log('    nav stand-ins: ' + r['errors'][0].splitlines()[0])
            for a in actors:
                if a.get('role') == 'game_col' and a['mesh'] in names:
                    nav_actors.append(dict(a, mesh=names[a['mesh']]))
        T = proj['terrain']
        half = (T['n'] - 1) * T['cell'] / 2.0
        cx, cy = T['origin'][0] + half, T['origin'][1] + half
        zmin, zmax = T.get('zmin', -2000.0), T.get('zmax', 6000.0)
        ext = max(half, 500.0) * 1.1
        bounds = {'min': [cx - ext, cy - ext, zmin], 'max': [cx + ext, cy + ext, zmax]}
        # cave tiles can lie anywhere (the Cave builder's plane has no edge, 2026-11-17): the bounds grow to hold every placed module + 20 m
        modpos = [e['pos'] for e in proj.get('entities', []) if e.get('kind') == 'module' and e.get('pos') and not (e.get('props') or {}).get('parking')]          # (the Colossal live test's hidden parking floor needs no paths)
        modpos += [t['pos'] for t in (((proj.get('settings') or {}).get('runtimeTiles') or []) + ((proj.get('settings') or {}).get('liveTiles') or []))]          # tiles the game spawns while it runs (Colossal Caverns proof): their floor must lie inside the bounds
        if modpos:
            mx, my = [p[0] for p in modpos], [p[1] for p in modpos]
            bounds['min'][0] = min(bounds['min'][0], min(mx) - 2000); bounds['max'][0] = max(bounds['max'][0], max(mx) + 2000)
            bounds['min'][1] = min(bounds['min'][1], min(my) - 2000); bounds['max'][1] = max(bounds['max'][1], max(my) + 2000)
        for a in agents:
            a['slope'] = slope
        log('  baking navigation for %s (%d collision actors)' % (', '.join('%s r%.0f' % (a['name'], a['radius']) for a in agents), len(nav_actors)))
        mods = navbake.nonav_modifiers(proj.get('name'), proj)                 # the No navmesh paint: no floor baked there
        tails = navbake.bake(mod, nav_actors, bounds, agents, slope, work, log, cell=float(opts.get('navCell', 5.0)), modifiers=mods)
        d = out_root / 'nav'
        d.mkdir(parents=True, exist_ok=True)
        for k, v in tails.items():
            (d / (k + '.bin')).write_bytes(v)
        return {'agents': {k: len(v) for k, v in tails.items()}}
    except Exception as ex:
        log('  WARNING: navigation bake failed (%s). The level keeps the ORIGINAL map\'s baked navigation: pods, exits, the Captain and Pikmin paths follow the original layout.' % str(ex)[:300])
        return {'error': str(ex)}


def terrain_mesh(name, proj, log=lambda m: None, chunk_cells=128, data=None):
    """the ground exactly as the build makes it (shared by geometry.build and the ground doctor, so the doctor measures what the game gets):
    heights, paint scores, every sideways move (automatic cliff lines + the brushes + the fold guard), the brush data and the chunk meshes.
    data (the ground doctor's trials): {'h', 'splat' (n x n x 8), 'offx', 'offy', 'uvfix', 'edgez', 'terrainUV'} used instead of the project's files.
    Returns a dict of all of them."""
    data = data or {}
    n = proj['terrain']['n']; cell = proj['terrain']['cell']; origin = tuple(proj['terrain']['origin'])
    h, holes, dom = load_arrays(name, proj)
    if 'h' in data:
        h = np.asarray(data['h'], np.float32)
    if 'splat' in data:
        dom = np.argmax(data['splat'], axis=2).astype(np.int32)
    slope = float(proj.get('settings', {}).get('agentParams', {}).get('max_slope_deg', config.AGENTS['pikmin']['max_slope_deg']))
    log('  terrain %d x %d, cell %g cm, chunks of %d cells, ground/wall split at %g deg' % (n, n, cell, chunk_cells, slope))
    tset = (proj.get('settings') or {}).get('terrainUV') or {}              # texture size on the ground (cm per repeat) + cliff-friendly mapping
    if 'terrainUV' in data:
        tset = data['terrainUV']
    from . import terrainedge
    eb, er = terrainedge.settings(proj)
    raw_w = data['splat'].astype(np.float32) if 'splat' in data else load_weights(name, proj)
    sc = terrainedge.scores(raw_w, cell, origin, eb, er)
    log('  ground layer borders: smooth, blurred %.1f m, randomness %d %%' % (eb, round(er * 100)))
    rs = terrainedge.rim_strength(proj)
    rim = auto_cliff_offsets(h, cell)                                      # every cliff's rim and foot on smooth lines, always (user 2026-10-28: 'never zigzag';
                                                                           # the old rim-rounding switch (terrainEdge.rim) had turned it off on the Allotment)
    own = None                                                             # the cliff line brushes (terrain/offset.f32: sideways moves in cm, x then y)
    if 'offx' in data or P.file_path(name, 'terrain/offset.f32').exists():
        try:
            a = np.concatenate([np.ravel(data['offx']), np.ravel(data['offy'])]).astype(np.float32) if 'offx' in data else np.frombuffer(P.read_file(name, 'terrain/offset.f32'), np.float32)
            if len(a) >= 2 * n * n:
                ox, oy = a[:n * n].reshape(n, n).astype(np.float64), a[n * n:2 * n * n].reshape(n, n).astype(np.float64)
                own = (ox != 0) | (oy != 0)
                if own.any():
                    bx, by = rim if rim is not None else (np.zeros((n, n)), np.zeros((n, n)))
                    rim = (np.where(own, ox, bx), np.where(own, oy, by))     # their move replaces the automatic rim rounding there
                    left = unfold_offsets(rim[0], rim[1], cell, fixed=own, h=h)  # next to them the automatic moves give way where a triangle would fold
                    log('  cliff lines straightened / smoothed: %d points moved sideways (cliff line brushes)%s' % (int(own.sum()), ', %d folded triangles left between brush moves' % left if left else ''))
                else:
                    own = None
        except Exception:
            own = None
    if rim is not None:
        log('  cliffs smoothed automatically (no zigzag): %d rim and foot points moved (up to %.0f cm)' % (int((np.hypot(*rim) > 1).sum()), float(np.hypot(*rim).max())))
    try:                                                                   # the 'Fix stretched texture' brush (terrain/uvfix.u8)
        uvfix = data['uvfix'] if 'uvfix' in data else (P.load_u8(name, 'terrain/uvfix.u8', n) if P.file_path(name, 'terrain/uvfix.u8').exists() else None)
    except Exception:
        uvfix = None
    if uvfix is not None and uvfix.any():
        log('  stretched texture fixed on %.0f m2 (Fix stretched texture brush)' % ((uvfix > 0).sum() * (cell / 100.0) ** 2))
    edgez = None                                                           # the Level paint edge brush (terrain/edgez.f32, NaN = none)
    if 'edgez' in data or P.file_path(name, 'terrain/edgez.f32').exists():
        try:
            edgez = np.asarray(data['edgez'], np.float64) if 'edgez' in data else np.frombuffer(P.read_file(name, 'terrain/edgez.f32'), np.float32)[:n * n].reshape(n, n).astype(np.float64)
            if not np.isfinite(edgez).any():
                edgez = None
            else:
                log('  paint edges levelled on %.0f m2 (Level paint edge brush)' % (np.isfinite(edgez).sum() * (cell / 100.0) ** 2))
        except Exception:
            edgez = None
    from . import groundblend
    gb = groundblend.settings(proj) if 'groundBlend' not in data else data['groundBlend']
    blend = None
    if gb['on']:                                                           # Nintendo's way: pair materials mixed by vertex alpha (groundblend)
        tl_ = [terrain_layer(x, proj) for x in layer_materials(proj)]
        Wb_ = groundblend.blend_weights(raw_w, cell, gb['width'])
        blend = {'W': Wb_, 'shown': groundblend.shown_weights(Wb_, np.asarray(h, np.float64), holes), 'slots': groundblend.layer_slots(tl_), 'tl': tl_, 'width': gb['width']}
        log('  ground paint: Nintendo blend - two-texture materials mixed by vertex alpha over %.1f m, nothing cut (%d of %d paints can mix)'
            % (gb['width'], sum(1 for x in blend['slots'] if x), len(blend['slots'])))
        S2g = None
    else:
        S2g = wall_scores_global(h, holes, cell, origin, sc, rim, edgez, raw_w)   # the paint scores every triangle is cut by (also for the ground doctor)
    from . import terrainuv
    uvw = None
    if terrainuv.mode(tset) == 'seamless':                                 # the texture laid without seams (user 2026-10-30): one pair of coordinates per point
        uvw = terrainuv.unwrap(h, cell, origin, rim[0] if rim is not None else None, rim[1] if rim is not None else None)
        log('  ground texture: seamless on slopes (every slope unrolled to its real size, no top / side switch lines)%s' % ('; the Fix stretched texture paint is not needed and left out' if uvfix is not None and uvfix.any() else ''))
    chunks = build_chunks(h, holes, dom, cell, origin, chunk_cells, slope, log, uv_cm=float(tset.get('cm', 1000.0)), cliff_uv=bool(tset.get('cliff')), scores=sc, rim=rim, uvfix=uvfix, edgez=edgez, own=own, raw=raw_w, S2g=S2g, blend=blend, uvw=uvw)
    return {'blend': blend, 'S2g': S2g, 'n': n, 'cell': cell, 'origin': origin, 'h': h, 'holes': holes, 'dom': dom, 'chunk_cells': chunk_cells, 'slope': slope, 'tset': tset, 'terrainedge': terrainedge, 'eb': eb, 'er': er, 'raw_w': raw_w, 'sc': sc, 'rs': rs, 'rim': rim, 'own': own, 'uvfix': uvfix, 'edgez': edgez, 'chunks': chunks, 'uvw': uvw}


def build(log, name, proj, opts, stage, out_root):
    slot = proj['slot'].get('map')
    if opts.get('skipGeometry'):
        log('  geometry skipped (option)')
        if textures.used_custom(proj):                       # custom materials of an added enemy / object still have to be built and packed: the mesh asset points at them
            mod = _safe(opts.get('modName') or name)
            work = out_root / 'ue'
            cookbridge.clean_custom(mod)
            textures.pre_cook(name, proj, mod, work, log)
            cookbridge.cook([str(cookbridge.PROJECT_DIR / 'Content/Carrot4/Maps/Custom' / mod)], log, 'cook_' + mod)
            textures.post_cook(name, proj, mod, stage, work, log)
        return {'skipped': True}
    if not slot:
        raise ValueError('no game map chosen to replace (Build tab)')
    mod = _safe(opts.get('modName') or name)
    # a game level whose ground was made moldable (groundconvert.py, user 2026-12-06): the own ground goes into an EXTRA sublevel next to Nintendo's
    # (scenery, plants, objects stay); no sublevel is emptied, the map's own light rig lights it, no light bake
    conv = bool(proj.get('groundOwn')) and bool((proj.get('slot') or {}).get('edit'))
    if conv:
        opts = dict(opts, noBake=True)
    cooked = cookbridge.status()
    if not cooked['cmd']:
        raise RuntimeError('this map has its own ground: building it needs Unreal Engine 4.26 (not found; install it or set its folder in Help > Setup)')
    if not cooked['project'] and not config.ensure_ue_project():           # a shared copy: the editor's Unreal project is made on first use (2026-11-10)
        raise RuntimeError('could not make the editor\'s Unreal project in %s' % config.UE_PROJECT.parent)
    n = proj['terrain']['n']; cell = proj['terrain']['cell']; origin = tuple(proj['terrain']['origin'])
    TM = terrain_mesh(name, proj, log, int(opts.get('chunk', 128)))
    try:                                                                   # the ground doctor's counts of exactly this ground (backend/grounddoctor.py)
        from . import grounddoctor as _GD
        _rep = _GD.examine(TM, _GD.KINDS)
        log('  ground doctor: ' + ', '.join('%s %d' % (_GD.LABEL[k], _rep['summary'][k]['units']) for k in _GD.KINDS) + ' (editor: Check tab > Ground doctor)')
    except Exception as _e:
        log('  ground doctor: not measured (%s)' % _e)
    n, cell, origin, h, holes, dom, chunk_cells, slope, tset, terrainedge, eb, er, raw_w, sc, rs, rim, own, uvfix, edgez, chunks = TM['n'], TM['cell'], TM['origin'], TM['h'], TM['holes'], TM['dom'], TM['chunk_cells'], TM['slope'], TM['tset'], TM['terrainedge'], TM['eb'], TM['er'], TM['raw_w'], TM['sc'], TM['rs'], TM['rim'], TM['own'], TM['uvfix'], TM['edgez'], TM['chunks']
    lrefs = layer_materials(proj)
    tl = [terrain_layer(x, proj) for x in lrefs]                          # S77: materials the game does not draw on our ground -> their Soft twin
    from . import groundmat
    for x, y in sorted({(x, y) for x, (y, _) in zip(lrefs, tl) if x and y != x}):
        same = (groundmat.ground_texture(x) or '').split('/')[-1] == (MT_main(x) or '').split('/')[-1]
        log('  ground layer material %s is not drawn on own ground in the game: built with %s (%s)' % (x.split('.')[-1], y.split('.')[-1], 'same texture' if same else 'closest look'))
    lm = [textures.resolve(proj, mod, y) for y, _ in tl]
    fbx_dir = out_root / 'fbx'
    fbx_dir.mkdir(parents=True, exist_ok=True)
    dest = '/Game/Carrot4/Maps/Custom/' + mod
    meshes, actors, expect = [], [], []
    bk = bake_settings(proj, opts)
    if bk['on'] and not cookbridge.can_bake():
        log('  light bake skipped: it needs Xcode with the Metal toolchain in /Applications')
        bk['on'] = False
    blend = TM.get('blend'); gb_copies = {}
    for c in chunks:
        vis, fm, layers = c['visual']
        f = fbx_dir / (c['name'] + '.fbx')
        if blend is not None:                                              # Nintendo's way: one material per paint pair, the mix in the vertex alpha
            from . import groundblend
            mats_c, pslots = [], []
            for sc in layers:
                if sc['kind'] == 'single':
                    mats_c.append(lm[sc['paint']]); pslots.append(None)
                else:
                    pkg, sa, sb, copy = groundblend.pair_material(mod, sc['la'], sc['lb'], blend['slots'])
                    if copy:
                        gb_copies[copy['name']] = copy
                    mats_c.append(pkg); pslots.append((sa, sb))
            slots = ['S%d' % k for k in range(len(layers))]
            vis, fm, col, uv2 = ground_vertex_data_blend(vis, fm, layers, blend['shown'], tl, pslots)     # what every point shows, the same around it
            layer_mats = mats_c
        else:
            slots = ['L%d' % l for l in layers]
            vis, fm, col, uv2 = ground_vertex_data(vis, fm, [tl[l] for l in layers], proj)
            layer_mats = [lm[l] for l in layers]
        if tset.get('box', True) is not False and TM.get('uvw') is None:      # (old mapping) steep faces: the texture from the side, not stretched (user 2026-10-28)
            vis, col, uv2 = box_uv_steep(vis, col, uv2, float(tset.get('cm', 1000.0)))
        meshio.write_fbx_ascii(vis, f, slots, fm, colors=col, uv2=uv2, uv3=meshio.box_uv(vis) if bk['on'] else None)
        meshes.append({'name': mod + '_' + c['name'], 'fbx': str(f), 'dest': dest, 'materials': layer_mats, 'collision': 'none', 'nav': False, 'lods': int(opts.get('lods', 3)),
                       'lightmap': {'res': lightmap_res(vis, bk['density'])} if bk['on'] else None})
        actors.append({'label': c['name'], 'mesh': dest + '/' + mod + '_' + c['name'], 'role': 'visual', 'movable': not bk['on']})
        for kind, key in (('ground', 'ground'), ('wall', 'wall')):
            cm = c[key]
            if cm is None:
                continue
            f2 = fbx_dir / (cm.name + '.fbx')
            meshio.write_fbx_ascii(cm, f2)
            meshes.append({'name': mod + '_' + cm.name, 'fbx': str(f2), 'dest': dest, 'materials': [], 'collision': 'complex', 'nav': True})
            actors.append({'label': cm.name, 'mesh': dest + '/' + mod + '_' + cm.name, 'role': 'collision', 'kind': kind})
    # S95: a smooth invisible shell over your ground that only the camera bumps into (like the game's camera shells): it slides over it instead of
    # going into the ground; Build tab 'Keep the camera out of the ground' (settings.cameraGuard). OFF by default since 2026-10-23 18:xx: both Ryujinx runs
    # on the first build with it crashed within a minute (null + 0x22C in game code) - the game places its shells as blueprint actors, not plain meshes
    if (proj.get('settings') or {}).get('cameraGuard', False):
        cg = camera_guard_mesh(h, holes, cell, origin)
        if cg is not None:
            fcg = fbx_dir / 'CameraGuard.fbx'
            meshio.write_fbx_ascii(cg, fcg)
            meshes.append({'name': mod + '_CameraGuard', 'fbx': str(fcg), 'dest': dest, 'materials': [], 'collision': 'complex', 'nav': False})
            actors.append({'label': 'CameraGuard', 'mesh': dest + '/' + mod + '_CameraGuard', 'role': 'camera', 'kind': 'camera'})
            log('  camera kept out of the ground: a smooth shell of %d triangles over it (blocks only the camera)' % len(cg.faces))
    # imported meshes used as props / room pieces / tunnels: visual + collision, textures
    n_props = 0
    for e, members in mesh_units(proj):
        try:
            if members:                                    # S101: the pieces of a split model, joined again (one Unreal mesh, like before the split)
                baked = join_meshes([bake_entity_mesh(load_asset_mesh(name, m['meshId']), m) for m in members])
                nm = 'Prop_%s' % _safe(members[0]['props']['splitFrom'] + '_' + e['id'])
            else:
                baked = bake_entity_mesh(load_asset_mesh(name, e['meshId']), e)
                nm = 'Prop_%s' % _safe(e['id'])
        except Exception as ex:
            log('  skipped mesh "%s": %s' % (e.get('name'), ex)); continue
        baked.name = nm
        if baked.normals is None:
            baked.compute_normals()
        pr = e.get('props') or {}
        p3src = any(((m_.get('props') or {}).get(k) for k in ('p3map', 'p3decor', 'p3coll', 'p3')) for m_ in (members or [e]))   # Pikmin 3 pieces (p3content)
        mat = textures.resolve(proj, mod, pr.get('material')) or (lm[0] if lm and lm[0] else None)
        f = fbx_dir / (nm + '.fbx')
        vm, _, col, uv2 = ground_vertex_data(baked, np.zeros(len(baked.faces), np.int32), [pr.get('material') or (tl[0] if tl else None)], proj)
        meshio.write_fbx_ascii(vm, f, ['P0'], colors=col, uv2=uv2, uv3=meshio.box_uv(vm) if bk['on'] else None)   # the same colours as the ground (S76): its default material is the first layer's
        if not pr.get('hidden'):                                       # hidden: collision only (an invisible wall / the solid core of a game prop)
            meshes.append({'name': mod + '_' + nm, 'fbx': str(f), 'dest': dest, 'materials': [mat] if mat else [], 'collision': 'none', 'nav': False, 'lods': 0,
                           'lightmap': {'res': lightmap_res(vm, bk['density'])} if bk['on'] else None, 'noAdjacency': p3src})
            actors.append({'label': nm, 'mesh': dest + '/' + mod + '_' + nm, 'role': 'visual', 'movable': not bk['on']})
        if pr.get('collision', 'complex') != 'none':
            gm, wm = split_ground_wall(baked, slope, nm)
            for kind, cm in (('ground', gm), ('wall', wm)):
                if cm is None:
                    continue
                f2 = fbx_dir / (cm.name + '.fbx')
                meshio.write_fbx_ascii(cm, f2)
                meshes.append({'name': mod + '_' + cm.name, 'fbx': str(f2), 'dest': dest, 'materials': [], 'collision': 'complex', 'nav': True, 'noAdjacency': p3src})
                actors.append({'label': cm.name, 'mesh': dest + '/' + mod + '_' + cm.name, 'role': 'collision', 'kind': kind})
                if kind == 'wall' and (proj.get('settings') or {}).get('cameraGuard', False):      # S95: the camera slides along your own walls too
                    cam = meshio.Mesh(cm.verts, cm.faces, name=cm.name + '_Cam'); cam.compute_normals()
                    f3 = fbx_dir / (cam.name + '.fbx')
                    meshio.write_fbx_ascii(cam, f3)
                    meshes.append({'name': mod + '_' + cam.name, 'fbx': str(f3), 'dest': dest, 'materials': [], 'collision': 'complex', 'nav': False})
                    actors.append({'label': cam.name, 'mesh': dest + '/' + mod + '_' + cam.name, 'role': 'camera', 'kind': 'camera'})
        n_props += 1
    # drone blockers: unit cube collision mesh with the game's CP_DroneWall settings, scaled per volume
    drone_vols = [v for v in proj.get('volumes', []) if v.get('type') == 'drone']
    if drone_vols:
        cube_v = np.array([[x, y, z] for x in (-50, 50) for y in (-50, 50) for z in (0, 100)], np.float32)
        cube_f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.int32)
        cube = meshio.Mesh(cube_v, cube_f, name='DroneBox'); cube.compute_normals()
        fc = fbx_dir / 'DroneBox.fbx'
        meshio.write_fbx_ascii(cube, fc)
        meshes.append({'name': mod + '_DroneBox', 'fbx': str(fc), 'dest': dest, 'materials': [], 'collision': 'complex', 'nav': False})
        for i, v in enumerate(drone_vols):
            sx, sy, sz = [max(float(q), 1.0) / 100.0 for q in v['size']]
            actors.append({'label': 'DroneWall_%d' % i, 'mesh': dest + '/' + mod + '_DroneBox', 'role': 'drone', 'kind': 'drone', 'loc': [v['center'][0], v['center'][1], v['center'][2]],
                           'rot': [0.0, 0.0, float(v.get('yaw', 0))], 'scale': [sx, sy, sz]})
        log('  %d drone blockers (CP_DroneWall)' % len(drone_vols))
    # game meshes placed by reference (their own collision and materials come from the game asset)
    stub_meshes = []
    shape_props = []
    for e in proj['entities']:
        if e.get('kind') == 'module':
            # a cave module becomes its mesh components (visual SM + game collision COL), placed by reference with the module's transform
            yaw = math.radians(float(e.get('yaw', 0))); c, s = math.cos(yaw), math.sin(yaw)
            sc = e.get('scale') or [1, 1, 1]
            for pt in e.get('parts', []):
                Mp = np.array(pt['m']).reshape(4, 4)
                loc = Mp[:3, 3] * np.array(sc)
                world = [e['pos'][0] + loc[0] * c - loc[1] * s, e['pos'][1] + loc[0] * s + loc[1] * c, e['pos'][2] + loc[2]]
                pyaw = math.degrees(math.atan2(Mp[1, 0], Mp[0, 0])) + float(e.get('yaw', 0))
                if pt['mesh'] not in stub_meshes:
                    stub_meshes.append(pt['mesh'])
                actors.append({'label': 'Mod_%s_%d' % (_safe(e['id']), len(actors)), 'mesh': pt['mesh'], 'role': 'game' if pt['kind'] == 'visual' else 'game_col',
                               'movable': not (bk['on'] and pt['kind'] == 'visual'), 'volumetric': bk['on'] and pt['kind'] == 'visual',
                               'loc': [float(v) for v in world], 'rot': [0.0, 0.0, pyaw], 'scale': [float(v) for v in sc]})
            continue
        if e.get('kind') != 'prop' or not e.get('meshPkg'):
            continue
        pkg = e['meshPkg']
        if pkg not in stub_meshes:
            stub_meshes.append(pkg)
        sc = e.get('scale') or [1, 1, 1]
        tl = e.get('tilt') or [0.0, 0.0]                                 # [pitch, roll] like game objects (S83: props were built upright - a tipped-over pail stood up)
        tr = {'loc': [float(v) for v in e['pos']], 'rot': [float(tl[1]), float(tl[0]), float(e.get('yaw', 0))], 'scale': [float(v) for v in sc]}   # unreal.Rotator(roll, pitch, yaw)
        actors.append(dict(tr, label='Prop_' + _safe(e['id']), mesh=pkg, role='game', movable=not bk['on'], volumetric=bk['on']))     # static under the baked light (build_level)
        pc = propcollision.plan(pkg, (e.get('props') or {}).get('collision', 'game'))      # S78: COL_ / COL_ _G / _W, else its own shape when solid
        for k, (cpkg, _) in enumerate(pc.get('cols') or []):
            if cpkg not in stub_meshes:
                stub_meshes.append(cpkg)
            actors.append(dict(tr, label='PropCol_%s_%d' % (_safe(e['id']), k), mesh=cpkg, role='game_col'))
        if pc['how'] == 'shape':
            try:
                shape_props.append(bake_entity_mesh(_game_mesh(pkg), e))
            except Exception as ex:
                log('  no collision shape for %s: %s' % (pkg.split('/')[-1], str(ex)[:120]))
    if shape_props:                                                     # one ground + one wall collision mesh for all shapes (game terrain settings)
        allm = meshio.Mesh(np.concatenate([m.verts for m in shape_props]),
                           np.concatenate([m.faces + off for m, off in zip(shape_props, np.cumsum([0] + [len(m.verts) for m in shape_props[:-1]]))]), name='PropShapes')
        allm.compute_normals()
        gm, wm = split_ground_wall(allm, slope, 'PropShapes')
        for kind, cm in (('ground', gm), ('wall', wm)):
            if cm is None:
                continue
            f2 = fbx_dir / (cm.name + '.fbx')
            meshio.write_fbx_ascii(cm, f2)
            meshes.append({'name': mod + '_' + cm.name, 'fbx': str(f2), 'dest': dest, 'materials': [], 'collision': 'complex', 'nav': True})
            actors.append({'label': cm.name, 'mesh': dest + '/' + mod + '_' + cm.name, 'role': 'collision', 'kind': kind})
        log('  %d scenery models without game collision get their own shape as collision (rocks, coral ...; plants stay walk-through)' % len(shape_props))
    if stub_meshes:
        log('  %d game meshes placed by reference (%d different)' % (sum(1 for a in actors if a.get('mesh') in stub_meshes), len(stub_meshes)))
    if n_props:
        log('  %d imported meshes exported as props' % n_props)
    log('  %d meshes to import (%d visual, %d collision)' % (len(meshes), sum(1 for m in meshes if m['collision'] == 'none'), sum(1 for m in meshes if m['collision'] != 'none')))

    cookbridge.clean_custom(mod)
    work = out_root / 'ue'
    textures.pre_cook(name, proj, mod, work, log)
    log('  Unreal: importing meshes')
    res = cookbridge.run_script('import_meshes.py', {'meshes': meshes, 'stub_meshes': stub_meshes}, work, log, 'import_' + mod,
                                timeout=max(240, 2 * (len(meshes) + len(stub_meshes))))     # hundreds of own models take longer than the hang guard (bathroom: 384)
    if len(res['imported']) != len(meshes):
        raise RuntimeError('Unreal imported %d of %d meshes: %s' % (len(res['imported']), len(meshes), '; '.join(e.splitlines()[0] for e in res['errors'][:3])))

    nav_extra = []
    if conv:                                                             # Nintendo's other collision (rocks, walls, houses ...) for the Pikmin floor bake only
        from . import groundconvert
        nav_extra = groundconvert.nav_scenery(proj, slot, mod, fbx_dir, work, log)
    nav_result = bake_navigation(proj, slot, mod, actors + nav_extra, work, out_root, opts, slope, log)

    base_sub, sub_dir = slot_names(slot)
    levels = []
    gl = proj.get('lighting', {})
    sc = lambda hexs: [int(hexs[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    night = gl.get('time') == 'night'       # time of day = lighting preset: dim bluish moonlight, low sky light, denser dark fog
    sun_col = sc(gl.get('sunColor', '#fff2d6'))
    fog_col = sc(gl.get('fogColor', '#c8d8e8'))
    if night:
        sun_col = [sun_col[0] * 0.45, sun_col[1] * 0.55, min(1.0, sun_col[2] * 0.9 + 0.25)]
        fog_col = [c * 0.25 for c in fog_col]
    rig = slot_has_env_rig(slot)
    if rig:
        log('  lighting: the game\'s own light rig of this map (sun, sky, fog, colours) lights it; no extra sun / sky / fog of ours' + (' - the bake uses its straight-down bake light' if bk['on'] else ''))
    own_level = '%s_OwnGround' % base_sub if conv else '%s_GameArea' % base_sub
    if conv:
        rig = True
        log('  the ground goes into an extra sublevel %s next to Nintendo\'s; the map\'s own light rig lights it' % own_level)
    levels.append({'level': '/Game/%s/%s' % (sub_dir, own_level), 'actors': actors,
                   'lights': {'sunYaw': gl.get('sunYaw', 40), 'sunPitch': gl.get('sunPitch', -45), 'sunColor': sun_col,
                              'sunIntensity': gl.get('sunIntensity', 3.0) * (0.12 if night else 1.0), 'skyIntensity': (0.5 + gl.get('ambient', 0.35)) * (0.25 if night else 1.0),
                              'fogDensity': gl.get('fogDensity', 0) * (1.5 if night else 1.0), 'fogColor': fog_col, 'sunStationary': bk['on'],
                              'nintendoRig': rig, 'bakeSun': rig and bk['on']}})
    existing = {p.name.replace('.umap.json', '') for p in (config.MAPS_ROOT / slot / 'Sublevels').glob('*.umap.json')}
    blank = [] if conv else [b for b in opts.get('blank', BLANK_DEFAULT) if '%s_%s' % (base_sub, b) in existing]
    for b in blank:
        levels.append({'level': '/Game/%s/%s_%s' % (sub_dir, base_sub, b), 'actors': []})
    log('  Unreal: building %d levels (%s + %d emptied sublevels)' % (len(levels), own_level, len(blank)))
    res2 = cookbridge.run_script('build_level.py', {'levels': levels}, work, log, 'level_' + mod)
    if len(res2['levels']) != len(levels):
        raise RuntimeError('Unreal built %d of %d levels' % (len(res2['levels']), len(levels)))
    built_rel = None
    if bk['on']:
        try:
            built_rel = bake_level(levels[0], meshes, sub_dir, base_sub, mod, bk, log)
        except Exception as ex:
            log('  WARNING: light bake failed (%s): the level is built again without baked light, like before' % str(ex)[:300])
            plain = dict(levels[0], actors=[dict(a, movable=True) if a['role'] == 'visual' else a for a in levels[0]['actors']],
                         lights=dict(levels[0]['lights'], sunStationary=False))
            stale = cookbridge.PROJECT_DIR / 'Content' / sub_dir / (base_sub + '_GameArea_BuiltData.uasset')
            if stale.exists():
                stale.unlink()
            cookbridge.run_script('build_level.py', {'levels': [plain]}, work, log, 'level_' + mod)

    log('  Unreal: cooking for the Switch format')
    cookdirs = [str(cookbridge.PROJECT_DIR / 'Content/Carrot4/Maps/Custom' / mod), str(cookbridge.PROJECT_DIR / 'Content' / sub_dir)]
    cookbridge.cook(cookdirs, log, 'cook_' + mod, maps=[l['level'] for l in levels])

    # collision settings of the game's pieces, then collect everything into the stage
    rels = []
    for m in meshes:
        rel = 'Carrot4/Maps/Custom/%s/%s' % (mod, m['name'])
        rels.append(rel)
    n_coll = 0
    for a in actors:
        if a['role'] not in ('collision', 'drone', 'camera'):
            continue
        nm = a['mesh'].split('/')[-1]
        src = cookbridge.COOKED / ('Carrot4/Maps/Custom/%s/%s.uasset' % (mod, nm))
        if not src.exists():
            raise RuntimeError('cooked collision mesh missing: ' + str(src))
        tmp = out_root / 'cooked_tmp' / (nm + '.uasset')
        collision.apply(src, a['kind'], tmp)
        # the .uexp written by p4kit sits next to tmp; copy both over the cooked ones in the stage
        dst = stage / 'Carrot4/Content/Carrot4/Maps/Custom' / mod / (nm + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tmp, dst); shutil.copy2(tmp.with_suffix('.uexp'), dst.with_suffix('.uexp'))
        n_coll += 1
    log('  collision settings of the game applied to %d meshes' % n_coll)
    vis_rels = [r for r, m in zip(rels, meshes) if m['collision'] == 'none']
    cookbridge.collect(vis_rels, stage, log)
    lv = ['%s/%s' % (sub_dir, own_level)] + ['%s/%s_%s' % (sub_dir, base_sub, b) for b in blank] + ([built_rel] if built_rel else [])
    cookbridge.collect(lv, stage, log)
    # the cursor aims from a ground point the game only updates on collision with a terrain tag (terraintags.py): tag every walkable piece
    kinds = {a['label']: (a['kind'] if a['role'] == 'collision' else terraintags.kind_of_mesh(a['mesh']))
             for a in actors if a['role'] in ('collision', 'game_col')}
    ga = stage / 'Carrot4/Content' / sub_dir / (own_level + '.umap')
    n_tag = terraintags.tag_level(ga, kinds, log) if kinds and ga.exists() else 0
    log('  terrain tags (cursor fix): %d of %d collision pieces are tagged StaticCollisionComponents' % (n_tag, len(kinds)))
    textures.post_cook(name, proj, mod, stage, work, log)
    if gb_copies:
        from . import groundblend
        groundblend.post_cook(proj, mod, stage, work, log, gb_copies)
    return {'implemented': True, 'chunks': len(chunks), 'meshes': len(meshes), 'levels': len(levels), 'collisionMeshes': n_coll,
            'triangles': sum(c['visual'][0].triangle_count() for c in chunks), 'blanked': blank, 'terrainTags': n_tag, 'lightBaked': bool(built_rel),
            'level': '/Game/%s/%s' % (sub_dir, own_level), 'converted': conv}
