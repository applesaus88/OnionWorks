"""Ground height under a point, so spawn / exit / ship objects always stand on the floor.
Sources of floor: the terrain heightfield (not over holes), meshes with collision (imported meshes, generated block terrain: ramps, stairs, floors),
and the footprint of game cave modules (their floor is taken flat at the module's height).
A marker takes the highest floor that is at most FLOAT_TOL above it (so a marker placed inside a cave under a roof does not jump on top of the roof);
a marker far below every floor takes the nearest floor above it."""
import math
import numpy as np
from . import project as P, geometry

SNAP_MARKERS = ('player_start', 'oatchi_start', 'ship', 'cave_exit')
SNAP_CLASSES = ('GDungeonExit', 'GDownPortal', 'GGeyser', 'GMadoriRuinsForExit')
SNAP_PREFIXES = ('GPod',)                                                                         # the ship / camp pods
FLOAT_TOL = 80.0
MIN_UP = 0.5                                                                                      # only surfaces facing up count as floor


def wants_snap(e) -> bool:
    if (e.get('props') or {}).get('floating'):
        return False
    if e.get('marker') in SNAP_MARKERS:
        return True
    cls = (e.get('cls') or '').split('/')[-1].split('.')[0]
    return cls in SNAP_CLASSES or cls.startswith(SNAP_PREFIXES)


class Ground:
    def __init__(self, name, proj):
        self.name = name
        T = proj['terrain']
        self.n, self.cell, self.origin = T['n'], T['cell'], T['origin']
        self.h = P.load_height(name)
        try:
            self.holes = P.load_u8(name, 'terrain/holes.u8', self.n)
        except Exception:
            self.holes = np.zeros((self.n, self.n), np.uint8)
        tris = []
        for e in proj['entities']:
            if e.get('kind') != 'mesh' or not e.get('meshId') or (e.get('props') or {}).get('collision', 'complex') == 'none':
                continue
            try:
                m = geometry.bake_entity_mesh(geometry.load_asset_mesh(name, e['meshId']), e)
            except Exception:
                continue
            v = m.verts[m.faces]                                   # (nf, 3, 3)
            nrm = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
            ln = np.linalg.norm(nrm, axis=1)
            up = np.zeros(len(v))
            ok = ln > 1e-6
            up[ok] = nrm[ok, 2] / ln[ok]
            keep = np.abs(up) >= MIN_UP                             # either winding: complex collision is two-sided
            if keep.any():
                tris.append(v[keep])
        self.tris = np.concatenate(tris) if tris else np.zeros((0, 3, 3))
        self.rects = []
        from . import blockgen
        for e in proj['entities']:
            if e.get('kind') == 'module' and e.get('parts'):
                lo, hi = blockgen._piece_bbox(e['parts'])
                if lo[0] > hi[0]:
                    continue
                sc = e.get('scale') or [1, 1, 1]
                self.rects.append((e['pos'], math.radians(e.get('yaw') or 0), lo[0] * sc[0], lo[1] * sc[1], hi[0] * sc[0], hi[1] * sc[1]))

    def _terrain(self, x, y):
        gx, gy = (x - self.origin[0]) / self.cell, (y - self.origin[1]) / self.cell
        if gx < 0 or gy < 0 or gx > self.n - 1 or gy > self.n - 1:
            return None
        # row = y, column = x, as the terrain mesh (meshio.terrain_chunks) and the editor view (terrainview.js heightAt)
        # (2026-10-23: this read h[x, y], so on a non-symmetric map the ship and start were snapped to the height of the mirrored spot)
        i0, j0 = int(min(gy, self.n - 2)), int(min(gx, self.n - 2))
        if self.holes[i0, j0] or self.holes[min(i0 + 1, self.n - 1), j0] or self.holes[i0, min(j0 + 1, self.n - 1)]:
            return None
        fx, fy = gx - j0, gy - i0
        h = self.h
        return float((h[i0, j0] * (1 - fx) + h[i0, j0 + 1] * fx) * (1 - fy) + (h[i0 + 1, j0] * (1 - fx) + h[i0 + 1, j0 + 1] * fx) * fy)

    def floors(self, x, y):
        out = []
        t = self._terrain(x, y)
        if t is not None:
            out.append(t)
        if len(self.tris):
            v = self.tris
            ax, ay = v[:, 0, 0], v[:, 0, 1]
            d1x, d1y = v[:, 1, 0] - ax, v[:, 1, 1] - ay
            d2x, d2y = v[:, 2, 0] - ax, v[:, 2, 1] - ay
            det = d1x * d2y - d1y * d2x
            ok = np.abs(det) > 1e-9
            px, py = x - ax, y - ay
            with np.errstate(divide='ignore', invalid='ignore'):
                a = (px * d2y - py * d2x) / det
                b = (d1x * py - d1y * px) / det
            hit = ok & (a >= -1e-6) & (b >= -1e-6) & (a + b <= 1 + 1e-6)
            if hit.any():
                z = v[hit, 0, 2] + a[hit] * (v[hit, 1, 2] - v[hit, 0, 2]) + b[hit] * (v[hit, 2, 2] - v[hit, 0, 2])
                out.extend(float(q) for q in np.unique(np.round(z, 1)))
        for pos, yaw, x0, y0, x1, y1 in self.rects:
            c, s = math.cos(-yaw), math.sin(-yaw)
            lx, ly = (x - pos[0]) * c - (y - pos[1]) * s, (x - pos[0]) * s + (y - pos[1]) * c
            if x0 <= lx <= x1 and y0 <= ly <= y1:
                out.append(float(pos[2]))
        return out

    def z(self, x, y, ref):
        fl = self.floors(x, y)
        if not fl:
            return None
        below = [f for f in fl if f <= ref + FLOAT_TOL]
        return max(below) if below else min(fl)


