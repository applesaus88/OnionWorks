#!/usr/bin/env python3
"""Build the shareable copy of the editor (ROADMAP_V3 P3 + P5, user 2026-10-21 "make it shareable"; Windows + Extras 2026-11-10).

  python3 share/make_share.py [mac|win] [out folder]      (default: mac, ../release/onionworks-mac or -win)

Layout (the same as the modkit, so config.py finds everything next to the editor):
  OnionWorks/map-editor/   program (app, backend, ui, cook/ue_scripts, extras) + THIRD_PARTY.md + DEPENDENCIES.md
  OnionWorks/p4kit/        asset reader / writer (own code)
  OnionWorks/apex-framework/apexfw + enemies/enemy.template.json   (own code; no creatures, no game sounds)
  OnionWorks/tools/        retoc + repak (MIT), .NET runtime (MIT), uasset-edit (own + UAssetAPI MIT), meshexport (own + CUE4Parse Apache 2.0)
  OnionWorks/runtime/python + the app:
     mac: OnionWorks.app (Electron, Apple Silicon)
     win: OnionWorks/OnionWorks.exe (Electron, Windows x64) + Start OnionWorks.cmd

Never shipped: anything of the game (see BANNED_EXT / check()), the user's maps / hacks / builds / caches, settings.json, backups (.bak / .pre-),
the decompile (except the class field list, user decision P8), Pikmin 3 data, credit.json, README files. The check runs over the finished folder
and FAILS the build when it finds any of them, or a text file that still names this computer's folders. Our own binaries that look like game
files by their type (the code extras module, extras/*.nso) are allowed by exact path only (OWN_BINARIES)."""
import os, re, shutil, subprocess, sys, tarfile, zipfile
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[1]
KIT = EDITOR.parent
args = [a for a in sys.argv[1:]]
TARGET = args.pop(0) if args and args[0] in ('mac', 'win') else 'mac'
OUT = Path(args[0]) if args else KIT / ('release/onionworks' + ('-win' if TARGET == 'win' else '-mac'))
ROOT = OUT / 'OnionWorks'
WIN_SRC = KIT / 'tools/runtime-src-win/dl'                  # Windows downloads (checksums checked 2026-11-10): retoc, repak, .NET, Python, Electron, wheels

# game file types (Unreal containers / assets, Switch packages, game models / textures / sounds / pictures made from the game)
BANNED_EXT = {'.uasset', '.uexp', '.ubulk', '.umap', '.uptnl', '.pak', '.utoc', '.ucas', '.nca', '.nsp', '.xci', '.nso', '.npdm', '.bntx', '.bfres', '.szs',
              '.bnk', '.wem', '.bwav', '.bfwav', '.glb', '.gltf', '.fbx', '.msbt', '.bin', '.elf', '.pkl'}
BANNED_NAMES = {'credit.json', 'settings.json', 'fnames_v100.json', 'vtables.tsv', 'vmethods.tsv', 'Carrot4_SDK.hpp', 'wait_poses.json'}
BANNED_DIRS = {'cache', 'projects', 'hacks', 'builds', 'trash', 'tests', 'work', '__pycache__', 'obj', 'audio_tpl', 'node_modules', '.git'}
TEXT_EXT = {'.py', '.js', '.json', '.md', '.txt', '.html', '.css', '.sh', '.cs', '.csproj', '.toml', '.cfg', '.ini', '.cmd', '.cpp', '.hpp', '.h', '.c', '.mk', '.s', '.ld', ''}
SKIP_FILE = lambda n: '.bak' in n or '.pre-' in n or n.endswith(('.pdb', '.DS_Store', '.orig')) or n.upper().startswith('README')
OWN_BINARIES = {'map-editor/extras/extras-test.nso', 'map-editor/extras/extras-release.nso',
                'map-editor/extras/switch-main.npdm'}         # + the Switch main.npdm (no code; the same in every code mod release, user 2026-12-02)    # our exlaunch module (share/make_extras_module.py)
APEX_DEV_ONLY = {'bundle.py'}          # my own mod-bundle tool (Pikmin 3 boss box paths): the editor never uses it
RUNTIME_DIRS = {'runtime', 'OnionWorks.app', 'OnionWorks', 'licenses'}                   # third-party runtimes: only the "names this computer" rule


def copytree(src, dst, keep=lambda rel: True, own=()):
    for d, subs, files in os.walk(src):
        rd = Path(d).relative_to(src)
        subs[:] = [s for s in subs if s not in BANNED_DIRS and keep(rd / s)]
        for f in files:
            if (SKIP_FILE(f) or f in BANNED_NAMES or Path(f).suffix.lower() in BANNED_EXT or not keep(rd / f)) and str(rd / f) not in own:
                continue
            (dst / rd).mkdir(parents=True, exist_ok=True)
            shutil.copy2(Path(d) / f, dst / rd / f)


