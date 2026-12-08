# Unreal commandlet script: an animation (+ montage) for a Pikmin 4 GAME skeleton (apexfw/p4anim.py).
# manifest: {"skeleton_path": "/Game/Carrot4/Characters/Player/SKEL_chr_Player_00", "parts_dest": "/Game/Carrot4/Characters/Player",
#            "parts": [{"name": "SK_ApexPart1", "fbx": path}, ...]   imported in order: the first creates the skeleton, the rest append bones
#            "dest": "/Game/Apex/Pikmin", "anims": [{"name": "AS_...", "fbx": path, "montage": "AM_..." | null, "slot": "DefaultSlot", "loop": true}],
#            "probe": {"bones": [...], "frames": [...]}}
# result: skeleton bone order, per-anim length/frames + bone poses at probe frames (local, Unreal), errors.
import unreal, json, sys, traceback
m = json.load(open(sys.argv[1]))
res = {'errors': [], 'skeleton': None, 'bones': [], 'anims': {}}
tools = unreal.AssetToolsHelpers.get_asset_tools()
EAL = unreal.EditorAssetLibrary


def mesh_opts(skel):
    o = unreal.FbxImportUI()
    o.set_editor_property('import_mesh', True); o.set_editor_property('import_textures', False); o.set_editor_property('import_materials', False)
    o.set_editor_property('import_animations', False); o.set_editor_property('import_as_skeletal', True)
    o.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_SKELETAL_MESH); o.set_editor_property('create_physics_asset', False)
    if skel is not None:
        o.set_editor_property('skeleton', skel)
    sk = o.skeletal_mesh_import_data
    sk.set_editor_property('import_morph_targets', False); sk.set_editor_property('import_meshes_in_bone_hierarchy', False)
    sk.set_editor_property('update_skeleton_reference_pose', False)
    return o


try:
    skel_path = m['skeleton_path']
    if EAL.does_asset_exist(skel_path):
        EAL.delete_asset(skel_path)
    skel = None
    for i, p in enumerate(m['parts']):
        if EAL.does_asset_exist(m['parts_dest'] + '/' + p['name']):
            EAL.delete_asset(m['parts_dest'] + '/' + p['name'])
        t = unreal.AssetImportTask(); t.filename = p['fbx']; t.destination_path = m['parts_dest']; t.destination_name = p['name']
        t.automated = True; t.replace_existing = True; t.save = False; t.options = mesh_opts(skel)
        tools.import_asset_tasks([t])
        mesh = unreal.load_asset(m['parts_dest'] + '/' + p['name'])
        if mesh is None:
            raise RuntimeError('part %s: no mesh imported' % p['name'])
        if skel is None:
            s0 = mesh.get_editor_property('skeleton')
            if not EAL.rename_asset(s0.get_path_name().split('.')[0], skel_path):
                raise RuntimeError('could not rename the skeleton to ' + skel_path)
            skel = unreal.load_asset(skel_path)
        elif mesh.get_editor_property('skeleton') != skel:
            raise RuntimeError('part %s did not merge into the skeleton' % p['name'])
        EAL.save_asset(m['parts_dest'] + '/' + p['name'])
    EAL.save_asset(skel_path)
    res['skeleton'] = skel.get_path_name()
    for a in m['anims']:
        full = m['dest'] + '/' + a['name']
        if EAL.does_asset_exist(full):
            EAL.delete_asset(full)
        ao = unreal.FbxImportUI()
        ao.set_editor_property('import_mesh', False); ao.set_editor_property('import_textures', False); ao.set_editor_property('import_materials', False)
        ao.set_editor_property('import_animations', True); ao.set_editor_property('import_as_skeletal', False)
        ao.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_ANIMATION); ao.set_editor_property('skeleton', skel)
        d = ao.anim_sequence_import_data
        d.set_editor_property('import_bone_tracks', True)
        d.set_editor_property('animation_length', unreal.FBXAnimationLengthImportType.FBXALIT_EXPORTED_TIME)
        ta = unreal.AssetImportTask(); ta.filename = a['fbx']; ta.destination_path = m['dest']; ta.destination_name = a['name']
        ta.automated = True; ta.replace_existing = True; ta.save = False; ta.options = ao
        tools.import_asset_tasks([ta])
        an = unreal.load_asset(full)
        if an is None:
            raise RuntimeError('anim %s: no asset' % a['name'])
        info = {'length': an.get_editor_property('sequence_length'), 'frames': unreal.AnimationLibrary.get_num_frames(an),
                'tracks': [str(x) for x in unreal.AnimationLibrary.get_animation_track_names(an)], 'probe': {}}
        for b in m['probe']['bones']:
            info['probe'][b] = {}
            for f in m['probe']['frames']:
                tr = unreal.AnimationLibrary.get_bone_pose_for_frame(an, b, f, False)
                info['probe'][b][str(f)] = [[tr.translation.x, tr.translation.y, tr.translation.z], [tr.rotation.x, tr.rotation.y, tr.rotation.z, tr.rotation.w]]
        EAL.save_asset(full)
        if a.get('montage'):
            mf = m['dest'] + '/' + a['montage']
            if EAL.does_asset_exist(mf):
                EAL.delete_asset(mf)
            fac = unreal.AnimMontageFactory(); fac.set_editor_property('source_animation', an)
            mo = tools.create_asset(a['montage'], m['dest'], unreal.AnimMontage, fac)
            if mo is None:
                raise RuntimeError('montage %s not created' % a['montage'])
            mo.set_editor_property('blend_in', unreal.AlphaBlend(blend_time=float(a.get('blendIn', 0.15))))
            mo.set_editor_property('blend_out', unreal.AlphaBlend(blend_time=float(a.get('blendOut', 0.15))))
            loop = None
            if a.get('loop'):
                try:                                                   # the one section plays itself again: the pose holds while the montage runs
                    secs = list(mo.get_editor_property('composite_sections'))
                    secs[0].set_editor_property('next_section_name', secs[0].get_editor_property('section_name'))
                    mo.set_editor_property('composite_sections', secs)
                    loop = str(secs[0].get_editor_property('section_name'))
                except Exception as e:
                    res['errors'].append('montage loop: %s' % e)
            tracks = list(mo.get_editor_property('slot_anim_tracks'))
            info['montage'] = {'path': mo.get_path_name(), 'slots': [str(t.get_editor_property('slot_name')) for t in tracks], 'loopSection': loop,
                               'length': mo.get_editor_property('sequence_length')}
            EAL.save_asset(mf)
        res['anims'][a['name']] = info
except Exception as e:
    res['errors'].append('%s\n%s' % (e, traceback.format_exc()))
json.dump(res, open(sys.argv[1] + '.result.json', 'w'), indent=1)
