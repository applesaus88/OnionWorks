"""Field names for per-object saved data, following Dandori Desktop's decoders (https://github.com/Chagrilled/P4-DandoriDesktop, MIT licence,
(c) Chagrilled). Only READS the layout: each field becomes {off, len, type, label}; values are changed in place by params.apply_struct
(old bytes checked), so a wrong layout can never corrupt the rest of the data.

teki_ai(b)  the AI block every enemy starts with: territory, drop list (what this enemy drops, chance, condition), drop options,
            search area for carried treasure, optional points."""
import math
import re
import struct


class _R:
    def __init__(self, b):
        self.b, self.o, self.f = b, 0, []

    def f32(self, label):
        v = struct.unpack_from('<f', self.b, self.o)[0]
        ok = v == v and abs(v) != float('inf')
        self.f.append({'off': self.o, 'len': 4, 'type': 'f32', 'label': label, 'value': round(v, 6) if ok else None, **({} if ok else {'readonly': True})}); self.o += 4

    def i32(self, label):
        self.f.append({'off': self.o, 'len': 4, 'type': 'i32', 'label': label, 'value': struct.unpack_from('<i', self.b, self.o)[0]}); self.o += 4

    def i16(self, label):
        self.f.append({'off': self.o, 'len': 2, 'type': 'i16', 'label': label, 'value': struct.unpack_from('<h', self.b, self.o)[0]}); self.o += 2

    def u8(self, label):
        self.f.append({'off': self.o, 'len': 1, 'type': 'u8', 'label': label, 'value': self.b[self.o]}); self.o += 1

    def flag(self, label):                                  # bool stored in 4 bytes
        v = self.b[self.o]
        if v > 1 or any(self.b[self.o + 1:self.o + 4]):
            raise ValueError('not a flag at %d' % self.o)
        self.f.append({'off': self.o, 'len': 4, 'type': 'i32', 'label': label, 'value': v, 'bool': True}); self.o += 4

    def i64(self, label):
        self.f.append({'off': self.o, 'len': 8, 'type': 'i64', 'label': label, 'value': struct.unpack_from('<q', self.b, self.o)[0], 'readonly': True}); self.o += 8

    def s(self, label):
        n = struct.unpack_from('<i', self.b, self.o)[0]
        if n < 0 or n > 512 or self.o + 4 + n > len(self.b):
            raise ValueError('bad string at %d' % self.o)
        txt = self.b[self.o + 4:self.o + 4 + max(n - 1, 0)].decode('ascii', 'replace')
        self.f.append({'off': self.o, 'len': 4 + n, 'type': 'str', 'label': label, 'value': txt}); self.o += 4 + n

    def vec(self, label):
        for a in 'XYZ':
            self.f32(label + ' ' + a)

    def count(self, label):
        n = struct.unpack_from('<i', self.b, self.o)[0]
        if n < 0 or n > 64:
            raise ValueError('bad count at %d' % self.o)
        self.f.append({'off': self.o, 'len': 4, 'type': 'i32', 'label': label, 'value': n, 'readonly': True}); self.o += 4
        return n


def teki_ai(b: bytes, freeze_flag=None, territory=True):
    """-> (fields, end offset) or raises. freeze_flag None = try both game versions of the layout.
    territory=False: the same layout without the leading territory (the common header of ~100 object types: hidden boxes, exits, trampolines ...)"""
    if freeze_flag is None:
        for ff in (False, True):
            try:
                f, end = teki_ai(b, ff, territory)
                return f, end
            except (ValueError, struct.error, IndexError):
                continue
        raise ValueError('layout does not fit')
    r = _R(b)
    if territory:
        r.vec('Territory centre'); r.f32('Territory half height'); r.f32('Territory radius')
    n = r.count('Drops (number of entries)')
    for i in range(n):
        p = 'Drop %d: ' % (i + 1)
        r.i64(p + 'id'); r.i32(p + 'min count'); r.i32(p + 'max count'); r.f32(p + 'chance (0-1)'); r.flag(p + 'register as generator')
        if b[r.o] == 1:
            r.flag(p + 'has condition'); r.u8(p + 'condition type'); r.i32(p + 'condition number'); r.s(p + 'condition name'); r.o += 1
        else:
            r.flag(p + 'has condition')
        r.s(p + 'object (class)'); r.s(p + 'custom parameter'); r.f32(p + 'custom number'); r.i16(p + 'game rule flags')
        has_t = b[r.o]
        r.flag(p + 'own territory')
        if has_t:
            r.vec(p + 'territory centre'); r.f32(p + 'territory half height'); r.f32(p + 'territory radius')
    if struct.unpack_from('<i', b, r.o)[0] != -1:
        raise ValueError('no drop list end marker')
    r.o += 4
    r.s('Drop attach bone'); r.vec('Drop offset'); r.vec('Drop speed'); r.vec('Drop random speed')
    r.i16('Drop option'); r.i32('Fixed hot-extract drop number'); r.flag('Override start position'); r.vec('Start position override')
    k = r.count('Drop id list (count)')
    for i in range(k):
        r.i64('Drop id list %d' % (i + 1))
    if freeze_flag:
        r.flag('Freeze: drop both')
    r.flag('Carry-search area uses territory'); r.vec('Carry-search centre'); r.f32('Carry-search half height'); r.f32('Carry-search radius'); r.f32('Carry-search angle'); r.f32('Carry-search sphere radius')
    r.f32('Invasion start time ratio'); r.flag('Notify carry near wrestling Pikmin'); r.flag('Cull search for enemies'); r.flag('Use last render time'); r.flag('Optional points on')
    m = r.count('Optional points (count)')
    for i in range(m):
        r.vec('Optional point %d' % (i + 1))
    m2 = r.count('Optional point priorities (count)')
    for i in range(m2):
        r.i32('Optional point priority %d' % (i + 1))
    if r.o > len(b):
        raise ValueError('past the end')
    return r.f, r.o


# ------------------------------------------------------------------------------------------------ drop list editing
def _str(b, o):
    n = struct.unpack_from('<i', b, o)[0]
    return b[o + 4:o + 4 + max(n - 1, 0)].decode('ascii', 'replace'), o + 4 + n


def _enc_str(t):
    raw = str(t).encode('ascii', 'replace')
    return struct.pack('<i', len(raw) + 1) + raw + b'\x00'


