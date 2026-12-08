"""Per-object parameters: every placement carries 'ActorSerializeParameter', a set of binary blocks (AI, Life, Affordance, ...)
that the object's components read when it spawns. They have no field names in the files, so this module splits them into typed
fields (text, number, whole number, byte) and shows, per field, the values the game itself uses for that class.

Edits are stored as {sec, part, off, type, old, value} against the bytes of the entry the object starts from (template or imported
original); at build time a field is only written when its old bytes are still exactly there, so a wrong guess can never shift or
corrupt the rest of the block."""
import json, math, re, struct, threading
from functools import lru_cache
from pathlib import Path
from . import config, gameindex

SECTION_HELP = {
    'AI': 'behaviour settings (territory, search ranges, timers, route / tag names, what it holds)',
    'SubAI': 'secondary behaviour settings', 'Life': 'health values (current / maximum)', 'ActorParameter': 'general settings (names, ids, scale)',
    'Affordance': 'how Pikmin interact with it (carry, attack, climb ...)', 'Strategy': 'drop / reward strategy', 'PortalTrigger': 'portal destination',
    'DemoTrigger': 'cutscene trigger', 'Pikmin': 'Pikmin settings', 'CharacterEdit': 'character look', 'PopPlace': 'Dandori Battle spawn',
    'CakEmitterConfig': 'sound emitter', 'CakSimpleState': 'sound state', 'CakTrigger': 'sound trigger', 'CakMultiplePosition': 'sound positions',
    'CakAudioTable': 'sound table', 'WaterTrigger': 'water trigger', 'NavMeshTrigger': 'path blocker / opener', 'CheckComp': 'component check list',
}
_lock = threading.Lock()
# field names that were checked against the game's data (index of the field inside its block)
LABELS = {}   # named layouts live in ddtlayout (Dandori Desktop's readers)


# ------------------------------------------------------------------------------------------------ tokenizer
def _nice_float(f):
    if f != f or math.isinf(f):
        return False
    a = abs(f)
    if a == 0:
        return True
    if a < 1e-4 or a > 1e8:
        return False
    return abs(round(f, 4) - f) < 1e-6 * max(1.0, a) or abs(f * 8 - round(f * 8)) < 1e-6


def tokens(b: bytes):
    """split a block into fields: [{off, len, type: str|f32|i32|u8, value}]"""
    out, p, n = [], 0, len(b)
    while p < n:
        if n - p >= 5:
            L = struct.unpack_from('<i', b, p)[0]
            if 2 <= L <= 256 and p + 4 + L <= n and b[p + 4 + L - 1] == 0 and all(32 <= c < 127 for c in b[p + 4:p + 4 + L - 1]):
                out.append({'off': p, 'len': 4 + L, 'type': 'str', 'value': b[p + 4:p + 4 + L - 1].decode('ascii')})
                p += 4 + L
                continue
        if n - p >= 4:
            i = struct.unpack_from('<i', b, p)[0]
            f = struct.unpack_from('<f', b, p)[0]
            if i == 0 or -100000 <= i <= 100000:
                if i and b[p] == 0 and i % 256 == 0 and n - p >= 5:        # 00 01 00 00 ...: a single byte (switch) before a 4-byte value
                    out.append({'off': p, 'len': 1, 'type': 'u8', 'value': 0})
                    p += 1
                    continue
                out.append({'off': p, 'len': 4, 'type': 'i32', 'value': i})
            elif _nice_float(f):
                out.append({'off': p, 'len': 4, 'type': 'f32', 'value': round(f, 6)})
            elif b[p] in (0, 1):
                out.append({'off': p, 'len': 1, 'type': 'u8', 'value': b[p]})
                p += 1
                continue
            else:
                out.append({'off': p, 'len': 4, 'type': 'i32', 'value': i})
            p += 4
            continue
        out.append({'off': p, 'len': 1, 'type': 'u8', 'value': b[p]})
        p += 1
    return out