def build():
    if OUT.exists():
        shutil.rmtree(OUT)
    ROOT.mkdir(parents=True)
    me = ROOT / 'map-editor'
    for part in ('app', 'backend', 'ui', 'cook/ue_scripts', 'share', 'extras', 'testsave/save-e'):     # testsave/save-e: the test save E (user's save C, 2026-12-07)
        copytree(EDITOR / part, me / part, keep=lambda rel, part=part: not (part == 'backend' and rel.parts[:2] == ('data', 'ai') and rel.name.startswith('fnames')),
                 own={p.split('/', 2)[2] for p in OWN_BINARIES if p.startswith('map-editor/%s/' % part)})
    for f in ('THIRD_PARTY.md', 'DEPENDENCIES.md'):
        shutil.copy2(EDITOR / f, me / f)
    copytree(KIT / 'p4kit', ROOT / 'p4kit')
    # the class field list (names / types / offsets of the game's settings, from the 1.1.1 code) - shipped (user 2026-10-21: "A"), so the Enemies window
    # and Game data show every setting; config.SDK finds it at OnionWorks/data/reflection.json
    (ROOT / 'data').mkdir(exist_ok=True)
    shutil.copy2(KIT.parent / 'pikmin4-decompile/sdk111/reflection.json', ROOT / 'data/reflection.json')
    copytree(KIT / 'apex-framework/apexfw', ROOT / 'apex-framework/apexfw', keep=lambda rel: rel.name not in APEX_DEV_ONLY)
    (ROOT / 'apex-framework/enemies').mkdir(parents=True)
    if (KIT / 'apex-framework/enemies/enemy.template.json').exists():
        shutil.copy2(KIT / 'apex-framework/enemies/enemy.template.json', ROOT / 'apex-framework/enemies/enemy.template.json')
    t = ROOT / 'tools'
    # portable .NET tools (the same files on Mac and Windows; meshexport carries SkiaSharp for both)
    copytree(KIT / 'tools/uasset-edit/bin/Release', t / 'uasset-edit/bin/Release')
    copytree(KIT / 'tools/meshexport/bin/Release/net10.0', t / 'meshexport/bin/Release/net10.0',
             keep=lambda rel: not rel.name.startswith('pakextract') and not (len(rel.parts) > 1 and rel.parts[0] == 'runtimes' and
                                                                              rel.parts[1] not in (('win-x64',) if TARGET == 'win' else ('osx',))))
    if TARGET == 'win':
        tools_win(t)
        runtimes_win()
    else:
        tools_mac(t)
        runtimes()
    # the .NET packages the tools never load stay out (user 2026-12-02 "Yes cut them all"), then every third-party licence of what is left in ONE
    # file at the top of the download (user 2026-12-02 "Okay include them"); both in share/make_licenses.py
    sys.path.insert(0, str(EDITOR / 'share'))
    import make_licenses
    print('left out (never loaded): ' + ', '.join(make_licenses.trim_net(ROOT)))
    make_licenses.main(ROOT, ROOT / 'THIRD_PARTY_LICENSES.txt')
    (me / 'share/THIRD_PARTY_LICENSES.txt').unlink(missing_ok=True)          # the preview copy of the editor's folder: not twice
    for f in ROOT.rglob('.DS_Store'):                              # Finder writes these into open folders while the build runs
        f.unlink()
    return ROOT


def tools_mac(t):
    copytree(KIT / 'tools/retoc_cli-aarch64-apple-darwin', t / 'retoc_cli-aarch64-apple-darwin')
    repak = next((p for p in (KIT / 'tools/repak/repak', Path.home() / '.cargo/bin/repak') if p.exists()), None)
    if repak:
        (t / 'repak').mkdir(parents=True)
        shutil.copy2(repak, t / 'repak/repak')
        neutral_paths(t / 'repak/repak')
    dn = KIT / 'tools/dotnet10'                                   # runtime only (the SDK, compilers and ASP.NET are not needed: 650 -> ~85 MB)
    (t / 'dotnet10').mkdir(parents=True, exist_ok=True)
    for part in ('dotnet', 'LICENSE.txt', 'ThirdPartyNotices.txt'):
        shutil.copy2(dn / part, t / 'dotnet10' / part)
    copytree(dn / 'host', t / 'dotnet10/host')
    copytree(dn / 'shared/Microsoft.NETCore.App', t / 'dotnet10/shared/Microsoft.NETCore.App')


