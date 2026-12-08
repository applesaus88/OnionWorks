# Unreal commandlet script: evaluate bone poses of imported AnimSequences (component space) for given bones/times
import unreal, json, sys
m = json.load(open(sys.argv[1])); res = {}
chain = m['chain']       # bone -> parent name or None
def comp_pos(anim, bone, t):
    p = unreal.Vector(0, 0, 0); b = bone
    while b:
        tr = unreal.AnimationLibrary.get_bone_pose_for_time(anim, b, t, False)
        p = tr.transform_location(p); b = chain.get(b)
    return [p.x, p.y, p.z]
for a in m['checks']:
    anim = unreal.load_asset(a['asset'])
    res[a['asset']] = {b: {str(t): comp_pos(anim, b, t) for t in a['times']} for b in a['bones']}
json.dump(res, open(sys.argv[1] + '.result.json', 'w'), indent=1)
