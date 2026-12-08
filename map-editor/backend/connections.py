"""How the objects of a map are connected, in plain words, for the 3D lines and the inspector's Connections panel.

Read from the objects' own data (see memory / PROGRESS 2026-10-18 for the game rules):
  - switches / buttons / pressure plates <-> gates, moving walkways, fans, water: the same "Switch id"
  - tunnels (warp): both ends share a "Warp id"
  - path blockers (NavMeshTriggerComponent.OpenRule): Enter = opens when the leader walks into its box; Clear = opens when what is inside its
    box is gone (GNavMeshTriggerClear); Link = opens with the object whose "Nav-mesh trigger id" equals its id (sprinklers)
  - cave entrances / exits / holes: "Goes to level" (+ sub level, arrival portal)
  - enemies that walk a path: "Path name" <-> the enemy path object

  connections(project, proj) -> {'links': [{a, b, kind, label}], 'info': {entity id: [{text, other, kind}]}, 'fields': {entity id: {role: field}}}
  field = {sec, part, off, type, old, value} of a link field, so the editor can change it like any other parameter (props.blobEdits)
"""
import math
import re

from . import params as PA

LINKABLE = re.compile(r'/GOta|/GSurvivor|SlopeBoth|BridgeFlexible|TanebiStation|Trampoline|Mizunuki|WallFlexible|BridgeStation|Valve|Camp|YBox|XBox|TriggerDoor|Switch|PressFloor|Conveyor|Circulator|Tunnel|WarpCarry|HappyDoor|WaterBox|SwampBox|Sprinkler|NavMeshTrigger|'
                      r'DownPortal|DungeonExit|ExtraCavePortal|MadoriRuins|MadoriPoko|MadoriArena|Portal|GSpline|'
                      r'/G(KumaChappy|Patroller|HageDamagumo|DamagumoCannon|Futakuchi\w*|YukiFutakuchi\w*|AmeBozu\w*|DodoroEgg|PanModoki\w*)\.')   # enemies that walk a path by its name
BUTTONS = re.compile(r'/GSwitch|/GPressFloor')
ROLE = (('Valve id', 'valve'), ('Pieces per section (multiplier)', 'ppp'), ('Pieces already put in', 'pput'), ('Starts unlit', 'unlit'), ('Water range', 'wrange'), ('Switch id', 'switch'), ('Water switch id', 'switch'), ('Water box id', 'switch'), ('Water level change distance', 'wdist'), ('Warp id', 'warp'), ('Path blocker id', 'blocker'),
        ('Nav-mesh trigger id', 'navlink'), ('Goes to level', 'level'), ('Goes to sub level', 'sublevel'), ('Arrives at portal id', 'arrive'),
        ('Portal number', 'portalno'), ('Portal type', 'portaltype'), ('Path name', 'path'), ('Overlap box extent X', 'bx'),
        ('Overlap box extent Y', 'by'), ('Overlap box extent Z', 'bz'),
        ('Lands at 1 (offset) X', 'lx'), ('Lands at 1 (offset) Y', 'ly'), ('Lands at 1 (offset) Z', 'lz'), ('Safe radius', 'safe'),
        ('Nav link right end X', 'fx'), ('Nav link right end Y', 'fy'), ('Nav link right end Z', 'fz'),
        ('Bounce landing spot 1 X', 't1x'), ('Bounce landing spot 1 Y', 't1y'), ('Bounce landing spot 1 Z', 't1z'),     # bouncy mushroom / trampolines (world spots)
        ('Bounce landing spot 2 X', 't2x'), ('Bounce landing spot 2 Y', 't2y'), ('Bounce landing spot 2 Z', 't2z'),
        ('Max Ice Pikmin', 'ice'),                                                    # water / mud: Ice Pikmin it takes to freeze (WaterCarrotTriggerComponent.MaxIcePikmins)
        ('Pieces in the pile', 'parts'),
        ('Path search radius', 'prad'),                                                    # Armored Cannon Larva: how far it looks for its boulder path
        ('Sections to build', 'secs'), ('Path end (offset) X', 'bex'), ('Path end (offset) Y', 'bey'), ('Path end (offset) Z', 'bez'),    # clay bridges
        ('Path start (offset) Y', 'bsy'),
        ('Push point 2 position X', 'px'), ('Push point 2 position Y', 'py'), ('Push point 2 position Z', 'pz'),          # boxes (GXBox): a straight 2-point push line,
        ('Push point 1 arrive tangent X', 'tax'), ('Push point 1 arrive tangent Y', 'tay'), ('Push point 1 arrive tangent Z', 'taz'),   # point 1's tangents = point 2 in all 5 game boxes
        ('Stuck in a wall', 'stuck'), ('Goes to its landing spot when it falls', 'fallmove'), ('Landing turn X', 'fqx'), ('Landing turn Y', 'fqy'),    # treasures stuck in a wall
        ('Landing turn Z', 'fqz'), ('Landing turn W', 'fqw'), ('Landing spot X', 'fpx'), ('Landing spot Y', 'fpy'), ('Landing spot Z', 'fpz'),
        ('Rush event: falls with', 'crecv'), ('Rush event: frees', 'csend'),
        ('Hide time min', 'hmin'), ('Hide time max', 'hmax'), ('Walk type', 'walk'),          # Waterwraith (AmeBozu): hidden this long, then it drops in; 1 path / 4 chase
        ('Push point 1 leave tangent X', 'tlx'), ('Push point 1 leave tangent Y', 'tly'), ('Push point 1 leave tangent Z', 'tlz'))
_ZONES = {}
NOT_INSIDE = re.compile(r'NavMeshTrigger|AirWall|InvisibleWall|NarrowSpaceBox|QuestAreaBox|DemoAreaBox|LookTrigger|FormationAlignBox|NavModifier|Sound|WaterBoxNav')


_SPLINE_YAW = {}


def _spline_yaw(cls):
    """the yaw (degrees) the blueprint gives its Spline part (a box's push line); 0 when it has none"""
    if cls not in _SPLINE_YAW:
        try:
            from . import library
            _, rot, _ = library._comp_transform(cls, 'Spline_GEN_VARIABLE')
            _SPLINE_YAW[cls] = float((rot or {}).get('Yaw', 0.0))
        except Exception:
            _SPLINE_YAW[cls] = 0.0
    return _SPLINE_YAW[cls]


