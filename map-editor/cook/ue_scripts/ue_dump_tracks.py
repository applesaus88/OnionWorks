import unreal, json, sys
m = json.load(open(sys.argv[1])); res = {}
for a in m['assets']:
    anim = unreal.load_asset(a['asset'])
    res[a['asset']] = {}
    for b in a['bones']:
        res[a['asset']][b] = {}
        for t in a['times']:
            tr = unreal.AnimationLibrary.get_bone_pose_for_time(anim, b, t, False)
            res[a['asset']][b][str(t)] = {'loc': [tr.translation.x, tr.translation.y, tr.translation.z], 'rot': [tr.rotation.x, tr.rotation.y, tr.rotation.z, tr.rotation.w], 'scale': [tr.scale3d.x, tr.scale3d.y, tr.scale3d.z]}
# reference pose from the skeleton
sk = unreal.load_asset(m['skeleton'])
try:
    rp = {}
    for b in m['bones']:
        rp[b] = None
    res['skeleton_bones'] = [str(x) for x in unreal.AnimationLibrary.get_animation_track_names(unreal.load_asset(m['assets'][0]['asset']))][:40]
except Exception as e:
    res['skel_err'] = str(e)
json.dump(res, open(sys.argv[1] + '.result.json', 'w'), indent=1)
