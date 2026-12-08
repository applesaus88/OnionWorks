"""Reader / patcher for the static navigation data stored after a RecastNavMesh actor's properties (UE 4.26 layout,
ARecastNavMesh::Serialize -> FPImplRecastNavMesh::Serialize / SerializeRecastMeshTile, see Engine/Source/Runtime/NavigationSystem).

Used for nav links (waypoints): the game's maps are baked (bStrictlyStatic), so a link only exists if it is an off-mesh connection
inside a baked tile. Our Unreal project has no Carrot4 area classes, so links are baked with the default area and afterwards their
off-mesh polygons get the area id of the wanted class (NavArea_Fly for Winged Pikmin, NavArea_Happy for Oatchi ...), read from the
replaced map's own RecastNavMesh SupportedAreas table (the ids differ per map)."""
import math, struct

OFFMESH_TYPE = 0x40           # DT_POLYTYPE_OFFMESH_CONNECTION << 6


def _u2r(p):
    """Unreal (x, y, z) -> Recast (-x, z, -y)"""
    return (-p[0], p[2], -p[1])


def _r2u(p):
    return (-p[0], -p[2], p[1])


def parse(tail: bytes):
    """-> {version, tiles:[{x, y, polys_off, polyCount, offmesh:[{a, b, rad, poly, flags, side, userId, off}] }], end}
    every position is an offset into tail, so values can be patched in place"""
    ver, size, ntiles = struct.unpack_from('<IIi', tail, 0)
    p = 12 + 12 + 8 + 8                       # orig[3], tileWidth, tileHeight, maxTiles, maxPolys
    tiles = []
    for _ in range(ntiles):
        ref, dsize = struct.unpack_from('<Qi', tail, p); p += 12
        if ref == 0xFFFFFFFFFFFFFFFF or dsize == 0:
            continue
        counts = struct.unpack_from('<10i', tail, p); p += 40
        vc, pc, mlc, dmc, dvc, dtc, bvc, omc, osc, clc = counts
        hdr = struct.unpack_from('<15i', tail, p); p += 60
        x, y = hdr[2], hdr[3]
        p += 12 + 12 + 12 + 4 + 4 + 12          # walkable h/r/climb, bmin, bmax, bvQuant, cluster count, 3 segment ints
        verts_off = p
        p += 12 * vc
        polys_off = p
        p += 32 * pc
        p += 10 * dmc + 12 * dvc + 4 * dtc + 16 * bvc
        off = []
        for i in range(omc):
            v = struct.unpack_from('<6ffHBBI', tail, p)
            off.append({'a': _r2u(v[0:3]), 'b': _r2u(v[3:6]), 'rad': v[6], 'poly': v[7], 'flags': v[8], 'side': v[9], 'userId': v[10], 'off': p})
            p += 36
        if ver >= 11:
            p += 4 * omc
        p += 60 * osc + 12 * clc + 2 * dmc
        cs = struct.unpack_from('<i', tail, p)[0]; p += 4
        p += max(cs, 0)
        tiles.append({'x': x, 'y': y, 'polys_off': polys_off, 'polyCount': pc, 'offmesh': off, 'verts_off': verts_off, 'vertCount': vc})
    return {'version': ver, 'size': size, 'tiles': tiles, 'end': p, 'ok': p == len(tail)}


def floor(tail: bytes):
    """the walkable floor of the baked navmesh: [(area id, [x0, y0, z0, x1, ... ] triangles in Unreal space)] per area
    (dtPoly = firstLink u32, verts u16[6], neis u16[6], flags u16, vertCount u8, areaAndtype u8; off-mesh link polygons left out)"""
    nav = parse(tail)
    by = {}
    for t in nav['tiles']:
        vs = [_r2u(struct.unpack_from('<3f', tail, t['verts_off'] + 12 * i)) for i in range(t['vertCount'])]
        for i in range(t['polyCount']):
            q = t['polys_off'] + 32 * i
            idx = struct.unpack_from('<6H', tail, q + 4)
            n, at = tail[q + 30], tail[q + 31]
            if at & 0xC0 == OFFMESH_TYPE or n < 3:
                continue
            out = by.setdefault(at & 0x3F, [])
            for k in range(1, n - 1):
                for j in (idx[0], idx[k], idx[k + 1]):
                    out.extend(round(c, 1) for c in vs[j])
    return by


def poly_area(tail, tile, poly):
    b = tail[tile['polys_off'] + 32 * poly + 31]
    return b & 0x3F, b & 0xC0


def links(tail: bytes):
    """every baked off-mesh connection: [{a, b, area, bidir}] in Unreal coordinates"""
    info = parse(tail)
    out = []
    for t in info['tiles']:
        for c in t['offmesh']:
            area, _ = poly_area(tail, t, c['poly'])
            out.append({'a': c['a'], 'b': c['b'], 'area': area, 'bidir': bool(c['flags'] & 0x80)})
    return out


