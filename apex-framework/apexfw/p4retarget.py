"""Pikmin 3 Pikmin clip -> the Pikmin 4 Pikmin skeleton (SKEL_chr_Player_00), as Unreal local bone transforms per frame.

User 2026-10-18 ("they have a pose" / "Make a new animation or grab it from pikmin 3"): the Yellow Pikmin on the wire hold hands like in
Pikmin 3. Pikmin 3 plays the clip `connect` (player/pikminAll.szs, 40 frames, loop) on them; Pikmin 4 has no such clip.

Both skeletons stand in the same rest pose (body up, arms straight out to the sides, legs down), so each Pikmin 3 bone's WORLD rotation
change from its rest pose is applied to the matching Pikmin 4 bone (axes: Pikmin 3 x left / y up / z forward -> Pikmin 4 component space
X left / Y forward / Z up).  Bones without a Pikmin 3 partner keep their rest pose relative to their parent.  The Pikmin 3 arm stretch
(hand scale x 1.7) moves the Pikmin 4 forearm / hand joints outwards instead of scaling (no scale tracks: Unreal's non-uniform scale on a
bone chain shears).

  python3 -m apexfw.p4retarget [clip] -> work/_p4_pikmin/<clip>.json  {bones: [names in skeleton order], fps, frames: [[ [t3, q4(xyzw), s3] per bone ]]}"""
import json, math, sys
from pathlib import Path
import numpy as np

FW = Path(__file__).resolve().parent.parent
P3W = FW / 'work/_p3_pikminAll'
P4W = FW / 'work/_p4_pikmin'
SKEL = P4W / 'SKEL_chr_Player_00.json'
MAP = {'sebonjnt': 'B_j000', 'headjnt': 'H_j000', 'happajnt1': 'H_j001', 'happajnt2': 'H_j002', 'happajnt3': 'H_j003',
       'lhandjnt': 'LA_j000', 'rhandjnt': 'RA_j000', 'llegjnt': 'LL_j000', 'rlegjnt': 'RL_j000'}
STRETCH = {'lhandjnt': ('LA_j001', 'LA_j002'), 'rhandjnt': ('RA_j001', 'RA_j002')}
A = np.array([[1.0, 0, 0], [0, 0, 1], [0, 1, 0]])          # Pikmin 3 (x left, y up, z forward) -> Pikmin 4 component (X left, Y forward, Z up)


def qmat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def matq(m):
    """rotation matrix -> quaternion x y z w (w >= 0)"""
    t = np.trace(m)
    if t > 0:
        s = math.sqrt(t + 1.0) * 2; w = 0.25 * s
        x = (m[2, 1] - m[1, 2]) / s; y = (m[0, 2] - m[2, 0]) / s; z = (m[1, 0] - m[0, 1]) / s
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2; w = (m[2, 1] - m[1, 2]) / s
        x = 0.25 * s; y = (m[0, 1] + m[1, 0]) / s; z = (m[0, 2] + m[2, 0]) / s
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2; w = (m[0, 2] - m[2, 0]) / s
        x = (m[0, 1] + m[1, 0]) / s; y = 0.25 * s; z = (m[1, 2] + m[2, 1]) / s
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2; w = (m[1, 0] - m[0, 1]) / s
        x = (m[0, 2] + m[2, 0]) / s; y = (m[1, 2] + m[2, 1]) / s; z = 0.25 * s
    q = np.array([x, y, z, w]); q /= np.linalg.norm(q)
    return q if q[3] >= 0 else -q


def _rx(a): c, s = math.cos(a), math.sin(a); return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
def _ry(a): c, s = math.cos(a), math.sin(a); return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
def _rz(a): c, s = math.cos(a), math.sin(a); return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def p3_worlds(bones, local_rot):
    """world rotation (no scale) of every Pikmin 3 bone from local Euler XYZ rotations"""
    W = []
    for i, b in enumerate(bones):
        r = local_rot[i]
        R = _rz(r[2]) @ _ry(r[1]) @ _rx(r[0])
        W.append(R if b['parent'] < 0 else W[b['parent']] @ R)
    return W