def obj_header(b: bytes, freeze_flag=None):
    """the AI block most objects start with (game struct ObjectAIParameter): drop list + drop options, then the object flags and link ids.
    -> (fields, end) or raises. Field order checked against all ~2,900 game placements that have it."""
    if freeze_flag is None:
        for ff in (False, True):
            try:
                return obj_header(b, ff)
            except (ValueError, struct.error, IndexError):
                continue
        raise ValueError('layout does not fit')
    r = _L(b)
    _drop_part(r, freeze_flag)
    r.flag('Ignore later task'); r.flag('Hide the "complete" marker'); r.vec('"Complete" marker offset')
    r.flag('Optimise water-box context'); r.flag('Soft edge off'); r.flag('Soft edge off: only from'); r.flag('Soft edge off: only to')
    for lab in ('Narrow-space box id', 'Warp trigger id', 'Nav-mesh trigger id (path blocker)'):
        if not _str_ok(b, r.o):
            raise ValueError('name expected at %d' % r.o)
        r.s(lab)
    r.u8('Extra flags (bits 2 / 4 / 8)'); r.vec('Extra vector')
    if r.o > len(b):
        raise ValueError('past the end')
    return r.f, r.o


def _drop_part(r, freeze_flag):
    """game struct DropParameter: count, entries, -1, attach bone, offset / speeds, options, id list (+ freeze flag in newer data)"""
    n = r.count('Drops (number of entries)')
    _drop_entries(r, n)
    if struct.unpack_from('<i', r.b, r.o)[0] != -1:
        raise ValueError('no drop list end marker')
    r.o += 4
    r.s('Drop attach bone'); r.vec('Drop offset'); r.vec('Drop speed'); r.vec('Drop random speed')
    r.i16('Drop option'); r.i32('Fixed hot-extract drop number'); r.flag('Override start position'); r.vec('Start position override')
    k = r.count('Drop id list (count)')
    for i in range(k):
        r.i64('Drop id list %d' % (i + 1))
    if freeze_flag:
        r.flag('Freeze: drop both')


def carryable(b: bytes):
    """treasures, castaways, Onion carry parts (game struct OtakaraAIParameter; DDT reader): crush-impact settings, Dandori options, optional points"""
    r = _L(b); r.o = 4
    # (2026-12-05, all game treasures read): 'receive' / 'send' are set only on the pinned pairs of Hero's Hideaway (Area010: Relentless Spear sends,
    # Wisdom Emblem receives, 65 cm apart) and Cave025 F00 (Pin Badge sends, Love Emblem receives, 18 cm apart) - each of the four 'Can fall'
    r.flag('Crush impact: change move direction'); r.flag('Rush event: falls with the treasure pinning it'); r.flag('Rush event: frees the treasure it pins')
    r.vec('Crush impact move rotation (pitch / yaw / roll)')
    use = r.b[r.o]; r.flag('Use crush point (Dandori)')
    if use:
        r.vec('Crush point')
    r.e8('Dandori Pikmin height type', {0: 'Low', 1: 'Middle', 2: 'High'})
    r.flag('Dandori Battle survivor leaf'); r.flag('Optional points on')
    m = r.count('Optional points (count)')
    for i in range(m):
        r.vec('Optional point %d' % (i + 1))
    m2 = r.count('Optional point priorities (count)')
    for i in range(m2):
        r.i32('Optional point priority %d' % (i + 1))
    if r.o != len(b):
        raise ValueError('size')
    return r.f, r.o


PELPLANT = {0: '1 pellet', 1: '5 pellets', 2: '10 pellets', 3: '20 pellets'}
COLOURS = {0: 'Red', 1: 'Blue', 2: 'Yellow', 3: 'Rock', 4: 'Winged', 5: 'Purple', 6: 'White', 7: 'Ice', 9: 'Glow', 15: 'Random (changes)', 16: 'not set'}


def pelplant(b: bytes):
    """pellet posy (game struct PelplantAIParameter: the per-placement fields, checked on every game posy)"""
    if len(b) != 26:
        raise ValueError('size')
    r = _L(b)
    r.e8('Pellet size', PELPLANT); r.e8('Pellet colour', COLOURS); r.f32('Force-flowering time ratio')
    r.i32('Petal direct damage'); r.i32('Petal durability'); r.i32('Petal fall rate'); r.f32('Time to grow a bud (s)'); r.f32('Time to grow the flower (s)')
    return r.f, r.o


def burrow(short, b):
    r = _L(b)
    r.s('Group tag (enemies with this tag use the burrow)')
    r.flag('Soft edge on')
    if short.startswith('BurrowDemejako'):
        n = r.count('Search angle bounds (count)')
        for i in range(n):
            r.f32('Bound %d: angle range (deg)' % (i + 1)); r.f32('Bound %d: angle offset (deg)' % (i + 1))
    if r.o != len(b):
        raise ValueError('size')
    return r.f, r.o


def group_drop(b: bytes):
    """Group Drop Manager (DDT reader + game struct): drops something once all enemies of a group are beaten"""
    for ff in (False, True):
        try:
            r = _L(b)
            r.f32('Grouping radius')
            n = r.count('Ignored creatures (count)')
            for i in range(n):
                r.s('Ignored creature %d (CID)' % (i + 1))
            _drop_part(r, ff)
            return r.f, r.o
        except (ValueError, struct.error, IndexError):
            continue
    return None


def drop_base(b: bytes, enemy=False):
    """where the drop list starts: 20 (after an enemy territory), 0 (object header) or None (block has no drop list)"""
    try:
        teki_ai(b)
        return 20
    except (ValueError, struct.error, IndexError):
        pass
    if enemy:
        return None
    try:
        obj_header(b)
        return 0
    except (ValueError, struct.error, IndexError):
        return None


def parse_drops(b: bytes, base=20):
    """-> {drops: [{id, min, max, chance, cls, custom, flags, raw:{regist, cond, custom_f, territory}}], list_start, list_end, ids_start, ids_end}"""
    o = base
    n = struct.unpack_from('<i', b, o)[0]; o += 4
    drops = []
    for _ in range(n):
        d = {}
        d['id'], d['min'], d['max'], d['chance'] = struct.unpack_from('<qiif', b, o); o += 20
        reg = b[o:o + 4]; o += 4
        c0 = o
        if b[o] == 1:
            o += 4 + 1 + 4
            _, o = _str(b, o); o += 1
        else:
            o += 4
        cond = b[c0:o]
        d['cls'], o = _str(b, o)
        d['custom'], o = _str(b, o)
        cf = b[o:o + 4]; o += 4
        d['flags'] = struct.unpack_from('<h', b, o)[0]; o += 2
        t0 = o
        o += 4 + (20 if b[t0] else 0)
        d['raw'] = {'regist': reg, 'cond': cond, 'custom_f': cf, 'territory': b[t0:o]}
        drops.append(d)
    if struct.unpack_from('<i', b, o)[0] != -1:
        raise ValueError('no drop list end marker')
    list_end = o
    o += 4
    _, o = _str(b, o)
    o += 36 + 2 + 4 + 4 + 12
    ids_start = o
    k = struct.unpack_from('<i', b, o)[0]
    ids_end = o + 4 + 8 * k
    ids = [struct.unpack_from('<q', b, o + 4 + 8 * j)[0] for j in range(k)]
    return {'drops': drops, 'list_end': list_end, 'ids_start': ids_start, 'ids_end': ids_end, 'ids': ids}


