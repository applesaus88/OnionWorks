"""Paint like Nintendo: palettes of the game's own ground materials per area (user 2026-12-06: "a procedural way to make the ground look more
interesting like nintendo ground, with colours and stuff").

palette(area) measures how Nintendo uses every ground material of the area (the converter's ground models, groundconvert._ground_pieces):
its surface on flat ground and on steep faces, and the colour / grain of the texture the game shows on our ground (groundmat.ground_texture).
From that the 8 roles of the editor's painter (ui/js/naturalpaint_math.js) are filled, in this order:
  0 soil     the material Nintendo lays on the most flat ground
  1 soil 2   the next most used flat material that looks different
  2 soil 3   a third, different one (small light patches)
  3 grass    the greenest one used (another soil tone where the area has none, e.g. the beach)
  4 damp     the darkest one used (hollows, foot of walls, near water)
  5 path     the lightest flat one with a fine grain (worn paths)
  6 pebbles  the one with the coarsest grain (scree at the foot of cliffs)
  7 cliff    the one Nintendo uses most on steep faces
Only materials the game draws on our ground are used (a Soft ground material; others go to their twin, groundmat.twin). Cached per area."""
import json, re
import numpy as np
from . import config

AREAS = [('Area001', 'Sun-Speckled Terrace (garden soil)'), ('Area002', 'Blossoming Arcadia (park)'), ('Area003', 'Serene Shores (beach sand)'),
         ('Area004', "Hero's Hideaway (snow)"), ('Area006', "Giant's Hearth (autumn)"), ('Area500', 'Rescue Command Post')]
ROLES = ['soil', 'soil 2', 'soil 3', 'grass', 'damp', 'path', 'pebbles', 'cliff']
TAGS = ['Soil', 'Soil', 'Soil', 'Grass', 'Mud', 'Soil', 'Stone', 'Stone']
VERSION = 2


def _stats(area):
    """{material name: dict(area, flat, steep)} of the area's ground models (m2)"""
    from . import groundconvert as GC
    from . import groundsculpt as GS
    _, pieces = GC._ground_pieces({'slot': {'map': 'Main/Area/' + area}})
    pieces = [g for g in pieces if GS.is_ground(g['mesh'])] or pieces     # Grounds folders only: no castle walls / hills as paint
    Vt, Vm = GC._visual_tris([g for g in pieces if not GC.MASK.search(g['mesh'])])
    out = {}
    if not len(Vt):
        return out
    nrm = np.cross(Vt[:, 1] - Vt[:, 0], Vt[:, 2] - Vt[:, 0])
    A = np.linalg.norm(nrm, axis=1) / 2
    up = np.abs(nrm[:, 2]) / np.maximum(2 * A, 1e-9)
    for m in sorted(set(Vm.tolist())):
        if not m or GC.NO_PAINT.search(m):
            continue
        k = Vm == m
        out[m] = {'area': float(A[k].sum()) / 1e4, 'flat': float(A[k & (up > 0.9)].sum()) / 1e4, 'steep': float(A[k & (up < 0.6)].sum()) / 1e4}
    return out


def _hex(c):
    return '#%02x%02x%02x' % tuple(int(max(0, min(255, v))) for v in c[:3])


