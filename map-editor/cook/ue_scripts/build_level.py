# Runs inside the Unreal Editor commandlet:  -run=PythonScript -Script="build_level.py <manifest.json>"
# manifest: {"levels": [{"level": "/Game/...", "actors": [{"label","mesh","role":"visual|collision","loc":[x,y,z],"rot":[p,y,r],"scale":[x,y,z],"movable":bool}],
#            "lights": {"sunYaw","sunPitch","sunColor":[r,g,b],"sunIntensity","skyIntensity"}}, ...]}
import unreal, sys, json, traceback

manifest_path = sys.argv[1]
manifest_levels = json.load(open(manifest_path))['levels']
result = {'levels': [], 'actors': 0, 'errors': []}
lib = unreal.EditorLevelLibrary


def build(M):
    # new_blank_map -> save_map -> load_map -> spawn_actor_from_object works in the commandlet; spawn_actor_from_class and
    # save_current_level crash there.
    world = unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
    unreal.EditorLoadingAndSavingUtils.save_map(world, M['level'])
    unreal.EditorLoadingAndSavingUtils.load_map(M['level'])
    for a in M.get('actors', []):
        try:
            mesh = unreal.load_asset(a['mesh'])
            act = lib.spawn_actor_from_object(mesh, unreal.Vector(*a.get('loc', [0, 0, 0])), unreal.Rotator(*a.get('rot', [0, 0, 0])))
            act.set_actor_label(a.get('label', 'Part'))
            c = act.static_mesh_component
            c.set_mobility(unreal.ComponentMobility.MOVABLE if a.get('movable', True) else unreal.ComponentMobility.STATIC)
            if a.get('scale'):
                act.set_actor_scale3d(unreal.Vector(*a['scale']))
            if a['role'] == 'game':
                # a game mesh placed by reference keeps everything of the game asset. With the light bake (2026-10-28) it is static too:
                # movable props under the stationary sun each got two per-object shadows (~2200 props -> the game ran at ~20 fps). Lit by the
                # volumetric lightmap only (no lightmap of its own: here it is a stub cube) and no baked shadow (the cube would bake a box shadow);
                # near the camera it still casts the normal live shadow
                if a.get('volumetric'):
                    c.set_editor_property('lightmap_type', unreal.LightmapType.FORCE_VOLUMETRIC)
                    c.set_editor_property('cast_static_shadow', False)
            elif a['role'] == 'game_col':
                c.set_editor_property('hidden_in_game', True)
                c.set_editor_property('cast_shadow', False)
            elif a['role'] in ('drone', 'camera'):           # invisible, query only: drone walls / the camera shell (S95)
                c.set_editor_property('hidden_in_game', True)
                c.set_editor_property('cast_shadow', False)
                c.set_collision_enabled(unreal.CollisionEnabled.QUERY_ONLY)
            elif a['role'] == 'visual':
                c.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
            else:
                c.set_editor_property('hidden_in_game', True)
                c.set_editor_property('cast_shadow', False)
                c.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
            result['actors'] += 1
        except Exception as e:
            result['errors'].append('%s: %s' % (a.get('label'), e))
    L = M.get('lights')
    if L and L.get('bakeSun'):
        # Nintendo's way (BP_EnvController 'StaticSunLight', 2026-10-28): a STATIC sun straight down, intensity 1, bounce x5, only for the bake -
        # static lights end up in the lightmaps and do not light anything in the game, where the map's own live sun does
        bs = lib.spawn_actor_from_object(unreal.DirectionalLight.static_class(), unreal.Vector(0, 0, 3000), unreal.Rotator(0, -90, 0))
        bs.set_actor_label('BakeSun')
        bc = bs.get_component_by_class(unreal.DirectionalLightComponent)
        bc.set_mobility(unreal.ComponentMobility.STATIC)
        bc.set_editor_property('intensity', 1.0)
        bc.set_editor_property('indirect_lighting_intensity', 5.0)
    if L and L.get('nintendoRig'):
        L = None                                  # the map's own sun / sky / fog (in its persistent level) light it: none of ours on top
    if L:
        sun = lib.spawn_actor_from_object(unreal.DirectionalLight.static_class(), unreal.Vector(0, 0, 3000), unreal.Rotator(0, L.get('sunPitch', -45), L.get('sunYaw', 40)))
        sun.set_actor_label('Sun')
        lc = sun.get_component_by_class(unreal.DirectionalLightComponent)
        # light bake (2026-10-28): a stationary sun bakes bounce light and soft shadows of the static ground into the lightmaps and still
        # casts live shadows of Pikmin and props; without the bake it stays movable (nothing baked)
        lc.set_mobility(unreal.ComponentMobility.STATIONARY if L.get('sunStationary') else unreal.ComponentMobility.MOVABLE)
        lc.set_editor_property('intensity', L.get('sunIntensity', 3.0))
        col = L.get('sunColor', [1.0, 0.95, 0.85])
        lc.set_editor_property('light_color', unreal.Color(int(col[0] * 255), int(col[1] * 255), int(col[2] * 255), 255))
        sky = lib.spawn_actor_from_object(unreal.SkyLight.static_class(), unreal.Vector(0, 0, 3000))
        sky.set_actor_label('SkyLight')
        sc = sky.get_component_by_class(unreal.SkyLightComponent)
        sc.set_mobility(unreal.ComponentMobility.MOVABLE)
        sc.set_editor_property('intensity', L.get('skyIntensity', 1.0))
    if L and L.get('fogDensity', 0) > 0:
        try:
            fog = lib.spawn_actor_from_object(unreal.ExponentialHeightFog.static_class(), unreal.Vector(0, 0, 0))
            fog.set_actor_label('Fog')
            fc = fog.get_component_by_class(unreal.ExponentialHeightFogComponent)
            fc.set_editor_property('fog_density', L['fogDensity'])
            fcol = L.get('fogColor', [0.8, 0.85, 0.9])
            fc.set_editor_property('fog_inscattering_color', unreal.LinearColor(fcol[0], fcol[1], fcol[2], 1.0))
        except Exception as e:
            result['errors'].append('fog: %s' % e)
    ok = unreal.EditorLoadingAndSavingUtils.save_map(lib.get_editor_world(), M['level'])
    if not ok:
        raise RuntimeError('save_map failed')
    result['levels'].append(M['level'])


for M in manifest_levels:
    try:
        build(M)
    except Exception as e:
        result['errors'].append('%s: %s\n%s' % (M.get('level'), e, traceback.format_exc()))
json.dump(result, open(manifest_path + '.result.json', 'w'), indent=1)