def patch_areas(tail: bytes, wanted, tol=40.0):
    """wanted: [{'a': (x,y,z), 'b': (x,y,z), 'area': id}] in Unreal cm. Sets the area of every off-mesh polygon whose end points match
    (within tol cm; snapping moves them a little). Returns (new bytes, number patched, number of wanted links not found)."""
    info = parse(tail)
    if not info['ok']:
        raise ValueError('navigation data not understood (parsed %d of %d bytes)' % (info['end'], len(tail)))
    b = bytearray(tail)
    found = set()
    n = 0
    d = lambda p, q: sum((p[i] - q[i]) ** 2 for i in range(3)) ** 0.5
    for t in info['tiles']:
        for c in t['offmesh']:
            for k, w in enumerate(wanted):
                if (d(c['a'], w['a']) < tol and d(c['b'], w['b']) < tol) or (d(c['a'], w['b']) < tol and d(c['b'], w['a']) < tol):
                    i = t['polys_off'] + 32 * c['poly'] + 31
                    b[i] = (b[i] & 0xC0) | (int(w['area']) & 0x3F)
                    found.add(k); n += 1
                    break
    return bytes(b), n, len(wanted) - len(found)


# polygon flags of an off-mesh link per area class (identical in all 129 vanilla maps, 18,229 links measured)
AREA_FLAGS = {'NavArea_Default': 32769, 'NavArea_DefaultLowCost': 32769, 'NavArea_Fly': 32833, 'NavArea_Happy': 33793, 'NavArea_HappyNoJump': 33025,
              'NavArea_Work': 32777, 'NavArea_WorkPikminOnly': 34817, 'NavArea_AvatarAndWorkPikmin': 40961, 'NavArea_Branch': 32801,
              'NavArea_Off': 32771, 'NavArea_Water': 32773}
# editor link kinds -> game area class
KINDS = {
    'walk': ('NavArea_Default', 'Pikmin path (walk / jump down)'),
    'fly': ('NavArea_Fly', 'Winged Pikmin flight path'),
    'oatchi': ('NavArea_Happy', 'Oatchi jump'),
    'oatchi_walk': ('NavArea_HappyNoJump', 'Oatchi path (no jump)'),
    'carry': ('NavArea_Work', 'Carry path (Pikmin carrying things)'),
    'captain': ('NavArea_AvatarAndWorkPikmin', 'Captain + working Pikmin'),
    'pikmin_work': ('NavArea_WorkPikminOnly', 'Working Pikmin only'),
    'branch': ('NavArea_Branch', 'Climbing stick'),
    'cheap': ('NavArea_DefaultLowCost', 'Preferred shortcut'),
    'off': ('NavArea_Off', 'Closed (off)'),
}
KINDS['jump'] = KINDS['walk']


def kind_area(kind):
    return KINDS.get(kind or 'walk', KINDS['walk'])[0]


def _classify(pt, bmin, bmax):
    code = (1 if pt[0] >= bmax[0] else 0) | (2 if pt[2] >= bmax[2] else 0) | (4 if pt[0] < bmin[0] else 0) | (8 if pt[2] < bmin[2] else 0)
    return {1: 0, 3: 1, 2: 2, 6: 3, 4: 4, 12: 5, 8: 6, 9: 7}.get(code, 0xFF)


