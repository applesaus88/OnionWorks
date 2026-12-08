"""New enemy types by cloning an existing enemy (DESIGN_V2 G3, first version = reskin / rebalance of a clone; no new model or AI):
a copy of the enemy's placeable class with its own CID, a DT_TekiParameter row (cloned, with your stat overrides), a DT_ActorTexture row,
and the creature name / description text in a separate plain pak (en-US + en-GB only). Experimental, never run in the game."""
import json, os, re, shutil, subprocess, sys
from pathlib import Path
from . import config, treasures as TR, gamedata as GD, cookbridge as CB
from .placements import clone

if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit.uasset import Package      # noqa: E402
from p4kit import patch as PATCH      # noqa: E402
from p4kit import locres as LOC       # noqa: E402

ZUKAN_BP = 'Carrot4/Content/Carrot4/Placeables/Zukan/DT_ZukanBP.uasset'
ZUKAN_TEKI = 'Carrot4/Content/Carrot4/Placeables/Zukan/DT_ZukanTekiParameter.uasset'
TEKI_TABLE = 'Carrot4/Content/Carrot4/Core/GActor/DT_TekiParameter.uasset'
TEX_TABLE = 'Carrot4/Content/Carrot4/Core/GActor/DT_ActorTexture.uasset'
TEXT_TABLES = [('GenseiName', 'name'), ('GenseiDesc', 'desc'), ('GenseiDescLouie', 'desc'), ('GenseiDescOlimar', 'desc'),
               ('GenseiFamilyName', 'copy'), ('GenseiScientificName', 'copy'), ('GenseiScientificName_Ellipsis', 'copy'), ('GenseiScientificName_Picturebook', 'copy')]
CUSTOM_CLASS = {}


def class_name(e):
    if e.get('className'):                                      # a fixed class name (definition className, e.g. the one another mod's placements use)
        return e['className']
    return 'GTekP4' + re.sub(r'[^A-Za-z0-9]', '', e['id'])[:10]


def cid_of(e):
    return ('TEKP4' + re.sub(r'[^A-Za-z0-9]', '', e['id']).upper())[:24]


def class_path(e):
    base_dir = e['base'].rsplit('/', 1)[0]
    n = class_name(e)
    return '%s/%s.%s_C' % (base_dir, n, n)


def _table(rel):
    pkg = Package.load(config.LEGACY / rel).parse_exports()
    return pkg, next(e['body'] for e in pkg.exports if e['body'].raw is None and getattr(e['body'], 'rows', None) is not None)


def base_model_info(base_cls_path):
    """where the enemy's skeletal mesh, its skeleton and its materials live (from the dump): {component, sk, skeleton, dir, materials{name: /Game path}}"""
    pkg = base_cls_path.split('.')[0]                                    # /Game/Carrot4/Placeables/Teki/GAmembo
    asset = pkg[len('/Game/'):]
    for name, ex in GD._exports(asset).items():
        pr = ex.get('properties') or {}
        sm = pr.get('SkeletalMesh')
        if ex['class'].endswith('SkeletalMeshComponent') and isinstance(sm, dict) and 'AnimClass' in pr:
            sk = sm['object'].split('.')[0]
            skj = GD._exports(sk[len('/Game/'):])
            skel = next((v['properties'].get('Skeleton') for v in skj.values() if v.get('properties', {}).get('Skeleton')), None)
            d = sk.rsplit('/', 1)[0]
            folder = config.LEGACY / 'Carrot4/Content' / d[len('/Game/'):]
            mats = {p.stem: d + '/' + p.stem for p in folder.glob('MI_*.uasset')}
            return {'component': name, 'sk': sk, 'skeleton': skel['object'].split('.')[0] if skel else None, 'dir': d, 'materials': mats}
    # 2026-11-21: the child sets its own mesh but inherits the animation class (GWaterTank: SkeletalMesh here, AnimClass in GTankBase): the main
    # CarrotSkeletalMesh component with a mesh is enough
    for name, ex in GD._exports(asset).items():
        pr = ex.get('properties') or {}
        sm = pr.get('SkeletalMesh')
        if name == 'CarrotSkeletalMesh_GEN_VARIABLE' and ex['class'].endswith('SkeletalMeshComponent') and isinstance(sm, dict):
            sk = sm['object'].split('.')[0]
            skj = GD._exports(sk[len('/Game/'):])
            skel = next((v['properties'].get('Skeleton') for v in skj.values() if v.get('properties', {}).get('Skeleton')), None)
            d = sk.rsplit('/', 1)[0]
            folder = config.LEGACY / 'Carrot4/Content' / d[len('/Game/'):]
            mats = {p.stem: d + '/' + p.stem for p in folder.glob('MI_*.uasset')}
            return {'component': name, 'sk': sk, 'skeleton': skel['object'].split('.')[0] if skel else None, 'dir': d, 'materials': mats}
    # the mesh may be set only in a parent blueprint (GKochappy -> GKochappyBase): the child's component override names it as its template
    for name, ex in GD._exports(asset).items():
        tpl = ex.get('template') or ''
        if ex['class'].endswith('SkeletalMeshComponent') and tpl.startswith('/Game/') and tpl.endswith('.' + name):
            try:
                info = base_model_info(tpl.rsplit('.', 1)[0])            # /Game/.../GKochappyBase.GKochappyBase_C
            except KeyError:
                continue
            if info['component'] == name:
                return info
    raise KeyError('no skeletal mesh component on ' + base_cls_path)


def static_skel_info(base_cls_path):
    """like base_model_info for actors whose skeletal mesh component has no AnimClass (e.g. the dropped shell GIwakkoCrystal)"""
    pkg = base_cls_path.split('.')[0]
    asset = pkg[len('/Game/'):]
    for name, ex in GD._exports(asset).items():
        pr = ex.get('properties') or {}
        sm = pr.get('SkeletalMesh')
        if ex['class'].endswith('SkeletalMeshComponent') and isinstance(sm, dict):
            sk = sm['object'].split('.')[0]
            skj = GD._exports(sk[len('/Game/'):])
            skel = next((v['properties'].get('Skeleton') for v in skj.values() if v.get('properties', {}).get('Skeleton')), None)
            d = sk.rsplit('/', 1)[0]
            folder = config.LEGACY / 'Carrot4/Content' / d[len('/Game/'):]
            mats = {p.stem: d + '/' + p.stem for p in folder.glob('MI_*.uasset')}
            return {'component': name, 'sk': sk, 'skeleton': skel['object'].split('.')[0] if skel else None, 'dir': d, 'materials': mats}
    raise KeyError('no skeletal mesh component on ' + base_cls_path)


_PARTS_BUILT = {}


