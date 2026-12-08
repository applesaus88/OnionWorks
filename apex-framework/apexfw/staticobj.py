"""Static-part objects (the Phosbat bulb): a copy of a placeable Pikmin 4 class whose own parts are shrunk away, with Pikmin 3 model parts as new
static mesh components and a point light, plus the runtime code part.  The definition's 'bulb' section lists the parts (Pikmin 3 shape -> component).
usage: python3 -m apexfw.staticobj <id> [--install]"""
import json, shutil, sys, time
from pathlib import Path
import numpy as np
from .pipeline import FW, ED, WORK, _paths, load_definition, build_code_mod, pick_code_slot

# component names the runtime switches (BulbDef in apex_vm.hpp): part role -> component
ROLE_COMPONENT = {'glass': 'BulbGlass', 'filament': 'BulbFilament', 'stand': 'BulbStand', 'glow': 'BulbGlow', 'base': 'BulbBase', 'plug': 'BulbPlug',
                  'shell': 'BulbShell', 'post': 'BulbPost', 'stalk': 'BulbStalk'}
NO_PART = '-'                                     # components.dark = '-': nothing is hidden when the light goes on (Pikmin 3 LightBulb_S keeps its filament)


def part_mesh(geo, shape, lift):
    """one Pikmin 3 shape as a Mesh in Unreal axes: P3 (x, y up, z) -> Unreal (x, z, y), lifted so the glass ball sits on the floor; triangles turned to
    face along the Pikmin 3 vertex normals (the axis swap mirrors the winding)"""
    from backend import meshio as M
    s = next((x for x in geo['shapes'] if x['name'] == shape), None)
    if s is None:
        raise ValueError('no Pikmin 3 shape %s (%s)' % (shape, ', '.join(x['name'] for x in geo['shapes'])))
    P = np.array(s['floats']['_p0'], np.float64).reshape(-1, 4)[:, :3]
    N = np.array(s['floats']['_n0'], np.float64).reshape(-1, 4)[:, :3]
    V = np.stack([P[:, 0], P[:, 2], P[:, 1] + lift], 1)
    Nn = np.stack([N[:, 0], N[:, 2], N[:, 1]], 1)
    F = np.array(s['indices'], np.int64).reshape(-1, 3)
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    flip = (fn * Nn[F].sum(1)).sum(1) < 0
    F[flip] = F[flip][:, [0, 2, 1]]
    if '_u0' in s['floats']:                                     # the Pikmin 3 UVs (V flipped, as p3_to_fbx)
        U = np.array(s['floats']['_u0'], np.float64).reshape(-1, 4)[:, :2]
        uv = np.stack([U[:, 0], 1.0 - U[:, 1]], 1)
    else:
        uv = np.stack([V[:, 0] / 30.0 + 0.5, V[:, 2] / 30.0], 1)
    return M.Mesh(V.astype(np.float32), F.astype(np.int32), Nn.astype(np.float32), uv.astype(np.float32), name=shape)


def material_record(mid, role, pt):
    ops = [{'op': 'set_vector_param', 'name': 'BaseColor', 'r': pt['color'][0], 'g': pt['color'][1], 'b': pt['color'][2], 'a': 1.0}]
    if 'emissive' in pt:
        e = pt['emissive']; ops.append({'op': 'set_vector_param', 'name': 'EmissiveColor', 'r': e[0], 'g': e[1], 'b': e[2], 'a': 1.0})
    if 'opacity' in pt:
        ops.append({'op': 'set_scalar_param', 'name': 'Opacity', 'value': float(pt['opacity'])})
    if 'metallic' in pt:
        ops.append({'op': 'set_scalar_param', 'name': 'Metallic', 'value': float(pt['metallic'])})
    return {'id': mid, 'name': 'Bulb %s' % role, 'base': pt['base'], 'params': {}, 'extraOps': ops}


