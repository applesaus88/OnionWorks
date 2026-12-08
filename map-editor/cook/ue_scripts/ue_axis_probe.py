# UE commandlet script: import each test FBX as a skeletal mesh into /Game/ApexProbe and report the mesh bounds (UE axes).
import unreal, sys, json, traceback
manifest = json.load(open(sys.argv[1]))
res = {'out': {}, 'errors': []}
tools = unreal.AssetToolsHelpers.get_asset_tools()
for spec in manifest['files']:
    try:
        opts = unreal.FbxImportUI()
        opts.set_editor_property('import_mesh', True); opts.set_editor_property('import_textures', False); opts.set_editor_property('import_materials', False)
        opts.set_editor_property('import_animations', False); opts.set_editor_property('import_as_skeletal', True)
        opts.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_SKELETAL_MESH); opts.set_editor_property('create_physics_asset', False)
        t = unreal.AssetImportTask(); t.filename = spec['fbx']; t.destination_path = '/Game/ApexProbe'; t.destination_name = spec['name']
        t.automated = True; t.replace_existing = True; t.save = False; t.options = opts
        tools.import_asset_tasks([t])
        m = unreal.load_asset('/Game/ApexProbe/' + spec['name'])
        b = m.get_bounds()
        res['out'][spec['name']] = {'origin': [b.origin.x, b.origin.y, b.origin.z], 'extent': [b.box_extent.x, b.box_extent.y, b.box_extent.z]}
    except Exception as e:
        res['errors'].append('%s: %s\n%s' % (spec['name'], e, traceback.format_exc()))
json.dump(res, open(sys.argv[1] + '.result.json', 'w'), indent=1)