def add_links(tail: bytes, new_links, area_ids):
    """Insert off-mesh connections (nav links) into a baked navmesh.
    new_links: [{'a': (x,y,z), 'b': (x,y,z), 'kind': 'fly', 'bidir': False, 'rad': 30, 'snapHeight': 50}] (Unreal cm)
    area_ids: {area class name: id} of THIS navmesh (its SupportedAreas). A link is stored in every tile layer that holds its start point,
    exactly like the engine's builder; links whose start lies outside every tile are reported. Returns (bytes, report)."""
    info = parse(tail)
    if not info['ok']:
        raise ValueError('navigation data not understood')
    head = bytearray(tail[:40])
    out = [head]
    ver = struct.unpack_from('<I', tail, 0)[0]
    p = 40
    placed = [0] * len(new_links)
    while p < len(tail):
        t0 = p
        ref, dsize = struct.unpack_from('<Qi', tail, p); p += 12
        if ref == 0xFFFFFFFFFFFFFFFF or dsize == 0:
            out.append(tail[t0:p]); continue
        counts = list(struct.unpack_from('<10i', tail, p)); p += 40
        hdr = list(struct.unpack_from('<15i', tail, p)); p += 60
        rest = tail[p:p + 56]
        fl = struct.unpack_from('<3f3f3ff4i', tail, p); p += 56
        bmin, bmax = fl[3:6], fl[6:9]
        vc, pc, mlc, dmc, dvc, dtc, bvc, omc, osc, clc = counts
        verts = tail[p:p + 12 * vc]; p += 12 * vc
        polys = tail[p:p + 32 * pc]; p += 32 * pc
        mid_len = 10 * dmc + 12 * dvc + 4 * dtc + 16 * bvc
        mid = tail[p:p + mid_len]; p += mid_len
        cons = tail[p:p + 36 * omc]; p += 36 * omc
        heights = tail[p:p + 4 * omc] if ver >= 11 else b''; p += len(heights)
        after_len = 60 * osc + 12 * clc + 2 * dmc
        after = tail[p:p + after_len]; p += after_len
        cs = struct.unpack_from('<i', tail, p)[0]
        comp = tail[p:p + 4 + max(cs, 0)]; p += 4 + max(cs, 0)
        add_v, add_p, add_c, add_h = bytearray(), bytearray(), bytearray(), bytearray()
        for k, lk in enumerate(new_links):
            ra, rb = _u2r(lk['a']), _u2r(lk['b'])
            sh = float(lk.get('snapHeight', 50.0))
            if _classify(ra, bmin, bmax) != 0xFF or ra[1] - sh > bmax[1] or ra[1] + sh < bmin[1]:
                continue
            cls = lk.get('area') or kind_area(lk.get('kind'))
            if cls not in area_ids:
                continue                                   # reported as missing
            area = area_ids[cls]
            side = _classify(rb, bmin, bmax)
            vbase = vc + len(add_v) // 12
            add_v += struct.pack('<6f', *ra, *rb)
            add_p += struct.pack('<I6H6HHBB', 0xFFFFFFFF, vbase, vbase + 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
                                 AREA_FLAGS.get(cls, 32769), 2, OFFMESH_TYPE | (area & 0x3F))
            poly = pc + len(add_p) // 32 - 1
            flags = 0x40 | (0x80 if lk.get('bidir') else 0)
            add_c += struct.pack('<6ffHBBI', *ra, *rb, float(lk.get('rad', 30.0)), poly, flags, 0x80 if side == 0xFF else side, 0)
            add_h += struct.pack('<f', sh)
            placed[k] += 1
        n = len(add_c) // 36
        if not n:
            out.append(tail[t0:p]); continue
        if omc == 0:
            hdr[14] = pc                                   # offMeshBase: the first link polygon follows the ground polygons
        counts[0] += 2 * n; counts[1] += n; counts[2] += 4 * n; counts[7] += n
        hdr[6] += n; hdr[7] += 2 * n; hdr[8] += 4 * n; hdr[13] += n
        dsize += n * (24 + 32 + 16 * 4 + 40)
        fl2 = list(struct.unpack_from('<3f3f3ff4i', rest, 0)); fl2[12] += n; fl2[13] += 2 * n      # where segment links would start (= the counts, as in the game's data)
        rest = struct.pack('<3f3f3ff4i', *fl2)
        seg = bytearray(struct.pack('<Qi', ref, dsize)) + struct.pack('<10i', *counts) + struct.pack('<15i', *hdr) + rest
        seg += verts + add_v + polys + add_p + mid + cons + add_c + heights + (add_h if ver >= 11 else b'') + after + comp
        out.append(bytes(seg))
    b = bytearray(b''.join(out))
    struct.pack_into('<I', b, 4, len(b) - 4)
    rep = {'placed': sum(1 for x in placed if x), 'copies': sum(placed), 'missing': [i for i, x in enumerate(placed) if not x]}
    chk = parse(bytes(b))
    if not chk['ok']:
        raise ValueError('internal error: patched navigation data does not parse')
    return bytes(b), rep


def remove_links_near(tail: bytes, points, tol=60.0):
    """mark vanilla links whose start or end is within tol cm of one of points as closed (area NavArea_Off is not used: the polygon flags
    are cleared so no agent can use it). Returns (bytes, count)."""
    info = parse(tail)
    b = bytearray(tail)
    n = 0
    for t in info['tiles']:
        for c in t['offmesh']:
            for q in points:
                if min(sum((c['a'][i] - q[i]) ** 2 for i in range(3)), sum((c['b'][i] - q[i]) ** 2 for i in range(3))) ** 0.5 < tol:
                    off = t['polys_off'] + 32 * c['poly'] + 28
                    struct.pack_into('<H', b, off, 0x8000)    # no walkable flag left
                    n += 1
                    break
    return bytes(b), n


def area_table(slot):
    """{navmesh export name: {area class: id}} of a map, from the decoded game JSON"""
    import json
    from . import config
    base = slot.rstrip('/').split('/')[-1]
    d = json.load(open(config.MAPS_ROOT / slot / (base + '_P.umap.json')))
    out = {}
    for e in d['exports']:
        if 'RecastNavMesh' in e['class']:
            out[e['name']] = {a['AreaClassName']: a['AreaID'] for a in (e.get('properties') or {}).get('SupportedAreas', [])}
    return out


def remove_links(tail: bytes, pairs, tol=45.0):
    """switch off baked links whose two ends match one of pairs [(a, b)] (either direction): their polygons lose every walk flag"""
    info = parse(tail)
    b = bytearray(tail)
    n = 0
    d = lambda p, q: sum((p[i] - q[i]) ** 2 for i in range(3)) ** 0.5
    for t in info['tiles']:
        for c in t['offmesh']:
            if any((d(c['a'], a) < tol and d(c['b'], bb) < tol) or (d(c['a'], bb) < tol and d(c['b'], a) < tol) for a, bb in pairs):
                struct.pack_into('<H', b, t['polys_off'] + 32 * c['poly'] + 28, 0x8000)
                n += 1
    return bytes(b), n


def _a4(x):
    return (x + 3) & ~3


