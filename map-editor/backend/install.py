"""Where a built mod is installed (user 2026-11-10: "Can others that dont use ryujinx also do that? that You can give another folder where it puts the
mod"). settings.json 'install_kind' + 'install_dir' (+ 'install_name'), chosen in Help > Setup:
  ryujinx   Ryujinx's mods/contents/0100b7c00933a000/<mod>/          (default, as before)
  emulator  a yuzu-family emulator's load/0100B7C00933A000/<mod>/  (Eden, Citron, Sudachi, Suyu, yuzu: the same one-folder-per-mod layout)
  folder    any folder: <folder>/<mod>/romfs|exefs                   (copy it by hand wherever you like)
  sdcard    a Switch SD card: atmosphere/contents/0100B7C00933A000/romfs|exefs - Atmosphere has NO folder per mod, every mod shares it, so the
            editor writes a list of its own files (p4-editor-<mod>.txt) next to them and removes only those on the next install / uninstall
The game's save is reset (map generation, saves.py) for Ryujinx and for the Eden-type emulators (their nand/user/save, 2026-12-02 "make it also work
with other emulators like eden"); a folder / SD card gets a note."""
import json, os, platform, shutil
from pathlib import Path
from . import config

TID = config.TITLE_ID                                     # 0100B7C00933A000
KINDS = ('ryujinx', 'emulator', 'folder', 'sdcard')
SKIP = shutil.ignore_patterns('BUILD-INFO.json', '.DS_Store')


def kind():
    k = config.SETTINGS.get('install_kind') or 'ryujinx'
    return k if k in KINDS else 'ryujinx'


def _dir():
    d = config.SETTINGS.get('install_dir')
    return Path(d).expanduser() if d else None


def mods_root():
    """the folder that holds one folder per mod (ryujinx / emulator / folder); for an SD card the shared atmosphere folder of the game"""
    k = kind()
    if k == 'ryujinx':
        return config.RYUJINX / 'mods/contents' / TID.lower()
    if k == 'sdcard':
        return _dir() / 'atmosphere/contents' / TID if _dir() else None
    return _dir()


def emu_data():
    """an Eden-type emulator's data folder (the one with load/ nand/ log/) when that is where mods go: <data>/load/<TID> -> <data>"""
    if kind() != 'emulator' or not _dir():
        return None
    f = _emu_found(config.SETTINGS.get('install_name') or '') if config.SETTINGS.get('install_name') in _EMUS else None
    if f and Path(_dir()) == f[1] / TID:
        return f[0]
    d = _dir()
    return d.parent.parent if d.parent.name.lower() == 'load' else (d.parent if d.name.lower() == 'load' else None)


def emu_nand():
    """the emulator's NAND folder (saves in user/save): its own setting when it was moved, else <data>/nand"""
    if kind() != 'emulator':
        return None
    nm = config.SETTINGS.get('install_name') or ''
    f = _emu_found(nm) if nm in _EMUS else None
    if f and Path(_dir()) == f[1] / TID:
        return f[2]
    d = emu_data()
    return d / 'nand' if d else None


def name():
    k = kind()
    return config.SETTINGS.get('install_name') or {'ryujinx': 'the emulator', 'emulator': 'your emulator', 'folder': 'your mods folder', 'sdcard': 'the SD card'}[k]


def target():
    r = mods_root()
    k = kind()
    ok = bool(r) and (r.exists() or (k != 'ryujinx' and r.parent.exists()) or (k == 'sdcard' and _dir() and _dir().exists()))
    how = {'ryujinx': 'Enable it in the emulator (right-click Pikmin 4 > Manage Mods) and start the game.',
           'emulator': 'Turn it on in %s (right-click Pikmin 4 > Properties > Add-ons) and start the game.' % name(),
           'folder': 'Copy the mod\'s folder from there into your emulator\'s mod folder for Pikmin 4 and turn it on.',
           'sdcard': 'Put the SD card back in the Switch (Atmosphere) and start the game. Code extras on a Switch need main.npdm: Help > Setup > ExeFS.'}[k]
    return {'kind': k, 'name': name(), 'dir': str(r or ''), 'ok': ok, 'how': how, 'savesReset': k == 'ryujinx' or (k == 'emulator' and bool(emu_nand()) and emu_nand().is_dir())}


