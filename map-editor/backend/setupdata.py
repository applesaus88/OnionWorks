"""First-start setup (ROADMAP_V3 P2, user 2026-10-21 "make it shareable"): someone with the editor but without this SSD points it at THEIR OWN
game dump; the editor unpacks it into its work folder. Nothing of the game ships with the editor.

  1 the game's Paks folder (romfs of Pikmin 4 v1.1.1: Carrot4/Content/Paks with global.utoc + Carrot4-Switch.utoc/.ucas/.pak)
  2 a work folder with ~20 GB free (unpacked game 13 GB + decoded data 1.3 GB + pictures / models cache ~5 GB)
  3 unpack: retoc to-legacy (the .uasset tree) -> backend.assetjson (readable JSON), same as tools/extract_111.sh + export_assets_json.py
Paths are written to settings.json (config.SETTINGS_FILE); the backend restarts itself so every module sees them."""
import os, shutil, subprocess, sys, threading, time
from pathlib import Path
from . import config

NEED_GB = 20
# Carrot4-Switch.utoc of v1.1.1 (base game + update 1.1.1, as a romfs dump with the update applied): size in bytes
V111_UTOC_SIZE = 11461184
EXPECT_LEGACY_FILES = 143247          # files retoc writes for v1.1.1 (for the progress bar only)
EXPECT_ASSETS = 66742                 # .uasset + .umap of v1.1.1 (progress only)
JOB = {'running': False, 'step': '', 'done': 0, 'total': 0, 'log': [], 'error': None, 'finished': False}


def find_paks(folder):
    """the Paks folder inside what the user picked (romfs root, Carrot4, Content, Paks, or a folder above them); None if there is none"""
    p = Path(str(folder or '')).expanduser()
    if not p.is_dir():
        return None
    if (p / 'global.utoc').exists():
        return p
    for rel in ('Paks', 'Content/Paks', 'Carrot4/Content/Paks', 'romfs/Carrot4/Content/Paks', 'RomFS/Carrot4/Content/Paks'):
        if (p / rel / 'global.utoc').exists():
            return p / rel
    for d, subs, files in os.walk(p):                  # a few levels deeper (e.g. a Ryujinx "Extract RomFS" folder inside another folder)
        if 'global.utoc' in files:
            return Path(d)
        if len(Path(d).relative_to(p).parts) >= 4:
            subs[:] = []
    return None


def check_game(folder):
    """{ok, paks, version, problem, warn}: is this a usable Pikmin 4 v1.1.1 game dump?"""
    paks = find_paks(folder)
    if not paks:
        return {'ok': False, 'problem': 'No Pikmin 4 game files in this folder. Pick the folder you dumped the game to (it has Carrot4 / Content / Paks inside).'}
    utoc = paks / 'Carrot4-Switch.utoc'
    if not utoc.exists() or not (paks / 'Carrot4-Switch.ucas').exists():
        return {'ok': False, 'paks': str(paks), 'problem': 'The game files are not complete: Carrot4-Switch.utoc / .ucas are missing in ' + str(paks) + '.'}
    size = utoc.stat().st_size
    if size == V111_UTOC_SIZE:
        return {'ok': True, 'paks': str(paks), 'version': '1.1.1'}
    return {'ok': True, 'paks': str(paks), 'version': 'other', 'warn': 'This is not version 1.1.1 of the game (the editor and its mods are made for 1.1.1). '
            'Dump the game WITH update 1.1.1 installed. You can go on, but maps may not open or work correctly.'}


def check_work(folder):
    """{ok, free_gb, problem}: can the editor keep its files here?"""
    p = Path(str(folder or '')).expanduser()
    if not str(folder or '').strip():
        return {'ok': False, 'problem': 'Pick a folder.'}
    q = p
    while not q.exists() and q != q.parent:
        q = q.parent
    if not q.exists():
        return {'ok': False, 'problem': 'This folder does not exist.'}
    try:
        free = shutil.disk_usage(q).free / 1e9
    except OSError as e:
        return {'ok': False, 'problem': 'Cannot read this drive: %s' % e}
    have = _size_gb(p / 'game')                       # an earlier (partial) unpack already uses some of the space
    if free + have < NEED_GB:
        return {'ok': False, 'free_gb': round(free, 1), 'problem': 'Not enough space: %.1f GB free, the editor needs about %d GB. Pick another drive or free some space.' % (free, NEED_GB)}
    try:
        p.mkdir(parents=True, exist_ok=True)
        t = p / '.p4-write-test'
        t.write_text('ok'); t.unlink()
    except OSError:
        return {'ok': False, 'problem': 'The editor cannot write in this folder. Pick another one.'}
    return {'ok': True, 'free_gb': round(free, 1)}


