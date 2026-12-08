"""Converter for mod containers the editor could not read (user 2026-11-10: "Can we make a converter, that automatically does this?" - Plucked).

Some mods are packed with another tool than the game's (castoc and similar): their .utoc says version PartitionSize, the game (1.0 and 1.1.1
alike) uses DirectoryIndex, and retoc refuses to open them together with the game's containers ("containers of different versions").
And a mod tool that removed objects from a placement file left the export's declared size unchanged: the data is shorter than the size
the package says (the game stops reading at the end of the data; retoc's converter does not and panics).

prepare(utoc) -> a readable copy of the container (in a temporary folder), or the original when nothing needs fixing:
  1. retoc unpack-raw (one file per chunk + manifest.json)
  2. every package whose ONLY export runs past the end of its data gets the size of the data it really has (one u64 in the export map)
  3. manifest version -> DirectoryIndex, retoc pack-raw
The mod's own files are never changed. Packages with several exports that overflow are left as they are and reported (enemy blueprints in
Plucked: 7 of 371; the map placements do not need them)."""
import json, shutil, struct, subprocess, tempfile
from pathlib import Path
from . import config

GAME_TOC_VERSION = 'DirectoryIndex'
SUMMARY = struct.Struct('<IIIIIIiiiiiiiiii')        # UE 4.26 FPackageSummary: names, flags, CookedHeaderSize, 10 offsets / sizes, pad (64 bytes)
EXPORT = 72                                          # FExportMapEntry: CookedSerialOffset u64, CookedSerialSize u64, ...


def toc_version(utoc):
    info = subprocess.run([str(config.RETOC), 'info', str(utoc)], capture_output=True, text=True).stdout
    return next((l.split(':', 1)[1].strip() for l in info.splitlines() if l.strip().startswith('version:')), '')


def fix_package(data):
    """(fixed bytes or None, note): a one-export package whose export is declared longer than the data it has gets the real size"""
    if len(data) < SUMMARY.size:
        return None, 'too short'
    s = SUMMARY.unpack_from(data, 0)
    cooked, exo, ebo, gdo, gds = s[5], s[11], s[12], s[13], s[14]
    if not (0 < exo < ebo <= len(data)) or (ebo - exo) % EXPORT:
        return None, 'not a package'
    nexp = (ebo - exo) // EXPORT
    header_end = gdo + gds
    over = []
    for i in range(nexp):
        off, size = struct.unpack_from('<QQ', data, exo + i * EXPORT)
        start = header_end + (off - cooked)
        if start + size > len(data):
            over.append((i, start, size))
    if not over:
        return None, 'ok'
    if nexp != 1:
        return None, '%d of %d exports run past the end' % (len(over), nexp)
    i, start, size = over[0]
    if start >= len(data):
        return None, 'export starts past the end'
    d = bytearray(data)
    struct.pack_into('<Q', d, exo + 8, len(data) - start)
    return bytes(d), 'size %d -> %d' % (size, len(data) - start)


def prepare(utoc: Path, log=print):
    """the container to read: the original, or a fixed copy (its temporary folder is returned too, the caller removes it)"""
    ver = toc_version(utoc)
    if not ver or ver == GAME_TOC_VERSION:
        return utoc, None
    tmp = Path(tempfile.mkdtemp(prefix='zenfix-'))
    raw = tmp / 'raw'
    p = subprocess.run([str(config.RETOC), 'unpack-raw', str(utoc), str(raw)], capture_output=True, text=True)
    if p.returncode or not (raw / 'manifest.json').exists():
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError('%s: could not unpack this container (%s)' % (utoc.name, (p.stderr or p.stdout).strip()[-200:]))
    man = json.loads((raw / 'manifest.json').read_text())
    fixed, skipped = 0, []
    for cid, path in man.get('chunk_paths', {}).items():
        if not path.endswith(('.uasset', '.umap')):
            continue
        f = raw / 'chunks' / cid
        if not f.exists():
            continue
        new, note = fix_package(f.read_bytes())
        if new:
            f.write_bytes(new)
            fixed += 1
        elif note not in ('ok', 'not a package', 'too short'):
            skipped.append('%s (%s)' % (path.rsplit('/', 1)[-1], note))
    man['version'] = GAME_TOC_VERSION
    (raw / 'manifest.json').write_text(json.dumps(man, indent=1))
    out = tmp / 'fixed' / utoc.name
    out.parent.mkdir()
    p = subprocess.run([str(config.RETOC), 'pack-raw', str(raw), str(out)], capture_output=True, text=True)
    if p.returncode or not out.exists():
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError('%s: could not repack this container (%s)' % (utoc.name, (p.stderr or p.stdout).strip()[-200:]))
    shutil.rmtree(raw, ignore_errors=True)
    log('  %s: packed with another tool (container format %s) - converted for the editor: %d file size%s corrected'
        % (utoc.name, ver, fixed, '' if fixed == 1 else 's'))
    for s in skipped[:10]:
        log('    not readable (left out): ' + s)
    if len(skipped) > 10:
        log('    ... and %d more' % (len(skipped) - 10))
    return out, tmp