def textured_material(dst, geo, tex_dir, work, role, pt):
    """a part with a Pikmin 3 texture: a copy of a stage material instance (Diffuse_01 / Normal_01 / Mask_01) with that texture,
    first multiplied by the part's 'tint' when Pikmin 3 multiplies it by a colour (grey i4 textures x color_diff)"""
    from PIL import Image
    from .pipeline import p3_materials
    src = Path(tex_dir) / (pt['texture'] + '.png')
    if not src.exists():
        raise ValueError('no Pikmin 3 texture %s' % src)
    tdir = Path(work) / 'tex_bulb'; tdir.mkdir(parents=True, exist_ok=True)
    name = 'bulb' + role
    im = Image.open(src).convert('RGBA')
    if pt.get('tint'):
        a = np.asarray(im).astype(np.float32)
        a[..., :3] *= np.array(pt['tint'], np.float32)[None, None, :]
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), 'RGBA')
    im.save(tdir / (name + '.png'))
    from . import pipeline as _pl                                # the copy is the Pikmin 3 picture (tinted): recorded for the no-Pikmin-3-data release
    _pl.TEX_ALIAS[name] = {'dir': str(Path(tex_dir)), 'tex': pt['texture'], 'ops': [{'op': 'tint', 'rgb': list(pt['tint'])}] if pt.get('tint') else []}
    texs, mats, slot = p3_materials(dst, {'materials': [{'name': name, 'tex': [name]}]}, tdir, pt['base'])
    return texs, mats, slot[name][len('custom:'):]


def make_project(d, p3, log):
    _paths()
    eid = d['id']; name = 'apex_' + eid
    src = ED / 'projects/arena_empty'; dst = ED / 'projects' / name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    geo = json.load(open(p3['geo']))
    bl = d['bulb']; lift = float(bl.get('lift', 15.0))
    fbx_dir = Path(p3['work']) / 'fbx'; fbx_dir.mkdir(parents=True, exist_ok=True)
    from backend import meshio as M
    parts, mats, texs = [], [], []
    (dst / 'assets/tex').mkdir(parents=True, exist_ok=True)
    for role, pt in bl['parts'].items():
        comp = ROLE_COMPONENT.get(role, 'Bulb' + role.capitalize())
        pgeo = json.load(open(Path(p3['work']) / pt['geo'])) if pt.get('geo') else geo      # a piece cut out of the Pikmin 3 map (apexfw/p3mapcut.py)
        mesh = part_mesh(pgeo, pt['shape'], float(pt.get('lift', lift)))
        f = fbx_dir / ('%s.fbx' % comp)
        M.write_fbx_ascii(mesh, f, ['M0'])
        if pt.get('texture'):
            t2, m2, mid = textured_material(dst, geo, Path(p3['work']) / pt['texDir'] if pt.get('texDir') else p3['tex'], p3['work'], role, pt)
            texs += t2; mats += m2
        else:
            mid = 'bulb%s' % role
            mats.append(material_record(mid, role, pt))
        parts.append({'name': comp, 'mesh': comp, 'fbx': str(f), 'material': 'custom:' + mid, 'loc': [0, 0, 0], 'visible': role != 'glow'})
        log('  part %s: %s, %d triangles' % (comp, pt['shape'], len(mesh.faces)))
    lt = bl['light']
    la = bl.get('lightAt') or [0, lift, 0]                     # Pikmin 3 (x, y up, z) of the light source -> Unreal (x, z, y + lift)
    light_loc = [la[0], la[2], la[1] + lift]
    clone = {'id': eid, 'cls': d.get('assetName') or eid, 'base': d['host']['class'], 'placementBase': d['host'].get('placementTemplate'), 'hideBase': True, 'parts': parts,
             'meshTemplate': 'Mesh_Inside_00_BR00_GEN_VARIABLE', 'nodeTemplate': 'SCS_Node_16',
             'lightTemplate': 'EscapePoint1_GEN_VARIABLE', 'lightNodeTemplate': 'SCS_Node_26',
             'light': {'name': (bl.get('components') or {}).get('light', 'BulbLight'), 'loc': light_loc, 'radius': lt['radius'], 'intensity': lt['intensity'],
                       'units': lt.get('units'), 'color': lt['color'], 'visible': bool(lt.get('startOn', False))},
             'classEdits': [
                 {'op': 'remove_prop', 'export': 'Default__{cls}', 'prop': 'Tags', 'note': "no radar map icon: the gate's actor tag 'Terrain' puts it on the map"},
                 {'op': 'remove_prop', 'export': '{cls}.LaterTaskBox_GEN_VARIABLE', 'prop': 'ComponentTags', 'note': "no 'later task' (map to-do) trigger"},
             ] + [{'op': 'remove_prop', 'export': '{cls}.%s_GEN_VARIABLE' % pt['name'], 'prop': 'ComponentTags',
                   'note': "the copied gate wall mesh's tags (Width_1, PostureMesh): the gate code moves those components - log 22:11 every tagged part 77.8 cm under the bulb, the untagged light in place"}
                  for pt in parts] + list(d.get('classEdits') or [])}
    proj = json.load(open(dst / 'project.json'))
    proj['name'] = name
    proj['textures'] = texs; proj['materials'] = mats
    proj['enemies'] = []; proj['gates'] = []; proj['objectClones'] = []; proj['meshes'] = []
    proj['staticClones'] = [clone]
    proj['slot'] = {'kind': 'area', 'map': '', 'append': True}       # no map files: placed by the test-spawn mod (or the map editor)
    proj['entities'] = []
    json.dump(proj, open(dst / 'project.json', 'w'), indent=1)
    return name, proj


