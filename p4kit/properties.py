"""Tagged-property decoding and encoding for UE 4.26 export bodies.

Values are decoded into plain Python structures wrapped in Prop objects.
Anything whose layout is not certain (native struct serializers, FText
histories, maps with struct keys, ...) is kept as Raw bytes, and every
container is only accepted when it consumes exactly the bytes its tag
declares. That makes decode -> encode byte-identical, which the round-trip
test verifies across the whole game.
"""
import struct
from .uasset import Reader, Writer


class Raw:
    """Bytes kept verbatim because their layout is not modelled."""
    __slots__ = ('data',)

    def __init__(self, data):
        self.data = bytes(data)

    def __repr__(self):
        return f'Raw({len(self.data)} bytes)'


class Prop:
    """One tagged property. `value` depends on `type`, see decode_value."""
    __slots__ = ('name', 'type', 'array_index', 'struct_name', 'struct_guid', 'enum_name',
                 'inner_type', 'value_type', 'guid', 'value')

    def __init__(self, name, type, value=None, array_index=0, struct_name=None, struct_guid=b'\0' * 16,
                 enum_name='None', inner_type=None, value_type=None, guid=None):
        self.name, self.type, self.value, self.array_index = name, type, value, array_index
        self.struct_name, self.struct_guid, self.enum_name = struct_name, struct_guid, enum_name
        self.inner_type, self.value_type, self.guid = inner_type, value_type, guid

    def __repr__(self):
        return f'Prop({self.name!r}, {self.type}, {self.value!r})'


class StructValue:
    """A struct serialized as a nested tagged property list."""
    __slots__ = ('props',)

    def __init__(self, props):
        self.props = props


class ArrayValue:
    """ArrayProperty contents. For struct arrays, `inner` holds the inner tag."""
    __slots__ = ('items', 'inner')

    def __init__(self, items, inner=None):
        self.items, self.inner = items, inner


class ExportBody:
    """An export: its tagged properties followed by class-specific data."""
    __slots__ = ('props', 'guid_flag', 'rows', 'row_struct', 'tail', 'raw')

    def __init__(self):
        self.props, self.guid_flag, self.rows, self.row_struct, self.tail, self.raw = None, None, None, None, b'', None


SCALARS = {
    'Int8Property': '<b', 'Int16Property': '<h', 'IntProperty': '<i', 'Int64Property': '<q',
    'UInt16Property': '<H', 'UInt32Property': '<I', 'UInt64Property': '<Q',
    'FloatProperty': '<f', 'DoubleProperty': '<d',
}
OBJECT_REFS = ('ObjectProperty', 'ClassProperty', 'WeakObjectProperty', 'InterfaceProperty')
# Structs with native binary serializers in 4.26: name -> struct format.
NATIVE_STRUCTS = {
    'Vector': '<3f', 'Vector2D': '<2f', 'Vector4': '<4f', 'Rotator': '<3f', 'Quat': '<4f',
    'LinearColor': '<4f', 'Color': '<4B', 'IntPoint': '<2i', 'IntVector': '<3i',
    'Plane': '<4f', 'FrameNumber': '<i', 'DateTime': '<q', 'Timespan': '<q',
}
NATIVE_FIELDS = {
    'Vector': ('X', 'Y', 'Z'), 'Vector2D': ('X', 'Y'), 'Vector4': ('X', 'Y', 'Z', 'W'),
    'Rotator': ('Pitch', 'Yaw', 'Roll'), 'Quat': ('X', 'Y', 'Z', 'W'), 'LinearColor': ('R', 'G', 'B', 'A'),
    'Color': ('B', 'G', 'R', 'A'), 'IntPoint': ('X', 'Y'), 'IntVector': ('X', 'Y', 'Z'),
    'Plane': ('X', 'Y', 'Z', 'W'), 'FrameNumber': ('Value',), 'DateTime': ('Ticks',), 'Timespan': ('Ticks',),
}


# ---------------------------------------------------------------- decoding

