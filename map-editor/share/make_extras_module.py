#!/usr/bin/env python3
"""Build the prebuilt code-extras module that ships with the editor (2026-11-10 user: Extras included in the standalone editor, Mac + Windows).

    python3 share/make_extras_module.py          (needs this modkit's codemod/ + devkitPro: only on the build computer, never on a user's)

Users have no compiler, so the editor no longer compiles the ticked extras. Instead ONE exlaunch module holds EVERY code extra of
backend/extras.py CATALOG, each in its own namespace (extras._wrap), and its exl_main only installs the ones whose flag byte is set:

    kP4Extras = "P4XTRAS1" + count + one byte per extra (CATALOG order of the code extras)

The editor copies the module into a hack and sets those bytes (extras.patch_module); the bytes sit in the read-only segment, which build.sh
stores uncompressed (nso_ro_plain.py), and the segment's SHA-256 in the NSO header is written again.

Writes map-editor/extras/:
  extras-test.nso / extras-release.nso   the module (test = with log lines, release = APEX_RELEASE=1, no log text)
  extras.json                            ids in flag order, magic, sha256 of both files
  source/                                the complete source (GPL-2.0: exlaunch) - main.cpp + the exlaunch library + Makefile, so anyone can rebuild it"""
import hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR))
from backend import extras as X                                    # noqa: E402

CODEMOD = EDITOR.parent / 'codemod'
OUT = EDITOR / 'extras'
NAME = 'editor-extras-all'
MAGIC = b'P4XTRAS1'
# user 2026-12-08 "have every mod say that it was made with OnionWorks in their code": one line in every code module, logged at game start
import re as _re
VERSION = _re.search(r"^VERSION = '([^']+)'", (Path(__file__).resolve().parent / 'make_share.py').read_text(), _re.M).group(1)
MADE_WITH = 'Made with OnionWorks %s by Piook8, Applesaus88 and K' % VERSION
MAX = 24


def source(ids):
    incs, parts, calls = [], [], []
    for i, eid in enumerate(ids):
        e = X.BY_ID[eid]
        ns, inc, part = X._wrap(eid, (CODEMOD / 'mods_src' / e['src']).read_text())
        incs += [x.strip() for x in inc if x.strip() not in incs]
        parts.append('// ===== %s (%s) =====\n%s' % (e['name'], e['src'], part))
        calls.append('    if (kP4Extras[9 + %d]) %s::Install(x0, x1);     // %s' % (i, ns, eid))
    flags = ', '.join(["'%s'" % chr(c) for c in MAGIC] + [str(len(ids))] + ['0'] * MAX)
    return ('// The map editor\'s code extras (share/make_extras_module.py): every extra in its own namespace, switched on by the flag bytes below,\n'
            '// which the editor sets when it puts this module into a hack (backend/extras.py patch_module). Extras: %s\n' % ', '.join(ids)
            + '\n'.join(incs) + '\n\n'
            + '// "P4XTRAS1", number of extras, one byte per extra (1 = install). volatile: read at run time, never folded by the compiler.\n'
            + 'extern "C" __attribute__((used)) const volatile unsigned char kP4Extras[%d] = {%s};\n' % (9 + MAX, flags)
            + 'extern "C" __attribute__((used)) const char kMadeWith[] = "%s";\n\n' % MADE_WITH
            + '\n'.join(parts)
            + '\n\nextern "C" void exl_main(void* x0, void* x1) {\n    { const volatile char* mw = kMadeWith; if (!mw[0]) return; }     // read at run time: the line stays in every build\n    Logging.Log("[OnionWorks] %s", kMadeWith);\n    exl::hook::Initialize();\n' + '\n'.join(calls)
            + '\n}\n\nextern "C" NORETURN void exl_exception_entry() {\n    EXL_ABORT("");\n}\n')


