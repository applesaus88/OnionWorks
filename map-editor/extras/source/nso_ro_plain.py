#!/usr/bin/env python3
"""Store the NSO's read-only data segment uncompressed so strings in it (the credit text) stay readable in the file.
usage: nso_ro_plain.py <subsdk9>   (rewrites the file; hashes cover the decompressed segments, so they stay valid)"""
import struct, sys
import lz4.block as lb
f = sys.argv[1]
d = bytearray(open(f, 'rb').read())
assert d[:4] == b'NSO0'
flags = struct.unpack_from('<I', d, 0xc)[0]
seg = [list(struct.unpack_from('<III', d, 0x10 + i * 0x10)) for i in range(3)]   # file off, mem off, decompressed size
csz = list(struct.unpack_from('<III', d, 0x60))
if not flags & 2:
    print('read-only segment already stored plain'); sys.exit(0)
parts = []
for i in range(3):
    off, mem, dec = seg[i]
    raw = bytes(d[off:off + csz[i]]) if flags & (1 << i) else bytes(d[off:off + dec])
    parts.append(raw if i != 1 else lb.decompress(raw, uncompressed_size=dec))
assert len(parts[1]) == seg[1][2]
flags &= ~2
pos = 0x100
for i in range(3):
    seg[i][0] = pos
    pos += len(parts[i])
    struct.pack_into('<III', d, 0x10 + i * 0x10, *seg[i])
csz[1] = len(parts[1])
struct.pack_into('<III', d, 0x60, *csz)
struct.pack_into('<I', d, 0xc, flags)
out = bytes(d[:0x100]) + b''.join(parts)
open(f, 'wb').write(out)
print('read-only segment stored plain, file is now %d bytes' % len(out))
