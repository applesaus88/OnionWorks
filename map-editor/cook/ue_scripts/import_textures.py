# Runs inside the Unreal Editor commandlet: imports image files as Texture2D assets.
# manifest: {"textures": [{"name","file","dest","srgb":bool,"normal":bool,"ui":bool}]}
import unreal, sys, json, traceback

manifest = json.load(open(sys.argv[1]))
result = {'imported': [], 'errors': []}
tools = unreal.AssetToolsHelpers.get_asset_tools()
for spec in manifest.get('textures', []):
    try:
        task = unreal.AssetImportTask()
        task.filename = spec['file']
        task.destination_path = spec['dest']
        task.destination_name = spec['name']
        task.automated = True
        task.replace_existing = True
        task.save = False
        tools.import_asset_tasks([task])
        tex = unreal.load_asset(spec['dest'] + '/' + spec['name'])
        if tex is None:
            raise RuntimeError('import produced no asset')
        if spec.get('normal'):
            tex.set_editor_property('compression_settings', unreal.TextureCompressionSettings.TC_NORMALMAP)
            tex.set_editor_property('srgb', False)
        else:
            tex.set_editor_property('compression_settings', unreal.TextureCompressionSettings.TC_DEFAULT)
            tex.set_editor_property('srgb', bool(spec.get('srgb', True)))
        if spec.get('ui'):                       # UI icon like the game's T_ui_Icon_* (256 x 256, one mip, UI group)
            tex.set_editor_property('mip_gen_settings', unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS)
            tex.set_editor_property('lod_group', unreal.TextureGroup.TEXTUREGROUP_UI)
        else:
            tex.set_editor_property('mip_gen_settings', unreal.TextureMipGenSettings.TMGS_FROM_TEXTURE_GROUP)
            tex.set_editor_property('lod_group', unreal.TextureGroup.TEXTUREGROUP_WORLD)
        unreal.EditorAssetLibrary.save_asset(spec['dest'] + '/' + spec['name'])
        result['imported'].append(spec['name'])
    except Exception:
        result['errors'].append(spec.get('name', '?') + ': ' + traceback.format_exc())
json.dump(result, open(sys.argv[1] + '.result.json', 'w'))
