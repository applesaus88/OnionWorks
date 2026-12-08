"""Block terrain: paint rooms / paths / fill regions on a 275 cm grid, the generator fills in the rest.
  - pieces mode: rooms are tiled with the game's own cave room modules (CMA_*_RM_*), corridor cells pick straight / corner / T / cross / end pieces
    (WY, CP) from their open neighbours, lone cells get floor tiles (CF). Anything no piece can cover falls back to a generated floor+wall mesh.
  - custom mode: everything painted becomes one generated mesh (floor + walls) so any shape is possible.
  - anchors: parts the user placed (imported meshes, game modules, props) keep their place; the generator never builds on their cells and
    fills / walls the terrain AROUND them (no wall is built against an anchor so it acts as the opening).
Module local frame (game): footprint x in [0, W*275], y in [-H*275, 0]; connectors sit at the middle of a boundary cell edge, yaw = outward direction."""
import json, math, random, struct
from functools import lru_cache
import numpy as np
from . import config, mapgeom as MG, meshio

CELL = 275.0
DIRS = {0: (1, 0), 90: (0, 1), 180: (-1, 0), -90: (0, -1)}      # yaw -> cell step (x right, y up in UE space)
DIR_OF = {v: k for k, v in DIRS.items()}
CACHE_FILE = config.CACHE / 'block_catalog.json'
GENERATED = 'blocks'

# Terrain types: what a painted cell is made of. theme = game piece set (rooms/corridors), layer = ground-material layer of the project
# (generated floors), tag = surface type the game sees, height = floor level (cm), liquid = pool on top of a lowered floor.
DEFAULT_TERRAINS = [
    {'id': 'Soil', 'name': 'Soil', 'theme': 'Soil', 'layer': 'Soil', 'tag': 'Soil', 'height': 0, 'color': '#7a5c3b'},
    {'id': 'Grass', 'name': 'Grass / moss', 'theme': 'Soil', 'layer': 'Grass', 'tag': 'Grass', 'height': 0, 'color': '#5d8a3a'},
    {'id': 'Stone', 'name': 'Stone', 'theme': 'Concrete', 'layer': 'Stone', 'tag': 'Stone', 'height': 0, 'color': '#8d8d8d'},
    {'id': 'Brick', 'name': 'Brick', 'theme': 'Brick', 'layer': 'Wood', 'tag': 'Stone', 'height': 0, 'color': '#a8613f'},
    {'id': 'Metal', 'name': 'Metal', 'theme': 'Metal', 'layer': 'Metal', 'tag': 'Metal', 'height': 0, 'color': '#7f8a99'},
    {'id': 'Sand', 'name': 'Sand', 'theme': 'Soil', 'layer': 'Sand', 'tag': 'Sand', 'height': 0, 'color': '#d8c78a'},
    {'id': 'Mud', 'name': 'Mud', 'theme': 'Soil', 'layer': 'Soil', 'tag': 'Mud', 'height': -20, 'color': '#5a4128'},
    {'id': 'Ice', 'name': 'Ice', 'theme': 'Aquarium', 'layer': 'Ice', 'tag': 'Ice', 'height': 0, 'color': '#bfe3f2'},
    {'id': 'Water', 'name': 'Water pool', 'theme': 'Aquarium', 'layer': 'Sand', 'tag': 'Water', 'height': 0, 'liquid': 'water', 'depth': 120, 'color': '#3a7bd5'},
    {'id': 'Plateau', 'name': 'Raised ground', 'theme': 'Soil', 'layer': 'Soil', 'tag': 'Soil', 'height': 150, 'color': '#a07a4c'},
]


def _norm_yaw(a):
    a = int(round(a / 90.0)) * 90
    a = ((a + 180) % 360) - 180
    return -180 + 360 if a == -180 else a if a != -180 else 180


