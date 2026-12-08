"""Numbered gates (S94, user 2026-10-23: "the gates that you have to defeat x enemies - do I have to link the enemies to the gate?", pikminwiki
Numbered_gate): GTriggerDoor. Its display counts down as enemies are defeated / treasures collected in front of it; at 0 it sinks into the ground.
Nothing is linked: the gate counts the creatures of its list inside its counting box (the 'SearchBox').

Where the game keeps it (all 39 game gates decoded, nothing left over): AI / Static after its 'Switch id':
  i32 unknown (13 in 37 gates), f32 open wait time (s; 0 = the default 2 s, FixedOpenWaitTimeMin), i32 unknown (1), i32 unknown (0),
  the counting box: rotation (quat x y z w), position (x y z), scale (x y z) - relative to the gate - and its half size (x y z),
  the list of what counts: i32 count + creature ids (FString) - enemies ('MAR' = Bulborb ...) or treasures ('OTAGOLFBALL' ...: the Trial of
  the Sage Leaf gates count treasures); several types in one gate happen (three Bulborb sizes, fire / ice / water Blowhogs).
The number is not stored: the game counts what is inside the box."""
import json, math, struct
from . import config, gameindex, ddtlayout as D

CLS = '/GTriggerDoor.GTriggerDoor_C'
_CID = None


def is_gate(cls):
    return (cls or '').endswith(CLS)


def cid_map():
    """({CID (upper case): [class path]}, {class path: CID}) from every placeable's blueprint default (its 'CID'); cached"""
    global _CID
    if _CID is not None:
        return _CID
    cp = config.CACHE / 'cid_map.json'
    if cp.exists():
        by_cls = json.load(open(cp))
    else:
        by_cls = {}
        for cls in gameindex.catalog_lookup():
            p = config.ASSETS_JSON / 'Carrot4/Content' / (cls.split('.')[0][len('/Game/'):] + '.uasset.json')
            try:
                d = json.load(open(p))
            except Exception:
                continue
            for e in d['exports']:
                if e['name'].startswith('Default__'):
                    cid = (e.get('properties') or {}).get('CID')
                    if cid:
                        by_cls[cls] = cid
                    break
        config.CACHE.mkdir(exist_ok=True)
        json.dump(by_cls, open(cp, 'w'))
    by_cid = {}
    for cls, cid in by_cls.items():
        by_cid.setdefault(cid.upper(), []).append(cls)
    _CID = (by_cid, by_cls)
    return _CID


def countables():
    """what a gate can count: [{cid, cls, category}] - the game's enemies and treasures that have a creature id"""
    by_cid, by_cls = cid_map()
    cat = gameindex.catalog_lookup()
    out = []
    for cls, cid in sorted(by_cls.items()):
        c = (cat.get(cls) or {}).get('category')
        if c in ('Enemy', 'Treasure'):
            out.append({'cid': cid, 'cls': cls, 'category': c})
    return out


def parse(raw):
    """the gate's counting settings from its AI / Static bytes, or None: {head: [a, wait, c, d], rot, loc, scale, ext, cids, start}"""
    try:
        _, e = D.describe_named('TriggerDoor', 'AI', 'Static', raw)
        a, w, c, d = struct.unpack_from('<ifii', raw, e)
        rot = list(struct.unpack_from('<4f', raw, e + 16)); loc = list(struct.unpack_from('<3f', raw, e + 32))
        sc = list(struct.unpack_from('<3f', raw, e + 44)); ext = list(struct.unpack_from('<3f', raw, e + 56))
        o = e + 68
        n = struct.unpack_from('<i', raw, o)[0]; o += 4
        if not 0 <= n <= 64:
            return None
        cids = []
        for _ in range(n):
            L = struct.unpack_from('<i', raw, o)[0]
            if not 0 < L < 128:
                return None
            cids.append(raw[o + 4:o + 3 + L].decode('ascii')); o += 4 + L
        if o != len(raw):
            return None
        return {'head': [a, round(w, 4), c, d], 'rot': rot, 'loc': loc, 'scale': sc, 'ext': ext, 'cids': cids, 'start': e}
    except Exception:
        return None