def _build_part(pp, proj, stage: Path, work: Path, log):
    """an own creature part (2026-11-21, user: "make them look interesting ... change their model ... you have unreal"): cook/blender_parts.py
    builds it from primitives in Blender (one bone 'root'), Unreal imports it as a skeletal mesh with the project's colour materials on its slots
    PartA / PartB, it is cooked and shipped next to the creatures; the prop code hangs it on a bone like a treasure mesh"""
    from . import textures as TX
    modname = re.sub(r'[^A-Za-z0-9_]', '_', (proj.get('build', {}).get('modName') or proj['name']))
    mats = pp.get('materials') or {}
    tag = 'Part_%s_%s' % (pp['part'], re.sub(r'[^A-Za-z0-9]', '', '_'.join(str(v) for v in sorted(mats.values())))[-24:])
    if pp.get('src'):                                                   # a surface piece: one per source file
        tag = 'Part_surf_%s' % re.sub(r'[^A-Za-z0-9]', '', Path(pp['src']).stem)[-28:]
    if tag in _PARTS_BUILT:
        return _PARTS_BUILT[tag]
    w = work / ('part_' + tag); w.mkdir(parents=True, exist_ok=True)
    fbx = w / (tag + '.fbx')
    spec = w / 'spec.json'; spec.write_text(json.dumps({'parts': [{'kind': pp['part'], 'fbx': str(fbx), 'seed': pp.get('seed', 3), 'src': pp.get('src')}]}))
    blender = next((b for b in (os.environ.get('P4_BLENDER'), '/Applications/Blender.app/Contents/MacOS/Blender') if b and Path(b).exists()), None)
    r = subprocess.run([blender, '-b', '-P', str(Path(__file__).resolve().parent.parent / 'cook/blender_parts.py'), '--', str(spec)], capture_output=True, text=True, timeout=600)
    if not fbx.exists():
        raise RuntimeError('part %s: Blender made no FBX: %s' % (pp['part'], (r.stderr or r.stdout)[-300:]))
    dest = '/Game/Carrot4/Maps/Custom/%s/Parts/%s' % (modname, tag)
    sk = 'SK_' + tag
    for stale in (CB.PROJECT_DIR / 'Content' / dest[len('/Game/'):], CB.COOKED / dest[len('/Game/'):]):
        shutil.rmtree(stale, ignore_errors=True)
    mmap = {k: TX.resolve(proj, modname, v) for k, v in mats.items() if v}
    res = CB.run_script('import_skeletal.py', {'meshes': [{'name': sk, 'fbx': str(fbx), 'dest': dest, 'material_map': mmap,
                                                            'default_material': next(iter(mmap.values()), None)}]}, w, log, 'part_' + tag)
    if res['errors']:
        raise RuntimeError('part import failed: ' + res['errors'][0].splitlines()[0])
    CB.cook([str(CB.PROJECT_DIR / 'Content' / dest[len('/Game/'):])], log, tag='cook_' + tag)
    src_dir = CB.COOKED / dest[len('/Game/'):]
    n = 0
    for f in src_dir.rglob('*'):
        if f.is_file() and f.suffix in ('.uasset', '.uexp', '.ubulk'):
            out = stage / 'Carrot4/Content' / f.relative_to(CB.COOKED)
            out.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(f, out); n += 1
    if not (src_dir / (sk + '.uasset')).exists():
        raise RuntimeError('cooked part not found: ' + str(src_dir / (sk + '.uasset')))
    log('    part %s: built in Blender, cooked (%d files), slots %s' % (pp['part'], n, res.get('slots')))
    _PARTS_BUILT[tag] = '%s/%s.%s' % (dest, sk, sk)
    return _PARTS_BUILT[tag]


def _build_model(e, new, base_info, proj, stage: Path, work: Path, log, m=None, key=''):
    """the user's rigged FBX as the enemy's model on the ORIGINAL skeleton: import in Unreal, cook, point the cooked mesh at the game's skeleton asset"""
    from . import project as P
    m = m or e['model']
    fbx = P.file_path(proj['name'], 'assets/%s.fbx' % m['id'])
    if not fbx.exists():
        raise FileNotFoundError('model file missing: ' + str(fbx))
    tag = 'P4' + re.sub(r'[^A-Za-z0-9]', '', e['id'])[:10] + key
    dest = '%s/%s' % (base_info['dir'], tag)
    sk_name = 'SK_' + tag
    from . import textures as TX
    modname = re.sub(r'[^A-Za-z0-9_]', '_', (proj.get('build', {}).get('modName') or proj['name']))     # same rule as geometry.build
    mmap = dict(base_info['materials']); mmap.update({k: TX.resolve(proj, modname, v) for k, v in (m.get('materials') or {}).items() if v})
    default = next(iter(base_info['materials'].values()), None)
    for stale in (CB.PROJECT_DIR / 'Content' / dest[len('/Game/'):], CB.COOKED / dest[len('/Game/'):]):        # a re-import would keep the old material slots
        shutil.rmtree(stale, ignore_errors=True)
    log('    model: importing %s on skeleton %s' % (fbx.name, base_info['skeleton']))
    phys = m.get('physics')                     # bones swung by physics (the Shaggy Long Legs' hair): own physics asset, those bodies simulated, the rest kinematic
    res = CB.run_script('import_skeletal.py', {'meshes': [{'name': sk_name, 'fbx': str(fbx), 'dest': dest, 'material_map': mmap, 'default_material': default, 'physics': bool(phys)}]}, work, log, 'skel_' + tag)
    if res['errors']:
        raise RuntimeError('model import failed: ' + res['errors'][0].splitlines()[0])
    if phys:
        if not res.get('physics_asset'):
            raise RuntimeError('model import: no physics asset was created')
        tr = CB.run_script('tune_physics.py', dict(phys, physics_asset=res['physics_asset']), work, log, 'phys_' + tag)
        nsim = sum(1 for b in tr['bodies'] if b[1] == 'sim')
        if tr['errors'] or not nsim:
            raise RuntimeError('physics asset: %s' % ((tr['errors'] or ['no simulated body'])[0].splitlines()[0]))
        log('    model: physics asset %s: %d simulated / %d kinematic bodies' % (res['physics_asset'].rsplit('.', 1)[-1], nsim, len(tr['bodies']) - nsim))
    CB.cook([str(CB.PROJECT_DIR / 'Content' / dest[len('/Game/'):])], log, tag='cook_skel_' + tag)
    rel = dest[len('/Game/'):] + '/' + sk_name
    src = CB.COOKED / (rel + '.uasset')
    if not src.exists():
        raise RuntimeError('cooked model not found: ' + str(src))
    out = stage / 'Carrot4/Content' / (rel + '.uasset')
    out.parent.mkdir(parents=True, exist_ok=True)
    TR.uasset_edit(src, out, [{'op': 'rename_package', 'from': '%s/%s_Skeleton' % (dest, sk_name), 'to': base_info['skeleton']},
                              {'op': 'rename_package', 'from': sk_name + '_Skeleton', 'to': base_info['skeleton'].rsplit('/', 1)[1]}], work / ('sk_' + tag))
    shutil.copy2(src.with_suffix('.uexp'), out.with_suffix('.uexp'))
    if phys:                                    # the physics asset next to the mesh; joints whose child bone simulates get a spring back to the modelled pose (UE 4.26 Python cannot set joints)
        pname = res['physics_asset'].split('.')[0].rsplit('/', 1)[1]
        psrc = CB.COOKED / (dest[len('/Game/'):] + '/' + pname + '.uasset')
        pout = out.parent / (pname + '.uasset')
        sim = {b[0] for b in tr['bodies'] if b[1] == 'sim'}
        jops = []
        from p4kit.uasset import Package
        for ex in Package.load(psrc).parse_exports().exports:
            if 'PhysicsConstraintTemplate' not in str(ex['class']):
                continue
            di = next(q for q in ex['body'].props if q.name == 'DefaultInstance').value
            if next(q.value.text for q in di.props if q.name == 'ConstraintBone1') not in sim:
                continue
            xp = '%s.%s' % (pname, ex['name']); pi = ['DefaultInstance', 'ProfileInstance']
            jops += [{'op': 'ensure_nested_struct', 'export': xp, 'path': pi, 'prop': 'AngularDrive', 'structType': 'AngularDriveConstraint'},
                     {'op': 'ensure_nested_struct', 'export': xp, 'path': pi + ['AngularDrive'], 'prop': 'SlerpDrive', 'structType': 'ConstraintDrive'},
                     {'op': 'add_nested_prop', 'export': xp, 'path': pi + ['AngularDrive', 'SlerpDrive'], 'name': 'Stiffness', 'type': 'float', 'value': float(phys['drive_stiffness'])},
                     {'op': 'add_nested_prop', 'export': xp, 'path': pi + ['AngularDrive', 'SlerpDrive'], 'name': 'Damping', 'type': 'float', 'value': float(phys['drive_damping'])},
                     {'op': 'add_nested_prop', 'export': xp, 'path': pi + ['AngularDrive', 'SlerpDrive'], 'name': 'bEnablePositionDrive', 'type': 'bool', 'value': True},
                     {'op': 'add_nested_prop', 'export': xp, 'path': pi + ['AngularDrive', 'SlerpDrive'], 'name': 'bEnableVelocityDrive', 'type': 'bool', 'value': True},
                     {'op': 'add_nested_byte_enum', 'export': xp, 'path': pi + ['AngularDrive'], 'prop': 'AngularDriveMode', 'enum': 'EAngularDriveMode::Type', 'value': 'EAngularDriveMode::SLERP'}]
            if phys.get('swing') is not None:
                jops += [{'op': 'add_nested_prop', 'export': xp, 'path': pi + ['ConeLimit'], 'name': 'Swing1LimitDegrees', 'type': 'float', 'value': float(phys['swing'])},
                         {'op': 'add_nested_prop', 'export': xp, 'path': pi + ['ConeLimit'], 'name': 'Swing2LimitDegrees', 'type': 'float', 'value': float(phys['swing'])},
                         {'op': 'add_nested_prop', 'export': xp, 'path': pi + ['TwistLimit'], 'name': 'TwistLimitDegrees', 'type': 'float', 'value': float(phys.get('twist', 10.0))}]
        if not jops:
            raise RuntimeError('physics asset: no joint of a simulated bone')
        TR.uasset_edit(psrc, pout, jops, work / ('pa_' + tag))
        log('    model: %s: %d joint edits (spring stiffness %s, damping %s, swing %s, twist %s)' % (pname, len(jops), phys['drive_stiffness'], phys['drive_damping'], phys.get('swing'), phys.get('twist')))
    log('    model: %s cooked, skeleton -> %s, slots %s' % (sk_name, base_info['skeleton'].rsplit('/', 1)[1], res.get('slots')))
    return {'package': dest + '/' + sk_name, 'object': sk_name, 'slots': res.get('slots')}


