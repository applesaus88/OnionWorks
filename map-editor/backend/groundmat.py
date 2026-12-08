"""Which game materials the game draws on your own ground, and the twin the build uses for the others (S77).

In the game (user screenshots 2026-10-23) only the ground layers with a 'Soft' ground material showed on our terrain (M_stg_Ground_Layer_Soft_Opaque_00_Master:
the game's own walkable ground, Grounds/Bases MI_stg_*_G_Ground*). Layers with object materials (sand hills, canyon rock, castle walls, cliffs:
M_stg_Ground_Layer_Opaque / Wall / Background masters, nearly all with the Nintendo flag bC4MaterialParam11 and a dither opacity mask) were not drawn,
also with the game's vertex colours (S75) - while the same materials on the game's own (small) prop meshes are. So a layer whose material is not
a Soft ground material is built with its twin: a Soft ground material with the same texture (dry sand -> MI_stg_Area003_G_Ground22), else the one
whose texture is closest in colour, preferring the same area. The vertex alpha (geometry.section_color) shows the twin's slot with that texture."""
import json, re
from . import config, modeltex as MT

SOFT = ('M_stg_Ground_Layer_Soft_Opaque_00_Master', 'M_stg_Ground_Soft_Opaque_00_Master')
_soft = None
_twins = None


def _name(ref):
    return (ref or '').split('.')[-1].split('/')[-1]


def _parent(mi):
    p = MT._mi_path(mi)
    if not p:
        return None
    try:
        d = json.load(open(p))
    except Exception:
        return None
    for e in d.get('exports', []):
        pa = (e.get('properties') or {}).get('Parent')
        if isinstance(pa, dict) and pa.get('object'):
            return pa['object'].split('.')[-1]
    return None


def master(mi):
    n = _name(mi)
    for _ in range(6):
        p = _parent(n)
        if not p:
            return n if n.startswith('M_') else None
        n = p
    return n


def draws(mi):
    """True when the game draws this material on our own ground meshes"""
    return master(mi) in SOFT


def package(mi):
    """'/Game/.../MI_x.MI_x' of a game material instance"""
    p = MT._mi_path(_name(mi))
    if not p:
        return None
    rel = str(p).split('/Carrot4/Content/', 1)[1][:-len('.uasset.json')]
    return '/Game/' + rel + '.' + rel.split('/')[-1]


def soft_materials():
    """{MI name: {slot: texture package}} of every Soft ground material with tiling textures (Grounds/Bases, Grounds/SandCastles; Hills hold
    one model's texture sheet); one pass over the material files, cached"""
    global _soft
    if _soft is not None:
        return _soft
    cp = config.CACHE / 'ground_soft.json'
    if cp.exists():
        _soft = json.load(open(cp))
        return _soft
    par, tex = {}, {}
    for n, p in MT._material_index().items():
        if not n.startswith('MI_'):
            continue
        try:
            d = json.load(open(p))
        except Exception:
            continue
        for e in d.get('exports', []):
            pr = e.get('properties') or {}
            pa = pr.get('Parent')
            if not isinstance(pa, dict) or not pa.get('object'):
                continue
            par[n] = pa['object'].split('.')[-1]
            if re.search(r'/Grounds/(Bases|SandCastles)/', str(p)) and not re.search(r'_LOD\d$|_Far$', n):
                tex[n] = {t['ParameterInfo']['Name'][-1]: t['ParameterValue']['object'].split('.')[0] for t in pr.get('TextureParameterValues') or []
                          if isinstance(t, dict) and t['ParameterInfo']['Name'] in ('Diffuse_01', 'Diffuse_02') and (t.get('ParameterValue') or {}).get('object')}
            break
    def top(n):
        for _ in range(8):
            if n not in par:
                return n
            n = par[n]
        return n
    _soft = {n: t for n, t in tex.items() if t and top(n) in SOFT}
    config.CACHE.mkdir(exist_ok=True)
    json.dump(_soft, open(cp, 'w'))
    return _soft


def ground_texture(ref):
    """the texture the game shows on your ground for a layer's game material (the twin's slot): for the editor's preview"""
    n, slot = twin(ref)
    if not n:
        return None
    t = soft_materials().get(n, {})
    return t.get(str(slot)) or MT.ground_texture(n)


def _look(tex):
    """[r, g, b, contrast] of a texture's visible pixels (cut-out pictures: the transparent part is left out)"""
    from PIL import Image
    p = MT.tex_path(tex.split('/')[-1])
    if not p.exists():
        return None
    try:
        im = Image.open(p).convert('RGBA').resize((32, 32))
    except Exception:
        return None
    px = [c for c in im.getdata() if c[3] > 128 and sum(c[:3]) > 30] or list(im.getdata())
    mean = [sum(c[i] for c in px) / len(px) for i in range(3)]
    lum = [0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2] for c in px]
    ml = sum(lum) / len(lum)
    return mean + [(sum((v - ml) ** 2 for v in lum) / len(lum)) ** 0.5]


def _area(n):
    m = re.search(r'Area\d+', n)
    return m.group(0) if m else ''


def twin(mi):
    """(twin MI name, slot 1|2) the build uses on your ground for a game material; (mi, its main slot) when the game draws it as it is"""
    global _twins
    n = _name(mi)
    if not n or not MT._mi_path(n):                                  # own (custom:) or unknown material: nothing to swap
        return None, 1
    if draws(n):
        return n, MT.main_layer(n)
    if _twins is None:
        cp = config.CACHE / 'ground_twins.json'
        _twins = json.load(open(cp)) if cp.exists() else {}
    if n in _twins:
        return tuple(_twins[n])
    tx = MT._layer_textures(n)
    main = (tx.get('Diffuse_%02d' % MT.main_layer(n)) if tx else MT.color_texture(n)) or ''
    soft = soft_materials()
    same = sorted(((s, int(k)) for s, t in soft.items() for k, v in t.items() if v == main), key=lambda x: (_area(x[0]) != _area(n), x[0]))
    if same:
        got = same[0]
    else:                                                                        # nearest colour: the textures are converted once (cache/tex)
        MT.export_textures([main] + sorted({v for t in soft.values() for v in t.values()}))
        want = _look(main)
        best = None
        if want is not None:
            for s, t in soft.items():
                for k, v in t.items():
                    c = _look(v)
                    if c is None:
                        continue
                    d = sum((a - b) ** 2 for a, b in zip(c[:3], want[:3])) ** 0.5 + 1.5 * abs(c[3] - want[3]) + (0 if _area(s) == _area(n) else 25)
                    if best is None or d < best[0]:
                        best = (d, s, int(k))
        got = (best[1], best[2]) if best else ('MI_stg_Area003_G_Ground65', 2)
    _twins[n] = list(got)
    config.CACHE.mkdir(exist_ok=True)
    json.dump(_twins, open(config.CACHE / 'ground_twins.json', 'w'), indent=1)
    return got
