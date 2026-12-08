"""Read and write cooked, unversioned UE 4.26 packages (.uasset + .uexp).

Pikmin 4 assets converted with `retoc to-legacy --version UE4_26` use this
layout. Every export body is parsed into tagged properties; bytes we do not
understand are kept verbatim, so load() followed by save() reproduces the
original files exactly. Editing a value and saving recomputes sizes and
offsets.
"""
import struct
from pathlib import Path

PACKAGE_TAG = 0x9E2A83C1


class Reader:
    def __init__(self, data, pos=0, end=None):
        self.data = data
        self.pos = pos
        self.end = len(data) if end is None else end

    def take(self, n):
        if n < 0 or self.pos + n > self.end:
            raise ValueError(f'read of {n} bytes past end at {self.pos}')
        value = self.data[self.pos:self.pos + n]
        self.pos += n
        return bytes(value)

    def unpack(self, fmt):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))

    def i32(self): return self.unpack('<i')[0]
    def u32(self): return self.unpack('<I')[0]
    def i64(self): return self.unpack('<q')[0]
    def u8(self): return self.take(1)[0]

    def fstring(self):
        n = self.i32()
        if n == 0:
            return ''
        if n > 0:
            if n > 1 << 20:
                raise ValueError('string too long')
            return FStr(self.take(n)[:-1].decode('latin-1'), 'ansi')
        if -n > 1 << 20:
            raise ValueError('string too long')
        return FStr(self.take(-n * 2)[:-2].decode('utf-16-le', 'surrogatepass'), 'wide')

    def remaining(self):
        return self.end - self.pos


class FStr(str):
    """A string read from a file, remembering whether it was stored as ANSI or UTF-16."""
    __slots__ = ('encoding',)

    def __new__(cls, text, encoding):
        s = super().__new__(cls, text)
        s.encoding = encoding
        return s