def install(src: Path, mod: str, log):
    """copy the built mod folder (romfs/ exefs/) to the chosen place; returns the folder it went to, or None when the place is not there"""
    r = mods_root()
    k = kind()
    if not r or (k == 'ryujinx' and not r.exists()) or (k == 'sdcard' and not (_dir() and _dir().exists())):
        log('  %s not found (%s): not installed - Help > Setup > "Where should the editor install your mods?"' % (name(), r or 'not set'))
        return None
    if k == 'sdcard':
        return _install_shared(src, mod, r, log)
    r.mkdir(parents=True, exist_ok=True)
    dst = r / mod
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=SKIP)      # (main.npdm stays: the 2026-12-07 'tick does not stay' was Ryujinx's path prefix match, not this file)
    log('  installed into %s: %s' % (name(), dst))
    return str(dst)


def ryujinx_switch(on, off, log):
    """Ryujinx's list of switched-on mods (games/<title>/mods.json): `on` switched on (added when missing), every name in `off` switched off.
    (2026-12-07: a one-level test installs as <mod>-test-<level> next to the full mod <mod>; both replace the same game files and carry a code
    file, so only one of them may be on.) Only for Ryujinx; elsewhere every mod folder counts as on - the log says what to take out."""
    off = [m for m in off if m and m != on]
    if kind() != 'ryujinx':
        r = mods_root()
        there = [m for m in off if r and (r / m).exists()]
        if there:
            log('  NOTE: take %s out of %s while this one is there: they change the same game files' % (', '.join(there), name()))
        return
    mj = config.RYUJINX / 'games' / TID.lower() / 'mods.json'
    try:
        d = json.load(open(mj)) if mj.exists() else {'mods': []}
    except Exception as ex:
        log('  NOTE: the emulator\'s mod list could not be read (%s): switch the mods on / off in Manage mods yourself' % ex)
        return
    mods, root, changed = d.setdefault('mods', []), mods_root(), []
    names = {m.get('name'): m for m in mods}
    if on not in names:
        mods.append({'name': on, 'path': str(root / on), 'enabled': True}); changed.append(on + ' on')
    elif not names[on].get('enabled'):
        names[on]['enabled'] = True; changed.append(on + ' on')
    for m in off:
        if m in names and names[m].get('enabled'):
            names[m]['enabled'] = False; changed.append(m + ' off')
    # Ryujinx reads a mod's on/off from the FIRST entry whose path is inside the mod's folder path (a prefix match, 2026-12-07): a mod whose
    # name starts with another mod's name gets that one's setting. Say so (Ryujinx's own list order decides which one wins)
    paths = [m.get('path') or '' for m in mods]
    for m in mods:
        p = m.get('path') or ''
        first = next((q for q in paths if q and q in p + '/exefs'), None)
        if first and first != p and m.get('name') in (on,) + tuple(off):
            log('  NOTE: the emulator mixes up "%s" with "%s" (one name starts with the other): rename one of the two mod folders' % (m.get('name'), Path(first).name))
    if changed:
        mj.parent.mkdir(parents=True, exist_ok=True)
        tmp = mj.with_suffix('.json.tmp'); tmp.write_text(json.dumps(d, indent=2)); tmp.replace(mj)
        log('  emulator mods: ' + ', '.join(changed))
        if _ryujinx_open():                  # (2026-12-07: an open Ryujinx kept its own copy of the list and started the game with every mod off)
            log('  NOTE: the emulator is open - it keeps its own copy of this list: quit the emulator completely and start it again, then check Manage mods')


def _ryujinx_open():
    import subprocess
    try:
        if platform.system() == 'Windows':
            out = subprocess.run(['tasklist'], capture_output=True, text=True, timeout=5).stdout
            return 'ryujinx' in out.lower()
        return subprocess.run(['pgrep', '-x', 'Ryujinx'], capture_output=True, timeout=5).returncode == 0
    except Exception:
        return False


def _manifest(r, mod):
    return r / ('p4-editor-%s.txt' % mod)


def _remove_listed(r, mod):
    mf = _manifest(r, mod)
    n = 0
    if mf.exists():
        for rel in mf.read_text().splitlines():
            f = r / rel
            if rel and f.is_file() and f.resolve().is_relative_to(r.resolve()):
                f.unlink()
                n += 1
        mf.unlink()
        for d in sorted((p for p in r.rglob('*') if p.is_dir()), key=lambda p: -len(p.parts)):
            try:
                d.rmdir()                                   # only empty folders the mod left
            except OSError:
                pass
    return n


