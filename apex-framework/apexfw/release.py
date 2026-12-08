"""Release zip of a built Apex mod: the same files, but its code part rebuilt WITHOUT log text (APEX_RELEASE), checked, zipped to release/.
User 2026-10-17: log text and source paths "dont have to be in the files ever. I want to remove as much as possible from them".
The installed test build keeps its [apex] log lines (every test is read from them); source paths / function names are never in either.
usage: python3 -m apexfw.release <built mod folder> <id[,id...]>"""
import re, shutil, sys, zipfile
from pathlib import Path
from .pipeline import FW, build_code_mod

RELEASE_DIR = FW.parent / 'release'
SKIP = {'BUILD-INFO.json', '.DS_Store', 'credit.json'}


def text_problems(code: bytes):
    """readable text that must not be in a release code part"""
    bad = []
    if b'[apex]' in code.replace(b'[apex] %s', b''):
        bad.append('log text ([apex] ...)')
    for pat, what in ((rb'/Volumes/|/Users/', 'a file path'), (rb'\.(cpp|hpp)\b', 'a source file name'), (rb'exl::[a-z]', 'a function name')):
        if re.search(pat, code):
            bad.append(what)
    if code.count(b' by piook') < 2:
        bad.append('the credits (2 plain copies) are missing')
    return bad


def release(folder, ids, log=print):
    folder = Path(folder); mod = folder.name
    subs = sorted((folder / 'exefs').glob('subsdk*'))
    if not subs:
        raise ValueError('%s has no code part' % folder)
    slot = int(subs[0].name[len('subsdk'):])
    tmp = FW / 'work' / 'release' / mod
    if tmp.exists():
        shutil.rmtree(tmp)
    shutil.copytree(folder, tmp, ignore=shutil.ignore_patterns(*SKIP))
    build_code_mod(ids, tmp, log, slot=slot, release=True)
    code = (tmp / 'exefs' / subs[0].name).read_bytes()
    bad = text_problems(code)
    if bad:
        raise RuntimeError('release code part of %s still has: %s' % (mod, ', '.join(bad)))
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    out = RELEASE_DIR / (mod + '.zip')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(tmp.rglob('*')):
            if f.is_file() and f.name not in SKIP:
                z.write(f, Path(mod) / f.relative_to(tmp))
    log('release: %s (%d KB code part, no log text, no paths)' % (out, len(code) // 1024))
    return out


if __name__ == '__main__':
    release(sys.argv[1], sys.argv[2].split(','))


def restrip_zip(zip_path, source, slot, log=print, keep_text=()):
    """an existing release zip (any code mod: Glow Pikmin, Drone Freecam, ...): its code part(s) exefs/subsdk<slot> replaced by a release build of
    codemod/mods_src/<source>.cpp (no log text, no paths), every other file unchanged. The zip is rewritten in place (same folder layout)."""
    import os, subprocess, tempfile
    zip_path = Path(zip_path)
    r = subprocess.run(['/bin/zsh', str(FW.parent / 'codemod/build.sh'), source, str(slot)], capture_output=True, text=True,
                       env=dict(os.environ, APEX_RELEASE='1'))
    if r.returncode:
        raise RuntimeError('release build of %s failed:\n%s' % (source, (r.stdout + r.stderr)[-1200:]))
    code = (FW.parent / 'mods' / source / 'exefs' / ('subsdk%d' % slot)).read_bytes()
    bad = [b for b in text_problems(code) if not b.startswith('the credits') or b' by piook' not in code]
    if code.count(b'[') and re.search(rb'\[[a-z0-9-]+\] [A-Za-z%]', code):
        bad.append('log text')
    if bad:
        raise RuntimeError('release code of %s still has: %s' % (source, ', '.join(bad)))
    tmp = Path(tempfile.mkdtemp(dir=str(FW / 'work')))
    n = 0
    with zipfile.ZipFile(zip_path) as zin, zipfile.ZipFile(tmp / zip_path.name, 'w', zipfile.ZIP_DEFLATED) as zout:
        for it in zin.infolist():
            data = zin.read(it.filename)
            if it.filename.endswith('exefs/subsdk%d' % slot):
                data = code; n += 1
            if Path(it.filename).name in SKIP:
                continue
            zout.writestr(it, data)
    if n == 0:
        raise RuntimeError('%s has no exefs/subsdk%d' % (zip_path, slot))
    shutil.move(str(tmp / zip_path.name), str(zip_path))
    shutil.rmtree(tmp, ignore_errors=True)
    log('release: %s - %d code part(s) replaced (%d KB, no log text, no paths)' % (zip_path, n, len(code) // 1024))
