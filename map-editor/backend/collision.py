"""Give cooked collision meshes the collision settings of the game's own ground/wall/ceiling/air pieces (BodySetup DefaultInstance),
keeping our own cooked physics data. Source: the Soil cave module CMA_T02_CF_1x1_001 (COL_*_G / _W / _C / _Air)."""
import sys
from pathlib import Path
from . import config
from .placements import clone

if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit.uasset import Package   # noqa: E402

SRC = 'Carrot4/Content/Carrot4/Terrain/Cave/Type/Soil/Meshes/CMA_T02_CF_1x1_001/COL_CMA_T02_CF_1x1_001_%s.uasset'
KIND = {'ground': 'G', 'wall': 'W', 'ceiling': 'C', 'air': 'Air'}
CAMERA_SRC = 'Carrot4/Content/Carrot4/Terrain/Area/Area001/Grounds/stg_Area001_Camera_Air/COL_stg_Area001_Camera02_Air.uasset'   # S95: CP_Obstruct, query only, only CH_Camera blocks
DRONE_SRC = 'Carrot4/Content/Carrot4/Terrain/Cave/Type/Soil/Meshes/CMA_T02_RM_DroneCollisionSet01/COL_CMA_T02_Cave000_F00_Drone01_W.uasset'   # CP_DroneWall, GameTraceChannel7, query only
_cache = {}


def _bodysetup(pkg):
    for e in pkg.exports:
        if e['body'].raw is None and str(e['name']).startswith('BodySetup'):
            return e['body']
    raise KeyError('BodySetup')


def template(kind: str):
    if kind not in _cache:
        pkg = Package.load(config.LEGACY / (DRONE_SRC if kind == 'drone' else CAMERA_SRC if kind == 'camera' else SRC % KIND[kind])).parse_exports()
        _cache[kind] = [clone(p) for p in _bodysetup(pkg).props]
    return _cache[kind]


def apply(cooked_uasset: Path, kind: str, out: Path):
    """cooked_uasset: a cooked static mesh; writes the modified package to `out`."""
    pkg = Package.load(cooked_uasset).parse_exports()
    bs = _bodysetup(pkg)
    tpl = {p.name: p for p in template(kind)}
    new = []
    seen = set()
    for p in bs.props:
        if p.name in tpl:
            new.append(clone(tpl[p.name])); seen.add(p.name)
        else:
            new.append(p)
    for n, p in tpl.items():
        if n not in seen:
            new.append(clone(p))
    bs.props[:] = new
    out.parent.mkdir(parents=True, exist_ok=True)
    pkg.save(out)
    return [p.name for p in bs.props]