def tile_data_size(counts):
    """the Detour allocation size of a tile (UE 4.26: header 116, dtPolyDetail 12, dtLink 16, off-mesh connection 40, cluster 20 in memory);
    reproduces the stored size of every tile of the game's maps"""
    vc, pc, mlc, dmc, dvc, dtc, bvc, omc, osc, clc = counts
    return (116 + _a4(12 * vc) + _a4(32 * pc) + _a4(16 * mlc) + _a4(12 * dmc) + _a4(12 * dvc) + _a4(4 * dtc) + _a4(16 * bvc) + _a4(40 * omc)
            + _a4(60 * osc) + _a4(20 * clc) + _a4(2 * dmc))


def _clip(poly, lo, hi):
    """Sutherland-Hodgman: a convex polygon [(x, y, z)] (Recast) clipped to x in [lo[0], hi[0]], z in [lo[1], hi[1]]; y follows the edges"""
    def cut(pts, ax, val, keep_ge):
        out = []
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            ina, inb = (a[ax] >= val) == keep_ge or a[ax] == val, (b[ax] >= val) == keep_ge or b[ax] == val
            if ina:
                out.append(a)
            if ina != inb and a[ax] != b[ax]:
                t = (val - a[ax]) / (b[ax] - a[ax])
                p = [a[k] + (b[k] - a[k]) * t for k in range(3)]
                p[ax] = val
                out.append(tuple(p))
        return out
    pts = list(poly)
    for ax, val, ge in ((0, lo[0], True), (0, hi[0], False), (2, lo[1], True), (2, hi[1], False)):
        if not pts:
            break
        pts = cut(pts, ax, val, ge)
    return pts