def _size_gb(p):
    if not p.exists():
        return 0.0
    n = 0
    for d, _, files in os.walk(p):
        for f in files:
            try:
                n += os.path.getsize(os.path.join(d, f))
            except OSError:
                pass
    return n / 1e9


def _unpacked():
    return (config.LEGACY / 'Carrot4/Content/Carrot4/Maps').is_dir() and (config.LEGACY / '.p4-done').exists() if config.WORK else (config.LEGACY / 'Carrot4/Content').is_dir()


def _decoded():
    return (config.MAPS_ROOT.is_dir() and (config.ASSETS_JSON / '.p4-done').exists()) if config.WORK else config.MAPS_ROOT.is_dir()


def status():
    """what is set up; 'ready' = the editor can open game maps"""
    game = (config.GAME_PAKS / 'global.utoc').exists()
    steps = [
        {'id': 'game', 'name': 'Your Pikmin 4 game files', 'ok': game, 'path': str(config.GAME_PAKS)},
        {'id': 'work', 'name': 'The editor\'s own folder', 'ok': True, 'path': str(config.DATA)},     # always the editor's own folder (2026-12-03), nothing to choose
        {'id': 'unpack', 'name': 'Unpack the game', 'ok': _unpacked(), 'path': str(config.LEGACY)},
        {'id': 'decode', 'name': 'Read the game data', 'ok': _decoded(), 'path': str(config.ASSETS_JSON)},
    ]
    from . import extras
    return {'ready': steps[2]['ok'] and steps[3]['ok'], 'steps': steps, 'settings': str(config.SETTINGS_FILE), 'work': str(config.WORK or ''),
            'game_paks': str(config.GAME_PAKS), 'job': job(), 'exefs': extras.npdm_status(),
            'ue': {'ok': config.has_ue() and bool(config.UE_CMD and config.UE_CMD.exists()), 'path': str(config.UE_ROOT or '')},
            'install': _install_info(),
            'apex': apex_status()}


def _install_info():
    from . import install as INS
    return dict(INS.target(), choices=INS.choices(), chosen=bool(config.SETTINGS.get('install_kind')))


def save_install(kind, folder=None, name=None):
    """where builds are installed (user 2026-11-10: not only Ryujinx); the caller restarts the backend (the mod scans read the folder at start)"""
    from . import install as INS
    r = INS.save(kind, folder, name)
    r['restart'] = True
    return r


def check_exefs(folder):
    """optional (code extras on a real Switch): the folder with the game's main.npdm (Ryujinx: Extract Data > ExeFS)"""
    from . import extras
    if not folder:
        return {'ok': False, 'problem': 'no folder chosen'}
    p = Path(folder).expanduser()
    f = next((c for c in (p / 'main.npdm', p / 'exefs/main.npdm', p / 'ExeFS/main.npdm') if c.is_file()), None)
    if not f:
        return {'ok': False, 'problem': 'no main.npdm in this folder (in the emulator: right-click Pikmin 4 > Extract Data > ExeFS)'}
    try:
        extras.switch_npdm(f.read_bytes())
    except ValueError as e:
        return {'ok': False, 'problem': 'main.npdm not usable: %s' % e}
    return {'ok': True, 'exefs': str(f.parent)}


def check_ue(folder):
    """optional (own terrain / models): the Unreal Engine 4.26 folder (the one with Engine/ inside)"""
    if not folder:
        return {'ok': False, 'problem': 'no folder chosen'}
    p = Path(folder).expanduser()
    for root in (p, p / 'UE_4.26', p.parent):
        exe = root / ('Engine/Binaries/Win64/UE4Editor-Cmd.exe' if config.WINDOWS else 'Engine/Binaries/Mac/UE4Editor-Cmd')
        if exe.exists():
            return {'ok': True, 'ue_root': str(root)}
    return {'ok': False, 'problem': 'no Unreal Engine 4.26 here (choose the UE_4.26 folder, the one with Engine inside)'}


def save_ue(folder):
    c = check_ue(folder)
    if not c['ok']:
        raise ValueError(c['problem'])
    config.save_settings(ue_root=c['ue_root'])
    return {'saved': True, 'restart': True, 'ue_root': c['ue_root']}


