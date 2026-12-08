"""Read/write UE4 .locres (versions 0-3, as used by Pikmin 4 / UE 4.26).
   python3 -m p4kit.locres dump <file> [filter]"""
import struct, sys
from .cityhash import ue_text_hash

MAGIC = bytes.fromhex('0e147475674a03fc4a15909dc3377f1b')

def _rstr(d, o):
    n = struct.unpack_from('<i', d, o)[0]; o += 4
    if n >= 0:
        s = d[o:o + n - 1].decode('latin-1') if n else ''; o += n
    else:
        s = d[o:o + (-n - 1) * 2].decode('utf-16le'); o += -n * 2
    return s, o

def _wstr(s):
    if s == '': return struct.pack('<i', 0)
    try:
        b = s.encode('ascii'); return struct.pack('<i', len(b) + 1) + b + b'\0'
    except UnicodeEncodeError:
        b = s.encode('utf-16le'); return struct.pack('<i', -(len(b) // 2 + 1)) + b + b'\0\0'

class Locres:
    def __init__(self, data):
        d = data
        assert d[:16] == MAGIC, 'not a locres v1+'
        self.version = d[16]
        o = 17
        strs_off = struct.unpack_from('<q', d, o)[0]; o += 8
        if self.version >= 2: o += 4          # entries count
        so = strs_off
        n = struct.unpack_from('<i', d, so)[0]; so += 4
        self.strings = []
        for _ in range(n):
            s, so = _rstr(d, so)
            if self.version >= 2: so += 4     # ref count
            self.strings.append(s)
        nns = struct.unpack_from('<i', d, o)[0]; o += 4
        self.ns = []                          # [(ns, [(key, srchash, text)])]
        for _ in range(nns):
            if self.version >= 2: o += 4
            ns, o = _rstr(d, o)
            nk = struct.unpack_from('<i', d, o)[0]; o += 4
            keys = []
            for _ in range(nk):
                if self.version >= 2: o += 4
                k, o = _rstr(d, o)
                h, idx = struct.unpack_from('<Ii', d, o); o += 8
                keys.append([k, h, self.strings[idx]])
            self.ns.append([ns, keys])

    def save(self):
        strings, index = [], {}
        def sid(s):
            if s not in index: index[s] = len(strings); strings.append([s, 0])
            strings[index[s]][1] += 1; return index[s]
        body = b''
        total = sum(len(k) for _, k in self.ns)
        body += struct.pack('<i', len(self.ns))
        for ns, keys in self.ns:
            if self.version >= 2: body += struct.pack('<I', ue_text_hash(ns))
            body += _wstr(ns) + struct.pack('<i', len(keys))
            for k, h, t in keys:
                if self.version >= 2: body += struct.pack('<I', ue_text_hash(k))
                body += _wstr(k) + struct.pack('<Ii', h, sid(t))
        head_len = 16 + 1 + 8 + (4 if self.version >= 2 else 0)
        strs = struct.pack('<i', len(strings)) + b''.join(_wstr(s) + (struct.pack('<i', r) if self.version >= 2 else b'') for s, r in strings)
        out = MAGIC + bytes([self.version]) + struct.pack('<q', head_len + len(body))
        if self.version >= 2: out += struct.pack('<i', total)
        return out + body + strs

if __name__ == '__main__':
    L = Locres(open(sys.argv[2], 'rb').read())
    flt = sys.argv[3] if len(sys.argv) > 3 else ''
    print('version', L.version)
    for ns, keys in L.ns:
        for k, h, t in keys:
            if flt in k or flt in t: print(f'[{ns}] {k} = {t!r}')
