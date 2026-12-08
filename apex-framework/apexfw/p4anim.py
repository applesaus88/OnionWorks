"""An animation for the Pikmin 4 Pikmin (the GAME skeleton /Game/Carrot4/Characters/Player/SKEL_chr_Player_00), cooked for a mod pak.

User 2026-10-18 "Make a new animation or grab it from pikmin 3": the Pikmin 3 clip `connect` (Yellow Pikmin holding hands on a wire).
Steps (every one checked, a mismatch stops the build):
  1. apexfw.p4retarget: the Pikmin 3 clip as Pikmin 4 local bone transforms
  2. Blender (tools/p3import/p4_skel_fbx.py): the game skeleton rebuilt from its reference pose in 5 part meshes + the animation FBX
  3. Unreal (ue_import_p4anim.py): the parts imported one after another into ONE skeleton at the game's path, so its bone ORDER is the game's
     (a cooked animation addresses bones by index), then the animation.  No montage asset (Unreal 4.26 Python cannot set its source): the
     runtime plays the sequence with the game's UAnimInstance::PlaySlotAnimationAsDynamicMontage on the slot DefaultSlot
  4. cook; the cooked skeleton is read back (tools/skeldump) and compared with the game's: names, parents, order, reference pose
  5. the imported animation's bone poses (Unreal's own reading) are compared with step 1
Only the animation goes into the mod: the game's own skeleton is used in the game.
  python3 -m apexfw.p4anim [clip]"""
import json, shutil, subprocess, sys
from pathlib import Path
import numpy as np
from . import p4retarget as RT

FW = Path(__file__).resolve().parent.parent
BLENDER = Path('/Applications/Blender.app/Contents/MacOS/Blender')
SKELDUMP = FW.parent / 'tools/skeldump/out/skeldump.dll'
LEGACY = FW.parent / 'work/legacy111/Carrot4'
SKEL_PKG = '/Game/Carrot4/Characters/Player/SKEL_chr_Player_00'
DEST = '/Game/Carrot4/Characters/Player/Apex'
PARTS = [                                               # bone order of SKEL_chr_Player_00 = these parts merged one after another (Unreal appends new bones in FBX order)
    ['root', 'X_j001', 'B_j000', 'H_j000', 'H_j001', 'H_j002', 'H_j003', 'RA_j000', 'LA_j000', 'LW_j000', 'RW_j000', 'T_j000', 'LL_j000', 'RL_j000'],
    ['root', 'X_j001', 'B_j000', 'H_j000', 'H_j001', 'F_j000', 'F_j001', 'F_j002', 'LF_j003', 'RF_j003'],
    ['root', 'X_j001', 'B_j000', 'RA_j000', 'RA_j001', 'RA_j002', 'LA_j000', 'LA_j001', 'LA_j002', 'H_j000', 'S_j000', 'S_j003_mouth', 'S_j004_eye'],
    ['root', 'X_j001', 'B_j000', 'S_j001', 'S_j002', 'H_j000', 'A_j000'],
    ['root', 'X_j001', 'B_j000', 'H_j000', 'F_j000', 'F_j003', 'F_j004', 'F_j005', 'T_j000', 'CL_j000', 'CL_j001'],
]


def _dn(*a):
    import os
    env = dict(os.environ, DOTNET_CLI_HOME='/tmp/dn', DOTNET_NOLOGO='1', DOTNET_SYSTEM_GLOBALIZATION_INVARIANT='1', LC_ALL='C')
    r = subprocess.run([str(FW.parent / 'tools/dotnet10/dotnet')] + [str(x) for x in a], capture_output=True, text=True, env=env)
    if r.returncode:
        raise RuntimeError('skeldump: ' + (r.stdout + r.stderr)[-400:])


def qang(a, b):
    """angle in degrees between two rotations (quaternions x y z w)"""
    d = abs(float(np.dot(np.array(a) / np.linalg.norm(a), np.array(b) / np.linalg.norm(b))))
    return float(np.degrees(2 * np.arccos(min(1.0, d))))


