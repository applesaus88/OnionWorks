"""Static verification of a built Apex test mod: unpack the container back to legacy assets with retoc and check every piece the enemy needs.
usage: python3 -m apexfw.verify <mod folder> <enemy id>"""
import json, shutil, subprocess, sys, tempfile
from pathlib import Path
_SSD = __import__('pathlib').Path(__file__).resolve().parents[3]      # the drive / folder that holds pikmin4-modkit

FW = Path(__file__).resolve().parent.parent
ED = FW.parent / 'map-editor'
sys.path.insert(0, str(ED)); sys.path.insert(0, str(FW))


def code_folder(mod_folder, d):
    """where the creature's code part is: its own mod, or the mod named by codeMod.in (the Phosbat wire runs in the bulb mod)"""
    host = (d.get('codeMod') or {}).get('in')
    return ED / 'builds' / ('apex-' + host) / ('apex-' + host) if host else Path(mod_folder)


def unpack(mod_folder: Path, work: Path, filters=()):
    from backend import config
    GAME = (_SSD / 'pikmin4-project/update111/romfs_paks')
    (work / 'in').mkdir(parents=True); (work / 'out').mkdir()
    for f in ('Carrot4-Switch.utoc', 'Carrot4-Switch.ucas', 'Carrot4-Switch.pak', 'global.utoc', 'global.ucas'):
        (work / 'in' / f).symlink_to(GAME / f)
    for f in (mod_folder / 'romfs/Carrot4/Content/Paks').iterdir():
        shutil.copy(f, work / 'in' / f.name)
    # ONLY the mod's own packages (an unfiltered to-legacy unpacks the whole game: many GB)
    cmd = [str(config.RETOC), 'to-legacy', '--version', 'UE4_26', '--no-shaders']
    for flt in filters:
        cmd += ['-f', flt]
    r = subprocess.run(cmd + [str(work / 'in'), str(work / 'out')], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr)[-400:]


