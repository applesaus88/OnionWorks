"""New gate types (experimental): a copy of an existing gate class (GGateRock*) whose wall tiles are replaced by generated meshes (e.g. crystal slabs).
The copy keeps the original gate logic (Pikmin attack, Rock Pikmin hits, bombs, break effects); only the looks of the wall change.
proj['gates'] = [{id, name, base: '/Game/Carrot4/Placeables/WorkObjects/Gate/GateRock/GGateRock300uu.GGateRock300uu_C', material: game MI path, tiles: 3, width, height, thick, bump}]"""
import re, shutil
from pathlib import Path
import numpy as np
from . import config, treasures as TR, cookbridge as CB, meshio as M

CUSTOM_CLASS = {}


def class_name(g):
    return 'GGateP4' + re.sub(r'[^A-Za-z0-9]', '', g['id'])[:10]


def class_path(g):
    base_dir = g['base'].rsplit('/', 1)[0]
    n = class_name(g)
    return '%s/%s.%s_C' % (base_dir, n, n)


def slab(width, height, thick, bump, seed, nx=10, nz=3):
    """faceted crystal slab: x = width (centred), y = thickness (centred), z = up from 0; planar UVs"""
    rng = np.random.default_rng(seed)
    xs = np.linspace(-width / 2, width / 2, nx + 1); zs = np.linspace(0, height, nz + 1)
    V, UV, F = [], [], []
    def face(ysign):
        base = len(V)
        for j, z in enumerate(zs):
            for i, x in enumerate(xs):
                edge = i in (0, nx) or j in (0, nz)
                d = 0.0 if edge else rng.uniform(-bump, bump)
                V.append([x, ysign * (thick / 2 + d), z]); UV.append([(x + width / 2) / width, z / height])
        for j in range(nz):
            for i in range(nx):
                a = base + j * (nx + 1) + i; b = a + 1; c = a + nx + 1; d = c + 1
                F.extend([[a, b, d], [a, d, c]])
    face(-1); face(1)
    nf = (nx + 1) * (nz + 1)
    def idx(face_i, i, j): return face_i * nf + j * (nx + 1) + i
    for (i0, j0, i1, j1) in [(0, 0, nx, 0), (0, nz, nx, nz), (0, 0, 0, nz), (nx, 0, nx, nz)]:           # border strips (front <-> back) for the 4 sides
        steps = max(abs(i1 - i0), abs(j1 - j0))
        for s in range(steps):
            p = (i0 + (i1 - i0) * s // steps, j0 + (j1 - j0) * s // steps); q = (i0 + (i1 - i0) * (s + 1) // steps, j0 + (j1 - j0) * (s + 1) // steps)
            a, b, c, d = idx(0, *p), idx(0, *q), idx(1, *q), idx(1, *p)
            F.extend([[a, b, c], [a, c, d]])
    V = np.array(V, np.float32); F = np.array(F, np.int32); ctr = np.array([0, 0, height / 2], np.float32)
    tri = V[F]; cr = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]); out = tri.mean(1) - ctr
    flip = (cr * out).sum(1) < 0                          # verified by rendering the cooked tile next to the game's own tile: numpy cross of a front face points OUT of the object
    F[flip] = F[flip][:, [0, 2, 1]]
    m = M.Mesh(V, F, None, np.array(UV, np.float32), name='slab'); m.compute_normals()
    return m


