"""Draw a climbing wall (S88): click the foot of a cliff, then its top - a clay climbing wall (GWallFlexible / GWallFlexibleCave) against the cliff
face, facing it, as many sections high as the cliff (objlinks: the game's walls, their links and closed floor).

From the game's 13 walls: the cliff face sits at the wall's local y +20 (the back of its columns and of its front pad), the wall's origin 1-20 cm
(median 10) under the floor in front, and the floor on top 3-14 cm over its columns' top (40 n + 30); n = ceil((top floor - wall z - 50) / 40)
gives every game wall its own number of sections."""
import math
from . import project as P, zipline as Z

FACE_Y = 20.0           # the cliff face at the wall's local +Y 20
UNDER = 10.0            # the wall's origin under the floor in front of it (median of the game's walls)
TALLEST = 7             # the game's tallest wall (Area010)


def sections_for(top, z):
    return max(1, math.ceil((top - z - 50.0) / 40.0))


def plan(name, a, b):
    """a wall from the foot (a, clicked first) up to the cliff top (b): {cls, pos, yaw, n, checks: [[ok, text]], height_m} or {error}"""
    proj = P.load_json(name)
    ax, ay, az = map(float, a); bx, by, bz = map(float, b)
    dx, dy = bx - ax, by - ay
    D = math.hypot(dx, dy)
    if D < 40:
        return {'error': 'click the foot of the cliff first, then a spot on its top a little further in'}
    ux, uy = dx / D, dy / D
    fl = Z._floors_fn(name, proj)
    fa, fb = Z._near(fl(ax, ay), az), Z._near(fl(bx, by), bz)
    foot = fa[0] if fa else az
    top = fb[0] if fb else bz
    if top - foot < 30:
        return {'error': 'the second spot is not higher than the first (%d cm): click the foot first, then the top of the cliff' % round(top - foot)}
    face = None                                                       # where the ground passes half way up, going from the foot to the top
    mid = (foot + top) / 2
    t = 0.0
    while t <= D + 1e-6:
        g = Z._near(fl(ax + ux * t, ay + uy * t), top, (top - foot) / 2)
        if g and g[0] >= mid:
            face = t; break
        t += 5.0
    if face is None:
        return {'error': 'no cliff found between the two spots'}
    # square to the cliff (user 2026-12-03: "the face of the climbing wall never climbs into the object ... maybe you have to rotate it"): the face is
    # found again 60 cm left and right of the clicked line; the wall turns to face the line through those two points, so a cliff that runs at an
    # angle to your clicks no longer cuts into the wall's columns
    def face_at(off):
        px, py = ax - uy * off, ay + ux * off
        t = 0.0
        while t <= D + 120:
            g = Z._near(fl(px + ux * t, py + uy * t), top, (top - foot) / 2)
            if g and g[0] >= mid:
                return (px + ux * t, py + uy * t)
            t += 5.0
        return None
    p0 = (ax + ux * face, ay + uy * face)
    # five spots across the wall's own width (a wall is about 1 m wide): a straight line through them is the face it stands against; a rounded
    # or broken cliff there (points off that line by > 12 cm) keeps your clicked direction
    pts = [q for q in (face_at(o) for o in (-45.0, -22.5, 0.0, 22.5, 45.0)) if q]
    if len(pts) >= 4:
        mx = sum(q[0] for q in pts) / len(pts); my = sum(q[1] for q in pts) / len(pts)
        sxx = sum((q[0] - mx) ** 2 for q in pts); syy = sum((q[1] - my) ** 2 for q in pts); sxy = sum((q[0] - mx) * (q[1] - my) for q in pts)
        ang = 0.5 * math.atan2(2 * sxy, sxx - syy)                  # the line's direction (principal axis)
        tx, ty = math.cos(ang), math.sin(ang)
        resid = max(abs(-(q[0] - mx) * ty + (q[1] - my) * tx) for q in pts)
        nx, ny = ty, -tx
        if nx * ux + ny * uy < 0:
            nx, ny = -nx, -ny
        dot = nx * ux + ny * uy
        # a straight face (< 12 cm off) that really runs at an angle: > 6 deg (below that it is the navmesh edge's own noise - the game's walls
        # replanned from their own foot and top come out 0 - 2.4 deg off), < 70 deg (more is a corner)
        if resid < 12 and math.cos(math.radians(70)) < dot < math.cos(math.radians(6)):
            ux, uy = nx, ny
    ox, oy = p0[0] - ux * FACE_Y, p0[1] - uy * FACE_Y
    g = Z._near(fl(ox - ux * 60, oy - uy * 60), foot, 80.0)          # the floor in front of the wall
    z = (g[0] if g else foot) - UNDER
    yaw = math.degrees(math.atan2(-ux, uy))                          # the wall climbs along its +Y: (-sin yaw, cos yaw)
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    off = Z._near(fl(ox - 80 * sy, oy + 80 * cy), top, max(60.0, top - foot))     # where its path up ends (local y +80): the Pikmin step off there
    top_off = off[0] if off else top
    n = sections_for(top_off, z)
    slot = (proj.get('slot') or {}).get('map') or proj.get('baseMap') or ''
    cls = '/Game/Carrot4/Placeables/WorkObjects/Wall/GWallFlexibleCave.GWallFlexibleCave_C' if '/Cave/' in slot else \
          '/Game/Carrot4/Placeables/WorkObjects/Wall/GWallFlexible.GWallFlexible_C'
    W = lambda x, y: (ox + x * math.cos(math.radians(yaw)) - y * math.sin(math.radians(yaw)), oy + x * math.sin(math.radians(yaw)) + y * math.cos(math.radians(yaw)))
    checks = []
    fr = Z._near(fl(*W(0, -80)), z + UNDER, 60.0)                    # where its path up starts (the game's caves have walls on narrow ledges)
    ok = fr is not None and fr[1] != 'water'
    checks.append([ok, 'foot: ground in front of it where the Pikmin stand to build and climb' if ok else 'foot: no ground in front of it where its path up starts'])
    ok = off is not None and off[1] != 'water'
    checks.append([ok, 'top: ground right behind its top where the Pikmin climb off' if ok else 'top: no ground right behind its top edge'])
    rise = top - top_off                                              # the cliff top you clicked vs the ground right behind the wall
    ok = off is None or rise < 60
    checks.append([ok, 'the ground behind its top is flat enough to step off' if ok else
                   'the cliff is not steep here: the ground behind the wall still rises %d cm up to where you clicked - make the cliff steeper (Terrain > Shape) or draw the wall at a steeper spot' % round(rise)])
    checks.append([n <= TALLEST, '%d section%s high (%.1f m)' % (n, '' if n == 1 else 's', (40 * n + 37.5) / 100) if n <= TALLEST else
                   '%d sections high (%.1f m): taller than any wall in the game (7) - not tried yet' % (n, (40 * n + 37.5) / 100)])
    return {'cls': cls, 'pos': [round(ox, 1), round(oy, 1), round(z, 1)], 'yaw': round(yaw, 1), 'n': n, 'height_m': round((top - foot) / 100, 2), 'checks': checks}
