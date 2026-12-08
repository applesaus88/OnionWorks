#!/usr/bin/env python3
"""Evaluate the skeletal animations dumped by bfresanim into per-frame local bone transforms.
usage: p3_anim_eval.py anims.json out_pose.json
Curve target offsets inside a bone-anim base block (Switch FSKA): 0x04/08/0C scale xyz, 0x10/14/18 translate xyz, 0x20/24/28 rotate xyz (Euler radians),
0x2C rotate w (quaternion mode). Channels without a curve keep the bone-anim's base value. Keyframes carry Hermite slopes (per frame)."""
import json, sys, bisect

TARGET = {0x04: ('s', 0), 0x08: ('s', 1), 0x0C: ('s', 2), 0x10: ('t', 0), 0x14: ('t', 1), 0x18: ('t', 2), 0x20: ('r', 0), 0x24: ('r', 1), 0x28: ('r', 2), 0x2C: ('r', 3)}


def hermite(kf, f):
    fr = [k['frame'] for k in kf]
    if f <= fr[0]:
        return kf[0]['value']['Value']
    if f >= fr[-1]:
        return kf[-1]['value']['Value']
    i = bisect.bisect_right(fr, f) - 1
    a, b = kf[i], kf[i + 1]
    d = b['frame'] - a['frame']
    u = (f - a['frame']) / d
    v0, v1 = a['value']['Value'], b['value']['Value']
    m0, m1 = a['value']['Out'] * d, b['value']['In'] * d
    return (2 * u**3 - 3 * u**2 + 1) * v0 + (u**3 - 2 * u**2 + u) * m0 + (-2 * u**3 + 3 * u**2) * v1 + (u**3 - u**2) * m1


def evaluate(path, out):
    j = json.load(open(path))
    skel = {b['name']: b for b in j['bones']}
    res = {'fps': 30, 'bones': [b['name'] for b in j['bones']], 'anims': {}}
    for a in j['anims']:
        n = int(round(a['frameCount']))
        bones = {}
        for ba in a['boneAnims']:
            base = ba['baseData']
            val = {'s': list(base['scale']), 't': list(base['pos']), 'r': list(base['rot'])}
            curves = {}
            for c in ba['curves']:
                tgt = TARGET.get(c['offset'])
                h = c['helper']
                if tgt is None or 'keyframes' not in h or not h['keyframes']:
                    continue
                curves[tgt] = h['keyframes']
            frames = []
            for f in range(n + 1):
                cur = {k: list(v) for k, v in val.items()}
                for (ch, idx), kf in curves.items():
                    cur[ch][idx] = hermite(kf, f)
                frames.append(cur['t'] + cur['r'][:3] + cur['s'])
            bones[ba['name']] = frames
        res['anims'][a['name']] = {'frames': n, 'loop': bool(a['loop']), 'bones': bones}
    json.dump(res, open(out, 'w'))
    return res


def evaluate_cli():
    pass


if __name__ == '__main__':
    r = evaluate(sys.argv[1], sys.argv[2])
    for k, v in r['anims'].items():
        print(k, v['frames'], 'loop' if v['loop'] else '', len(v['bones']), 'bones')