def snap(name, proj, log=lambda m: None):
    """moves spawn / exit / ship objects onto the floor under them; returns the list of changes"""
    ents = [e for e in proj['entities'] if wants_snap(e)]
    if not ents:
        return []
    g = Ground(name, proj)
    changes = []
    try:                                       # how high the game itself stands these above the floor (routes_v2.class_lift, median of the game's copies):
        from .routes_v2 import class_lift      # the air geyser was snapped onto the floor and its stone ring (30 cm under its point) vanished into the
        lifts = class_lift()                   # ground, only the air blast showed (user 2026-10-28); the game's geysers stand 22 - 32 cm up
    except Exception:
        lifts = {}
    for e in ents:
        z = g.z(e['pos'][0], e['pos'][1], e['pos'][2])
        if z is not None and '/GGeyser' in (e.get('cls') or ''):
            z += float(lifts.get(e['cls'], 27))
        if z is None:
            log('  %s at (%.0f, %.0f) has no floor under it (outside the terrain / over a hole)' % (e.get('marker') or e.get('name'), e['pos'][0], e['pos'][1]))
            continue
        if abs(z - e['pos'][2]) > 0.5:
            changes.append({'id': e['id'], 'name': e.get('marker') or e.get('name'), 'from': round(e['pos'][2], 1), 'to': round(z, 1)})
            e['pos'][2] = round(z, 2)
    return changes


def family(e):
    """which offset a placed object uses: 'start' (player start marker), 'pod' (ship / camp pods), 'exit' (cave exits, portals, geysers)"""
    if e.get('marker') == 'player_start':
        return 'start'
    cls = (e.get('cls') or '').split('/')[-1].split('.')[0]
    if cls.startswith('GPod'):
        return 'pod'
    if cls in ('GDungeonExit', 'GDownPortal', 'GGeyser', 'GMadoriRuinsForExit') or e.get('marker') == 'cave_exit':
        return 'exit'
    return None


def apply_offsets(proj, log=lambda m: None):
    """project['offsets'] = {pod, exit, start (cm added to the object's height), startSphere (height of the Captain's start sphere above the floor, default 115)}
    - a calibration knob for objects whose model origin does not sit at the floor in the game"""
    off = proj.get('offsets') or {}
    n = 0
    for e in proj['entities']:
        f = family(e)
        d = float(off.get(f, 0) or 0) if f else 0.0
        if d:
            e['pos'][2] = round(e['pos'][2] + d, 2); n += 1
    if n:
        log('  height offsets applied to %d objects (%s)' % (n, ', '.join('%s %+g' % (k, v) for k, v in off.items() if k != 'startSphere' and v)))