def _install_shared(src, mod, r, log):
    """Atmosphere layout: our files go straight into atmosphere/contents/<TID>/ next to other mods' files"""
    _remove_listed(r, mod)
    r.mkdir(parents=True, exist_ok=True)
    mine, clash = [], []
    for f in sorted(src.rglob('*')):
        if not f.is_file() or f.name in ('BUILD-INFO.json', '.DS_Store'):
            continue
        rel = f.relative_to(src)
        dst = r / rel
        shared_npdm = rel.as_posix() == 'exefs/main.npdm' and dst.exists()     # another mod's main.npdm: replaced (same system-call rights), but not
        if dst.exists() and not shared_npdm:                                    # listed as ours, so an uninstall never takes it away from that mod
            clash.append(rel.as_posix())
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        if not shared_npdm:
            mine.append(rel.as_posix())
    _manifest(r, mod).write_text('\n'.join(mine) + '\n')
    for c in clash[:6]:
        log('  NOTE: replaced %s on the SD card (another mod had a file with that name)' % c)
    log('  installed onto the SD card: %d files in %s (list: %s)' % (len(mine), r, _manifest(r, mod).name))
    return str(r)


def uninstall(mod):
    r = mods_root()
    if not r or not mod:
        return {'removed': False}
    if kind() == 'sdcard':
        n = _remove_listed(r, mod)
        return {'removed': n > 0, 'files': n, 'path': str(r)}
    d = r / mod
    if not d.exists():
        return {'removed': False}
    shutil.rmtree(d)
    return {'removed': True, 'path': str(d)}


def own_files(mod):
    """the files the editor put on the SD card for this mod (Atmosphere layout), so slot checks do not count them as another mod's"""
    r = mods_root()
    if kind() != 'sdcard' or not r or not _manifest(r, mod).exists():
        return set()
    return set(_manifest(r, mod).read_text().split())


# ---------------------------------------------------------------- setup: what is on this computer
_EMUS = ('Eden', 'Citron', 'Sudachi', 'Suyu', 'yuzu')


def _app_dirs():
    s = platform.system()
    home = Path.home()
    if s == 'Darwin':                                   # Eden on a Mac keeps its data in ~/.local/share/eden (2026-12-02: it was never found)
        return [home / 'Library/Application Support', home / '.local/share']
    if s == 'Windows':
        return [Path(os.environ.get('APPDATA', home / 'AppData/Roaming'))]
    return [home / '.local/share', home / '.config']


def _cfg_dirs():
    s = platform.system()
    home = Path.home()
    if s == 'Windows':
        return [Path(os.environ.get('APPDATA', home / 'AppData/Roaming'))]
    return [home / '.config', home / 'Library/Application Support']


def _qt_dirs(emu):
    """the load / nand folders an Eden-type emulator was told to use in its own settings (qt-config.ini: 'load_directory=...', with
    'load_directory\\default=false' when moved; 2026-12-02 "I just want it to work with every emulator"). {} = the defaults"""
    out = {}
    for base in _cfg_dirs():
        for folder in (emu.lower(), emu):
            for ini in (base / folder / 'qt-config.ini', base / folder / 'config' / 'qt-config.ini'):
                if not ini.is_file():
                    continue
                try:
                    txt = ini.read_text(errors='ignore').splitlines()
                except OSError:
                    continue
                vals = dict(l.split('=', 1) for l in txt if '=' in l)
                for k in ('load', 'nand'):
                    v = vals.get(k + '_directory', '').strip()
                    if v and vals.get(k + '_directory\\default', 'true').strip() == 'false':
                        out[k] = Path(v).expanduser()
                return out
    return out


def _emu_found(emu):
    """(data folder, load folder, nand folder) of an Eden-type emulator on this computer, or None"""
    q = _qt_dirs(emu)
    for base in _app_dirs():
        for folder in (emu.lower(), emu):
            d = base / folder
            if d.is_dir() and ((d / 'nand').is_dir() or (d / 'load').is_dir() or (d / 'keys').is_dir()):    # its data folder, not only a config folder
                return d, q.get('load', d / 'load'), q.get('nand', d / 'nand')
    if q.get('load'):
        return q['load'].parent, q['load'], q.get('nand', q['load'].parent / 'nand')
    return None