def write_drops(b: bytes, spec, new_id, base=20, enemy_drop=None):
    """spec: [{cls, min, max, chance, flags?, keep?: index of an existing drop}] -> new bytes. new_id(i) gives a fresh 64-bit id.
    enemy_drop(cls) -> (flags, territory bytes) or None: a NEW drop that is an enemy gets the game's flags for enemy drops and its own territory
    (the game's eggs / Waddlequaff write one into every enemy they drop; without it a dropped enemy has no area to look for targets in)"""
    p = parse_drops(b, base)
    out = bytearray(b[:base]) + struct.pack('<i', len(spec))
    ids = []
    for i, s in enumerate(spec):
        old = p['drops'][s['keep']] if s.get('keep') is not None and s['keep'] < len(p['drops']) else None
        did = old['id'] if old else new_id(i)
        if not old:
            ids.append(did)
        raw = old['raw'] if old else {'regist': b'\0\0\0\0', 'cond': b'\0\0\0\0', 'custom_f': b'\0\0\0\0', 'territory': b'\0\0\0\0'}
        ed = enemy_drop(s['cls']) if enemy_drop and not old else None
        if ed:
            s = dict(s, flags=ed[0]); raw = dict(raw, territory=ed[1])
        out += struct.pack('<qiif', did, int(s.get('min', 1)), int(s.get('max', s.get('min', 1))), float(s.get('chance', 1.0)))
        out += raw['regist'] + raw['cond'] + _enc_str(s['cls']) + _enc_str(old['custom'] if old else 'None') + raw['custom_f']
        out += struct.pack('<h', int(s.get('flags', old['flags'] if old else 2))) + raw['territory']
    # the id list: the original one (the game's does not always match its entries), minus removed drops, plus new ones
    kept = {p['drops'][x['keep']]['id'] for x in spec if x.get('keep') is not None and x['keep'] < len(p['drops'])}
    removed = {d['id'] for d in p['drops']} - kept - {-1}
    ids = [x for x in p['ids'] if x not in removed] + ids
    out += b[p['list_end']:p['ids_start']]
    out += struct.pack('<i', len(ids)) + b''.join(struct.pack('<q', x) for x in ids)
    out += b[p['ids_end']:]
    return bytes(out)


# ------------------------------------------------------------------------------------------------ enemy paths (GSpline* objects)
# ActorParameter block of a path object: <common header> int32 n, n x point, <tail: loop flag, path tag name ...>
# point (65 bytes) = InVal f32, position xyz, arrive tangent xyz, leave tangent xyz, rotation pitch/yaw/roll, scale xyz, curve mode u8
PT = struct.Struct('<f3f3f3f3f3fB')


def parse_spline(b: bytes):
    best = None
    for c in _spline_candidates(b):
        if best is None or len(c['points']) > len(best['points']):
            best = c
    if best is None:
        raise ValueError('no path points found')
    return best


def _spline_candidates(b: bytes):
    import math
    for k in range(8, min(len(b) - 4, 400)):
        n = struct.unpack_from('<i', b, k)[0]
        if not (1 <= n <= 256) or k + 4 + n * PT.size > len(b):
            continue
        pts, ok = [], True
        for i in range(n):
            v = PT.unpack_from(b, k + 4 + i * PT.size)
            if abs(v[0] - i) > 1e-4 or v[-1] > 5 or not all(math.isfinite(x) and abs(x) < 1e6 for x in v[1:16]) or not all(0.01 < x < 100 for x in v[13:16]):
                ok = False; break
            pts.append({'pos': list(v[1:4]), 'arrive': list(v[4:7]), 'leave': list(v[7:10]), 'rot': list(v[10:13]), 'scale': list(v[13:16]), 'mode': v[16]})
        if ok:
            tail = b[k + 4 + n * PT.size:]
            tag, tag_off = None, None
            for j in range(len(tail) - 5):                       # first length-prefixed name in the tail = the path's tag
                L = struct.unpack_from('<i', tail, j)[0]
                if 5 <= L <= 64 and j + 4 + L <= len(tail) and tail[j + 3 + L] == 0 and all(48 <= c < 123 for c in tail[j + 4:j + 3 + L]):
                    tag = tail[j + 4:j + 3 + L].decode(); tag_off = k + 4 + n * PT.size + j; break
            yield {'count_off': k, 'points': pts, 'end': k + 4 + n * PT.size, 'tag': tag, 'tag_off': tag_off}


def write_spline(b: bytes, points, tangents=None, modes=None):
    """points: [[x, y, z] relative to the object] -> new block; tangents are left to the game (curve mode auto).
    tangents / modes (S87, ziplines: the game's wires carry their own tangents, mode 4 = CurveBreak): written as given, each point's rotation
    = pitch / yaw of its tangent like the game's points"""
    p = parse_spline(b)
    old = p['points']
    out = bytearray(b[:p['count_off']]) + struct.pack('<i', len(points))
    for i, q in enumerate(points):
        o = old[i] if i < len(old) else (old[-1] if old else None)
        if tangents is None and i < len(old) and all(abs(float(a) - b_) < 0.01 for a, b_ in zip(q, old[i]['pos'])):
            out += b[p['count_off'] + 4 + i * PT.size:p['count_off'] + 4 + (i + 1) * PT.size]      # untouched point: exact original bytes
            continue
        mode = modes[i] if modes else o['mode'] if o else 0                                          # keep the path's curve style (sharp / smooth)
        rot, sc = (o['rot'], o['scale']) if o else ([0, 0, 0], [1, 1, 1])
        tg = [0.0] * 3
        if tangents is not None:
            tg = [float(v) for v in tangents[i]]
            rot = [math.degrees(math.atan2(tg[2], math.hypot(tg[0], tg[1]))), math.degrees(math.atan2(tg[1], tg[0])), 0.0]
        out += PT.pack(float(i), *map(float, q), *tg, *tg, *rot, *sc, mode)
    out += b[p['end']:]
    return bytes(out)


def write_spline_tag(b: bytes, tag: str):
    """the path's name (tag, the name enemies give as 'Path name to follow') replaced; the block grows / shrinks with it (user 2026-10-29: a new path
    with a name that is already used gets a name of its own)"""
    p = parse_spline(b)
    if p.get('tag_off') is None or not re.fullmatch(r'[A-Za-z0-9_]{1,60}', tag or ''):
        raise ValueError('no path name to replace' if p.get('tag_off') is None else 'bad path name %r' % tag)
    o = p['tag_off']; L = struct.unpack_from('<i', b, o)[0]
    raw = tag.encode('ascii')
    return bytes(b[:o]) + struct.pack('<i', len(raw) + 1) + raw + b'\x00' + bytes(b[o + 4 + L:])