def write(raw, g):
    """new AI / Static bytes with the settings g (as parse returns, any part may be missing = kept)"""
    p = parse(raw)
    if p is None:
        raise ValueError('not a numbered gate layout')
    q = dict(p, **{k: v for k, v in g.items() if v is not None})
    a, w, c, d = q['head']
    out = bytearray(raw[:p['start']]) + struct.pack('<ifii', int(a), float(w), int(c), int(d))
    out += struct.pack('<4f', *map(float, q['rot'])) + struct.pack('<3f', *map(float, q['loc'])) + struct.pack('<3f', *map(float, q['scale'])) + struct.pack('<3f', *map(float, q['ext']))
    out += struct.pack('<i', len(q['cids']))
    for cid in q['cids']:
        b = str(cid).encode('ascii') + b'\x00'
        out += struct.pack('<i', len(b)) + b
    return bytes(out)


def settings(project, e):
    """the gate's settings: the editor's own (props.numGate) over the ones in its game data"""
    from . import params, placements as PL
    pr = e.get('props') or {}
    s = PL.source_struct(pr['_source'], project) if pr.get('_source') else PL.template_struct(e['cls'])
    p = parse(params.blocks_of_struct(s).get(('AI', 'Static')) or b'')
    if p is None:
        return None
    p.pop('start', None)
    p.update({k: v for k, v in (pr.get('numGate') or {}).items() if v is not None})
    return p


def _yaw(q):
    x, y, z, w = q
    return math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


def box_world(e, g):
    """the counting box in the world: (centre xyz, half size xyz, yaw degrees)"""
    a = math.radians(e.get('yaw') or 0.0); c, s = math.cos(a), math.sin(a)
    lx, ly, lz = g['loc']
    cx, cy = e['pos'][0] + lx * c - ly * s, e['pos'][1] + lx * s + ly * c
    half = [abs(g['ext'][k] * g['scale'][k]) for k in range(3)]
    return [cx, cy, e['pos'][2] + lz], half, (e.get('yaw') or 0.0) + _yaw(g['rot'])


def inside(pt, box):
    (cx, cy, cz), (hx, hy, hz), yaw = box
    a = math.radians(-yaw); dx, dy = pt[0] - cx, pt[1] - cy
    x, y = dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)
    return abs(x) <= hx and abs(y) <= hy and abs(pt[2] - cz) <= max(hz, 300.0)


def info(project, proj, e):
    """what the gate counts and what it would show: {settings, box, counted: [{id, name, cid}], outside: [...], number}"""
    g = settings(project, e)
    if g is None:
        return {'error': 'not a numbered gate'}
    by_cid, by_cls = cid_map()
    want = {c.upper() for c in g['cids']}
    box = box_world(e, g)
    counted, outside = [], []
    for x in proj.get('entities', []):
        cid = by_cls.get(x.get('cls') or '')
        if not cid or cid.upper() not in want or x is e:
            continue
        n = max(1, int((x.get('props') or {}).get('num') or 1))      # Spawn > Count: that many appear here
        rec = {'id': x.get('id'), 'name': x.get('name') or cid, 'cid': cid, 'n': n}
        (counted if inside(x['pos'], box) else outside).append(rec)
    return {'settings': g, 'box': {'centre': box[0], 'half': box[1], 'yaw': box[2]}, 'counted': counted, 'outside': outside,
            'number': sum(r['n'] for r in counted), 'names': {c: cid_name(c) for c in g['cids']}}


def cid_name(cid):
    """'MAR' -> 'Puffy Blowhog' (the editor's name of the first placeable with that creature id), else the id"""
    from . import library
    by_cid, _ = cid_map()
    for cls in sorted(by_cid.get(cid.upper(), []), key=lambda c: len(c.split('/')[-1])):     # the plain one (GKochappy, not GNightKochappy)
        try:
            return library.display_name(cls.split('/')[-1].split('.')[0], 'Enemy')
        except Exception:
            continue
    return cid