def add_floor(tail: bytes, quads, area_ids, flags=3):
    """Bake new walkable floor into a baked navmesh (user 2026-10-22: "can't you bake it as a normal nav part and disable it until the bridge
    is made" - every game bridge has such a floor along its deck, area NavArea_ObstacleOff, opened by the bridge when it is built).
    quads: [{'pts': 4 Unreal corners (a flat convex quad), 'area': area class}]. Each quad is cut into the tiles it covers (one height layer
    per tile: the one nearest in height), as triangles joined to each other inside a tile and across tile borders (portal edges, like
    Recast's own), with detail triangles, search-tree leaves (appended after the tile's tree), a cluster and a larger link pool.
    Returns (bytes, report)."""
    info = parse(tail)
    if not info['ok']:
        raise ValueError('navigation data not understood')
    ver = struct.unpack_from('<I', tail, 0)[0]
    # pass 1: tile bounds per (x, y, layer)
    heads, p = [], 40
    while p < len(tail):
        ref, dsize = struct.unpack_from('<Qi', tail, p); p += 12
        if ref == 0xFFFFFFFFFFFFFFFF or dsize == 0:
            heads.append(None); continue
        counts = struct.unpack_from('<10i', tail, p); p += 40
        hdr = struct.unpack_from('<15i', tail, p); p += 60
        fl = struct.unpack_from('<3f3f3ff4i', tail, p); p += 56
        vc, pc, mlc, dmc, dvc, dtc, bvc, omc, osc, clc = counts
        p += 12 * vc + 32 * pc + 10 * dmc + 12 * dvc + 4 * dtc + 16 * bvc + 36 * omc + (4 * omc if ver >= 11 else 0) + 60 * osc + 12 * clc + 2 * dmc
        cs = struct.unpack_from('<i', tail, p)[0]; p += 4 + max(cs, 0)
        heads.append({'x': hdr[2], 'y': hdr[3], 'layer': hdr[4], 'bmin': fl[3:6], 'bmax': fl[6:9], 'osc': osc})
    rq = []
    for q in quads:
        pts = [_u2r(v) for v in q['pts']]
        cls = q.get('area') or 'NavArea_Default'
        if cls not in area_ids:
            continue
        rq.append({'pts': pts, 'area': area_ids[cls]})
    # which layer of each (x, y) takes the floor of each quad: the one whose height range is nearest
    pick = {}
    for qi, q in enumerate(rq):
        ys = [v[1] for v in q['pts']]
        by = {}
        for ti, hd in enumerate(heads):
            if not hd or hd['osc']:
                continue
            c = _clip(q['pts'], (hd['bmin'][0], hd['bmin'][2]), (hd['bmax'][0], hd['bmax'][2]))
            if len(c) < 3:
                continue
            my = sum(v[1] for v in c) / len(c)
            d = 0.0 if hd['bmin'][1] - 50 <= my <= hd['bmax'][1] + 300 else min(abs(my - hd['bmin'][1]), abs(my - hd['bmax'][1]))
            k = (hd['x'], hd['y'])
            if k not in by or d < by[k][0]:
                by[k] = (d, ti)
        for d, ti in by.values():
            pick.setdefault(ti, []).append(qi)
    # pass 2: patch
    out = [bytearray(tail[:40])]
    p, ti, added, tiles = 40, -1, 0, 0
    while p < len(tail):
        ti += 1
        t0 = p
        ref, dsize = struct.unpack_from('<Qi', tail, p); p += 12
        if ref == 0xFFFFFFFFFFFFFFFF or dsize == 0:
            out.append(tail[t0:p]); continue
        counts = list(struct.unpack_from('<10i', tail, p)); p += 40
        hdr = list(struct.unpack_from('<15i', tail, p)); p += 60
        fl = list(struct.unpack_from('<3f3f3ff4i', tail, p)); p += 56
        vc, pc, mlc, dmc, dvc, dtc, bvc, omc, osc, clc = counts
        verts = tail[p:p + 12 * vc]; p += 12 * vc
        polys = tail[p:p + 32 * pc]; p += 32 * pc
        dmesh = tail[p:p + 10 * dmc]; p += 10 * dmc
        dverts = tail[p:p + 12 * dvc]; p += 12 * dvc
        dtris = tail[p:p + 4 * dtc]; p += 4 * dtc
        bv = tail[p:p + 16 * bvc]; p += 16 * bvc
        cons = bytearray(tail[p:p + 36 * omc]); p += 36 * omc
        heights = tail[p:p + 4 * omc] if ver >= 11 else b''; p += len(heights)
        segs = tail[p:p + 60 * osc]; p += 60 * osc
        clus = tail[p:p + 12 * clc]; p += 12 * clc
        pclus = tail[p:p + 2 * dmc]; p += 2 * dmc
        cs = struct.unpack_from('<i', tail, p)[0]
        comp = tail[p:p + 4 + max(cs, 0)]; p += 4 + max(cs, 0)
        if ti not in pick:
            out.append(tail[t0:p]); continue
        if tile_data_size(counts) != dsize:
            raise ValueError('navigation tile size not understood (tile %d,%d)' % (hdr[2], hdr[3]))
        bmin, bmax = fl[3:6], fl[6:9]
        nv, vidx, tris = [], {}, []
        def vid(v):
            k = (round(v[0], 2), round(v[1], 2), round(v[2], 2))
            if k not in vidx:
                vidx[k] = vc + len(nv); nv.append(k)
            return vidx[k]
        for qi in pick[ti]:
            c = _clip(rq[qi]['pts'], (bmin[0], bmin[2]), (bmax[0], bmax[2]))
            if len(c) < 3:
                continue
            area = sum(c[k][0] * c[(k + 1) % len(c)][2] - c[(k + 1) % len(c)][0] * c[k][2] for k in range(len(c)))
            if area > 0:
                c = c[::-1]                                # the game's polygons all turn the same way (negative area in x / z)
            for k in range(1, len(c) - 1):
                tri = (vid(c[0]), vid(c[k]), vid(c[k + 1]))
                if len(set(tri)) == 3:
                    tris.append((tri, rq[qi]['area']))
        if not tris:
            out.append(tail[t0:p]); continue
        if vc + len(nv) > 0xFFF0:
            raise ValueError('too many navigation points in one tile')
        g, k = dmc, len(tris)                             # ground polygons come first, the link polygons after them
        allv = {i: v for v, i in vidx.items()}
        edge = {}
        for i, (tri, _) in enumerate(tris):
            for j in range(3):
                a, b = tri[j], tri[(j + 1) % 3]
                edge.setdefault((min(a, b), max(a, b)), []).append((i, j))
        eps = 0.01
        add_p = bytearray()
        for i, (tri, area) in enumerate(tris):
            neis = []
            for j in range(3):
                a, b = tri[j], tri[(j + 1) % 3]
                other = [o for o, _ in edge[(min(a, b), max(a, b))] if o != i]
                va, vb = allv[a], allv[b]
                if other:
                    neis.append(g + other[0] + 1)
                elif abs(va[0] - bmin[0]) < eps and abs(vb[0] - bmin[0]) < eps:
                    neis.append(0x8000 | 4)
                elif abs(va[2] - bmax[2]) < eps and abs(vb[2] - bmax[2]) < eps:
                    neis.append(0x8000 | 2)
                elif abs(va[0] - bmax[0]) < eps and abs(vb[0] - bmax[0]) < eps:
                    neis.append(0x8000 | 0)
                elif abs(va[2] - bmin[2]) < eps and abs(vb[2] - bmin[2]) < eps:
                    neis.append(0x8000 | 6)
                else:
                    neis.append(0)
            add_p += struct.pack('<I6H6HHBB', 0xFFFFFFFF, tri[0], tri[1], tri[2], 0, 0, 0, neis[0], neis[1], neis[2], 0, 0, 0, flags, 3, area & 0x3F)
        add_v = b''.join(struct.pack('<3f', *v) for v in nv)
        add_dm = b''.join(struct.pack('<IIBB', dvc, dtc + i, 0, 1) for i in range(k))
        add_dt = b''.join(struct.pack('<4B', 0, 1, 2, 21) for _ in range(k))      # 21: all three edges are polygon edges
        qf = fl[9]
        add_bv = bytearray()
        if bvc:
            for i, (tri, _) in enumerate(tris):
                ps = [allv[x] for x in tri]
                lo = [max(0, min(0xFFFF, int(math.floor((min(v[a] for v in ps) - bmin[a]) * qf)))) for a in range(3)]
                hi = [max(0, min(0xFFFF, int(math.ceil((max(v[a] for v in ps) - bmin[a]) * qf)) + 1)) for a in range(3)]
                add_bv += struct.pack('<6Hi', *lo, *hi, g + i)
        polys2 = polys[:32 * g] + add_p + polys[32 * g:]
        for c in range(omc):                              # the link polygons moved up by k
            o = 36 * c + 28
            struct.pack_into('<H', cons, o, struct.unpack_from('<H', cons, o)[0] + k)
        cen = [sum(v[a] for v in nv) / len(nv) for a in range(3)]
        clus2 = clus + struct.pack('<3f', *cen)
        pclus2 = pclus + struct.pack('<H', clc) * k
        counts[0] += len(nv); counts[1] += k; counts[2] += 12 * k + 16; counts[3] += k; counts[5] += k
        counts[6] += len(add_bv) // 16; counts[9] += 1
        hdr[6] += k; hdr[7] += len(nv); hdr[8] = counts[2]; hdr[9] += k; hdr[11] += k; hdr[12] = counts[6]; hdr[14] += k
        fl[10] += 1; fl[12] += k; fl[13] += len(nv)      # cluster count; where the segment links' polygons / points would start (= the counts)
        fl[7] = max(fl[7], max(v[1] for v in nv) + 10)
        dsize = tile_data_size(counts)
        seg = bytearray(struct.pack('<Qi', ref, dsize)) + struct.pack('<10i', *counts) + struct.pack('<15i', *hdr) + struct.pack('<3f3f3ff4i', *fl)
        seg += verts + add_v + polys2 + dmesh + add_dm + dverts + dtris + add_dt + bv + add_bv + bytes(cons) + heights + segs + clus2 + pclus2 + comp
        out.append(bytes(seg))
        added += k; tiles += 1
    b = bytearray(b''.join(bytes(x) for x in out))
    struct.pack_into('<I', b, 4, len(b) - 4)
    chk = parse(bytes(b))
    if not chk['ok']:
        raise ValueError('internal error: patched navigation data does not parse')
    return bytes(b), {'polys': added, 'tiles': tiles}