# ------------------------------------------------------------------------------------------------ more layouts (Dandori Desktop's readers)
PIKMIN = {0: 'Red', 1: 'Blue', 2: 'Yellow', 3: 'Rock', 4: 'Winged', 5: 'Purple', 6: 'White', 7: 'Ice', 8: 'Bean', 9: 'Glow', 16: 'not set'}     # 8 Bean: the cut type (2026-11-01 Bean Pikmin mod)
LEAVES = {0: 'Leaf', 1: 'Bud', 2: 'Flower'}
IDLE = {0: 'None', 1: 'RideAndJump', 2: 'Guidance', 3: 'GatherInCircle', 4: 'AvatarPikminWatch', 5: 'AvatarPikminStretch', 6: 'RunAroundHappy', 7: 'AmazeByHappySneeze'}
PORTAL = {1: 'Cave entrance', 2: 'Cave exit', 3: 'Up portal', 4: 'Hole down (cave)', 5: 'Madori portal', 6: 'Hole down (overworld)', 7: 'Shop', 8: 'Arena', 9: 'Home', 10: 'Initial portal move', 11: 'Exit portal', 12: 'Extra cave portal'}
WALK = {0: 'Random', 1: 'Search', 2: 'Escape', 3: 'Appear', 4: 'ChasePlayer'}
QUEEN = {0: 'SleepStart', 1: 'Born', 2: 'BornAndRock', 3: 'FallBaby'}


class _L(_R):
    def e8(self, label, choices):
        self.u8(label); self.f[-1]['choices'] = choices

    def area(self, label, sphere=True):
        self.vec(label + ' centre'); self.f32(label + ' half height'); self.f32(label + ' radius'); self.f32(label + ' angle')
        if sphere:
            self.f32(label + ' sphere radius')

    def skip_s(self):
        n = struct.unpack_from('<i', self.b, self.o)[0]; self.o += 4 + n


def _drop_entries(r, n, with_id=True):
    for i in range(n):
        p = 'Drop %d: ' % (i + 1)
        if with_id:
            r.i64(p + 'id')
        r.i32(p + 'min count'); r.i32(p + 'max count'); r.f32(p + 'chance (0-1)'); r.flag(p + 'register as generator')
        if r.b[r.o] == 1:
            r.flag(p + 'has condition'); r.u8(p + 'condition type'); r.i32(p + 'condition number'); r.s(p + 'condition name'); r.o += 1
        else:
            r.flag(p + 'has condition')
        r.s(p + 'object (class)'); r.s(p + 'custom parameter'); r.f32(p + 'custom number'); r.i16(p + 'game rule flags')
        has_t = r.b[r.o]; r.flag(p + 'own territory')
        if has_t:
            r.vec(p + 'territory centre'); r.f32(p + 'territory half height'); r.f32(p + 'territory radius')


def _teki_extra(name, b, o):
    """per-enemy fields after the common enemy block"""
    r = _L(b); r.o = o
    if name in ('KumaChappy', 'Patroller'):
        r.s('Path name to follow'); r.f32('Give up distance')
    elif name == 'HageDamagumo':
        r.s('Path name to follow'); r.flag('Straddle'); r.area('Rest search'); r.flag('Walk the path from the start'); r.flag('Own life'); r.f32('Own life value'); r.flag('Already appeared'); r.f32('Fight camera distance')
    elif 'PanModoki' in name:
        r.s('Route name'); r.s('Hide area name')
    elif name in ('Futakuchi', 'YukiFutakuchi'):
        # some copies (Cave016_F13 Armored Cannon Larva, 270 bytes) have 3 more bytes before 'Rock mode' (00 00 00): the boulder path name was not found
        if not _str_ok(b, r.o + 1):
            k = next((k for k in range(1, 5) if _str_ok(b, r.o + k + 1)), 0); r.o += k
        r.e8('Rock mode', {0: 'Straight', 1: 'Path'}); r.s('Path name'); r.area('Path search'); r.area('Attack area', False); r.flag('Fixed caution centre'); r.flag('Invisible when disappearing'); r.area('Caution area')
    elif name in ('FutakuchiAdult', 'YukiFutakuchiAdult'):
        r.area('Attack area'); r.flag('Path type')
        for k in ('Path attack', None):
            pass
        for p in ('Path attack', 'Attack'):
            if p == 'Attack':
                r.s('Path name')
            r.f32(p + ' loop wait min'); r.f32(p + ' loop wait max'); r.f32(p + ' sign min'); r.f32(p + ' sign max'); r.f32(p + ' interval'); r.f32(p + ' interval after hit')
        r.flag('Creates icicles'); r.f32('Escape time min'); r.f32('Escape time max')
        if name == 'FutakuchiAdult':
            r.f32('Vacuum half height')
        r.area('Caution area'); r.f32('Wait-to-wander ratio')
    elif name.startswith('AmeBozu'):
        r.flag('Appears on search'); r.s('Path name'); r.f32('Hide time min'); r.f32('Hide time max'); r.flag('Appear at a fixed place'); r.f32('Appear search radius'); r.e8('Walk type', WALK); r.s('Message name')
    elif name == 'Baby':
        r.flag('Patrol'); r.s('Search point name')
    elif name == 'BigUjinko':
        r.flag('No burrow'); r.flag('Patrol'); r.s('Search area name')
    elif name == 'DodoroEgg':
        r.s('Path name'); r.f32('Spawn timer'); r.flag('Use parent drops'); r.flag('Play appear cutscene once'); r.f32('Spawn timer after cutscene'); r.s('Second path name'); r.i32('Linked obstacle generator id')
    elif name == 'Queen':
        r.e8('Start mode', QUEEN)
        for k in ('Rock height min', 'Rock height max', 'Rock spawn radius', 'Rock spawn offset Y', 'Rock height min (far side)', 'Rock height max (far side)', 'Rock spawn radius (far side)', 'Birth speed', 'Child search radius', 'Falling larva radius'):
            r.f32(k)
        r.i32('Falling larva count'); r.f32('Shake-off distance')
    elif name == 'DamagumoCannon':
        r.s('Path name'); r.flag('Straddle'); r.flag('Already appeared'); r.area('Go-home search'); r.area('Caution area'); r.area('Rest search')
    elif name == 'Yamashinju':
        r.f32('Pearl drop scale'); r.s('Dropped object'); r.s('Custom parameter')
    elif name == 'BigChappy':
        r.flag('Hidden at start'); r.vec('Hide offset')
    elif 'Kurage' in name:
        r.f32('Eat range at birth'); r.flag('Falls at start'); r.area('Rest search'); r.u8('Sub component flags')
    else:
        return []
    return r.f