def _yaw_dir(a):
    a = int(round(a / 90.0)) * 90 % 360
    return {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[a]


def _sm_bounds(pkg):
    f = MG.ASSETS / (pkg[len('/Game/Carrot4/'):] + '.uasset.json')
    if not f.exists():
        return None
    for e in json.load(open(f))['exports']:
        if e['class'].endswith('StaticMesh'):
            b = (e.get('properties') or {}).get('ExtendedBounds')
            if b and 'Origin' in b and 'BoxExtent' in b:
                return np.array([b['Origin'][k] for k in 'XYZ']), np.array([b['BoxExtent'][k] for k in 'XYZ'])
    return None


def _piece_bbox(parts):
    lo = np.full(3, 1e9); hi = np.full(3, -1e9)
    for p in parts:
        b = _sm_bounds(p['mesh'])
        if not b:
            continue
        o, x = b
        M = np.array(p['m']).reshape(4, 4)
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    q = M @ np.append(o + x * np.array([sx, sy, sz]), 1.0)
                    lo = np.minimum(lo, q[:3]); hi = np.maximum(hi, q[:3])
    return lo, hi


def _load_cache():
    try:
        return json.load(open(CACHE_FILE))
    except Exception:
        return {}


def catalog(theme):
    """usable pieces of a theme: [{pkg,name,kind,W,H,conns:[[x,y,yaw]]}] (cached on disk)"""
    cache = _load_cache()
    if theme in cache:
        return cache[theme]
    out = []
    for it in MG.list_modules('', theme):
        k = it['kind']
        if k not in ('RM', 'CP', 'WY', 'CF', 'WL'):
            continue
        try:
            info = MG.module_parts(it['pkg'])
        except Exception:
            continue
        lo, hi = _piece_bbox(info['parts'])
        if lo[0] > hi[0]:
            continue
        W = max(1, int(math.ceil(hi[0] / CELL - 0.15))); H = max(1, int(math.ceil(-lo[1] / CELL - 0.15)))
        out.append({'pkg': it['pkg'], 'name': it['name'], 'kind': k, 'W': W, 'H': H, 'conns': [[c['loc'][0], c['loc'][1], c['yaw']] for c in info['connectors']]})
    cache[theme] = out
    config.CACHE.mkdir(parents=True, exist_ok=True)
    json.dump(cache, open(CACHE_FILE, 'w'))
    return out


def _rot(x, y, deg):
    a = math.radians(deg); c, s = math.cos(a), math.sin(a)
    return x * c - y * s, x * s + y * c


def _place(piece, rot, rx, ry, w, h):
    """position/yaw so a piece of footprint (W,H) rotated by rot covers the cell rect starting at (rx,ry) of size w x h; also its connectors as (cell, dir)"""
    W, H = piece['W'] * CELL, piece['H'] * CELL
    corners = [_rot(x, y, rot) for x, y in ((0, 0), (W, 0), (0, -H), (W, -H))]
    mx, my = min(c[0] for c in corners), min(c[1] for c in corners)
    pos = (rx * CELL - mx, ry * CELL - my)
    edges = []
    for cx, cy, cyaw in piece['conns']:
        wx, wy = _rot(cx, cy, rot); wx += pos[0]; wy += pos[1]
        d = _yaw_dir(cyaw + rot)
        # the cell just inside the connector
        ix, iy = wx - d[0] * 20, wy - d[1] * 20
        edges.append((int(math.floor(ix / CELL)), int(math.floor(iy / CELL)), d))
    return pos, edges


def _hash2(i, j, seed):
    n = (i * 374761393 + j * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def _vnoise(x, y, scale, seed):
    """smooth value noise in [0,1]"""
    fx, fy = x / scale, y / scale
    ix, iy = math.floor(fx), math.floor(fy)
    tx, ty = fx - ix, fy - iy
    tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
    a, b = _hash2(ix, iy, seed), _hash2(ix + 1, iy, seed)
    c, d = _hash2(ix, iy + 1, seed), _hash2(ix + 1, iy + 1, seed)
    return (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty


class Gen:
    SUB = 4                                                   # floor sub-quads per cell edge (organic transitions)

    def __init__(self, layout, anchors, seed=None):
        self.L = layout
        self.seed = int(layout.get('seed', 1) if seed is None else seed)
        self.rng = random.Random(self.seed)
        self.custom_mode = layout.get('mode', 'pieces') == 'custom'
        self.H = float(layout.get('wallHeight', 600))
        self.blend = float(layout.get('blend', 1.5))          # width of terrain transitions in cells (0 = hard edge)
        self.anchor = set(anchors)
        self.warn = []
        self.modules = []
        self.piece_cells = set()
        self.open_edges = set()
        self.terrains = {t['id']: t for t in (layout.get('terrains') or DEFAULT_TERRAINS)}
        self.default_t = layout.get('terrain') if layout.get('terrain') in self.terrains else next(iter(self.terrains))
        self.cats = {}
        self.kind, self.cell_t = {}, {}
        for r in layout.get('fills', []):
            self._rect(r, 'fill')
        for r in layout.get('rooms', []):
            self._rect(r, 'room')
        for p in layout.get('paths', []):
            self.kind[(p[0], p[1])] = 'path'
            self.cell_t[(p[0], p[1])] = p[2] if len(p) > 2 and p[2] in self.terrains else self.default_t
        for r in layout.get('tpaint', []):                    # terrain re-paint of existing cells
            if r.get('t') in self.terrains:
                for i in range(r['x'], r['x'] + r['w']):
                    for j in range(r['y'], r['y'] + r['h']):
                        if (i, j) in self.kind:
                            self.cell_t[(i, j)] = r['t']
        for c in self.anchor:
            self.kind.pop(c, None); self.cell_t.pop(c, None)
        self.link_cells, self.stair_cells, self.link_z, self.segs, self.cut = set(), set(), {}, [], set()
        self._apply_links(layout.get('links', []))
        self.filled = set(self.kind) | self.anchor
        self.water_cells = {}
        self.max_slope = float(layout.get('maxSlope', 25.0))
        self._auto_blend()
        self.ramp, self.ramp_len = set(), 0
        self._plan_ramps()

    def _auto_blend(self):
        """widen the transition so the steepest height change between neighbouring cells stays walkable"""
        dz = 0.0
        for (i, j) in self.cell_t:
            if (i, j) in self.link_cells:
                continue
            for d in ((1, 0), (0, 1)):
                n = (i + d[0], j + d[1])
                if n in self.cell_t and n not in self.link_cells:
                    dz = max(dz, abs(self.zof(i, j) - self.zof(*n)))
        if dz > 5:
            need = dz / math.tan(math.radians(self.max_slope)) / CELL
            if self.blend < need:
                self.warn.append('transition width raised from %.1f to %.1f cells so the %d cm height change stays under %d deg' % (self.blend, min(4.0, need), dz, self.max_slope))
                self.blend = min(4.0, need)


    # ------------------------------------------------------------ links: ramps, stairs, gaps between clicked points
    @staticmethod
    def line_cells(a, b, width=1):
        (x0, y0), (x1, y1) = (int(a[0]), int(a[1])), (int(b[0]), int(b[1]))
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx - dy; x, y = x0, y0; line = []
        while True:
            line.append((x, y))
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 > -dy: err -= dy; x += sx
            if e2 < dx: err += dx; y += sy
        out = set()
        lo, hi = -(width // 2), width - width // 2
        for (cx, cy) in line:
            for k in range(lo, hi):
                out.add((cx, cy + k) if dx >= dy else (cx + k, cy))
        return out

    def _apply_links(self, links):
        for lk in links:
            pts = lk.get('pts') or []
            if len(pts) < 2:
                continue
            typ = lk.get('type', 'ramp'); width = max(1, int(lk.get('width', 1)))
            t = lk.get('t') if lk.get('t') in self.terrains else self.default_t
            if typ == 'none':
                for a, b in zip(pts, pts[1:]):
                    for c in self.line_cells(a, b, width):
                        if c in self.anchor or self.kind.get(c) == 'room':
                            continue                                       # a gap never cuts your rooms or parts, only corridors / fill / ramps in between
                        self.kind.pop(c, None); self.cell_t.pop(c, None); self.cut.add(c)
                continue
            # heights at the points: given, else the terrain under the first / last point, else interpolated by distance
            cum = [0.0]
            for a, b in zip(pts, pts[1:]):
                cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
            zs = [(p[2] if len(p) > 2 and p[2] is not None else None) for p in pts]
            for idx in (0, len(pts) - 1):
                if zs[idx] is None:
                    c = (int(pts[idx][0]), int(pts[idx][1]))
                    zs[idx] = self.zof(*c) if c in self.cell_t else 0.0
            known = [i for i, z in enumerate(zs) if z is not None]
            for i, z in enumerate(zs):
                if z is None:
                    lo = max(k for k in known if k < i); hi = min(k for k in known if k > i)
                    f = (cum[i] - cum[lo]) / max(1e-6, cum[hi] - cum[lo]); zs[i] = zs[lo] + (zs[hi] - zs[lo]) * f
            for k in range(len(pts) - 1):
                a, b = pts[k], pts[k + 1]
                cells = self.line_cells(a, b, width)
                seg = {'p0': ((a[0] + 0.5) * CELL, (a[1] + 0.5) * CELL), 'p1': ((b[0] + 0.5) * CELL, (b[1] + 0.5) * CELL), 'z0': zs[k], 'z1': zs[k + 1], 'type': typ, 'w': width, 'cells': cells}
                self.segs.append(seg)
                for c in cells:
                    if c in self.anchor or (c in self.kind and c not in self.link_cells):
                        continue                                           # painted floor / your parts stay as they are; the link only fills the free cells between
                    self.kind[c] = 'link'; self.cell_t[c] = t
                    self.link_cells.add(c)
                    if typ == 'stairs':
                        self.stair_cells.add(c)
        for c in self.link_cells:
            cx, cy = (c[0] + 0.5) * CELL, (c[1] + 0.5) * CELL
            self.link_z[c] = self._link_height(cx, cy, c)

    def _link_height(self, x, y, cell=None):
        """floor height of a ramp / stair link at a point (nearest link segment, projected)"""
        best = None
        for sg in self.segs:
            if cell is not None and cell not in sg['cells']:
                continue
            (x0, y0), (x1, y1) = sg['p0'], sg['p1']
            dx, dy = x1 - x0, y1 - y0
            L2 = dx * dx + dy * dy or 1.0
            t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / L2))
            d = math.hypot(x - (x0 + dx * t), y - (y0 + dy * t))
            if sg['type'] == 'stairs':
                n = max(1, int(round(abs(sg['z1'] - sg['z0']) / 22.0)))
                tt = min(n - 1, int(t * n)) + 1
                z = sg['z0'] + (sg['z1'] - sg['z0']) * tt / n
            else:
                tt = t * t * (3 - 2 * t) if abs(sg['z1'] - sg['z0']) > 0 else t            # ease in/out: no kink where the ramp meets the floor
                z = sg['z0'] + (sg['z1'] - sg['z0']) * (0.5 * t + 0.5 * tt)
            if best is None or d < best[0]:
                best = (d, z)
        return best[1] if best else 0.0

    def _plan_ramps(self):
        """corridor cells next to a height change become a generated ramp as long as the walkable slope needs: they stay free of fixed heights so
        the floor climbs from one end's height to the other's (game pieces cannot ramp, so the ramp is generated and meets them at their level)"""
        from collections import deque
        q = deque()
        need_all = 1
        for (i, j), k in self.cell_t.items():
            if self.kind.get((i, j)) != 'path':
                continue
            for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (i + d[0], j + d[1])
                if n in self.cell_t and n not in self.link_cells:
                    dz = abs(self.zof(i, j) - self.zof(*n))
                    if dz > 5:
                        need = int(math.ceil(dz / math.tan(math.radians(self.max_slope)) / CELL))
                        need_all = max(need_all, need)
                        q.append(((i, j), need))
        while q:
            c, left = q.popleft()
            if c in self.ramp and left <= 0:
                continue
            self.ramp.add(c)
            if left <= 1:
                continue
            for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0] + d[0], c[1] + d[1])
                if self.kind.get(n) == 'path' and n not in self.ramp:
                    q.append((n, left - 1))
        self.ramp_len = need_all if self.ramp else 0

    def _rect(self, r, kind):
        t = r.get('t') if r.get('t') in self.terrains else self.default_t
        for i in range(r['x'], r['x'] + r['w']):
            for j in range(r['y'], r['y'] + r['h']):
                self.kind[(i, j)] = kind
                self.cell_t[(i, j)] = t

    def theme_of(self, i, j):
        return self.terrains[self.cell_t[(i, j)]].get('theme', 'Soil')

    def cat(self, theme):
        if self.custom_mode:
            return []
        if theme not in self.cats:
            self.cats[theme] = catalog(theme)
        return self.cats[theme]

    def zof(self, i, j):
        if (i, j) in self.link_z:
            return self.link_z[(i, j)]
        t = self.terrains[self.cell_t[(i, j)]]
        return float(t.get('height', 0)) - (float(t.get('depth', 100)) if t.get('liquid') else 0.0)

    def _is_filled(self, i, j):
        return (i, j) in self.filled

    # ------------------------------------------------------------ pieces
    def _add(self, piece, rot, rx, ry, w, h, edges, pos):
        z = self.zof(rx, ry)
        self.modules.append({'pkg': piece['pkg'], 'name': piece['name'], 'pos': [pos[0], pos[1], z], 'yaw': float(rot), 'cells': (rx, ry, w, h), 'terrain': self.cell_t[(rx, ry)]})
        for i in range(rx, rx + w):
            for j in range(ry, ry + h):
                self.piece_cells.add((i, j))
        for i, j, d in edges:
            self.open_edges.add((i, j, d))

    def _best_variant(self, cat, kind_set, rx, ry, w, h, want_edges):
        best = None
        for p in cat:
            if p['kind'] not in kind_set:
                continue
            for rot in (0, 90, 180, 270):
                pw, ph = (p['W'], p['H']) if rot in (0, 180) else (p['H'], p['W'])
                if (pw, ph) != (w, h):
                    continue
                pos, edges = _place(p, rot, rx, ry, w, h)
                es = {(i, j, d) for i, j, d in edges}
                score = len(es & want_edges) * 10 - len(es - want_edges) * 2 + self.rng.random() * 0.5
                if best is None or score > best[0]:
                    best = (score, p, rot, pos, edges)
        return best

    def _want_edges(self, rx, ry, w, h, own):
        want = set()
        for i in range(rx, rx + w):
            for j in range(ry, ry + h):
                for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    n = (i + d[0], j + d[1])
                    if n not in own and self._is_filled(*n):
                        want.add((i, j, d))
        return want

    def tile_room(self, rx, ry, w, h, tid):
        """tile a rect (all of terrain tid) with room pieces; cells left over stay for the generated mesh"""
        if w <= 0 or h <= 0:
            return
        cat = self.cat(self.terrains[tid].get('theme', 'Soil'))
        own = {(i, j) for i in range(rx, rx + w) for j in range(ry, ry + h)}
        b = self._best_variant(cat, ('RM',), rx, ry, w, h, self._want_edges(rx, ry, w, h, own))
        if b:
            _, p, rot, pos, edges = b
            self._add(p, rot, rx, ry, w, h, edges, pos)
            return
        sizes = sorted({(p['W'], p['H']) for p in cat if p['kind'] == 'RM'}, key=lambda s: -(s[0] * s[1]))
        for sw, sh in sizes:
            for (pw, ph) in {(sw, sh), (sh, sw)}:
                if pw <= w and ph <= h:
                    self.tile_room(rx, ry, pw, ph, tid)
                    self.tile_room(rx + pw, ry, w - pw, ph, tid)
                    self.tile_room(rx, ry + ph, w, h - ph, tid)
                    return

    def rooms(self):
        if self.custom_mode:
            return
        done = set()
        for r in self.L.get('rooms', []):
            cells = [(i, j) for i in range(r['x'], r['x'] + r['w']) for j in range(r['y'], r['y'] + r['h']) if self.kind.get((i, j)) == 'room']
            if len(cells) != r['w'] * r['h']:
                self.warn.append('room at (%d,%d) overlaps one of your parts or another area: generated as a custom floor there' % (r['x'], r['y']))
                continue
            # a room is tiled per terrain stripe (rows of one terrain); mixed rooms are split by terrain rectangles
            ts = {self.cell_t[c] for c in cells}
            if len(ts) == 1 and not (set(cells) & done):
                self.tile_room(r['x'], r['y'], r['w'], r['h'], next(iter(ts)))
                done |= set(cells)
            else:
                self.warn.append('room at (%d,%d) mixes terrains or overlaps another room: generated as a custom floor there' % (r['x'], r['y']))

    def paths(self):
        if self.custom_mode:
            return
        for (i, j), k in sorted(self.kind.items()):
            if k != 'path' or (i, j) in self.piece_cells:
                continue
            z0 = self.zof(i, j)
            if (i, j) in self.ramp or any(abs(self.zof(*(i + d[0], j + d[1])) - z0) > 5 for d in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (i + d[0], j + d[1]) in self.cell_t):
                continue                                          # next to a different height: a generated ramp cell instead of a (flat) game piece
            small = [p for p in self.cat(self.theme_of(i, j)) if p['kind'] in ('CP', 'WY', 'CF') and p['W'] == 1 and p['H'] == 1]
            need = set()
            for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (i + d[0], j + d[1])
                nk = self.kind.get(n)
                if nk in ('path', 'fill', 'link') or n in self.anchor:
                    need.add(d)
                elif nk == 'room':
                    if (n[0], n[1], (-d[0], -d[1])) in self.open_edges:
                        need.add(d)
                    elif n in self.piece_cells:
                        self.warn.append('path (%d,%d) touches a room wall without a door' % (i, j))
            best = None
            for p in small:
                for rot in (0, 90, 180, 270):
                    pos, edges = _place(p, rot, i, j, 1, 1)
                    have = {e[2] for e in edges} if p['kind'] != 'CF' else set()
                    score = -len(have ^ need) * 10 + (3 if p['kind'] == 'WY' and len(need) >= 2 else 0) + self.rng.random()
                    if best is None or score > best[0]:
                        best = (score, p, rot, pos, have)
            if best and best[4] == need:
                self._add(best[1], best[2], i, j, 1, 1, [(i, j, d) for d in best[4]], best[3])
            elif best and need and best[4] and best[4] <= need | best[4]:
                self._add(best[1], best[2], i, j, 1, 1, [(i, j, d) for d in best[4]], best[3])
                self.warn.append('corridor cell (%d,%d): no exact piece for its %d openings, used the closest' % (i, j, len(need)))

    # ------------------------------------------------------------ doors: route corridors to real doors, else open the room up
    def _free(self, c):
        return c not in self.kind and c not in self.anchor and c not in self.piece_cells and c not in self.cut

    def _route(self, start, goals, limit=14):
        """shortest chain of free cells from start (free neighbour of a path end) to any goal cell"""
        from collections import deque
        q = deque([(start, [start])]); seen = {start}
        while q:
            c, path = q.popleft()
            if c in goals:
                return path
            if len(path) >= limit:
                continue
            for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0] + d[0], c[1] + d[1])
                if n in seen or not (self._free(n) or n in goals):
                    continue
                seen.add(n); q.append((n, path + [n]))
        return None

    def fix_doors(self):
        """a painted path touching a piece room where the piece has no door: (1) route the path to a real door of that room,
        (2) if that is impossible turn the room into a generated one (it then opens wherever a path touches it)"""
        if self.custom_mode:
            return
        by_mod = {}
        for m in self.modules:
            for i in range(m['cells'][0], m['cells'][0] + m['cells'][2]):
                for j in range(m['cells'][1], m['cells'][1] + m['cells'][3]):
                    by_mod[(i, j)] = m
        bad = {}
        for (i, j), k in list(self.kind.items()):
            if k != 'path' or (i, j) in self.piece_cells:
                continue
            for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (i + d[0], j + d[1])
                m = by_mod.get(n)
                if m is not None and m['cells'][2] * m['cells'][3] > 1 and (n[0], n[1], (-d[0], -d[1])) not in self.open_edges:
                    bad.setdefault(id(m), (m, []))[1].append(((i, j), d))
        for m, contacts in bad.values():
            doors = {}
            for (ei, ej, d) in self.open_edges:
                if m['cells'][0] <= ei < m['cells'][0] + m['cells'][2] and m['cells'][1] <= ej < m['cells'][1] + m['cells'][3]:
                    doors[(ei + d[0], ej + d[1])] = (ei, ej, d)
            routed = False
            for (pc, d) in contacts:
                for first in ((pc[0] + 1, pc[1]), (pc[0] - 1, pc[1]), (pc[0], pc[1] + 1), (pc[0], pc[1] - 1)):
                    if not self._free(first):
                        continue
                    r = self._route(first, set(doors) - {first} | ({first} if first in doors else set()))
                    if r and len(r) <= 12:
                        t = self.cell_t[pc]
                        for c in r:
                            if self._free(c):
                                self.kind[c] = 'path'; self.cell_t[c] = t; self.filled.add(c)
                        routed = True
                        self.warn.append('corridor (%d,%d) was routed %d cells to a real door of the room it touches' % (pc[0], pc[1], len(r)))
                        break
                if routed:
                    break
            if not routed and doors == {} or not routed:
                # open the room: remove its piece, its cells become a generated room (openings appear wherever a path touches)
                self.modules.remove(m)
                for i in range(m['cells'][0], m['cells'][0] + m['cells'][2]):
                    for j in range(m['cells'][1], m['cells'][1] + m['cells'][3]):
                        self.piece_cells.discard((i, j))
                for e in [e for e in self.open_edges if m['cells'][0] <= e[0] < m['cells'][0] + m['cells'][2] and m['cells'][1] <= e[1] < m['cells'][1] + m['cells'][3]]:
                    self.open_edges.discard(e)
                self.warn.append('room at (%d,%d): no door where your corridor touches it, rebuilt as a generated room with an opening' % (m['cells'][0], m['cells'][1]))

    # ------------------------------------------------------------ generated floor / walls with soft terrain + height transitions
    def _terrain_at(self, x, y, i, j):
        """terrain of a floor sub-quad centre: the cell's own terrain, or a neighbour's inside the transition band (noisy, so the border is organic)"""
        own = self.cell_t[(i, j)]
        if self.blend <= 0:
            return own
        R = int(math.ceil(self.blend))
        best = {}
        for di in range(-R, R + 1):
            for dj in range(-R, R + 1):
                c = (i + di, j + dj)
                t = self.cell_t.get(c)
                if t is None or t == own or c in self.piece_cells:
                    continue
                dx = max(c[0] * CELL - x, 0, x - (c[0] + 1) * CELL)
                dy = max(c[1] * CELL - y, 0, y - (c[1] + 1) * CELL)
                d = math.hypot(dx, dy)
                if d < best.get(t, 1e9):
                    best[t] = d
        if not best:
            return own
        half = self.blend * CELL
        n = _vnoise(x, y, 130.0, self.seed) * 0.7 + _vnoise(x, y, 45.0, self.seed + 7) * 0.3
        n = min(1.0, max(0.0, (n - 0.5) * 2.4 + 0.5))                    # value noise clusters around 0.5: stretch it to the full range
        t, d = min(best.items(), key=lambda kv: kv[1])
        p = max(0.0, 0.5 * (1.0 - d / half)) if d < half else 0.0       # chance of the neighbour terrain at that distance (50% on the border)
        return t if n < p else own

    def _height_at(self, x, y, i, j):
        """smooth floor height: blend of nearby custom cells' heights inside the transition band"""
        if self.blend <= 0:
            return self.zof(i, j)
        span = max(self.blend, self.ramp_len + 1)
        r = span * CELL
        R = int(math.ceil(span))
        sw = sz = 0.0
        for di in range(-R, R + 1):
            for dj in range(-R, R + 1):
                c = (i + di, j + dj)
                if c not in self.cell_t or c in self.ramp:
                    continue
                dx = max(c[0] * CELL - x, 0, x - (c[0] + 1) * CELL)
                dy = max(c[1] * CELL - y, 0, y - (c[1] + 1) * CELL)
                w = max(0.0, 1.0 - math.hypot(dx, dy) / r) if (dx or dy) else 1.0
                if c in self.piece_cells:
                    w = w ** 2 * (4.0 if (dx or dy) else 1.0)          # game pieces are fixed: the ramp must reach their height at the edge
                sw += w; sz += w * self.zof(*c)
        return sz / sw if sw else self.zof(i, j)

    def meshes(self):
        """{terrain id: Mesh} (one mesh per terrain so each gets its material and surface tag)"""
        cells = [c for c in self.kind if c not in self.piece_cells]
        if not cells:
            return {}
        V, F = {}, {}
        def quad(t, a, b, c, d):
            v = V.setdefault(t, []); f = F.setdefault(t, [])
            n = len(v); v.extend([a, b, c, d]); f.extend([(n, n + 1, n + 2), (n, n + 2, n + 3)])
        S = self.SUB; sub = CELL / S; T = 40.0
        for (i, j) in cells:
            ct = self.cell_t[(i, j)]
            for a in range(S):
                for b in range(S):
                    x0, y0 = i * CELL + a * sub, j * CELL + b * sub
                    x1, y1 = x0 + sub, y0 + sub
                    t = self._terrain_at((x0 + x1) / 2, (y0 + y1) / 2, i, j)
                    if (i, j) in self.stair_cells:
                        continue                                           # real treads are built below
                    if (i, j) in self.link_cells:
                        z = lambda x, y: self._link_height(x, y, (i, j))
                    else:
                        z = lambda x, y: self._height_at(x, y, i, j)
                    quad(t, (x0, y0, z(x0, y0)), (x1, y0, z(x1, y0)), (x1, y1, z(x1, y1)), (x0, y1, z(x0, y1)))
            zc = self.zof(i, j)
            x0, y0, x1, y1 = i * CELL, j * CELL, (i + 1) * CELL, (j + 1) * CELL
            for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (i + d[0], j + d[1])
                if n in self.kind and n not in self.piece_cells:
                    if self.blend <= 0 and self.zof(*n) < zc - 1:          # hard edge: a step wall down to the lower neighbour
                        lo, hi = self.zof(*n), zc
                        if d == (1, 0):   quad(ct, (x1, y0, lo), (x1, y1, lo), (x1, y1, hi), (x1, y0, hi))
                        elif d == (-1, 0): quad(ct, (x0, y1, lo), (x0, y0, lo), (x0, y0, hi), (x0, y1, hi))
                        elif d == (0, 1): quad(ct, (x1, y1, lo), (x0, y1, lo), (x0, y1, hi), (x1, y1, hi))
                        else:             quad(ct, (x0, y0, lo), (x1, y0, lo), (x1, y0, hi), (x0, y0, hi))
                    continue
                if n in self.anchor or n in self.piece_cells:
                    continue
                H = self.H
                if d == (1, 0):   (ax, ay), (bx, by) = (x1, y0), (x1 + T, y1)
                elif d == (-1, 0): (ax, ay), (bx, by) = (x0 - T, y0), (x0, y1)
                elif d == (0, 1): (ax, ay), (bx, by) = (x0, y1), (x1, y1 + T)
                else:             (ax, ay), (bx, by) = (x0, y0 - T), (x1, y0)
                lo, hi = zc - 60, zc + H
                quad(ct, (ax, ay, hi), (bx, ay, hi), (bx, by, hi), (ax, by, hi))
                quad(ct, (ax, ay, lo), (bx, ay, lo), (bx, ay, hi), (ax, ay, hi))
                quad(ct, (bx, by, lo), (ax, by, lo), (ax, by, hi), (bx, by, hi))
                quad(ct, (ax, by, lo), (ax, ay, lo), (ax, ay, hi), (ax, by, hi))
                quad(ct, (bx, ay, lo), (bx, by, lo), (bx, by, hi), (bx, ay, hi))
        for sg in self.segs:                                                   # stairs: one box-like tread per step with a riser
            if sg['type'] != 'stairs':
                continue
            (x0, y0), (x1, y1) = sg['p0'], sg['p1']
            L = math.hypot(x1 - x0, y1 - y0)
            if L < 1:
                continue
            ux, uy = (x1 - x0) / L, (y1 - y0) / L
            px, py = -uy, ux
            hw = sg['w'] * CELL / 2
            n = max(1, int(round(abs(sg['z1'] - sg['z0']) / 22.0)))
            tl = L / n
            tid = next((self.cell_t[c] for c in sg['cells'] if c in self.cell_t), self.default_t)
            for k in range(n):
                zk = sg['z0'] + (sg['z1'] - sg['z0']) * (k + 1) / n
                zp = sg['z0'] + (sg['z1'] - sg['z0']) * k / n
                a0, a1 = k * tl - (CELL / 2 if k == 0 else 0), (k + 1) * tl + (CELL / 2 if k == n - 1 else 0)
                P = lambda s_, o, z_: (x0 + ux * s_ + px * o, y0 + uy * s_ + py * o, z_)
                quad(tid, P(a0, -hw, zk), P(a1, -hw, zk), P(a1, hw, zk), P(a0, hw, zk))            # tread
                quad(tid, P(a0, hw, zp), P(a0, -hw, zp), P(a0, -hw, zk), P(a0, hw, zk))            # riser (faces the lower side)
        out = {}
        for t, v in V.items():
            m = meshio.Mesh(np.array(v, np.float32), np.array(F[t], np.int32), name='Block_' + t)
            m.compute_normals()
            out[t] = m
        return out

    # ------------------------------------------------------------ liquids and border decor
    def volumes(self):
        """water volumes: merged boxes over the cells of liquid terrains (floor lowered by the depth, surface at the terrain height)"""
        vols = []
        for tid, t in self.terrains.items():
            if not t.get('liquid'):
                continue
            cells = {c for c, k in self.cell_t.items() if k == tid and c in self.kind}
            rows = {}
            for (i, j) in sorted(cells):
                rows.setdefault(j, []).append(i)
            runs = []
            for j, xs in rows.items():
                a = prev = xs[0]
                for x in xs[1:] + [None]:
                    if x is None or x != prev + 1:
                        runs.append([a, prev, j, j]); a = x
                    prev = x if x is not None else prev
            merged = []
            for r in sorted(runs, key=lambda r: (r[0], r[1], r[2])):
                for m in merged:
                    if m[0] == r[0] and m[1] == r[1] and m[3] + 1 == r[2]:
                        m[3] = r[3]; break
                else:
                    merged.append(r)
            depth = float(t.get('depth', 100)); top = float(t.get('height', 0))
            for a, b, j0, j1 in merged:
                sx, sy = (b - a + 1) * CELL, (j1 - j0 + 1) * CELL
                vols.append({'type': 'killplane' if t['liquid'] == 'deep' else 'water', 'center': [a * CELL + sx / 2, j0 * CELL + sy / 2, top - depth / 2 + 10],
                             'size': [sx, sy, depth + 20], 'yaw': 0.0, 'terrain': tid})
        return vols

    def decor(self):
        """ground decals (moss, leaves, dirt piles) along borders between different terrains so the transition does not look cut"""
        if not self.L.get('decor') or self.custom_mode:
            return []
        out = []
        seen = set()
        for (i, j), t in self.cell_t.items():
            if (i, j) not in self.kind:
                continue
            for d in ((1, 0), (0, 1)):
                n = (i + d[0], j + d[1])
                t2 = self.cell_t.get(n)
                if t2 is None or t2 == t or ((i, j), n) in seen:
                    continue
                seen.add(((i, j), n))
                theme = self.terrains[self.rng.choice((t, t2))].get('theme', 'Soil')
                names = [m for m in MG.list_modules('', theme) if m['kind'] == 'DC' and any(k in m['size'] for k in ('Ground', 'Moss', 'Dirt', 'Leaves'))]
                if not names:
                    continue
                for _ in range(2):
                    m = self.rng.choice(names)
                    along = self.rng.random()
                    ex = (i + 1) * CELL if d == (1, 0) else (i + along) * CELL
                    ey = (j + along) * CELL if d == (1, 0) else (j + 1) * CELL
                    z = (self.zof(i, j) + self.zof(*n)) / 2
                    out.append({'pkg': m['pkg'], 'name': m['name'], 'pos': [ex, ey, z], 'yaw': float(self.rng.choice((0, 90, 180, 270)))})
        return out[:int(self.L.get('decorMax', 80))]