def encode(t, value):
    if t == 'str':
        raw = str(value).encode('ascii', 'replace')
        return struct.pack('<i', len(raw) + 1) + raw + b'\x00'
    if t == 'f32':
        return struct.pack('<f', float(value))
    if t == 'i32':
        return struct.pack('<i', int(value))
    if t == 'i16':
        return struct.pack('<h', int(value))
    if t == 'i64':
        return struct.pack('<q', int(value))
    return bytes([int(value) & 0xFF])


# ------------------------------------------------------------------------------------------------ struct access (p4kit)
def _prop(s, name):
    for p in getattr(s, 'props', []):
        if p.name == name:
            return p
    raise KeyError(name)


def blocks_of_struct(s):
    """{(section, 'Static'|'Dynamic'): bytes} of a placement entry (p4kit struct)"""
    out = {}
    asp = _prop(s, 'ActorSerializeParameter').value
    for q in asp.props:
        if q.name == 'Hash':
            continue
        if q.name == 'CheckComp':
            continue
        for part in getattr(q.value, 'props', []):
            if part.name in ('Static', 'Dynamic') and hasattr(part.value, 'items'):
                out[(str(q.name), str(part.name))] = bytes(int(x) & 0xFF for x in part.value.items)
    return out


def apply_struct(s, edits, log=None):
    """apply typed edits; an edit whose old bytes are not at its offset is skipped (and logged)"""
    asp = _prop(s, 'ActorSerializeParameter').value
    by = {}
    for ed in edits or []:
        by.setdefault((ed['sec'], ed['part']), []).append(ed)
    for (sec, part), lst in by.items():
        holder = _prop(_prop(asp, sec).value, part)
        b = bytes(int(x) & 0xFF for x in holder.value.items)
        for ed in sorted(lst, key=lambda e: -int(e['off'])):            # from the back: a longer / shorter text does not move earlier fields
            off, old = int(ed['off']), bytes.fromhex(ed['old'])
            if b[off:off + len(old)] != old:
                if log:
                    log('  WARNING: a setting of this object (%s.%s @%d) was NOT built: the game data it was made on differs - set it again in the editor' % (sec, part, off))
                continue
            b = b[:off] + encode(ed['type'], ed['value']) + b[off + len(old):]
        holder.value.items = list(b)


# ------------------------------------------------------------------------------------------------ vanilla samples per class
@lru_cache(maxsize=1)
def _samples():
    """{class path: [{(sec, part): bytes}]} for up to 60 game placements per class (decoded JSON of every map; ~5 s once)"""
    cp = config.CACHE / 'param_samples.json'
    if cp.exists():
        raw = json.load(open(cp))
        return {k: [{tuple(kk.split('|')): bytes.fromhex(vv) for kk, vv in d.items()} for d in v] for k, v in raw.items()}
    out = {}
    for m in gameindex.list_maps():
        mdir = config.MAPS_ROOT / m['id'] / 'ActorPlacementInfo'
        for f in sorted(mdir.glob('AP_*.uasset.json')):
            try:
                d = json.load(open(f))
            except Exception:
                continue
            for e in d['exports']:
                for g in (e.get('properties') or {}).get('ActorGeneratorList') or []:
                    cls = g['SoftRefActorClass']['soft']
                    lst = out.setdefault(cls, [])
                    if len(lst) >= 60:
                        continue
                    asp = g.get('ActorSerializeParameter') or {}
                    rec = {}
                    for sec, v in asp.items():
                        if sec in ('Hash', 'CheckComp') or not isinstance(v, dict):
                            continue
                        for part in ('Static', 'Dynamic'):
                            if v.get(part):
                                rec[(sec, part)] = bytes(int(x) & 0xFF for x in v[part])
                    lst.append(rec)
    if out:                                          # no game data yet: never keep an empty table (2026-12-02 beta check)
        config.CACHE.mkdir(exist_ok=True)
        json.dump({k: [{'|'.join(kk): vv.hex() for kk, vv in d.items()} for d in v] for k, v in out.items()}, open(cp, 'w'))
    return out


