"""Collision of game models placed as scenery props (S78, user 2026-10-23: 'some rocks or coral dont have collision when placed').
Survey of the game's 5503 static meshes: only 42 have a collision model named exactly COL_<name> (all the build used to look for), 759 have
COL_<name>_G / _W (ground / wall pieces, missed), ~750 carry their own collision, and 3948 have none at all - the game's levels give rocks, coral,
shells, driftwood ... their solidity with separate level collision. So 'automatic' collision of a prop is:
  1. the game's own collision models of that mesh (COL_<name>, COL_<name>_G, COL_<name>_W), placed with it;
  2. else, for a solid model (any material that is not a plant / effect / shadow / water one), its own shape as collision (the build merges
     those shapes into one ground + one wall collision mesh with the game's terrain settings);
  3. else (plants, grass, flowers, shadow cards) nothing - Pikmin walk through them like in the game."""
import json, re
from . import config

NOT_SOLID = re.compile(r'Plants|eft_|Shadow|Translucent|Background|Water|Sky|Decal|Cloud|Light')
_solid = None


def col_models(pkg):
    """the game's collision models of a static mesh: [(package, 'ground'|'wall'|None)]"""
    d, nm = pkg.rsplit('/', 1)
    base = d + '/' + nm.replace('SM_', 'COL_', 1)
    out = []
    for sfx, kind in (('', None), ('_G', 'ground'), ('_W', 'wall')):
        if (config.LEGACY / 'Carrot4/Content' / (base[len('/Game/'):] + sfx + '.uasset')).exists():
            out.append((base + sfx, kind))
    return out


def _asset(pkg):
    try:
        return json.load(open(config.ASSETS_JSON / 'Carrot4/Content' / (pkg[len('/Game/'):] + '.uasset.json')))
    except Exception:
        return None


def own_collision(pkg):
    """True when the mesh asset itself collides (its BodySetup is not NoCollision)"""
    d = _asset(pkg)
    for e in (d or {}).get('exports', []):
        if (e.get('class') or '').endswith('BodySetup'):
            di = (e.get('properties') or {}).get('DefaultInstance') or {}
            return not ('NoCollision' in di.get('CollisionEnabled', '') or di.get('CollisionProfileName') == 'NoCollision')
    return False


def is_solid(pkg):
    """a model you cannot walk through: any of its materials is not a plant / effect / shadow / water material (cached per mesh)"""
    global _solid
    if _solid is None:
        cp = config.CACHE / 'prop_solid.json'
        _solid = json.load(open(cp)) if cp.exists() else {}
    if pkg in _solid:
        return _solid[pkg]
    from . import groundmat
    ms = []
    for e in (_asset(pkg) or {}).get('exports', []):
        for sm in (e.get('properties') or {}).get('StaticMaterials') or []:
            o = ((sm.get('MaterialInterface') or {}).get('object') or '').split('.')[-1]
            if o and not re.search(r'_LOD\d', o):
                ms.append(groundmat.master(o) or '')
    r = bool(ms) and not all(NOT_SOLID.search(m) for m in ms)
    _solid[pkg] = r
    config.CACHE.mkdir(exist_ok=True)
    json.dump(_solid, open(config.CACHE / 'prop_solid.json', 'w'))
    return r


def plan(pkg, setting='game'):
    """what the build gives a placed game model: {'how': 'game' (its COL models: 'cols'), 'own' (the mesh collides itself), 'shape'
    (its own shape as collision), 'none'}; setting = the prop's 'collision' property: 'game' (automatic, default), 'shape', 'none'"""
    if setting == 'none':
        return {'how': 'none'}
    if setting == 'shape':
        return {'how': 'shape'}
    cols = col_models(pkg)
    if cols:
        return {'how': 'game', 'cols': cols}
    if own_collision(pkg):
        return {'how': 'own'}
    return {'how': 'shape'} if is_solid(pkg) else {'how': 'none'}