def _empty(v):
    return v in (None, '', 'None', 'null')


def _fields(project, e):
    """{role: field dict} of the link fields of one object"""
    try:
        d = PA.describe(project, e)
    except Exception:
        return {}
    out = {}
    for b in d.get('blocks', []):
        for f in b.get('fields', []):
            lab = f.get('label') or ''
            for pre, role in ROLE:
                if lab.startswith(pre) and role not in out and (role != 'ice' or lab == pre):     # not 'Max Ice Pikmin after freezing' (AI Dynamic)
                    v = f['edited'] if f.get('edited') is not None else f.get('value')
                    out[role] = {'sec': b.get('sec'), 'part': b.get('part'), 'off': f.get('off'), 'type': f.get('type'), 'old': f.get('old'),
                                 'value': v, 'label': lab, 'choices': f.get('choices')}
    return out


def _inside(blocker, e, ext):
    """is the object's position inside the blocker's overlap box (half extents, turned with the blocker, scaled)"""
    sc = blocker.get('scale') or [1, 1, 1]
    dx, dy, dz = (e['pos'][i] - blocker['pos'][i] for i in range(3))
    a = math.radians(blocker.get('yaw') or 0)
    lx = dx * math.cos(a) + dy * math.sin(a)
    ly = -dx * math.sin(a) + dy * math.cos(a)
    m = 40.0                                                   # objects stand on the box edge often: a small margin
    return abs(lx) <= ext[0] * abs(sc[0]) + m and abs(ly) <= ext[1] * abs(sc[1]) + m and abs(dz) <= ext[2] * abs(sc[2]) + m + 60


def _own_levels(project):
    """{game slot base: 'My Map (your map)'} for the own maps of the project's hack (S74: an entrance into your level says your level's name)"""
    try:
        from . import hacks as H
        hk = H.hack_of(project)
        if not hk:
            return {}
        return {(m.get('newLevel') or m['slot'].split('/')[-1]): (m.get('menuName') or m['name']) + (' (your new level)' if m.get('newLevel') else ' (your map)')
                for m in H.info(hk)['members'] if m.get('slot') and (m.get('newLevel') or not m.get('edit')) and not m.get('data') and m['name'] != project}
    except Exception:
        return {}


def _map_name(level, names):
    if _empty(level):
        return None
    base = str(level).split('/')[-1]
    for mid, nm in names.items():
        if mid.split('/')[-1] == base:
            return nm
    return base


# paper bag types: (front of the bag to the ledge edge along its push direction, height of the bag above the floor below), cm - medians of every
# game bag (30 in all maps, 2026-10-22); the bag stands ~46 cm above its own floor, so the ledge is ~60 cm (big) / ~45 cm (small) high
_LEDGE = {'GYBox_C': (280.0, 107.0), 'GYBoxAnother_C': (270.0, 107.0), 'GYBoxSmall_C': (305.0, 90.0), 'GYBoxSmallAnother_C': (300.0, 91.0)}
_STAND = 46.0


def _own_floor(project, proj):
    """floor_z(x, y, near_z, within) on a project's own ground (its heightfield; one floor per point), the shape NR.floor_z has on game maps"""
    import numpy as np
    from . import project as P
    t = proj['terrain']; n, cell, (ox, oy) = t['n'], float(t['cell']), t['origin']
    h = P.load_height(project)

    def fz(_map, x, y, near_z, within=150.0):
        fj, fi = (x - ox) / cell, (y - oy) / cell
        if not (0 <= fi < n - 1 and 0 <= fj < n - 1):
            return None
        i, j = int(fi), int(fj); tx, ty = fi - i, fj - j
        z = float(h[i, j] * (1 - tx) * (1 - ty) + h[i, j + 1] * ty * (1 - tx) + h[i + 1, j] * tx * (1 - ty) + h[i + 1, j + 1] * tx * ty)
        return z if z <= near_z + 1 and near_z - z <= within else None
    return fz


