"""Library of the game's terrain/object materials (MaterialInstanceConstant packages), found by scanning the decoded assets."""
import json, os, re
from . import config

_cache = None


def _scan():
    root = config.ASSETS_JSON / 'Carrot4/Content/Carrot4'
    out = []
    for sub in ('Terrain', 'Objects'):
        base = root / sub
        if not base.exists():
            continue
        for dp, dn, fn in os.walk(base):
            for f in fn:
                if f.startswith('MI_') and f.endswith('.uasset.json'):
                    rel = os.path.relpath(os.path.join(dp, f[:-len('.uasset.json')]), root.parent.parent)   # Carrot4/Content/Carrot4/...
                    pkgpath = '/Game/' + os.path.relpath(os.path.join(dp, f[:-len('.uasset.json')]), root.parent)  # /Game/Carrot4/...
                    name = f[:-len('.uasset.json')]
                    parts = os.path.relpath(dp, root).split(os.sep)
                    group = '/'.join(parts[:3])
                    out.append({'name': name, 'path': pkgpath + '.' + name, 'pkg': pkgpath, 'group': group, 'lod': bool(re.search(r'_LOD\\d$', name))})
    out.sort(key=lambda m: (m['group'], m['name']))
    return out


def library(force=False):
    global _cache
    if _cache is not None and not force:
        return _cache
    cp = config.CACHE / 'materials.json'
    if cp.exists() and not force:
        _cache = json.load(open(cp))
        return _cache
    _cache = _scan()
    config.CACHE.mkdir(exist_ok=True)
    json.dump(_cache, open(cp, 'w'))
    return _cache


def groups():
    g = {}
    for m in library():
        g[m['group']] = g.get(m['group'], 0) + 1
    return [{'group': k, 'count': v} for k, v in sorted(g.items())]


def search(q='', group='', limit=200, include_lod=False):
    q = q.lower()
    res = []
    for m in library():
        if m['lod'] and not include_lod:
            continue
        if group and m['group'] != group:
            continue
        if q and q not in m['name'].lower():
            continue
        res.append(m)
        if len(res) >= limit:
            break
    return res


KEYWORDS = {'Grass': ['grass', 'ground01', 'kusa'], 'Soil': ['soil', 'dirt', 'ground'], 'Stone': ['stone', 'rock', 'cliff'], 'Sand': ['sand'],
            'Wood': ['wood'], 'Metal': ['metal', 'iron'], 'Ice': ['ice', 'snow'], 'Moss': ['moss']}


# cave ground materials of the game (tiling floor/wall textures); keyword search alone picked plant cards (wind-animated grass blades)
PREFERRED = {'Grass': 'MI_stg_Soil_Cmn_MossGround01', 'Moss': 'MI_stg_Soil_Cmn_MossGround01', 'Soil': 'MI_stg_Soil_Cmn_SoilGroundTile01',
             'Stone': 'MI_stg_Garden_StoneGround01', 'Sand': 'MI_stg_Con_Cmn_GroundSandTile01', 'Wood': 'MI_stg_Brick_Cmn_GroundBaseTile01',
             'Metal': 'MI_stg_Metal_Cmn_GroundSteelTile01_Blend', 'Ice': 'MI_stg_Con_Cmn_GroundIceSandTile01'}


def suggest(kind):
    pref = PREFERRED.get(kind)
    if pref:
        r = search(pref, limit=5)
        for x in r:
            if x['path'].split('/')[-1].split('.')[0] == pref:
                return x
    for kw in KEYWORDS.get(kind, [kind.lower()]):
        r = search(kw, limit=1)
        if r:
            return r[0]
    r = search('', limit=1)
    return r[0] if r else None
