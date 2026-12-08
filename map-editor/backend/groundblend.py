"""Nintendo's ground blend (user 2026-10-29: "replace our thing with the exact nintendo blend method").

How Nintendo's ground is made (measured 2026-10-29 with tools/meshinfo on SM_stg_Area001_G_GroundM02 / M05 / M10, Area004 GroundM00):
  - one mesh, several sections, each with ONE two-texture material (M_stg_Ground_Layer_Soft_Opaque_00_Master: Diffuse_01 + Diffuse_02);
  - every vertex colour is RGB 255 and its ALPHA mixes the two textures (0 = Diffuse_01, 255 = Diffuse_02) - a border is never a cut, it is a
    soft mix over 40 - 280 cm (median about 1 m);
  - neighbouring sections chain their pairs (Ground60 = 05B + 18A next to Ground19 = 00A + 18A): at 84 of 92 points two sections share, both
    show the same texture, so the seam between two materials is invisible.

Ours the same way: every triangle gets the material of its two strongest paints (Nintendo's own material when it has exactly that pair of
textures, else a copy of a Soft ground material with the two textures set), and every corner's alpha is the second paint's share of the two -
from the paint blurred over the blend width, so a border mixes over about the width Nintendo's do. A triangle of one paint keeps that paint's
own material. No triangle is cut any more (that made the zigzags, spikes and square nubs)."""
import json, re
import numpy as np
from . import config, groundmat, modeltex as MT

DEFAULT_WIDTH = 0.8         # m: a border mixes over about this (Nintendo's: 0.4 - 2.8, median about 1)
SINGLE = 0.02               # a triangle whose second paint has less than this share at every corner is one paint


def settings(proj):
    g = ((proj.get('settings') or {}).get('groundBlend')) or {}
    return {'on': g.get('on', True) is not False, 'width': float(g.get('width', DEFAULT_WIDTH))}


def _mi_json(name):
    p = MT._mi_path(name)
    if not p:
        return None
    try:
        return json.load(open(p))
    except Exception:
        return None


def mi_params(name, depth=0):
    """{'tex': {param: '/Game/...T_x.T_x'}, 'scal': {param: value}} of a material instance, its own values first, then its parents'"""
    out = {'tex': {}, 'scal': {}}
    d = _mi_json(name)
    if not d or depth > 5:
        return out
    parent = None
    for e in d.get('exports', []):
        pr = e.get('properties') or {}
        for t in pr.get('TextureParameterValues') or []:
            if isinstance(t, dict) and (t.get('ParameterValue') or {}).get('object'):
                out['tex'].setdefault(t['ParameterInfo']['Name'], t['ParameterValue']['object'])
        for t in pr.get('ScalarParameterValues') or []:
            if isinstance(t, dict) and 'ParameterValue' in t:
                out['scal'].setdefault(t['ParameterInfo']['Name'], float(t['ParameterValue']))
        if isinstance(pr.get('Parent'), dict) and pr['Parent'].get('object'):
            parent = pr['Parent']['object'].split('.')[-1]
    if parent and parent.startswith('MI_'):
        up = mi_params(parent, depth + 1)
        for k in ('tex', 'scal'):
            for a, b in up[k].items():
                out[k].setdefault(a, b)
    return out


def own_params(name):
    """the parameters written in this instance itself (only those can be changed in a copy)"""
    d = _mi_json(name) or {}
    tex, scal = set(), set()
    for e in d.get('exports', []):
        pr = e.get('properties') or {}
        tex |= {t['ParameterInfo']['Name'] for t in pr.get('TextureParameterValues') or [] if isinstance(t, dict)}
        scal |= {t['ParameterInfo']['Name'] for t in pr.get('ScalarParameterValues') or [] if isinstance(t, dict)}
    return tex, scal


def layer_slots(tl):
    """per paint (terrain_layer's (material package, vertex colour)): {'mi', 'slot', 'D', 'N', 'rmin', 'rmax'} of the texture it shows, or None
    (a one-texture material: it cannot be mixed)"""
    out = []
    for ref, col in tl:
        name = (ref or '').split('.')[-1].split('/')[-1]
        if not name or (ref or '').startswith('custom:') or not groundmat.draws(name):
            out.append(None); continue
        slot = 2 if (col and col[3] > 0.5) else 1
        p = mi_params(name)
        D, N = p['tex'].get('Diffuse_%02d' % slot), p['tex'].get('Normal_%02d' % slot)
        if not D:
            out.append(None); continue
        out.append({'mi': name, 'slot': slot, 'D': D, 'N': N, 'rmin': p['scal'].get('Remap_%02d_RoughnessMin' % slot), 'rmax': p['scal'].get('Remap_%02d_RoughnessMax' % slot)})
    return out


_pairs_index = None


def nintendo_pairs():
    """{(texture 1, texture 2): MI name} of Nintendo's Soft ground materials (their own pairs are used as they are)"""
    global _pairs_index
    if _pairs_index is None:
        _pairs_index = {}
        for n, t in groundmat.soft_materials().items():
            if '1' in t and '2' in t:
                _pairs_index.setdefault((t['1'], t['2']), n)
    return _pairs_index


def pair_material(mod, la, lb, slots):
    """(material package, slot of la, slot of lb, copy spec or None) for a triangle mixing paints la and lb"""
    A, B = slots[la], slots[lb]
    Da, Db = A['D'].split('.')[0], B['D'].split('.')[0]
    idx = nintendo_pairs()
    if (Da, Db) in idx:
        return groundmat.package(idx[(Da, Db)]), 1, 2, None
    if (Db, Da) in idx:
        return groundmat.package(idx[(Db, Da)]), 2, 1, None
    new = 'MI_GB_%d_%d' % (la, lb)
    pkg = '/Game/Carrot4/Maps/Custom/%s/Mat/%s' % (mod, new)
    return pkg + '.' + new, 1, 2, {'name': new, 'pkg': pkg, 'base': A['mi'], 'a': A, 'b': B}