def anchor_cells(rects):
    """world rects (xmin, ymin, xmax, ymax in cm) -> set of grid cells they overlap"""
    out = set()
    for x0, y0, x1, y1 in rects:
        for i in range(int(math.floor((x0 + 1.0) / CELL)), int(math.ceil((x1 - 1.0) / CELL))):      # 1 cm tolerance: a part ending exactly on a grid line owns no extra row
            for j in range(int(math.floor((y0 + 1.0) / CELL)), int(math.ceil((y1 - 1.0) / CELL))):
                out.add((i, j))
    return out


def generate(layout, anchor_rects=()):
    g = Gen(layout, anchor_cells(anchor_rects))
    if not g.kind:
        return {'modules': [], 'meshes': {}, 'volumes': [], 'decor': [], 'warnings': ['nothing painted'], 'stats': {}, 'gen': g}
    g.rooms()
    g.paths()
    g.fix_doors()
    g.warn = [w for w in g.warn if 'touches a room wall' not in w]
    g.paths()                                  # corridor cells added by the door routing
    # heights between neighbouring piece cells and other cells
    for m in g.modules:
        i0, j0, w, h = m['cells']
        for i in range(i0, i0 + w):
            for j in range(j0, j0 + h):
                for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    n = (i + d[0], j + d[1])
                    if n in g.cell_t and n not in range_cells(m) and abs(g.zof(*n) - m['pos'][2]) > 5 and g.blend <= 0:
                        g.warn.append('height step next to a game piece at (%d,%d): pieces cannot ramp, raise the blend width or keep equal heights' % n)
                        break
    meshes = g.meshes()
    return {'modules': g.modules, 'meshes': meshes, 'volumes': g.volumes(), 'decor': g.decor(), 'warnings': list(dict.fromkeys(g.warn)),
            'stats': {'pieces': len(g.modules), 'customCells': len([c for c in g.kind if c not in g.piece_cells]), 'anchors': len(g.anchor), 'painted': len(g.kind),
                      'terrains': sorted({g.cell_t[c] for c in g.kind}), 'volumes': len(g.volumes())}, 'gen': g}