class Writer:
    def __init__(self):
        self.parts = []

    def put(self, b): self.parts.append(bytes(b))
    def pack(self, fmt, *v): self.parts.append(struct.pack(fmt, *v))
    def i32(self, v): self.pack('<i', v)
    def u32(self, v): self.pack('<I', v)
    def u8(self, v): self.parts.append(bytes([v]))

    def fstring(self, s):
        encoding = getattr(s, 'encoding', None)
        if s == '' and encoding is None:
            self.i32(0)
        elif encoding == 'wide' or _needs_utf16(s):
            b = s.encode('utf-16-le', 'surrogatepass') + b'\0\0'
            self.i32(-(len(b) // 2))
            self.put(b)
        else:
            b = s.encode('latin-1') + b'\0'
            self.i32(len(b))
            self.put(b)

    def bytes(self):
        return b''.join(self.parts)


def _needs_utf16(s):
    try:
        s.encode('latin-1')
        return False
    except UnicodeEncodeError:
        return True


class NameStr(str):
    """An FName read from a file, remembering its exact (index, number) encoding."""
    __slots__ = ('ref',)

    def __new__(cls, text, index, number):
        s = super().__new__(cls, text)
        s.ref = (index, number)
        return s


class Package:
    def __init__(self):
        self.names = []
        self.imports = []
        self.exports = []

    # ---- names -------------------------------------------------------
    def read_name(self, r):
        index, number = r.unpack('<II')
        base = self.names[index]
        return NameStr(base if number == 0 else f'{base}_{number - 1}', index, number)

    def name_ref(self, text):
        """Return (index, number) for text, adding it to the name map if new."""
        if text in self._name_lookup:
            return self._name_lookup[text], 0
        base, sep, suffix = text.rpartition('_')
        if sep and suffix.isdigit() and not (len(suffix) > 1 and suffix[0] == '0') and base in self._name_lookup:
            return self._name_lookup[base], int(suffix) + 1
        self._name_lookup[text] = len(self.names)
        self.names.append(text)
        return self._name_lookup[text], 0

    def write_name(self, w, text):
        ref = getattr(text, 'ref', None)
        w.pack('<II', *(ref if ref is not None else self.name_ref(text)))

    # ---- object references ------------------------------------------
    def object_name(self, index):
        if index == 0:
            return None
        if index > 0:
            return self.exports[index - 1]['name']
        return self.imports[-index - 1]['name']

    def object_path(self, index):
        if index == 0:
            return None
        if index > 0:
            e = self.exports[index - 1]
            outer = self.object_path(e['outer'])
            return f"{outer}.{e['name']}" if outer else e['name']
        i = self.imports[-index - 1]
        outer = self.object_path(i['outer'])
        return f"{outer}.{i['name']}" if outer else i['name']

    # ---- load / save -------------------------------------------------
    @classmethod
    def load(cls, uasset_path):
        uasset_path = Path(uasset_path)
        header = uasset_path.read_bytes()
        uexp_path = uasset_path.with_suffix('.uexp')
        body = uexp_path.read_bytes() if uexp_path.exists() else b''
        pkg = cls()
        pkg.path = uasset_path
        pkg._parse(header, body)
        return pkg

    def _parse(self, header, body):
        r = Reader(header)
        if r.u32() != PACKAGE_TAG:
            raise ValueError('not an Unreal package')
        legacy = r.i32()
        if legacy != -7:
            raise ValueError(f'unsupported legacy version {legacy}')
        r.i32()  # LegacyUE3Version
        ue4, licensee = r.i32(), r.i32()
        if ue4 or licensee or r.i32():
            raise ValueError('only unversioned cooked packages are supported')
        self.total_header_size = r.i32()
        self.folder_name = r.fstring()
        self.package_flags = r.u32()
        name_count = r.i32()
        name_offset_pos = r.pos
        self.name_offset = r.i32()
        # Every offset field from here on is recorded so it can be shifted
        # when the name map grows.
        fields = {}

        def field(key, fmt):
            fields[key] = (r.pos, fmt)
            return r.unpack(fmt)[0]

        field('gatherable_count', '<i')
        field('gatherable_offset', '<i')
        export_count = field('export_count', '<i')
        export_offset = field('export_offset', '<i')
        import_count = field('import_count', '<i')
        import_offset = field('import_offset', '<i')
        field('depends_offset', '<i')
        field('soft_refs_count', '<i')
        field('soft_refs_offset', '<i')
        field('searchable_names_offset', '<i')
        field('thumbnail_offset', '<i')
        r.take(16)
        generations = r.i32()
        self._generations_pos = r.pos
        r.take(8 * generations)
        for _ in range(2):
            r.take(10)
            r.fstring()
        field('compression_flags', '<I')
        if r.i32():
            raise ValueError('compressed packages are not supported')
        r.u32()
        for _ in range(r.i32()):
            r.fstring()
        field('asset_registry_offset', '<i')
        field('bulk_data_start', '<q')
        field('world_tile_offset', '<i')
        r.take(4 * r.i32())
        field('preload_count', '<i')
        field('preload_offset', '<i')
        if r.pos != self.name_offset:
            raise ValueError('unexpected data between summary and name map')
        self._summary = bytearray(header[:r.pos])
        self._fields = fields
        self._name_offset_pos = name_offset_pos

        self.names = []
        self.name_hashes = []
        for _ in range(name_count):
            self.names.append(r.fstring())
            self.name_hashes.append(r.take(4))
        self._name_lookup = {n: i for i, n in enumerate(self.names)}
        self._after_names = header[r.pos:self.total_header_size]
        self._after_names_start = r.pos

        r = Reader(header, import_offset)
        self.imports = []
        for _ in range(import_count):
            class_package = self.read_name(r)
            class_name = self.read_name(r)
            outer = r.i32()
            name = self.read_name(r)
            self.imports.append(dict(class_package=class_package, class_name=class_name, outer=outer, name=name))

        whole = header[:self.total_header_size] + body
        self._export_offset = export_offset
        r = Reader(header, export_offset)
        self.exports = []
        for _ in range(export_count):
            start = r.pos
            class_index, super_index, template_index, outer = r.unpack('<iiii')
            name = self.read_name(r)
            flags = r.u32()
            size, offset = r.unpack('<qq')
            r.take(104 - (r.pos - start))
            data = whole[offset:offset + size]
            self.exports.append(dict(class_index=class_index, super_index=super_index, template_index=template_index,
                                     outer=outer, name=name, flags=flags, serial_size=size, serial_offset=offset,
                                     raw=data))
        for e in self.exports:
            e['class'] = self.object_path(e['class_index']) if e['class_index'] else 'Class'
        exports_end = self.total_header_size + sum(e['serial_size'] for e in self.exports)
        self._trailing = whole[exports_end:]
        first = min((e['serial_offset'] for e in self.exports), default=self.total_header_size)
        if first != self.total_header_size or any(
                a['serial_offset'] + a['serial_size'] != b['serial_offset']
                for a, b in zip(sorted(self.exports, key=lambda e: e['serial_offset']),
                                sorted(self.exports, key=lambda e: e['serial_offset'])[1:])):
            raise ValueError('export data is not contiguous')
        self._export_order = sorted(range(len(self.exports)), key=lambda i: self.exports[i]['serial_offset'])
        self._orig_imports = len(self.imports)
        self._orig_exports = len(self.exports)
        self._preload_new = []

    # ---- adding objects (2026-10-27, map editor: tagged collision components) ----
    def find_import(self, class_name, name, outer=None):
        for i, im in enumerate(self.imports):
            if im['class_name'] == class_name and im['name'] == name and (outer is None or im['outer'] == outer):
                return -i - 1
        return 0

    def add_import(self, class_package, class_name, outer, name):
        """Append an import (or return the existing one); returns its package index (negative)."""
        found = self.find_import(class_name, name, outer)
        if found:
            return found
        self.imports.append(dict(class_package=str(class_package), class_name=str(class_name), outer=outer, name=str(name)))
        return -len(self.imports)

    def preload_deps(self, index):
        """(serialize-before-serialize, create-before-serialize, serialize-before-create, create-before-create) lists of an export"""
        e = self.exports[index - 1]
        if 'deps' in e:
            return e['deps']
        base = self._export_offset - self._after_names_start + 104 * (index - 1)
        first, *counts = struct.unpack_from('<iiiii', self._after_names, base + 84)
        pre = self._fields['preload_offset'][0]
        po = struct.unpack_from('<i', self._summary, pre)[0] - self._after_names_start
        out, k = [], first
        for n in counts:
            out.append([struct.unpack_from('<i', self._after_names, po + 4 * (k + j))[0] for j in range(n)] if first >= 0 else [])
            k += n
        return out

    def add_export(self, like, class_index, template_index, outer, name, flags, body, deps):
        """Append an export modelled on export `like` (its 104-byte map entry supplies the other fields).
        body: a properties.ExportBody; deps: the four preload dependency lists (see preload_deps). Returns its package index."""
        base = self._export_offset - self._after_names_start + 104 * (like - 1)
        src = self.exports[like - 1]
        e = dict(class_index=class_index, super_index=0, template_index=template_index, outer=outer, name=str(name), flags=flags,
                 serial_size=0, serial_offset=0, raw=b'', body=body, deps=[list(d) for d in deps],
                 entry=bytes(self._after_names[base:base + 104]))
        self.exports.append(e)
        e['class'] = self.object_path(class_index)
        self._export_order.append(len(self.exports) - 1)
        return len(self.exports)

    def parse_exports(self):
        """Decode every export body into an ExportBody (tagged properties + tail)."""
        from . import properties
        for e in self.exports:
            if 'body' not in e:
                e['body'] = properties.decode_export(self, e)
        return self

    def _insertions(self):
        """[(old absolute header position, bytes)] for the added imports, exports, depends entries and preload dependencies"""
        imp = Writer()
        for im in self.imports[self._orig_imports:]:
            self.write_name(imp, im['class_package'])
            self.write_name(imp, im['class_name'])
            imp.i32(im['outer'])
            self.write_name(imp, im['name'])
        pre = self._fields['preload_offset'][0]
        preload_offset = struct.unpack_from('<i', self._summary, pre)[0]
        preload_count = struct.unpack_from('<i', self._summary, self._fields['preload_count'][0])[0]
        exp, deps, pl = Writer(), Writer(), Writer()
        k = preload_count
        for e in self.exports[self._orig_exports:]:
            ent = bytearray(e['entry'])
            struct.pack_into('<iiii', ent, 0, e['class_index'], e['super_index'], e['template_index'], e['outer'])
            struct.pack_into('<II', ent, 16, *self.name_ref(e['name']))
            struct.pack_into('<I', ent, 24, e['flags'])
            struct.pack_into('<iiiii', ent, 84, k, *[len(d) for d in e['deps']])
            for d in e['deps']:
                for x in d:
                    pl.i32(x)
                k += len(d)
            exp.put(ent)
            deps.i32(0)
        # existing exports whose preload dependencies were changed (e['deps_changed'], 2026-11-10: the World must create a sublevel entry added by
        # the editor before it reads its StreamingLevels): their new lists go at the end of the table, the export map entry points there
        self._dep_patches = []
        for i, e in enumerate(self.exports[:self._orig_exports]):
            if e.get('deps_changed') and 'deps' in e:
                self._dep_patches.append((i, k, [len(d) for d in e['deps']]))
                for d in e['deps']:
                    for x in d:
                        pl.i32(x)
                    k += len(d)
        self._preload_total = k
        import_offset = struct.unpack_from('<i', self._summary, self._fields['import_offset'][0])[0]
        depends_offset = struct.unpack_from('<i', self._summary, self._fields['depends_offset'][0])[0]
        r = Reader(self._after_names, depends_offset - self._after_names_start)
        for _ in range(self._orig_exports):
            r.take(4 * r.i32())
        return [(import_offset + 28 * self._orig_imports, imp.bytes()),
                (self._export_offset + 104 * self._orig_exports, exp.bytes()),
                (r.pos + self._after_names_start, deps.bytes()),
                (preload_offset + 4 * preload_count, pl.bytes())]

    def save(self, uasset_path):
        from . import properties
        uasset_path = Path(uasset_path)
        # Encode export bodies first: this may add names.
        bodies = []
        for e in self.exports:
            bodies.append(properties.encode_export(self, e) if 'body' in e else e['raw'])
        self._dep_patches = []
        ins = self._insertions() if (len(self.imports) > self._orig_imports or len(self.exports) > self._orig_exports
                                     or any(e.get('deps_changed') for e in self.exports[:self._orig_exports])) else []
        names = Writer()
        for i, n in enumerate(self.names):
            names.fstring(n)
            names.put(self.name_hashes[i] if i < len(self.name_hashes) else b'\0\0\0\0')
        names = names.bytes()
        old_names_size = self._after_names_start - self.name_offset
        delta = len(names) - old_names_size
        summary = bytearray(self._summary)
        struct.pack_into('<i', summary, self._name_offset_pos - 4, len(self.names))
        for key, (pos, fmt) in self._fields.items():
            value = struct.unpack_from(fmt, summary, pos)[0]
            if key.endswith(('_offset', '_start')) and value > 0:
                struct.pack_into(fmt, summary, pos, value + delta + sum(len(b) for at, b in ins if at <= value))
        gen = self._generations_pos
        struct.pack_into('<i', summary, gen + 4, len(self.names))
        after = bytearray(self._after_names)
        export_map = self._export_offset - self._after_names_start
        if ins:
            for key, n in (('import_count', len(self.imports)), ('export_count', len(self.exports)),
                           ('preload_count', self._preload_total)):
                struct.pack_into('<i', summary, self._fields[key][0], n)
            struct.pack_into('<i', summary, gen, len(self.exports))
            export_map += sum(len(b) for at, b in ins if at <= self._export_offset)
            for at, b in sorted(ins, key=lambda x: -x[0]):
                rel = at - self._after_names_start
                after[rel:rel] = b
        for i, first, counts in self._dep_patches:               # changed preload dependencies of existing exports (see _insertions)
            struct.pack_into('<iiiii', after, export_map + 104 * i + 84, first, *counts)
        for i, e in enumerate(self.exports[:self._orig_exports]):  # an existing export given another class / template (2026-11-16: a level's game rule)
            if e.get('class_changed'):
                struct.pack_into('<i', after, export_map + 104 * i, e['class_index'])
                struct.pack_into('<i', after, export_map + 104 * i + 8, e['template_index'])
        header_size = len(summary) + len(names) + len(after)
        struct.pack_into('<i', summary, 24, header_size)
        # Rewrite export serial sizes/offsets in the export map.
        offset = header_size
        for i in self._export_order:
            base = export_map + 104 * i
            struct.pack_into('<qq', after, base + 28, len(bodies[i]), offset)
            offset += len(bodies[i])
        pos, fmt = self._fields['bulk_data_start']
        struct.pack_into(fmt, summary, pos, offset)
        body = b''.join(bodies[i] for i in self._export_order) + self._trailing
        uasset_path.parent.mkdir(parents=True, exist_ok=True)
        uasset_path.write_bytes(bytes(summary) + names + bytes(after))
        uasset_path.with_suffix('.uexp').write_bytes(body)
