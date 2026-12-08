"""Landing spots that open when enemies are defeated (user 2026-12-03: "Make for the landing spots have a trigger of when it can be activated if
certain enemies are defeated. And then let me click the enemies").

The game's own way (22 game landing spots use it, e.g. the Bulborbs on Sun-Speckled Terrace's second Onion spot, the Fiery Blowhog in Area004,
the Gold Bulborb ... measured 2026-12-03): the landing spot (GOnyonCamp* on the overworld, GPodCamp* in caves) keeps in its AI / Static an enemy
list (creature ids, like the numbered gates') and a search box: half sizes X / Y / Z, centred on the landing spot and turned with it (every
listed game enemy that guards one stands inside its box). Nothing is linked: the spot counts the creatures of its list inside its box.

  props.campGuard = {ids: [entity ids]} (user 2026-12-03: "just make it the base unlocks when these are defeated. And let me click on enemies to add
  them to the list"): the enemies you picked; the build makes the game's list (their kinds) and box (fitted round where they stand then) - resolve().
  An older {cids, half} is written as it is (placements.build_entry)."""
import math, struct
from . import ddtlayout as D


def is_camp(cls):
    return '/Camp/' in (cls or '') and ('OnyonCamp' in cls or 'PodCamp' in cls)


def _short(cls):
    return cls.split('/')[-1].split('.')[0][1:]


def parse(cls, raw):
    """{cids, half, at: {bound, count}} from the landing spot's AI / Static bytes, or None"""
    try:
        fields, end = D.describe_named(_short(cls), 'AI', 'Static', raw)
    except Exception:
        return None
    if not fields or end != len(raw):
        return None
    by = {f['label']: f for f in fields}
    if 'Search bound X' not in by or 'Enemy CID list (count)' not in by:
        return None
    n = by['Enemy CID list (count)']['value']
    return {'cids': [by['Enemy CID %d' % (i + 1)]['value'] for i in range(n)],
            'half': [round(by['Search bound ' + a]['value'], 1) for a in 'XYZ'],
            'at': {'bound': by['Search bound X']['off'], 'count': by['Enemy CID list (count)']['off']}}


def write(cls, raw, g):
    """new AI / Static bytes with g = {cids, half} (either may be missing = kept)"""
    p = parse(cls, raw)
    if p is None:
        raise ValueError('not a landing spot layout')
    cids = g.get('cids') if g.get('cids') is not None else p['cids']
    half = g.get('half') if g.get('half') is not None else p['half']
    b, c = p['at']['bound'], p['at']['count']
    out = bytearray(raw[:b]) + struct.pack('<3f', *map(float, half)) + raw[b + 12:c] + struct.pack('<i', len(cids))
    for cid in cids:
        s = str(cid).encode('ascii') + b'\x00'
        out += struct.pack('<i', len(s)) + s
    return bytes(out)


def fit_half(e, pts):
    """the box half sizes (centred on the landing spot, turned with it) that hold every point: 1.5 m margin, at least 2 x 2 m, 1 m high"""
    a = math.radians(-(e.get('yaw') or 0.0)); hx = hy = 200.0; hz = 100.0
    for p in pts:
        dx, dy = p[0] - e['pos'][0], p[1] - e['pos'][1]
        x, y = dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)
        hx, hy, hz = max(hx, abs(x) + 150), max(hy, abs(y) + 150), max(hz, abs(p[2] - e['pos'][2]) + 100)
    return [round(hx), round(hy), round(hz)]


def resolve(proj, e):
    """props.campGuard as the game keeps it: {cids, half, ids, missing}; None when there is nothing to write"""
    from . import numgate
    g = (e.get('props') or {}).get('campGuard')
    if not g:
        return None
    if g.get('ids') is None:
        return g                                                     # the older form: kinds + box
    _, by_cls = numgate.cid_map()
    byid = {x.get('id'): x for x in proj.get('entities', [])}
    picked = [byid[i] for i in g['ids'] if i in byid and by_cls.get(byid[i].get('cls') or '')]
    cids = []
    for x in picked:
        c = by_cls[x['cls']]
        if c not in cids:
            cids.append(c)
    return {'cids': cids, 'half': fit_half(e, [x['pos'] for x in picked]) if picked else [0, 0, 0], 'ids': [x['id'] for x in picked],
            'missing': [i for i in g['ids'] if i not in {x['id'] for x in picked}]}


def settings(project, e):
    """the editor's own (props.campGuard) over the landing spot's game data"""
    from . import params, placements as PL
    pr = e.get('props') or {}
    s = PL.source_struct(pr['_source'], project) if pr.get('_source') else PL.template_struct(e['cls'])
    p = parse(e['cls'], params.blocks_of_struct(s).get(('AI', 'Static')) or b'')
    if p is None:
        return None
    p.pop('at', None)
    p.update({k: v for k, v in (pr.get('campGuard') or {}).items() if v is not None and k in ('cids', 'half')})
    return p


def inside(e, half, pt):
    a = math.radians(-(e.get('yaw') or 0.0)); dx, dy = pt[0] - e['pos'][0], pt[1] - e['pos'][1]
    x, y = dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)
    return abs(x) <= half[0] and abs(y) <= half[1] and abs(pt[2] - e['pos'][2]) <= max(half[2], 100.0)


def info(project, proj, e):
    """{settings, box, picked, counted: [{id, name, cid}], outside: [...], names}: what keeps the landing spot closed. picked = the enemies you
    clicked (None for the game's own list: then counted = the creatures of its kinds inside its box)"""
    from . import numgate
    r = resolve(proj, e)
    g = settings(project, e)
    if g is None:
        return {'error': 'no enemy list in this landing spot\'s data'}
    if r is not None:
        g.update({'cids': r['cids'], 'half': r['half']})
    _, by_cls = numgate.cid_map()
    want = {c.upper() for c in g['cids']}
    counted, outside = [], []
    for x in proj.get('entities', []):
        cid = by_cls.get(x.get('cls') or '')
        if not cid or cid.upper() not in want or x is e:
            continue
        rec = {'id': x.get('id'), 'name': x.get('name') or cid, 'cid': cid}
        (counted if inside(e, g['half'], x['pos']) else outside).append(rec)
    picked = r.get('ids') if r else None
    return {'settings': g, 'box': {'centre': list(e['pos']), 'half': g['half'], 'yaw': e.get('yaw') or 0.0}, 'counted': counted, 'outside': outside,
            'picked': picked, 'extra': [c for c in counted if picked is not None and c['id'] not in picked],      # same kind, inside the box: the game counts them too
            'names': {c: numgate.cid_name(c) for c in g['cids']}}