def vanilla_ranges(cls, key, toks):
    """for each token: the values the game uses at the same place (only blocks with the same layout are compared)"""
    sam = [d.get(key) for d in _samples().get(cls, []) if d.get(key)]
    sig = [(t['type'], t['off']) for t in toks]
    vals = [[] for _ in toks]
    for b in sam:
        tt = tokens(b)
        if [(t['type'], t['off']) for t in tt] != sig:
            continue
        for i, t in enumerate(tt):
            vals[i].append(t['value'])
    out = []
    for v in vals:
        if not v:
            out.append(None)
        elif isinstance(v[0], str):
            out.append({'values': sorted(set(v))[:8], 'n': len(v)})
        else:
            out.append({'min': min(v), 'max': max(v), 'n': len(v), 'distinct': len(set(v))})
    return out


# ------------------------------------------------------------------------------------------------ API
def describe(project, entity):
    """the parameter blocks of an entity as typed fields, with vanilla ranges and the entity's own edits applied"""
    from . import placements as PL
    pr = entity.get('props') or {}
    if pr.get('_source'):
        s = PL.source_struct(pr['_source'], project)
    else:
        need = (max(int(k) for k in pr['contents']) + 1) if pr.get('contents') else 0
        s = PL.template_struct(entity['cls'], need)
        if pr.get('blobEdits'):
            s = PL._fitting_template(entity, s, need)                     # the game copy its edits were made on, like the build (2026-10-30: the Allotment's
                                                                         # water box showed and checked as having no switch name)
    base = blocks_of_struct(s)
    edits = pr.get('blobEdits') or []
    cls = entity['cls']
    lib_base = None
    try:
        from . import enemies, treasures, gates
        lib_base = enemies.CUSTOM_CLASS.get(cls) or treasures.CUSTOM_CLASS.get(cls) or gates.CUSTOM_CLASS.get(cls)
    except Exception:
        pass
    out = []
    from . import gameindex, ddtlayout
    is_enemy = (gameindex.catalog_lookup().get(lib_base or cls) or {}).get('category') == 'Enemy'
    for (sec, part), b in sorted(base.items()):
        if not b:
            continue
        named = None
        short = (lib_base or cls).split('.')[-1].replace('_C', '')[1:]
        try:
            if is_enemy and (sec, part) == ('AI', 'Static'):
                named, end = ddtlayout.teki_named(short, b)
            else:
                r = ddtlayout.ai_dynamic(short, b, 'Treasure' if (gameindex.catalog_lookup().get(lib_base or cls) or {}).get('category') == 'Treasure' else '') if (sec, part) == ('AI', 'Dynamic') else ddtlayout.describe_named(short, sec, part, b)
                if r:
                    named, end = r
        except Exception:
            named = None
        if named is not None:
            toks, pos = [], 0
            for t in sorted(named, key=lambda x: x['off']):
                if t['off'] > pos:                         # bytes before / between named fields: generic typed fields (short gaps: shown read-only)
                    gap = b[pos:t['off']]
                    if len(gap) >= 4:
                        toks += [dict(x, off=x['off'] + pos) for x in tokens(gap)]
                    else:
                        toks.append({'off': pos, 'len': len(gap), 'type': 'raw', 'value': gap.hex(), 'label': '(internal)', 'readonly': True})
                toks.append(t); pos = t['off'] + t['len']
            toks += [dict(t, off=t['off'] + end) for t in tokens(b[end:])]
        else:
            toks = tokens(b)
        rng = vanilla_ranges(lib_base or cls, (sec, part), toks) if named is None else [None] * len(toks)
        fields = []
        for i, t in enumerate(toks):
            ed = next((x for x in edits if x['sec'] == sec and x['part'] == part and int(x['off']) == t['off']), None)
            fields.append(dict(t, old=b[t['off']:t['off'] + t['len']].hex(), edited=(ed['value'] if ed else None), vanilla=rng[i], index=i,
                               label=t.get('label') or LABELS.get((sec, part), {}).get(i)))
        out.append({'sec': sec, 'part': part, 'help': SECTION_HELP.get(sec, ''), 'size': len(b), 'fields': fields})
    return {'blocks': out, 'source': 'imported original' if pr.get('_source') else 'game template'}


