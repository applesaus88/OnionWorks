"""Texture import (png/jpg/tga/bmp -> game texture via the Unreal cook bridge) and custom material instances.
A custom material is a clone of a game material instance whose texture parameter points to the imported texture, written directly
(no shader is cooked): proj['textures'] = [{id,name,file,w,h,srgb,normal}], proj['materials'] = [{id,name,base,params:{param: texId}}].
Layers/meshes refer to it as gameMaterial = 'custom:<id>'."""
import io, json, re, subprocess, os, shutil
from pathlib import Path
from PIL import Image
from . import config, project as P, cookbridge, materials, treasures

MAXTEX = 4096


def _safe(s):
    return re.sub(r'[^A-Za-z0-9]', '', s)[:24] or 'x'


def register(name, filename, data: bytes, srgb=True, normal=False):
    im = Image.open(io.BytesIO(data))
    im.load()
    warn = []
    w, h = im.size
    if w & (w - 1) or h & (h - 1):
        # power of two is needed for mip maps / BC compression: resize to the next power of two
        nw, nh = 1 << (w - 1).bit_length(), 1 << (h - 1).bit_length()
        im = im.resize((min(nw, MAXTEX), min(nh, MAXTEX)), Image.LANCZOS); warn.append('resized to %dx%d (power of two)' % im.size)
    if max(im.size) > MAXTEX:
        f = MAXTEX / max(im.size); im = im.resize((int(im.size[0] * f), int(im.size[1] * f)), Image.LANCZOS); warn.append('shrunk to %d px max' % MAXTEX)
    im = im.convert('RGBA' if im.mode in ('RGBA', 'LA', 'P') and 'transparency' in im.info or im.mode == 'RGBA' else 'RGB')
    proj = P.load_json(name)
    tid = 't' + P.new_id()[:6]
    out = io.BytesIO(); im.save(out, 'PNG')
    P.write_file(name, 'assets/tex/%s.png' % tid, out.getvalue())
    rec = {'id': tid, 'name': Path(filename).stem[:40], 'file': 'assets/tex/%s.png' % tid, 'w': im.size[0], 'h': im.size[1], 'srgb': bool(srgb), 'normal': bool(normal),
           'alpha': im.mode == 'RGBA'}
    proj.setdefault('textures', []).append(rec)
    P.save_json(name, proj)
    rec['warnings'] = warn
    rec['vramKB'] = round(im.size[0] * im.size[1] * (1.0 if im.mode == 'RGBA' else 0.5) * 1.33 / 1024)   # BC3 / BC1 incl. mips
    return rec


def tex_params(base_pkg):
    """texture parameter names of a game material instance"""
    src = config.LEGACY / 'Carrot4/Content' / (base_pkg[len('/Game/'):].split('.')[0] + '.uasset')
    nm = src.stem
    work = config.CACHE / 'texparams'
    work.mkdir(parents=True, exist_ok=True)
    (work / 'o.json').write_text(json.dumps([{'op': 'list_tex_params', 'export': nm}]))
    env = dict(os.environ, DOTNET_ROLL_FORWARD='Major')
    p = subprocess.run([str(config.DOTNET), str(treasures.UASSET_EDIT), str(src), str(work / 'x.uasset'), str(work / 'o.json')], capture_output=True, text=True, env=env)
    return [l.split(' ', 1)[1] for l in p.stdout.splitlines() if l.startswith('TEXPARAM ')]


def custom_pkg(mod, mid):
    return '/Game/Carrot4/Maps/Custom/%s/Mat/MI_%s' % (mod, _safe(mid))


def resolve(proj, mod, ref):
    """'custom:<id>' -> package path of the custom material instance, other values unchanged"""
    if ref and ref.startswith('custom:'):
        return custom_pkg(mod, ref[7:])
    return ref