def obj_head(b, freeze_flag):
    """the drop-list block most work objects start with (gates, valves, geysers, sticky floors ...)"""
    r = _L(b)
    _drop_part(r, freeze_flag)
    r.flag('Ignore later task'); r.flag('Hide "complete" UI'); r.vec('Complete UI offset'); r.flag('Optimise water context')
    r.flag('No soft edge'); r.flag('No soft edge (from)'); r.flag('No soft edge (to)')
    r.s('Linked camera zone id'); r.s('Linked warp id'); r.s('Path blocker id')
    m = r.b[r.o]; r.u8('Escape points (count)')
    for i in range(m):
        r.vec('Escape point %d' % (i + 1))
    r.flag('Optional points on')
    m = r.count('Optional points (count)')
    for i in range(m):
        r.vec('Optional point %d' % (i + 1))
    m = r.count('Optional point priorities (count)')
    for i in range(m):
        r.i32('Optional point priority %d' % (i + 1))
    return r


def nora(b):
    r = _L(b)
    r.i32('Wild Pikmin: how many'); r.f32('Spawn radius'); r.f32('No-spawn radius'); r.e8('Pikmin colour', PIKMIN); r.flag('Thinning on'); r.e8('Head (leaf / bud / flower)', LEAVES)
    r.i32('Thin from followers'); r.i32('Thin from all'); r.flag('Thin into sprouts'); r.i32('Sprout colour change: follower number'); r.e8('Sprout colour change: from', PIKMIN)
    r.flag('Reserved birth'); r.flag('No forced sprouts'); r.flag('Wrestling'); r.e8('Sprout colour', PIKMIN); r.s('Idle preset'); r.flag('Point light'); r.e8('Group idle', IDLE)
    r.flag('Whistle does not call them'); r.vec('Sprout offset'); r.f32('AI wait time')
    n = r.count('Extra spawns (count)')
    for i in range(n):
        p = 'Extra %d: ' % (i + 1)
        r.s(p + 'object'); r.s(p + 'survivor key'); r.f32(p + 'custom number'); r.i16(p + 'game rule flags')
        t = r.b[r.o]; r.flag(p + 'own territory')
        if t:
            r.vec(p + 'territory centre'); r.f32(p + 'territory half height'); r.f32(p + 'territory radius')
    r.flag('Optional points on')
    m = r.count('Optional points (count)')
    for i in range(m):
        r.vec('Optional point %d' % (i + 1))
    return r.f, r.o


def spawner(b):
    r = _L(b)
    for k in ('Triggered by the Captain', 'Triggered by Pikmin', 'Triggered by Captain + Pikmin', 'Triggered by carrying', 'Triggered by enemy control', 'Do not overlap'):
        r.flag(k)
    r.vec('Trigger area centre'); r.f32('Trigger half height'); r.f32('Trigger radius'); r.f32('Trigger angle'); r.f32('Trigger sphere radius')
    r.s('Spawn mode ("FallStart" = falls in)'); r.i32('(reserved)'); r.vec('Spawn location'); r.flag('Random spawn angle'); r.f32('Spawn angle'); r.f32('Spawn speed X'); r.f32('Spawn speed Y')
    r.flag('Spawn forever'); r.f32('Spawn interval (s)'); r.i32('Max at once'); r.i32('Max total'); r.flag('Random rotation'); r.flag('No drops')
    r.s('Spawned object (class)'); r.s('Custom parameter'); r.f32('Custom number'); r.i16('Game rule flags')
    t = r.b[r.o]; r.flag('Own territory')
    if t:
        r.vec('Territory centre'); r.f32('Territory half height'); r.f32('Territory radius')
    r.f32('Invasion start time ratio')
    return r.f, r.o


def portal(b):
    r = _L(b)
    r.e8('Portal type', PORTAL); r.i32('Portal number'); r.s('Goes to level'); r.s('Goes to sub level'); r.i32('Arrives at portal id'); r.i32('(reserved)')
    r.s('Cutscene entering'); r.i32('(reserved)'); r.s('Cutscene leaving'); r.i32('(reserved)')
    n = r.count('Checkpoint levels (count)')
    for i in range(n):
        r.s('Checkpoint level %d' % (i + 1))
    r.i32('Arrives at base camp id'); r.flag('Initial portal move'); r.flag('Disabled after exit'); r.i32('(reserved)'); r.f32('Play animation distance'); r.i32('(reserved)'); r.i32('Map marker priority')
    r.i32('Pikmin not allowed (flags)'); r.flag('Disabled when wearing Flare guard')
    if len(b) - r.o >= 24:                       # the trigger where 'enter?' shows: its size and its WORLD position (60 cm over the object's point in every game portal);
        r.f32('Trigger size 1'); r.f32('Trigger size 2'); r.f32('Trigger size 3')      # the build moves it with the object (S73)
        r.vec('Trigger position (world)')
    return r.f, r.o


def drop_box(b):
    """pots, jellies, dirt mounds: a plain drop list"""
    r = _L(b)
    n = r.count('Contents (number of entries)')
    _drop_entries(r, n)
    return r.f, r.o


def describe_named(short, sec, part, b, version_flag=None):
    """named fields for a block, or None if no layout applies. short = class name without the leading G (DDT creature id)"""
    if (sec, part) == ('Life', 'Dynamic') and len(b) >= 8:
        r = _L(b); r.f32('Maximum health (this object)'); r.f32('Health (this object)')
        return r.f, r.o
    if (sec, part) == ('PortalTrigger', 'Static'):
        return portal(b)
    if (sec, part) == ('WarpTrigger', 'Static') and len(b) >= 8:      # warp trigger (WarpTriggerComponent): WarpLocationList (world positions) + LinkObjID
        r = _L(b); n = r.count('Warp targets (count)')
        for i in range(n):
            r.vec('Takes you to %d' % (i + 1))
        r.s('Linked object id'); return r.f, r.o
    if (sec, part) == ('AI', 'Dynamic'):
        return ai_dynamic(short, b)
    if part == 'Static' and sec in ('NavMeshTrigger', 'WaterTrigger', 'PopPlace', 'Life', 'ActorParameter'):
        return other_blocks(short, sec, b)
    if (sec, part) != ('AI', 'Static'):
        return None
    if short.startswith('NpcEdit') and len(b) >= 5:   # every NPC (Rescue Corps, leaflings, sleeping castaways, the guide): its character id first
        r = _L(b)                                       # (DT_NpcInfo row: SV026, LF002, SVSleep000 ...; user 2026-11-16 "no way to set which npc this is")
        r.s('Which NPC (character id)'); return r.f, r.o
    if 'NoraSpawner' in short:
        return nora(b)
    if short.startswith('Pelplant'):
        return _soft(pelplant, b)
    if short.startswith(('Ota', 'Survivor', 'OnyonCarry')):
        return _soft(carryable, b)
    if short == 'GroupDropManager':
        return group_drop(b)
    if short == 'ActorSpawner':
        return spawner(b)
    if 'CrackP' in short or 'CrushJelly' in short or 'Tateana' in short:
        return drop_box(b)
    if short.startswith('Valve'):                    # valve: header, then (all 6 game valves) 100.0, a flag, its own id ("valve0": the sprinkler's Valve id), two numbers
        for ff in (False, True):
            try:
                r = obj_head(b, ff)
                o0 = r.o
                r.f32('Unknown number (100 in every valve)'); r.flag('Unknown flag'); r.s('Valve id'); r.i32('Unknown number A'); r.i32('Unknown number B')
                if r.o == len(b):
                    return r.f, r.o
                r = obj_head(b, ff); return r.f, r.o
            except (ValueError, struct.error, IndexError):
                continue
        return None
    if any(x in short for x in ('Gate', 'Valve', 'StickyFloor', 'Geyser', 'RopeFishing', 'PressFloor', 'Zipline')) and 'StickyFloorParts' not in short:
        for ff in (False, True):
            try:
                r = obj_head(b, ff)
                return r.f, r.o
            except (ValueError, struct.error, IndexError):
                continue
        return None
    return _with_header(b, ai_fixed(short, b))