def range_cells(m):
    i0, j0, w, h = m['cells']
    return {(i, j) for i in range(i0, i0 + w) for j in range(j0, j0 + h)}


# ---------------------------------------------------------------- project glue
def _entity_rect(proj, name, e, load_mesh):
    """world xy rectangle (cm) an entity occupies, or None"""
    pos = e.get('pos') or [0, 0, 0]
    yaw = math.radians(e.get('yaw', 0) or 0)
    sc = e.get('scale') or [1, 1, 1]
    if e.get('kind') == 'mesh' and e.get('meshId'):
        v = load_mesh(e['meshId'])
        if v is None or not len(v):
            return None
        pts = v[:, :2] * np.array([sc[0], sc[1]])
    elif e.get('kind') == 'module' and e.get('parts'):
        lo, hi = _piece_bbox(e['parts'])
        if lo[0] > hi[0]:
            return None
        pts = np.array([[lo[0], lo[1]], [hi[0], lo[1]], [lo[0], hi[1]], [hi[0], hi[1]]]) * np.array([sc[0], sc[1]])
    elif e.get('kind') == 'prop' and e.get('meshPkg'):
        b = _sm_bounds(e['meshPkg'])
        if not b:
            return None
        o, x = b
        pts = np.array([[o[0] + sx * x[0], o[1] + sy * x[1]] for sx in (-1, 1) for sy in (-1, 1)]) * np.array([sc[0], sc[1]])
    else:
        return None
    c, s = math.cos(yaw), math.sin(yaw)
    xs = pts[:, 0] * c - pts[:, 1] * s + pos[0]
    ys = pts[:, 0] * s + pts[:, 1] * c + pos[1]
    return (float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()))


