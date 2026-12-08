"""Draw a zipline (S87, user 2026-10-23: "look how zipline function in game and how we can make them work in the editor").

How the game's ziplines work (all 6 placements, v1.1.1: Area010 x2, Area011, Cave013_F02, Cave018_F00, Cave035_F05):
  - GZiplineSplineMesh / GZiplineAnother: a start block on the floor (origin 2-6 cm under it) + a SplineComponent; the wire mesh
    (SM_stg_Zipline_Wire) is bent along the spline at run time, so the wire IS the spline in AI / Static (ddtlayout.parse_spline).
  - The spline runs along the block's local +X: point 1 = the block origin [0, 0, 0] (linear), point 2 = [44, 0, 0] straight out of the block,
    then 5-11 more points that drop away (7-13 points, 4-21 m across, 1-4.6 m down; some curve sideways or back).
  - The last point sits at the landing floor: 1 cm above to 42 cm below it (median 13 cm below).
  - The wire may come close to the ground on the way: Cave018's passes 5 cm over a slope 4 m before its end and rises again, Area010's
    first wire is 72-96 cm up over its last 3 m. So the only check under the wire is that it does not go through the ground.
  - ZiplineAIParameter: MaxMoveSpeed 900, MinMoveSpeed 195, Acceleration 1200, Deceleration 70, JumpInHeightOffset 60 - the Captain
    speeds up going down and never drops under 195 cm/s, so a flat or slightly rising wire still works (slowly).
  - Spline points carry their own tangents and rotation (rot = pitch / yaw of the tangent); write_wire writes both."""
import math
import numpy as np
from . import project as P, navroute as NR

END_BELOW = 10.0            # the wire's last point this far under the landing floor (the game: -1 .. 42 cm, median 13)


def wire_points(D, z_end, lateral=0.0):
    """the wire in the block's own space (+X towards the end): [0,0,0], [44,0,0], then a gently sagging line down to [D, lateral, z_end]"""
    D = max(float(D), 120.0)
    m = max(2, min(12, int(round((D - 44.0) / 250.0))))
    sag = min(0.08 * D, 0.45 * max(-z_end, 0.0) + 20.0)      # long wires with a big drop hang like Area010's (4.4 m lower by 1/3, then nearly level)
    pts = [[0.0, 0.0, 0.0], [44.0, 0.0, 0.0]]
    for i in range(1, m + 1):
        u = i / m
        pts.append([round(44.0 + u * (D - 44.0), 1), round(lateral * u, 1), round(z_end * u - sag * 4 * u * (1 - u), 1)])
    return pts


def tangents(pts):
    """UE's automatic curve tangents for points 0..n-1 (InVal = index): half the vector between the neighbours; the ends point at their neighbour"""
    P_ = np.array(pts, float)
    T = np.zeros_like(P_)
    if len(P_) < 2:
        return T.tolist()
    T[0] = P_[1] - P_[0]
    T[-1] = P_[-1] - P_[-2]
    T[1:-1] = (P_[2:] - P_[:-2]) / 2
    return T.tolist()


def _floors_fn(name, proj):
    """f(x, y) -> [(floor z, kind 'walk' | 'water' | 'object')] of every floor layer at (x, y), low to high ([] = a pit / no floor)"""
    if proj.get('baseMap'):
        g = NR._tris(proj['baseMap'])
        if not g:
            return lambda x, y: []
        T = g['T']; kind = np.array(['object' if k == 'closed' else k for k in g['kind']])
        A, B, C = T[:, 0], T[:, 1], T[:, 2]
        v0, v1 = C[:, :2] - A[:, :2], B[:, :2] - A[:, :2]
        den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
        ok = np.abs(den) > 1e-9
        den = np.where(ok, den, 1.0)

        def f(x, y):
            v2 = np.array([x, y]) - A[:, :2]
            u = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / den
            w = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / den
            ins = ok & (u >= -0.001) & (w >= -0.001) & (u + w <= 1.001)
            z = (A[:, 2] + u * (C[:, 2] - A[:, 2]) + w * (B[:, 2] - A[:, 2]))[ins]
            return sorted(zip(z.tolist(), kind[ins].tolist()))
        return f
    t = proj['terrain']; n = t['n']; cell = t['cell']; ox, oy = t['origin']
    h = P.load_height(name)
    holes = P.load_u8(name, 'terrain/holes.u8', n) if P.file_path(name, 'terrain/holes.u8').exists() else None
    water = P.load_u8(name, 'terrain/water.u8', n) if P.file_path(name, 'terrain/water.u8').exists() else None

    def f(x, y):
        fj, fi = (x - ox) / cell, (y - oy) / cell
        if not (0 <= fi <= n - 1 and 0 <= fj <= n - 1):
            return []
        i0, j0 = min(int(fi), n - 2), min(int(fj), n - 2); a, b = fi - i0, fj - j0
        z = (h[i0, j0] * (1 - a) * (1 - b) + h[i0, j0 + 1] * (1 - a) * b + h[i0 + 1, j0] * a * (1 - b) + h[i0 + 1, j0 + 1] * a * b)
        i, j = int(round(fi)), int(round(fj))
        if holes is not None and holes[i, j]:
            return []
        return [(float(z), 'water' if water is not None and water[i, j] else 'walk')]
    return f


def _near(floors, z, within=100.0):
    """the floor layer closest to height z (where you clicked), or None"""
    best = min(floors, key=lambda g: abs(g[0] - z), default=None)
    return best if best is not None and abs(best[0] - z) <= within else None


