"""Own models from a parts folder (the Pikmin 3 library, imports/<source>/<model>/parts) placed into a project from the editor
(2026-11-10, Pikmin 3 library). The same records samples/own_models.py writes for scripted levels:

  meshes     assets/<id>.mesh      the editor's binary mesh (u32 nv, nf, f32 verts, normals, uvs, u32 faces); origin = the model's bottom centre
  textures   assets/tex/<id>.png   the part's colour picture (power-of-two size)
  materials  {id, base, params}    a COPY of a Pikmin 4 material with the picture in Diffuse_01 (+ flat Normal_01): no new shaders in the game

The files go straight into the project's folder; the json records are RETURNED, the open editor adds them to the project (its own save writes
project.json - an unsaved edit in the editor is never overwritten from here)."""
import io, json, re, struct
from pathlib import Path
import numpy as np
from . import config, project as P

BASE = '/Game/Carrot4/Objects/WorkObjects/PullNekko/MI_stg_PullNekko_BR01'      # a stage-object material with Diffuse_01 + Normal_01
# see-through parts (leaves, ferns, flowers): a copy of a Pikmin 4 leaf material - its parent (M_stg_Plants_Masked_00_Master) cuts out by the ALPHA
# of Diffuse_01 (measured 2026-11-10: the leaf's Diffuse has 46 % of its pixels below alpha 128, its Mask_01 is solid), two-sided, gentle wind
LEAF = '/Game/Carrot4/Terrain/Area/Area500/Plants/stg_Area500_LeopardPlant01/MI_stg_Area500_LeopardPlant01_Leaf'
LEAF_MASK = (175, 254, 0, 255)                                                   # the leaf's own Mask_01, averaged (its texture is laid out for the leaf)
CUTOUT = r'(?i)leaf|leaves|plant|grass|hair|feather|fur|wing|eye'                # parts whose picture transparency is real


def _safe(s, n=40):
    return re.sub(r'[^A-Za-z0-9]', '', s)[:n]


def _png(im, normal=False):
    w, h = im.size
    nw, nh = max(4, 1 << (w - 1).bit_length()), max(4, 1 << (h - 1).bit_length())
    if (nw, nh) != (w, h):
        im = im.resize((min(nw, 2048), min(nh, 2048)))
    out = io.BytesIO(); im.save(out, 'PNG')
    return out.getvalue(), im.size


def _cut_by_alpha(im):
    """the picture really is see-through (maps, 2026-11-10: ground / rock / wood pictures have alpha 255 everywhere, plants 10-80 % below 128)"""
    if im.mode not in ('RGBA', 'LA', 'P'):
        return False
    a = np.asarray(im.convert('RGBA'))[:, :, 3]
    return float((a < 128).mean()) > 0.02