def build(clip='connect', asset='AS_Pikmin_ApexConnect', log=print):
    sys.path.insert(0, str(FW.parent / 'map-editor'))
    from backend import cookbridge as CB
    work = RT.P4W / ('build_' + clip); work.mkdir(parents=True, exist_ok=True)
    game = json.load(open(RT.SKEL))
    names = [b['name'] for b in game['bones']]
    order = []
    for p in PARTS:
        order += [b for b in p if b not in order]
    if order != names:
        raise RuntimeError('the part meshes do not rebuild the game bone order: %s' % order)
    r = RT.retarget(clip)
    log('  pikmin anim: %s retargeted (%d frames, %d bones)' % (clip, len(r['frames']), len(r['bones'])))
    job = {'skeleton': str(RT.SKEL), 'out': str(work), 'variant': {'mirror': [1, -1, 1]},
           'meshes': [{'name': 'SK_ApexPikminPart%d' % (i + 1), 'bones': p} for i, p in enumerate(PARTS)],
           'anims': [{'name': asset, 'clip': str(RT.P4W / (clip + '.json'))}]}
    (work / 'job.json').write_text(json.dumps(job))
    b = subprocess.run([str(BLENDER), '-b', '-P', str(FW / 'tools/p3import/p4_skel_fbx.py'), '--', str(work / 'job.json')], capture_output=True, text=True)
    if 'P4SKEL done' not in b.stdout:
        raise RuntimeError('blender: ' + (b.stdout + b.stderr)[-800:])
    probe_bones = ['root', 'B_j000', 'H_j000', 'H_j003', 'LA_j000', 'LA_j001', 'RA_j000', 'LL_j000', 'F_j001']
    probe_frames = [0, len(r['frames']) // 2]
    man = {'skeleton_path': SKEL_PKG, 'parts_dest': '/Game/Carrot4/Characters/Player',
           'parts': [{'name': m['name'], 'fbx': str(work / (m['name'] + '.fbx'))} for m in job['meshes']],
           'dest': DEST, 'anims': [{'name': asset, 'fbx': str(work / (asset + '.fbx')), 'montage': None, 'loop': r['loop']}],
           'probe': {'bones': probe_bones, 'frames': probe_frames}}
    res = CB.run_script('ue_import_p4anim.py', man, work, log, 'p4anim_' + clip)
    if res['errors']:
        raise RuntimeError('unreal: ' + res['errors'][0][:600])
    ai = res['anims'][asset]
    log('  pikmin anim: imported %s %.3f s, %d frames, %d tracks' % (asset, ai['length'], ai['frames'], len(ai['tracks'])))
    # 5. Unreal's reading of the animation = what the retarget asked for
    worst = (0.0, '')
    for bn in probe_bones:
        bi = names.index(bn)
        for f in probe_frames:
            t, q = ai['probe'][bn][str(f)]
            wt, wq, _ = r['frames'][f][bi]
            ang = qang(q, wq); dt = float(np.linalg.norm(np.array(t) - np.array(wt)))
            if max(ang, dt) > worst[0]:
                worst = (max(ang, dt), '%s frame %d: rotation off %.2f deg, position off %.3f (got %s %s, want %s %s)' % (bn, f, ang, dt, np.round(t, 3).tolist(), np.round(q, 3).tolist(), wt, wq))
    log('  pikmin anim: Unreal vs Pikmin 3 retarget over %d bones x %d frames: largest difference %.3f (%s)' % (len(probe_bones), len(probe_frames), worst[0], worst[1] if worst[0] > 0 else 'every probed value equal'))
    if worst[0] > 0.5:
        raise RuntimeError('the imported animation differs from the retarget: ' + worst[1])
    # 4. cook + the cooked skeleton = the game's
    CB.cook([str(CB.PROJECT_DIR / 'Content' / DEST[len('/Game/'):]), str(CB.PROJECT_DIR / 'Content/Carrot4/Characters/Player')], log, tag='cook_p4anim_' + clip)
    cooked = CB.COOKED
    _dn(SKELDUMP, cooked.parent, SKEL_PKG, work / 'cooked_skel.json')
    ck = json.load(open(work / 'cooked_skel.json'))
    bad = []
    for i, (cb, gb) in enumerate(zip(ck['bones'], game['bones'])):
        if cb['name'] != gb['name'] or cb['parent'] != gb['parent']:
            bad.append('%d: %s (parent %d) vs game %s (parent %d)' % (i, cb['name'], cb['parent'], gb['name'], gb['parent']))
        elif qang(cb['q'], gb['q']) > 0.2 or np.linalg.norm(np.array(cb['t']) - np.array(gb['t'])) > 0.01:
            bad.append('%d %s: reference pose differs (rot %.2f deg, pos %s vs %s)' % (i, gb['name'], qang(cb['q'], gb['q']), np.round(cb['t'], 3).tolist(), gb['t']))
    if len(ck['bones']) != len(game['bones']):
        bad.append('%d bones, the game has %d' % (len(ck['bones']), len(game['bones'])))
    if bad:
        raise RuntimeError('cooked skeleton differs from the game\'s SKEL_chr_Player_00: ' + '; '.join(bad[:5]))
    log('  pikmin anim: cooked skeleton = the game\'s (%d bones: names, parents, order, reference pose)' % len(ck['bones']))
    out = []
    for n in (asset,):
        for ext in ('.uasset', '.uexp'):
            f = cooked / (DEST[len('/Game/'):] + '/' + n + ext)
            if not f.exists():
                raise RuntimeError('not cooked: %s' % f)
            out.append(f)
    return {'files': out, 'rel': DEST[len('/Game/'):], 'asset': DEST + '/' + asset + '.' + asset}


if __name__ == '__main__':
    print(build(*(sys.argv[1:2] or ['connect'])))