def build(release):
    env = dict(os.environ, APEX_RELEASE='1' if release else '0')
    # clean build: build.sh only recompiles main.cpp, so library objects of the OTHER mode (log code on / off) were reused - a release module
    # came out 72 KB instead of 32 KB with the test build's logging library (2026-11-10)
    shutil.rmtree(CODEMOD / 'build', ignore_errors=True)
    p = subprocess.run(['zsh', str(CODEMOD / 'build.sh'), NAME, '9'], cwd=str(CODEMOD), env=env, capture_output=True, text=True)
    out = CODEMOD.parent / 'mods' / NAME / 'exefs' / 'subsdk9'
    if p.returncode != 0 or not out.exists():
        sys.exit('build failed:\n' + '\n'.join((p.stdout + p.stderr).splitlines()[-15:]))
    dst = OUT / ('extras-%s.nso' % ('release' if release else 'test'))
    shutil.copy2(out, dst)
    data = dst.read_bytes()
    seg = X.nso_segment_of(data, data.find(MAGIC))                  # checks: once, in a plain segment
    assert data.count(MAGIC) == 1 and seg is not None, 'flag bytes not found once in a plain segment of %s' % dst
    return dst, hashlib.sha256(data).hexdigest()


def _public(t):
    """no folder names of the build computer in shipped text (comments name the SSD's Ghidra files)"""
    t = t.replace('/Volumes/' + 'pikmin/', '').replace(str(Path.home()), '~')
    return t


def ship_source(src):
    s = OUT / 'source'
    shutil.rmtree(s, ignore_errors=True)
    for f in ('Makefile', 'config.mk', 'exlaunch.sh', 'LICENSE', 'nso_ro_plain.py'):
        if (CODEMOD / f).exists():
            (s).mkdir(parents=True, exist_ok=True)
            shutil.copy2(CODEMOD / f, s / f)
    shutil.copytree(CODEMOD / 'misc', s / 'misc', ignore=shutil.ignore_patterns('*.bak*', '.DS_Store'))
    keep_prog = {'loggers.hpp', 'setting.hpp', 'version.hpp', 'offsets.hpp'}
    def ign(d, names):
        if Path(d).name == 'program':
            return [n for n in names if n not in keep_prog]
        return [n for n in names if '.bak' in n or n == '.DS_Store']
    shutil.copytree(CODEMOD / 'source', s / 'source', ignore=ign)
    (s / 'source/program/main.cpp').write_text(_public(src))
    mk = s / 'config.mk'
    if mk.exists():                                                 # the build computer's Ryujinx folder (only for 'make deploy' there)
        mk.write_text(re.sub(r'(?m)^RYU_PATH\s*:=.*$', 'RYU_PATH := $(HOME)/Library/Application Support/Ryujinx', mk.read_text()))
    for f in s.rglob('*'):
        if f.is_file() and f.suffix in ('.cpp', '.hpp', '.h', '.mk', '.py', '.sh', '.txt', '.c', '.s', '.ld') or f.name in ('Makefile',):
            t = f.read_text(errors='ignore')
            if _public(t) != t:
                f.write_text(_public(t))
    (s / 'source/program/build_mode.hpp').write_text('#define APEX_RELEASE 0\n#define APEX_BUILD_STAMP ""\n')
    (s / 'BUILD.txt').write_text('Code extras of the P4 Map Editor (exlaunch module, GPL-2.0, see LICENSE).\n'
                                 'Build: devkitPro (devkitA64) + make in this folder -> deploy/subsdk9; then nso_ro_plain.py deploy/subsdk9\n'
                                 '(keeps the read-only segment uncompressed so the editor can set the flag bytes kP4Extras).\n'
                                 'Release build: set APEX_RELEASE 1 in source/program/build_mode.hpp.\n')


if __name__ == '__main__':
    ids = [e['id'] for e in X.CATALOG if e['kind'] == 'code' and X.for_this_game(e)]
    assert len(ids) <= MAX
    src = source(ids)
    OUT.mkdir(exist_ok=True)
    (CODEMOD / 'mods_src' / (NAME + '.cpp')).write_text(src)
    files = {}
    for rel in (False, True):
        dst, h = build(rel)
        files[dst.name] = h
        print('built', dst.name, dst.stat().st_size, 'bytes')
    ship_source(src)
    (OUT / 'extras.json').write_text(json.dumps({'ids': ids, 'magic': MAGIC.decode(), 'game': X.config.GAME_VERSION,
                                                 'built': time.strftime('%Y-%m-%d %H:%M'), 'sha256': files}, indent=1))
    print('extras module: %d extras: %s' % (len(ids), ', '.join(ids)))