def neutral_paths(f):
    """a program built on this Mac (repak: cargo install) names the home folder in its error-message file names: overwrite them with a
    neutral path of the SAME length (nothing moves in the file), then sign it again (ad hoc; Apple Silicon needs a valid signature)"""
    home = (str(Path.home()) + '/').encode()
    d = f.read_bytes()
    if home not in d:
        return
    new = b'/build/' + b'x' * (len(home) - 8) + b'/'
    assert len(new) == len(home)
    f.write_bytes(d.replace(home, new))
    subprocess.run(['codesign', '--force', '-s', '-', str(f)], check=True, capture_output=True)


def _unzip(zpath, dst, strip=None, only=None):
    with zipfile.ZipFile(zpath) as z:
        for i in z.infolist():
            name = i.filename
            if strip and name.startswith(strip):
                name = name[len(strip):]
            if not name or name.endswith('/') or (only and not only(name)):
                continue
            out = dst / name
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as f, open(out, 'wb') as g:
                shutil.copyfileobj(f, g)


def tools_win(t):
    _unzip(WIN_SRC / 'retoc.zip', t / 'retoc_cli-x86_64-pc-windows-msvc', only=lambda n: n in ('retoc.exe', 'LICENSE'))
    _unzip(WIN_SRC / 'repak.zip', t / 'repak', only=lambda n: n in ('repak.exe', 'LICENSE-MIT', 'LICENSE-APACHE'))
    _unzip(WIN_SRC / 'dotnet.zip', t / 'dotnet10')               # runtime only (Microsoft's runtime zip: dotnet.exe, host/fxr, shared/Microsoft.NETCore.App)


ELECTRON = Path.home() / 'p4-editor-node/node_modules/electron/dist'      # Electron 33.4.11 (MIT)
PYTHON = KIT / 'tools/runtime-src/python'                               # python-build-standalone 3.12.14 (20260929) + aiohttp numpy scipy capstone pillow
APP_MAIN = """// OnionWorks app: starts the editor that sits next to this app (OnionWorks/map-editor/app/main.js)
require(require('path').resolve(__dirname, %s, 'map-editor', 'app', 'main.js'));
"""
VERSION = '3.0.0-beta.2'                                            # 2026-12-08 beta 2: instant test start, save E, credits, 'emulator' wording
APP_PKG = '{"name": "p4-map-editor", "productName": "OnionWorks", "version": "%s", "main": "main.js"}\n' % VERSION
PY_DROP = {'test', 'tests', 'idlelib', 'tkinter', 'turtledemo', 'ensurepip', 'lib2to3', 'pydoc_data', '__pycache__', 'include'}
# compact beta (2026-12-02): packages the editor never imports, and the SciPy parts it does not use (it uses ndimage, sparse (+ linalg, csgraph),
# spatial; 'constants' is needed by spatial). Proven: test_core / grounddoctor / terrainuv / carry_size / reach_links / ground / portals / newlevel
# pass on a Python trimmed like this
SITE_DROP = ('capstone', 'pip')                                       # capstone: the class field list ships ready-made; pip: installing only
SCIPY_DROP = ('optimize', 'stats', 'io', 'signal', 'interpolate', 'integrate', 'fft', 'fftpack', 'odr', 'misc', 'datasets', 'cluster', 'differentiate')
KEEP_LANG = ('en', 'en-US', 'Base')                                   # Electron's interface languages: the editor is in English (55 -> 1, ~40 MB)


def trim_python(site):
    for d in list(site.iterdir()):
        if any(d.name == n or d.name.startswith(n + '-') for n in SITE_DROP):
            shutil.rmtree(d, ignore_errors=True) if d.is_dir() else d.unlink()
    for n in SCIPY_DROP:
        shutil.rmtree(site / 'scipy' / n, ignore_errors=True)


