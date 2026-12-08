"""Per-object contents and buried items, read from how the game itself stores them (DESIGN_V2 placement features):
  * what an object releases (eggs, crush jellies, fire tanks, spawners, group droppers ...) is a list of class paths inside the object's own serialised parameters
    ('AI' block): this module lists those slots and swaps the class of a slot;
  * a buried treasure = a dig-spot object (GExcavation S / M / L / Under / UnderS) at the spot and the treasure just above (or below) it; the dig-spot's
    ground-tag material and mound material are material paths in its 'ActorParameter' block (so the dig look can match the underground or be set separately)."""
import re, struct, math
from functools import lru_cache
from . import config, gameindex
from .placements import clone, _load, _gen_list_prop, _prop, LEGACY_MAPS

# dz of the treasure above (+) / below (-) the dig spot, measured over the original caves (median of every dig-spot + treasure pair)
DIG = {'S': ('GExcavationS', 13.0), 'M': ('GExcavationM', 30.6), 'L': ('GExcavationL', 56.4), 'Under': ('GExcavationUnder', -50.8), 'UnderS': ('GExcavationUnderS', -13.7),
       'Onyon': ('GExcavationOnyon', 25.25)}
# besides treasures the game buries these (all game maps of 1.1.1, owner within 45 cm of its dig spot; user 2026-10-21 "vanilla buried things ... the Onion"):
# class pattern -> (default dig size, median height of the thing's point over the dig spot's)
BURYABLE = [(r'/GOnyonCarry', 'Onyon', 25.25), (r'/GMadoriRuins', 'M', 3.0), (r'/GDownPortal', 'M', 9.0), (r'/GSurvivor', 'S', 15.0), (r'/GMizunuki', 'M', 1.0)]


def bury_info(cls, category=None):
    """(default size, dz or None = the size's own) when this kind of thing can be buried, else None"""
    for rx, size, dz in BURYABLE:
        if re.search(rx, cls or ''):
            return size, dz
    return ('M', None) if category == 'Treasure' else None
THEME_MOUND = {'Soil': 'MI_stg_Soil_Excavation_Soft_Soil01_{s}', 'Brick': 'MI_stg_Brick_Excavation_Soil01_{s}', 'Metal': 'MI_stg_Metal_Excavation_Soil01_{s}',
               'Blocks': 'MI_stg_Blocks_Excavation_Soft_Sand01_{s}', 'Garden': 'MI_stg_Garden_Excavation_Soil01_{s}', 'Aquarium': 'MI_stg_Aquarium_Excavation_Sand01_{s}',
               'Concrete': 'MI_stg_Soil_Excavation_Soft_Soil01_{s}', 'Sand': 'MI_stg_Area003_Excavation_Sand01_{s}'}
PATH_RX = re.compile(rb'/Game/[A-Za-z0-9_/\.\-]+')


# ---------------------------------------------------------------- blob access
def _static(item, blob, which='Static'):
    asp = _prop(item, 'ActorSerializeParameter').value
    b = next((q for q in asp.props if q.name == blob), None)
    if b is None:
        return None
    return next((s for s in b.value.props if s.name == which), None)


def blob_paths(item, blob, which='Static'):
    """[(offset, path)] of the length-prefixed '/Game/...' strings in a parameter block (Static = fixed part, Dynamic = per-instance part)"""
    st = _static(item, blob, which)
    if st is None or not st.value.items:
        return []
    raw = bytes(int(x) for x in st.value.items)
    out = []
    for m in PATH_RX.finditer(raw):
        a = m.start()
        if a >= 4 and struct.unpack('<i', raw[a - 4:a])[0] == len(m.group(0)) + 1 and raw[m.end():m.end() + 1] == b'\x00':
            out.append((a, m.group(0).decode()))
    return out


def set_blob_path(item, blob, index, new_path, which='Static'):
    st = _static(item, blob, which)
    raw = bytes(int(x) for x in st.value.items)
    paths = blob_paths(item, blob, which)
    a, old = paths[index]
    nb = new_path.encode() + b'\x00'
    new = raw[:a - 4] + struct.pack('<i', len(nb)) + nb + raw[a + len(old) + 1:]
    st.value.items = list(new)


