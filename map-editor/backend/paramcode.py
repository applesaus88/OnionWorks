"""Export the parameter data of one placed object as a commented, runnable Python file (user 2026-10-22: "a button to export the specific
parameter code of a specific piece like the wall, with comments so I can share it to teach others").

The game keeps each placed object's own settings in raw byte blocks inside its placement entry (ActorSerializeParameter: one block per
component - AI, ActorParameter, Life, Affordance ... - each with a Static and a Dynamic part). No field names are stored: the game's code
reads them in a fixed order. The file lists every block as bytes with offsets, every field the editor can decode (offset, type, value, name
when known) and a small reader that pulls the values back out of the bytes, so others can check it themselves."""
import re
import struct

from . import params as PA

# names found by the editor that the general decoder does not show yet (class pattern, section, part, block size or None, offset) -> name
KNOWN = {
    ('VarGate', 'ActorParameter', 'Static', 71, 63): 'Length in wall units (AddWallNum) - the same byte in all 104 game gates',
}
FMT = {'u8': '<B', 'i16': '<h', 'i32': '<i', 'i64': '<q', 'f32': '<f'}
TYPE_HELP = {
    'u8': '1 byte, 0 .. 255 (often a yes / no flag)',
    'i16': '2-byte whole number',
    'i32': '4-byte whole number (little-endian: lowest byte first)',
    'i64': '8-byte whole number',
    'f32': '4-byte decimal number (float)',
    'str': 'text: a 4-byte length (counting the closing zero byte), then the letters, then a zero byte',
    'raw': 'bytes the editor has not decoded',
}


def _known(cls, sec, part, size, off):
    for (pat, s, p, sz, o), name in KNOWN.items():
        if pat in cls and s == sec and p == part and (sz is None or sz == size) and o == off:
            return name
    return None


def _block_bytes(b):
    """the block's bytes, rebuilt from its fields (each field keeps its original bytes as hex in 'old')"""
    out = bytearray(b.get('size') or 0)
    for f in b.get('fields', []):
        raw = bytes.fromhex(f.get('old') or '')
        out[f['off']:f['off'] + len(raw)] = raw
    return bytes(out)


def _py(v):
    if isinstance(v, float):
        return repr(round(v, 6))
    return repr(v)


def _built_blocks(project, e):
    """the object's blocks exactly as the build writes them (its length set in the editor, path, blob edits ... applied): {(sec, part): bytes}"""
    from . import placements as PL, project as PRJ
    try:
        pj = PRJ.load_json(project)
        slot = (pj.get('slot') or {}).get('map') or pj.get('baseMap')
    except Exception:
        slot = None
    old = dict(PL._ctx)
    try:
        if slot:
            PL._ctx.update(slot=slot, sublevel=slot.rstrip('/').split('/')[-1])
        s = PL.build_entry(project, e)
        s = s[0] if isinstance(s, (list, tuple)) else s
        return {k: bytes(v) for k, v in PA.blocks_of_struct(s).items()}
    except Exception:
        return {}
    finally:
        PL._ctx.clear(); PL._ctx.update(old)


def _val(block, off, typ):
    try:
        if typ == 'str':
            n = struct.unpack_from('<i', block, off)[0]
            return block[off + 4:off + 4 - 2 * n - 2].decode('utf-16-le') if n < 0 else block[off + 4:off + 4 + n - 1].decode('latin-1')
        return struct.unpack_from(FMT[typ], block, off)[0] if typ in FMT else None
    except Exception:
        return None