def _zukan(cids, stage: Path, log):
    """Piklopedia entries (only for enemies with a `zukan` section): DT_ZukanBP row (CID -> new class) and a DT_ZukanTekiParameter row cloned from the base enemy's row
    (the display stage places the new enemy where the base one stands). The list is built from DT_ZukanTekiParameter (same rows as the pictures / names / families)."""
    want = {cid: v for cid, v in cids.items() if (v[1].get('zukan') or {}).get('enabled', False)}
    if not want:
        return
    pkg1, bp = TR._table(ZUKAN_BP)
    pkg2, zt = TR._table(ZUKAN_TEKI)
    for cid, (base_cid, e) in want.items():
        src_bp = next((rp for n, rp in bp.rows if str(n).upper() == base_cid.upper()), None)
        src_zt = next((rp for n, rp in zt.rows if str(n).upper() == base_cid.upper()), None)
        if src_bp is None or src_zt is None:
            log('  Piklopedia: base enemy %s has no Zukan row, skipped' % base_cid); continue
        r1 = clone(src_bp)
        next(p for p in r1 if p.name == 'DayCookBlueprint').value.asset = class_path(e)
        bp.rows.append((cid, r1))
        r2 = clone(src_zt)
        for pn in ('DayParams', 'NightParams'):
            prm = next((p for p in r2 if p.name == pn), None)
            if prm is None:
                continue
            for d in prm.value.items:
                PATCH.set_path(d.props, 'ActorName', {'value': cid})
        zt.rows.append((cid, r2))
        log('    Piklopedia entry for %s (CID %s, display stage cloned from %s)' % (e['name'], cid, base_cid))
    for rel, pkg in ((ZUKAN_BP, pkg1), (ZUKAN_TEKI, pkg2)):
        o = stage / rel
        o.parent.mkdir(parents=True, exist_ok=True)
        pkg.save(o)


def class_path_map(proj):
    return {class_path(e): e for e in proj.get('enemies', []) if e.get('base')}