def check_static(mod_folder, d):
    """a static-part object (the Phosbat bulb): its class copy, part meshes, material copies and code part"""
    from backend import treasures as TR
    from apexfw import contract as CT
    from apexfw.staticobj import ROLE_COMPONENT
    res = []
    ok = lambda name, cond, note='': res.append((name, bool(cond), note))
    scratch = FW / 'work' / 'verify'; scratch.mkdir(parents=True, exist_ok=True)
    w = Path(tempfile.mkdtemp(dir=str(scratch)))
    stage = Path(mod_folder).parent / 'stage'
    filters = sorted({p.stem for p in stage.rglob('*.uasset')}) if stage.exists() else []
    rc, tail = unpack(Path(mod_folder), w, filters)
    ok('retoc unpacks the container', rc == 0, tail if rc else '')
    files = list((w / 'out').rglob('*.uasset')); names = {p.name for p in files}
    nm = d.get('assetName') or d['id']; bl = d['bulb']
    comps = {role: ROLE_COMPONENT.get(role, 'Bulb' + role.capitalize()) for role in bl['parts']}
    ok('object class present', (nm + '.uasset') in names, nm)
    for role, c in comps.items():
        ok('part mesh %s_%s' % (nm, c), ('%s_%s.uasset' % (nm, c)) in names)
        mi = ('MI_ap' + ('bulb' + role)[:10]) if bl['parts'][role].get('texture') else 'MI_bulb' + role       # textured parts: the p3_materials id
        ok('material copy %s' % mi, (mi + '.uasset') in names)
    j = None
    cf = next((p for p in files if p.name == nm + '.uasset'), None)
    if cf:
        TR.uasset_edit(cf, Path(w / '_x.uasset'), [{'op': 'json', 'path': str(w / 'cls.json')}], w / 'uw')
        j = json.loads((w / 'cls.json').read_text())
        ex = {e.get('ObjectName'): e for e in j.get('Exports', [])}
        def prop(e, n):
            return next((p for p in (e or {}).get('Data', []) if p.get('Name') == n), None)
        txt = json.dumps(j)
        for role, c in comps.items():
            e = ex.get(c + '_GEN_VARIABLE')
            ok('component %s with its static mesh' % c, e is not None and prop(e, 'StaticMesh') is not None)
            tg = (prop(e, 'ComponentTags') or {}).get('Value') or []
            ok('component %s carries none of the gate\'s tags (Width_1 / PostureMesh: the gate code moves those - log 22:11, 77.8 cm under the ground)' % c, not tg, str([t.get('Value') for t in tg]))
            if role == 'glow':
                ok('glowing filament hidden at start (bVisible false)', prop(e, 'bVisible') is not None and prop(e, 'bVisible').get('Value') is False)
        lname = (bl.get('components') or {}).get('light', 'BulbLight')
        le = ex.get(lname + '_GEN_VARIABLE')
        ok('light component present', le is not None)
        rad = prop(le, 'AttenuationRadius')
        ok('light radius = definition (Pikmin 3 mLightRadius)', rad is not None and abs(rad.get('Value', 0) - bl['light']['radius']) < 0.01, str(rad and rad.get('Value')))
        ok('light off at start (bVisible false)', prop(le, 'bVisible') is not None and prop(le, 'bVisible').get('Value') is False)
        ok('light is a PointLightComponent', 'PointLightComponent' in txt)
        sc = prop(ex.get('Scene_GEN_VARIABLE'), 'RelativeScale3D')
        ok("the gate's own parts (Scene) shrunk to nothing", sc is not None and '0.001' in json.dumps(sc), json.dumps(sc)[:120] if sc else '')
        dflt = ex.get('Default__' + nm + '_C')
        walls = [(n, v.get('Value')) for n in ('AddWallMesh01', 'AddWallMesh02', 'AddWallMesh05', 'GroundMeshList') for v in ((prop(dflt, n) or {}).get('Value') or [])]
        ok("no gate wall / floor mesh left for VarGateBaseActor to add (test 19:37: a metal gate showed)", walls and all(not v for _, v in walls), ', '.join('%s=%s' % w_ for w_ in walls if w_[1]))
        gate_parts = [c for c in ex if c.endswith('_GEN_VARIABLE') and c.startswith(('Mesh_', 'Col_', 'AirWall'))]
        ok("the gate's own mesh / collision components have no mesh", gate_parts and all(not (prop(ex[c], 'StaticMesh') or {}).get('Value') for c in gate_parts), ', '.join(c for c in gate_parts if (prop(ex[c], 'StaticMesh') or {}).get('Value')))
        # lowest point of every visible part (Pikmin 3 shape + lift + the component's own offset) = on the actor origin (the floor), not under it
        # (user 2026-10-17 "you placed the lightbulb under the ground"; the in-game side is apexfw.testplan partsOnFloor)
        import numpy as np
        arch = d['source']['archive'].split('/')[-1]
        gj = FW / 'work' / ('%s_%s' % (d['id'], arch)) / 'geo.json'
        if gj.exists():
            geo = json.loads(gj.read_text()); lows = []
            for role, c in comps.items():
                pg = json.loads((gj.parent / bl['parts'][role]['geo']).read_text()) if bl['parts'][role].get('geo') else geo
                sh = next((x for x in pg['shapes'] if x['name'] == bl['parts'][role]['shape']), None)
                rl = (prop(ex.get(c + '_GEN_VARIABLE'), 'RelativeLocation') or {}).get('Value') or [{}]
                rz = float((rl[0].get('Value') or {}).get('Z', 0) if isinstance(rl, list) else 0)
                if sh:
                    lows.append((float(np.array(sh['floats']['_p0']).reshape(-1, 4)[:, 1].min()) + float(bl['parts'][role].get('lift', bl.get('lift', 15.0))) + rz, c))
            lo = min(lows) if lows else (None, '')
            ok('every part stands on the floor: lowest point %.1f cm (%s), allowed -1..5' % (lo[0] if lo[0] is not None else -999, lo[1]), lo[0] is not None and -1.0 <= lo[0] <= 5.0)
        else:
            ok('Pikmin 3 geometry of the bulb found for the floor check', False, str(gj))
        roots = [x.get('Value') for x in (prop(ex.get('SimpleConstructionScript_0'), 'RootNodes') or {}).get('Value', [])]       # package indices (export number + 1)
        want = set(comps.values()) | {lname}
        nodes = [(i + 1, e) for i, e in enumerate(j['Exports']) if e.get('ObjectName', '').startswith('SCS_Node_') and (prop(e, 'InternalVariableName') or {}).get('Value') in want]
        ok('every part / light has its own SCS node on the root', len(nodes) == len(want) and all(i in roots for i, _ in nodes), ', '.join(e['ObjectName'] for _, e in nodes))
        ok('the copied mesh nodes carry none of the gate\'s child nodes (its collision would hang under the bulb)', all(not (prop(e, 'ChildNodes') or {}).get('Value') for _, e in nodes))
    sub = Path(mod_folder) / 'exefs'
    subs = sorted(sub.glob('subsdk*'))
    ok('exefs/subsdk + main.npdm present', bool(subs) and (sub / 'main.npdm').exists())
    code = subs[0].read_bytes() if subs else b''
    ok('runtime code mod contains the Apex runtime with the bulb', b'[apex] runtime installed' in code and (nm + '_C').encode() in code)
    ok('credit text in the code mod (plain)', (b'Pikmin 4: Apex - ' in code or b'Ported Enemies - ' in code) and b' by piook' in code)
    beh = CT.build_checks(d, ok, j=j, names=names, code=code, mod_folder=mod_folder)
    ok('behaviours checked: ' + ', '.join(sorted(beh)), True)
    shutil.rmtree(w, ignore_errors=True)
    return res


