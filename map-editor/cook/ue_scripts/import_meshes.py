# Runs inside the Unreal Editor commandlet:  -run=PythonScript -Script="import_meshes.py <manifest.json>"
# manifest: {"meshes": [{"name","fbx","dest","materials":[game material package paths],"collision":"none|complex|box","nav":bool}], "stubs": {"meshes":[{"path","kind"}], "materials":[paths]}}
import unreal, sys, json, traceback

manifest_path = sys.argv[1]
manifest = json.load(open(manifest_path))
result = {'imported': [], 'errors': []}
tools = unreal.AssetToolsHelpers.get_asset_tools()


def ensure_material(game_path):
    """A stub material instance at the same package path as a game material, so the cooked mesh references the game's real one."""
    pkg = game_path.split('.')[0]
    if unreal.EditorAssetLibrary.does_asset_exist(pkg):
        return unreal.load_asset(pkg)
    folder, name = pkg.rsplit('/', 1)
    mic = tools.create_asset(name, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mic.set_editor_property('parent', unreal.load_asset('/Engine/EngineMaterials/WorldGridMaterial'))
    unreal.EditorAssetLibrary.save_asset(pkg)
    return mic


def ensure_stub_mesh(game_path):
    """A stub static mesh (engine cube copy) at the game's mesh path: levels cooked here reference the game's real mesh by path."""
    pkg = game_path.split('.')[0]
    if unreal.EditorAssetLibrary.does_asset_exist(pkg):
        return unreal.load_asset(pkg)
    folder, name = pkg.rsplit('/', 1)
    unreal.EditorAssetLibrary.make_directory(folder)
    ok = unreal.EditorAssetLibrary.duplicate_asset('/Engine/BasicShapes/Cube', pkg)
    if ok:
        unreal.EditorAssetLibrary.save_asset(pkg)
    return unreal.load_asset(pkg) if ok else None


for m in manifest.get('stub_materials', []):
    try:
        ensure_material(m)
    except Exception as e:
        result['errors'].append('stub material %s: %s' % (m, e))
for m in manifest.get('stub_meshes', []):
    try:
        ensure_stub_mesh(m)
    except Exception as e:
        result['errors'].append('stub mesh %s: %s' % (m, e))

for spec in manifest.get('meshes', []):
    name = spec['name']
    try:
        opts = unreal.FbxImportUI()
        opts.set_editor_property('import_mesh', True)
        opts.set_editor_property('import_textures', False)
        opts.set_editor_property('import_materials', False)
        opts.set_editor_property('import_as_skeletal', False)
        smd = opts.static_mesh_import_data
        smd.set_editor_property('combine_meshes', True)
        smd.set_editor_property('auto_generate_collision', False)
        smd.set_editor_property('generate_lightmap_u_vs', False)
        smd.set_editor_property('remove_degenerates', False)
        smd.set_editor_property('normal_import_method', unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS)
        smd.set_editor_property('vertex_color_import_option', unreal.VertexColorImportOption.REPLACE)      # the game's ground materials need the colours (S75)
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
        for i, mp in enumerate(spec.get('materials', [])):
            mat = ensure_material(mp)
            mesh.set_material(i, mat)
        col = spec.get('collision', 'none')
        if col == 'none':
            unreal.EditorStaticMeshLibrary.remove_collisions(mesh)
        else:
            for si in range(mesh.get_num_sections(0)):
                unreal.EditorStaticMeshLibrary.enable_section_collision(mesh, True, 0, si)     # FBX import leaves it off -> no cooked physics data
            bs = mesh.get_editor_property('body_setup')
            bs.set_editor_property('collision_trace_flag', unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE if col == 'complex' else unreal.CollisionTraceFlag.CTF_USE_DEFAULT)
            if col == 'box':
                unreal.EditorStaticMeshLibrary.add_simple_collisions(mesh, unreal.ScriptingCollisionShapeType.BOX)
        nl = int(spec.get('lods', 0))
        if nl > 1 and col == 'none':
            try:
                ro = unreal.EditorScriptingMeshReductionOptions()
                ro.auto_compute_lod_screen_size = False
                levels = [(1.0, 1.0), (0.25, 0.35), (0.06, 0.1), (0.02, 0.03)][:nl]
                ro.reduction_settings = [unreal.EditorScriptingMeshReductionSettings(percent_triangles=p_, screen_size=sz) for p_, sz in levels]
                unreal.EditorStaticMeshLibrary.set_lods(mesh, ro)
            except Exception as e:
                result['errors'].append('%s: LOD generation failed: %s' % (name, e))
        if spec.get('noAdjacency'):
            # Pikmin 3 meshes (p3content, 2026-11-14): no adjacency index buffer (NvTriStrip output the setup program can't rebuild
            # from the player's game; only tessellation uses it)
            try:
                for li in range(unreal.EditorStaticMeshLibrary.get_lod_count(mesh)):
                    bs_ = unreal.EditorStaticMeshLibrary.get_lod_build_settings(mesh, li)
                    bs_.set_editor_property('build_adjacency_buffer', False)
                    unreal.EditorStaticMeshLibrary.set_lod_build_settings(mesh, li, bs_)
            except Exception as e:
                result['errors'].append('%s: adjacency buffer not turned off (%s)' % (name, e))
        mesh.set_editor_property('has_navigation_data', bool(spec.get('nav', col != 'none')))
        mesh.set_editor_property('light_map_resolution', 64)
        if unreal.EditorStaticMeshLibrary.get_num_uv_channels(mesh, 0) > 1:
            mesh.set_editor_property('light_map_coordinate_index', 1)          # like the game's meshes: UV 1 is the lightmap / AO set
        lmap = spec.get('lightmap')
        if lmap and unreal.EditorStaticMeshLibrary.get_num_uv_channels(mesh, 0) > 2:
            # light bake (2026-10-28): Unreal packs a lightmap layout from the box-projected UV 2 into UV 3 for every LOD (UV 0 / 1 stay as the
            # game's ground materials want them) at the resolution the build asked for
            res = int(lmap.get('res', 256))
            try:
                for li in range(unreal.EditorStaticMeshLibrary.get_lod_count(mesh)):
                    bs_ = unreal.EditorStaticMeshLibrary.get_lod_build_settings(mesh, li)
                    bs_.set_editor_property('generate_lightmap_u_vs', True)
                    bs_.set_editor_property('src_lightmap_index', 2)
                    bs_.set_editor_property('dst_lightmap_index', 3)
                    bs_.set_editor_property('min_lightmap_resolution', res)
                    unreal.EditorStaticMeshLibrary.set_lod_build_settings(mesh, li, bs_)
                mesh.set_editor_property('light_map_coordinate_index', 3)
                result.setdefault('lightmapped', []).append(path)
            except Exception as e:
                result['errors'].append('%s: lightmap UVs not generated (%s), the bake uses UV 1' % (name, e))
            mesh.set_editor_property('light_map_resolution', res)
        unreal.EditorAssetLibrary.save_asset(path)
        result['imported'].append(path)
    except Exception as e:
        result['errors'].append('%s: %s\n%s' % (name, e, traceback.format_exc()))

json.dump(result, open(manifest_path + '.result.json', 'w'), indent=1)