def blend_weights(raw, cell, width_m):
    """the paint (n x n x 8, 0..255) blurred so a hard border mixes over about width_m (10 - 90 %), every point summing to 1"""
    from scipy import ndimage
    W = np.asarray(raw, np.float64)
    sigma = max(width_m * 100.0 / 2.56 / cell, 0.0)
    if sigma > 0.2:
        W = ndimage.gaussian_filter(W, (sigma, sigma, 0), mode='nearest')
    S = W.sum(2, keepdims=True)
    return W / np.maximum(S, 1e-9)


def face_pairs(Wf):
    """per triangle (its corners' blend weights Wf: T x 3 x 8): (strongest paint, second paint or -1 when it is one paint)"""
    tot = Wf.sum(1)
    order = np.argsort(-tot, axis=1)
    a, b = order[:, 0], order[:, 1]
    share = Wf[np.arange(len(Wf))[:, None], np.arange(3)[None, :], b[:, None]] / np.maximum(
        Wf[np.arange(len(Wf))[:, None], np.arange(3)[None, :], a[:, None]] + Wf[np.arange(len(Wf))[:, None], np.arange(3)[None, :], b[:, None]], 1e-9)
    b = np.where(share.max(1) < SINGLE, -1, b)
    return a, b


def map_faces(h, holes=None):
    """every triangle of the map with the build's cut (meshio.best_diagonal): T x 3 grid ids"""
    from . import meshio
    n = h.shape[0]; idx = np.arange(n * n).reshape(n, n)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    alt = meshio.best_diagonal(h)
    keep = np.ones(alt.shape, bool) if holes is None else (np.asarray(holes)[:-1, :-1] == 0)
    T1 = np.where(alt[..., None], np.stack([a, c, d], -1), np.stack([a, c, b], -1))[keep]
    T2 = np.where(alt[..., None], np.stack([a, d, b], -1), np.stack([b, c, d], -1))[keep]
    return np.concatenate([T1, T2])


def shown_weights(W, h, holes=None):
    """the weights every point SHOWS, the same in each triangle around it (user 2026-10-29 screenshot: faint triangles - a point with bed soil,
    lawn and mud was shown as soil + lawn by one triangle and soil + mud by the next): only the paints all its triangles' pairs have are kept
    (one pair everywhere: both; soil + lawn next to soil + mud: pure soil - Nintendo's sections meet the same way, on the texture both share);
    pairs with nothing in common: the strongest paint. n x n x 8, summing to 1"""
    n = h.shape[0]; W8 = np.asarray(W).reshape(n * n, -1); K = W8.shape[1]
    F = map_faces(h, holes)
    pa, pb = face_pairs(W8[F])
    allow = np.ones((n * n, K), bool)
    tri_set = np.zeros((len(F), K), bool); tri_set[np.arange(len(F)), pa] = True
    m = pb >= 0; tri_set[np.arange(len(F))[m], pb[m]] = True
    for k in range(3):
        np.logical_and.at(allow, F[:, k], tri_set)
    touched = np.zeros(n * n, bool); touched[F.ravel()] = True
    allow[~touched] = True
    Ws = np.where(allow, W8, 0.0)
    empty = Ws.sum(1) <= 1e-9
    if empty.any():
        best = np.argmax(W8[empty], 1); Ws[empty] = 0; Ws[np.where(empty)[0], best] = 1.0
    Ws = Ws / np.maximum(Ws.sum(1, keepdims=True), 1e-9)
    return Ws.reshape(np.asarray(W).shape)


def post_cook(proj, mod, stage, work, log, copies):
    """write the pair copies (Soft ground material instances with the two paints' textures and roughness in slots 1 and 2)"""
    if not copies:
        return
    from . import treasures
    for c in copies.values():
        base_pkg = groundmat.package(c['base']).split('.')[0]
        base_name = base_pkg.split('/')[-1]
        src = config.LEGACY / 'Carrot4/Content' / (base_pkg[len('/Game/'):] + '.uasset')
        dst = stage / 'Carrot4/Content' / (c['pkg'][len('/Game/'):] + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        own_tex, own_scal = own_params(c['base'])
        ops = [{'op': 'rename_package', 'from': base_pkg, 'to': c['pkg']}, {'op': 'rename_package', 'from': base_name, 'to': c['name']}]
        for slot, L in ((1, c['a']), (2, c['b'])):
            for kind, key in (('Diffuse', 'D'), ('Normal', 'N')):
                pn = '%s_%02d' % (kind, slot)
                if L.get(key) and pn in own_tex:
                    pkg, obj = L[key].split('.')[0], L[key].split('.')[-1]
                    ops.append({'op': 'set_tex_param', 'export': c['name'], 'name': pn, 'package': pkg, 'object': obj, 'class_package': '/Script/Engine', 'class': 'Texture2D'})
            for key, pn in (('rmin', 'Remap_%02d_RoughnessMin' % slot), ('rmax', 'Remap_%02d_RoughnessMax' % slot)):
                if L.get(key) is not None and pn in own_scal:
                    ops.append({'op': 'set_scalar_param', 'export': c['name'], 'name': pn, 'value': float(L[key])})
        treasures.uasset_edit(src, dst, ops, work / ('gb_' + c['name']))
    log('  ground blend: %d pair materials written (copies of Nintendo ground materials with two of your paints)' % len(copies))