def export(proj, stage: Path, paks_dir: Path, work: Path, log) -> dict:
    ens = [e for e in proj.get('enemies', []) if e.get('base')]
    if not ens:
        return {}
    log('  new enemies (experimental clones): %d' % len(ens))
    p1, teki = _table(TEKI_TABLE)
    p2, tex = _table(TEX_TABLE)
    cids = {}; loose_files = {}
    for e in ens:
        base_pkg = e['base'].split('.')[0]                              # /Game/Carrot4/Placeables/Teki/GAmembo
        base_name = base_pkg.split('/')[-1]
        src = config.LEGACY / 'Carrot4/Content' / (base_pkg[len('/Game/'):] + '.uasset')
        new = class_name(e)
        cid = cid_of(e)
        base_cid = TR._base_cid(src, base_name)
        dst = stage / 'Carrot4/Content' / (base_pkg[len('/Game/'):].rsplit('/', 1)[0]) / (new + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        ops = [{'op': 'rename_class', 'from': base_name, 'to': new}]
        if not e.get('object'):                                                # an Apex object (e.g. the Flukeweed) keeps the host's CID: game tables are looked up by it
            ops.append({'op': 'set_name', 'export': 'Default__%s_C' % new, 'prop': 'CID', 'value': cid, 'create': True})   # create: an inherited CID (M135)
        if e.get('apex'):                                                      # Apex framework: own skeleton + imported animation atlas (no host skeleton / AnimBP)
            sys.path.insert(0, str(config.KIT / 'apex-framework'))
            from apexfw import creature as AC
            info = base_model_info(e['base'])
            from . import textures as TX
            modname = re.sub(r'[^A-Za-z0-9_]', '_', (proj.get('build', {}).get('modName') or proj['name']))
            mmap = {k: TX.resolve(proj, modname, v) for k, v in (e['model'].get('materials') or {}).items() if v}
            cr = AC.build(e, new, proj, stage, work / ('apex_' + new), log, mmap)
            e['apex']['built'] = cr
            be = e['apex'].get('breakEffect')
            if be and cr.get('shard'):                                         # shell break effect: a copy of a game debris particle system whose mesh is the Pikmin 3 shard
                ps_src = config.LEGACY / ('Carrot4/Content' + be['src'][len('/Game'):].split('.')[0] + '.uasset')
                sname = be['src'].split('.')[-1]; nname = 'PS_%s_ShellBreak' % cr['name']
                meshes = be.get('meshes') or [be['mesh']]
                ps_dst = stage / 'Carrot4/Content' / (cr['dest'][len('/Game/'):] + '/' + nname + '.uasset')
                ps_dst.parent.mkdir(parents=True, exist_ok=True)
                mops = []
                for i, m in enumerate(meshes):                                    # every listed mesh -> the shard (first one renamed, the rest point at the same mesh)
                    mops += [{'op': 'rename_package', 'from': m.split('.')[0], 'to': cr['shard']['package'] + ('' if i == 0 else '_dup%d' % i)},
                             {'op': 'rename_package', 'from': m.split('.')[-1], 'to': cr['shard']['object'] + ('' if i == 0 else '_dup%d' % i)}]
                TR.uasset_edit(ps_src, ps_dst, mops + [
                    {'op': 'rename_package', 'from': be['src'].split('.')[0], 'to': cr['dest'] + '/' + nname},
                    {'op': 'rename_package', 'from': sname, 'to': nname}], work / ('ps_' + new))
                for i in range(1, len(meshes)):                                    # the extra names are real copies of the shard mesh package
                    for ext in ('.uasset', '.uexp'):
                        srcf = ps_dst.parent / (cr['shard']['object'] + ext)
                        if srcf.exists():
                            TR.uasset_edit(srcf.with_suffix('.uasset'), ps_dst.parent / ('%s_dup%d.uasset' % (cr['shard']['object'], i)),
                                           [{'op': 'rename_package', 'from': cr['shard']['object'], 'to': '%s_dup%d' % (cr['shard']['object'], i)}], work / ('psm%d_' % i + new))
                            break
                log('    apex: break effect %s (copy of %s, %d mesh(es) -> %s)' % (nname, sname, len(meshes), cr['shard']['object']))
            if e['apex'].get('audio'):                                         # own sound bank + event/table assets; the class points at the new table
                from apexfw import audio as AU
                aops, aloose = AU.build({'audio': e['apex']['audio']}, stage, work / ('audio_' + new), TR.uasset_edit, log)
                ops += aops; loose_files.update(aloose)
            comp = '%s_C.%s' % (new, info['component'])
            diag = e['apex'].get('diagnostic') or ''
            if e['apex'].get('puppet'):
                # puppet (the Medusal Slurker as a 100% Jellyfloat): the host's mesh + AnimBP stay and run everything (flight height, eating); they are
                # hidden (bones still refreshed) and our creature body hangs on the host's body bone C_j000: a copy of the host's ShadowMesh slot
                # (a CarrotSkeletalMesh child of the main mesh) with our mesh + animation atlas.  Rest pose math (PSK of SK_chr_Kurage_00): C_j000 sits
                # 32.45 cm up with its X axis up -> relative rotation pitch -90, our waist (28.5 above our origin) on the bone -> location (-28.5, 0, 0).
                # Other hosts (definition puppetBody): the SCS node of their ShadowMesh slot to copy, the host bone (none = the host mesh origin, e.g. the
                # Phosbat on the Dwarf Bulborb: our mesh stands where the host's would) and the relative transform.
                pb = dict({'node': 'SCS_Node_8', 'bone': 'C_j000', 'loc': [-28.5, 0.0, 0.0], 'rot': [-90.0, 0.0, 0.0]}, **(e['apex'].get('puppetBody') or {}))
                bname = '%sBody' % e['apex']['name']
                bc = '%s_C.%s_GEN_VARIABLE' % (new, bname); bn = '%s_C.SimpleConstructionScript_0.SCS_Node_33' % new
                ops += [{'op': 'clone', 'src': '%s_C.ShadowMesh_GEN_VARIABLE' % new, 'name': bname + '_GEN_VARIABLE'}]
                ops += [{'op': 'remove_prop', 'export': bc, 'prop': p} for p in ('bVisible', 'C4MaterialMeshType', 'bCastHiddenShadow', 'bCastCapsuleIndirectShadow', 'PrimaryComponentTick')]
                # tag 'Hair' (not 'Shadow'): GActor init (1.1.1 0x1c6f7c0) takes as its mesh (+0x2f0) the first skinned component that has none of
                # Silhouette/Shadow/CircleShadow/Face/Hair/Leaf (0x2f69a40); untagged, our body was taken (19:20 crash, AnimBP +0x2f8 null; 19:44 no
                # hits / targeting / eating).  'Shadow' would make it the shadow mesh (+0x420); 'Hair' is only read elsewhere by player code (0x12c2524).
                ops += [{'op': 'set_name_nested', 'export': bc, 'path': ['ComponentTags', 0], 'value': 'Hair'}]
                ops += [{'op': 'set_import_ref', 'export': bc, 'prop': 'SkeletalMesh', 'package': cr['mesh']['package'], 'object': cr['mesh']['object'], 'class_package': '/Script/Engine', 'class': 'SkeletalMesh'},
                        {'op': 'ensure_struct', 'export': bc, 'prop': 'AnimationData', 'structType': 'SingleAnimationPlayData', 'objects': ['AnimToPlay']},
                        {'op': 'set_nested_import_ref', 'export': bc, 'path': ['AnimationData', 'AnimToPlay'], 'package': cr['atlas']['package'], 'object': cr['atlas']['object'], 'class_package': '/Script/Engine', 'class': 'AnimSequence'},
                        {'op': 'add_nested_prop', 'export': bc, 'path': ['AnimationData'], 'name': 'bSavedPlaying', 'type': 'bool', 'value': False},
                        {'op': 'add_nested_prop', 'export': bc, 'path': ['AnimationData'], 'name': 'SavedPosition', 'type': 'float',
                         'value': 0.0 if cr.get('prebuilt') else (cr['clips'].get(e['apex'].get('idle', 'wait_stand')) or next(iter(cr['clips'].values())))['start'] / float(cr['fps'])},
                        {'op': 'add_byte_enum', 'export': bc, 'prop': 'AnimationMode', 'enum': 'EAnimationMode', 'value': 'EAnimationMode::AnimationSingleNode'},
                        {'op': 'set_transform', 'export': bc, 'loc': pb['loc'], 'rot': pb['rot']},
                        {'op': 'clone', 'src': '%s_C.SimpleConstructionScript_0.%s' % (new, pb['node']), 'name': 'SCS_Node_33'},
                        {'op': 'set_ref', 'export': bn, 'prop': 'ComponentTemplate', 'target': bc},
                        {'op': 'set_name', 'export': bn, 'prop': 'InternalVariableName', 'value': bname}]
                if pb.get('bone'):
                    ops += [{'op': 'add_nested_prop', 'export': bn, 'path': [], 'name': 'AttachToName', 'type': 'name', 'value': pb['bone']}]
                ops += [{'op': 'set_guid', 'export': bn, 'prop': 'VariableGuid'},
                        {'op': 'append_ref', 'export': '%s_C.SimpleConstructionScript_0' % new, 'prop': 'AllNodes', 'target': bn},
                        {'op': 'append_ref', 'export': '%s_C.SimpleConstructionScript_0' % new, 'prop': 'RootNodes', 'target': bn},
                        {'op': 'add_nested_prop', 'export': comp, 'path': [], 'name': 'bHiddenInGame', 'type': 'bool', 'value': True},
                        {'op': 'add_byte_enum', 'export': comp, 'prop': 'VisibilityBasedAnimTickOption', 'enum': 'EVisibilityBasedAnimTickOption',
                         'value': 'EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones'}]
                log('    apex: puppet - host mesh + AnimBP kept (hidden), body %s on %s' % (cr['mesh']['object'], ('its bone ' + pb['bone']) if pb.get('bone') else 'the host mesh'))
            if cr.get('carcass') and not e['apex'].get('puppet'):
                from apexfw import pipeline as APL
                if not any(x['name'] == 'Carcass_GEN_VARIABLE' for x in APL.host_json(e['base'])['exports']):
                    # the host has no corpse component (e.g. the Jellyfloat derives from GTekiBase): add the one every carryable enemy inherits from
                    # GTekiStandard - a CarrotStaticMeshComponent named Carcass under the root sphere, with GTekiStandard's own settings (collision
                    # off while alive; the game's death code turns the corpse on) - so the game's own corpse code runs for it
                    cc = '%s_C.Carcass_GEN_VARIABLE' % new; nn = '%s_C.SimpleConstructionScript_0.SCS_Node_31' % new
                    std = config.LEGACY / 'Carrot4/Content/Carrot4/Placeables/Teki/Base/GTekiStandard.uasset'
                    ops += [{'op': 'clone', 'src': '%s_C.ShadowMesh_GEN_VARIABLE' % new, 'name': 'Carcass_GEN_VARIABLE'},
                            {'op': 'set_class_import', 'export': cc, 'class_package': '/Script/Carrot4', 'class': 'CarrotStaticMeshComponent'},
                            {'op': 'copy_export_data', 'export': cc, 'src_asset': str(std), 'src_export': 'Carcass_GEN_VARIABLE'},
                            {'op': 'clone', 'src': '%s_C.SimpleConstructionScript_0.SCS_Node_8' % new, 'name': 'SCS_Node_31'},
                            {'op': 'set_ref_to_class_of', 'export': nn, 'prop': 'ComponentClass', 'like': cc},
                            {'op': 'set_ref', 'export': nn, 'prop': 'ComponentTemplate', 'target': cc},
                            {'op': 'set_name', 'export': nn, 'prop': 'InternalVariableName', 'value': 'Carcass'},
                            {'op': 'set_name', 'export': nn, 'prop': 'ParentComponentOrVariableName', 'value': 'Sphere'},
                            {'op': 'set_guid', 'export': nn, 'prop': 'VariableGuid'},
                            {'op': 'append_ref', 'export': '%s_C.SimpleConstructionScript_0' % new, 'prop': 'AllNodes', 'target': nn},
                            {'op': 'append_ref', 'export': '%s_C.SimpleConstructionScript_0' % new, 'prop': 'RootNodes', 'target': nn},
                            {'op': 'add_import_ref', 'export': cc, 'prop': 'StaticMesh', 'package': cr['carcass']['package'], 'object': cr['carcass']['object'],
                             'class_package': '/Script/Engine', 'class': 'StaticMesh'}]
                    log('    apex: corpse component Carcass added (the host has none; settings of GTekiStandard)')
            if cr.get('carcass') and not e['apex'].get('puppet') and any(x['name'] == 'Carcass_GEN_VARIABLE' for x in __import__('apexfw.pipeline', fromlist=['host_json']).host_json(e['base'])['exports']):   # own corpse mesh instead of the host's
                ops.append({'op': 'set_import_ref', 'export': '%s_C.Carcass_GEN_VARIABLE' % new, 'prop': 'StaticMesh', 'package': cr['carcass']['package'], 'object': cr['carcass']['object'],
                            'class_package': '/Script/Engine', 'class': 'StaticMesh'})
                if cr['carcass'].get('outline'):                                 # the carrying Pikmin stand around OUR corpse, not on the host's outline
                    from apexfw import pipeline as APL
                    cl = AC.carry_line_ops(APL.host_json(e['base'])['exports'], new + '_C', cr['carcass']['outline'])
                    ops += cl
                    log('    apex: carry lines traced around the corpse (%d points)' % (len(cl) // 2))
            if 'host_mesh' not in diag:                                        # host_mesh: keep the host's own mesh + animation blueprint (crash bisect)
              ops += [{'op': 'set_import_ref', 'export': comp, 'prop': 'SkeletalMesh', 'package': cr['mesh']['package'], 'object': cr['mesh']['object'],
                     'class_package': '/Script/Engine', 'class': 'SkeletalMesh'},
                    {'op': 'set_null_ref', 'export': comp, 'prop': 'AnimClass'}]
            if cr.get('overrides'):                                            # a prebuilt model: game material copies on its slots (OverrideMaterials)
                ops.append({'op': 'add_object_array', 'export': comp, 'prop': 'OverrideMaterials',
                            'items': [{'package': o['package'], 'object': o['object'], 'class_package': '/Script/Engine', 'class': 'MaterialInstanceConstant'} for o in cr['overrides']]})
            if 'noanim' in diag:                                               # host mesh, but without its animation blueprint
              ops += [{'op': 'set_null_ref', 'export': comp, 'prop': 'AnimClass'}]
            if 'static_pose' not in diag and 'host_mesh' not in diag:                   # static_pose: new mesh in its rest pose, no single-node animation (crash bisect)
                ops += [{'op': 'ensure_struct', 'export': comp, 'prop': 'AnimationData', 'structType': 'SingleAnimationPlayData', 'objects': ['AnimToPlay']},     # hosts that do not store it (PullNekko)
                    {'op': 'set_nested_import_ref', 'export': comp, 'path': ['AnimationData', 'AnimToPlay'], 'package': cr['atlas']['package'], 'object': cr['atlas']['object'],
                     'class_package': '/Script/Engine', 'class': 'AnimSequence'},
                    {'op': 'add_nested_prop', 'export': comp, 'path': ['AnimationData'], 'name': 'bSavedPlaying', 'type': 'bool', 'value': False},
                    {'op': 'add_nested_prop', 'export': comp, 'path': ['AnimationData'], 'name': 'SavedPosition', 'type': 'float',
                     'value': 0.0 if cr.get('prebuilt') else (cr['clips'].get(e['apex'].get('idle', 'wait_stand')) or next(iter(cr['clips'].values())))['start'] / float(cr['fps'])},
                    {'op': 'add_byte_enum', 'export': comp, 'prop': 'AnimationMode', 'enum': 'EAnimationMode', 'value': 'EAnimationMode::AnimationSingleNode'}]
        elif e.get('model'):
            info = base_model_info(e['base'])
            mdl = _build_model(e, new, info, proj, stage, work / ('model_' + new), log)
            ops.append({'op': 'add_import_ref', 'export': '%s_C.%s' % (new, info['component']), 'prop': 'SkeletalMesh', 'package': mdl['package'], 'object': mdl['object'],
                        'class_package': '/Script/Engine', 'class': 'SkeletalMesh'})     # 2026-11-25: add_ (creates it): a Bulborb clone inherits its mesh, set_ failed
        if e.get('props') and not e.get('apex') and not e.get('model'):        # props (2026-11-21): game meshes hung on its bones (a bomb rock on a back, a shell plate)
            # each one a skeletal-mesh component like the host's ShadowMesh (the Dwarf Bulborb's own, or copied from it), tagged 'Hair' so GActor init
            # never takes it as the creature's mesh (the puppet lesson, mistake 84), hung on a bone through a copied SCS node, its mesh in its rest pose
            if str(config.KIT / 'apex-framework') not in sys.path:
                sys.path.insert(0, str(config.KIT / 'apex-framework'))
            from apexfw import pipeline as APL
            hj = APL.host_json(e['base'])['exports']
            has_shadow = any(x['name'] == 'ShadowMesh_GEN_VARIABLE' for x in hj)
            nodes = {x['name']: (x.get('properties') or {}) for x in hj if x['name'].startswith('SCS_Node')}
            shadow_node = next((n for n, pr in nodes.items() if pr.get('InternalVariableName') == 'ShadowMesh'), None)
            bone_node = next((n for n, pr in nodes.items() if pr.get('ParentComponentOrVariableName') == 'CarrotSkeletalMesh' and pr.get('AttachToName')), None)
            for k, pp in enumerate(e['props']):
                if pp.get('part') and not pp.get('mesh'):                  # an own part made in Blender (horns, crystals, toadstools ...): built once per kind + colours
                    pp = dict(pp, mesh=_build_part(pp, proj, stage, work, log))
                pname = 'Prop%d' % k; pc = '%s_C.%s_GEN_VARIABLE' % (new, pname); pn = '%s_C.SimpleConstructionScript_0.SCS_Node_%d' % (new, 60 + k)
                static = pp.get('static', False)
                if static:                                                   # 2026-11-21: a copied component turned static HUNG the game at load (Wild Garden self-test) - not built
                    log('    %s: static prop %s NOT built (static props hang the game at load)' % (e['name'], pp['mesh'].split('/')[-1])); continue
                if static and bone_node:
                    # a static mesh prop (moss): the host's main-mesh component copied, its class turned into CarrotStaticMeshComponent, only
                    # its tags / mesh / transform set (a static component's own defaults for the rest)
                    ops += [{'op': 'clone', 'src': '%s_C.CarrotSkeletalMesh_GEN_VARIABLE' % new, 'name': pname + '_GEN_VARIABLE'},
                            {'op': 'remove_prop', 'export': pc, 'prop': 'MaterialParameterAnimationDTArray'},
                            {'op': 'remove_prop', 'export': pc, 'prop': 'CastShadow'},
                            {'op': 'set_class_import', 'export': pc, 'class_package': '/Script/Carrot4', 'class': 'CarrotStaticMeshComponent'},
                            {'op': 'add_name_array', 'export': pc, 'prop': 'ComponentTags', 'values': ['Hair']},
                            {'op': 'clone', 'src': '%s_C.SimpleConstructionScript_0.%s' % (new, bone_node), 'name': 'SCS_Node_%d' % (60 + k)},
                            {'op': 'set_ref_to_class_of', 'export': pn, 'prop': 'ComponentClass', 'like': pc},
                            {'op': 'set_name', 'export': pn, 'prop': 'AttachToName', 'value': pp['bone']},
                            {'op': 'add_import_ref', 'export': pc, 'prop': 'StaticMesh', 'package': pp['mesh'].split('.')[0], 'object': pp['mesh'].split('.')[0].split('/')[-1],
                             'class_package': '/Script/Engine', 'class': 'StaticMesh'},
                            {'op': 'set_transform', 'export': pc, 'loc': pp.get('loc', [0, 0, 0]), 'rot': pp.get('rot', [0, 0, 0]), 'scale': pp.get('scale', [1, 1, 1])},
                            {'op': 'set_ref', 'export': pn, 'prop': 'ComponentTemplate', 'target': pc},
                            {'op': 'set_name', 'export': pn, 'prop': 'InternalVariableName', 'value': pname},
                            {'op': 'set_guid', 'export': pn, 'prop': 'VariableGuid'},
                            {'op': 'append_ref', 'export': '%s_C.SimpleConstructionScript_0' % new, 'prop': 'AllNodes', 'target': pn},
                            {'op': 'append_ref', 'export': '%s_C.SimpleConstructionScript_0' % new, 'prop': 'RootNodes', 'target': pn}]
                    log('    %s: static prop %s on bone %s' % (e['name'], pp['mesh'].split('/')[-1].split('.')[0], pp['bone']))
                    continue
                if has_shadow and shadow_node:
                    ops += [{'op': 'clone', 'src': '%s_C.ShadowMesh_GEN_VARIABLE' % new, 'name': pname + '_GEN_VARIABLE'},
                            {'op': 'clone', 'src': '%s_C.SimpleConstructionScript_0.%s' % (new, shadow_node), 'name': 'SCS_Node_%d' % (60 + k)},
                            {'op': 'add_nested_prop', 'export': pn, 'path': [], 'name': 'AttachToName', 'type': 'name', 'value': pp['bone']}]
                    ops += [{'op': 'remove_prop', 'export': pc, 'prop': q} for q in ('bVisible', 'C4MaterialMeshType', 'bCastHiddenShadow', 'bCastCapsuleIndirectShadow', 'PrimaryComponentTick')]
                elif bone_node:
                    # the host's own main-mesh component copied (copy_export_data refuses data with object references, the Dwarf Bulborb's
                    # ShadowMesh has one): its material-animation table dropped, a 'Hair' tag list made
                    ops += [{'op': 'clone', 'src': '%s_C.CarrotSkeletalMesh_GEN_VARIABLE' % new, 'name': pname + '_GEN_VARIABLE'},
                            {'op': 'remove_prop', 'export': pc, 'prop': 'MaterialParameterAnimationDTArray'},
                            {'op': 'add_name_array', 'export': pc, 'prop': 'ComponentTags', 'values': ['Hair']},
                            {'op': 'clone', 'src': '%s_C.SimpleConstructionScript_0.%s' % (new, bone_node), 'name': 'SCS_Node_%d' % (60 + k)},
                            {'op': 'set_ref_to_class_of', 'export': pn, 'prop': 'ComponentClass', 'like': pc},
                            {'op': 'set_name', 'export': pn, 'prop': 'AttachToName', 'value': pp['bone']}]
                else:
                    log('    %s: prop %d skipped (no template component on %s)' % (e['name'], k, base_name)); continue
                ops += [{'op': 'set_name_nested', 'export': pc, 'path': ['ComponentTags', 0], 'value': 'Hair'},
                        {'op': 'add_import_ref', 'export': pc, 'prop': 'SkeletalMesh', 'package': pp['mesh'].split('.')[0], 'object': pp['mesh'].split('.')[0].split('/')[-1],
                         'class_package': '/Script/Engine', 'class': 'SkeletalMesh'},
                        {'op': 'set_transform', 'export': pc, 'loc': pp.get('loc', [0, 0, 0]), 'rot': pp.get('rot', [0, 0, 0]), 'scale': pp.get('scale', [1, 1, 1])},
                        {'op': 'set_ref', 'export': pn, 'prop': 'ComponentTemplate', 'target': pc},
                        {'op': 'set_name', 'export': pn, 'prop': 'InternalVariableName', 'value': pname},
                        {'op': 'set_guid', 'export': pn, 'prop': 'VariableGuid'},
                        {'op': 'append_ref', 'export': '%s_C.SimpleConstructionScript_0' % new, 'prop': 'AllNodes', 'target': pn},
                        {'op': 'append_ref', 'export': '%s_C.SimpleConstructionScript_0' % new, 'prop': 'RootNodes', 'target': pn}]
                log('    %s: prop %s on bone %s' % (e['name'], pp['mesh'].split('/')[-1].split('.')[0], pp['bone']))
        if e.get('skin') and not e.get('apex') and not e.get('model'):         # a skin (backend/skins.py): material copies with a recoloured texture on its slots
            from . import textures as TX
            modname = re.sub(r'[^A-Za-z0-9_]', '_', (proj.get('build', {}).get('modName') or proj['name']))
            info = base_model_info(e['base'])
            refs = [TX.resolve(proj, modname, r) for r in e['skin']['override']]
            if e['skin'].get('deform'):                                   # 2026-11-22: the game mesh copied with its vertices moved (backend/meshdeform.py)
                from . import meshdeform as MDF
                src_mesh = e['skin'].get('mesh') or info['sk']
                e = dict(e, skin=dict(e['skin'], mesh=MDF.make(src_mesh, '/Game/Carrot4/Maps/Custom/%s/Mesh/SK_%s' % (modname, re.sub(r'[^A-Za-z0-9]', '', e['id'])),
                                                              e['skin']['deform'], stage, work, log)))
            if e['skin'].get('mesh'):                                     # 2026-11-21: another game model on the SAME skeleton (Ice Bulborb, Moldy / Spotty Dwarf):
                mp = e['skin']['mesh']                                     # a real silhouette change, the host's animations still fit
                ops.append({'op': 'add_import_ref', 'export': '%s_C.%s' % (new, info['component']), 'prop': 'SkeletalMesh', 'package': mp, 'object': mp.split('/')[-1],
                            'class_package': '/Script/Engine', 'class': 'SkeletalMesh'})
                log('    %s: model %s' % (e['name'], mp.split('/')[-1]))
            ops.append({'op': 'add_object_array', 'export': '%s_C.%s' % (new, info['component']), 'prop': 'OverrideMaterials',
                        'items': [{'package': r.split('.')[0], 'object': r.split('.')[0].split('/')[-1], 'class_package': '/Script/Engine', 'class': 'MaterialInstanceConstant'} for r in refs]})
            log('    %s: skin on %d material slots' % (e['name'], len(refs)))
        for xo in e.get('classEdits', []):                                  # ops on the class defaults, '{cls}' = the new class (e.g. Life / Crystal component values)
            ops.append({k: (v.replace('{cls}', new + '_C').replace('{legacy}', str(config.LEGACY)) if isinstance(v, str) else v) for k, v in xo.items()})   # '{legacy}' = the unpacked game files
        kara = (e.get('model') or {}).get('kara')
        if kara:                                                        # own dropped-shell actor: clone of the original shell class with its own mesh
            kbase = kara['base'].split('.')[0]; kname = kbase.split('/')[-1]
            knew = new + 'Shell'
            ksrc = config.LEGACY / 'Carrot4/Content' / (kbase[len('/Game/'):] + '.uasset')
            kdst = stage / 'Carrot4/Content' / (kbase[len('/Game/'):].rsplit('/', 1)[0]) / (knew + '.uasset')
            kdst.parent.mkdir(parents=True, exist_ok=True)
            kinfo = static_skel_info(kara['base'])
            kmdl = _build_model(e, knew, kinfo, proj, stage, work / ('kara_' + new), log, m=kara, key='K')
            kops = [{'op': 'rename_class', 'from': kname, 'to': knew},
                    {'op': 'set_import_ref', 'export': '%s_C.%s' % (knew, kinfo['component']), 'prop': 'SkeletalMesh', 'package': kmdl['package'], 'object': kmdl['object'],
                     'class_package': '/Script/Engine', 'class': 'SkeletalMesh'}]
            for xo in kara.get('classEdits', []):                       # ops on the shell actor's defaults, '{cls}' = the new shell class (e.g. its Life component)
                kops.append(dict(xo, export=xo['export'].replace('{cls}', knew + '_C')))
            TR.uasset_edit(ksrc, kdst, kops, work / ('kara_cls_' + new))
            kpkg = '%s/%s' % (kbase.rsplit('/', 1)[0], knew)
            ops.append({'op': 'set_nested_import_ref', 'export': '%s_C.%s' % (new, kara['holder']), 'path': kara['path'], 'package': kpkg, 'object': knew + '_C',
                        'class_package': '/Script/Engine', 'class': 'BlueprintGeneratedClass'})
            log('    shell actor %s (copy of %s) -> %s' % (knew, kname, kmdl['object']))
        TR.uasset_edit(src, dst, ops, work / ('en_' + new))
        CUSTOM_CLASS[class_path(e)] = e['base']
        for xc in (e.get('apex') or {}).get('extraClasses') or []:             # own copies of game classes the creature uses (e.g. the Flukeweed's pink pellet)
            xb = xc['base'].split('.')[0]; xname = xb.split('/')[-1]
            xsrc = config.LEGACY / 'Carrot4/Content' / (xb[len('/Game/'):] + '.uasset')
            xdst = stage / 'Carrot4/Content' / (xb[len('/Game/'):].rsplit('/', 1)[0]) / (xc['name'] + '.uasset')
            xdst.parent.mkdir(parents=True, exist_ok=True)
            xops = [{'op': 'rename_class', 'from': xname, 'to': xc['name']}] + [{k: (v.replace('{cls}', xc['name'] + '_C') if isinstance(v, str) else v) for k, v in o.items()} for o in xc.get('classEdits', [])]
            cb = xc.get('creatureBody'); built = (e.get('apex') or {}).get('built')
            if cb and built:                                                   # the creature's own skinned body on this class's mesh, frozen on one frame (e.g. a carryable corpse)
                xcomp = '%s_C.%s' % (xc['name'], cb['component'])
                clip = built['clips'][cb['clip']]
                frame = (clip['end'] - 1) if cb.get('frame', -1) < 0 else clip['start'] + cb['frame']
                anim = built['atlas']
                if built.get('prebuilt'):                                      # a prebuilt model: that clip's own AnimSequence, the frame within it
                    anim = built['clipRefs'][cb['clip']]; frame -= clip['start']
                xops += [{'op': 'set_import_ref', 'export': xcomp, 'prop': 'SkeletalMesh', 'package': built['mesh']['package'], 'object': built['mesh']['object'],
                          'class_package': '/Script/Engine', 'class': 'SkeletalMesh'},
                         {'op': 'ensure_struct', 'export': xcomp, 'prop': 'AnimationData', 'structType': 'SingleAnimationPlayData', 'objects': ['AnimToPlay']},
                         {'op': 'set_nested_import_ref', 'export': xcomp, 'path': ['AnimationData', 'AnimToPlay'], 'package': anim['package'], 'object': anim['object'],
                          'class_package': '/Script/Engine', 'class': 'AnimSequence'},
                         {'op': 'add_nested_prop', 'export': xcomp, 'path': ['AnimationData'], 'name': 'bSavedPlaying', 'type': 'bool', 'value': False},
                         {'op': 'add_nested_prop', 'export': xcomp, 'path': ['AnimationData'], 'name': 'SavedPosition', 'type': 'float', 'value': frame / float(built['fps'])},
                         {'op': 'add_byte_enum', 'export': xcomp, 'prop': 'AnimationMode', 'enum': 'EAnimationMode', 'value': 'EAnimationMode::AnimationSingleNode'}]
                if built.get('overrides'):                                     # a prebuilt model: the same material copies on the corpse's body
                    xops.append({'op': 'add_object_array', 'export': xcomp, 'prop': 'OverrideMaterials',
                                 'items': [{'package': o['package'], 'object': o['object'], 'class_package': '/Script/Engine', 'class': 'MaterialInstanceConstant'} for o in built['overrides']]})
                if cb.get('loc') or cb.get('rot'):
                    xops.append({'op': 'set_transform', 'export': xcomp, 'loc': cb.get('loc') or [0.0, 0.0, 0.0], 'rot': cb.get('rot') or [0.0, 0.0, 0.0]})
                log('    extra class %s: creature body on %s, clip %s frame %d' % (xc['name'], cb['component'], cb['clip'], frame))
            sm = xc.get('staticMesh'); smb = ((e.get('apex') or {}).get('built') or {}).get(sm) if sm else None
            if sm and smb:                                                     # the creature's own static mesh (e.g. the Meerslug's Pikmin 3 sand ball) on this class's mesh
                xops.append({'op': 'set_import_ref', 'export': '%s_C.%s' % (xc['name'], xc.get('staticMeshComponent', 'CarrotStaticMesh_GEN_VARIABLE')), 'prop': 'StaticMesh',
                             'package': smb['package'], 'object': smb['object'], 'class_package': '/Script/Engine', 'class': 'StaticMesh'})
                log('    extra class %s: static mesh %s' % (xc['name'], smb['object']))
            elif sm:
                log('    WARNING extra class %s: static mesh "%s" was not built' % (xc['name'], sm))
            TR.uasset_edit(xsrc, xdst, xops, work / ('xc_' + xc['name']))
            log('    extra class %s (copy of %s, %d edits)' % (xc['name'], xname, len(xops) - 1))
        if e.get('object'):                                                    # no enemy tables, Piklopedia rows or name text for an object
            log('    %s: class %s (copy of %s, object: CID %s kept)' % (e['name'], new, base_name, base_cid))
            continue
        cids[cid] = (base_cid, e)
        row = next((rp for n, rp in teki.rows if str(n).upper() == base_cid.upper()), None)
        if row is None:
            log('    %s: base enemy %s has no DT_TekiParameter row, skipped' % (e['name'], base_cid)); continue
        props = clone(row)
        PATCH.set_path(props, 'ActorName', {'value': new})
        for k, v in (e.get('stats') or {}).items():
            try:
                PATCH.set_path(props, k, {'value': v})
            except (KeyError, ValueError) as ex:
                log('    stat %s skipped: %s' % (k, ex))
        teki.rows.append((cid, props))
        trow = next((rp for n, rp in tex.rows if str(n).upper() == base_cid.upper()), None)
        if trow is not None:
            trow = clone(trow)
            ic = ((e.get('apex') or {}).get('built') or {}).get('icon')
            if ic:                                                      # Apex creature with its own picture: the icon row points at it
                next(p for p in trow if str(p.name) == 'Texture2D').value.asset = '%s.%s' % (ic['package'], ic['object'])
            tex.rows.append((cid, trow))
        log('    %s: class %s, CID %s (copy of %s)' % (e['name'], new, cid, base_cid))
    if not cids and not loose_files:
        return {'enemies': len(ens)}                                           # objects only: the shared enemy tables stay untouched (no conflict with other mods)
    for rel, pkg in ((TEKI_TABLE, p1), (TEX_TABLE, p2)) if cids else ():
        out = stage / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        pkg.save(out)
    _zukan(cids, stage, log)
    tstage = work / 'text'
    if tstage.exists():
        shutil.rmtree(tstage)
    for table, kind in TEXT_TABLES:
        for lang in TR.LANGS:
            rel = 'Carrot4/Content/Localization/%s/%s/%s.locres' % (table, lang, table)
            data = subprocess.run([str(TR.REPAK), 'get', str(TR.GAME_PAK), rel], capture_output=True).stdout
            L = LOC.Locres(data)
            ns = next(n for n in L.ns)
            for cid, (base_cid, e) in cids.items():
                if kind == 'copy':
                    z = e.get('zukan') or {}
                    ov = z.get('scientific') if 'Scientific' in table else (z.get('family') if 'Family' in table else None)
                    src_txt = next((x[2] for x in ns[1] if str(x[0]).upper() == base_cid.upper()), None)
                    if ov:
                        ns[1].append([cid, LOC.ue_text_hash(ov), TR._text_with_meta(ov)])
                        continue
                    if src_txt is None:
                        continue
                    ns[1].append([cid, LOC.ue_text_hash(re.sub(r'^\[UE:Meta[^\]]*\]', '', src_txt)), src_txt])
                else:
                    txt = (e.get('desc') or e['name']) if kind == 'desc' else e['name']
                    ns[1].append([cid, LOC.ue_text_hash(txt), TR._text_with_meta(txt)])
            dst = tstage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(L.save())
    for rel, data in loose_files.items():                                     # loose game files (Wwise soundbanks) ride in the same pak
        fp = tstage / rel; fp.parent.mkdir(parents=True, exist_ok=True); fp.write_bytes(data)
    idx = int(proj.get('build', {}).get('pakIndex', 20)) + 2
    tn = proj.get('build', {}).get('textPakName')
    pak = paks_dir / ((tn or 'Carrot4-Switch_%d_P' % idx) + '.pak')
    subprocess.run([str(TR.REPAK), 'pack', '--version', 'V11', str(tstage), str(pak)], check=True, capture_output=True)
    log('  text pak: %s' % pak.name)
    return {'enemies': len(ens), 'textPak': pak.name}