def read_props(pkg, r):
    props = []
    while True:
        name = pkg.read_name(r)
        if name == 'None':
            return props
        kind = pkg.read_name(r)
        size, index = r.unpack('<ii')
        p = Prop(name, kind, array_index=index)
        if kind == 'StructProperty':
            p.struct_name = pkg.read_name(r)
            p.struct_guid = r.take(16)
        elif kind == 'BoolProperty':
            p.value = bool(r.u8())
        elif kind in ('ByteProperty', 'EnumProperty'):
            p.enum_name = pkg.read_name(r)
        elif kind in ('ArrayProperty', 'SetProperty'):
            p.inner_type = pkg.read_name(r)
        elif kind == 'MapProperty':
            p.inner_type = pkg.read_name(r)
            p.value_type = pkg.read_name(r)
        has_guid = r.u8()
        if has_guid > 1:
            raise ValueError('bad property guid flag')
        if has_guid:
            p.guid = r.take(16)
        if kind != 'BoolProperty':
            end = r.pos + size
            if end > r.end and kind == 'ArrayProperty' and p.inner_type == 'StructProperty':
                # a size left too big by a mod tool (Plucked's placement files, 2026-11-10: objects removed, sizes not updated): the game reads
                # the array by its element count, so do the same; writing stores the real sizes (only files that failed before take this path)
                sub = Reader(r.data, r.pos, r.end)
                p.value = decode_array(pkg, sub, p.inner_type, lenient=True)
                r.pos = sub.pos
                props.append(p)
                continue
            if end > r.end:
                raise ValueError('property exceeds its container')
            p.value = decode_value(pkg, Reader(r.data, r.pos, end), p, size)
            r.pos = end
        elif size:
            raise ValueError('BoolProperty with payload')
        props.append(p)


def _exact(r, fn):
    """Run fn(r); succeed only if it consumes the reader exactly."""
    start = r.pos
    try:
        value = fn(r)
        if r.pos == r.end:
            return value
    except (ValueError, IndexError, struct.error, UnicodeError, KeyError):
        pass
    r.pos = start
    return None


def decode_value(pkg, r, p, size):
    kind = p.type
    raw = Raw(r.data[r.pos:r.end])
    if kind in SCALARS:
        fmt = SCALARS[kind]
        if size != struct.calcsize(fmt):
            return raw
        value = r.unpack(fmt)[0]
        return raw if value != value else value  # NaN payloads would not survive re-packing
    if kind in OBJECT_REFS:
        return ObjectRef(r.i32()) if size == 4 else raw
    if kind in ('NameProperty',) or (kind in ('ByteProperty', 'EnumProperty') and size == 8):
        return NameValue(pkg.read_name(r)) if size == 8 else raw
    if kind == 'ByteProperty' and size == 1:
        return r.u8()
    if kind == 'StrProperty':
        v = _exact(r, lambda rr: StrValue(rr.fstring()))
        return v if v is not None else raw
    if kind in ('SoftObjectProperty', 'SoftClassProperty'):
        v = _exact(r, lambda rr: SoftPath(pkg.read_name(rr), rr.fstring()))
        return v if v is not None else raw
    if kind == 'TextProperty':
        v = _exact(r, lambda rr: decode_text(pkg, rr))
        return v if v is not None else raw
    if kind == 'StructProperty':
        v = _exact(r, lambda rr: decode_struct(pkg, rr, p.struct_name))
        return v if v is not None else raw
    if kind == 'ArrayProperty':
        v = _exact(r, lambda rr: decode_array(pkg, rr, p.inner_type))
        return v if v is not None else raw
    return raw


def decode_struct(pkg, r, struct_name):
    if struct_name in NATIVE_STRUCTS:
        values = list(r.unpack(NATIVE_STRUCTS[struct_name]))
        if any(v != v for v in values):
            raise ValueError('NaN in struct')
        return NativeStruct(struct_name, values)
    if struct_name == 'Guid':
        return Raw(r.take(16))
    return StructValue(read_props(pkg, r))