def build(enemy_id, options=None, log=print):
    _paths()
    options = dict(options or {})
    d = load_definition(enemy_id)
    if not d.get('bulb'):
        raise ValueError('%s has no bulb section' % enemy_id)
    t0 = time.time()
    log('Apex build (static-part object): %s' % d['name'])
    from . import p3source, sources
    p3 = p3source.extract(d['source']['archive'], WORK / ('%s_%s' % (enemy_id, d['source']['archive'].split('/')[-1])), log)      # one work folder per Pikmin 3 model (the cache of lightbulb_S is not lightbulb)
    sources.gate(d, log)                                    # every value has a checked source and the user approved the table (else nothing is built); after the extract: p3data / p3mat are checked against it
    pname, proj = make_project(d, p3, log)
    from backend import exporter
    mod = options.get('modName') or 'apex-' + enemy_id
    opts = {'install': False, 'release': False, 'modName': mod, 'version': options.get('version', '0.1'), 'pakIndex': options.get('pakIndex', d.get('pakIndex', 38)),
            'includeEntities': False}
    res = exporter.build(log, pname, opts)
    folder = Path(res['folder'])
    slot = pick_code_slot(mod, int((d.get('codeMod') or {}).get('slot', 3)), log)
    guests = sorted(q.name[:-len('.enemy.json')] for q in (FW / 'enemies').glob('*.enemy.json') if (json.loads(q.read_text()).get('codeMod') or {}).get('in') == enemy_id)
    if guests:
        log('[code] also runs %s (codeMod.in = %s: one runtime for the bulb and what switches it)' % (', '.join(guests), enemy_id))
    res['codeMod'] = build_code_mod([enemy_id] + guests, folder, log, slot=slot)
    (folder / 'credit.json').unlink(missing_ok=True)
    if options.get('install'):
        from backend import config
        dst = config.RYUJINX_MODS / mod
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(folder, dst, ignore=shutil.ignore_patterns('BUILD-INFO.json', '.DS_Store'))
        res['installed'] = str(dst)
        log('installed into Ryujinx: %s' % dst)
        from . import modstate
        res['ryujinx'] = modstate.report([mod], log)          # disabled in Ryujinx / a subsdk clash = nothing to test
    log('Apex build done in %.0f s' % (time.time() - t0))
    return res


if __name__ == '__main__':
    r = build(sys.argv[1], {'install': '--install' in sys.argv})
    print('RESULT', r.get('folder'))
