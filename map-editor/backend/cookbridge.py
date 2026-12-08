"""Bridge to the Unreal Engine 4.26 project on the SSD: import FBX meshes, build a level, cook for Mac and collect the cooked
assets (they use the same package paths as the game: /Game/Carrot4/... = Carrot4/Content/Carrot4/...)."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
from . import config

PROJECT_DIR = config.UE_PROJECT.parent
PLATFORM = 'WindowsNoEditor' if config.WINDOWS else 'MacNoEditor'      # cook target of this computer (the game files are converted after; both are PC formats)
COOKED = PROJECT_DIR / ('Saved/Cooked/%s/Carrot4/Content' % PLATFORM)
UE_CMD = config.UE_CMD
SCRIPTS = config.EDITOR / 'cook/ue_scripts'
CUSTOM_ROOT = 'Carrot4/Maps/Custom'        # where new assets live inside Content/


def status():
    rosetta = True                                                       # Windows / Intel: no Rosetta needed
    if sys.platform == 'darwin':
        try:
            rosetta = subprocess.run(['/usr/bin/arch', '-x86_64', '/usr/bin/true'], capture_output=True).returncode == 0
        except Exception:
            rosetta = False
    return {'ue_root': bool(config.UE_ROOT and config.UE_ROOT.exists()), 'project': config.UE_PROJECT.exists(), 'cmd': bool(UE_CMD and UE_CMD.exists()),
            'rosetta': rosetta}


def _ue(args):
    """the command line for UE4Editor-Cmd: on a Mac through Rosetta (Unreal 4.26 is Intel-only), on Windows the Win64 binary itself"""
    head = ['/usr/bin/arch', '-x86_64'] if sys.platform == 'darwin' else []
    return head + [str(UE_CMD), str(config.UE_PROJECT)] + args


CLT = Path('/Library/Developer/CommandLineTools')


def _env():
    e = dict(os.environ)
    e.pop('PYTHONPATH', None)
    # 2026-10-27: with Xcode installed (for the lighting bake) Unreal tries to compile and archive Metal shaders natively and the cook fails
    # (9508 'Shader stripping failed ... no Xcode install' errors while the license / Metal toolchain were missing). Cooks keep the
    # command line tools they were made with: Unreal then logs 'No Xcode installed' and packs the shaders as before.
    if sys.platform == 'darwin' and CLT.exists() and 'DEVELOPER_DIR' not in e:
        e['DEVELOPER_DIR'] = str(CLT)
    return e


import threading
UE_LOCK = threading.RLock()           # one Unreal run at a time: two at once could not write Unreal's caches (AssetRegistryCache, Boot.ddc) and failed


def _run_ue(args, log, timeout=240, tag='ue'):
    with UE_LOCK:
        return _run_ue_locked(args, log, timeout, tag)


def _run_ue_locked(args, log, timeout=240, tag='ue'):
    if not config.has_ue() or not UE_CMD or not UE_CMD.exists():
        raise RuntimeError('this needs Unreal Engine 4.26 (optional, only for your OWN terrain, textures or new models). Install it or set "ue_root" in map-editor/settings.json. Editing game maps, enemies from mods, stats and Pikmin work without it.')
    if not config.ensure_ue_project():
        raise RuntimeError('could not make the Unreal project in %s (is the work folder writable?)' % config.UE_PROJECT.parent)
    cmd = _ue(args + ['-unattended', '-nullrhi', '-nosplash', '-NoSound'])
    log('  $ UE4Editor-Cmd ' + ' '.join(args)[:160])
    t0 = time.time()
    for attempt in range(3):                                            # the editor occasionally hangs at start-up (seen on macOS): kill it and try again
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout if attempt < 2 else 1800, env=_env())
            break
        except subprocess.TimeoutExpired:
            log('  Unreal did not finish within %d s (hung): retrying' % timeout)
    out = p.stdout + p.stderr
    config.CACHE.mkdir(exist_ok=True)
    (config.CACHE / ('%s.log' % tag)).write_text(out)
    errs = [l for l in out.splitlines() if ('Error:' in l or 'Fatal' in l or 'Traceback' in l) and 'MagicLeap' not in l and 'MLSDK' not in l]
    for l in errs[:8]:
        log('    ' + l[:220])
    log('  (%.0f s, exit %d)' % (time.time() - t0, p.returncode))
    if p.returncode != 0:
        raise RuntimeError('Unreal exited with %d (see cache/%s.log)' % (p.returncode, tag))
    return out


def run_script(script: str, manifest: dict, work: Path, log, tag, timeout=240):
    work.mkdir(parents=True, exist_ok=True)
    mp = work / (tag + '.manifest.json')
    mp.write_text(json.dumps(manifest, indent=1))
    rp = Path(str(mp) + '.result.json')
    if rp.exists():
        rp.unlink()
    _run_ue(['-run=PythonScript', '-Script=%s %s' % (SCRIPTS / script, mp)], log, timeout=timeout, tag=tag)
    if not rp.exists():
        raise RuntimeError('the Unreal script did not finish (no result file); see cache/%s.log' % tag)
    res = json.loads(rp.read_text())
    for e in res.get('errors', []):
        log('    UE script error: ' + e.splitlines()[0][:200])
    return res


XCODE_DEV = Path('/Applications/Xcode.app/Contents/Developer')


def can_bake():
    """light bake needs a real renderer: on a Mac Unreal's Metal renderer, which needs Xcode with its Metal compiler (installed by the user
    2026-10-28); on Windows Unreal's own D3D renderer and Lightmass (no extra install)"""
    return bool(UE_CMD and UE_CMD.exists()) and (config.WINDOWS or XCODE_DEV.exists())