def prepare(project, parts_dir: Path, key, prefix='om', origin=None, cut='names'):
    """the model's meshes / textures / materials for this project (files written now, records returned; the same key gives the same ids, so a
    second copy of a model reuses them). origin: the model point that becomes the object's position (None: its bottom centre); cut: how
    see-through parts are found ('names': part names like leaf / hair, 'alpha': the picture's own transparency).
    Returns {meshes, textures, materials, parts: [{mesh, material}], size, origin}"""
    from PIL import Image
    idx = json.loads((parts_dir / 'parts.json').read_text())
    z = np.load(parts_dir / 'parts.npz')
    parts = [dict(r, v=z['v%d' % r['k']].astype(np.float64), f=z['f%d' % r['k']], uv=z['uv%d' % r['k']]) for r in idx]
    allv = np.concatenate([p['v'] for p in parts])
    lo, hi = allv.min(0), allv.max(0)
    origin = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]) if origin is None else np.asarray(origin, np.float64)
    base = _safe(key, 24)
    pdir = config.project_dir(project)
    meshes, textures, materials, out = [], [], [], []
    flat_id = 't%sflatnormal' % prefix
    textures.append({'id': flat_id, 'name': 'flat normal', 'file': 'assets/tex/%s.png' % flat_id, 'w': 4, 'h': 4, 'srgb': False, 'normal': True, 'alpha': False})
    if not (pdir / textures[0]['file']).exists():
        P.write_file(project, textures[0]['file'], _png(Image.new('RGB', (4, 4), (128, 128, 255)))[0])
    leafmask = None
    by_tex = {}                                                  # picture file -> material ref (one picture + material per texture, not per part)
    for p in parts:
        vv = (p['v'] - origin).astype(np.float32)
        t = vv[p['f']]; fn = -np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])           # outward (the build's winding: cross points inward)
        nrm = np.zeros_like(vv)
        for k in range(3):
            np.add.at(nrm, p['f'][:, k], fn)
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
        mid = '%s_%s_%d' % (prefix, base, p['k'])
        f = 'assets/%s.mesh' % mid
        if not (pdir / f).exists():
            P.write_file(project, f, struct.pack('<II', len(vv), len(p['f'])) + vv.astype('<f4').tobytes() + nrm.astype('<f4').tobytes()
                         + p['uv'].astype('<f4').tobytes() + p['f'].astype('<u4').tobytes())
        meshes.append({'id': mid, 'name': ('%s %s' % (key, p['name']))[:60], 'verts': int(len(vv)), 'tris': int(len(p['f'])),
                       'index16': bool(len(vv) <= 65535), 'source': key})
        mat = None
        if p.get('tex') and p['tex'] in by_tex:
            mat = by_tex[p['tex']]
        elif p.get('tex'):
            im = Image.open(parts_dir / p['tex']); im.load()
            if cut == 'alpha':
                is_cut = _cut_by_alpha(im)
            else:
                is_cut = bool(re.search(CUTOUT, p['name'] + ' ' + p.get('texName', ''))) and im.mode in ('RGBA', 'LA', 'P')
            im = im.convert('RGBA' if is_cut else 'RGB')
            n = len(by_tex)
            tid = 't%s%s%d' % (prefix, _safe(key, 16), n)
            tf = 'assets/tex/%s.png' % tid
            data, size = _png(im)
            if not (pdir / tf).exists():
                P.write_file(project, tf, data)
            textures.append({'id': tid, 'name': ('%s %s' % (key, p.get('texName') or p['name']))[:40], 'file': tf, 'w': size[0], 'h': size[1], 'srgb': True,
                             'normal': False, 'alpha': is_cut})
            matid = 'm%s%s%d' % (prefix, _safe(key, 14), n)
            params = {'Diffuse_01': tid, 'Normal_01': flat_id}
            if is_cut:
                if leafmask is None:
                    leafmask = 't%sleafmask' % prefix
                    textures.append({'id': leafmask, 'name': 'leaf mask', 'file': 'assets/tex/%s.png' % leafmask, 'w': 4, 'h': 4, 'srgb': False, 'normal': False, 'alpha': False})
                    if not (pdir / textures[-1]['file']).exists():
                        P.write_file(project, textures[-1]['file'], _png(Image.new('RGBA', (4, 4), LEAF_MASK))[0])
                params['Mask_01'] = leafmask
            materials.append({'id': matid, 'name': ('%s %s' % (key, p.get('texName') or p['name']))[:40], 'base': LEAF if is_cut else BASE, 'params': params})
            mat = by_tex[p['tex']] = 'custom:' + matid
        out.append({'mesh': mid, 'material': mat, 'name': p['name']})
    return {'meshes': meshes, 'textures': textures, 'materials': materials, 'parts': out, 'size': (hi - lo).round(1).tolist(),
            'origin': origin.round(2).tolist()}


def entities(prep, pos, yaw=0.0, scale=1.0, label='own model', group='own models', coll='complex', extra=None):
    """the entities of one placed copy (one per part, they stay together: same position / turn / size)"""
    s = [float(scale)] * 3 if np.isscalar(scale) else [float(v) for v in scale]
    out = []
    for p in prep['parts']:
        props = {'collision': coll}
        if p['material']:
            props['material'] = p['material']
        props.update(extra or {})
        out.append({'id': P.new_id(), 'kind': 'mesh', 'meshId': p['mesh'], 'name': label, 'category': 'Mesh', **({'group': group} if group else {}),
                    'pos': [round(float(v), 1) for v in pos], 'yaw': round(float(yaw) % 360, 2), 'scale': [round(v, 4) for v in s], 'props': props})
    return out