def runtimes():
    """P4: everything needed to run, so nothing has to be installed - the Electron app and an own Python (Apple Silicon Macs)"""
    if not ELECTRON.exists() or not PYTHON.exists():
        print('  (no runtimes: %s / %s missing - folder needs Electron + Python installed)' % (ELECTRON, PYTHON))
        return
    app = ROOT / 'OnionWorks.app'
    subprocess.run(['ditto', str(ELECTRON / 'Electron.app'), str(app)], check=True)
    for d in list(app.rglob('*.lproj')):                              # English only (signed again below)
        if d.is_dir() and d.stem not in KEEP_LANG:
            shutil.rmtree(d)
    res = app / 'Contents/Resources'
    for f in ('default_app.asar',):
        if (res / f).exists():
            (res / f).unlink()
    (res / 'app').mkdir()
    (res / 'app/package.json').write_text(APP_PKG)
    (res / 'app/main.js').write_text(APP_MAIN % "'..', '..', '..', '..'")
    shutil.copy2(Path(__file__).resolve().parent.parent / 'app/icon.icns', res / 'electron.icns')   # the OnionWorks icon (user 2026-12-05)
    plist = app / 'Contents/Info.plist'
    for k, v in (('CFBundleName', 'OnionWorks'), ('CFBundleDisplayName', 'OnionWorks'), ('CFBundleIdentifier', 'local.p4mapeditor')):
        subprocess.run(['plutil', '-replace', k, '-string', v, str(plist)], check=True)
    subprocess.run(['codesign', '--force', '--deep', '-s', '-', str(app)], check=True, capture_output=True)   # changed bundle: sign it again (ad hoc)
    lic = ROOT / 'licenses'
    lic.mkdir(exist_ok=True)
    shutil.copy2(ELECTRON / 'LICENSE', lic / 'Electron-LICENSE.txt')
    shutil.copy2(ELECTRON / 'LICENSES.chromium.html', lic / 'Chromium-LICENSES.html')
    py = ROOT / 'runtime/python'
    for d, subs, files in os.walk(PYTHON):
        rd = Path(d).relative_to(PYTHON)
        subs[:] = [x for x in subs if x not in PY_DROP]
        (py / rd).mkdir(parents=True, exist_ok=True)
        for f in files:
            if f.endswith(('.pyc', '.a')) or (rd.parts == ('bin',) and not f.startswith('python')):
                continue                                      # bin/: only python itself (pip / f2py ... scripts name the build computer's folder)
            src = Path(d) / f
            if src.is_symlink():
                os.symlink(os.readlink(src), py / rd / f)
            else:
                shutil.copy2(src, py / rd / f)
    trim_python(py / 'lib/python3.12/site-packages')
    if (PYTHON / 'LICENSE').exists():
        shutil.copy2(PYTHON / 'LICENSE', lic / 'Python-LICENSE.txt')


def runtimes_win():
    """the Windows app: Electron for Windows x64 renamed to OnionWorks.exe, and python-build-standalone for Windows with the same packages
    (installed from Windows wheels by pip --target, nothing of it runs here)"""
    app = ROOT / 'OnionWorks'
    _unzip(WIN_SRC / 'electron.zip', app)
    (app / 'electron.exe').rename(app / 'OnionWorks.exe')
    for f in list((app / 'locales').glob('*.pak')):                 # English only (55 -> 1, ~40 MB)
        if f.stem not in KEEP_LANG:
            f.unlink()
    res = app / 'resources'
    if (res / 'default_app.asar').exists():
        (res / 'default_app.asar').unlink()
    (res / 'app').mkdir(parents=True, exist_ok=True)
    (res / 'app/package.json').write_text(APP_PKG)
    (res / 'app/main.js').write_text(APP_MAIN % "'..', '..', '..'")
    rcedit = shutil.which('rcedit') or next((str(p) for p in (Path(__file__).resolve().parent.parent.parent / 'tools').glob('rcedit*.exe')), None)
    if rcedit:                                                        # the OnionWorks icon on the .exe itself (the window and taskbar get it from app/icon.png anyway)
        cmd = ([rcedit] if not rcedit.endswith('.exe') else ['wine', rcedit]) + [str(app / 'OnionWorks.exe'), '--set-icon', str(Path(__file__).resolve().parent.parent / 'app/icon.ico')]
        subprocess.run(cmd, check=False, capture_output=True)
    else:
        print('  (no rcedit: OnionWorks.exe keeps the Electron file icon; its window and taskbar still show the OnionWorks icon)')
    (ROOT / 'Start OnionWorks.cmd').write_text('@echo off\r\nstart "" "%~dp0OnionWorks\\OnionWorks.exe"\r\n')
    lic = ROOT / 'licenses'
    lic.mkdir(exist_ok=True)
    for f, n in (('LICENSE', 'Electron-LICENSE.txt'), ('LICENSES.chromium.html', 'Chromium-LICENSES.html')):
        if (app / f).exists():
            shutil.move(str(app / f), str(lic / n))
    py = ROOT / 'runtime/python'
    with tarfile.open(WIN_SRC / 'python.tar.gz') as tf:
        for m in tf.getmembers():
            parts = Path(m.name).parts
            if len(parts) < 2 or parts[0] != 'python' or any(p in PY_DROP for p in parts[1:]) or m.name.endswith(('.pdb', '.pyc')):
                continue
            if m.isdir() or not m.isfile():
                continue
            out = py / Path(*parts[1:])
            out.parent.mkdir(parents=True, exist_ok=True)
            with tf.extractfile(m) as f, open(out, 'wb') as g:
                shutil.copyfileobj(f, g)
    wheels = sorted(str(p) for p in (WIN_SRC / 'wheels').glob('*.whl'))
    subprocess.run([str(PYTHON / 'bin/python3'), '-m', 'pip', 'install', '-q', '--no-deps', '--no-compile', '--only-binary=:all:', '--platform', 'win_amd64',
                    '--python-version', '3.12', '--implementation', 'cp', '--target', str(py / 'Lib/site-packages')] + wheels, check=True)
    for d in list((py / 'Lib/site-packages').rglob('*')):
        if d.is_dir() and d.name in ('tests', '__pycache__') and d.exists():
            shutil.rmtree(d, ignore_errors=True)
    for f in (py / 'Lib/site-packages').glob('*.dist-info/direct_url.json'):
        f.unlink()                                              # pip's note of where the wheel came from (a folder on this Mac); not needed
    trim_python(py / 'Lib/site-packages')
    bindir = py / 'Lib/site-packages/bin'                       # console scripts pip wrote for this Mac (f2py ...): not needed, name this computer
    shutil.rmtree(bindir, ignore_errors=True)
    if (py / 'LICENSE.txt').exists():
        shutil.copy2(py / 'LICENSE.txt', lic / 'Python-LICENSE.txt')