def _with_header(b, fx):
    """the common object header (drop list etc., the enemy layout with or without territory) + the class's own fields after it"""
    hdr = None
    for fn in (teki_ai, obj_header):
        try:
            hdr = fn(b); break
        except (ValueError, struct.error, IndexError):
            continue
    if hdr is None:
        return fx
    hf, hend = hdr
    if not fx:
        return hf, hend
    ff, fend = fx
    first = min((x['off'] for x in ff), default=fend)
    return [x for x in hf if x['off'] + x['len'] <= first] + ff, max(fend, hend)


def _soft(fn, *a):
    try:
        return fn(*a)
    except (ValueError, struct.error, IndexError):
        return None


def teki_named(short, b):
    if short.startswith('Burrow'):
        return burrow(short, b)
    if short == 'MiniMochi' and len(b) == 20:
        r = _L(b); r.vec('Territory centre'); r.f32('Territory half height'); r.f32('Territory radius')
        return r.f, r.o
    f, end = teki_ai(b)
    try:
        extra = _teki_extra(short, b, end)
        if extra:
            e2 = extra[-1]['off'] + extra[-1]['len']
            if e2 > len(b):
                raise ValueError
            return f + extra, e2
    except (ValueError, struct.error, IndexError):
        pass
    # (2026-12-06) some copies carry 4 more bytes before the creature's own part (Waterwraith: Cave014 F00 / F01 / F03 are 234 bytes, F02 230):
    # read it 4 bytes later, kept only when it then ends exactly at the end of the data
    try:
        extra = _teki_extra(short, b, end + 4)
        if extra and extra[-1]['off'] + extra[-1]['len'] == len(b):
            return f + extra, len(b)
    except (ValueError, struct.error, IndexError):
        pass
    return f, end


# ------------------------------------------------------------------------------------------------ fixed-offset readers (objects with the common 155-byte AI header; +4 in newer data)
def _at(b, off):
    r = _L(b); r.o = off; return r


def _str_ok(b, o):
    if o + 4 > len(b):
        return False
    n = struct.unpack_from('<i', b, o)[0]
    return 1 <= n <= 96 and o + 4 + n <= len(b) and b[o + 3 + n] == 0 and all(32 <= c < 127 for c in b[o + 4:o + 3 + n])


def _hdr(b, base=155, need_str=True):
    if not need_str:                 # no string to recognise the start by: the object header itself says where it ends (155, or 159 in the layout with the extra
        try:                         # 'freeze' flag - String, DownWall, Branch_Long, camps, WaterBoxNav were read 4 bytes early in that layout)
            h = obj_header(b)[1]
            if h in (base, base + 4):
                return h
        except (ValueError, struct.error, IndexError):
            pass
    for off in (base, base + 4):
        if not need_str or _str_ok(b, off):
            return off
    raise ValueError('header')


def ai_fixed(short, b):
    try:
        return _ai_fixed(short, b)
    except (ValueError, struct.error, IndexError):
        return None


DECO_TYPE = dict(enumerate(['Rainy day', 'Donuts', 'Snow', 'Ladybug', 'Station', 'Bus', 'Pet bottle', 'Bee', 'Sushi', 'Shellfish', 'Ice cream', 'Boat', 'Chess',
                             'Fashion', 'Duck', 'Domino', 'Cup', 'Cheese', 'Fish', 'Fried shrimp', 'Pumpkin', 'Mushroom', 'Acorn', 'Pinecone']))   # EPikminDecoType (1.1.1)


def _upd110(short, b):
    """object types added in update 1.1.0 (ROADMAP_V3 P7): fields named from the 1.1.1 class list (sdk111/reflection.json) where the bytes of EVERY
    game copy follow the field order and types; the rest of a block is left as it is (not shown, never written)"""
    if short.startswith('OjamaBlockAir_') and 'Camera' in short and len(b) == 20:      # FOjamaBlockPhotoAIParameter: walls that open for a photo
        r = _at(b, 0); r.f32('Camera in threshold'); r.i32('Check distance'); r.flag('Camera wall collision'); r.flag('Check the distance'); r.flag('Check the camera height')
        return r.f, r.o
    if short == 'MoveAssist' and len(b) == 25:                                         # MoveAssistAIComponent (+ 12 bytes not known yet)
        r = _at(b, 0); r.e8('Assist type', {0: 'Block', 1: 'Override'}); r.f32('Assist angle'); r.f32('Stick override time (s)'); r.flag('Assist reverse')
        return r.f, r.o
    if short == 'DecoSpawnerLock':                                                     # FDecoSpawnerAIParameter: the decor Pikmin (+ numbers not known yet)
        r = _at(b, 4); r.e8('Pikmin colour', {k: v for k, v in PIKMIN.items() if k < 8}); r.e8('Decor type', DECO_TYPE); r.o += 1; r.s('Idling preset id')
        return r.f, r.o
    return None