def class_slots(item):
    """what the object releases: class paths (ending in _C) inside its AI block"""
    return [(i, p) for i, (a, p) in enumerate(blob_paths(item, 'AI')) if p.endswith('_C') and '.' in p]


# ---------------------------------------------------------------- finding templates that have what we need
_scan = {}


_lock = __import__('threading').Lock()
_INDEX = config.CACHE / 'placefx_index.json'


def _all_items():
    """{class path: [(file, index in its list)]} over every placement file of the caves and areas (cached on disk after the first 6 s scan)"""
    with _lock:
        if 'items' in _scan:
            return _scan['items']
        from p4kit.uasset import Package
        root = LEGACY_MAPS()
        files = [f for f in sorted(root.glob('Madori/Cave/*/*/ActorPlacementInfo/AP_*_P_*.uasset')) + sorted(root.glob('Main/Area/*/ActorPlacementInfo/AP_*_P_*.uasset')) if not f.name.startswith('APL_')]
        try:
            import json
            c = json.load(open(_INDEX))
            if c.get('n') == len(files):
                _scan['items'] = {cls: [(root / rel, k) for rel, k in lst] for cls, lst in c['items'].items()}
                _scan['pkgs'] = {}
                return _scan['items']
        except Exception:
            pass
        out = {}
        for f in files:
            try:
                pkg = Package.load(f).parse_exports()
                lst = _gen_list_prop(pkg).value.items
            except Exception:
                continue
            for k, it in enumerate(lst):
                out.setdefault(str(_prop(it, 'SoftRefActorClass').value.asset), []).append((f, k))
        _scan['items'] = out
        _scan['pkgs'] = {}
        try:
            import json
            config.CACHE.mkdir(parents=True, exist_ok=True)
            json.dump({'n': len(files), 'items': {cls: [[f.relative_to(root).as_posix(), k] for f, k in lst] for cls, lst in out.items()}}, open(_INDEX, 'w'))
        except Exception:
            pass
        return out


def _get_item(f, k):
    from p4kit.uasset import Package
    key = str(f)
    if key not in _scan['pkgs']:
        _scan['pkgs'][key] = Package.load(f).parse_exports()
    return _gen_list_prop(_scan['pkgs'][key]).value.items[k]


def template_with(cls, pred):
    """a clone of the first placement of this class anywhere in the game whose blobs satisfy pred(item), or None"""
    for f, k in _all_items().get(cls, []):
        it = _get_item(f, k)
        try:
            if pred(it):
                return clone(it)
        except Exception:
            continue
    return None


@lru_cache(maxsize=256)
def _slots_cached(cls):
    best = []
    for f, k in _all_items().get(cls, [])[:25]:
        s = class_slots(_get_item(f, k))
        if len(s) > len(best):
            best = s
    return tuple(best)


def slots_for_class(cls, want=None):
    """the contents slots of a class: the slot count of the instance with the most slots (a class with 0 slots has no contents)"""
    return [{'index': i, 'cls': p} for i, p in _slots_cached(cls)]


def slot_template(cls, n):
    """a placement of the class with at least n contents slots"""
    return template_with(cls, lambda it: len(class_slots(it)) >= n)


def apply_contents(item, contents):
    """contents = {index: class path} swaps the class of those slots"""
    for idx, path in (contents or {}).items():
        idx = int(idx)
        slots = class_slots(item)
        if idx >= len(slots):
            continue
        set_blob_path(item, 'AI', slots[idx][0], path)


@lru_cache(maxsize=1)
def contents_choices():
    """every class the game itself puts into a contents slot (honey, pellets, parts, survivors, eggs, enemies ...): [{cls, name}]"""
    seen = {}
    for cls, lst in _all_items().items():
        for f, k in lst[:25]:
            for i, p in class_slots(_get_item(f, k)):
                seen.setdefault(p, 0)
                seen[p] += 1
    return [{'cls': p, 'name': p.split('/')[-1].split('.')[0], 'uses': n} for p, n in sorted(seen.items(), key=lambda kv: -kv[1])]


# ---------------------------------------------------------------- buried treasures
@lru_cache(maxsize=1)
def _mi_index():
    from . import assetinspect as AI
    return {a.split('/')[-1]: a for a in AI.index() if a.split('/')[-1].startswith('MI_')}