def bake_lighting(map_package: str, level_file: Path, log, quality='Medium', tag='bake'):
    """Build the static lighting (Lightmass) of ONE map (/Game/... long name) and save it: writes <map>_BuiltData.uasset next to it.
    Only that map: a folder-wide bake (first test 2026-10-28) also resaved the emptied sublevels with their own BuiltData, and the game has
    Nintendo's files under those names.
    Proven recipe (probe 2026-10-28): a real renderer (no -nullrhi) with Xcode as developer folder, and -Messaging plus loopback UDP so
    the Lightmass process can talk to the editor (macOS blocks multicast for background programs; Lightmass's own Engine.ini in
    ~/Library/Preferences/Unreal Engine/UnrealLightmass/Mac uses 127.0.0.1 as well). Returns the BuiltData file of level_file."""
    if not can_bake():
        raise RuntimeError('the light bake needs Unreal Engine 4.26' + ('' if config.WINDOWS else ' and Xcode (with the Metal toolchain) in /Applications'))
    config.ensure_ue_project()
    udp = '[/Script/UdpMessaging.UdpMessagingSettings]'
    args = ['-run=ResavePackages', '-Map=' + map_package, '-MapsOnly', '-buildlighting', '-Quality=' + quality,
            '-AllowCommandletRendering', '-Save']
    cmd = _ue(args + ['-unattended', '-nosplash', '-NoSound', '-Messaging', '-ini:Engine:%s:UnicastEndpoint=127.0.0.1:0,%s:MulticastTimeToLive=0' % (udp, udp)])
    log('  $ UE4Editor-Cmd ' + ' '.join(args)[:160])
    built = level_file.with_name(level_file.stem + '_BuiltData.uasset')
    t0 = time.time()
    with UE_LOCK:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=7200, env=_env() if config.WINDOWS else dict(_env(), DEVELOPER_DIR=str(XCODE_DEV)))
    out = p.stdout + p.stderr
    config.CACHE.mkdir(exist_ok=True)
    (config.CACHE / ('%s.log' % tag)).write_text(out)
    for l in out.splitlines():
        if 'Lighting complete' in l or 'Lightmass on ' in l or 'Failed building lighting' in l or 'Failed to build lighting' in l:
            log('    ' + l.strip()[:200])
    log('  (%.0f s, exit %d)' % (time.time() - t0, p.returncode))
    if not built.exists() or built.stat().st_mtime < t0 or 'Failed building lighting' in out:
        raise RuntimeError('the light bake did not finish (see cache/%s.log)' % tag)
    return built


def clean_custom(mod: str):
    """Remove previous content/cooked output of this mod."""
    for base in (PROJECT_DIR / 'Content' / CUSTOM_ROOT / mod, COOKED / CUSTOM_ROOT / mod):
        shutil.rmtree(base, ignore_errors=True)


def cook(content_dirs, log, tag='cook', maps=()):
    args = ['-run=cook', '-TargetPlatform=' + PLATFORM, '-unversioned']
    for d in content_dirs:
        args.append('-CookDir=%s' % d)
    if maps:
        args.append('-Map=' + '+'.join(maps))
    return _run_ue(args, log, tag=tag)


def collect(game_rels, stage: Path, log):
    """Copy cooked files (relative to Content/, without extension) into the stage dir (same layout as the game)."""
    n = 0
    for rel in game_rels:
        base = COOKED / rel
        for ext in ('.uasset', '.uexp', '.umap', '.ubulk', '.uptnl'):     # .ubulk: big texture data (the baked lightmaps; without it the game hung on loading, 2026-10-28)
            src = base.with_name(base.name + ext)
            if src.exists():
                dst = stage / 'Carrot4/Content' / src.relative_to(COOKED)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                n += 1
    log('  collected %d cooked files' % n)
    return n
