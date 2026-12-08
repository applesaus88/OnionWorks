"""Build check: every object you placed or moved on a game map stands on the Pikmin floor (the map's baked navmesh) at the height the game gives
its kind over it (user 2026-12-02: "do the place on navmesh for every object in the game" - the game's own copies: position = LastNavPos, on
the navmesh + a per-kind height, routes_v2.class_lift). Reads only; the build log line says how many stand right and names the others."""
import re

from . import navroute

# like the editor's entities.followsGround: helpers, volumes, water, bridges, paths, sounds, cameras do not stand on the floor
NOT_STANDING = re.compile(r'/G(OjamaBlockAir\w*|AirWall\w*|InvisibleWall\w*|NarrowSpaceBox\w*|FormationAlignBox|NavModifierVolume\w*|WaterBoxNav|DemoArea\w*|'
                          r'LookTrigger|DecoSpawner\w*|WaterBox\w*|SwampBox\w*)\.|BridgeFlexible|NavMeshTrigger|QuestArea|Sound|Spline|Camera')
TOLERANCE = 25.0                                    # cm, like the editor's play check


def _base(cls):
    for mod in ('enemies', 'treasures', 'gates'):
        try:
            m = __import__('backend.' + mod, fromlist=['CUSTOM_CLASS'])
            b = m.CUSTOM_CLASS.get(cls)
            if b:
                return b
        except Exception:
            pass
    return None


def report(proj, log):
    """{'checked', 'ok', 'off': [(name, cm)], 'noFloor'} for the placed / moved objects of a game-map project, or None for own ground"""
    map_id = proj.get('baseMap')
    if not map_id:
        return None
    from .routes_v2 import class_lift
    lift = class_lift()
    checked, ok, off, nofloor = 0, 0, [], 0
    for e in proj.get('entities') or []:
        if e.get('kind') != 'game' or not e.get('pos') or NOT_STANDING.search(e.get('cls') or ''):
            continue
        pr = e.get('props') or {}
        if pr.get('hung') or pr.get('buried') or pr.get('dropHeight'):
            continue
        o = pr.get('_orig')
        if pr.get('_source') and o and all(abs(float(a) - float(b)) < 0.5 for a, b in zip(e['pos'], o.get('pos') or [])):
            continue                                                    # the game's own, where the game put it
        cls = e['cls']
        up = lift.get(cls, lift.get(_base(cls) or '', 0))
        x, y, z = (float(v) for v in e['pos'])
        f = navroute.floor_kind_z(map_id, x, y, z - up, 250.0, ('walk', 'closed', 'object', 'water'))
        checked += 1
        if f is None:
            nofloor += 1
            continue
        d = z - (f + up)
        if abs(d) <= TOLERANCE:
            ok += 1
        else:
            off.append((e.get('name') or cls.split('.')[-1], round(d)))
    if checked:
        log('  [navmesh] %d placed / moved objects: %d on the Pikmin floor at their kind\'s game height%s%s' % (
            checked, ok, (', %d with no Pikmin floor under them (ledges, water, off the map)' % nofloor) if nofloor else '',
            (', %d NOT: %s' % (len(off), ', '.join('%s %+d cm' % t for t in off[:12]) + (' ...' if len(off) > 12 else ''))) if off else ''))
    return {'checked': checked, 'ok': ok, 'off': off, 'noFloor': nofloor}
