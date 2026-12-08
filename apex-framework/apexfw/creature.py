"""Own-skeleton creature build: P3 geometry + skeleton + animation atlas -> Blender -> FBX -> Unreal import -> cook -> staged assets.
Called from map-editor/backend/enemies.py when an enemy has an `apex` section."""
import json, re, shutil, subprocess, sys
from pathlib import Path

FW = Path(__file__).resolve().parent.parent
BLENDER = Path('/Applications/Blender.app/Contents/MacOS/Blender')
P3_TO_FBX = FW / 'tools/p3import/p3_to_fbx.py'
PACK_DIR = '/Game/Carrot4/Characters/Teki/Apex'


def asset_dir(name):
    return '%s/%s' % (PACK_DIR, name)


def prebuilt_materials(pb, stage: Path, work: Path, log):
    """a prebuilt model whose own materials the game cannot use (plain Unreal materials: the Carrot mesh component's per-slot material data stays
    empty and its registration reads null - self-test 2026-11-21 main 0x2e49280): one copy of a game material instance per slot (definition
    prebuilt.materials: base, textures {param: texture path}, vectors {param: [r, g, b, a]}, scalars {param: v}), written into the stage.
    Returns the package refs in slot order (the class sets them as the mesh's OverrideMaterials)."""
    from backend import config, treasures
    out = []
    for i, m in enumerate(pb.get('materials') or []):
        base_pkg = m['base'].split('.')[0]; base_name = base_pkg.split('/')[-1]
        new_pkg = '%s/%s' % (pb['materialDir'], m['name']); new_name = m['name']
        ops = [{'op': 'rename_package', 'from': base_pkg, 'to': new_pkg}, {'op': 'rename_package', 'from': base_name, 'to': new_name}]
        for pn, tex in (m.get('textures') or {}).items():
            tp = tex.split('.')[0]
            ops.append({'op': 'set_tex_param', 'export': new_name, 'name': pn, 'package': tp, 'object': tp.split('/')[-1], 'class_package': '/Script/Engine', 'class': 'Texture2D'})
        for pn, c in (m.get('vectors') or {}).items():
            ops.append({'op': 'set_vector_param', 'export': new_name, 'name': pn, 'r': c[0], 'g': c[1], 'b': c[2], 'a': c[3]})
        for pn, v in (m.get('scalars') or {}).items():
            ops.append({'op': 'set_scalar_param', 'export': new_name, 'name': pn, 'value': v})
        src = config.LEGACY / 'Carrot4/Content' / (base_pkg[len('/Game/'):] + '.uasset')
        dst = stage / 'Carrot4/Content' / (new_pkg[len('/Game/'):] + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        treasures.uasset_edit(src, dst, ops, work / ('pbmat_%d' % i))
        out.append({'package': new_pkg, 'object': new_name})
        log('    apex: slot %d material %s (copy of %s)' % (i, new_name, base_name))
    return out


def build(e, new_cls, proj, stage: Path, work: Path, log, material_map: dict):
    """e['apex'] = {'work': dir with geo.json/pose.json (p3source.extract), 'name': asset base name}. Returns package refs for the class edits."""
    ap = e['apex']
    if ap.get('prebuilt'):                                    # a prebuilt model (cooked packages of its own): nothing to export, import or cook
        pb = ap['prebuilt']; at = pb['atlas']; idle = ap.get('idle') or pb['order'][0]
        log('    apex: prebuilt model %s, %d clips (shipped in %s)' % (pb['mesh']['object'], len(pb['order']), pb.get('container', 'its own container')))
        overrides = prebuilt_materials(pb, stage, work, log)
        return {'overrides': overrides,'mesh': pb['mesh'], 'atlas': pb['clipRefs'][idle], 'clips': at['clips'], 'frames': at['frames'], 'fps': at['fps'], 'name': ap.get('name'),
                'bounds': None, 'carcass': None, 'shard': None, 'icon': pb.get('icon'), 'dest': pb['mesh']['package'].rsplit('/', 1)[0],
                'clipRefs': pb['clipRefs'], 'prebuilt': True}
    from backend import cookbridge as CB
    name = re.sub(r'[^A-Za-z0-9]', '', ap.get('name') or e['id'])[:20].capitalize()
    w = Path(ap['work'])
    fbx = work / 'fbx'
    if fbx.exists():
        shutil.rmtree(fbx)
    fbx.mkdir(parents=True)
    log('    apex: Blender -> FBX (mesh, skeleton, %s animation atlas)' % ('?'))
    r = subprocess.run([str(BLENDER), '-b', '-P', str(P3_TO_FBX), '--', str(w / 'geo.json'), str(w / 'pose.json'), str(fbx), name, '1.0', '-'], capture_output=True, text=True)
    if r.returncode or not (fbx / (name + '_mesh.fbx')).exists() or not (fbx / (name + '_atlas.fbx')).exists():
        raise RuntimeError('Blender export failed: ' + (r.stdout + r.stderr)[-600:])
    atlas = json.loads((fbx / (name + '_atlas.json')).read_text())
    (w / 'atlas.json').write_text(json.dumps(atlas, indent=1))          # clip table for the AI compiler
    if (fbx / (name + '_track.json')).exists():                         # tracked bone paths (e.g. the manubrium tip) for the AI compiler
        (w / 'track.json').write_text((fbx / (name + '_track.json')).read_text())
    dest = asset_dir(name)
    # a fresh import (stale material slots survive a re-import)
    for stale in (CB.PROJECT_DIR / 'Content' / dest[len('/Game/'):], CB.COOKED / dest[len('/Game/'):]):
        shutil.rmtree(stale, ignore_errors=True)
    default = next(iter(material_map.values()), None)
    man = {'dest': dest, 'name': name, 'mesh_fbx': str(fbx / (name + '_mesh.fbx')), 'material_map': material_map, 'default_material': default,
           'anims': [{'name': 'atlas', 'fbx': str(fbx / (name + '_atlas.fbx')), 'loop': True}]}
    res = CB.run_script('ue_import_creature.py', man, work, log, 'creature_' + name)
    if res['errors']:
        raise RuntimeError('creature import failed: ' + res['errors'][0].splitlines()[0])
    log('    apex: imported %s (%d slots), atlas %.1f s' % (res.get('mesh'), len(res.get('slots', [])), res['anims']['atlas']['length']))
    CB.cook([str(CB.PROJECT_DIR / 'Content' / dest[len('/Game/'):])], log, tag='cook_creature_' + name)
    carcass = None
    cj_path, cf_path = fbx / (name + '_carcass.json'), fbx / (name + '_carcass.fbx')
    if cf_path.exists() and cj_path.exists():                  # the corpse: the creature in its death pose as its own static mesh (collision for carrying)
        cj = json.loads(cj_path.read_text())
        (w / 'carcass.json').write_text(json.dumps({'bbox': cj['bbox']}))            # corpse size for the runtime (it lays the corpse on the floor)
        cman = {'meshes': [{'name': 'SM_%s_Carcass' % name, 'fbx': str(cf_path), 'dest': dest, 'collision': 'box', 'nav': False, 'noAdjacency': True,
                            'materials': [material_map.get(m) or default for m in cj['materials']]}]}
        cres = CB.run_script('import_meshes.py', cman, work, log, 'carcass_' + name)
        if cres['errors'] or not cres['imported']:
            raise RuntimeError('carcass import failed: ' + (cres['errors'][0].splitlines()[0] if cres['errors'] else 'nothing imported'))
        carcass = {'package': dest + '/SM_%s_Carcass' % name, 'object': 'SM_%s_Carcass' % name, 'outline': cj.get('outline'), 'restBBox': cj.get('restBBox')}
        log('    apex: corpse mesh %s (own static mesh, box collision)' % carcass['object'])
    shard = None
    sp = ap.get('shard')                                       # break debris: a rigid Pikmin 3 model (e.g. crystal_frog_break) as a static mesh for the break particle system
    if sp:
        sf = fbx / (name + '_shard.fbx')
        r = subprocess.run([str(BLENDER), '-b', '-P', str(FW / 'tools/p3import/p3_static_fbx.py'), '--', sp['geo'], str(sf), str(sp.get('scale', 1.0))], capture_output=True, text=True)
        if r.returncode or not sf.exists():
            raise RuntimeError('shard export failed: ' + (r.stdout + r.stderr)[-400:])
        sres = CB.run_script('import_meshes.py', {'meshes': [{'name': 'SM_%s_Shard' % name, 'fbx': str(sf), 'dest': dest, 'collision': 'none', 'nav': False, 'noAdjacency': True,
                                                              'materials': [sp['material']]}]}, work, log, 'shard_' + name)
        if sres['errors'] or not sres['imported']:
            raise RuntimeError('shard import failed: ' + (sres['errors'][0].splitlines()[0] if sres['errors'] else 'nothing imported'))
        shard = {'package': dest + '/SM_%s_Shard' % name, 'object': 'SM_%s_Shard' % name}
        log('    apex: break shard mesh %s (Pikmin 3 model, x%.2f)' % (shard['object'], sp.get('scale', 1.0)))
    icon = None
    ip = ap.get('icon')                                        # in-game icon (DT_ActorTexture row): the creature's picture as a 256 x 256 UI texture
    if ip:
        from PIL import Image
        png = work / ('%s_icon.png' % name)
        im = Image.open(ip).convert('RGBA'); im.thumbnail((256, 256), Image.LANCZOS)
        canvas = Image.new('RGBA', (256, 256), (0, 0, 0, 0)); canvas.paste(im, ((256 - im.width) // 2, (256 - im.height) // 2), im); canvas.save(png)
        tname = 'T_ui_Icon_Gensei_%s_D' % name
        tres = CB.run_script('import_textures.py', {'textures': [{'name': tname, 'file': str(png), 'dest': dest, 'srgb': True, 'ui': True}]}, work, log, 'icon_' + name)
        if tres['errors'] or not tres['imported']:
            raise RuntimeError('icon import failed: ' + (tres['errors'][0].splitlines()[-1] if tres['errors'] else 'nothing imported'))
        icon = {'package': dest + '/' + tname, 'object': tname}
        log('    apex: in-game icon %s (256 x 256 UI texture)' % tname)
    CB.cook([str(CB.PROJECT_DIR / 'Content' / dest[len('/Game/'):])], log, tag='cook_creature2_' + name) if (carcass or shard or icon) else None
    rel = dest[len('/Game/'):]
    # ACS_P3RawKeys: the bone compression settings the atlas is compressed with (ue_import_creature.py raw_keys, 2026-11-14 p3content): the cooked
    # AnimSequence IMPORTS it and finds its codec in it at load - left out of the pak, the game crashed in its async loader as soon as the class loaded
    # (self-tests 2026-11-14 15:19-15:28, main:0x380f3f0 / 0x513fa44)
    acs = ('ACS_P3RawKeys',) if (CB.COOKED / (rel + '/ACS_P3RawKeys.uasset')).exists() else ()
    for stem in ('SK_' + name, 'SK_%s_Skeleton' % name, 'AS_%s_atlas' % name) + acs + (('SM_%s_Carcass' % name,) if carcass else ()) + (('SM_%s_Shard' % name,) if shard else ()) + ((icon['object'],) if icon else ()):
        src = CB.COOKED / (rel + '/' + stem + '.uasset')
        if not src.exists():
            raise RuntimeError('cooked asset missing: ' + str(src))
        out = stage / 'Carrot4/Content' / rel
        out.mkdir(parents=True, exist_ok=True)
        for ext in ('.uasset', '.uexp', '.ubulk'):
            f = src.with_suffix(ext)
            if f.exists():
                shutil.copy2(f, out / (stem + ext))
    ha = ap.get('holdAnim')
    if ha:                                                   # the Pikmin's pose while holding this object: a clip for the GAME's Pikmin skeleton (apexfw/p4anim.py, every step checked)
        from . import p4anim
        pa = p4anim.build(ha['clip'], ha['asset'].rsplit('/', 1)[-1].split('.')[0], log=log)
        if ha['asset'] != pa['asset']:
            raise RuntimeError('holdAnim.asset %s, built %s' % (ha['asset'], pa['asset']))
        out = stage / 'Carrot4/Content' / pa['rel']
        out.mkdir(parents=True, exist_ok=True)
        for f in pa['files']:
            shutil.copy2(f, out / f.name)
        log('    apex: Pikmin holding pose %s staged (the game\'s own skeleton SKEL_chr_Player_00 is used, not shipped)' % pa['asset'])
    return {'mesh': {'package': dest + '/SK_' + name, 'object': 'SK_' + name}, 'atlas': {'package': dest + '/AS_%s_atlas' % name, 'object': 'AS_%s_atlas' % name},
            'clips': atlas['clips'], 'frames': atlas['frames'], 'fps': atlas['fps'], 'name': name, 'bounds': res.get('bounds'), 'carcass': carcass, 'shard': shard, 'icon': icon, 'dest': dest}


def carry_line_ops(host_exports, cls, outline, margin=0.0):
    """The host's carry lines (CarrotCarryLineComponent: the outline the carrying Pikmin stand on, in actor space) traced around OUR corpse:
    the dead pose's outline from above (Blender x, y -> Unreal x, -y), pushed `margin` cm outwards (0: the Pikmin stand right at the body, their own size keeps them outside it), resampled to the host's point count
    (the struct arrays keep their size); the carry weights are spread evenly with the host's total. Wing lines get 10 cm more (winged Pikmin hold it from above)."""
    import math
    pts = [(float(x), -float(y)) for x, y in outline][::-1]       # the y flip mirrors the hull: reversed it runs counter-clockwise like the host's lines (Pikmin face inwards)
    cx = sum(p[0] for p in pts) / len(pts); cy = sum(p[1] for p in pts) / len(pts)
    ops = []
    for e in host_exports:
        pr = e.get('properties') or {}
        if (e.get('class') or '').split('.')[-1] != 'CarrotCarryLineComponent' or not pr.get('Points'):
            continue
        n = len(pr['Points'])
        m = margin + (10.0 if 'Wing' in e['name'] else 0.0)
        ring = [(x + (x - cx) / (math.hypot(x - cx, y - cy) or 1) * m, y + (y - cy) / (math.hypot(x - cx, y - cy) or 1) * m) for x, y in pts]
        seg = [math.dist(ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring))]
        tot = sum(seg); out = []
        for k in range(n):                       # n points evenly along the perimeter
            d = tot * k / n; i = 0
            while d > seg[i]: d -= seg[i]; i += 1
            a, b = ring[i], ring[(i + 1) % len(ring)]; t = d / (seg[i] or 1)
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        wsum = sum(int(p.get('Weight', 0)) for p in pr['Points'])
        ex = '%s.%s' % (cls, e['name'])
        for k, (x, y) in enumerate(out):
            ops.append({'op': 'set_nested_value', 'export': ex, 'path': ['Points', k, 'Position'], 'value': {'X': round(x, 2), 'Y': round(y, 2), 'Z': 0.0}})
            ops.append({'op': 'set_nested_value', 'export': ex, 'path': ['Points', k, 'Weight'], 'value': wsum * (k + 1) // n - wsum * k // n})
    return ops
