"""Survey of the game's own maps: how high above the floor does each kind of object sit in the real levels? (the editor's 'correct height' per class)
Floor = the ground collision pieces (COL_*_G) of the map's sublevels; for every placed object the floor triangle under it nearest to its height is used."""
import json, math, struct
from collections import defaultdict
import numpy as np
from . import config, mapgeom as MG, gamemeshes as GM, gameindex as G

OUT = config.CACHE / 'height_survey.json'
_tri = {}


def tris(pkg):
    if pkg not in _tri:
        b = GM.mesh_binary(pkg)
        nv, nf = struct.unpack('<II', b[:8])
        v = np.frombuffer(b, '<f4', nv * 3, 8).reshape(nv, 3)
        f = np.frombuffer(b, '<u4', nf * 3, 8 + nv * 24 + nv * 8).reshape(nf, 3)
        _tri[pkg] = v[f].astype(np.float64)
    return _tri[pkg]


def floor_tris(map_id):
    parts = [p for p in MG.map_geometry(map_id) if p.get('kind') == 'collision' and p['mesh'].endswith('_G')]
    GM.export_glbs(sorted({p['mesh'] for p in parts}))
    out = []
    for p in parts:
        try:
            t = tris(p['mesh'])
        except Exception:
            continue
        M = np.array(p['m']).reshape(4, 4)
        w = (np.concatenate([t.reshape(-1, 3), np.ones((t.shape[0] * 3, 1))], 1) @ M.T)[:, :3].reshape(-1, 3, 3)
        out.append(w)
    return np.concatenate(out) if out else np.zeros((0, 3, 3))


def floor_at(T, x, y, near):
    if not len(T):
        return None
    ax, ay = T[:, 0, 0], T[:, 0, 1]
    d1x, d1y = T[:, 1, 0] - ax, T[:, 1, 1] - ay
    d2x, d2y = T[:, 2, 0] - ax, T[:, 2, 1] - ay
    det = d1x * d2y - d1y * d2x
    ok = np.abs(det) > 1e-9
    px, py = x - ax, y - ay
    with np.errstate(all='ignore'):
        a = (px * d2y - py * d2x) / det
        b = (d1x * py - d1y * px) / det
    hit = ok & (a >= -1e-6) & (b >= -1e-6) & (a + b <= 1 + 1e-6)
    if not hit.any():
        return None
    z = T[hit, 0, 2] + a[hit] * (T[hit, 1, 2] - T[hit, 0, 2]) + b[hit] * (T[hit, 2, 2] - T[hit, 0, 2])
    z = z[np.abs(z - near) < 600]
    if not len(z):
        return None
    below = z[z <= near + 60]
    return float(below.max()) if len(below) else float(z.min())


def survey(maps, log=print):
    per = defaultdict(list)
    avatar = []
    for m in maps:
        try:
            T = floor_tris(m)
        except Exception as ex:
            log('  %s: geometry failed (%s)' % (m, ex)); continue
        n = 0
        for p in G.load_placements(m):
            f = floor_at(T, p['pos'][0], p['pos'][1], p['pos'][2])
            if f is not None:
                per[p['cls'].split('/')[-1].split('.')[0]].append(round(p['pos'][2] - f, 1)); n += 1
        # the Captain's start sphere
        try:
            pl = config.MAPS_ROOT / m / 'Sublevels' / (m.split('/')[-1] + '_Player.umap.json')
            for e in json.load(open(pl))['exports']:
                if e['name'] == 'Sphere' and 'RelativeLocation' in (e.get('properties') or {}):
                    r = e['properties']['RelativeLocation']
                    f = floor_at(T, r['X'], r['Y'], r['Z'])
                    if f is not None:
                        avatar.append(round(r['Z'] - f, 1))
        except Exception:
            pass
        log('  %s: %d objects measured' % (m, n))
    res = {}
    for c, l in per.items():
        a = np.array(l)
        res[c] = {'n': len(l), 'median': float(np.median(a)), 'min': float(a.min()), 'max': float(a.max()), 'p10': float(np.percentile(a, 10)), 'p90': float(np.percentile(a, 90))}
    res['__avatar_sphere__'] = {'n': len(avatar), 'median': float(np.median(avatar)) if avatar else None, 'values': avatar[:40]}
    return res
