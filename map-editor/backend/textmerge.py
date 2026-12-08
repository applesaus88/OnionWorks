"""Text tables (.locres) are whole files: the treasure-name pak, the enemy-name pak and the text pak of a mod (and of every map of a hack) each
carry a full copy of a table, and the game uses only the highest-numbered one - the names of the others vanish. This writes ONE last pak
with every table that more than one pak changes: the game's table + the changes of every pak, in pak order (later wins per entry)."""
import re, subprocess, shutil
from pathlib import Path
from .treasures import GAME_PAK, REPAK
from . import config
import sys
if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit import locres as LOC      # noqa: E402

_num = re.compile(r'_(\d+)_P\.pak$')


def _paks(paks_dir):
    return sorted((p for p in Path(paks_dir).glob('*.pak') if _num.search(p.name)), key=lambda p: int(_num.search(p.name).group(1)))


def _get(pak, rel):
    r = subprocess.run([str(REPAK), 'get', str(pak), rel], capture_output=True)
    return r.stdout if r.returncode == 0 and r.stdout else None


def _entries(L):
    return {(ns, k[0]): k for ns, keys in L.ns for k in keys}


def merge(paks_dir, work, log):
    paks = _paks(paks_dir)
    holders = {}
    for p in paks:
        lst = subprocess.run([str(REPAK), 'list', str(p)], capture_output=True, text=True).stdout
        for rel in (l.strip() for l in lst.splitlines()):
            if rel.endswith('.locres'):
                holders.setdefault(rel, []).append(p)
    shared = {rel: ps for rel, ps in holders.items() if len(ps) > 1}
    if not shared:
        return {}
    stage = Path(work) / 'textmerge'
    if stage.exists():
        shutil.rmtree(stage)
    for rel, ps in sorted(shared.items()):
        base = LOC.Locres(_get(GAME_PAK, rel))
        game = {key: e[2] for key, e in _entries(base).items()}
        cur = _entries(base)
        for p in ps:                                         # every pak's own changes, in pak order
            data = _get(p, rel)
            if not data:
                continue
            for (ns, k), e in _entries(LOC.Locres(data)).items():
                if game.get((ns, k)) == e[2]:
                    continue                                 # the game's own text: not a change of this pak
                if (ns, k) in cur:
                    cur[(ns, k)][1], cur[(ns, k)][2] = e[1], e[2]
                else:
                    grp = next((g for g in base.ns if g[0] == ns), None)
                    if grp is None:
                        grp = [ns, []]; base.ns.append(grp)
                    row = [k, e[1], e[2]]
                    grp[1].append(row); cur[(ns, k)] = row
        dst = stage / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(base.save())
    idx = int(_num.search(paks[-1].name).group(1)) + 1
    pak = Path(paks_dir) / ('Carrot4-Switch_%d_P.pak' % idx)
    subprocess.run([str(REPAK), 'pack', '--version', 'V11', str(stage), str(pak)], check=True, capture_output=True)
    names = sorted({rel.split('/')[3] for rel in shared})
    log('  text tables changed by more than one part (%s): merged into %s' % (', '.join(names), pak.name))
    return {'tables': names, 'pak': pak.name}