def solid_shapes(project, proj):
    """[(entity, baked Mesh)] of everything placed that is solid in the game: game models with collision (their own shape stands in for
    COL_ models) and your own imported models with collision (S80: for the editor's own checks)"""
    from . import geometry as G
    out = []
    for e in proj.get('entities', []):
        pr = e.get('props') or {}
        try:
            if e.get('kind') == 'prop' and e.get('meshPkg') and plan(e['meshPkg'], pr.get('collision', 'game'))['how'] != 'none':
                out.append((e, G.bake_entity_mesh(G._game_mesh(e['meshPkg']), e)))
            elif e.get('kind') == 'mesh' and e.get('meshId') and pr.get('collision', 'complex') != 'none':
                out.append((e, G.bake_entity_mesh(G.load_asset_mesh(project, e['meshId']), e)))
        except Exception:
            continue
    return out


def blocked_cells(project, proj, h, cell, origin, step=35.0, clear=60.0):
    """(bool mask, {(i, j): entity}) of the ground grid cells where a solid model stands more than a Pikmin step above the ground AND reaches
    down to within `clear` cm of it (2026-10-27: a pergola's roof 6 m up blocked the whole floor under it; Pikmin walk under beams and table tops).
    A model with no underside over (or next to) a cell is solid down to the ground there: most game rocks are a shell with no faces underneath
    (2026-10-30: a 7.7 m beach rock blocked 11 cells, the walk / edge / obstacle checks let Pikmin through it); beams and table tops have one"""
    import numpy as np
    n = h.shape[0]
    top = np.full((n, n), -1e9)
    low = np.full((n, n), 1e9)
    under = np.zeros((n, n), bool)                                       # an underside (a face looking down) over the cell
    who = {}
    for e, m in solid_shapes(project, proj):
        t = m.verts[m.faces]
        cz = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])[:, 2]
        up = np.sign(cz[np.argmax(t[:, :, 2].mean(1))]) or 1.0           # the model's highest face looks up: the winding of 'up'
        for tri, czz in zip(t, cz):
            x0, y0 = tri[:, 0].min(), tri[:, 1].min(); x1, y1 = tri[:, 0].max(), tri[:, 1].max()
            j0, j1 = max(0, int(np.ceil((x0 - origin[0]) / cell))), min(n - 1, int(np.floor((x1 - origin[0]) / cell)))
            i0, i1 = max(0, int(np.ceil((y0 - origin[1]) / cell))), min(n - 1, int(np.floor((y1 - origin[1]) / cell)))
            if j1 < j0 or i1 < i0:
                continue
            jj, ii = np.meshgrid(np.arange(j0, j1 + 1), np.arange(i0, i1 + 1))
            px, py = origin[0] + jj * cell, origin[1] + ii * cell
            (ax, ay, az), (bx, by, bz), (cx, cy, cz) = tri
            d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if abs(d) < 1e-9:
                continue
            l1 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / d
            l2 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / d
            l3 = 1 - l1 - l2
            inside = (l1 >= 0) & (l2 >= 0) & (l3 >= 0)
            if not inside.any():
                continue
            z = l1 * az + l2 * bz + l3 * cz
            if czz * up < 0:
                under[ii[inside], jj[inside]] = True
            for i, j, zz in zip(ii[inside], jj[inside], z[inside]):
                if zz < low[i, j]:
                    low[i, j] = zz
                if zz > top[i, j]:
                    top[i, j] = zz
                    if zz - h[i, j] > step:
                        who[(int(i), int(j))] = e
    near = under.copy()                                                  # an underside one cell away counts (a slat's edge between two grid points)
    near[1:] |= under[:-1]; near[:-1] |= under[1:]; near[:, 1:] |= under[:, :-1]; near[:, :-1] |= under[:, 1:]
    mask = (top - h > step) & ((low - h < clear) | ~near)
    return mask, {k: v for k, v in who.items() if mask[k]}
