"""Yaz0 (.szs) + SARC reader (Pikmin 3 archives)."""
import struct
from pathlib import Path


def yaz0_decode(b: bytes) -> bytes:
    assert b[:4] == b'Yaz0', 'not a Yaz0 file'
    size = struct.unpack('>I', b[4:8])[0]
    out = bytearray(size)
    src = 16; dst = 0
    while dst < size:
        code = b[src]; src += 1
        for _ in range(8):
            if dst >= size:
                break
            if code & 0x80:
                out[dst] = b[src]; dst += 1; src += 1
            else:
                b1, b2 = b[src], b[src + 1]; src += 2
                dist = ((b1 & 0x0F) << 8) | b2
                n = b1 >> 4
                if n == 0:
                    n = b[src] + 0x12; src += 1
                else:
                    n += 2
                s = dst - (dist + 1)
                for k in range(n):
                    out[dst] = out[s + k]; dst += 1
            code <<= 1
    return bytes(out)


def sarc_files(b: bytes) -> dict:
    assert b[:4] == b'SARC', 'not a SARC'
    bom = b[6:8]
    e = '>' if bom == b'\xfe\xff' else '<'
    data_off = struct.unpack(e + 'I', b[0x0C:0x10])[0]
    assert b[0x14:0x18] == b'SFAT'
    node_count = struct.unpack(e + 'H', b[0x1A:0x1C])[0]
    nodes = []
    for i in range(node_count):
        h, attr, s, en = struct.unpack(e + 'IIII', b[0x20 + i * 16:0x30 + i * 16])
        nodes.append((attr, s, en))
    sfnt = 0x20 + node_count * 16
    names_off = sfnt + 8
    out = {}
    for attr, s, en in nodes:
        name_off = (attr & 0xFFFFFF) * 4
        p = names_off + name_off
        end = b.index(b'\0', p)
        name = b[p:end].decode()
        out[name] = b[data_off + s:data_off + en]
    return out


def read_szs(path) -> dict:
    d = Path(path).read_bytes()
    if d[:4] == b'Yaz0':
        d = yaz0_decode(d)
    return sarc_files(d)