def drops_of(project, entity):
    """the drop list the entity starts from (template or imported original): [{cls, min, max, chance, flags, keep}] or None if it has none"""
    from . import placements as PL, ddtlayout
    pr = entity.get('props') or {}
    if pr.get('_source'):
        s = PL.source_struct(pr['_source'], project)
    else:                                   # a new one: the same game copy the build starts from (the map's own copy of this mode, else any)
        from . import project as PRJ
        sl = (PRJ.load_json(project) if isinstance(project, str) else project).get('slot') or {}
        old = dict(PL._ctx)
        try:
            PL._ctx['slot'] = sl.get('map'); PL._ctx['files'] = list(sl['files']) if sl.get('files') else None
            s = PL.template_struct(entity['cls'])
        finally:
            PL._ctx.clear(); PL._ctx.update(old)
    b = blocks_of_struct(s).get(('AI', 'Static'))
    if not b:
        return None
    base = ddtlayout.drop_base(b)
    if base is None:
        return None
    try:
        p = ddtlayout.parse_drops(b, base)
    except Exception:
        return None
    return [{'cls': d['cls'], 'min': d['min'], 'max': d['max'], 'chance': round(d['chance'], 4), 'flags': d['flags'], 'keep': i} for i, d in enumerate(p['drops'])]


@lru_cache(maxsize=1)
def drop_choices():
    """objects the game itself lets enemies drop, most used first, with their usual game-rule flags"""
    import collections
    from . import ddtlayout, gameindex
    cnt, flags = collections.Counter(), {}
    cat = gameindex.catalog_lookup()
    for cls, lst in _samples().items():
        for d in lst:
            b = d.get(('AI', 'Static'))
            base = ddtlayout.drop_base(b) if b else None
            if base is None:
                continue
            try:
                p = ddtlayout.parse_drops(b, base)
            except Exception:
                continue
            for x in p['drops']:
                cnt[x['cls']] += 1
                flags.setdefault(x['cls'], collections.Counter())[x['flags']] += 1
    return [{'cls': c, 'n': n, 'flags': flags[c].most_common(1)[0][0]} for c, n in cnt.most_common()]


def path_block(cls):
    """where a path object keeps its points: enemy paths (GSpline*) in ActorParameter / Static, moving platforms (GMoveFloor*) in AI / Static"""
    return ('AI', 'Static') if re.search(r'/(GMoveFloor(?!SlowTrigger)|GZipline)', cls or '') else ('ActorParameter', 'Static')      # wire gliders: the wire in AI / Static too


def path_of(project, entity):
    """an enemy path object's points in world coordinates (+ its tag), or None"""
    import math
    from . import placements as PL, ddtlayout
    pr = entity.get('props') or {}
    s = PL.source_struct(pr['_source'], project) if pr.get('_source') else PL.template_struct(entity['cls'])
    b = blocks_of_struct(s).get(path_block(entity.get('cls')))
    try:
        p = ddtlayout.parse_spline(b)
    except Exception:
        p = None
    tag = pr.get('pathTag') or (p or {}).get('tag')              # its own name (placements writes props.pathTag), else the one in its data
    if pr.get('path'):
        return {'points': pr['path'], 'tag': tag, 'gameTag': (p or {}).get('tag'), 'edited': True}
    if p is None:
        return None
    if not pr.get('_source'):                             # a new path object: start with a short straight path in front of it
        pts = [[0, 0, 0], [400, 0, 0], [800, 0, 0]]
        if '/GZipline' in (entity.get('cls') or ''):      # S87: a new zipline: a wire like the game's (8 m across, 1.5 m down, sagging a little)
            from . import zipline
            pts = zipline.wire_points(800.0, -150.0)
    else:
        pts = [q['pos'] for q in p['points']]
    a = math.radians(entity.get('yaw') or 0); c, s_ = math.cos(a), math.sin(a)
    ex, ey, ez = entity['pos']
    return {'points': [[ex + x * c - y * s_, ey + x * s_ + y * c, ez + z] for x, y, z in pts], 'tag': tag, 'gameTag': p['tag'], 'edited': False}
