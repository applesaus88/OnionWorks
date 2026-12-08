"""Read/write Pikmin 4 GVAS save files (zlib-chunked UE archive -> u32 size + GVAS)."""
import struct, zlib
from .uasset import Reader, Writer
from . import properties as P

class Names:
    """GVAS stores FNames inline as FStrings."""
    def read_name(self, r): return r.fstring()
    def write_name(self, w, text): w.fstring(text)

def unpack(d):
    out = b''; p = 0
    while p + 32 <= len(d):
        tag, bs, csz, usz = struct.unpack_from('<QQQQ', d, p)
        if tag != 0x9e2a83c1: break
        p += 32; n = (usz + bs - 1) // bs
        sizes = [struct.unpack_from('<QQ', d, p + 16 * i) for i in range(n)]; p += 16 * n
        for c, u in sizes: out += zlib.decompress(d[p:p + c]); p += c
    return out

def pack(u, bs=0x20000):
    out = b''
    for i in range(0, len(u), bs):
        blk = u[i:i + bs]; c = zlib.compress(blk)
        out += struct.pack('<QQQQ', 0x9e2a83c1, bs, len(c), len(blk)) + struct.pack('<QQ', len(c), len(blk)) + c
    return out

class Save:
    def __init__(self, raw):
        u = unpack(raw)
        size = struct.unpack_from('<I', u)[0]
        r = Reader(u, 4, 4 + size)
        start = r.pos
        assert r.take(4) == b'GVAS'
        r.unpack('<ii'); r.unpack('<HHHI'); r.fstring()
        r.i32(); n = r.i32(); r.take(20 * n)
        r.fstring()
        self.header = u[start:r.pos]
        self.props = P.read_props(Names(), r)
        self.tail = u[r.pos:4 + size]
        self.after = u[4 + size:]

    def bytes(self):
        w = Writer(); P.write_props(Names(), w, self.props)
        body = self.header + b''.join(w.parts) + self.tail
        return pack(struct.pack('<I', len(body)) + body + self.after)