def plan(name, a, b):
    """a zipline from the top (a, clicked first) to the landing (b): {pos, yaw, path (world points), across_m, drop_m, checks: [[ok, text]]} or {error}"""
    proj = P.load_json(name)
    ax, ay, az = map(float, a); bx, by, bz = map(float, b)
    dx, dy = bx - ax, by - ay
    D = math.hypot(dx, dy)
    if D < 200:
        return {'error': 'the two points are too close: click the top of the zipline, then where the Captain lands (at least 2 m away)'}
    fl = _floors_fn(name, proj)
    fa, fb = _near(fl(ax, ay), az), _near(fl(bx, by), bz)
    za = fa[0] if fa else az
    zb = fb[0] if fb else bz
    yaw = math.degrees(math.atan2(dy, dx))              # the wire runs along the block's local +X
    pos = [ax, ay, za - 3.0]                            # the game's blocks: origin 2-6 cm under the floor
    rel = wire_points(D, zb - END_BELOW - pos[2])
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    world = [[round(pos[0] + x * c - y * s, 1), round(pos[1] + x * s + y * c, 1), round(pos[2] + z, 1)] for x, y, z in rel]
    world = fit_over_ground(world, fl, bool(proj.get('baseMap')))
    r = check(name, world, proj, fl)
    r.update(pos=[round(v, 1) for v in pos], yaw=round(yaw, 1), path=world, points=len(world))
    return r


def _ground(fl, x, y, z, game):
    """the ground under a wire point: the highest floor at most 60 cm above it (game maps: a walkway well above is not ground), or None"""
    fs = [g for g, _ in fl(x, y) if not game or g <= z + 60]
    return max(fs) if fs else None


def fit_over_ground(world, fl, game, lift=40.0):
    """lifts the middle of the wire out of the ground (a start well back from a cliff edge: the wire stays up until it is past the edge):
    a point in or near the ground goes up to lift cm above it; where a stretch between two points cuts the ground, a point is added there"""
    W = [list(map(float, q)) for q in world]
    for _ in range(4):
        changed = False
        for k in range(2, len(W) - 1):
            g = _ground(fl, W[k][0], W[k][1], W[k][2], game)
            if g is not None and W[k][2] < g + lift:
                W[k][2] = g + lift; changed = True
        k = 1
        while k < len(W) - 1 and len(W) < 64:
            a, b = np.array(W[k]), np.array(W[k + 1]); L = float(np.linalg.norm(b[:2] - a[:2]))
            worst = None
            for t in np.linspace(0, 1, max(2, int(L / 25)), endpoint=False)[1:]:
                q = a + (b - a) * t
                if k + 1 == len(W) - 1 and L * (1 - t) < 150:                 # the end comes down to the landing on purpose
                    break
                if min(L * t, L * (1 - t)) < 50:                                # no points crowding the ones there (they get lifted themselves)
                    continue
                g = _ground(fl, q[0], q[1], q[2], game)
                if g is not None and q[2] < g + 5 and (worst is None or g - q[2] > worst[0]):
                    worst = (g - q[2], q, g)
            if worst:
                W.insert(k + 1, [float(worst[1][0]), float(worst[1][1]), float(worst[2] + lift)]); changed = True
            k += 1
        if not changed:
            break
    return [[round(v, 1) for v in q] for q in W]


def check(name, path, proj=None, fl=None):
    """checks of a zipline's wire (world points, first = the block): {checks: [[ok, text]], across_m, drop_m, length_m}"""
    proj = proj or P.load_json(name)
    fl = fl or _floors_fn(name, proj)
    W = np.array(path, float)
    if len(W) < 2:
        return {'checks': [[False, 'the wire needs at least 2 points']], 'across_m': 0, 'drop_m': 0, 'length_m': 0}
    fa = _near(fl(*W[0, :2]), W[0, 2] + 3.0, 60.0)
    fb = _near(fl(*W[-1, :2]), W[-1, 2] + END_BELOW, 100.0)
    checks = [[fa is not None, 'start: the block stands on the ground' if fa else 'start: there is no ground under the start block']]
    land = fb is not None and fb[1] != 'water'                       # Area011 / Cave035 land on object floor
    checks.append([land, 'end: the Captain lands on the ground' if land else
                   ('end: no ground at the end of the wire - the Captain would drop off there' if fb is None else 'end: the wire ends over water')])
    drop = float(W[0, 2] - W[-1, 2])
    checks.append([drop >= 0, ('goes down %.1f m: the Captain speeds up along it' % (drop / 100)) if drop >= 0 else
                   'the end is %.1f m higher than the start: the Captain slides up it slowly (the game\'s wires all go down)' % (-drop / 100)])
    # along the whole wire except the very ends (they touch the floor on purpose): a floor just above the wire = it is inside the ground;
    # a walkway well above it is fine (Area010's wire passes 1.4 m under one). Close to the ground is fine (the game's wires do that).
    seg = np.linalg.norm(np.diff(W, axis=0), axis=1); total = float(seg.sum())
    hit, run = None, 0.0
    for k in range(len(W) - 1):
        for t in np.linspace(0, 1, max(2, int(seg[k] / 25)), endpoint=False):
            q = W[k] + (W[k + 1] - W[k]) * t; along = run + seg[k] * t
            if along < 120 or along > total - 150:
                continue
            fs = fl(q[0], q[1])
            above = [z for z, _ in fs if z > q[2]]
            if above and (min(above) - q[2] < 60 or not proj.get('baseMap')) and hit is None:
                hit = along
        run += seg[k]
    if hit is not None:
        checks.append([False, 'the wire goes through the ground %.1f m along it: raise the start, or pull that part of the wire up / down' % (hit / 100)])
    else:
        checks.append([True, 'the wire stays out of the ground all the way'])
    return {'checks': checks, 'across_m': round(float(np.hypot(*(W[-1, :2] - W[0, :2]))) / 100, 1), 'drop_m': round(float(drop) / 100, 1), 'length_m': round(total / 100, 1)}