def decode_array(pkg, r, inner, lenient=False):
    count = r.i32()
    if count < 0:
        raise ValueError('negative array count')
    if inner == 'StructProperty':
        tag = Prop(pkg.read_name(r), pkg.read_name(r))
        size, tag.array_index = r.unpack('<ii')
        tag.struct_name = pkg.read_name(r)
        tag.struct_guid = r.take(16)
        if r.u8():
            tag.guid = r.take(16)
        if (size == 0 or lenient) and count > 0:
            # some mod tools (Plucked's placement files, 2026-11-10) write 0 as the size of a struct array; the game reads the elements without
            # it, so do the same: read 'count' structs from here (writing always stores the real size, encode_array)
            sub = Reader(r.data, r.pos, r.end)
            items = [decode_struct(pkg, sub, tag.struct_name) for _ in range(count)]
            r.pos = sub.pos
            return ArrayValue(items, tag)
        end = r.pos + size
        sub = Reader(r.data, r.pos, end)
        items = [decode_struct(pkg, sub, tag.struct_name) for _ in range(count)]
        if sub.pos != end:
            raise ValueError('struct array size mismatch')
        r.pos = end
        return ArrayValue(items, tag)
    if inner in SCALARS:
        items = list(r.unpack('<' + SCALARS[inner][1] * count))
        if any(v != v for v in items):
            raise ValueError('NaN in array')
        return ArrayValue(items)
    if inner in OBJECT_REFS:
        return ArrayValue([ObjectRef(v) for v in r.unpack(f'<{count}i')])
    if inner in ('NameProperty', 'EnumProperty'):
        return ArrayValue([NameValue(pkg.read_name(r)) for _ in range(count)])
    if inner == 'ByteProperty':
        if r.remaining() == count:
            return ArrayValue(list(r.take(count)))
        return ArrayValue([NameValue(pkg.read_name(r)) for _ in range(count)])
    if inner == 'BoolProperty':
        return ArrayValue([bool(b) for b in r.take(count)])
    if inner == 'StrProperty':
        return ArrayValue([StrValue(r.fstring()) for _ in range(count)])
    if inner in ('SoftObjectProperty', 'SoftClassProperty'):
        return ArrayValue([SoftPath(pkg.read_name(r), r.fstring()) for _ in range(count)])
    raise ValueError(f'unsupported array inner {inner}')


def decode_text(pkg, r):
    flags = r.u32()
    history = r.unpack('<b')[0]
    if history == -1:
        has = r.i32()
        return TextValue(flags, history, [r.fstring()] if has else [], has)
    if history == 0:
        return TextValue(flags, history, [r.fstring(), r.fstring(), r.fstring()])
    if history == 11:
        return TextValue(flags, history, [pkg.read_name(r), r.fstring()])
    raise ValueError('unsupported text history')


class ObjectRef:
    """Package index: >0 export, <0 import, 0 null."""
    __slots__ = ('index',)

    def __init__(self, index): self.index = index


class NameValue:
    __slots__ = ('text',)

    def __init__(self, text): self.text = text


class StrValue:
    __slots__ = ('text',)

    def __init__(self, text): self.text = text


class SoftPath:
    __slots__ = ('asset', 'sub_path')

    def __init__(self, asset, sub_path): self.asset, self.sub_path = asset, sub_path


class NativeStruct:
    __slots__ = ('struct_name', 'values')

    def __init__(self, struct_name, values): self.struct_name, self.values = struct_name, values


class TextValue:
    """FText. history -1: culture invariant [string]; 0: [namespace, key, source]; 11: [table, key]."""
    __slots__ = ('flags', 'history', 'parts', 'has_string')

    def __init__(self, flags, history, parts, has_string=1):
        self.flags, self.history, self.parts, self.has_string = flags, history, parts, has_string


def decode_export(pkg, export):
    body = ExportBody()
    data = export['raw']
    r = Reader(data)
    try:
        body.props = read_props(pkg, r)
    except (ValueError, IndexError, struct.error, UnicodeError):
        body.raw = data
        return body
    if r.remaining() >= 4:
        body.guid_flag = r.i32()
        if body.guid_flag not in (0, 1):
            r.pos -= 4
            body.guid_flag = None
        elif body.guid_flag == 1:
            body.guid_flag = (1, r.take(16))
    if export['class'].endswith('.DataTable') or export['class'].endswith('.CompositeDataTable'):
        start = r.pos
        try:
            count = r.i32()
            rows = []
            for _ in range(count):
                rows.append((pkg.read_name(r), read_props(pkg, r)))
            body.rows = rows
        except (ValueError, IndexError, struct.error, UnicodeError):
            r.pos = start
            body.rows = None
    body.tail = data[r.pos:]
    return body


# ---------------------------------------------------------------- encoding

