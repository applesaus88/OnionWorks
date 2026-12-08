"""Builds the community package of the mod merger: release/p4-mod-merger/ + release/p4-mod-merger-v<version>.zip

    python3 -m p4kit.make_merger_release [version]

Holds only p4kit code, retoc + repak (their own licenses) and two double-click launchers. No game data, nothing of this computer:
the Mac repak (built here with cargo) has its home-folder path overwritten (same length, re-signed), and the result is checked for it."""
import shutil, subprocess, sys, zipfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
REL = KIT / 'release'
WIN = KIT / 'tools/runtime-src-win/dl'
FILES = ['__init__.py', '__main__.py', 'uasset.py', 'properties.py', 'locres.py', 'cityhash.py', 'zenfix.py', 'merge.py', 'dump.py',
         'extract.py', 'patch.py', 'build_mod.py', 'gvas.py', 'doctor.py', 'save.py', 'modset.py', 'README.md']

HOWTO = """P4 Mod Merger {v}
==================

Pikmin 4 mods that change the same game file do not mix: the game takes the whole file from one mod and the other mod's changes to it
are lost (two mods that each add a creature to the same table: one of them is broken). This tool looks inside every file that more than
one of your mods changes, compares each with the game's own copy and builds one file with all their changes.

You need
- Python 3.8 or newer (python.org; on Windows tick "Add Python to PATH").
- The game's own containers from your own dump of Pikmin 4: the folder with global.utoc, global.ucas, Carrot4-Switch.utoc,
  Carrot4-Switch.ucas and Carrot4-Switch.pak (romfs/Carrot4/Content/Paks), same game version as your mods.

Use
- Mac: double-click "Merge mods.command" (first time: right-click > Open). Windows: double-click "Merge mods.bat".
- Drag the game folder and then each mod folder into the window. The result is a new mod folder, "merged" by default.
- Install it as one more mod and KEEP THE ORIGINAL MODS ENABLED: the merged files load above them, everything else still comes from them.
- Read merge-report.txt: what was merged, which values two mods disagree on (and which one won), and what could not be merged.
- Check first which of your mods clash: python3 -m p4kit doctor YOUR_MODS_FOLDER   (code slots, containers, files; --fix for code slots)
- Command line: python3 p4merge.py MOD MOD ... --game-paks FOLDER [--out FOLDER] [--prefer MOD] [--check-only]   (--help for more)

Good to know
- The mods are only read, never changed. Run it again whenever you add, remove or update a mod.
- Merged: data tables (rows, values), settings in game objects, lists such as object placements (added, removed and changed items),
  text tables (per text entry).
- Not merged, only reported: textures, models, sounds, menus and other files that are not plain settings; files that two mods both add
  as new files; values two mods set differently (the mod with the higher container number wins, or the one you name with --prefer).
- Code mods (exefs/subsdkN) cannot be merged: the report says when two of them use the same slot.
- Every merged file is read back from the finished container and checked against every mod before you get it.

For modders: the same folder is p4kit, the Python tools under it. `python3 -m p4kit` lists the commands (extract game files, dump
any table as JSON, patch values into a new mod, merge, text tables); p4kit/README.md has a start-to-finish example.
"""

COMMAND = """#!/bin/bash
cd "$(dirname "$0")"
python3 p4merge.py
"""

BAT = """@echo off
cd /d "%~dp0"
python p4merge.py
if errorlevel 9009 (echo Python was not found: install it from python.org and tick "Add Python to PATH". & pause)
"""


def neutral_paths(f):
    home = (str(Path.home()) + '/').encode()
    d = f.read_bytes()
    if home in d:
        new = b'/build/' + b'x' * (len(home) - 8) + b'/'
        f.write_bytes(d.replace(home, new))
        subprocess.run(['codesign', '--force', '-s', '-', str(f)], check=True, capture_output=True)


def unzip(z, dst, names):
    with zipfile.ZipFile(z) as zz:
        for n in names:
            (dst / n).parent.mkdir(parents=True, exist_ok=True)
            (dst / n).write_bytes(zz.read(n))


def build(version):
    out = REL / 'p4-mod-merger'
    if out.exists():
        shutil.rmtree(out)
    (out / 'p4kit').mkdir(parents=True)
    for f in FILES:
        shutil.copy2(KIT / 'p4kit' / f, out / 'p4kit' / f)
    shutil.copy2(KIT / 'p4kit/merge_launcher.py', out / 'p4merge.py')
    t = out / 'tools'
    mac = t / 'retoc_cli-aarch64-apple-darwin'
    mac.mkdir(parents=True)
    for f in ('retoc', 'LICENSE'):
        shutil.copy2(KIT / 'tools/retoc_cli-aarch64-apple-darwin' / f, mac / f)
    (t / 'repak').mkdir()
    shutil.copy2(Path.home() / '.cargo/bin/repak', t / 'repak/repak')
    neutral_paths(t / 'repak/repak')
    unzip(WIN / 'retoc.zip', t / 'retoc_cli-x86_64-pc-windows-msvc', ['retoc.exe', 'LICENSE'])
    unzip(WIN / 'repak.zip', t / 'repak', ['repak.exe', 'LICENSE-MIT', 'LICENSE-APACHE'])
    (out / 'HOW TO USE.txt').write_text(HOWTO.format(v=version))
    (out / 'Merge mods.command').write_text(COMMAND)
    (out / 'Merge mods.command').chmod(0o755)
    (out / 'Merge mods.bat').write_text(BAT.replace('\n', '\r\n'))
    for f in (t / 'retoc_cli-aarch64-apple-darwin/retoc', t / 'repak/repak', out / 'p4merge.py'):
        f.chmod(0o755)
    # nothing of this computer in the package
    home = str(Path.home()).encode()
    bad = [str(f.relative_to(out)) for f in out.rglob('*') if f.is_file() and (home in f.read_bytes() or Path.home().name.encode() in f.read_bytes())]
    if bad:
        sys.exit('personal paths in: %s' % bad)
    z = REL / ('p4-mod-merger-v%s.zip' % version)
    with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED) as zz:
        for f in sorted(out.rglob('*')):
            if f.is_file() and f.name != '.DS_Store' and '__pycache__' not in f.parts:
                info = zipfile.ZipInfo.from_file(f, 'p4-mod-merger/' + f.relative_to(out).as_posix())
                info.compress_type = zipfile.ZIP_DEFLATED
                zz.writestr(info, f.read_bytes())
    return out, z


if __name__ == '__main__':
    o, z = build(sys.argv[1] if len(sys.argv) > 1 else '1.0')
    print(o)
    print(z, z.stat().st_size // 1024, 'KB')