def _apex_reset():
    from . import modenemies
    modenemies._scan = None


def apex_status():
    """the Apex creatures mod chosen (settings 'apex_mod'): its folder and the mods in it (their creatures join the object list)"""
    from . import modenemies
    p = config.SETTINGS.get('apex_mod') or ''
    names = [d.name for d in modenemies.apex_dirs()] if p else []
    return {'ok': bool(names), 'path': p, 'creatures': names}


def save_apex(folder):
    """optional (user 2026-11-11): the Apex creatures mod - one mod folder (romfs/ inside) or a folder of mods; '' clears it"""
    if not folder:
        config.save_settings(apex_mod=None)
        _apex_reset()
        return {'saved': True, 'path': ''}
    p = Path(folder).expanduser()
    if not p.is_dir():
        raise ValueError('no such folder: %s' % p)
    if not ((p / 'romfs').is_dir() or any((d / 'romfs').is_dir() for d in p.iterdir() if d.is_dir())):
        raise ValueError('no mod here (choose a mod folder, the one with romfs inside, or a folder of mods)')
    old = config.SETTINGS.get('apex_mod')
    config.save_settings(apex_mod=str(p))
    _apex_reset()
    st = apex_status()
    if not st['ok']:
        config.save_settings(apex_mod=old)
        _apex_reset()
        raise ValueError('no Apex creatures in this mod (it carries none of the creatures of apex-framework/enemies)')
    return dict(st, saved=True)


def save_exefs(folder):
    c = check_exefs(folder)
    if not c['ok']:
        raise ValueError(c['problem'])
    config.save_settings(game_exefs=c['exefs'])
    config.GAME_EXEFS = Path(c['exefs'])                # used at build time only: no restart needed
    return {'saved': True, 'exefs': c['exefs']}


def save_paths(game, work, force=False):
    """remember the game + work folders (settings.json); the caller restarts the backend"""
    g = check_game(game)
    if not g['ok']:
        raise ValueError(g['problem'])
    if g.get('warn') and not force:
        return {'saved': False, 'warn': g['warn']}
    w = check_work(config.DATA)                        # the editor's own folder (2026-12-03: not a choice any more); 'work' from an old screen is ignored
    if not w['ok']:
        raise ValueError(w['problem'].replace('Pick another drive or free some space.', 'Free some space, or move the whole OnionWorks folder to a drive with more space.'))
    config.save_settings(game_paks=g['paks'], work=None)
    return {'saved': True, 'restart': True, 'game': g, 'work': w}


def job():
    return {k: JOB[k] for k in ('running', 'step', 'done', 'total', 'error', 'finished')} | {'log': JOB['log'][-8:]}


def _log(msg):
    JOB['log'].append('%s  %s' % (time.strftime('%H:%M:%S'), msg))
    print('[setup] ' + msg, flush=True)


def _count(p, pattern=None):
    n = 0
    for _, _, files in os.walk(p):
        n += sum(1 for f in files if not pattern or f.endswith(pattern))
    return n


def _watch(proc, folder, pattern=None):
    """wait for a tool; the progress is the number of files it wrote so far"""
    while proc.poll() is None:
        JOB['done'] = _count(folder, pattern) if folder.exists() else 0
        time.sleep(2)
    JOB['done'] = _count(folder, pattern) if folder.exists() else 0
    return proc.returncode