def _ai_fixed(short, b):
    u = _upd110(short, b) if short.startswith(('OjamaBlockAir_', 'MoveAssist', 'DecoSpawnerLock')) else None
    if u:
        return u
    if any(x in short for x in ('TriggerDoor', 'Switch')) or short == 'Conveyor265uu':
        r = _at(b, _hdr(b)); r.s('Switch id (links to the switch / door / conveyor with the same id)'); return r.f, r.o
    if any(x in short for x in ('Tunnel', 'WarpCarry', 'HappyDoor')):
        r = _at(b, _hdr(b, need_str=False)); r.s('Warp id (both ends share it)'); return r.f, r.o     # 2 cave warps of update 1.1.x have the 159 header
    if 'Circulator' in short:
        o = _hdr(b) if _str_ok(b, 155) or _str_ok(b, 159) else 159
        r = _at(b, o); r.s('Switch id'); r.flag('Long wind'); r.vec('Nav link right end'); return r.f, r.o
    if short.startswith('WaterBox') and short != 'WaterBoxNav' or short.startswith('SwampBox'):
        # FWaterLevel (SDK): switch id, change distance, change time, interval, bInitWaterLevelDown, generator index, bUseSunMeter, change start time ...
        # (user 2026-10-29 "how can i set it to low tide": Serene Shores' 10 tide boxes all start low and turn at 0.5 of the day)
        r = _at(b, _hdr(b)); r.s('Water switch id'); r.f32('Water level change distance'); r.f32('Water level change time'); r.f32('Water level change interval')
        if b[r.o] <= 1 and not any(b[r.o + 1:r.o + 4]):
            r.flag('Starts low (low tide first)')
        else:
            r.o += 4
        r.f32('Generator index'); r.u8('Uses sun meter'); r.f[-1]['bool'] = r.f[-1]['value'] <= 1
        if r.o + 7 <= len(b):
            r.o += 3; r.f32('Tide turns at (part of the day)')
        return r.f, r.o
    if short == 'WaterBoxNav':
        r = _at(b, _hdr(b, need_str=False)); r.flag('Oatchi only'); r.vec('Right offset'); return r.f, r.o
    if 'Mizunuki' in short:
        r = _at(b, _hdr(b)); r.s('Water box id'); return r.f, r.o
    if 'MoveFloor' in short and short != 'MoveFloorSlowTrigger':
        for off in (155, 159):
            try:
                r = _at(b, off); r.f32('Wait time (s)'); r.f32('Move speed'); r.flag('Warp actor on'); r.vec('Warp offset')
                n = r.count('Path points (count)')
                for i in range(n):
                    r.f32('Point %d key' % (i + 1)); r.vec('Point %d position' % (i + 1)); r.vec('Point %d arrive tangent' % (i + 1)); r.vec('Point %d leave tangent' % (i + 1))
                    r.vec('Point %d rotation' % (i + 1)); r.vec('Point %d scale' % (i + 1)); r.u8('Point %d curve mode' % (i + 1))
                if r.o <= len(b):
                    return r.f, r.o
            except (ValueError, struct.error, IndexError):
                continue
        return None
    if short == 'Branch_Long':
        r = _at(b, _hdr(b, need_str=False)); r.f32('Jump height'); r.vec('Nav link right end'); return r.f, r.o
    if short.startswith('DownWall'):
        r = _at(b, _hdr(b, need_str=False)); r.flag('No air wall'); return r.f, r.o
    if short.startswith('XBox'):                            # boxes Pikmin push along a 2-point curve (all 5 game boxes: 301 bytes); point 1 = the box, point 2 = where it ends up
        r = _at(b, _hdr(b, need_str=False)); r.vec('Box setting (unknown)'); n = r.count('Push path points (count)')
        if not 0 < n < 9:
            return None
        for i in range(n):
            r.f32('Push point %d key' % (i + 1)); r.vec('Push point %d position' % (i + 1)); r.vec('Push point %d arrive tangent' % (i + 1)); r.vec('Push point %d leave tangent' % (i + 1))
            r.vec('Push point %d rotation' % (i + 1)); r.vec('Push point %d scale' % (i + 1)); r.u8('Push point %d curve mode' % (i + 1))
        return (r.f, r.o) if r.o == len(b) else None
    if short.startswith(('YBox', 'XBox')):                  # paper bags / boxes Pikmin push (PushGimmickAIComponent); offsets in the bag's own frame (X forward, Y right)
        h0 = _hdr(b, need_str=False)                         # 195-byte bags start right after the header, 199-byte ones (with the freeze flag) 4 bytes later
        for off in (h0, h0 + 4):
            try:
                r = _at(b, off); r.vec('Warp spot (offset from the bag)'); n = r.count('Fall points (count)')        # = the blueprint's WarpPos (0,150,30), NOT where it is pushed (GoalDist, blueprint)
                if not 0 < n < 9:
                    continue
                for i in range(n):
                    r.vec('Fall start %d (offset)' % (i + 1)); r.vec('Lands at %d (offset)' % (i + 1))
                if r.o == len(b):
                    return r.f, r.o
            except (ValueError, struct.error, IndexError):
                continue
        return None
    if short.startswith('BridgeFlexible') and len(b) > 60 and b[len(b) - 57:len(b) - 53] == struct.pack('<f', 150.0):
        # (2026-12-05: the i32 after the 150 is PiecePerPanel - one wall in Area002 Hero has 3 here and PiecePerPanel 3 in its level)
        # clay bridge (all 13 game bridges): the last 57 bytes are fixed (the id strings before them vary): ..., NeedColumnNum = the sections the Pikmin
        # build, ..., then the path over it from the start (0,-175,0) to the far end (0, 40 x sections + 160, 0) in the bridge's frame (+Y = across)
        L = len(b)
        r = _at(b, L - 57); r.f32('Unknown (150 in every bridge)'); r.i32('Pieces per section (multiplier)'); r.i32('Sections to build')
        r.o = L - 24; r.vec('Path start (offset)'); r.vec('Path end (offset)'); return r.f, r.o
    if short.startswith('WallFlexible') and len(b) > 20 and b[len(b) - 16:len(b) - 12] == struct.pack('<f', 80.0):
        # climbing wall (all 13 game walls): the last 16 bytes are fixed (strings before them vary): section size 80, 1 (3 in one wall), NeedColumnNum
        # (1..7 sections the Pikmin build), a flag (1 in two walls)
        L = len(b)
        r = _at(b, L - 16); r.f32('Section size (cm)'); r.i32('Pieces per section (multiplier)'); r.i32('Sections to build'); r.i32('Unknown flag')
        return r.f, r.o
    if short.startswith(('BridgeFlexible', 'WallFlexible')):     # clay bridge / climbing wall (BridgeFlexibleAIComponent / BuildWallFlexibleAIComponent: NeedColumnNum);
        r = _at(b, 159)                                              # all 13 bridges: the last number varies 5..12, the one before is 1 (walls: 1..3)
        r.f32('Section size (cm)'); r.i32('Pieces per section (multiplier)'); r.i32('Sections to build'); return r.f, r.o
    if short == 'String':
        r = _at(b, _hdr(b, need_str=False)); r.f32('Fall height'); return r.f, r.o
    if 'HandleBoard' in short:
        o = _hdr(b, 115)
        r = _at(b, o); r.s('Linked camera zone id'); r.s('Linked warp id'); r.s('Path blocker id'); r.o += 13; r.i32('Pikmin needed'); r.o += 4; r.vec('Nav link left'); r.vec('Nav link right'); return r.f, r.o
    if 'Camp' in short:
        r = _at(b, _hdr(b, need_str=False)); r.u8('Base camp id'); r.o += 3; r.flag('Disabled after exit'); r.f32('Safe radius'); r.vec('Safe area offset'); r.vec('Search bound'); r.o += 4
        r.f32('State change delay'); r.f32('Circling distance'); n = r.count('Enemy CID list (count)')
        for i in range(n):
            r.s('Enemy CID %d' % (i + 1))
        return r.f, r.o
    if short.startswith('Trampoline') and len(b) >= 183:
        # bouncy mushroom / trampolines (all 54 game copies, 183 or 187 bytes): the last 24 bytes = two landing spots in WORLD space. Mushroom +
        # wide trampoline: one on each side (the bounce goes on in the way you came); one way: both the same spot (AdjustAngle 60 / 135 / 180)
        r = _at(b, len(b) - 24); r.vec('Bounce landing spot 1'); r.vec('Bounce landing spot 2'); return r.f, r.o
    if short == 'Sprinkler':
        r = _at(b, 133); r.s('Path blocker id'); r.o += 13; r.s('Valve id'); r.o += 12; r.f32('Water range'); r.f32('Open time'); r.o += 4; r.f32('Splash effect height'); r.u8('Sprinkler only'); return r.f, r.o
    return None


