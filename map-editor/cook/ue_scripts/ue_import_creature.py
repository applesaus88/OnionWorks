# Unreal commandlet script: import a creature with its OWN skeleton and its animations.
# manifest: {"dest": "/Game/...", "name": "Crushblat", "mesh_fbx": path, "anims": [{"name": "walk", "fbx": path, "loop": bool}], "material_map": {slot: game material pkg}, "default_material": pkg}
import unreal, json, sys, traceback
manifest = json.load(open(sys.argv[1]))
res = {'errors': [], 'anims': {}, 'slots': [], 'skeleton': None, 'mesh': None}
tools = unreal.AssetToolsHelpers.get_asset_tools()
dest = manifest['dest']; name = manifest['name']


def no_adjacency(mesh, errors, name):
    """Pikmin 3 meshes (p3content, 2026-11-14): no adjacency index buffer - the setup program rebuilds everything else from the player's game"""
    try:                                     # through the library: it rebuilds the render data (a plain property change kept the import-time buffer)
        lib = unreal.EditorSkeletalMeshLibrary
        for li in range(lib.get_lod_count(mesh)):
            bs = lib.get_lod_build_settings(mesh, li)
            bs.set_editor_property('build_adjacency_buffer', False)
            bs.set_editor_property('morph_threshold_position', 0.0150001)   # UE 4.26 leaves the adjacency flag out of the render data's DDC key: change the key (no morph targets here)
            lib.set_lod_build_settings(mesh, li, bs)
    except Exception as e:
        errors.append('%s: adjacency buffer not turned off (%s)' % (name, e))


def raw_keys(an, dest, errors):
    """Pikmin 3 animations (p3content, 2026-11-14): bitwise compression with plain float keys (rotation Float96NoW, translation and
    scale uncompressed = UAnimCompress's defaults), no key reduction - the setup program writes every key from the player's game.
    Unreal 4.26's Python has no AnimCompress_BitwiseCompressOnly class: the engine's DefaultRecorderBoneCompression (one such codec
    with default formats) is copied into the creature's folder, so it is cooked into our own pak"""
    try:
        pkg = dest + '/ACS_P3RawKeys'
        acs = unreal.load_asset(pkg) if unreal.EditorAssetLibrary.does_asset_exist(pkg) else None
        if acs is None:                                         # the commandlet's registry does not list engine content: load it by path
            src = unreal.load_object(None, '/Engine/Animation/DefaultRecorderBoneCompression.DefaultRecorderBoneCompression')
            if src is None:
                raise RuntimeError('DefaultRecorderBoneCompression not found')
            acs = tools.duplicate_asset('ACS_P3RawKeys', dest, src)
            if acs is None:
                raise RuntimeError('duplicate of DefaultRecorderBoneCompression failed')
            unreal.EditorAssetLibrary.save_asset(pkg)
        an.set_editor_property('bone_compression_settings', acs)
    except Exception as e:
        errors.append('raw anim keys not set (%s)' % e)


def ensure_material(game_path):
    pkg = game_path.split('.')[0]
    if unreal.EditorAssetLibrary.does_asset_exist(pkg):
        return unreal.load_asset(pkg)
    folder, n = pkg.rsplit('/', 1)
    mic = tools.create_asset(n, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mic.set_editor_property('parent', unreal.load_asset('/Engine/EngineMaterials/WorldGridMaterial'))
    unreal.EditorAssetLibrary.save_asset(pkg)
    return mic


try:
    o = unreal.FbxImportUI()
    o.set_editor_property('import_mesh', True); o.set_editor_property('import_textures', False); o.set_editor_property('import_materials', False)
    o.set_editor_property('import_animations', False); o.set_editor_property('import_as_skeletal', True)
    o.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_SKELETAL_MESH); o.set_editor_property('create_physics_asset', False)
    sk = o.skeletal_mesh_import_data
    sk.set_editor_property('import_morph_targets', False); sk.set_editor_property('import_meshes_in_bone_hierarchy', False)
    sk.set_editor_property('preserve_smoothing_groups', False); sk.set_editor_property('update_skeleton_reference_pose', False)
    t = unreal.AssetImportTask(); t.filename = manifest['mesh_fbx']; t.destination_path = dest; t.destination_name = 'SK_' + name
    t.automated = True; t.replace_existing = True; t.replace_existing_settings = True; t.save = False; t.options = o
    tools.import_asset_tasks([t])
    mesh = unreal.load_asset(dest + '/SK_' + name)
    if mesh is None:
        raise RuntimeError('mesh import produced no asset')
    slots = list(mesh.get_editor_property('materials'))
    names = [str(s.get_editor_property('material_slot_name')) for s in slots]
    res['slots'] = names
    mm = manifest.get('material_map', {})
    for i, sl in enumerate(slots):
        mp = mm.get(names[i]) or manifest.get('default_material')
        if mp:
            sl.set_editor_property('material_interface', ensure_material(mp))
    mesh.set_editor_property('materials', slots)
    no_adjacency(mesh, res['errors'], name)
    skel = mesh.get_editor_property('skeleton')
    res['skeleton'] = skel.get_path_name() if skel else None
    res['mesh'] = mesh.get_path_name()
    b = mesh.get_bounds(); res['bounds'] = {'origin': [b.origin.x, b.origin.y, b.origin.z], 'extent': [b.box_extent.x, b.box_extent.y, b.box_extent.z]}
    unreal.EditorAssetLibrary.save_asset(dest + '/SK_' + name)
    if skel:
        unreal.EditorAssetLibrary.save_asset(skel.get_path_name().split('.')[0])
    for a in manifest.get('anims', []):
        try:
            ao = unreal.FbxImportUI()
            ao.set_editor_property('import_mesh', False); ao.set_editor_property('import_textures', False); ao.set_editor_property('import_materials', False)
            ao.set_editor_property('import_animations', True); ao.set_editor_property('import_as_skeletal', False)
            ao.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_ANIMATION)
            ao.set_editor_property('skeleton', skel)
            d = ao.anim_sequence_import_data
            d.set_editor_property('import_bone_tracks', True)
            d.set_editor_property('animation_length', unreal.FBXAnimationLengthImportType.FBXALIT_EXPORTED_TIME)
            ta = unreal.AssetImportTask(); ta.filename = a['fbx']; ta.destination_path = dest; ta.destination_name = 'AS_%s_%s' % (name, a['name'])
            ta.automated = True; ta.replace_existing = True; ta.replace_existing_settings = True; ta.save = False; ta.options = ao
            tools.import_asset_tasks([ta])
            an = unreal.load_asset('%s/AS_%s_%s' % (dest, name, a['name']))
            if an is None:
                raise RuntimeError('no asset')
            if a.get('loop') is not None:
                try:
                    an.set_editor_property('b_loop', bool(a['loop']))
                except Exception:
                    pass
            raw_keys(an, dest, res['errors'])
            info = {'length': an.get_editor_property('sequence_length')}
            try:
                info['frames'] = unreal.AnimationLibrary.get_num_frames(an)
            except Exception:
                pass
            try:
                info['tracks'] = len(unreal.AnimationLibrary.get_animation_track_names(an))
            except Exception:
                pass
            res['anims'][a['name']] = info
            unreal.EditorAssetLibrary.save_asset('%s/AS_%s_%s' % (dest, name, a['name']))
        except Exception as e:
            res['errors'].append('anim %s: %s\n%s' % (a['name'], e, traceback.format_exc()))
except Exception as e:
    res['errors'].append('%s\n%s' % (e, traceback.format_exc()))
json.dump(res, open(sys.argv[1] + '.result.json', 'w'), indent=1)
