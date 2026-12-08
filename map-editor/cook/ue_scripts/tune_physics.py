# Runs inside the Unreal Editor commandlet: -run=PythonScript -Script="tune_physics.py <manifest.json>"
# manifest: {"physics_asset": path, "simulate": [bone name prefixes], "gravity": bool, "linear_damping", "angular_damping",
#            "drive_stiffness", "drive_damping", "swing", "twist"}
# Bodies on bones with a 'simulate' prefix: PhysicsType Simulated (the rest Kinematic: they follow the animation); every body ignores all
# collision (BodyCollision_Disabled).  Joints whose child bone simulates: a SLERP angular drive pulls the bone back to its modelled pose
# (spring + damper), cone / twist limits as given.
import unreal, sys, json, traceback

m = json.load(open(sys.argv[1]))
res = {'bodies': [], 'joints': [], 'errors': []}
try:
    pa = unreal.load_asset(m['physics_asset'].split('.')[0])
    base = pa.get_path_name()
    pre = tuple(m['simulate'])
    sim = set()
    for i in range(1000):
        b = unreal.find_object(None, '%s:SkeletalBodySetup_%d' % (base, i))
        if b is None:
            if i > 400: break
            continue
        bone = str(b.get_editor_property('bone_name'))
        s = bone.startswith(pre)
        b.set_editor_property('physics_type', unreal.PhysicsType.PHYS_TYPE_SIMULATED if s else unreal.PhysicsType.PHYS_TYPE_KINEMATIC)
        b.set_editor_property('collision_reponse', unreal.BodyCollisionResponse.BODY_COLLISION_DISABLED)
        if s:
            sim.add(bone)
            bi = b.get_editor_property('default_instance')
            bi.set_editor_property('enable_gravity', bool(m.get('gravity', False)))
            bi.set_editor_property('linear_damping', float(m.get('linear_damping', 1.0)))
            bi.set_editor_property('angular_damping', float(m.get('angular_damping', 1.0)))
            if m.get('never_sleep'):                    # physics bodies fall asleep when little moves them; a sleeping hair lock stays frozen
                bi.set_editor_property('sleep_family', unreal.SleepFamily.CUSTOM)
                bi.set_editor_property('custom_sleep_threshold_multiplier', 0.0001)
                bi.set_editor_property('start_awake', True)
            if m.get('solver_iterations'):
                bi.set_editor_property('position_solver_iteration_count', int(m['solver_iterations']))
                bi.set_editor_property('velocity_solver_iteration_count', max(1, int(m['solver_iterations']) // 4))
            b.set_editor_property('default_instance', bi)
        res['bodies'].append([bone, 'sim' if s else 'kin'])
    for i in (range(1000) if m.get('joints_in_python') else ()):      # UE 4.26 Python cannot reach PhysicsConstraintTemplate.DefaultInstance: joints are set in the cooked file (uasset-edit)
        c = unreal.find_object(None, '%s:PhysicsConstraintTemplate_%d' % (base, i))
        if c is None:
            if i > 400: break
            continue
        ci = c.get_editor_property('default_instance')
        b1 = str(ci.get_editor_property('constraint_bone1'))
        if b1 not in sim:
            res['joints'].append([b1, 'kept']); continue
        prof = ci.get_editor_property('profile_instance')
        cone = prof.get_editor_property('cone_limit')
        cone.set_editor_property('swing1_motion', unreal.AngularConstraintMotion.ACM_LIMITED)
        cone.set_editor_property('swing2_motion', unreal.AngularConstraintMotion.ACM_LIMITED)
        cone.set_editor_property('swing1_limit_degrees', float(m.get('swing', 45.0)))
        cone.set_editor_property('swing2_limit_degrees', float(m.get('swing', 45.0)))
        prof.set_editor_property('cone_limit', cone)
        tw = prof.get_editor_property('twist_limit')
        tw.set_editor_property('twist_motion', unreal.AngularConstraintMotion.ACM_LIMITED)
        tw.set_editor_property('twist_limit_degrees', float(m.get('twist', 10.0)))
        prof.set_editor_property('twist_limit', tw)
        ad = prof.get_editor_property('angular_drive')
        ad.set_editor_property('angular_drive_mode', unreal.AngularDriveMode.SLERP)
        sd = ad.get_editor_property('slerp_drive')
        sd.set_editor_property('enable_position_drive', True)
        sd.set_editor_property('enable_velocity_drive', True)
        sd.set_editor_property('stiffness', float(m.get('drive_stiffness', 1000.0)))
        sd.set_editor_property('damping', float(m.get('drive_damping', 50.0)))
        ad.set_editor_property('slerp_drive', sd)
        prof.set_editor_property('angular_drive', ad)
        ci.set_editor_property('profile_instance', prof)
        c.set_editor_property('default_instance', ci)
        res['joints'].append([b1, 'drive'])
    unreal.EditorAssetLibrary.save_asset(base.split('.')[0])
except Exception as e:
    res['errors'].append('%s\n%s' % (e, traceback.format_exc()))
json.dump(res, open(sys.argv[1] + '.result.json', 'w'), indent=1)
