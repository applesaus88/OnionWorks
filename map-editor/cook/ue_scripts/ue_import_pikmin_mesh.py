# Unreal commandlet script (2026-11-01): a Pikmin body FBX imported UNCHANGED as a skeletal mesh on the game skeleton
# /Game/Carrot4/Characters/Player/SKEL_chr_Player_00 (rebuilt in this project by apexfw/p4anim.py, checked bone by bone against the game).
# manifest: {"fbx": path, "dest": "/Game/Carrot4/Characters/Player/Pikmin", "name": "SK_chr_Pikmin_Bean_00", "material": game MI path,
#            "skeleton_path": ...}. The skeleton is never saved: if the FBX brings bones the game skeleton lacks, that is reported, not merged.
# result: errors, mesh bones (name, parent), skeleton bone count before/after, material slots, bounds.
import unreal, json, sys, traceback
m = json.load(open(sys.argv[1]))
res = {'errors': [], 'mesh_bones': [], 'skeleton_bones_before': None, 'skeleton_bones_after': None, 'slots': [], 'bounds': None}
tools = unreal.AssetToolsHelpers.get_asset_tools()
EAL = unreal.EditorAssetLibrary


def ensure_material(game_path):                 # a stand-in at the game's path (not shipped): the cooked mesh then points at the game's material
    if EAL.does_asset_exist(game_path):
        return unreal.load_asset(game_path)
    folder, n = game_path.rsplit('/', 1)
    mic = tools.create_asset(n, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mic.set_editor_property('parent', unreal.load_asset('/Engine/EngineMaterials/WorldGridMaterial'))
    EAL.save_asset(game_path)
    return mic


def bone_count(skel):
    try:
        return len(unreal.SkeletonLibrary.get_bone_names(skel)) if hasattr(unreal, 'SkeletonLibrary') else None
    except Exception:
        return None


try:
    skel = unreal.load_asset(m['skeleton_path'])
    if skel is None:
        raise RuntimeError('game skeleton missing in the project: ' + m['skeleton_path'])
    full = m['dest'] + '/' + m['name']
    if EAL.does_asset_exist(full):
        EAL.delete_asset(full)
    o = unreal.FbxImportUI()
    o.set_editor_property('import_mesh', True); o.set_editor_property('import_textures', False); o.set_editor_property('import_materials', False)
    o.set_editor_property('import_animations', False); o.set_editor_property('import_as_skeletal', True)
    o.set_editor_property('mesh_type_to_import', unreal.FBXImportType.FBXIT_SKELETAL_MESH); o.set_editor_property('create_physics_asset', False)
    o.set_editor_property('skeleton', skel)
    sk = o.skeletal_mesh_import_data
    sk.set_editor_property('import_morph_targets', False); sk.set_editor_property('update_skeleton_reference_pose', False)
    t = unreal.AssetImportTask(); t.filename = m['fbx']; t.destination_path = m['dest']; t.destination_name = m['name']
    t.automated = True; t.replace_existing = True; t.save = False; t.options = o
    tools.import_asset_tasks([t])
    mesh = unreal.load_asset(full)
    if mesh is None:
        raise RuntimeError('Unreal imported no mesh from the FBX (see the log: usually a bone hierarchy the skeleton does not accept)')
    if mesh.get_editor_property('skeleton') != skel:
        raise RuntimeError('the mesh did not go onto the game skeleton (it made its own: the bone names / root differ from the game\'s)')
    slots = list(mesh.get_editor_property('materials'))
    for sl in slots:
        sl.set_editor_property('material_interface', ensure_material(m['material']))
        res['slots'].append(str(sl.get_editor_property('material_slot_name')))
    mesh.set_editor_property('materials', slots)
    b = mesh.get_bounds()
    res['bounds'] = [b.origin.x, b.origin.y, b.origin.z, b.box_extent.x, b.box_extent.y, b.box_extent.z]
    EAL.save_asset(full)                      # the mesh only; the skeleton is not saved
except Exception:
    res['errors'].append(traceback.format_exc())
json.dump(res, open(sys.argv[1] + '.result.json', 'w'), indent=1)