def export(proj, stage: Path, work: Path, log):
    gates = proj.get('gates') or []
    if not gates:
        return {}
    log('  new gates (experimental clones): %d' % len(gates))
    mod = re.sub(r'[^A-Za-z0-9_]', '_', (proj.get('build', {}).get('modName') or proj['name'])) + '_gates'
    out = {}
    for g in gates:
        cls = class_name(g)
        tiles = int(g.get('tiles', 3))
        fbx_dir = work / 'fbx'; fbx_dir.mkdir(parents=True, exist_ok=True)
        dest = '/Game/Carrot4/Maps/Custom/%s' % mod
        specs = []
        for k in range(tiles):
            nm = '%s_Tile%d' % (cls, k + 1)
            f = fbx_dir / (nm + '.fbx')
            from . import geometry as GEO
            sl = slab(g.get('width', 278.0), g.get('height', 84.3), g.get('thick', 21.0), g.get('bump', 4.0), 100 + k)
            sm, _, col, uv2 = GEO.ground_vertex_data(sl, np.zeros(len(sl.faces), np.int32), [g['material']], proj)
            M.write_fbx_ascii(sm, f, ['P0'], colors=col, uv2=uv2)          # game materials that need vertex colours (S76)
            specs.append({'name': nm, 'fbx': str(f), 'dest': dest, 'materials': [g['material']], 'collision': 'none', 'nav': False, 'lods': 0})
        CB.clean_custom(mod)
        res = CB.run_script('import_meshes.py', {'meshes': specs, 'stub_meshes': []}, work, log, 'gate_import_' + cls)
        if len(res['imported']) != len(specs):
            raise RuntimeError('Unreal imported %d of %d gate tiles: %s' % (len(res['imported']), len(specs), '; '.join(e.splitlines()[0] for e in res['errors'][:2])))
        CB.cook([str(CB.PROJECT_DIR / 'Content' / dest[len('/Game/'):])], log, tag='cook_' + cls)
        CB.collect(['%s/%s' % (dest[len('/Game/'):], s['name']) for s in specs], stage, log)
        base_pkg = g['base'].split('.')[0]; base_name = base_pkg.split('/')[-1]
        src = config.LEGACY / 'Carrot4/Content' / (base_pkg[len('/Game/'):] + '.uasset')
        dst = stage / 'Carrot4/Content' / (base_pkg[len('/Game/'):].rsplit('/', 1)[0]) / (cls + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        ops = [{'op': 'rename_class', 'from': base_name, 'to': cls}]
        for k, s in enumerate(specs):                                   # AddWallMesh01[1..3] are the wall tiles (index 0 is empty in the original)
            ops.append({'op': 'set_array_import_ref', 'export': 'Default__%s_C' % cls, 'prop': 'AddWallMesh01', 'index': k + 1, 'package': '%s/%s' % (dest, s['name']), 'object': s['name'],
                        'class_package': '/Script/Engine', 'class': 'StaticMesh'})
        ops.append({'op': 'set_import_ref', 'export': '%s_C.Mesh_Inside_GEN_VARIABLE' % cls, 'prop': 'StaticMesh', 'package': '%s/%s' % (dest, specs[0]['name']), 'object': specs[0]['name'],
                    'class_package': '/Script/Engine', 'class': 'StaticMesh'})
        TR.uasset_edit(src, dst, ops, work / ('cls_' + cls))
        CUSTOM_CLASS[class_path(g)] = g['base']
        log('    gate %s (copy of %s), %d crystal tiles' % (cls, base_name, tiles))
        out[cls] = class_path(g)
    return out


def clone_class_name(o):
    return 'GObjP4' + re.sub(r'[^A-Za-z0-9]', '', o['id'])[:10]


def clone_class_path(o):
    return '%s/%s.%s_C' % (o['base'].rsplit('/', 1)[0], clone_class_name(o), clone_class_name(o))


def export_models(proj, stage: Path, work: Path, log):
    """proj['objectClones'] = [{id, name, base (class with a SkeletalMeshComponent + AnimClass, e.g. GPullNekko), model: {id, materials: {slot: 'custom:<id>'}}, classEdits: [...]}]
    The copy keeps the original object logic and animation; only its skeletal mesh (rigged on the original skeleton) and values change."""
    from . import enemies as EN
    out = {}
    for o in proj.get('objectClones') or []:
        base_pkg = o['base'].split('.')[0]; base_name = base_pkg.split('/')[-1]
        new = clone_class_name(o)
        src = config.LEGACY / 'Carrot4/Content' / (base_pkg[len('/Game/'):] + '.uasset')
        dst = stage / 'Carrot4/Content' / (base_pkg[len('/Game/'):].rsplit('/', 1)[0]) / (new + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        info = EN.base_model_info(o['base'])
        mdl = EN._build_model(o, new, info, proj, stage, work / ('model_' + new), log)
        ops = [{'op': 'rename_class', 'from': base_name, 'to': new},
               {'op': 'set_import_ref', 'export': '%s_C.%s' % (new, info['component']), 'prop': 'SkeletalMesh', 'package': mdl['package'], 'object': mdl['object'],
                'class_package': '/Script/Engine', 'class': 'SkeletalMesh'}]
        for xo in o.get('classEdits', []):
            ops.append(dict(xo, export=xo['export'].replace('{cls}', new + '_C')))
        TR.uasset_edit(src, dst, ops, work / ('cls_' + new))
        CUSTOM_CLASS[clone_class_path(o)] = o['base']
        log('    object %s (copy of %s) with own model %s' % (new, base_name, mdl['object']))
        out[new] = clone_class_path(o)
    return out


def static_class_path(o):
    return '%s/%s.%s_C' % (o['base'].rsplit('/', 1)[0], o['cls'], o['cls'])


def export_static(proj, stage: Path, work: Path, log):
    """proj['staticClones'] = [{id, cls (new class name), base (class path of a placeable with a 'Scene' component, e.g. the switch gate GTriggerDoorSwitch),
    hideBase: true -> the base's own parts (everything under its Scene component) shrunk to nothing,
    parts: [{name (component), fbx, material (game MI path or 'custom:<id>'), loc [x, y, z], visible}], light: {name, loc, radius, intensity, units, color [r, g, b, a], visible},
    meshTemplate / nodeTemplate (the base's CarrotStaticMeshComponent and its SCS node), lightTemplate / lightNodeTemplate (a plain SceneComponent and its node),
    classEdits: [...]}]
    The copy keeps the base logic (e.g. the gate's SwitchID and its button events); our parts are new components on the root."""
    from . import textures as TX
    out = {}
    for o in proj.get('staticClones') or []:
        mod = re.sub(r'[^A-Za-z0-9_]', '_', (proj.get('build', {}).get('modName') or proj['name'])) + '_static'
        cls = o['cls']
        dest = '/Game/Carrot4/Maps/Custom/%s' % mod
        specs = []
        for pt in o['parts']:
            if pt.get('mesh') in [s['name'] for s in specs]:
                continue
            nm = '%s_%s' % (cls, pt.get('mesh') or pt['name'])
            pt['_sm'] = nm
            mat = TX.resolve(proj, re.sub(r'[^A-Za-z0-9_]', '_', (proj.get('build', {}).get('modName') or proj['name'])), pt['material'])
            specs.append({'name': nm, 'fbx': pt['fbx'], 'dest': dest, 'materials': [mat], 'collision': 'none', 'nav': False, 'lods': 0,
                          'noAdjacency': True})            # p3content: no adjacency buffer (Pikmin 3 parts are rebuilt by the setup program)
        CB.clean_custom(mod)
        res = CB.run_script('import_meshes.py', {'meshes': specs, 'stub_meshes': []}, work, log, 'static_import_' + cls)
        if len(res['imported']) != len(specs):
            raise RuntimeError('Unreal imported %d of %d meshes of %s: %s' % (len(res['imported']), len(specs), cls, '; '.join(e.splitlines()[0] for e in res['errors'][:2])))
        CB.cook([str(CB.PROJECT_DIR / 'Content' / dest[len('/Game/'):])], log, tag='cook_' + cls)
        CB.collect(['%s/%s' % (dest[len('/Game/'):], s['name']) for s in specs], stage, log)
        base_pkg = o['base'].split('.')[0]; base_name = base_pkg.split('/')[-1]
        src = config.LEGACY / 'Carrot4/Content' / (base_pkg[len('/Game/'):] + '.uasset')
        dst = stage / 'Carrot4/Content' / (base_pkg[len('/Game/'):].rsplit('/', 1)[0]) / (cls + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        C = cls + '_C'
        scs = '%s.SimpleConstructionScript_0' % C
        ops = [{'op': 'rename_class', 'from': base_name, 'to': cls}]
        if o.get('hideBase', True):
            ops.append({'op': 'set_transform', 'export': '%s.Scene_GEN_VARIABLE' % C, 'scale': [0.001, 0.001, 0.001]})
        node_no = int(o.get('firstNode', 40))
        def add_node(template_node, comp):
            nonlocal node_no
            n = 'SCS_Node_%d' % node_no; node_no += 1
            ops.extend([{'op': 'clone', 'src': '%s.%s' % (scs, template_node), 'name': n},
                        {'op': 'clear_array', 'export': '%s.%s' % (scs, n), 'prop': 'ChildNodes'},
                        {'op': 'set_ref_to_class_of', 'export': '%s.%s' % (scs, n), 'prop': 'ComponentClass', 'like': '%s.%s_GEN_VARIABLE' % (C, comp)},
                        {'op': 'set_ref', 'export': '%s.%s' % (scs, n), 'prop': 'ComponentTemplate', 'target': '%s.%s_GEN_VARIABLE' % (C, comp)},
                        {'op': 'set_name', 'export': '%s.%s' % (scs, n), 'prop': 'InternalVariableName', 'value': comp},
                        {'op': 'set_guid', 'export': '%s.%s' % (scs, n), 'prop': 'VariableGuid'},
                        {'op': 'append_ref', 'export': scs, 'prop': 'AllNodes', 'target': '%s.%s' % (scs, n)},
                        {'op': 'append_ref', 'export': scs, 'prop': 'RootNodes', 'target': '%s.%s' % (scs, n)}])
        for pt in o['parts']:
            ex = '%s.%s_GEN_VARIABLE' % (C, pt['name'])
            ops.extend([{'op': 'clone', 'src': '%s.%s' % (C, o['meshTemplate']), 'name': pt['name'] + '_GEN_VARIABLE'},
                        {'op': 'set_import_ref', 'export': ex, 'prop': 'StaticMesh', 'package': '%s/%s' % (dest, pt['_sm'] if '_sm' in pt else '%s_%s' % (cls, pt['mesh'])),
                         'object': pt['_sm'] if '_sm' in pt else '%s_%s' % (cls, pt['mesh']), 'class_package': '/Script/Engine', 'class': 'StaticMesh'},
                        {'op': 'set_transform', 'export': ex, 'loc': list(pt.get('loc', [0, 0, 0])), 'rot': [0, 0, 0], 'scale': [1, 1, 1]}])
            if not pt.get('visible', True):
                ops.append({'op': 'add_nested_prop', 'export': ex, 'path': [], 'name': 'bVisible', 'type': 'bool', 'value': False})
            add_node(o['nodeTemplate'], pt['name'])
        lt = o.get('light')
        if lt:
            ex = '%s.%s_GEN_VARIABLE' % (C, lt['name'])
            ops.extend([{'op': 'clone', 'src': '%s.%s' % (C, o['lightTemplate']), 'name': lt['name'] + '_GEN_VARIABLE'},
                        {'op': 'set_class_import', 'export': ex, 'class_package': '/Script/Engine', 'class': 'PointLightComponent'},
                        {'op': 'remove_prop', 'export': ex, 'prop': 'ComponentTags'},
                        {'op': 'set_transform', 'export': ex, 'loc': list(lt.get('loc', [0, 0, 0]))},
                        {'op': 'add_nested_prop', 'export': ex, 'path': [], 'name': 'Intensity', 'type': 'float', 'value': float(lt['intensity'])},
                        {'op': 'add_nested_prop', 'export': ex, 'path': [], 'name': 'AttenuationRadius', 'type': 'float', 'value': float(lt['radius'])},
                        {'op': 'add_nested_prop', 'export': ex, 'path': [], 'name': 'LightColor', 'type': 'color', 'value': list(lt['color'])},
                        {'op': 'add_nested_prop', 'export': ex, 'path': [], 'name': 'CastShadows', 'type': 'bool', 'value': False},
                        {'op': 'add_nested_prop', 'export': ex, 'path': [], 'name': 'bVisible', 'type': 'bool', 'value': bool(lt.get('visible', False))},
                        {'op': 'add_byte_enum', 'export': ex, 'prop': 'Mobility', 'enum': 'EComponentMobility::Type', 'value': 'EComponentMobility::Movable'}])
            if lt.get('units'):
                ops.append({'op': 'add_nested_prop', 'export': ex, 'path': [], 'name': 'IntensityUnits', 'type': 'enum', 'enum': 'ELightUnits', 'value': lt['units']})
            add_node(o['lightNodeTemplate'], lt['name'])
        for xo in o.get('classEdits', []):
            ops.append(dict(xo, export=xo['export'].replace('{cls}', C)))
        TR.uasset_edit(src, dst, ops, work / ('cls_' + cls))
        CUSTOM_CLASS[static_class_path(o)] = o.get('placementBase') or o['base']        # placements start from a real placement of this class
        log('    object %s (copy of %s): %d part(s)%s' % (cls, base_name, len(o['parts']), ', light %s' % lt['name'] if lt else ''))
        out[cls] = static_class_path(o)
    return out