def write_props(pkg, w, props):
    for p in props:
        pkg.write_name(w, p.name)
        pkg.write_name(w, p.type)
        payload = b'' if p.type == 'BoolProperty' else encode_value(pkg, p)
        w.pack('<ii', len(payload), p.array_index)
        if p.type == 'StructProperty':
            pkg.write_name(w, p.struct_name)
            w.put(p.struct_guid)
        elif p.type == 'BoolProperty':
            w.u8(1 if p.value else 0)
        elif p.type in ('ByteProperty', 'EnumProperty'):
            pkg.write_name(w, p.enum_name)
        elif p.type in ('ArrayProperty', 'SetProperty'):
            pkg.write_name(w, p.inner_type)
        elif p.type == 'MapProperty':
            pkg.write_name(w, p.inner_type)
            pkg.write_name(w, p.value_type)
        if p.guid is not None:
            w.u8(1)
            w.put(p.guid)
        else:
            w.u8(0)
        w.put(payload)
    pkg.write_name(w, 'None')


def encode_value(pkg, p):
    v = p.value
    w = Writer()
    if isinstance(v, Raw):
        return v.data
    if p.type in SCALARS:
        w.pack(SCALARS[p.type], v)
    elif isinstance(v, ObjectRef):
        w.i32(v.index)
    elif isinstance(v, NameValue):
        pkg.write_name(w, v.text)
    elif p.type == 'ByteProperty':
        w.u8(v)
    elif isinstance(v, StrValue):
        w.fstring(v.text)
    elif isinstance(v, SoftPath):
        pkg.write_name(w, v.asset)
        w.fstring(v.sub_path)
    elif isinstance(v, TextValue):
        encode_text(pkg, w, v)
    elif p.type == 'StructProperty':
        encode_struct(pkg, w, v)
    elif p.type == 'ArrayProperty':
        encode_array(pkg, w, p.inner_type, v)
    else:
        raise ValueError(f'cannot encode {p.type}')
    return w.bytes()


def encode_struct(pkg, w, v):
    if isinstance(v, Raw):
        w.put(v.data)
    elif isinstance(v, NativeStruct):
        w.pack(NATIVE_STRUCTS[v.struct_name], *v.values)
    else:
        write_props(pkg, w, v.props)


def encode_array(pkg, w, inner, v):
    w.i32(len(v.items))
    if inner == 'StructProperty':
        sub = Writer()
        for item in v.items:
            encode_struct(pkg, sub, item)
        payload = sub.bytes()
        t = v.inner
        pkg.write_name(w, t.name)
        pkg.write_name(w, t.type)
        w.pack('<ii', len(payload), t.array_index)
        pkg.write_name(w, t.struct_name)
        w.put(t.struct_guid)
        if t.guid is not None:
            w.u8(1)
            w.put(t.guid)
        else:
            w.u8(0)
        w.put(payload)
        return
    for item in v.items:
        if inner in SCALARS:
            w.pack(SCALARS[inner], item)
        elif isinstance(item, ObjectRef):
            w.i32(item.index)
        elif isinstance(item, NameValue):
            pkg.write_name(w, item.text)
        elif inner == 'BoolProperty':
            w.u8(1 if item else 0)
        elif inner == 'ByteProperty':
            w.u8(item)
        elif isinstance(item, StrValue):
            w.fstring(item.text)
        elif isinstance(item, SoftPath):
            pkg.write_name(w, item.asset)
            w.fstring(item.sub_path)
        else:
            raise ValueError(f'cannot encode array item of {inner}')


def encode_text(pkg, w, v):
    w.u32(v.flags)
    w.pack('<b', v.history)
    if v.history == -1:
        w.i32(v.has_string)
        for s in v.parts:
            w.fstring(s)
    elif v.history == 0:
        for s in v.parts:
            w.fstring(s)
    elif v.history == 11:
        pkg.write_name(w, v.parts[0])
        w.fstring(v.parts[1])


def encode_export(pkg, export):
    body = export['body']
    if body.raw is not None:
        return body.raw
    w = Writer()
    write_props(pkg, w, body.props)
    if body.guid_flag is not None:
        if isinstance(body.guid_flag, tuple):
            w.i32(1)
            w.put(body.guid_flag[1])
        else:
            w.i32(body.guid_flag)
    if body.rows is not None:
        w.i32(len(body.rows))
        for row_name, props in body.rows:
            pkg.write_name(w, row_name)
            write_props(pkg, w, props)
    w.put(body.tail)
    return w.bytes()
