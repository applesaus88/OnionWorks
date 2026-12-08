# throwaway probe (2026-10-27): can this Unreal install bake static lighting from the command line? Builds /Game/ZZLightProbe/LP: a floor, a cube,
# a static sun and a sky light.
import unreal, sys, json, traceback
manifest_path = sys.argv[1]
res = {'ok': False, 'errors': []}
lib = unreal.EditorLevelLibrary
try:
    world = unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
    unreal.EditorLoadingAndSavingUtils.save_map(world, '/Game/ZZLightProbe/LP')
    unreal.EditorLoadingAndSavingUtils.load_map('/Game/ZZLightProbe/LP')
    cube = unreal.load_asset('/Engine/BasicShapes/Cube.Cube')
    fl = lib.spawn_actor_from_object(cube, unreal.Vector(0, 0, -50), unreal.Rotator(0, 0, 0)); fl.set_actor_scale3d(unreal.Vector(20, 20, 1))
    cb = lib.spawn_actor_from_object(cube, unreal.Vector(0, 0, 100), unreal.Rotator(0, 0, 0)); cb.set_actor_scale3d(unreal.Vector(2, 2, 2))
    for a in (fl, cb):
        a.static_mesh_component.set_mobility(unreal.ComponentMobility.STATIC)
    sun = lib.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 500), unreal.Rotator(-40, 30, 0))
    sun.light_component.set_mobility(unreal.ComponentMobility.STATIC)
    sky = lib.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 300), unreal.Rotator(0, 0, 0))
    sky.light_component.set_mobility(unreal.ComponentMobility.STATIC)
    lib.spawn_actor_from_class(unreal.LightmassImportanceVolume, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0)).set_actor_scale3d(unreal.Vector(12, 12, 6))
    res['ok'] = unreal.EditorLoadingAndSavingUtils.save_map(lib.get_editor_world(), '/Game/ZZLightProbe/LP')
except Exception:
    res['errors'].append(traceback.format_exc())
json.dump(res, open(manifest_path + '.result.json', 'w'))
