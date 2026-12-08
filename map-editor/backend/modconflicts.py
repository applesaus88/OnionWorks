"""Conflicts between a built mod and the other mods installed in Ryujinx (DESIGN_V2 T2): the same container file name (one overwrites the other), the same game asset
(chunk id) changed by two mods (only one version wins), and several code mods (they all use exefs/subsdk9, only one can be enabled)."""
import subprocess
from pathlib import Path
from . import config

RYUJINX = config.RYUJINX_MODS


def _chunks(utoc):
    r = subprocess.run([str(config.RETOC), 'list', str(utoc)], capture_output=True, text=True)
    out = set()
    for line in r.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] == 'ExportBundleData':
            out.add(parts[1])
    return out


def _mod_info(folder: Path):
    paks = {}
    for u in folder.rglob('Paks/*.utoc'):
        paks[u.stem] = u
    return {'paks': paks, 'code': (folder / 'exefs/subsdk9').exists()}


def check(mod_name, mod_folder=None):
    """mod_folder: the folder of the freshly built mod (default: the one installed in Ryujinx under mod_name)"""
    mine_dir = Path(mod_folder) if mod_folder else RYUJINX / mod_name
    if not mine_dir.exists():
        raise FileNotFoundError('mod not found: ' + str(mine_dir))
    mine = _mod_info(mine_dir)
    mine_chunks = {}
    for stem, u in mine['paks'].items():
        mine_chunks[stem] = _chunks(u)
    all_mine = set().union(*mine_chunks.values()) if mine_chunks else set()
    report = []
    for other in sorted(RYUJINX.iterdir()):
        if not other.is_dir() or other.name == mod_name or other.name.startswith(('_', '.')):
            continue
        info = _mod_info(other)
        issues = []
        same = sorted(set(mine['paks']) & set(info['paks']))
        if same:
            issues.append({'kind': 'same container file name', 'detail': ', '.join(same), 'severity': 'error',
                           'hint': 'both mods ship a file with this name: one overwrites the other. Change this mod\'s pak index (Build tab) or enable only one.'})
        shared = 0
        for stem, u in info['paks'].items():
            shared += len(all_mine & _chunks(u))
        if shared:
            issues.append({'kind': 'same game assets changed', 'detail': '%d assets' % shared, 'severity': 'warn',
                           'hint': 'both mods replace the same game assets: the one the game loads last wins (higher pak number), the other\'s changes to them are lost.'})
        if mine['code'] and info['code']:
            issues.append({'kind': 'two code mods', 'detail': 'both use exefs/subsdk9', 'severity': 'error', 'hint': 'only one code mod can be active: enable one of them in the emulator.'})
        if issues:
            report.append({'mod': other.name, 'issues': issues})
    return {'mod': mod_name, 'checkedAgainst': sum(1 for o in RYUJINX.iterdir() if o.is_dir() and o.name != mod_name), 'conflicts': report}