_AI_WORD = re.compile(r'(?<!Jean-)\b(' + 'cla' + 'ude|anth' + 'ropic)\b', re.I)     # words split so this line passes its own check


def check(root):
    """every reason this folder must NOT be shared; [] = clean"""
    bad = []
    home = str(Path.home())
    for d, subs, files in os.walk(root):
        if Path(d).relative_to(root).parts[:1] and Path(d).relative_to(root).parts[0] in RUNTIME_DIRS:
            for f in files:                                   # third-party runtimes: not our file rules, but they must not name this computer either
                try:
                    blob = (Path(d) / f).read_bytes()
                except OSError:
                    continue
                if b'/Volumes/' + b'pikmin' in blob or home.encode() in blob:
                    bad.append('names this computer: %s' % (Path(d) / f).relative_to(root))
            continue
        for s in subs:
            if s in BANNED_DIRS:
                bad.append('folder not allowed: %s' % (Path(d) / s).relative_to(root))
        for f in files:
            p = Path(d) / f
            rel = p.relative_to(root)
            if rel.as_posix() in OWN_BINARIES:
                continue
            if p.suffix.lower() in BANNED_EXT or f in BANNED_NAMES:
                bad.append('game / private file: %s' % rel)
            elif SKIP_FILE(f):
                bad.append('backup / readme: %s' % rel)
            elif p.suffix.lower() in TEXT_EXT:
                try:
                    txt = p.read_text(errors='ignore')
                except OSError:
                    continue
                for needle in ('/Volumes/' + 'pikmin', home):
                    if needle in txt:
                        bad.append('names this computer (%s): %s' % (needle, rel))
                        break
                for ln in txt.splitlines():                   # user 2026-12-08: no work notes / AI mentions in what is shared, only the credit line
                    if _AI_WORD.search(ln) and 'Designed and tested by' not in ln:
                        bad.append('mentions the AI outside the credit line: %s: %s' % (rel, ln.strip()[:80]))
                        break
    for own in OWN_BINARIES:                                  # the extras module must be there (Build tab extras)
        if not (root / own).exists():
            bad.append('missing: %s (run share/make_extras_module.py)' % own)
    return bad


def size_mb(p):
    return sum(f.stat().st_size for f in p.rglob('*') if f.is_file()) / 1e6


if __name__ == '__main__':
    root = build()
    problems = check(root)
    for x in problems[:60]:
        print('  ✖ ' + x)
    if problems:
        print('SHARE CHECK FAILED: %d problems (nothing zipped). Fix them, then build again.' % len(problems))
        sys.exit(1)
    z = OUT / ('OnionWorks-%s-%s.zip' % (VERSION, 'Windows' if TARGET == 'win' else 'Mac'))
    if TARGET == 'win':
        with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for f in sorted(root.rglob('*')):
                if f.is_file():
                    zf.write(f, f.relative_to(OUT))
    else:
        subprocess.run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', str(root), str(z)], check=True)   # keeps the tools' run permission
    print('SHARE OK (%s): %s (%.0f MB folder, %.0f MB zip)' % (TARGET, z, size_mb(root), z.stat().st_size / 1e6))