def mi_path(name):
    a = _mi_index().get(name)
    if not a:
        raise KeyError('no material ' + name)
    obj = a.split('/')[-1]
    return '/Game/%s.%s' % (a, obj)


def mound_materials():
    return sorted(n for n in _mi_index() if 'Excavation' in n and n.startswith('MI_stg_'))


def tag_materials():
    return sorted(n for n in _mi_index() if n.startswith('MI_Tag_G_'))


def default_mound(theme, size):
    s = {'S': 'S', 'UnderS': 'S', 'M': 'M', 'Under': 'M', 'L': 'L'}.get(size, 'M')
    pat = THEME_MOUND.get(theme or 'Soil', THEME_MOUND['Soil'])
    for sz in (s, 'M', 'S', 'L'):
        n = pat.format(s=sz)
        if n in _mi_index():
            return n
    return mound_materials()[0]


TAGS = {'Soil': '/Game/Test/MasterMaterial/Collision/stg/Move_c/MI_Tag_G_Soil_c.MI_Tag_G_Soil_c', 'Sand': '/Game/Test/MasterMaterial/Collision/stg/Move_c/MI_Tag_G_Sand_c.MI_Tag_G_Sand_c'}


def make_excavation(size, mound=None, tag=None, theme=None):
    """a dig-spot placement entry (class of the size) with the chosen mound material (Dynamic block) and ground tag (Static block). Returns (class, entry, dz)"""
    cname, dz = DIG[size]
    cls = next(c['cls'] for c in gameindex.build_catalog() if c['name'] == cname)
    want = mound or default_mound(theme, size)
    it = template_with(cls, lambda x: any('Excavation' in p for a, p in blob_paths(x, 'ActorParameter', 'Dynamic'))) or template_with(cls, lambda x: True)
    if it is None:
        raise KeyError('no template for ' + cname)
    dyn = [i for i, (a, p) in enumerate(blob_paths(it, 'ActorParameter', 'Dynamic')) if 'Excavation' in p]
    if dyn:
        set_blob_path(it, 'ActorParameter', dyn[0], want if want.startswith('/Game/') else mi_path(want), 'Dynamic')   # a full path: a mound copy (ground_mound)
    if tag in TAGS:
        for i, (a, p) in enumerate(blob_paths(it, 'ActorParameter', 'Static')):
            if 'MI_Tag_' in p:
                set_blob_path(it, 'ActorParameter', i, TAGS[tag], 'Static')
    return cls, it, dz


# ---------------------------------------------------------------- deep dig spots with no patch on the ground (user 2026-10-21: "a ground type invisible
# ... for the hidden under ground setting"): a copy of GExcavationUnder / UnderS whose HeightMapDrawer (it draws the dirt patch) is hidden; digging
# itself runs on the HeightMap. GAME-untested.
HIDE_DIR = '/Game/Carrot4/Placeables/Gimmicks/Excavation'


def hidden_dig_class(size):
    base = DIG[size][0]
    return '%s/%sP4Hide.%sP4Hide_C' % (HIDE_DIR, base, base)