def code_for(project, e):
    """-> (file name, text)"""
    d = PA.describe(project, e)
    built = _built_blocks(project, e)
    cls = e.get('cls') or ''
    short = cls.split('.')[-1].replace('_C', '') if cls else 'object'
    src = (e.get('props') or {}).get('_source') or {}
    where = ('%s, %s entry %s' % (src.get('map'), src.get('file'), src.get('index'))) if src else 'placed in your map (not from a game map)'
    L = []
    w = L.append
    w('# Pikmin 4 - the saved settings of one placed object, explained')
    w('#')
    w('# Object : %s (%s)' % (e.get('name') or short, short))
    w('# Class  : %s' % cls)
    w('# From   : %s' % where)
    w('# Exported with OnionWorks (parts of the editor were written with the help of an AI assistant).')
    w('#')
    w('# HOW THE GAME STORES IT')
    w('# Every placed object has its own settings as raw bytes, one block per part of the object (AI, ActorParameter, Life ...),')
    w('# each split into a Static and a Dynamic part. No names are stored - the game reads the values in a fixed order. So a value')
    w('# is found by its BYTE OFFSET inside its block. All numbers are little-endian (lowest byte first).')
    w('# Watch out: a text field can be longer in another copy of the same object (an id instead of "None"), and then every')
    w('# value after it moves. Count from the END of the block when the end is fixed, or check the block size first.')
    w('#')
    w('# Reading the bytes: each byte is shown as 2 hex letters (00 .. ff), with a space between bytes; "byte 4" = the 5th pair')
    w('# (counting from 0). A 4-byte number uses 4 pairs, lowest byte first: 00 00 fa 45 -> 0x45fa0000 -> 8000.0 as a float.')
    w('# Field types:')
    for t, hlp in TYPE_HELP.items():
        w('#   %-4s %s' % (t, hlp))
    w('# Run this file with Python 3: it reads every listed value back out of the bytes below.')
    w('')
    w('import struct')
    w('')
    w('')
    w('def read(block, off, typ):')
    w('    """one value at byte offset off of a block"""')
    w('    if typ == "str":')
    w('        n = struct.unpack_from("<i", block, off)[0]          # length, counting the closing zero byte')
    w('        if n < 0:                                            # negative length = UTF-16 text (2 bytes per letter)')
    w('            return block[off + 4:off + 4 - 2 * n - 2].decode("utf-16-le")')
    w('        return block[off + 4:off + 4 + n - 1].decode("latin-1")')
    w('    fmt = {"u8": "<B", "i16": "<h", "i32": "<i", "i64": "<q", "f32": "<f"}.get(typ)')
    w('    return struct.unpack_from(fmt, block, off)[0] if fmt else None')
    w('')
    w('')
    w('BLOCKS = {}')
    w('FIELDS = []    # (block, offset, type, name, value in this copy)')
    for b in d.get('blocks', []):
        sec, part = b.get('sec'), b.get('part')
        if not sec:
            continue
        orig = _block_bytes(b)
        now = built.get((sec, part))
        resized = now is not None and len(now) != len(orig)                      # your edit made the block longer / shorter (a drop added, a longer text)
        data = now if now is not None else orig                                  # as the build writes it
        look = orig if resized else data                                         # where the listed fields are read from
        key = '%s / %s' % (sec, part)
        w('')
        w('# ' + '-' * 118)
        w('# %s - %s (%d bytes)' % (key, b.get('help') or '', len(data)))
        w('# ' + '-' * 118)
        w('BLOCKS[%r] = bytes.fromhex(' % key)
        for i in range(0, len(data), 16):
            row = data[i:i + 16]
            txt = ''.join(chr(x) if 32 <= x < 127 else '.' for x in row)
            w('    %-50s  # bytes %3d-%3d  %s' % (repr(row.hex(' ') + ' '), i, i + len(row) - 1, txt))      # one byte = 2 hex letters, spaced
        w(')')
        if resized:
            w('# NOTE: your changes made this block %d bytes instead of the game\'s %d, so the offsets below (the GAME\'S layout and values)' % (len(now), len(orig)))
            w('# do not all match the bytes above any more - everything after the first changed place has moved.')
        w('#  byte  type  value                          name')
        for f in b.get('fields', []):
            name = f.get('label') or _known(cls, sec, part, len(data), f['off']) or ''
            val = _val(look, f['off'], f.get('type')) if f.get('type') in FMT or f.get('type') == 'str' else f.get('value')
            if val is None:
                val = f.get('value')
            if isinstance(val, float):
                val = round(val, 6)
            shown = val if not isinstance(val, str) else '"%s"' % val
            ln = f.get('len') or 0
            changed = ln and not resized and data[f['off']:f['off'] + ln] != orig[f['off']:f['off'] + ln]
            note = ('   <- CHANGED in your map (the game: %s)' % f.get('value')) if changed else ''
            w('#  %4d  %-4s  %-30s %s%s' % (f['off'], f.get('type'), str(shown)[:30], name or '(not named yet)', note))
            if (f.get('type') in FMT or f.get('type') == 'str') and not resized:
                w('FIELDS.append((%r, %d, %r, %r, %s))' % (key, f['off'], f.get('type'), name or 'unknown', _py(val)))
    w('')
    w('')
    w('if __name__ == "__main__":')
    w('    for blk, off, typ, name, saved in FIELDS:')
    w('        got = read(BLOCKS[blk], off, typ)')
    w('        if name != "unknown":')
    w('            print("%-28s byte %4d  %-4s  %-14s %s" % (blk, off, typ, got, name))')
    w('    print("(%d fields read; the unknown ones are in the comments above)" % len(FIELDS))')
    fname = re.sub(r'[^A-Za-z0-9_-]+', '_', '%s_%s_parameters' % (short, (e.get('name') or '').strip() or 'object')).strip('_') + '.py'
    return fname, '\n'.join(L) + '\n'