def _mesh_loader(name, P):
    def load_mesh(mid):
        try:
            blob = P.read_file(name, 'assets/%s.mesh' % mid)
            nv, nf = struct.unpack('<II', blob[:8])
            return np.frombuffer(blob, '<f4', nv * 3, 8).reshape(nv, 3)
        except Exception:
            return None
    return load_mesh


def anchor_rects(name, layout, P):
    """world rects of the user's own parts (what the generator treats as anchors)"""
    proj = P.load_json(name)
    load_mesh = _mesh_loader(name, P)
    out = []
    mode = layout.get('anchors', 'all')
    for e in proj['entities']:
        pr = e.get('props') or {}
        if mode == 'none' or pr.get('generated') == GENERATED or (mode == 'flagged' and not pr.get('blockAnchor')):
            continue
        if e.get('kind') in ('mesh', 'module', 'prop'):
            r = _entity_rect(proj, name, e, load_mesh)
            if r:
                out.append({'id': e['id'], 'name': e.get('name'), 'rect': r})
    return out


def _layer_material(proj, terrain):
    """game material path for a terrain: the project layer it names (its gameMaterial, or the suggestion for its tag)"""
    from . import materials
    for l in proj.get('layers', []):
        if l.get('name') == terrain.get('layer') or l.get('tag') == terrain.get('layer'):
            if l.get('gameMaterial'):
                return l['gameMaterial']
            s = materials.suggest(l.get('tag') or l.get('name') or 'Grass')
            return s['path'] if s else None
    s = materials.suggest(terrain.get('layer') or 'Soil')
    return s['path'] if s else None