def ai_dynamic(short, b, category=''):
    r = _L(b)
    try:
        if short.startswith(('BridgeFlexible', 'WallFlexible', 'SlopeBoth')):
            # BuildObjectAIComponent.PiecePutNum = the pieces already put in (all game overrides in the Objects levels match this i32, 2026-12-05)
            r.o = 12; r.i32('Pieces already put in')
        elif short in ('HikariStation', 'BridgeStation', 'KinkaiStation'):
            r.o = 36; r.i32('Pieces in the pile')
        elif 'Tateana' in short:
            r.o = 12; r.i32('Digs needed')
        elif 'Valve' in short:
            r.o = 12; r.u8('Pieces put in')
        elif 'Circulator' in short:
            r.o = 12; r.u8('Turned on at start')
        elif short.startswith('TanebiStation'):
            # bonfire altar: 1 = starts unlit. Proven 2026-12-05 on all 21 game altars that have the level's TanebiStationAIParameter.bInitOff
            # (Area002 Hero, Area004, Cave027, Cave028): bInitOff true <-> this i32 = 1, otherwise 0 (relay altars too)
            r.o = 16; r.i32('Starts unlit')
        elif short.startswith('WaterBox') or short.startswith('SwampBox'):
            r.o = 16; r.i32('Max Ice Pikmin after freezing')
        elif short == 'String':
            r.o = 12; r.u8('Already fallen')
        elif short.startswith('Pelplant') or short.startswith('Pellet'):
            r.e8('Pellet colour', PIKMIN)
        elif 'Gate' in short:
            r.o = 16; r.i32('First intact wall piece')
        elif category == 'Treasure' or 'Survivor' in short:
            if 'Survivor' in short:
                r.s('NPC info key')
            # stuck in a wall until Oatchi rushes it (2026-12-05: the 4 game treasures with it on - Area010 Relentless Spear, Wisdom Emblem, Pin Badge;
            # Cave025 Pin Badge + Love Emblem): then it falls to the landing spot (world), lying flat turned like itself (the game's turns = its yaw)
            r.flag('Stuck in a wall (Oatchi rush knocks it out)'); r.flag('Goes to its landing spot when it falls')
            r.f32('Landing turn X'); r.f32('Landing turn Y'); r.f32('Landing turn Z'); r.f32('Landing turn W'); r.vec('Landing spot')
        else:
            return None
    except (ValueError, struct.error, IndexError):
        return None
    return (r.f, r.o) if r.f and r.o <= len(b) else None


def actor_head(r):
    """the start of ActorParameter / Static that every placed object shares (10302 of the 10331 game entries of 1.1.1 read with it; LookTrigger
    differs). Names checked against the same objects' level files (umap) and class defaults: DemoBindName (Dandori Desktop + 'DayEndEnnmy02' ...),
    GenseiThemeName ('Amebozu_Boss' in Cave035 = a DT_MusicTheme row), AddActorTags ('BurningAirWallFlick00' = an air wall's SearchTagList),
    DistanceCullingParameterOverride (NiseBoss CullAIDistance 3200, Chaser / PanModoki bCullSearchDistance false), NightEnemyPathThreshold
    (HageDamagumo 1000). Three numbers after the cutscene name and the text after the theme are not named yet (left to the general reader)."""
    r.s('Cutscene name (DemoBindName)')
    r.o += 12
    r.s('Music theme (GenseiThemeName, a DT_MusicTheme row; None = none)')
    r.skip_s()
    for i in range(r.count('Tags (AddActorTags, count)')):
        r.s('Tag %d (air walls and others find it by this)' % (i + 1))
    r.f32('Culling: AI distance (CullAIDistance, -1 = default)')
    r.f32('Culling: search distance (CullSearchDistance, -1 = default)')
    r.flag('Culling: use the AI distance (bCullAIDistance)')
    r.flag('Culling: use the search distance (bCullSearchDistance)')
    r.f32('Night: path threshold (NightEnemyPathThreshold, -1 = default)')


def other_blocks(short, sec, b):
    r = _L(b)
    try:
        if sec == 'NavMeshTrigger':
            r.vec('Overlap box extent'); r.vec('Nav collision box extent'); n = r.count('Enemy CIDs (count)')
            for i in range(n):
                r.s('Enemy CID %d' % (i + 1))
            r.s('Path blocker id')
        elif sec == 'WaterTrigger' and short.startswith('SwampBox'):
            r.i32('Max Ice Pikmin'); r.o = 28; r.s('Ambient sound id'); r.u8('No sinking')
        elif sec == 'WaterTrigger':
            r.i32('Max Ice Pikmin'); r.o = 28; r.s('Ambient sound id')
        elif sec == 'PopPlace':
            r.e8('Spawns', {1: 'Treasure', 2: 'Candy', 3: 'Pellet', 4: 'Spotcap', 5: 'Happy nut', 6: 'Creature', 7: 'Star', 8: 'Bomb'}); r.i32('Group id'); r.i32('Max objects in range'); r.o += 4
            r.flag('Has territory'); r.flag('No search outside territory'); r.vec('Territory centre'); r.f32('Territory half height'); r.f32('Territory radius')
        elif sec == 'Life' and len(b) >= 12:
            r.f32('Max life'); r.f32('Starting life'); r.f32('Regeneration %')
        elif sec == 'ActorParameter':
            actor_head(r)
            if short.startswith(('WaterBox', 'SwampBox')):         # Dandori Desktop: one byte, then the radar map textures
                o, n = r.o, len(r.f)
                try:
                    r.o += 1; r.s('Radar map water texture (radarMapWBTexture)'); r.s('Radar map texture after the water level change')
                except (ValueError, struct.error, IndexError):
                    r.o = o; del r.f[n:]
        else:
            return None
    except (ValueError, struct.error, IndexError):
        return None
    return (r.f, r.o) if r.f and r.o <= len(b) else None