def p4_rest(sk):
    """local (R, t) and component-space rotations of the Pikmin 4 reference pose"""
    L = [(qmat(b['q']), np.array(b['t'], float)) for b in sk['bones']]
    W = []
    for i, b in enumerate(sk['bones']):
        W.append(L[i][0] if b['parent'] < 0 else W[b['parent']] @ L[i][0])
    return L, W


def retarget(clip='connect'):
    g = json.load(open(P3W / 'geo.json')); pose = json.load(open(P3W / 'pose.json'))
    sk = json.load(open(SKEL))
    B3 = g['bones']; n3 = {b['name']: i for i, b in enumerate(B3)}
    B4 = sk['bones']; n4 = {b['name']: i for i, b in enumerate(B4)}
    ad = pose['anims'][clip]
    rest3 = p3_worlds(B3, [b['rot'][:3] for b in B3])
    L4, rest4 = p4_rest(sk)
    frames = []
    for f in range(ad['frames'] + 1):
        rot3, sx = [], {}
        for i, b in enumerate(B3):
            fr = ad['bones'].get(b['name'])
            v = fr[min(f, len(fr) - 1)] if fr else None
            rot3.append(v[3:6] if v else b['rot'][:3])
            if v and b['name'] in STRETCH:
                sx[b['name']] = float(v[6])
        W3 = p3_worlds(B3, rot3)
        W4 = [None] * len(B4); out = []
        for i, b in enumerate(B4):
            p = b['parent']
            src = next((k for k, v in MAP.items() if v == b['name']), None)
            if src is not None:
                D = W3[n3[src]] @ rest3[n3[src]].T                    # Pikmin 3 world change of the partner bone
                W4[i] = (A @ D @ A.T) @ rest4[i]
            else:
                W4[i] = (W4[p] if p >= 0 else np.eye(3)) @ L4[i][0]
            Rl = W4[i] if p < 0 else W4[p].T @ W4[i]
            t = L4[i][1].copy()
            for s3, kids in STRETCH.items():
                if b['name'] in kids and s3 in sx:
                    t = t * sx[s3]
            out.append([t.round(5).tolist(), matq(Rl).round(6).tolist(), [1.0, 1.0, 1.0]])
        frames.append(out)
    res = {'clip': clip, 'source': 'Pikmin 3 player/pikminAll.szs clip %s (%d frames, loop %s)' % (clip, ad['frames'], ad['loop']),
           'bones': [b['name'] for b in B4], 'parents': [b['parent'] for b in B4], 'fps': 30, 'loop': bool(ad['loop']), 'frames': frames}
    P4W.mkdir(parents=True, exist_ok=True)
    (P4W / (clip + '.json')).write_text(json.dumps(res))
    return res


def component(res, f):
    """component-space positions of every bone at frame f (for checks)"""
    P, R = [], []
    for i, (t, q, s) in enumerate(res['frames'][f]):
        p = res['parents'][i]
        if p < 0:
            R.append(qmat(q)); P.append(np.array(t))
        else:
            R.append(R[p] @ qmat(q)); P.append(P[p] + R[p] @ np.array(t))
    return np.array(P), R


if __name__ == '__main__':
    r = retarget(sys.argv[1] if len(sys.argv) > 1 else 'connect')
    P, _ = component(r, 0)
    for nm in ('B_j000', 'H_j000', 'H_j003', 'LA_j000', 'LA_j002', 'RA_j002', 'LL_j000'):
        print('%-8s frame 0 at %s' % (nm, np.round(P[r['bones'].index(nm)], 2)))
    print('%d frames -> %s' % (len(r['frames']), P4W / (r['clip'] + '.json')))
