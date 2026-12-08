"""Make a mod container readable next to the game's own containers.

Some mods are packed with another tool than the game's (castoc and similar). Their .utoc says version PartitionSize; Pikmin 4 (1.0 and
1.1.1) uses DirectoryIndex, and retoc refuses to open containers of different versions together. Some of those tools also leave the
declared size of a one-export package bigger than its data (the game stops at the end of the data, retoc's converter does not).

readable(utoc, retoc) -> (container to read, temporary folder or None). The mod's own files are never changed: a fixed copy is made in
a temporary folder, which the caller removes. Same logic as the map editor's backend/zenfix.py (2026-11-10), without editor settings.
"""
import json, shutil, struct, subprocess, tempfile
from pathlib import Path

GAME_TOC_VERSION = 'DirectoryIndex'
SUMMARY = struct.Struct('<IIIIIIiiiiiiiiii')        # UE 4.26 FPackageSummary (64 bytes)
EXPORT = 72                                          # FExportMapEntry size


def toc_version(utoc, retoc):
    info = subprocess.run([str(retoc), 'info', str(utoc)], capture_output=True, text=True).stdout
    return next((l.split(':', 1)[1].strip() for l in info.splitlines() if l.strip().startswith('version:')), '')


def fix_package(data):
    """(fixed bytes or None, note)"""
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


def readable(utoc, retoc, log=print):
    utoc = Path(utoc)
    ver = toc_version(utoc, retoc)
    if not ver or ver == GAME_TOC_VERSION:
        return utoc, None
    tmp = Path(tempfile.mkdtemp(prefix='p4zenfix-'))
    raw = tmp / 'raw'
    p = subprocess.run([str(retoc), 'unpack-raw', str(utoc), str(raw)], capture_output=True, text=True)
    if p.returncode or not (raw / 'manifest.json').exists():
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError('%s: could not unpack this container (%s)' % (utoc.name, (p.stderr or p.stdout).strip()[-200:]))
    man = json.loads((raw / 'manifest.json').read_text())
    fixed = 0
    for cid, path in man.get('chunk_paths', {}).items():
        if path.endswith(('.uasset', '.umap')) and (raw / 'chunks' / cid).exists():
            new, _ = fix_package((raw / 'chunks' / cid).read_bytes())
            if new:
                (raw / 'chunks' / cid).write_bytes(new)
                fixed += 1
    man['version'] = GAME_TOC_VERSION
    (raw / 'manifest.json').write_text(json.dumps(man, indent=1))
    out = tmp / 'fixed' / utoc.name
    out.parent.mkdir()
    p = subprocess.run([str(retoc), 'pack-raw', str(raw), str(out)], capture_output=True, text=True)
    if p.returncode or not out.exists():
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError('%s: could not repack this container (%s)' % (utoc.name, (p.stderr or p.stdout).strip()[-200:]))
    shutil.rmtree(raw, ignore_errors=True)
    log('  %s: packed with another tool (format %s), read through a converted copy (%d sizes corrected)' % (utoc.name, ver, fixed))
    return out, tmp