def _area_flags(tail):
    """{area id: the polygon flags the game's own bake gives that area} (most common per area, ground polygons)"""
    import collections
    info = parse(tail)
    c = {}
    for t in info['tiles']:
        for i in range(t['polyCount']):
            q = t['polys_off'] + 32 * i
            at = tail[q + 31]
            if at & 0xC0:
                continue
            c.setdefault(at & 0x3F, collections.Counter())[struct.unpack_from('<H', tail, q + 28)[0]] += 1
    return {a: cnt.most_common(1)[0][0] for a, cnt in c.items()}


def _edge_kinds(vv, parent, vpt):
    """the kind of each edge of a piece cut from parent: the parent edge's kind (tile border portal / wall / internal) when it lies on that
    edge, else -1 (a new inner edge, matched to its neighbour afterwards)"""
    pv, pe = parent['v'], parent['e']
    n, m = len(vv), len(pv)
    out = []
    for j in range(n):
        u, w = vpt(vv[j]), vpt(vv[(j + 1) % n])
        kind = -1
        for k in range(m):
            a, b = vpt(pv[k]), vpt(pv[(k + 1) % m])
            dx, dz = b[0] - a[0], b[2] - a[2]
            L = math.hypot(dx, dz)
            if L < 1e-6:
                continue
            on = True
            for q in (u, w):
                cr = (dx * (q[2] - a[2]) - dz * (q[0] - a[0])) / L
                t = (dx * (q[0] - a[0]) + dz * (q[2] - a[2])) / (L * L)
                if abs(cr) > 0.02 or t < -1e-4 or t > 1 + 1e-4:
                    on = False; break
            if on:
                kind = pe[k]; break
        out.append(kind)
    return out


