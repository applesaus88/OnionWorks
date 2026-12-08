# Runs inside the Unreal Editor commandlet: -run=PythonScript -Script="build_nav_level.py <manifest.json>"
# manifest: {"level": "/Game/...", "actors": [{"label","mesh","loc","rot","scale"}], "bounds": {"min":[x,y,z], "max":[x,y,z]}}
# Builds a level with only the walkable / blocking collision geometry and a NavMeshBoundsVolume; the navigation itself is baked afterwards by
# `UE4Editor-Cmd -run=ResavePackages -BuildNavigationData` (the Python API cannot start a bake in the commandlet).
import unreal, sys, json, traceback

manifest_path = sys.argv[1]
M = json.load(open(manifest_path))
result = {'actors': 0, 'modifiers': 0, 'errors': []}
lib = unreal.EditorLevelLibrary
try:
    world = unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
    unreal.EditorLoadingAndSavingUtils.save_map(world, M['level'])
    unreal.EditorLoadingAndSavingUtils.load_map(M['level'])
    for a in M['actors']:
        try:
            mesh = unreal.load_asset(a['mesh'])
            act = lib.spawn_actor_from_object(mesh, unreal.Vector(*a.get('loc', [0, 0, 0])), unreal.Rotator(*a.get('rot', [0, 0, 0])))
            act.set_actor_label(a.get('label', 'Nav'))
            c = act.static_mesh_component
            c.set_mobility(unreal.ComponentMobility.STATIC)
            if a.get('scale'):
                act.set_actor_scale3d(unreal.Vector(*a['scale']))
            c.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
            result['actors'] += 1
        except Exception as e:
            result['errors'].append('%s: %s' % (a.get('label'), e))
    lo, hi = M['bounds']['min'], M['bounds']['max']
    centre = unreal.Vector((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
    vol = lib.spawn_actor_from_object(unreal.NavMeshBoundsVolume.static_class(), centre, unreal.Rotator(0, 0, 0))
    vol.set_actor_label('NavBounds')
    vol.set_actor_scale3d(unreal.Vector((hi[0] - lo[0]) / 200.0, (hi[1] - lo[1]) / 200.0, (hi[2] - lo[2]) / 200.0))      # the default brush is a 200 cm cube
    # the No navmesh paint: NavModifierVolumes with NavArea_Null - the bake leaves no floor inside them (the default brush is a 200 cm cube, like the bounds)
    for k, m in enumerate(M.get('modifiers') or []):
        try:
            mv = lib.spawn_actor_from_object(unreal.NavModifierVolume.static_class(), unreal.Vector(*m['loc']), unreal.Rotator(0, 0, 0))
            mv.set_actor_label('NoNav_%d' % k)
            mv.set_actor_scale3d(unreal.Vector(m['size'][0] / 200.0, m['size'][1] / 200.0, m['size'][2] / 200.0))
            mv.set_editor_property('area_class', unreal.NavArea_Null.static_class())
            result['modifiers'] += 1
        except Exception as e:
            result.setdefault('modifier_errors', []).append('no-nav box %d: %s' % (k, e))     # logged, the bake goes on
    ok = unreal.EditorLoadingAndSavingUtils.save_map(lib.get_editor_world(), M['level'])
    if not ok:
        raise RuntimeError('save_map failed')
except Exception:
    result['errors'].append(traceback.format_exc())
json.dump(result, open(manifest_path + '.result.json', 'w'), indent=1)