def used_custom(proj):
    ids = set()
    for l in proj.get('layers', []):
        if (l.get('gameMaterial') or '').startswith('custom:'):
            ids.add(l['gameMaterial'][7:])
    for e in proj.get('entities', []):
        m = (e.get('props') or {}).get('material') or ''
        if m.startswith('custom:'):
            ids.add(m[7:])
    for en in list(proj.get('enemies', [])) + list(proj.get('objectClones', [])):                                   # own enemy models: slot -> 'custom:<id>' (skins), also the dropped-shell actor
        md = en.get('model') or {}
        for m in list((md.get('materials') or {}).values()) + list(((md.get('kara') or {}).get('materials') or {}).values()):
            if (m or '').startswith('custom:'):
                ids.add(m[7:])
    for en in proj.get('enemies', []):                                 # skins of cloned creatures (backend/skins.py)
        for m in (en.get('skin') or {}).get('override', []):
            if (m or '').startswith('custom:'):
                ids.add(m[7:])
        for pp in en.get('props') or []:                                # own creature parts (Blender, 2026-11-21): their colour materials
            for m in (pp.get('materials') or {}).values():
                if (m or '').startswith('custom:'):
                    ids.add(m[7:])
    for o in proj.get('staticClones', []):                              # own static parts (e.g. the Phosbat bulb's filaments)
        for pt in o.get('parts', []):
            if (pt.get('material') or '').startswith('custom:'):
                ids.add(pt['material'][7:])
    return [m for m in proj.get('materials', []) if m['id'] in ids or m.get('override')]   # override: replaces the game material itself (every user of it)


def pre_cook(project, proj, mod, work, log):
    mats = used_custom(proj)
    if not mats:
        return
    texids = {t for m in mats for t in m['params'].values()}
    texs = [t for t in proj.get('textures', []) if t['id'] in texids]
    log('  Unreal: importing %d textures' % len(texs))
    man = {'textures': [{'name': 'T_%s' % _safe(t['id']), 'file': str(P.file_path(project, t['file'])), 'dest': '/Game/Carrot4/Maps/Custom/%s/Tex' % mod,
                         'srgb': t.get('srgb', True), 'normal': t.get('normal', False)} for t in texs]}
    res = cookbridge.run_script('import_textures.py', man, work, log, 'tex_' + mod)
    if len(res['imported']) != len(texs):
        raise RuntimeError('Unreal imported %d of %d textures: %s' % (len(res['imported']), len(texs), '; '.join(e.splitlines()[-1] for e in res['errors'][:2])))