def stamp_areas(tail: bytes, stamps, default_flags=None):
    """Give the floor inside boxes another area (user 2026-10-22: "things like not passable from under placed pots until they are broken,
    the floor under piles of raw material ... objects that always have a special floor under them ... get placed with the object itself").
    stamps: [{'rect': 4 Unreal (x, y) corners of a box seen from above, 'zmin', 'zmax': its height range, 'area': area id,
              'only': area id or None (only polygons of that area change - to put a moved object's old spot back)}].
    Like the game's bake (it cuts its floor along each object's nav boxes): every floor polygon of a touched tile is cut along the box's
    four lines (both polygons of a shared edge are cut at the same point, so the edges still match), the pieces inside get the area,
    neighbours are matched again, changed polygons get flat detail triangles, the tile's search tree is rebuilt (flat) and its links
    and polygon numbers moved. Returns (bytes, report)."""
    info = parse(tail)
    if not info['ok']:
        raise ValueError('navigation data not understood')
    flags_of = _area_flags(tail)
    ver = struct.unpack_from('<I', tail, 0)[0]
    st = []
    for s in stamps:
        r = [(-x, -y) for x, y in s['rect']]                    # Recast x / z
        a2 = sum(r[k][0] * r[(k + 1) % 4][1] - r[(k + 1) % 4][0] * r[k][1] for k in range(4))
        if a2 < 0:
            r = r[::-1]                                          # counter-clockwise in x / z: inside = left of every edge
        st.append({'r': r, 'ymin': s['zmin'], 'ymax': s['zmax'], 'area': s['area'], 'only': s.get('only'),
                   'bb': (min(p[0] for p in r), max(p[0] for p in r), min(p[1] for p in r), max(p[1] for p in r))})
    out = [bytearray(tail[:40])]
    p, changed = 40, {'tiles': 0, 'polys': 0}
    while p < len(tail):
        t0 = p
        ref, dsize = struct.unpack_from('<Qi', tail, p); p += 12
        if ref == 0xFFFFFFFFFFFFFFFF or dsize == 0:
            out.append(tail[t0:p]); continue
        counts = list(struct.unpack_from('<10i', tail, p)); p += 40
        hdr = list(struct.unpack_from('<15i', tail, p)); p += 60
        fl = list(struct.unpack_from('<3f3f3ff4i', tail, p)); p += 56
        vc, pc, mlc, dmc, dvc, dtc, bvc, omc, osc, clc = counts
        verts = tail[p:p + 12 * vc]; p += 12 * vc
        polys = tail[p:p + 32 * pc]; p += 32 * pc
        dmesh = tail[p:p + 10 * dmc]; p += 10 * dmc
        dverts = tail[p:p + 12 * dvc]; p += 12 * dvc
        dtris = tail[p:p + 4 * dtc]; p += 4 * dtc
        p += 16 * bvc
        cons = bytearray(tail[p:p + 36 * omc]); p += 36 * omc
        heights = tail[p:p + 4 * omc] if ver >= 11 else b''; p += len(heights)
        segs = tail[p:p + 60 * osc]; p += 60 * osc
        clus = tail[p:p + 12 * clc]; p += 12 * clc
        pclus = list(struct.unpack_from('<%dH' % dmc, tail, p)) if dmc else []; p += 2 * dmc
        cs = struct.unpack_from('<i', tail, p)[0]
        comp = tail[p:p + 4 + max(cs, 0)]; p += 4 + max(cs, 0)
        bmin, bmax = fl[3:6], fl[6:9]
        mine = [s for s in st if not (s['bb'][1] < bmin[0] or s['bb'][0] > bmax[0] or s['bb'][3] < bmin[2] or s['bb'][2] > bmax[2])
                and not (s['ymax'] < bmin[1] - 50 or s['ymin'] > bmax[1] + 50)]
        if not mine or osc or tile_data_size(counts) != dsize:
            out.append(tail[t0:p]); continue
        V = [struct.unpack_from('<3f', verts, 12 * i) for i in range(vc)]
        G = []                                                   # ground polygons: verts, edge kinds (ext / wall / internal), area, flags, cluster, orig index
        for i in range(dmc):
            q = 32 * i
            n = polys[q + 30]
            idx = list(struct.unpack_from('<6H', polys, q + 4)[:n]); neis = list(struct.unpack_from('<6H', polys, q + 16)[:n])
            G.append({'v': idx, 'e': [x if (x & 0x8000 or x == 0) else -1 for x in neis], 'at': polys[q + 31], 'f': struct.unpack_from('<H', polys, q + 28)[0],
                      'cl': pclus[i] if i < len(pclus) else 0, 'o': i, 'cut': False})
        NV = []
        cache = {}

        def vpt(i):
            return V[i] if i < vc else NV[i - vc]

        def split_point(a, b, s0, s1):
            key = (min(a, b), max(a, b), s0, s1)
            if key in cache:
                return cache[key]
            pa, pb = (vpt(a), vpt(b)) if a < b else (vpt(b), vpt(a))
            da = (s1[0] - s0[0]) * (pa[2] - s0[1]) - (s1[1] - s0[1]) * (pa[0] - s0[0])
            db = (s1[0] - s0[0]) * (pb[2] - s0[1]) - (s1[1] - s0[1]) * (pb[0] - s0[0])
            tt = da / (da - db)
            NV.append(tuple(pa[k] + (pb[k] - pa[k]) * tt for k in range(3)))
            cache[key] = vc + len(NV) - 1
            return cache[key]
        for s in mine:
            r = s['r']
            for k in range(4):
                s0, s1 = r[k], r[(k + 1) % 4]
                side = lambda i: (s1[0] - s0[0]) * (vpt(i)[2] - s0[1]) - (s1[1] - s0[1]) * (vpt(i)[0] - s0[0])
                NG = []
                for g in G:
                    sd = [side(i) for i in g['v']]
                    if all(x >= -1e-4 for x in sd) or all(x <= 1e-4 for x in sd):
                        NG.append(g); continue
                    pos_v, neg_v = [], []
                    n = len(g['v'])
                    for j in range(n):
                        a, b = g['v'][j], g['v'][(j + 1) % n]
                        sa, sb = sd[j], sd[(j + 1) % n]
                        if sa >= -1e-4:
                            pos_v.append(a)
                        if sa <= 1e-4:
                            neg_v.append(a)
                        if (sa > 1e-4 and sb < -1e-4) or (sa < -1e-4 and sb > 1e-4):
                            m = split_point(a, b, s0, s1)
                            pos_v.append(m); neg_v.append(m)
                    for vv in (pos_v, neg_v):
                        if len(vv) >= 3:
                            NG.append(dict(g, v=vv, e=_edge_kinds(vv, g, vpt), cut=True))
                G = NG
        # pieces with more than 6 corners: fan into polygons of at most 6 (the new inner edges are matched below)
        NG = []
        for g in G:
            v, e = g['v'], g['e']
            while len(v) > 6:
                NG.append(dict(g, v=v[:6], e=e[:5] + [-1], cut=True))
                v, e = [v[0]] + v[5:], [-1] + e[5:]
            NG.append(dict(g, v=v, e=e))
        G = NG
        # areas
        for g in G:
            pts = [vpt(i) for i in g['v']]
            cx, cy, cz = (sum(q[k] for q in pts) / len(pts) for k in range(3))
            for s in mine:
                r = s['r']
                inside = all((r[(k + 1) % 4][0] - r[k][0]) * (cz - r[k][1]) - (r[(k + 1) % 4][1] - r[k][1]) * (cx - r[k][0]) >= 0 for k in range(4))
                if inside and s['ymin'] - 30 <= cy <= s['ymax'] + 30 and (s['only'] is None or (g['at'] & 0x3F) == s['only']):
                    if (g['at'] & 0x3F) != s['area']:
                        g['at'] = (g['at'] & 0xC0) | s['area']
                        g['f'] = flags_of.get(s['area'], default_flags if default_flags is not None else g['f'])
                        g['cut'] = True
                        changed['polys'] += 1
        if not any(g['cut'] for g in G):
            out.append(tail[t0:p]); continue
        # neighbours: internal edges matched by their two corners
        em = {}
        for i, g in enumerate(G):
            n = len(g['v'])
            for j in range(n):
                a, b = g['v'][j], g['v'][(j + 1) % n]
                em.setdefault((min(a, b), max(a, b)), []).append(i)
        ng = len(G)
        add_p, add_dm, add_dt, add_bv = bytearray(), bytearray(), bytearray(), bytearray()
        new_dt = dtc
        qf = fl[9]
        for i, g in enumerate(G):
            n = len(g['v'])
            neis = []
            for j in range(n):
                a, b = g['v'][j], g['v'][(j + 1) % n]
                if g['e'][j] != -1:
                    neis.append(g['e'][j])
                else:
                    o = [x for x in em[(min(a, b), max(a, b))] if x != i]
                    neis.append(o[0] + 1 if o else 0)
            vv = g['v'] + [0] * (6 - n); nn = neis + [0] * (6 - n)
            add_p += struct.pack('<I6H6HHBB', 0xFFFFFFFF, *vv, *nn, g['f'], n, g['at'])
            pts = [vpt(x) for x in g['v']]
            if g['cut']:
                add_dm += struct.pack('<IIBB', 0, new_dt, 0, n - 2)
                for k in range(1, n - 1):
                    e0 = 1 if k == 1 else 0                       # detail edge flags: which triangle edges are polygon edges
                    e1 = 1
                    e2 = 1 if k == n - 2 else 0
                    add_dt += struct.pack('<4B', 0, k, k + 1, e0 | (e1 << 2) | (e2 << 4))
                    new_dt += 1
            else:
                o = g['o']
                add_dm += dmesh[10 * o:10 * o + 10]
                vb, tb, nvd, ntd = struct.unpack_from('<IIBB', dmesh, 10 * o)
                pts = pts + [struct.unpack_from('<3f', dverts, 12 * (vb + k)) for k in range(nvd)]
            lo = [max(0, min(0xFFFF, int(math.floor((min(q[a] for q in pts) - bmin[a]) * qf)))) for a in range(3)]
            hi = [max(0, min(0xFFFF, int(math.ceil((max(q[a] for q in pts) - bmin[a]) * qf)) + 1)) for a in range(3)]
            add_bv += struct.pack('<6Hi', *lo, *hi, i)
        if vc + len(NV) > 0xFFF0:
            out.append(tail[t0:p]); continue
        d = ng - dmc
        for c in range(omc):                                    # link polygons follow the ground polygons
            o = 36 * c + 28
            struct.pack_into('<H', cons, o, struct.unpack_from('<H', cons, o)[0] + d)
        offp = polys[32 * dmc:]
        counts[0] = vc + len(NV); counts[1] = ng + omc; counts[2] = mlc + 8 * max(d, 0) + 6 * sum(1 for g in G if g['cut']); counts[3] = ng
        counts[5] = new_dt; counts[6] = ng
        hdr[6] = counts[1]; hdr[7] = counts[0]; hdr[8] = counts[2]; hdr[9] = ng; hdr[11] = new_dt; hdr[12] = ng; hdr[14] = ng
        fl[12] = counts[1]; fl[13] = counts[0]
        fl[4] = fl[4]; fl[7] = fl[7]
        dsize = tile_data_size(counts)
        seg = bytearray(struct.pack('<Qi', ref, dsize)) + struct.pack('<10i', *counts) + struct.pack('<15i', *hdr) + struct.pack('<3f3f3ff4i', *fl)
        seg += verts + b''.join(struct.pack('<3f', *v) for v in NV) + add_p + offp + add_dm + dverts + dtris + add_dt + add_bv + bytes(cons) + heights + segs + clus
        seg += struct.pack('<%dH' % ng, *[g['cl'] for g in G]) + comp
        out.append(bytes(seg))
        changed['tiles'] += 1
    b = bytearray(b''.join(bytes(x) for x in out))
    struct.pack_into('<I', b, 4, len(b) - 4)
    if not parse(bytes(b))['ok']:
        raise ValueError('internal error: patched navigation data does not parse')
    return bytes(b), changed