def _ledge(map_id, e, led, floor_z=None):
    """the ledge in front of a paper bag on a game map: {edge, edgeWant, height, heightWant, fit: [x, y, z] or None, fall: {scale, z} or None}.
    The fall animation scales with the bag's height (Size Z): a taller bag falls further (user 2026-10-22: "make it so it can fix the bag from
    edge length") - 'fall' is the height that makes it land on this ledge's floor."""
    from . import navroute as NR
    fz = floor_z or NR.floor_z
    x, y, z = (float(v) for v in e['pos'])
    sz = float((e.get('scale') or [1, 1, 1])[2] or 1)
    a = math.radians(e.get('yaw') or 0)
    fx, fy = -math.sin(a), math.cos(a)                      # the bag's +Y: the way it is pushed
    f0 = fz(map_id, x, y, z + 30, 150)
    if f0 is None:
        return None
    prof = [fz(map_id, x + fx * d, y + fy * d, z + 30, 400) for d in range(0, 600, 10)]
    edge = None
    for i in range(len(prof) - 2):
        if all(p is not None and p < f0 - 25 for p in prof[i:i + 3]):
            edge = i * 10; break
    out = {'edge': edge, 'edgeWant': led[0], 'height': None, 'heightWant': round((led[1] - _STAND) * sz), 'fit': None, 'fall': None, 'scaleZ': sz}
    if edge is None:
        return out
    low = sorted(p for p in prof[edge // 10 + 5: edge // 10 + 16] if p is not None)
    if low:
        out['height'] = round(f0 - low[len(low) // 2])
        k = max(0.05, out['height'] / (led[1] - _STAND))
        out['fall'] = {'scale': round(k, 3), 'z': round(f0 + _STAND * k, 1)}
    s = edge - led[0]                                       # slide it so its front is where the game's bags are
    nx, ny = x + fx * s, y + fy * s
    nf = fz(map_id, nx, ny, z + 30, 150)
    out['fit'] = [round(nx, 1), round(ny, 1), round((nf if nf is not None else f0) + _STAND * sz, 1)]
    return out


_OWNF = {}


def connections(project, proj):
    from .routes_v2 import _map_names
    ents = [e for e in proj.get('entities', []) if e.get('kind') == 'game' and e.get('cls')]
    rel = [e for e in ents if LINKABLE.search(e['cls'])]
    F = {e['id']: _fields(project, e) for e in rel}
    byid = {e['id']: e for e in ents}
    names = None
    links, info = [], {}

    def say(eid, text, other=None, kind='info'):
        info.setdefault(eid, []).append({'text': text, 'other': other, 'kind': kind})

    def nm(eid):
        return byid[eid].get('name') or byid[eid]['cls'].split('.')[-1]

    # switches: buttons -> what they work; without a button every member is linked to the next
    groups = {}
    for eid, f in F.items():
        s = f.get('switch')
        if s and not _empty(s['value']) and not byid[eid]['cls'].endswith('/GTriggerDoor.GTriggerDoor_C'):     # S94: numbered gates count, their 'switch00' links nothing
            groups.setdefault(str(s['value']), []).append(eid)
    for sid, mem in groups.items():
        btn = [m for m in mem if BUTTONS.search(byid[m]['cls']) or '/GMizunuki' in byid[m]['cls']]     # drain plugs work their water like a button (2026-12-05)
        oth = [m for m in mem if m not in btn]
        pairs = [(b, o) for b in btn for o in oth] if btn and oth else list(zip(mem, mem[1:]))
        for a, b in pairs:
            links.append({'a': a, 'b': b, 'kind': 'switch', 'label': sid})
            if '/GMizunuki' in byid[a]['cls']:
                say(a, 'Drains: %s (when the plug is destroyed)' % nm(b), b, 'switch'); say(b, 'Drained by: %s' % nm(a), a, 'switch')
            else:
                say(a, 'Works: %s' % nm(b), b, 'switch'); say(b, 'Worked by: %s' % nm(a), a, 'switch')
        if len(mem) == 1 and not (BUTTONS.search(byid[mem[0]]['cls']) or SWITCH_GATE.search(byid[mem[0]]['cls']) or byid[mem[0]]['cls'].endswith('/GTriggerDoor.GTriggerDoor_C')):   # buttons / switch gates: the Partners line says it; numbered gates count (S94)
            if re.search(r'/G(Circulator|Conveyor)', byid[mem[0]]['cls']):     # S93: fans / walkways also run by themselves in the game (no button)
                say(mem[0], 'Runs by itself (no button) - add a button below if you want to turn it on and off', None, 'info')
            else:
                say(mem[0], 'No other object in this map shares its switch id "%s" - use "Connect to…" to link a gate, walkway or fan' % sid, None, 'warn')
    # valves -> sprinklers (the valve turns the sprinkler OFF - user 2026-12-05; the sprinkler's path blocker opens then): the sprinkler's "Valve id" is the valve's own id (all game sprinklers; a sprinkler has no switch id, so no button)
    valves = {}
    for eid, f in F.items():
        v = f.get('valve')
        if v and not _empty(v['value']):
            valves.setdefault(str(v['value']), []).append(eid)
    for vid, mem in valves.items():
        vs = [m for m in mem if '/GValve' in byid[m]['cls']]
        sp = [m for m in mem if m not in vs]
        for a in vs:
            for b in sp:
                links.append({'a': a, 'b': b, 'kind': 'valve', 'label': vid})
                say(a, 'Turns off: %s (when the Pikmin finish the valve)' % nm(b), b, 'valve'); say(b, 'Turned off by: %s' % nm(a), a, 'valve')
        if vs and not sp:
            say(vs[0], 'No sprinkler uses this valve yet - use "Connect to… (sprinkler)"', None, 'warn')
        if sp and not vs:
            for b in sp:
                say(b, 'No valve turns it off yet (valve id "%s"): it sprays all the time - use "Connect to… (valve)". Sprinklers only stop with a valve, not with a button.' % vid, None, 'warn')
    # tunnels
    warps = {}
    for eid, f in F.items():
        w = f.get('warp')
        if w and not _empty(w['value']):
            warps.setdefault(str(w['value']), []).append(eid)
    for wid, mem in warps.items():
        for a, b in zip(mem, mem[1:]):
            links.append({'a': a, 'b': b, 'kind': 'warp', 'label': wid})
            say(a, 'Tunnel to: %s' % nm(b), b, 'warp'); say(b, 'Tunnel to: %s' % nm(a), a, 'warp')
        if len(mem) == 1:
            say(mem[0], 'This tunnel has no other end yet', None, 'warn')
    # path blockers
    for eid, f in F.items():
        e = byid[eid]
        if 'NavMeshTrigger' not in e['cls']:
            continue
        if 'LinkForSplash' in e['cls']:
            bid = (f.get('blocker') or {}).get('value')
            for oid, g in F.items():
                if oid != eid and not _empty(bid) and (g.get('navlink') or {}).get('value') == bid:
                    links.append({'a': oid, 'b': eid, 'kind': 'opens', 'label': str(bid)})
                    say(eid, 'Opens when %s works' % nm(oid), oid, 'opens'); say(oid, 'Opens a path when it works', eid, 'opens')
            continue
        if 'Clear' in e['cls']:
            ext = [abs(float((f.get(k) or {}).get('value') or 0)) for k in ('bx', 'by', 'bz')]     # abs: one game opener (Area003 Objects 68, its crystal) has a negative box size
            inside = [o for o in ents if o['id'] != eid and not NOT_INSIDE.search(o['cls']) and _inside(e, o, ext)]
            for o in inside:
                links.append({'a': o['id'], 'b': eid, 'kind': 'opens', 'label': ''})
                say(eid, 'Opens when this is gone: %s' % nm(o['id']), o['id'], 'opens'); say(o['id'], 'When it is gone, a path opens', eid, 'opens')
            if not inside:
                say(eid, 'Opens when what is inside its box is gone - there is nothing inside yet: add what it waits for (a gate, bag or rock)', None, 'warn')
        else:
            say(eid, 'Opens when the leader walks into its box (one-way: the Pikmin can follow after that)', None, 'info')
    # portals
    own = None
    for eid, f in F.items():
        lv = (f.get('level') or {}).get('value')
        if _empty(lv):
            continue
        names = names or _map_names(None, None, None)
        if own is None:
            own = _own_levels(project)
        sub = (f.get('sublevel') or {}).get('value')
        txt = 'Leads to: %s' % (own.get(str(lv)) or _map_name(lv, names))
        if not _empty(sub) and sub != lv:
            txt += ' (%s)' % (_map_name(sub, names) or sub)
        say(eid, txt, None, 'leads')
    # paper bags / boxes: where the Pikmin push them and where they land (offsets are in the bag's own frame, turned by its yaw)
    moves = {}
    for eid, f in F.items():
        e = byid[eid]
        bag = '/GYBox' in e['cls']
        if 'px' not in f and not (bag and 'lx' in f):
            continue
        a = math.radians(e.get('yaw') or 0)
        sc = e.get('scale') or [1, 1, 1]

        def world(x, y, z):
            return [e['pos'][0] + x * math.cos(a) - y * math.sin(a), e['pos'][1] + x * math.sin(a) + y * math.cos(a), e['pos'][2] + z]
        if bag:                                      # a paper bag goes straight ahead (its +Y, where its path leads) by its type's GoalDist, then drops off the ledge
            from . import classtweaks
            try:
                gd = float(classtweaks.value(proj, e['cls'], 'pushDist') or 115)
            except Exception:
                gd = 115.0
            p = [0.0, gd, 0.0]
            mv = {'to': world(*p), 'goal': gd}
            # (user 2026-10-22: every bag type slides off the ledge and lies on the floor below like the others - no standing cube bag any more)
        else:
            # a box's push line is its Spline part, which the blueprint turns by its own yaw (GXBoxBase: Spline_GEN_VARIABLE Yaw 90; user 2026-11-16
            # screenshot: the orange box pointed west, the game pushes it north): the points are in that part's frame
            sy = _spline_yaw(e['cls'])
            a2 = a + math.radians(sy)
            p = [float(f[k]['value'] or 0) for k in ('px', 'py', 'pz')]
            mv = {'to': [e['pos'][0] + p[0] * math.cos(a2) - p[1] * math.sin(a2), e['pos'][1] + p[0] * math.sin(a2) + p[1] * math.cos(a2), e['pos'][2] + p[2]], 'frameYaw': sy}
        dist = math.hypot(p[0], p[1])
        txt = 'Pikmin push it %.1f m' % (dist / 100.0)
        if 'lx' in f:
            l = [float(f[k]['value'] or 0) for k in ('lx', 'ly', 'lz')]
            mv['land'] = world(*l)
            txt = (('Pikmin push it %.1f m straight ahead, then it drops off the ledge (standing up); the Pikmin path over it ends %.1f m from where it stood' % (dist / 100.0, math.hypot(l[0], l[1]) / 100.0))
                   if mv.get('upright') else 'It lies on its side. Pikmin push it %.1f m forward: it slides off the edge and lies flat on the ground below (see-through bag); the Pikmin path down it ends %.1f m from where it was' % (dist / 100.0, math.hypot(l[0], l[1]) / 100.0))
        if '/GYBox' in e['cls']:                     # its own blocking zone + the path it makes: part of every bag in the game (blueprint)
            try:
                from . import assembly
                z = _ZONES.get(e['cls']) or _ZONES.setdefault(e['cls'], assembly.bag_zones(e['cls']))
                mv['zones'] = [{'center': world(*b['center']), 'extent': b['extent'], 'yaw': e.get('yaw') or 0} for b in z['boxes']]
                bx = {b['name']: b for b in z['boxes']}
                if not mv.get('upright') and 'Nav_BoxFrom' in bx and 'Nav_BoxTo' in bx:
                    # where the bag LIES after it is pushed over (user 2026-10-20 screenshot: the copy 4.6 m away was wrong): it tips forward from its foot and lies
                    # as a ramp over its two 'closed until fallen' boxes (= the game's baked NavArea_ObstacleOff floor: 0 .. 3.8 m ahead, 0.5 - 0.9 m lower)
                    f0, t0 = bx['Nav_BoxFrom'], bx['Nav_BoxTo']
                    # (user 2026-10-22: "the bag is still not far enough") it slides further when "Push distance" is longer than the game's 115 cm, and its
                    # far end reaches the end of the Pikmin path down it (the game's own bags: 0.8 m past the boxes) - the Pikmin walk down the bag to there
                    end = t0['center'][1] + t0['extent'][1]
                    s = gd - 115.0
                    if 'lx' in f:
                        s = max(s, l[1] - end)
                    mv['lie'] = [world(0, f0['center'][1] - f0['extent'][1] + s, f0['center'][2]), world(0, end + s, l[2] if 'lx' in f else t0['center'][2])]
                # (user 2026-10-22 screenshot: "just place the orange bag in the part that is marked in red ... and remember that offset") the fallen bag
                # lies in its own lower red zone (Nav_BoxTo; the cube bag has only Nav_BoxFrom): a fixed offset in the bag's frame, moved on by a longer push
                lz = bx.get('Nav_BoxTo') or bx.get('Nav_BoxFrom')
                if lz:
                    try:
                        g0 = float((classtweaks.info(e['cls'], 'pushDist') or {}).get('value') or gd)
                    except Exception:
                        g0 = gd
                    sh = max(0.0, gd - g0)
                    c, k = lz['center'], float(sc[2] or 1)          # a taller bag (Size Z): its fall reaches further down
                    mv['lieAt'] = world(c[0], c[1] + sh, (c[2] - lz['extent'][2]) * k) + [e['pos'][2] + (c[2] + lz['extent'][2]) * k]
                # the fall itself is the bag's animation: the same drop for every bag of a type (user 2026-10-22 in the game: "a bag I pushed didn't fall
                # to the ground ... it also didn't land directly next to the wall"). Measured on all 30 game bags: the front of the bag is a fixed distance
                # from the edge and the floor below a fixed height under it. The editor checks your bag's ledge and can slide it into place.
                led = _LEDGE.get(e['cls'].split('.')[-1])
                base = proj.get('baseMap')
                if led and (base or proj.get('terrain')):
                    # (user 2026-10-27 screenshot: the fallen bag lay half inside the wall on an own map) the ledge check and "Fit it to the
                    # ledge" only measured the game's baked floor of a game-map edit; on your own ground they measure your heightfield
                    try:
                        if not base:
                            from . import project as P_
                            key = (project, P_.file_path(project, 'terrain/height.f32').stat().st_mtime)      # sculpted + saved: measured again
                            if key not in _OWNF:
                                _OWNF.clear(); _OWNF[key] = _own_floor(project, proj)
                        mv['ledge'] = _ledge(base, e, led, None if base else _OWNF[key])
                        mv['lieFloor'] = e['pos'][2] - led[1] * float(sc[2] or 1)
                    except Exception:
                        pass
                if z['link']:
                    mv['path'] = [world(*z['link']['left']), mv.get('land') or world(*z['link']['right'])]
            except Exception:
                pass
        if 'tax' in f:                               # a box: pushed along its line to the end, no fall
            mv['box'] = True
            txt = 'Pikmin push it %.1f m along the ground to the end of its line' % (dist / 100.0)
        mv['ref'] = [e['pos'][0], e['pos'][1], e['pos'][2], float(e.get('yaw') or 0)]     # the pose this was worked out for (the editor re-anchors it)
        moves[eid] = mv
        say(eid, txt + (' (orange arrow; see-through box = where it ends up)' if mv.get('box') else ' (orange arrow = the way it goes; turn the bag to change the direction)'), None, 'moves')
        if mv.get('zones'):
            say(eid, 'Built into the bag (nothing else to place): Pikmin cannot walk the red zone until it has fallen, then they walk the green path ' +
                ('over it to the other side' if mv.get('upright') else 'down to where it landed'), None, 'info')
    # fans: where the blown Pikmin land (the end of the fan's own nav link, an offset in its own frame like the bags'; user 2026-10-20)
    blows = {}
    for eid, f in F.items():
        e = byid[eid]
        if 'fx' not in f or 'Circulator' not in e['cls']:
            continue
        a = math.radians(e.get('yaw') or 0)
        o = [float(f[k]['value'] or 0) for k in ('fx', 'fy', 'fz')]
        land = [e['pos'][0] + o[0] * math.cos(a) - o[1] * math.sin(a), e['pos'][1] + o[0] * math.sin(a) + o[1] * math.cos(a), e['pos'][2] + o[2]]
        blows[eid] = {'land': land, 'off': o}
        say(eid, 'Blows the Pikmin to the spot %.1f m away%s (blue arc) - "Pick where the Pikmin land" moves it' % (
            math.hypot(o[0], o[1]) / 100.0, (' and %.1f m %s' % (abs(o[2]) / 100.0, 'up' if o[2] > 0 else 'down')) if abs(o[2]) > 30 else ''), None, 'moves')
    # bouncy mushroom / trampolines: the two landing spots (world positions in the object's own data; user 2026-12-05 "Make me able to edit to where
    # the mushroom and trampoline bounces you. Also show me it in the editor, just like the fan")
    bounces = {}
    for eid, f in F.items():
        e = byid[eid]
        if 't2z' not in f or '/GTrampoline' not in e['cls']:
            continue
        sp = [[float(f[k + c]['value'] or 0) for c in 'xyz'] for k in ('t1', 't2')]
        one = math.dist(sp[0], sp[1]) < 5 or 'TrampolineOneway' in e['cls']       # one way: one spot (some game copies keep two 25 cm apart)
        bounces[eid] = {'spots': sp, 'same': one}
        d = [math.hypot(s[0] - e['pos'][0], s[1] - e['pos'][1]) / 100.0 for s in sp]
        say(eid, ('Bounces everyone to one spot %.1f m away (pink arc)' % d[0]) if one else
            ('Bounces on to one of two spots (pink arcs, %.1f m and %.1f m away): the one in the direction you come from' % (d[0], d[1])), None, 'moves')
    # geysers: where they send the Captain and Pikmin (user 2026-12-03: game geysers had no line, only ones with a spot picked by hand). A picked
    # spot is props.linkB (drawn by the editor); otherwise the game's own landing: 3 floats in the geyser's AI static data (placements.geyser_landing)
    geysers = {}
    for e in ents:
        if '/GGeyser' not in e['cls'] or ((e.get('props') or {}).get('linkB')):
            continue
        try:
            from . import placements as PL
            off = PL.geyser_landing(project, e)
        except Exception:
            off = None
        if off:
            geysers[e['id']] = {'off': off}
    # clay bridges: the game builds them from N sections (NeedColumnNum), always this long whatever the object's stretch: 40 cm a section + 160
    bridges = {}
    for eid, f in F.items():
        e = byid[eid]
        if 'secs' not in f or 'bey' not in f or 'BridgeFlexible' not in e['cls']:
            continue
        a = math.radians(e.get('yaw') or 0)
        n = int((e.get('props') or {}).get('_bridgeN') or f['secs']['value'] or 0)      # S89: the editor's length (Draw a bridge, Length) ahead of the saved value

        def wb(x, y, z):
            return [e['pos'][0] + x * math.cos(a) - y * math.sin(a), e['pos'][1] + x * math.sin(a) + y * math.cos(a), e['pos'][2] + z]
        y1 = 40.0 * n + 160 if (e.get('props') or {}).get('_bridgeN') else float(f['bey']['value'] or 0)      # every game bridge: path end Y = 40 x sections + 160
        bfloor = None
        if proj.get('baseMap'):                  # every game bridge starts 13-29 cm (23 on average) below the Pikmin floor under it (17 bridges measured)
            try:
                from . import navroute
                bfloor = navroute.floor_z(proj['baseMap'], e['pos'][0], e['pos'][1], e['pos'][2] + 23)
            except Exception:
                bfloor = None
        reach = None
        o = (e.get('props') or {}).get('_orig')
        from .placements import is_copy
        home = o and not is_copy(e) and math.dist(o['pos'][:2], e['pos'][:2]) < 5 and abs(float(o.get('yaw') or 0) - float(e.get('yaw') or 0)) < 0.5
        if proj.get('baseMap') and not home:     # where it reaches open floor on the other side (the snap); a game bridge on its own spot is right already
            # (and the game's baked 'closed until built' floor there would look like part of the gap)
            try:
                from . import navroute
                reach = navroute.bridge_reach(proj['baseMap'], e['pos'][0], e['pos'][1], e.get('yaw') or 0, e['pos'][2], -float((e.get('tilt') or [0, 0])[1] or 0))      # its own slope (+ = far end up)
            except Exception as ex:
                reach = {'none': str(ex)[:80]}
        snap = None
        if proj.get('baseMap') and not home:     # the closest open (blue) floor to its start, behind it rather than over the gap
            try:
                from . import navroute
                ya = math.radians(e.get('yaw') or 0)
                snap = navroute.nearest_walk(proj['baseMap'], e['pos'][0], e['pos'][1], e['pos'][2] + 23, 300.0, (-math.sin(ya), math.cos(ya)))
            except Exception:
                snap = None
        bridges[eid] = {'floor': bfloor, 'reach': reach, 'snap': snap, 'n': n, 'start': wb(0, float(f['bsy']['value'] or -175) if 'bsy' in f else -175, 0), 'end': wb(0, y1, float(f['bez']['value'] or 0) if 'bez' in f else 0)}
        say(eid, 'Pikmin build it from %d sections out of raw material (%.1f m across, the see-through outline); the Pikmin fetch the parts from the ship' % (n, y1 / 100.0), None, 'moves')
        sc = e.get('scale') or [1, 1, 1]
        if any(abs(float(v) - 1) > 0.01 for v in sc):
            say(eid, 'It is stretched: the game builds whole sections (now %d) - click it and the stretch turns into sections' % n, None, 'warn')
        tl = e.get('tilt') or [0, 0]
        if abs(float(tl[0])) > 0.5:
            say(eid, 'It leans sideways (%.1f degrees): the game\'s own bridges never do - set "Tilt forward / back" to 0' % float(tl[0]), None, 'warn')
    # S94: a numbered gate (GTriggerDoor; S93 called it 'Pikmin work it open' - wrong): it counts down the creatures of its list inside its counting box
    gates = {}
    for e in ents:
        if e['cls'].endswith('/GTriggerDoor.GTriggerDoor_C'):
            try:
                from . import numgate
                gi = numgate.info(project, proj, e)
                gates[e['id']] = gi
                what = ', '.join(gi['names'].get(c, c) for c in gi['settings']['cids']) or 'nothing yet'
                say(e['id'], 'Numbered gate: shows %d - it counts down as the %s inside its box (dashed) are defeated / collected, and opens at 0. Nothing to link.' % (gi['number'], what), None, 'moves')
            except Exception:
                pass
    # landing spots that open when the creatures of their list inside their box are defeated (2026-12-03, campguard.py)
    camps = {}
    for e in ents:
        if '/Camp/' not in e['cls']:
            continue
        try:
            from . import campguard
            ci = campguard.info(project, proj, e)
            if ci.get('error') or not ci['settings']['cids']:
                continue
            camps[e['id']] = ci
            byid2 = {x.get('id'): x for x in proj.get('entities', [])}
            who = [byid2[i] for i in (ci['picked'] if ci['picked'] is not None else [c['id'] for c in ci['counted']]) if i in byid2]
            say(e['id'], 'This base unlocks when these are defeated: %s' % (', '.join(x.get('name') or '?' for x in who) or 'none in the map'), None, 'moves')
            for x in who:
                say(x['id'], 'Guards a base: %s unlocks when this is defeated' % e['name'], e['id'], 'moves')
        except Exception:
            pass
    # climbing walls (S88): the Pikmin build them N sections high (40 cm each); the build gives them the game's two paths (up + down) and closed
    # floor as high as that (objlinks.wall_links / wall_rects)
    walls = {}
    for eid, f in F.items():
        e = byid[eid]
        if 'secs' not in f or 'WallFlexible' not in e['cls']:
            continue
        n = int((e.get('props') or {}).get('_wallN') or f['secs']['value'] or 0) or 1      # the editor's Height (the build writes it), else its own value
        a = math.radians(e.get('yaw') or 0)
        wb = lambda x, y, z: [e['pos'][0] + x * math.cos(a) - y * math.sin(a), e['pos'][1] + x * math.sin(a) + y * math.cos(a), e['pos'][2] + z]
        top = None
        try:
            from . import zipline
            fl = walls.get('_fl') or zipline._floors_fn(project, proj); walls['_fl'] = fl
            want = e['pos'][2] + 40 * n + 40                 # the floor up there: the nearest one above its foot (S92: also when the wall is far too low / high)
            up = [z for z, _ in fl(*wb(0, 100, 0)[:2]) if z > e['pos'][2] + 40]
            top = min(up, key=lambda z: abs(z - want)) if up and min(abs(z - want) for z in up) < 600 else None
        except Exception:
            top = None
        walls[eid] = {'n': n, 'foot': wb(0, -80, 0), 'top': wb(0, 80, 40 * n + 37.5), 'topFloor': top}
        say(eid, 'Pikmin build it %d section%s high (%.1f m, 40 cm each) with raw material from the ship, then climb it up and down' % (n, '' if n == 1 else 's', (40 * n + 37.5) / 100.0), None, 'moves')
        # (the 'Its top is N cm lower / higher than the floor up there' warning was removed: user 2026-12-07 "remove the climbing wall connections check")
    walls.pop('_fl', None)
    # raw material (user 2026-10-20: "it is Pikmin 4, they get the bridge parts from the ship"): a parts pile is not tied to a bridge - Pikmin carry its
    # parts to the ship, and bridges / climbing walls are built with parts fetched from the ship (the base). So: the map's total, and a walk test from the base
    piles = [(eid, int(f['parts']['value'] or 0)) for eid, f in F.items() if 'BridgeStation' in byid[eid]['cls'] and 'parts' in f]
    total = sum(n for _, n in piles)
    builds = [eid for eid, f in F.items() if 'secs' in f and re.search('BridgeFlexible|WallFlexible', byid[eid]['cls'])]
    for eid, n in piles:
        say(eid, 'Raw material: Pikmin carry its %d parts to the ship. Clay bridges and climbing walls are built with parts the Pikmin fetch from the ship (this map: %d piles, %d parts in all)' % (n, len(piles), total), None, 'info')
    for eid in builds:
        say(eid, 'Built with raw material from the ship: the Pikmin walk from your base to it with the parts (this map: %d parts in %d piles for %d bridges / climbing walls)' % (total, len(piles), len(builds)), None, 'info')
    # warp triggers: where they take the Captain (and Oatchi, and the Pikmin close by) - a step up, into a pipe, through a hole ...
    warp_targets = {}
    for e in ents:
        if not re.search(r'/GWarpTrigger(LinkObj)?\.', e.get('cls') or ''):
            continue
        try:
            d = PA.describe(project, e)
        except Exception:
            continue
        for b in d.get('blocks', []):
            if b.get('sec') != 'WarpTrigger':
                continue
            fl = {f['label']: f for f in b.get('fields', []) if f.get('label')}
            tg = []
            for i in range(1, 9):
                xs = [fl.get('Takes you to %d %s' % (i, a)) for a in 'XYZ']
                if not all(xs):
                    break
                tg.append({'pos': [float(x['edited'] if x.get('edited') is not None else x['value']) for x in xs],
                           'fields': [{'sec': b.get('sec'), 'part': b.get('part'), 'off': x['off'], 'type': x['type'], 'old': x.get('old'), 'value': x['value']} for x in xs]})
            if tg:
                warp_targets[e['id']] = tg
                dist = math.dist(e['pos'], tg[0]['pos'])
                say(e['id'], 'Takes the Captain (with Oatchi and the Pikmin close by) to the spot %.1f m away%s (purple arrow). Walk in%s.' % (
                    dist / 100.0, (' and %.1f m %s' % (abs(tg[0]['pos'][2] - e['pos'][2]) / 100.0, 'up' if tg[0]['pos'][2] > e['pos'][2] else 'down')) if abs(tg[0]['pos'][2] - e['pos'][2]) > 30 else '',
                    ' and press the button' if 'LinkObj' in e['cls'] else ''), None, 'warp')
    # landing spots (Onion / pod camps): enemies inside the safe circle are gone once that base is found (game data puts them on the same spot on purpose)
    for eid, f in F.items():
        if 'safe' not in f or not re.search(r'Camp', byid[eid]['cls']):
            continue
        r = float(f['safe']['value'] or 0) or (400.0 if 'Onyon' in byid[eid]['cls'] else 150.0)    # 0 = the blueprint's default (GOnyonCampBase 400, GPodCampBase 150)
        e = byid[eid]
        guards = set()
        try:
            from . import campguard
            gi = campguard.info(project, proj, e)
            guards = {c['id'] for c in gi.get('counted') or []}                # defeated before the base can be found: not "disappear"
        except Exception:
            pass
        inside = [o for o in ents if o['category'] == 'Enemy' and math.dist(o['pos'][:2], e['pos'][:2]) <= r and o['id'] not in guards]
        if inside:
            say(eid, 'When this base is found, the %d enem%s inside its safe circle (%.0f m) disappear%s: %s' % (len(inside), 'y' if len(inside) == 1 else 'ies', r / 100.0, 's' if len(inside) == 1 else '',
                ', '.join(sorted({o['name'] for o in inside}))), None, 'info')
            for o in inside:
                say(o['id'], 'Gone once the base here (%s) is found - that is why it stands on a landing spot' % e['name'], eid, 'info')
    # objects that react to quest events (QuestEvent N): say which quest sends it, in plain words (game data index + your own condition edits)
    try:
        from . import questdata as Q, events as EV
        by_src = {}
        for (kind, n), recs in Q._map_links().items():
            if kind == 'event':
                for r0 in recs:
                    by_src.setdefault((r0['map'], r0['file'], r0['index']), []).append((n, r0['when']))
        for e in ents:
            pr = e.get('props') or {}
            src = pr.get('_source') or {}
            items = []
            if pr.get('conds') is not None:
                for how, key in (('BirthCond', 'birth'), ('EraseCond', 'erase'), ('WakeCond', 'wake'), ('SleepCond', 'sleep')):
                    items += [(int(c.get('i') or 0), how) for c in pr['conds'].get(key) or [] if c.get('c') == 'QuestEvent']
            elif src.get('map'):
                items = by_src.get((src['map'], src.get('file'), src.get('index')), [])
            for n, how in items:
                say(e['id'], EV.reaction_text(n, how, src.get('map') or (proj.get('slot') or {}).get('map')), None, 'event')
    except Exception:
        pass
    # enemies walking a path: the enemy's "Path name (to follow)" = the path object's tag (Giant's Hearth: two Spotty Bulbears both name SplineKumaChappy_A)
    paths, path_tags = {}, {}
    for eid, f in F.items():
        if '/GSpline' in byid[eid]['cls']:
            try:
                p = PA.path_of(project, byid[eid])
                if p and p.get('tag'):
                    paths[p['tag']] = eid
                    path_tags[eid] = p['tag']
            except Exception:
                pass
    needs = partner_needs(F, byid, groups, warps, info, names or _map_names(None, None, None))
    fields = {eid: {k: v for k, v in f.items() if k in ('switch', 'warp', 'path', 'level', 'sublevel', 'arrive', 'navlink', 'blocker', 'bx', 'by', 'bz', 'px', 'py', 'pz', 'lx', 'ly', 'lz', 'fx', 'fy', 'fz', 't1x', 't1y', 't1z', 't2x', 't2y', 't2z', 'ice', 'wdist', 'wrange', 'unlit', 'ppp', 'pput', 'valve',
                                                    'tax', 'tay', 'taz', 'tlx', 'tly', 'tlz', 'secs', 'bex', 'bey', 'bez', 'bsy', 'parts', 'portalno', 'prad',
                                                    'stuck', 'fallmove', 'fqx', 'fqy', 'fqz', 'fqw', 'fpx', 'fpy', 'fpz', 'crecv', 'csend', 'hmin', 'hmax', 'walk', 'portaltype')} for eid, f in F.items()}
    # the floor new / moved objects bring with them, as the build bakes it (user 2026-10-22 screenshot: copied raw material piles had no floor
    # drawn, only the original): for the floor view; the old place of a moved game object is drawn as normal floor again
    floors = []
    mk = proj.get('baseMap')                     # S89: an own map: its own ground (the build snaps its bridge ends onto it the same way)
    if not mk:
        try:
            from . import objlinks
            mk = 'own:' + project
            objlinks.use_own_floor(mk, project, proj)
        except Exception:
            mk = None
    try:
        from . import objlinks
        base = proj.get('baseMap')
        for st in objlinks.project_stamps(proj, mk, deleted=True):
            for pts, z0, z1 in st['rects']:
                fz = None
                if base:
                    from . import navroute
                    cx, cy = sum(q[0] for q in pts) / 4, sum(q[1] for q in pts) / 4
                    fz = navroute.floor_z(base, cx, cy, (z0 + z1) / 2, max(120.0, (z1 - z0) / 2 + 60))
                floors.append({'id': st.get('id'), 'area': st['area'], 'old': bool(st.get('old')), 'pts': pts, 'z': fz if fz is not None else z0})
    except Exception:
        pass
    # the closed floor along your own bridges' decks (user 2026-10-22: "the normal game bridges have a navmesh on closed with a trigger but my placed
    # bridges don't get the same navmesh"): the build bakes it (objlinks.bridge_deck), the floor view draws it like the game bridges' red closed floor
    decks = []
    try:
        from . import objlinks
        for e in proj.get('entities', []):
            if e.get('kind') == 'game' and 'BridgeFlexible' in (e.get('cls') or '') and objlinks.bridge_changed(e, proj.get('baseMap')):
                q, _ = objlinks.bridge_deck(e, mk)
                decks.append({'id': e['id'], 'area': q['area'], 'pts': q['pts']})
    except Exception:
        pass
    # the paths new / moved objects bring (a paper bag's closed way down, a bridge's, a board's ...) that the build bakes, and the game paths they replace
    # (user 2026-10-22: "this bag I placed doesn't have the red dotted line, this bag from the game does")
    obj_links, obj_off = [], []
    try:
        from . import objlinks
        add, rem = objlinks.project_links(proj, mk)
        seen = set()
        for l in add:
            k = (tuple(l['a']), tuple(l['b']))
            if k not in seen:
                seen.add(k); obj_links.append({'a': list(l['a']), 'b': list(l['b']), 'area': l.get('area'), 'bidir': bool(l.get('bidir')), 'id': l.get('id')})
        obj_off = [[list(a), list(b)] for a, b in rem]
    except Exception:
        pass
    return {'links': links, 'info': info, 'fields': fields, 'paths': paths, 'pathTags': path_tags, 'moves': moves, 'blows': blows, 'bounces': bounces, 'geysers': geysers, 'bridges': bridges, 'walls': walls, 'gates': gates, 'camps': camps, 'needs': needs, 'warps': warp_targets, 'floors': floors, 'decks': decks,
            'objLinks': obj_links, 'objLinksOff': obj_off}


# ---- partners: objects that only work together with another one (v3, user 2026-10-19: "a lot of objects need a partner ... check if it has a
# good partner or if the partner can be easily given ... this has to work for 12 year olds")
SWITCH_GATE = re.compile(r'/GTriggerDoorSwitch')
_scenes = None


def _scene_names():
    """every level the game can load by name: map folders + game scenes (SD_<name>, e.g. the special cave CaveESP000_F06 built from other floors)"""
    global _scenes
    if _scenes is None:
        from . import config
        root = config.LEGACY / 'Carrot4/Content/Carrot4/GameScene'
        _scenes = {f.stem[3:] for f in root.rglob('SD_*.uasset')} if root.exists() else set()
    return _scenes


def partner_needs(F, byid, groups, warps, info, names):
    """{entity id: [{need, ok, text, fix: [..]}]}; fix kinds: add-tunnel-end, connect-warp, add-gate, add-button, connect-switch, put-over, leads-to"""
    out = {}
    known_maps = {m.split('/')[-1] for m in names} | _scene_names()

    def need(eid, ok, text, fix):
        pr = byid[eid].get('props') or {}
        untouched = bool(pr.get('_source')) and not pr.get('blobEdits')        # straight from the game: the game makes it work its own way (quests, other floors …)
        out.setdefault(eid, []).append({'ok': bool(ok), 'text': text, 'fix': [] if ok else fix, 'game': bool(untouched and not ok)})
    for eid, f in F.items():
        e = byid[eid]
        cls = e['cls']
        if 'warp' in f:
            mem = warps.get(str(f['warp']['value']), []) if f['warp']['value'] not in (None, '', 'None') else []
            need(eid, len(mem) == 2, 'Tunnels come in pairs: it needs exactly one other end' + ('' if len(mem) == 2 else ' (it has %d)' % max(0, len(mem) - 1)),
                 ['add-tunnel-end', 'connect-warp'])
        if 'switch' in f and BUTTONS.search(cls):
            mem = groups.get(str(f['switch']['value']), [])
            need(eid, any(not BUTTONS.search(byid[m]['cls']) for m in mem), 'A button needs something to work: a gate, a moving walkway or a fan', ['add-gate', 'connect-switch'])
        if 'switch' in f and SWITCH_GATE.search(cls):
            mem = groups.get(str(f['switch']['value']), [])
            need(eid, any(BUTTONS.search(byid[m]['cls']) for m in mem), 'This gate opens with a button: it needs one', ['add-button', 'connect-switch'])
        if 'valve' in f and '/GSprinkler' in cls:          # S93: every game sprinkler is linked to a valve (5 ValveOnce, 1 ValveVariable)
            v = f['valve']['value']
            ok = v not in (None, '', 'None') and any(k != eid and '/GValve' in byid[k]['cls'] and (F[k].get('valve') or {}).get('value') == v for k in F)
            need(eid, ok, 'A sprinkler sprays until the Pikmin turn its valve off: it needs one', ['add-valve', 'connect-valve'])
        if 'valve' in f and '/GValve' in cls:
            v = f['valve']['value']
            ok = v not in (None, '', 'None') and any(k != eid and '/GValve' not in byid[k]['cls'] and (F[k].get('valve') or {}).get('value') == v for k in F)
            need(eid, ok, 'A valve needs something to turn off: a sprinkler', ['add-sprinkler', 'connect-valve'])
        if 'NavMeshTriggerClear' in cls:
            ok = any(x['kind'] == 'opens' and x.get('other') for x in info.get(eid, []))
            need(eid, ok, 'A path opener needs an obstacle inside its box (a gate, bag or rock)', ['put-over'])
        if 'level' in f and f['level']['value'] not in (None, '', 'None'):
            lv = str(f['level']['value'])
            need(eid, lv in known_maps, 'It needs a place to lead to' + ('' if lv in known_maps else ': "%s" is not a map of the game' % lv), ['leads-to'])
    for eid, e in byid.items():                       # S93: a new geyser: where it sends them (43 game geysers, 43 hand-placed spots, no setting)
        if '/GGeyser' in (e.get('cls') or '') and not (e.get('props') or {}).get('_source'):
            need(eid, bool((e.get('props') or {}).get('linkB')), 'Pick where the geyser sends the Captain and Pikmin (every game geyser has its own spot)', ['pick-link-end'])
    return out