def check(mod_folder, enemy_id):
    from backend import treasures as TR
    d = json.loads((FW / 'enemies' / ('%s.enemy.json' % enemy_id)).read_text())
    if d.get('bulb'):
        return check_static(mod_folder, d)
    res = []
    ok = lambda name, cond, note='': res.append((name, bool(cond), note))
    scratch = FW / 'work' / 'verify'                       # on the project SSD, never the system disk
    scratch.mkdir(parents=True, exist_ok=True)
    w = Path(tempfile.mkdtemp(dir=str(scratch)))
    stage = Path(mod_folder).parent / 'stage'
    filters = sorted({p.stem for p in stage.rglob('*.uasset')}) if stage.exists() else []
    rc, tail = unpack(Path(mod_folder), w, filters)
    ok('retoc unpacks the container', rc == 0, tail if rc else '')
    out = w / 'out'
    files = [p for p in out.rglob('*.uasset')]
    names = {p.name for p in files}
    cls = (d.get('className') or 'GTekP4' + ''.join(c for c in enemy_id if c.isalnum())[:10]) + '.uasset'
    ok('actor class present', cls in names, cls)
    nm = d.get('assetName') or enemy_id
    for a in ('SK_%s.uasset' % nm, 'SK_%s_Skeleton.uasset' % nm, 'AS_%s_atlas.uasset' % nm):
        ok('asset ' + a, a in names)
    obj = d.get('kind') == 'object'
    for t in ('DT_TekiParameter.uasset', 'DT_ActorTexture.uasset', 'DT_ZukanBP.uasset', 'DT_ZukanTekiParameter.uasset'):
        if obj:
            ok('object: shared table %s untouched (not in the container)' % t, t not in names)
        else:
            ok('table ' + t, t in names)
    cid = ('TEKP4' + ''.join(c for c in enemy_id if c.isalnum()).upper())[:24]
    for t in ('DT_TekiParameter', 'DT_ActorTexture', 'DT_ZukanBP', 'DT_ZukanTekiParameter'):
        f = next((p for p in files if p.name == t + '.uasset'), None)
        if not f or obj:
            continue
        try:
            TR.uasset_edit(f, Path(w / '_x.uasset'), [{'op': 'json', 'path': str(w / (t + '.json'))}], w / 'uw')
            j = json.loads((w / (t + '.json')).read_text())
            s = json.dumps(j)
            ok('row %s in %s' % (cid, t), ('"%s"' % cid) in s)
        except Exception as ex:
            ok('read ' + t, False, str(ex)[:120])
    # every asset of the mod that another mod asset points at must be in the container (a dangling material / texture crashed the game once)
    present = {'/Game/' + p.relative_to(out / 'Carrot4' / 'Content').as_posix().rsplit('.', 1)[0] for p in files if (out / 'Carrot4' / 'Content') in p.parents}
    own_roots = ('/Game/Carrot4/Characters/Teki/Apex/', '/Game/Carrot4/Maps/Custom/')
    dangling = set()
    for f in files:
        if f.name in ('DT_TekiParameter.uasset', 'DT_ActorTexture.uasset', 'DT_ZukanBP.uasset', 'DT_ZukanTekiParameter.uasset') or f.name.startswith('AP_'):
            continue
        try:
            TR.uasset_edit(f, Path(w / '_x.uasset'), [{'op': 'json', 'path': str(w / 'imp.json')}], w / 'uw')
            for i in json.loads((w / 'imp.json').read_text())['Imports']:
                o = str(i['ObjectName'])
                if o.startswith(own_roots) and o not in present:
                    dangling.add(o)
                if 'UnknownPackage' in o and not f.name.startswith('DT_AudioData_') and f.name != 'GTekP4slurker.uasset':   # (Slurker class: the same import in its Oct-17 build the user signed off in game)   # (the sound table's own one is in the Meerslug build of 2026-11-01 that ran in game: harmless)
                 #                     # retoc names an import it cannot resolve /Engine/UnknownPackage (blueprint mistake 12; 2026-11-14 the
                    dangling.add('%s (in %s)' % (o, f.name))    # atlas's ACS_P3RawKeys was not in the pak: the game crashed in its loader)
        except Exception as ex:
            ok('read imports of ' + f.name, False, str(ex)[:100])
    ok('no dangling references to own assets', not dangling, ', '.join(sorted(dangling)[:4]))
    ap = next((p for p in files if p.name.startswith('AP_') and 'Teki' in p.name), None)
    if ap:
        TR.uasset_edit(ap, Path(w / '_x.uasset'), [{'op': 'json', 'path': str(w / 'ap.json')}], w / 'uw')
        s = (w / 'ap.json').read_text()
        ok('placement of the new class in %s' % ap.name, cls[:-7] in s)
    # class defaults: skeletal mesh swapped, single-node animation, marker, sizes
    cf = next((p for p in files if p.name == cls), None)
    if cf:
        TR.uasset_edit(cf, Path(w / '_x.uasset'), [{'op': 'json', 'path': str(w / 'cls.json')}], w / 'uw')
        j = json.loads((w / 'cls.json').read_text())
        def comp(name):
            return next((e for e in j['Exports'] if e['ObjectName'] == name), None)
        mesh = comp('CarrotSkeletalMesh_GEN_VARIABLE')
        props = {p['Name']: p for p in (mesh or {}).get('Data', [])}
        if d.get('puppet'):                                         # puppet: the host mesh + AnimBP stay (hidden, bones refreshed); our body (<assetName>Body) on puppetBody.bone
            # AnimClass absent = inherited from the parent blueprint (GKochappy gets ABP_Kochappy from GKochappyBase): kept; only an explicit null removes it
            ok('puppet: host mesh keeps its AnimBP and is hidden', ('AnimClass' not in props or props['AnimClass'].get('Value', 0) != 0) and props.get('bHiddenInGame', {}).get('Value') is True)
            ok('puppet: host mesh bones refreshed while hidden', (props.get('VisibilityBasedAnimTickOption') or {}).get('EnumValue') == 'EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones')
            pb = dict({'bone': 'C_j000'}, **(d.get('puppetBody') or {}))
            bname = '%sBody' % (d.get('assetName') or d['id'])
            mesh = comp(bname + '_GEN_VARIABLE')
            ok('puppet: body component %s present' % bname, mesh is not None)
            props = {p['Name']: p for p in (mesh or {}).get('Data', [])}
            node = next((e for e in j['Exports'] if e['ObjectName'] == 'SCS_Node_33'), None)
            nprops = {p['Name']: p for p in (node or {}).get('Data', [])}
            ok('puppet: body node on %s' % ('the host bone ' + pb['bone'] if pb.get('bone') else 'the host mesh (no bone)'), (nprops.get('AttachToName') or {}).get('Value') == pb.get('bone'))
            tags = [v.get('Value') for v in ((props.get('ComponentTags') or {}).get('Value') or [])]
            ok('puppet: body tagged Hair (never taken as the actor mesh)', tags == ['Hair'])
            dflt = next((e for e in j['Exports'] if str(e.get('ObjectName', '')).startswith('Default__')), None)
            cp = next((p for p in (dflt or {}).get('Data', []) if p.get('Name') == 'CullingPolicy'), None)
            ok('puppet: AI never culled (its host mesh is hidden, so it always counts as invisible)', (cp or {}).get('EnumValue') == 'ECullingPolicy::NeverCull')
            d = dict(d, body={})                                     # the host's own collision sizes stay
        else:
            ok('mesh component: AnimClass removed', props.get('AnimClass', {}).get('Value') == 0)
        static = bool(d.get('diagnostic')) and not d.get('puppet')
        if not static: ok('mesh component: AnimationMode single node', (props.get('AnimationMode') or {}).get('EnumValue') == 'EAnimationMode::AnimationSingleNode')
        ad = props.get('AnimationData')
        fields = {q['Name']: q for q in (ad or {}).get('Value', [])}
        if not static: ok('AnimationData: AnimToPlay set, not playing, start pose', fields.get('AnimToPlay', {}).get('Value', 0) != 0 and fields.get('bSavedPlaying', {}).get('Value') is False and 'SavedPosition' in fields)
        imp = [i['ObjectName'] for i in j['Imports']]
        ok('class imports the new mesh + atlas', any('SK_' + nm in x for x in imp) and any('AS_%s_atlas' % nm in x for x in imp))
        from apexfw.pipeline import HOST_ADAPTERS
        had = HOST_ADAPTERS.get(d['host']['class'])
        if ((d.get('ai') or {}).get('states') or d.get('pull')) and had:
            ai = comp(had['export'].split('.', 1)[1])
            enc, level = None, (ai or {}).get('Data', [])
            for k, key in enumerate(had['path']):
                hit = next((q for q in level if q['Name'] == key), None)
                if hit is None: break
                if k == len(had['path']) - 1: enc = hit['Value']
                else: level = hit['Value'] if isinstance(hit['Value'], list) else []
            want_mk = 7777.0 + (int(d.get('markerId', 0)) if d.get('pull') else 0)      # pull objects: their own global marker (the wire 7778, the Flukeweed 7777)
            ok('Apex marker in the host AI parameters (%s = %.0f)' % ('.'.join(had['path']), want_mk), enc is not None and abs(float(enc) - want_mk) < 0.5, str(enc))
        body = comp('CollTree_Body_GEN_VARIABLE')
        pl_body = next((pl for pl in [(d.get('shell') or {}).get('head')] + list((d.get('shell') or {}).get('plates', [])) if pl and pl['tree'] == 'CollTree_Body'), None)
        if pl_body:
            d = dict(d, body={'radius': pl_body['radius']})            # the body sphere became a shell part
        if (d.get('body') or {}).get('radius'):
            rad = next((p['Value'] for p in (body or {}).get('Data', []) if p['Name'] == 'SphereRadius'), None)
            ok('body collision radius = %s' % d['body']['radius'], rad is not None and abs(rad - d['body']['radius']) < 0.5, str(rad))
    if d.get('audio'):                                              # sound: bank file in the pak, bank/event/table assets, class points at the new table
        nm = d['audio']['bank']
        ok('audio: table, bank and event assets in the container', all(x in names for x in ('DT_AudioData_%s.uasset' % nm, 'AkB_Enemy_%s.uasset' % nm)) and any(n.startswith('AkE_Play_%s_' % nm) for n in names))
        sys.path.insert(0, str(FW / 'tools/p4audio'))
        import pakreader, bnkparse
        pk = next(iter(sorted((Path(mod_folder) / 'romfs/Carrot4/Content/Paks').glob('*_%d_P.pak' % (int(__import__('os').environ.get('APEX_PAK_INDEX') or d.get('pakIndex', 20)) + 2)))), None)      # the text pak = pakIndex + 2
        ok('audio: soundbank in the text pak', bool(pk))
        if pk:
            P = pakreader.Pak(str(pk))
            key = 'Carrot4/Content/WwiseAudio/Switch/AkB_Enemy_%s.bnk' % nm
            ok('audio: AkB_Enemy_%s.bnk present' % nm, key in P.files)
            if key in P.files:
                b = bnkparse.parse(P.read(key))
                ok('audio: bank parses (v135, has events + media)', b['version'] == 135 and any(t == 4 for t, _, _ in b['hirc']) and b['media'])
        if cf:
            imp2 = [i['ObjectName'] for i in j['Imports']]
            ok('class points at DT_AudioData_%s' % nm, 'DT_AudioData_%s' % nm in imp2 and 'DT_AudioData_Iwakko' not in imp2)
    # code mod
    if (d.get('ai') or {}).get('states') or d.get('pull'):
        sub = code_folder(mod_folder, d) / 'exefs'
        subs = sorted(sub.glob('subsdk*'))
        ok('exefs/subsdk present%s' % (' (in apex-%s: codeMod.in)' % d['codeMod']['in'] if (d.get('codeMod') or {}).get('in') else ''), bool(subs))
        ok('exefs/main.npdm present', (sub / 'main.npdm').exists())
        if subs:
            b = subs[0].read_bytes()
            ok('runtime code mod contains the Apex runtime', b'[apex] runtime installed' in b and enemy_id.encode() in b.lower().replace(b'\0', b''))
            ok('credit text in the code mod (plain)', (b'Pikmin 4: Apex - ' in b or b'Ported Enemies - ' in b) and b' by piook' in b)
    # behaviour contract (apexfw/contract.py): what the creature must DO, checked on the built class, container and code
    from apexfw import contract as CT
    subs_all = sorted((code_folder(mod_folder, d) / 'exefs').glob('subsdk*'))
    code = subs_all[0].read_bytes() if subs_all else b''
    beh = CT.build_checks(d, ok, j=j if cf else None, names=names, code=code, mod_folder=mod_folder)
    ok('behaviours checked: ' + ', '.join(sorted(beh)), True)
    shutil.rmtree(w, ignore_errors=True)
    return res


if __name__ == '__main__':
    r = check(sys.argv[1], sys.argv[2])
    for n, c, note in r:
        print('%-4s %s %s' % ('OK' if c else 'FAIL', n, note))
    sys.exit(0 if all(c for _, c, _ in r) else 1)
