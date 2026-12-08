# Runs inside the Unreal Editor commandlet: -run=PythonScript -Script="import_skeletal.py <manifest.json>"
# manifest: {"meshes": [{"name","fbx","dest","materials":[game material package paths]}]}
# Imports a rigged FBX as a SkeletalMesh (a new Skeleton is created next to it) and points its material slots at stub material instances
# that live at the game's own material paths (so the cooked mesh references the game's real materials).
import unreal, sys, json, traceback

manifest = json.load(open(sys.argv[1]))
result = {'imported': [], 'errors': [], 'bones': {}}
tools = unreal.AssetToolsHelpers.get_asset_tools()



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

def ensure_material(game_path):
    pkg = game_path.split('.')[0]
    if unreal.EditorAssetLibrary.does_asset_exist(pkg):
        return unreal.load_asset(pkg)
    folder, name = pkg.rsplit('/', 1)
    mic = tools.create_asset(name, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mic.set_editor_property('parent', unreal.load_asset('/Engine/EngineMaterials/WorldGridMaterial'))
    unreal.EditorAssetLibrary.save_asset(pkg)
    return mic


for spec in manifest.get('meshes', []):
    name = spec['name']
    try:
        opts = unreal.FbxImportUI()
        opts.set_editor_property('import_mesh', True)
        opts.set_editor_property('import_textures', False)
        opts.set_editor_property('import_materials', False)
        opts.set_editor_property('import_animations', False)
        opts.set_editor_property('import_as_skeletal', True)
        opts.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_SKELETAL_MESH)
        opts.set_editor_property('create_physics_asset', bool(spec.get('physics')))
        sk = opts.skeletal_mesh_import_data
        sk.set_editor_property('import_morph_targets', False)
        sk.set_editor_property('import_meshes_in_bone_hierarchy', False)
        sk.set_editor_property('preserve_smoothing_groups', False)
        sk.set_editor_property('update_skeleton_reference_pose', False)
        task = unreal.AssetImportTask()
        task.filename = spec['fbx']
        task.destination_path = spec['dest']
        task.destination_name = name
        task.automated = True
        task.replace_existing = True
        task.replace_existing_settings = True
        task.save = False
        task.options = opts
        tools.import_asset_tasks([task])
        path = spec['dest'] + '/' + name
        mesh = unreal.load_asset(path)
        if mesh is None:
            raise RuntimeError('import produced no asset')
        slots = list(mesh.get_editor_property('materials'))
        names = [str(s_.get_editor_property('material_slot_name')) for s_ in slots]
        result['slots'] = names
        mmap = spec.get('material_map', {})
        explicit = spec.get('materials', [])
        for i, sl in enumerate(slots):
            mp = explicit[i] if i < len(explicit) else (mmap.get(names[i]) or spec.get('default_material'))
            if mp:
                sl.set_editor_property('material_interface', ensure_material(mp))
        mesh.set_editor_property('materials', slots)
        no_adjacency(mesh, result['errors'], spec.get('name', path))
        skel = mesh.get_editor_property('skeleton')
        result['skeleton'] = skel.get_path_name() if skel else None
        if skel:
            result['bones'] = [str(skel.get_editor_property('bone_tree')[i].get_editor_property('name')) if False else '' for i in range(0)]
        unreal.EditorAssetLibrary.save_asset(path)
        if skel:
            unreal.EditorAssetLibrary.save_asset(skel.get_path_name().split('.')[0])
        if spec.get('physics'):
            pa = mesh.get_editor_property('physics_asset')
            result['physics_asset'] = pa.get_path_name() if pa else None
            if pa:
                unreal.EditorAssetLibrary.save_asset(pa.get_path_name().split('.')[0])
                try:
                    result['bodies'] = [str(b.get_editor_property('bone_name')) for b in pa.get_editor_property('skeletal_body_setups')]
                except Exception as ex:
                    result['bodies_error'] = str(ex)
        result['imported'].append(path)
    except Exception as e:
        result['errors'].append('%s: %s\n%s' % (name, e, traceback.format_exc()))

json.dump(result, open(sys.argv[1] + '.result.json', 'w'), indent=1)