def _run():
    try:
        if not (config.GAME_PAKS / 'global.utoc').exists():
            raise RuntimeError('the game files are not set (step 1)')
        if not _unpacked():
            JOB.update(step='unpack', done=0, total=EXPECT_LEGACY_FILES)
            _log('unpacking the game (about 13 GB, 10 - 30 minutes) ...')
            config.LEGACY.mkdir(parents=True, exist_ok=True)
            flt = ['-f', os.environ['P4_SETUP_FILTER']] if os.environ.get('P4_SETUP_FILTER') else []      # tests: only part of the game
            p = subprocess.Popen([str(config.RETOC), 'to-legacy', '--version', 'UE4_26', '--no-shaders'] + flt + [str(config.GAME_PAKS), str(config.LEGACY)],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            rc = _watch(p, config.LEGACY)
            tail = (p.stdout.read() or '').strip().splitlines()[-3:]
            if rc != 0 or not (config.LEGACY / 'Carrot4/Content').is_dir():
                raise RuntimeError('unpacking failed (retoc exit %s): %s' % (rc, ' / '.join(tail)))
            (config.LEGACY / '.p4-done').write_text(time.strftime('%Y-%m-%d %H:%M'))
            _log('unpacked: %d files' % JOB['done'])
        if not _decoded():
            JOB.update(step='decode', done=0, total=EXPECT_ASSETS)
            _log('reading the game data (about 1.3 GB of readable files, 10 - 40 minutes) ...')
            config.ASSETS_JSON.mkdir(parents=True, exist_ok=True)
            procs = str(max(1, min(6, (os.cpu_count() or 2) - 1)))
            p = subprocess.Popen([sys.executable, '-m', 'backend.assetjson', str(config.LEGACY), str(config.ASSETS_JSON), procs], cwd=str(config.EDITOR),
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            rc = _watch(p, config.ASSETS_JSON, '.json')
            tail = (p.stdout.read() or '').strip().splitlines()[-3:]
            if rc != 0 or not config.MAPS_ROOT.is_dir():
                raise RuntimeError('reading the game data failed (exit %s): %s' % (rc, ' / '.join(tail)))
            (config.ASSETS_JSON / '.p4-done').write_text(time.strftime('%Y-%m-%d %H:%M'))
            _log('game data read: %d files' % JOB['done'])
        # the map pictures (photos of every area / cave floor + radar maps) right away, not when the map list first asks (user 2026-12-10)
        try:
            from . import mappics
            if not mappics._DONE.exists():
                JOB.update(step='pictures', done=0, total=0)
                _log('getting the map pictures ...')
                n = mappics.export_all(progress=lambda d, t: JOB.update(done=d, total=t))
                _log('map pictures: %d' % n)
        except Exception as e:
            _log('map pictures skipped: %s' % e)
        JOB.update(step='done', finished=True)
        sweep_empty_caches()
        _log('setup finished')
    except Exception as e:
        JOB['error'] = str(e)
        _log('FAILED: %s' % e)
    finally:
        JOB['running'] = False


def sweep_empty_caches():
    """cache files the editor made while there was no game data yet ('[]' / '{}': an empty object list, empty height table ...) - they would
    hide the game's objects after setup (2026-12-02 beta check: a fresh package kept an empty catalog.json from before setup). Returns how many."""
    n = 0
    try:
        for f in config.CACHE.glob('*.json'):
            try:
                if f.stat().st_size <= 4 and f.read_text().strip() in ('[]', '{}', ''):
                    f.unlink(); n += 1
            except OSError:
                pass
    except OSError:
        pass
    return n


def start_unpack():
    if JOB['running']:
        return job()
    JOB.update(running=True, error=None, finished=False, log=[], step='start', done=0, total=0)
    threading.Thread(target=_run, daemon=True).start()
    return job()


def pick_folder(prompt='Choose a folder'):
    """the system's own folder picker (the backend runs on the user's computer); '' when cancelled"""
    import platform
    sysname = platform.system()
    if sysname == 'Darwin':
        p = subprocess.run(['osascript', '-e', 'POSIX path of (choose folder with prompt "%s")' % prompt.replace('"', "'")], capture_output=True, text=True)
        return p.stdout.strip().rstrip('/') if p.returncode == 0 else ''
    if sysname == 'Windows':
        ps = ('Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description = "%s"; '
              'if ($d.ShowDialog() -eq "OK") { $d.SelectedPath }' % prompt.replace('"', "'"))
        p = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True)
        return p.stdout.strip()
    for tool in (['zenity', '--file-selection', '--directory', '--title=' + prompt], ['kdialog', '--getexistingdirectory', '.']):
        if shutil.which(tool[0]):
            p = subprocess.run(tool, capture_output=True, text=True)
            return p.stdout.strip()
    return ''


RESTART_CODE = 75                     # app/main.js: backend exit code 75 = start me again (Windows restart after the setup)


def restart_soon():
    """re-start the backend in place (same process id + port) so every module reads the new settings"""
    def go():
        time.sleep(0.6)
        os.chdir(str(config.EDITOR))
        if os.name == 'nt':
            # Windows has no real exec (execv starts a NEW process and ends this one): the app (app/main.js) starts the backend again when it
            # ends with RESTART_CODE, so the app keeps a handle on it (stopped with the app, output still shown)
            os._exit(RESTART_CODE)
        os.execv(sys.executable, [sys.executable, '-m', 'backend.server'] + sys.argv[1:])     # started as python -m backend.server --port N
    threading.Thread(target=go, daemon=True).start()
    return {'restarting': True}
