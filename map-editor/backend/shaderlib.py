"""Unreal 4.26 shader libraries (ShaderArchive-<name>-GLSL_SWITCH.ushaderbytecode, FSerializedShaderArchive version 2) - read and merge.

Why (user 2026-11-10, tsuchi import): a mod with its own materials (Kadan's custom base materials) brings its own shader library, and the game
only opens its own two at start (Global and Carrot4; no per-pak / per-chunk opening in 1.1.1). tsuchi opens the mod's library with code. Without
code: the mod's shaders are merged into a copy of the game's Global library (10 MB), which the mod's own .pak then replaces - the game loads it at
start like always and finds the mod's shader maps in it.

Layout (after u32 version 2): TArray<FSHAHash> ShaderMapHashes, TArray<FSHAHash> ShaderHashes, TArray<FShaderMapEntry> (u32 ShaderIndicesOffset,
NumShaders, FirstPreloadIndex, NumPreloadEntries), TArray<FShaderCodeEntry> (u64 Offset, u32 Size, u32 UncompressedSize, u8 Frequency),
TArray<FFileCachePreloadEntry> (i64 Offset, i64 Size), TArray<u32> ShaderIndices; then the shader code (offsets count from its start)."""
import struct


class Library:
    def __init__(self, data: bytes):
        if struct.unpack_from('<I', data, 0)[0] != 2:
            raise ValueError('shader library version %d (expected 2, Unreal 4.26)' % struct.unpack_from('<I', data, 0)[0])
        p = 4
        def arr(size):
            nonlocal p
            n = struct.unpack_from('<i', data, p)[0]; p += 4
            out = [data[p + i * size: p + (i + 1) * size] for i in range(n)]
            p += n * size
            return out
        self.map_hashes = arr(20)
        self.shader_hashes = arr(20)
        self.maps = [struct.unpack('<IIII', b) for b in arr(16)]
        self.shaders = [struct.unpack('<QIIB', b) for b in arr(17)]
        self.preloads = [struct.unpack('<qq', b) for b in arr(16)]
        self.indices = [struct.unpack('<I', b)[0] for b in arr(4)]
        self.code = data[p:]
        self.check()

    def check(self):
        if len(self.map_hashes) != len(self.maps) or len(self.shader_hashes) != len(self.shaders):
            raise ValueError('shader library: hash and entry counts differ')
        for off, size, usize, freq in self.shaders:
            if off + size > len(self.code):
                raise ValueError('shader library: a shader runs past the code (%d + %d > %d)' % (off, size, len(self.code)))
        for io, n, fp, npre in self.maps:
            if io + n > len(self.indices) or fp + npre > len(self.preloads):
                raise ValueError('shader library: a shader map points past its lists')
        if any(i >= len(self.shaders) for i in self.indices):
            raise ValueError('shader library: a shader index points past the shaders')

    def to_bytes(self):
        def arr(items, fmt):
            return struct.pack('<i', len(items)) + b''.join(x if isinstance(x, bytes) else struct.pack(fmt, *x) for x in items)
        head = struct.pack('<I', 2) + arr(self.map_hashes, None) + arr(self.shader_hashes, None) + arr(self.maps, '<IIII') + \
            arr(self.shaders, '<QIIB') + arr(self.preloads, '<qq') + struct.pack('<i', len(self.indices)) + struct.pack('<%dI' % len(self.indices), *self.indices)
        return head + self.code


def merge(base: bytes, extra: bytes):
    """base library + the shader maps of extra that base does not have. The extra library's code is appended as one block, so its shader
    offsets and preload ranges keep their exact layout (shifted by the size of base's code); a shader whose hash base already has uses
    base's copy. Returns (bytes, maps added)."""
    a, b = Library(base), Library(extra)
    code_base, pre_base = len(a.code), len(a.preloads)
    have_map = set(a.map_hashes)
    sh_index = {h: i for i, h in enumerate(a.shader_hashes)}
    remap = {}
    for si, h in enumerate(b.shader_hashes):
        if h in sh_index:
            remap[si] = sh_index[h]
        else:
            off, size, usize, freq = b.shaders[si]
            sh_index[h] = remap[si] = len(a.shaders)
            a.shader_hashes.append(h)
            a.shaders.append((off + code_base, size, usize, freq))
    a.preloads += [(o + code_base, n) for o, n in b.preloads]
    added = 0
    for mi, mh in enumerate(b.map_hashes):
        if mh in have_map:
            continue
        io, n, fp, npre = b.maps[mi]
        a.maps.append((len(a.indices), n, fp + pre_base, npre))
        a.indices += [remap[b.indices[io + k]] for k in range(n)]
        a.map_hashes.append(mh)
        have_map.add(mh)
        added += 1
    a.code = a.code + b.code
    a.check()
    return a.to_bytes(), added