def _strip_generated(P, name, proj):
    proj['entities'] = [e for e in proj['entities'] if (e.get('props') or {}).get('generated') != GENERATED]
    proj['volumes'] = [v for v in proj.get('volumes', []) if v.get('generated') != GENERATED]
    for m in [m for m in proj.get('meshes', []) if str(m.get('id', '')).startswith('blocks_')]:
        try:
            P.file_path(name, 'assets/%s.mesh' % m['id']).unlink()
        except Exception:
            pass
    proj['meshes'] = [m for m in proj.get('meshes', []) if not str(m.get('id', '')).startswith('blocks_')]


def apply(name, layout, P):
    """regenerate the block terrain of a project: replaces earlier generated objects; everything the user placed stays (and becomes an anchor)."""
    from . import project as _P
    proj = P.load_json(name)
    _strip_generated(P, name, proj)
    P.save_json(name, proj)
    anchors = [a['rect'] for a in anchor_rects(name, layout, P)]
    res = generate(layout, anchors)
    g = res['gen']
    new = []
    for m in res['modules'] + res['decor']:
        info = MG.module_parts(m['pkg'])
        pos = m['pos'] if len(m['pos']) == 3 else [m['pos'][0], m['pos'][1], 0.0]
        new.append({'id': _P.new_id(), 'kind': 'module', 'modulePkg': m['pkg'], 'parts': info['parts'], 'connectors': info['connectors'],
                    'name': m['name'].replace('CMA_', ''), 'category': 'Module', 'pos': pos, 'yaw': m['yaw'], 'scale': [1, 1, 1],
                    'props': {'generated': GENERATED}})
    for tid, mesh in res['meshes'].items():
        t = g.terrains[tid]
        mid = 'blocks_' + tid
        P.write_file(name, 'assets/%s.mesh' % mid, struct.pack('<II', len(mesh.verts), len(mesh.faces)) + mesh.verts.astype('<f4').tobytes() +
                     mesh.normals.astype('<f4').tobytes() + np.zeros((len(mesh.verts), 2), '<f4').tobytes() + mesh.faces.astype('<u4').tobytes())
        proj.setdefault('meshes', []).append({'id': mid, 'name': 'Block terrain ' + t.get('name', tid), 'verts': len(mesh.verts), 'tris': len(mesh.faces), 'index16': meshio.index_ok(mesh)})
        new.append({'id': _P.new_id(), 'kind': 'mesh', 'meshId': mid, 'name': 'Block terrain: ' + t.get('name', tid), 'category': 'Mesh',
                    'pos': [0.0, 0.0, 0.0], 'yaw': 0.0, 'scale': [1, 1, 1],
                    'props': {'collision': 'complex', 'generated': GENERATED, 'material': t.get('material') or _layer_material(proj, t), 'terrainTag': t.get('tag', 'Soil')}})
    for v in res['volumes']:
        v = dict(v, id=_P.new_id(), generated=GENERATED)
        proj.setdefault('volumes', []).append(v)
    proj['entities'] = proj['entities'] + new
    proj['blockLayout'] = layout
    from . import ground
    moved = ground.snap(name, proj)                  # spawn / exit / ship follow the new floor
    for c in moved:
        res['warnings'].append('%s moved onto the new floor (z %s -> %s)' % (c['name'], c['from'], c['to']))
    P.save_json(name, proj)
    return {'warnings': res['warnings'], 'stats': res['stats']}


def clear(name, P):
    proj = P.load_json(name)
    n = len(proj['entities']) + len(proj.get('volumes', []))
    _strip_generated(P, name, proj)
    P.save_json(name, proj)
    return {'removed': n - len(proj['entities']) - len(proj.get('volumes', []))}