def post_cook(project, proj, mod, stage, work, log):
    mats = used_custom(proj)
    if not mats:
        return
    rels = ['Carrot4/Maps/Custom/%s/Tex/T_%s' % (mod, _safe(t)) for t in {t for m in mats for t in m['params'].values()}]
    cookbridge.collect(rels, stage, log)
    on_ground = {(l.get('gameMaterial') or '')[7:] for l in proj.get('layers', []) if (l.get('gameMaterial') or '').startswith('custom:')}
    for m in mats:
        base_pkg = m['base'].split('.')[0]
        if m['id'] in on_ground:                                        # S77: the game draws only Soft ground materials on our terrain: the twin as base
            from . import groundmat
            tw = groundmat.package(groundmat.twin(base_pkg)[0] or '')
            if tw and tw.split('.')[0] != base_pkg:
                log('  own material %s: based on %s instead of %s (drawn on own ground in the game)' % (m.get('name') or m['id'], tw.split('.')[-1], base_pkg.split('/')[-1]))
                base_pkg = tw.split('.')[0]
        base_name = base_pkg.split('/')[-1]
        if m.get('override'):                                           # the game material itself, same package: whatever uses it (an actor whose
            new_pkg, new_name = base_pkg, base_name                     # material is not a placement setting, e.g. the press floor's sand)
            ops = []
        else:
            new_pkg = custom_pkg(mod, m['id']); new_name = new_pkg.split('/')[-1]
            ops = [{'op': 'rename_package', 'from': base_pkg, 'to': new_pkg}, {'op': 'rename_package', 'from': base_name, 'to': new_name}]
        src = config.LEGACY / 'Carrot4/Content' / (base_pkg[len('/Game/'):] + '.uasset')
        if ops:                                                         # M137: the object inside can be cased unlike its file (MI_chr_Nightkochappy_00_M00
            try:                                                        # holds MI_chr_NightKochappy_00_M00): rename the real name too
                from p4kit.uasset import Package
                real = next((str(x['name']) for x in Package.load(src).exports if str(x['name']).lower() == base_name.lower()), base_name)
                if real != base_name:
                    ops.append({'op': 'rename_package', 'from': real, 'to': new_name})
            except Exception:
                pass
        dst = stage / 'Carrot4/Content' / (new_pkg[len('/Game/'):] + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        for pn, tid in m['params'].items():
            tn = 'T_%s' % _safe(tid)
            ops.append({'op': 'set_tex_param', 'export': new_name, 'name': pn, 'package': '/Game/Carrot4/Maps/Custom/%s/Tex/%s' % (mod, tn), 'object': tn,
                        'class_package': '/Script/Engine', 'class': 'Texture2D'})
        for xo in m.get('extraOps', []):                                # e.g. set_vector_param / set_scalar_param on the new instance
            ops.append(dict(xo, export=new_name))
        treasures.uasset_edit(src, dst, ops, work / ('mat_' + new_name))
        log('  material instance %s (copy of %s)' % (new_name, base_name))


def radar(project, proj, slot, stage, work, log):
    """an own map's radar picture (project file assets/radar.png, 1024 x 1024, made for the square proj['radar'] = {size, off}): cooked as the
    replaced floor's own radar texture (same package, so the game's table finds it); the table row's size / limits are dataEdits (Golden Reserve)"""
    src = P.file_path(project, 'assets/radar.png')
    if not src.exists() or not slot:
        return None
    floor = slot.rstrip('/').split('/')[-1]
    rel_dir = 'Carrot4/UI/InGame/RadarMap/UMG/Map/%s' % floor
    name = 'T_ui_Map_%s_D' % floor
    if not (config.LEGACY / 'Carrot4/Content' / rel_dir / (name + '.uasset')).exists():
        log('  radar map: the game has no radar picture %s to replace, skipped' % name)
        return None
    log('  radar map: your picture becomes %s' % name)
    res = cookbridge.run_script('import_textures.py', {'textures': [{'name': name, 'file': str(src), 'dest': '/Game/' + rel_dir, 'srgb': True, 'ui': True}]}, work, log, 'radar')
    try:
        if res['errors']:
            raise RuntimeError(res['errors'][0].splitlines()[-1])
        cookbridge.cook([str(cookbridge.PROJECT_DIR / 'Content' / rel_dir)], log, 'cook_radar')
        n = cookbridge.collect([rel_dir + '/' + name], stage, log)
    finally:
        import shutil                                    # never leave a game-path asset in the Unreal project (other builds would cook it)
        shutil.rmtree(cookbridge.PROJECT_DIR / 'Content' / rel_dir, ignore_errors=True)
    return {'texture': name, 'files': n}


def cave_picture(project, proj, slot, stage, work, log):
    """the cave's picture on its menu card (user 2026-11-16: "easily import a custom picture"): project file assets/cavepic.png (2048 x 512, made by
    the Rules tab) cooked as every picture the cave's DT_UICaveInfoItem_2048_512_Table row names (ImageTexture1..: the card cycles them) - same
    packages, so the game's table finds them. The row is per cave: every floor of that cave shows it."""
    src = P.file_path(project, 'assets/cavepic.png')
    if not src.exists() or not slot:
        return None
    from . import datatables as DT
    rows = DT._rows('Carrot4/Core/UI/DT_UICaveInfoItem_2048_512_Table')
    base = slot.rstrip('/').split('/')[-1]
    key = next((k for k in (base + '_P', base, base.split('_')[0]) if k in rows), None)
    if not key:
        log('  cave picture: the game has no picture row for %s, skipped' % base)
        return None
    texs = []
    for k, v in sorted(rows[key].items()):
        soft = (v or {}).get('soft') if isinstance(v, dict) else None
        if not soft or not soft.startswith('/Game/'):
            continue
        pkg = soft.split('.')[0]
        rel_dir, name = pkg[len('/Game/'):].rsplit('/', 1)
        if (config.LEGACY / 'Carrot4/Content' / rel_dir / (name + '.uasset')).exists() and (rel_dir, name) not in texs:
            texs.append((rel_dir, name))
    if not texs:
        log('  cave picture: no picture of %s found to replace, skipped' % key)
        return None
    log('  cave picture: your picture becomes %s (%s)' % (', '.join(n for _, n in texs), key))
    res = cookbridge.run_script('import_textures.py', {'textures': [{'name': n, 'file': str(src), 'dest': '/Game/' + d, 'srgb': True, 'ui': True} for d, n in texs]}, work, log, 'cavepic')
    dirs = sorted({d for d, _ in texs})
    try:
        if res['errors']:
            raise RuntimeError(res['errors'][0].splitlines()[-1])
        cookbridge.cook([str(cookbridge.PROJECT_DIR / 'Content' / d) for d in dirs], log, 'cook_cavepic')
        n = cookbridge.collect([d + '/' + nm for d, nm in texs], stage, log)
    finally:
        import shutil
        for d in dirs:                                   # never leave game-path assets in the Unreal project
            shutil.rmtree(cookbridge.PROJECT_DIR / 'Content' / d, ignore_errors=True)
    return {'textures': [nm for _, nm in texs], 'files': n}