def export_hidden_digs(proj_or_entities, stage, work, log):
    """write the hidden-patch copies the project's buried things use (Under / UnderS with props.digHidden)"""
    from . import treasures as TR
    ents = proj_or_entities.get('entities', []) if isinstance(proj_or_entities, dict) else proj_or_entities
    sizes = sorted({(e.get('props') or {}).get('digSize') or 'M' for e in ents
                    if (e.get('props') or {}).get('buried') and ((e.get('props') or {}).get('digHidden') or (e.get('props') or {}).get('digLook') == 'none')})
    out = []
    for size in sizes:
        base = DIG[size][0]; new = base + 'P4Hide'
        src = config.LEGACY / 'Carrot4/Content' / (HIDE_DIR[len('/Game/'):] + '/' + base + '.uasset')
        dst = stage / 'Carrot4/Content' / HIDE_DIR[len('/Game/'):] / (new + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        drawer = 'Default__%s_C.HeightMap.HeightMapDrawer' % new
        TR.uasset_edit(src, dst, [{'op': 'rename_class', 'from': base, 'to': new},
                                  {'op': 'add_nested_prop', 'export': drawer, 'path': [], 'name': 'bVisible', 'type': 'bool', 'value': False},
                                  {'op': 'add_nested_prop', 'export': drawer, 'path': [], 'name': 'bHiddenInGame', 'type': 'bool', 'value': True}], work / ('hide_' + new))
        log('  deep dig spot %s without a patch on the ground (%s)' % (size, new))
        out.append(new)
    return out


# ---------------------------------------------------------------- how a dig mound looks (user 2026-10-21: "they aren't editor accurate"): the game draws it
# with the material in the dig spot's own parameters (Area001: the area's ground texture, so it blends in); the editor uses that texture's base colour map
def dig_texture(project, entity):
    """texture name of a dig spot's mound: a game dig spot's own material; one you bury: the material the map's own dig spots of that size use most"""
    from . import modeltex as MT, project as PRJ, placements as PL
    import collections
    proj = PRJ.load_json(project) if isinstance(project, str) else project
    pr = (entity or {}).get('props') or {}

    def tex_of(path):
        name = path.split('/')[-1].split('.')[0]
        t = MT.color_texture(name)
        if t:
            MT.export_textures([t])
            tn = t.split('/')[-1]
            return tn if MT.tex_path(tn).exists() else None
        return None
    if pr.get('_source'):
        s = PL.source_struct(pr['_source'], proj)
        mi = [q for a, q in blob_paths(s, 'ActorParameter', 'Dynamic') if 'Excavation' in q]
        return {'tex': tex_of(mi[0]) if mi else None}
    import re as _re
    ck = _re.search(r'/GExcavation(S|M|L|Onyon)\.', (entity or {}).get('cls') or '')
    size = pr.get('digSize') or (ck.group(1) if ck else 'M')     # a dig spot object: its own size
    if pr.get('digLook') == 'ground' and (entity or {}).get('pos'):          # like the ground under it: that paint's own texture
        r = ground_mound(proj, size, entity['pos'][0], entity['pos'][1])
        if r:
            t = r[2]['D'].split('.')[0]
            MT.export_textures([t])
            tn = t.split('/')[-1]
            return {'tex': tn if MT.tex_path(tn).exists() else None, 'ground': True}
    if pr.get('digLook') in LOOK_MI:
        return {'tex': tex_of(look_material(pr['digLook'], size))}
    want = 'Excavation' + ('Onyon' if size == 'Onyon' else size if size in ('S', 'M', 'L') else ('S' if size == 'UnderS' else 'M'))
    cnt = collections.Counter()
    for e in proj.get('entities', []):
        ep = e.get('props') or {}
        if 'GExcavation' in (e.get('cls') or '') and ep.get('_source'):
            try:
                s = PL.source_struct(ep['_source'], proj)
                for a, q in blob_paths(s, 'ActorParameter', 'Dynamic'):
                    if 'Excavation' in q:
                        cnt[(want in e['cls'], q)] += 1
            except Exception:
                continue
    best = max(cnt, key=lambda k: (k[0], cnt[k]), default=None)
    if best is None:                              # no dig spots of the map's own: the build's default mound (make_excavation -> default_mound), so the editor shows it too
        return {'tex': tex_of(default_mound((proj.get('cave') or {}).get('theme'), size))}
    return {'tex': tex_of(best[1])}


# ---------------------------------------------------------------- mound look you choose (user 2026-10-21: "dirt, sand or no texture")
LOOK_MI = {'dirt': {'S': 'MI_stg_Area001_Excavation_Soil01_S', 'M': 'MI_stg_Area001_Excavation_Soil01_M', 'L': 'MI_stg_Area001_Excavation_Soil01_M'},
           'sand': {'S': 'MI_stg_Area003_Excavation_Sand01_S', 'M': 'MI_stg_Area003_Excavation_Sand01_M', 'L': 'MI_stg_Area003_Excavation_Sand01_L'}}


# ---------------------------------------------------------------- mound like the ground under it (user 2026-10-29 screenshot: a plain brown mound on painted
# ground, "set the digmount texture the same texture as the texture it is laying on"). Nintendo's own mounds do this: MI_stg_Area001_Excavation_Soil01_M is the
# soft mound master of its size (MI_obj_Excavation_Soft_Opaque_00_SizeM: ModuleSize = the mound's width, its edge faded into the ground) with the area's ground
# texture (T_stg_Area001_Ground04A_mix_D / _N) in Diffuse_01 / Normal_01. Ours: the same soft mound of the size with the paint under the spot. GAME-untested.
GROUND_MOUND_BASE = {'S': 'MI_stg_Area001_Excavation_Soft_Soil06_S', 'M': 'MI_stg_Area001_Excavation_Soil01_M', 'L': 'MI_stg_Concrete_Excavation_Soft_Soil01_L'}
GROUND_MOUND_DIR = '/Game/Carrot4/Placeables/Gimmicks/Excavation/P4Ground'


def mound_size(size):
    return {'Onyon': 'M', 'Under': 'M', 'UnderS': 'S'}.get(size, size if size in ('S', 'M', 'L') else 'M')


def ground_paint_at(proj, x, y):
    """(paint number, its texture from groundblend.layer_slots or None) of the strongest paint at a world point; (None, None) off the ground"""
    from . import geometry as G, groundblend as GB
    t = proj['terrain']; n, cell, o = t['n'], t['cell'], t['origin']
    j = int(round((x - o[0]) / cell)); i = int(round((y - o[1]) / cell))
    if not (0 <= i < n and 0 <= j < n):
        return None, None
    k = int(G.load_weights(proj['name'], proj)[i, j].argmax())
    slots = GB.layer_slots([G.terrain_layer(q, proj) for q in G.layer_materials(proj)])
    return k, (slots[k] if k < len(slots) else None)


def ground_mound(proj, size, x, y):
    """the mound material of 'like the ground under it': (material path, copy spec or None, the paint's texture) - a Nintendo mound of the size that already has
    that texture, else a copy of the soft mound of the size with it; None when the paint there has no texture that can be used (a one-texture or own material)"""
    from . import groundblend as GB
    k, sl = ground_paint_at(proj, x, y)
    if not sl:
        return None
    s = mound_size(size); D = sl['D'].split('.')[0]
    for n in mound_materials():
        if n.endswith('_' + s) and 'Panmodoki' not in n and (GB.mi_params(n)['tex'].get('Diffuse_01') or '').split('.')[0] == D:
            return mi_path(n), None, sl
    path, copy = _mound_copy(proj, s, k, sl)
    return path, copy, sl


def _mound_copy(proj, s, k, sl):
    new = 'MI_P4DM_%s_%s_%d' % (re.sub(r'[^A-Za-z0-9]', '', proj.get('name') or 'map')[:24], s, k)
    pkg = '%s/%s' % (GROUND_MOUND_DIR, new)
    return pkg + '.' + new, {'name': new, 'pkg': pkg, 'base': GROUND_MOUND_BASE[s], 'D': sl['D'], 'N': sl.get('N')}


def mound_like_ground(proj, size, x, y, z, cache=None):
    """the mound copy for 'like the ground under it': the editor ground under it (ground_mound)"""
    return ground_mound(proj, size, x, y)


def export_ground_mounds(proj, stage, work, log):
    """write the mound copies the project's buried things with 'like the ground under it' use (the same names placements._expand_buried asks for)"""
    from . import treasures as TR, groundmat
    copies, cache = {}, {}
    for e in proj.get('entities', []):
        pr = e.get('props') or {}
        bi = bury_info(e.get('cls'), e.get('category'))
        if pr.get('buried') and pr.get('digLook') == 'ground' and bi:
            r = mound_like_ground(proj, pr.get('digSize') or bi[0], *e['pos'], cache=cache)
            if r and r[1]:
                copies[r[1]['name']] = r[1]
    _write_mound_copies(copies, stage, work)
    if copies:
        log('  dig mounds like the ground under them: %d mound material%s written (%s)' % (len(copies), '' if len(copies) == 1 else 's', ', '.join(sorted(copies))))
    return sorted(copies)


def _write_mound_copies(copies, stage, work):
    from . import treasures as TR, groundmat
    for c in copies.values():
        base_pkg = groundmat.package(c['base']).split('.')[0]
        src = config.LEGACY / 'Carrot4/Content' / (base_pkg[len('/Game/'):] + '.uasset')
        dst = stage / 'Carrot4/Content' / (c['pkg'][len('/Game/'):] + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        ops = [{'op': 'rename_package', 'from': base_pkg, 'to': c['pkg']}, {'op': 'rename_package', 'from': base_pkg.split('/')[-1], 'to': c['name']}]
        for pn, key in (('Diffuse_01', 'D'), ('Normal_01', 'N')):
            if c.get(key):
                ops.append({'op': 'set_tex_param', 'export': c['name'], 'name': pn, 'package': c[key].split('.')[0], 'object': c[key].split('.')[-1],
                            'class_package': '/Script/Engine', 'class': 'Texture2D'})
        TR.uasset_edit(src, dst, ops, work / ('dm_' + c['name']))


# ---------------------------------------------------------------- the paint map of the separate "bomb-holes" code mod (codemod/mods_src/bomb-holes.cpp, exefs/subsdk3,
# user 2026-10-29 "give the floor the texture that the floor has on that spot of the blast"): rom:/bombholes/<world>.txt in this map's mod - the
# ground's strongest paint on a 1 m grid and one soft mound material per paint (the medium soft dig mound with that paint's texture, the same copies
# as 'like the ground under it'). Only for own ground; the code mod reads it when a Bomb Rock goes off in that world.
def export_bombhole_paint(proj, stage, work, mod_folder, log):
    slot = (proj.get('slot') or {}).get('map')
    if not slot or not proj.get('terrain') or (proj.get('slot') or {}).get('edit'):
        return None
    from . import geometry as G, groundblend as GB, project as PRJ
    import numpy as np
    t = proj['terrain']; n, cell, o = t['n'], float(t['cell']), t['origin']
    W = G.load_weights(proj['name'], proj)
    try:
        holes = PRJ.load_u8(proj['name'], 'terrain/holes.u8', n)
    except Exception:
        holes = np.zeros((n, n), np.uint8)
    slots = GB.layer_slots([G.terrain_layer(q, proj) for q in G.layer_materials(proj)])
    copies, mats = {}, {}
    for k, sl in enumerate(slots[:8]):
        if sl:
            path, c = _mound_copy(proj, 'M', k, sl)
            mats[k] = path; copies[c['name']] = c
    _write_mound_copies(copies, stage, work)
    step = max(1, int(round(100.0 / cell)))
    ii = list(range(0, n, step)); jj = list(range(0, n, step))
    best = W.argmax(2); has = W.max(2) > 0
    lines = ['P4BOMBHOLES 1', 'grid %d %d %.1f %.1f %.1f' % (len(jj), len(ii), o[0], o[1], step * cell)]
    lines += ['mat %d %s' % (k, p) for k, p in sorted(mats.items())]
    for i in ii:
        lines.append('row ' + ''.join(str(int(best[i, j])) if has[i, j] and not holes[i, j] and int(best[i, j]) in mats else '.' for j in jj))
    world = slot.rstrip('/').split('/')[-1] + '_P'
    out = mod_folder / 'romfs' / 'bombholes' / (world + '.txt')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(lines) + '\n')
    log('  bomb holes (separate code mod): paint map %s (%d x %d m, %d paint material%s)' % (out.name, len(jj), len(ii), len(mats), '' if len(mats) == 1 else 's'))
    return {'file': str(out), 'materials': sorted(copies)}


def look_material(look, size):
    """material name for a chosen look ('dirt' / 'sand') and dig size, or None (automatic / no texture)"""
    m = LOOK_MI.get(look or '')
    return m.get({'Onyon': 'M', 'Under': 'M', 'UnderS': 'S'}.get(size, size)) if m else None


def map_dig_material(proj, size):
    """the material the map's own dig spots of that size use most (automatic look), or None"""
    from . import placements as PL
    import collections
    want = 'Excavation' + ('Onyon' if size == 'Onyon' else size if size in ('S', 'M', 'L') else ('S' if size == 'UnderS' else 'M'))
    cnt = collections.Counter()
    for e in (proj or {}).get('entities', []):
        ep = e.get('props') or {}
        if 'GExcavation' in (e.get('cls') or '') and ep.get('_source'):
            try:
                for a, q in blob_paths(PL.source_struct(ep['_source'], proj), 'ActorParameter', 'Dynamic'):
                    if 'Excavation' in q:
                        cnt[(want in e['cls'], q.split('/')[-1].split('.')[0])] += 1
            except Exception:
                continue
    best = max(cnt, key=lambda k: (k[0], cnt[k]), default=None)
    return best[1] if best else None