def palette(area):
    """-> {'area', 'label', 'layers': [8 x {name, role, material, tag, color, gameMaterial}]}"""
    if area not in dict(AREAS):
        raise ValueError('no palette for ' + str(area))
    cp = config.CACHE / 'natural_palettes.json'
    cache = json.load(open(cp)) if cp.exists() else {}
    if cache.get('_v') != VERSION:
        cache = {'_v': VERSION}
    if area in cache:
        return cache[area]
    from . import groundmat as GMt, groundconvert as GC, modeltex as MT
    st = _stats(area)
    paths = GC._material_paths('Main/Area/' + area)
    cand = {}
    total = sum(v['area'] for v in st.values()) or 1.0
    for m, v in st.items():
        if v['area'] < 0.002 * total or m not in paths:
            continue
        tw, _ = GMt.twin(paths[m])                                         # what the game shows on our ground for it
        if not tw:
            continue
        tex = GMt.ground_texture(paths[m])
        if not tex:
            continue
        cand[m] = dict(v, tex=tex, twin=tw)
    MT.export_textures(sorted({c['tex'] for c in cand.values()}))
    for m in list(cand):
        lk = GMt._look(cand[m]['tex'])
        if lk is None:
            cand.pop(m); continue
        r, g, b, con = lk
        cand[m].update(rgb=[r, g, b], con=con, lum=0.3 * r + 0.59 * g + 0.11 * b, green=g - (r + b) / 2)
    if not cand:
        raise RuntimeError('no ground materials of %s could be measured' % area)
    used = []

    def dist(a, b):
        return sum((x - y) ** 2 for x, y in zip(cand[a]['rgb'], cand[b]['rgb'])) ** 0.5

    def pick(key, ok=lambda m: True, far=0.0):
        best = [m for m in sorted(cand, key=key) if ok(m) and m not in used and all(dist(m, u) >= far for u in used)]
        if not best:
            best = [m for m in sorted(cand, key=key) if ok(m) and m not in used] or [m for m in sorted(cand, key=key) if ok(m)] or sorted(cand, key=key)
        used.append(best[0])
        return best[0]

    roles = [None] * 8
    roles[0] = pick(lambda m: -cand[m]['flat'])
    roles[7] = pick(lambda m: -cand[m]['steep'], far=8)
    roles[3] = pick(lambda m: -cand[m]['green'], ok=lambda m: cand[m]['green'] > 6 and cand[m]['lum'] > 35, far=10)
    roles[4] = pick(lambda m: cand[m]['lum'], far=8)
    roles[5] = pick(lambda m: -(cand[m]['lum'] - 0.6 * cand[m]['con']), ok=lambda m: cand[m]['flat'] > 0.3 * cand[m]['area'], far=8)
    roles[6] = pick(lambda m: -cand[m]['con'], far=8)
    roles[1] = pick(lambda m: -cand[m]['flat'], far=12)
    roles[2] = pick(lambda m: -cand[m]['flat'], far=12)
    layers = []
    for i, m in enumerate(roles):
        c = cand[m]
        layers.append({'name': '%s: %s' % (ROLES[i], re.sub(r'^MI_(stg_)?', '', m))[:28], 'role': ROLES[i], 'material': TAGS[i].lower(), 'tag': TAGS[i],
                       'color': _hex(c['rgb']), 'gameMaterial': paths[m]})
    out = {'area': area, 'label': dict(AREAS)[area], 'layers': layers}
    cache[area] = out
    config.CACHE.mkdir(exist_ok=True)
    json.dump(cache, open(cp, 'w'))
    return out


def palettes():
    return [{'area': a, 'label': l} for a, l in AREAS]


# ------------------------------------------------------------------ the landing spot's look (ui/js/basepad.js)
CAMP_LOOKS = {'': 'CampGround00', '01': 'CampGround01', '02': 'CampGround02', '03': 'CampGround03', '04': 'CampGround04', 'Simple': 'CampGroundLight'}
CAMP_MI = {'Simple': 'MI_stg_CampGroundLight_CC01_LODAll'}     # the Light patch has its own material name (asset index)


def camp_looks():
    """{Base look suffix: '#rrggbb'} - the colour of the ground patch each GOnyonCamp look lays down (blueprints: GOnyonCampBase = CampGround00,
    GOnyonCamp01..04 = CampGround01..04, GOnyonCampSimple = CampGroundLight; measured 2026-12-06)"""
    from . import groundblend as GB, groundmat as GMt, modeltex as MT
    cp = config.CACHE / 'camp_looks.json'
    if cp.exists():
        return json.load(open(cp))
    out, texs = {}, {}
    for suf, cg in CAMP_LOOKS.items():
        if suf in CAMP_MI:          # 2026-12-07: the Light patch measures #1a191a (a dark light decal, not dirt) - never an automatic pick
            continue
        p = GB.mi_params(CAMP_MI.get(suf, 'MI_stg_%s_BR01' % cg)) or {}
        tx = p.get('tex') or {}
        t = tx.get('Diffuse_01') or next((v for k, v in tx.items() if 'iffuse' in k), None)
        if t:
            texs[suf] = t.split('.')[0]
    MT.export_textures(sorted(texs.values()))
    for suf, t in texs.items():
        lk = GMt._look(t)
        if lk is not None:
            out[suf] = _hex(lk)
    config.CACHE.mkdir(exist_ok=True)
    json.dump(out, open(cp, 'w'))
    return out


def material_colors(mats):
    """{material path: '#rrggbb'} of the texture the game shows on our ground for each (groundmat.ground_texture)"""
    from . import groundmat as GMt, modeltex as MT
    texs = {m: GMt.ground_texture(m) for m in mats if m}
    MT.export_textures(sorted({t for t in texs.values() if t}))
    out = {}
    for m, t in texs.items():
        lk = GMt._look(t) if t else None
        if lk is not None:
            out[m] = _hex(lk)
    return out