def choices():
    """the targets the setup offers, with the emulators found on this computer: Ryujinx, every Eden-type emulator (their own folder settings
    read), and - in the setup - any other emulator or folder by hand"""
    out = [{'kind': 'ryujinx', 'name': 'Ryujinx', 'dir': str(config.RYUJINX / 'mods/contents' / TID.lower()), 'found': config.RYUJINX.exists()}]
    for emu in _EMUS:
        f = _emu_found(emu)
        if f:
            out.append({'kind': 'emulator', 'name': emu, 'dir': str(f[1] / TID), 'found': True})
    return out


def recognize(p):
    """a mod folder the user chose themselves (2026-12-02 "let the user give the mod folder themselves"): which kind of emulator it belongs to, so
    saves work there too. Returns (kind, mods folder, name, extra settings) or None (a plain folder):
      .../load/<TID> (or the load folder, or the data folder with load/ + nand/)      an Eden-type emulator (Eden, Citron, ... and any other yuzu fork)
      a load folder an Eden-type emulator was moved to in its own settings          that emulator
      .../mods/contents/<tid> (or contents/, or the folder with mods/ + bis/)         Ryujinx or a Ryujinx fork, wherever it is"""
    p = Path(p).expanduser()
    low = [x.lower() for x in p.parts]
    if 'atmosphere' in low or (p / 'atmosphere').is_dir():   # a Switch SD card (its root, atmosphere/ or atmosphere/contents/<TID>): Atmosphere's shared folder
        root = Path(*p.parts[:low.index('atmosphere')]) if 'atmosphere' in low else p
        return 'sdcard', root, 'the SD card', {}
    if low[-1] == TID.lower() and len(low) > 2 and low[-2] == 'load':
        load, data = p.parent, p.parent.parent
    elif low[-1] == 'load':
        load, data = p, p.parent
    elif (p / 'load').is_dir() and (p / 'nand').is_dir():
        load, data = p / 'load', p
    else:
        load = data = None
    if load is not None:
        nm = next((e for e in _EMUS if e.lower() == data.name.lower()), data.name.strip('.').title() or 'your emulator')
        return 'emulator', load / TID, nm, {}
    base = p.parent if low[-1] == TID.lower() else p
    for emu in _EMUS:                                  # moved by the emulator's own settings (qt-config.ini)
        q = _qt_dirs(emu)
        if q.get('load') and Path(q['load']).resolve() == base.resolve():
            return 'emulator', Path(q['load']) / TID, emu, {}
    if low[-1] == TID.lower() and len(low) > 3 and low[-2] == 'contents' and low[-3] == 'mods':
        root = p.parents[2]
    elif low[-1] == 'contents' and len(low) > 1 and low[-2] == 'mods':
        root = p.parents[1]
    elif (p / 'mods').is_dir() and (p / 'bis').is_dir():
        root = p
    else:
        return None
    return 'ryujinx', root / 'mods/contents' / TID.lower(), root.name or 'Ryujinx', {'ryujinx': str(root)}


def save(k, folder=None, nm=None):
    if k not in KINDS:
        raise ValueError('unknown place')
    if k == 'folder' and folder:                       # a folder chosen by hand: an emulator's own mod folder works fully (saves too)
        r = recognize(folder)
        if r:
            k2, d, nm2, extra = r
            if k2 == 'ryujinx':
                config.save_settings(install_kind='ryujinx', install_dir=None, install_name=None if nm2 == 'Ryujinx' else nm2, **extra)
                return {'saved': True, 'target': target(), 'recognized': nm2}
            k, folder, nm = k2, str(d), nm2
    if k == 'ryujinx':
        config.save_settings(install_kind='ryujinx', install_dir=None, install_name=None, ryujinx=None)
        return {'saved': True, 'target': target()}
    if not folder:
        raise ValueError('choose a folder')
    p = Path(folder).expanduser()
    if k == 'sdcard':
        if not p.exists():
            raise ValueError('that SD card / folder is not there')
        if p.name.lower() == TID.lower() and p.parent.name == 'contents':           # picked atmosphere/contents/<TID> itself: use the card's root
            p = p.parent.parent.parent
        elif p.name == 'atmosphere':
            p = p.parent
    elif k in ('emulator', 'folder'):
        if not p.exists() and not p.parent.exists():
            raise ValueError('that folder is not there')
    config.save_settings(install_kind=k, install_dir=str(p), install_name=nm or None, ryujinx=None)
    return {'saved': True, 'target': target(), **({'recognized': nm} if k == 'emulator' and nm else {})}
