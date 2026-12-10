"""Skins for cloned creatures (free-rein project 2026-11-21, user: "Do all the new enemies also have a different model/texture/colours"):
a clone keeps its base creature's model, but its mesh slots wear copies of the base materials whose Diffuse_01 is a RECOLOURED copy of the base
texture. The base texture is read from the game's cooked files (Pikmin 4 1.1.1 textures are stored linear, mip 0 in the .ubulk: PF_DXT1/5,
BC5, BC7 decoded with texture2ddecoder), recoloured here, imported as a project texture (textures.pre_cook / post_cook make the material copies),
and the clone class gets OverrideMaterials (enemies.py, e['skin']). How it looks in the game: game-unchecked until someone looks.
apply(project_name, proj): every clone in proj['enemies'] whose id is in SKINS gets its skin."""
import io, struct
import numpy as np
import texture2ddecoder as t2d
from PIL import Image
from . import config, project as P

L = config.LEGACY / 'Carrot4/Content/Carrot4/Characters/Teki'
GLASS = '/Game/Carrot4/Characters/Common/MI_chr_TekiGlass_M00_LODAll'
# the mesh slots of each base (read from the cooked SK_chr_*_00 meshes, 2026-11-21): (material instance, texture key or None = keep)
SLOTS = {
    'Chappy': [('Chappy/MI_chr_Chappy_00_M00', 'T00'), (None, None), ('Chappy/MI_chr_Chappy_00_M02', 'T00'), ('Chappy/MI_chr_Chappy_00_M00_LOD1', 'T00'),
               ('Chappy/MI_chr_Chappy_00_M00_LOD2', 'T00'), ('Chappy/MI_chr_Chappy_00_M02_LOD1', 'T00'), ('Chappy/MI_chr_Chappy_00_M02_LOD2', 'T00')],
    'Kochappy': [('Kochappy/MI_chr_Kochappy_00_M00', 'T00'), (None, None), ('Kochappy/MI_chr_Kochappy_00_M00_LOD2', 'T00')],
    'Kogani': [('Kogani/MI_chr_Kogani_00_M00', 'T00'), ('Kogani/MI_chr_Kogani_00_M00', 'T00'), ('Kogani/MI_chr_Kogani_00_M02', 'T01'), ('Kogani/MI_chr_Kogani_00_M02', 'T01'),
               ('Kogani/MI_chr_Kogani_00_M00_LOD2', 'T00'), ('Kogani/MI_chr_Kogani_00_M00_LOD2', 'T00'), ('Kogani/MI_chr_Kogani_00_M02_LOD2', 'T01'), ('Kogani/MI_chr_Kogani_00_M02_LOD2', 'T01')],
    'Nomi': [('Nomi/MI_chr_Nomi_00_M00', 'T00'), ('Nomi/MI_chr_Nomi_00_M00_LOD1', 'T00'), ('Nomi/MI_chr_Nomi_00_M00_LOD2', 'T00')],
}
TEX = {('Chappy', 'T00'): 'Chappy/T_chr_Chappy_00_T00_D', ('Kochappy', 'T00'): 'Kochappy/T_chr_Kochappy_00_T00_D', ('Kogani', 'T00'): 'Kogani/T_chr_Kogani_00_T00_D',
       ('Kogani', 'T01'): 'Kogani/T_chr_Kogani_00_T01_D', ('Nomi', 'T00'): 'Nomi/T_chr_Nomi_00_T00_D'}


def _find(stem):
    """a cooked file under Characters (any folder) -> its path relative to Characters/Teki or the /Game path for files elsewhere"""
    root = config.LEGACY.joinpath('Carrot4/Content/Carrot4/Characters')
    hits = sorted(root.rglob(stem + '.uasset'))
    if not hits:                                          # the game's file names are not always cased like their references (MI_chr_Nightkochappy_00_M00)
        global _ALL
        if _ALL is None:
            _ALL = {p.stem.lower(): p for p in root.rglob('*.uasset')}
        h = _ALL.get(stem.lower())
        hits = [h] if h else []
    return hits[0] if hits else None


_ALL = None


def auto_slots(spec):
    """the mesh slots of any creature, read from its cooked skeletal mesh (2026-11-21): spec 'Dir' or 'Dir/Name' (SK_chr_<Name>_00 in Teki/<Dir>).
    The mesh's material list is a run of package indices (40 bytes apart) in the .uexp; each slot's material instance and the diffuse texture
    (its first Texture2D import ending in _D) are looked up. Returns (slots, tex): slots = [(material path, texture key or None)], tex = {key: rel}.
    Matches the hand-made tables (Chappy, Kogani ...)."""
    import struct
    from p4kit.uasset import Package
    d, nm = spec.split('/') if '/' in spec else (spec, spec)
    sk = L / d / ('SK_chr_%s_00.uasset' % nm)
    pkg = Package.load(sk)
    mats = {-(i + 1): str(im.get('name')) for i, im in enumerate(pkg.imports) if str(im.get('class_name', '')) in ('MaterialInstanceConstant', 'Material')}
    data = sk.with_suffix('.uexp').read_bytes()
    order, last = [], None
    for off in range(0, len(data) - 4):
        v = struct.unpack_from('<i', data, off)[0]
        if v in mats and (last is None or off - last == 40):
            order.append(mats[v]); last = off
        elif v in mats and order:
            break
    slots, tex = [], {}
    for mi in order:
        f = _find(mi)
        if f is None:
            raise ValueError('%s: material %s not found' % (spec, mi))
        rel = f.relative_to(L) if L in f.parents else None
        if rel is None:                                   # a shared material (glass, common): kept as it is
            slots.append(('/Game/' + f.relative_to(config.LEGACY / 'Carrot4/Content').as_posix().replace('.uasset', ''), None)); continue
        tx = [str(im.get('name')) for im in Package.load(f).imports if str(im.get('class_name', '')) == 'Texture2D' and str(im.get('name', '')).endswith('_D')]
        tf = _find(tx[0]) if tx else None
        if tf is None or L not in tf.parents:
            slots.append(('/Game/' + f.relative_to(config.LEGACY / 'Carrot4/Content').as_posix().replace('.uasset', ''), None)); continue
        key = tf.stem
        tex[key] = tf.relative_to(L).as_posix().replace('.uasset', '')
        slots.append((rel.as_posix().replace('.uasset', ''), key))      # as_posix: '/' on Windows too (2026-12-09)
    return slots, tex


def decode(rel):
    """a cooked Pikmin 4 texture (linear, mip 0 in the .ubulk): PF_DXT1 / PF_DXT5 / PF_BC5 / PF_BC7"""
    ue = (L / (rel + '.uexp')).read_bytes(); i = ue.find(b'PF_')
    n = struct.unpack_from('<i', ue, i - 4)[0]; pf = ue[i:i + n - 1].decode()
    w, h = struct.unpack_from('<ii', ue, i - 16)
    d = (L / (rel + '.ubulk')).read_bytes()
    fn = {'PF_DXT1': t2d.decode_bc1, 'PF_DXT5': t2d.decode_bc3, 'PF_BC5': t2d.decode_bc5, 'PF_BC7': t2d.decode_bc7}[pf]
    return Image.frombytes('RGBA', (w, h), fn(d, w, h), 'raw', 'BGRA'), pf

def hsv_shift(im, hue=None, sat=1.0, val=1.0, tint=None, keep_white=0.85):
    a = np.asarray(im.convert('RGB')).astype(np.float32) / 255.0
    mx = a.max(2); mn = a.min(2); light = (mx + mn) / 2
    hsv = np.asarray(im.convert('RGB').convert('HSV')).astype(np.float32) / 255.0
    if hue is not None:
        hsv[..., 0] = hue
    hsv[..., 1] = np.clip(hsv[..., 1] * sat, 0, 1); hsv[..., 2] = np.clip(hsv[..., 2] * val, 0, 1)
    out = np.asarray(Image.fromarray((hsv * 255).astype(np.uint8), 'HSV').convert('RGB')).astype(np.float32) / 255.0
    sat = (mx - mn) / np.maximum(mx, 1e-3)
    white = (mx > 0.6) & (sat < 0.2)                          # the white spots / eye whites / pale parts stay as they are
    out[white] = a[white]
    return Image.fromarray((out * 255).astype(np.uint8), 'RGB')

# ------------------------------------------------------------------ painted patterns (2026-11-21, user: "you just coloured them bright and called
# it a day ... make a new texture"): a real pattern in texture space on the body colour; the base texture's shading (luminance) is kept, and pale
# (eyes, teeth) or very dark (lines) texels stay as they are
def _body_mask(a):
    """the body colour only: saturated texels near the texture's dominant hue (the Bulborb's red, not its blue eyes or pale spots)"""
    mx, mn = a.max(axis=2), a.min(axis=2)
    sat = (mx - mn) / np.maximum(mx, 1e-3)
    d = np.maximum(mx - mn, 1e-6); r, g, b = a[..., 0], a[..., 1], a[..., 2]
    hue = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) / 6.0
    base = (sat > 0.18) & (mx > 0.12) & (mx < 0.97)
    if base.sum() < 50:
        return base.astype(np.float32)
    hh = hue[base]
    hist, edges = np.histogram(hh, bins=36, range=(0, 1))
    dom = (edges[hist.argmax()] + edges[hist.argmax() + 1]) / 2
    dist = np.minimum(np.abs(hue - dom), 1 - np.abs(hue - dom))
    soft = np.clip(1.0 - (dist - 0.07) / 0.05, 0, 1)
    return (base * soft).astype(np.float32)


def _noise(h, w, cells, seed):
    rng = np.random.default_rng(seed)
    g = rng.random((cells + 1, cells + 1)).astype(np.float32)
    y = np.linspace(0, cells, h, endpoint=False); x = np.linspace(0, cells, w, endpoint=False)
    yi, xi = y.astype(int), x.astype(int); fy, fx = (y - yi)[:, None], (x - xi)[None, :]
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    a, b = g[yi][:, xi], g[yi][:, xi + 1]; c, d = g[yi + 1][:, xi], g[yi + 1][:, xi + 1]
    return a * (1 - fx) * (1 - fy) + b * fx * (1 - fy) + c * (1 - fx) * fy + d * fx * fy


def _fbm(h, w, seed, base=6, oct=4):
    out, amp, tot = np.zeros((h, w), np.float32), 1.0, 0.0
    for o in range(oct):
        out += amp * _noise(h, w, base * 2 ** o, seed + o); tot += amp; amp *= 0.5
    return out / tot


def _voronoi_edges(h, w, n, seed, width=0.012):
    rng = np.random.default_rng(seed)
    pts = rng.random((n, 2)).astype(np.float32)
    gh, gw = 192, 192
    yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32); yy /= gh; xx /= gw
    d = np.stack([np.sqrt((xx - px) ** 2 + (yy - py) ** 2) for px, py in pts])
    d.sort(axis=0)
    edge = np.clip(1.0 - (d[1] - d[0]) / width, 0, 1)
    return np.array(Image.fromarray((edge * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR), np.float32) / 255.0


def paint(im, kind, colors, seed=7, **kw):
    a = np.asarray(im.convert('RGB'), np.float32) / 255.0
    h, w = a.shape[:2]
    m = _body_mask(a)
    lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
    ml = float((lum * m).sum() / max(m.sum(), 1.0)) or 0.5
    shade = np.clip(lum / ml, 0.45, 1.6)[:, :, None]
    C = [np.array(c, np.float32) / 255.0 for c in colors]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); u, v = xx / w, yy / h
    f = float(kw.get('freq', 12))
    if kind == 'stripes':
        ang = np.radians(kw.get('angle', 30)); t = (u * np.cos(ang) + v * np.sin(ang)) * f
        sel = (np.floor(t) % len(C)).astype(int); pat = np.stack([C[k] for k in range(len(C))])[sel]
    elif kind == 'dots':
        gu, gv = (u * f) % 1 - 0.5, (v * f) % 1 - 0.5
        jit = _noise(h, w, int(f), seed) * 0.0
        dot = (np.sqrt(gu * gu + gv * gv) < kw.get('r', 0.28)).astype(np.float32)[:, :, None]
        pat = C[0] * (1 - dot) + C[1] * dot
    elif kind == 'confetti':
        gu, gv = (u * f) % 1 - 0.5, (v * f) % 1 - 0.5
        cell = (np.floor(u * f) * 7 + np.floor(v * f) * 13).astype(int)
        dot = (np.sqrt(gu * gu + gv * gv) < kw.get('r', 0.22)).astype(np.float32)[:, :, None]
        pick = np.stack(C[1:])[cell % (len(C) - 1)]
        pat = C[0] * (1 - dot) + pick * dot
    elif kind == 'checker':
        sel = ((np.floor(u * f) + np.floor(v * f)) % 2).astype(int); pat = np.stack([C[0], C[1]])[sel]
    elif kind == 'flames':
        n = _fbm(h, w, seed, 5, 4)
        t = np.clip((n * 1.6 - 0.25 + ((v * f) % 1) * 0.0), 0, 1)
        k = np.clip(t * (len(C) - 1), 0, len(C) - 1.001); i0 = k.astype(int); fr = (k - i0)[:, :, None]
        CC = np.stack(C); pat = CC[i0] * (1 - fr) + CC[np.minimum(i0 + 1, len(C) - 1)] * fr
    elif kind == 'cracks':
        e = _voronoi_edges(h, w, kw.get('n', 40), seed, kw.get('width', 0.012))[:, :, None]
        pat = C[0] * (1 - e) + C[1] * e
    elif kind == 'frost':
        e = _voronoi_edges(h, w, kw.get('n', 70), seed, 0.008)[:, :, None]
        n = _fbm(h, w, seed + 3, 8, 3)[:, :, None]
        pat = C[0] * (1 - n * 0.5) + C[1] * (n * 0.5)
        pat = pat * (1 - e) + C[2] * e
    elif kind == 'lightning':
        n = _fbm(h, w, seed, 4, 3)
        band = np.abs(((u * f + n * 2.2) % 1) - 0.5)
        bolt = np.clip(1.0 - band / 0.045, 0, 1)[:, :, None]
        pat = C[0] * (1 - bolt) + C[1] * bolt
    elif kind == 'camo':
        n = _fbm(h, w, seed, 4, 3); k = np.clip((n - 0.3) / 0.4 * len(C), 0, len(C) - 1).astype(int)
        pat = np.stack(C)[k]
    elif kind == 'spiral':
        cu, cv = u - 0.5, v - 0.5; r = np.sqrt(cu * cu + cv * cv); th = np.arctan2(cv, cu)
        sel = (np.floor((r * f + th / (2 * np.pi)) * 2) % len(C)).astype(int); pat = np.stack(C)[sel]
    elif kind == 'metal':
        n = _fbm(h, w, seed, 24, 2)[:, :, None]
        streak = (np.sin(v * f * 6.283 + n[:, :, 0] * 3) * 0.5 + 0.5)[:, :, None]
        pat = C[0] * (1 - streak * 0.4) + C[1] * (streak * 0.4)
    else:
        raise ValueError('unknown pattern ' + kind)
    out = pat * shade
    keep = kw.get('keep', 0.0)                                     # some of the old colour under the pattern
    out = out * (1 - keep) + a * keep
    res = a * (1 - m[:, :, None]) + out * m[:, :, None]
    return Image.fromarray((np.clip(res, 0, 1) * 255).astype(np.uint8), 'RGB')


def rainbow(im):
    a = np.asarray(im.convert('RGB').convert('HSV')).astype(np.float32) / 255.0
    w = a.shape[1]; band = (np.arange(w)[None, :] / w * 6.0) % 1.0
    a[..., 0] = band; a[..., 1] = np.maximum(a[..., 1], 0.55)
    out = Image.fromarray((a * 255).astype(np.uint8), 'HSV').convert('RGB')
    src = np.asarray(im.convert('RGB')).astype(np.float32) / 255.0; o = np.asarray(out).astype(np.float32) / 255.0
    smx = src.max(2); ssat = (smx - src.min(2)) / np.maximum(smx, 1e-3); white = (smx > 0.6) & (ssat < 0.2); o[white] = src[white]
    return Image.fromarray((o * 255).astype(np.uint8), 'RGB')


SKINS = {   # clone id: (base, recolour)
    'mossback': ('Chappy', lambda im: hsv_shift(im, hue=0.27, sat=1.6, val=0.8)),
    'warded': ('Chappy', lambda im: hsv_shift(im, hue=0.6, sat=0.45, val=0.95)),
    'pinata': ('Chappy', rainbow),
    'gorging': ('Chappy', lambda im: hsv_shift(im, hue=0.8, sat=1.5, val=0.85)),
    'puffback': ('Kochappy', lambda im: hsv_shift(im, hue=0.14, sat=1.3, val=1.05)),
    'bombshell': ('Kochappy', lambda im: hsv_shift(im, hue=0.02, sat=1.9, val=0.8)),
    'snapper': ('Kogani', lambda im: hsv_shift(im, hue=0.07, sat=1.7, val=1.0)),
    'wardflea': ('Nomi', lambda im: hsv_shift(im, hue=0.5, sat=1.4, val=1.0)),
    'mender': ('Kochappy', lambda im: hsv_shift(im, hue=0.36, sat=0.9, val=1.15)),
    'grudge': ('Chappy', lambda im: hsv_shift(im, hue=-0.03, sat=1.5, val=0.7)),
    'pinatablinnow': ('Tobiuo', lambda im: rainbow(im)),
    'mimic': ('Chappy', lambda im: hsv_shift(im, hue=0.08, sat=0.8, val=0.75)),
    'bobble': ('Kochappy', lambda im: hsv_shift(im, hue=0.85, sat=1.2, val=1.1)),
    'stilt': ('Chappy', lambda im: hsv_shift(im, hue=0.14, sat=1.4, val=1.05)),
    'hermit': ('Kogani', lambda im: hsv_shift(im, hue=0.55, sat=1.2, val=1.0)),
    'disco': ('Chappy', lambda im: rainbow(im)),
    'toxicdisco': ('DiscoDamagumo', lambda im: hsv_shift(im, hue=0.25, sat=1.3, val=0.9)),
    'stormhog': ('Tank/WaterTank', lambda im: hsv_shift(im, hue=0.15, sat=1.4, val=1.1)),
    'thunderhop': ('Frog', lambda im: hsv_shift(im, hue=0.6, sat=1.5, val=0.9)),
    'hotfoot': ('Kochappy', lambda im: hsv_shift(im, hue=0.05, sat=1.6, val=0.8)),
    'sporecap': ('Chappy', lambda im: hsv_shift(im, hue=0.78, sat=0.7, val=0.95)),
    'frostbulborb': ('Chappy', lambda im: hsv_shift(im, hue=0.55, sat=0.6, val=1.25)),
    'ghost': ('Chappy', lambda im: hsv_shift(im, hue=0.6, sat=0.15, val=1.35)),
    'jackpot': ('Kochappy', lambda im: hsv_shift(im, hue=0.12, sat=1.6, val=1.15)),
    'hiccup': ('Chappy', lambda im: hsv_shift(im, hue=0.72, sat=1.1, val=1.0)),
    'bombhop': ('Frog', lambda im: hsv_shift(im, hue=0.98, sat=1.5, val=0.85)),
    'icehop': ('Frog', lambda im: hsv_shift(im, hue=0.55, sat=0.8, val=1.2)),
    'goldflea': ('Nomi', lambda im: hsv_shift(im, hue=0.12, sat=1.6, val=1.2)),
    'lavadisco': ('DiscoDamagumo', lambda im: hsv_shift(im, hue=0.03, sat=1.5, val=0.85)),
    'firework': ('Chappy', lambda im: rainbow(im)),
    'balloon': ('Chappy', lambda im: hsv_shift(im, hue=0.58, sat=0.9, val=1.15)),
    'magnet': ('Chappy', lambda im: hsv_shift(im, hue=0.62, sat=0.25, val=0.8)),
    'shy': ('Chappy', lambda im: hsv_shift(im, hue=0.95, sat=0.6, val=1.2)),
    'bombsnagret': ('BabyCrow', lambda im: hsv_shift(im, hue=0.0, sat=1.6, val=0.85)),
    'menderbear': ('KumaKochappy', lambda im: hsv_shift(im, hue=0.36, sat=0.9, val=1.15)),
    'grudgebear': ('KumaChappy', lambda im: hsv_shift(im, hue=-0.03, sat=1.5, val=0.7)),
    'mosscap': ('Kochappy/KinoKochappy', lambda im: hsv_shift(im, hue=0.28, sat=1.3, val=0.9)),
    'bombnight': ('Kochappy/NightKochappy', lambda im: hsv_shift(im, hue=0.0, sat=1.6, val=0.85)),
    'mendernight': ('Chappy', lambda im: hsv_shift(im, hue=0.36, sat=0.9, val=1.15)),
}

# 2026-11-21 LOOKS (user: "most creatures you just coloured bright ... make them look interesting"): painted patterns, other game models of the
# same skeleton, the glass material - these replace the plain recolours above
_paint = paint
SKINS.update({
    'mossback': ('Chappy', lambda im: _paint(im, 'camo', [(60, 95, 30), (95, 140, 40), (40, 70, 25), (120, 160, 60)], seed=11), {'deform': [{'op': 'warts', 'amp': 0.05, 'seed': 2}, {'op': 'inflate', 's': 0.08}]}),
    'puffback': ('Kochappy', lambda im: _paint(im, 'dots', [(250, 220, 120), (255, 250, 230)], freq=10, r=0.3), {'mesh': 'Kochappy/TenKochappy', 'deform': [{'op': 'inflate', 's': 0.2}]}),
    'snapper': ('Kogani', lambda im: _paint(im, 'stripes', [(250, 120, 20), (40, 30, 30)], freq=9, angle=0)),
    'warded': ('Chappy', lambda im: _paint(im, 'metal', [(120, 140, 170), (220, 230, 245)], freq=10), {'deform': [{'op': 'spikes', 'n': 8, 'h': 0.08, 'r': 0.15, 'seed': 16}, {'op': 'warts', 'amp': 0.02}]}),
    'wardflea': ('Nomi', lambda im: _paint(im, 'stripes', [(40, 220, 230), (20, 60, 90)], freq=8, angle=90)),
    'bombshell': ('Kochappy', lambda im: _paint(im, 'cracks', [(35, 30, 35), (255, 90, 20)], n=36), {'mesh': 'Kochappy/NightKochappy', 'deform': [{'op': 'spikes', 'n': 8, 'h': 0.12, 'r': 0.16, 'seed': 6}]}),
    'pinata': ('Chappy', lambda im: _paint(im, 'stripes', [(255, 70, 140), (255, 200, 40), (60, 200, 255), (130, 230, 80), (180, 90, 255)], freq=14, angle=0)),
    'gorging': ('Chappy', lambda im: _paint(im, 'dots', [(120, 40, 160), (230, 200, 255)], freq=6, r=0.33), {'mesh': 'Chappy/TentenChappy', 'deform': [{'op': 'inflate', 's': 0.25}]}),
    'mender': ('Kochappy', lambda im: _paint(im, 'camo', [(225, 245, 225), (150, 220, 160), (90, 190, 120)], seed=5), {'mesh': 'Kochappy/KinoKochappy'}),
    'grudge': ('Chappy', lambda im: _paint(im, 'cracks', [(80, 10, 10), (20, 0, 0)], n=50, width=0.02), {'deform': [{'op': 'spikes', 'n': 10, 'h': 0.12, 'r': 0.15, 'seed': 4}, {'op': 'warts', 'amp': 0.03}]}),
    'mimic': ('Chappy', lambda im: _paint(im, 'metal', [(40, 40, 50), (90, 90, 110)], freq=8)),
    'bobble': ('Kochappy', lambda im: _paint(im, 'dots', [(255, 140, 200), (255, 255, 255)], freq=13, r=0.3)),
    'stilt': ('Chappy', lambda im: _paint(im, 'stripes', [(250, 225, 50), (25, 25, 25)], freq=11, angle=35), {'deform': [{'op': 'squash', 's': 0.85}, {'op': 'snout', 's': 0.25}]}),
    'hermit': ('Kogani', lambda im: _paint(im, 'checker', [(40, 120, 230), (240, 240, 255)], freq=10)),
    'disco': ('Chappy', lambda im: _paint(im, 'checker', [(200, 200, 215), (130, 40, 200)], freq=16)),
    'toxicdisco': ('DiscoDamagumo', lambda im: _paint(im, 'dots', [(90, 150, 30), (110, 40, 120)], freq=9, r=0.3, keep=0.45)),
    'stormhog': ('Tank/WaterTank', lambda im: _paint(im, 'lightning', [(25, 40, 110), (255, 240, 80)], freq=6), {'deform': [{'op': 'spikes', 'n': 10, 'h': 0.1, 'r': 0.13, 'seed': 47}]}),
    'thunderhop': ('Frog', lambda im: _paint(im, 'lightning', [(60, 50, 10), (255, 250, 120)], freq=7, seed=4), {'deform': [{'op': 'spikes', 'n': 9, 'h': 0.12, 'r': 0.15, 'seed': 41}]}),
    'hotfoot': ('Kochappy', lambda im: _paint(im, 'flames', [(80, 5, 0), (230, 70, 10), (255, 200, 50)], seed=9), {'mesh': 'Kochappy/NightKochappy'}),
    'sporecap': ('Chappy', lambda im: _paint(im, 'dots', [(200, 20, 25), (250, 245, 230)], freq=7, r=0.32), {'mesh': 'Chappy/TentenChappy', 'deform': [{'op': 'warts', 'amp': 0.07, 'seed': 14}]}),
    'frostbulborb': ('Chappy', lambda im: _paint(im, 'frost', [(160, 205, 240), (225, 242, 255), (255, 255, 255)]), {'mesh': 'Chappy/IceChappy', 'deform': [{'op': 'spikes', 'n': 10, 'h': 0.1, 'r': 0.14, 'seed': 12}]}),
    'ghost': ('Chappy', lambda im: im, {'glass': True}),
    'jackpot': ('Kochappy', lambda im: _paint(im, 'checker', [(245, 195, 30), (205, 25, 30)], freq=10), {'mesh': 'Kochappy/TenKochappy', 'deform': [{'op': 'inflate', 's': 0.15}]}),
    'hiccup': ('Chappy', lambda im: _paint(im, 'spiral', [(150, 80, 230), (240, 200, 255)], freq=9), {'deform': [{'op': 'warts', 'amp': 0.06, 'seed': 9}]}),
    'bombhop': ('Frog', lambda im: _paint(im, 'dots', [(30, 25, 30), (255, 60, 30)], freq=8, r=0.25), {'deform': [{'op': 'inflate', 's': 0.25}]}),
    'icehop': ('Frog', lambda im: _paint(im, 'frost', [(150, 200, 240), (220, 240, 255), (255, 255, 255)], seed=21), {'deform': [{'op': 'spikes', 'n': 8, 'h': 0.1, 'r': 0.14, 'seed': 45}]}),
    'goldflea': ('Nomi', lambda im: _paint(im, 'metal', [(210, 160, 30), (255, 235, 130)], freq=12)),
    'lavadisco': ('DiscoDamagumo', lambda im: _paint(im, 'cracks', [(45, 30, 28), (230, 100, 20)], n=40, keep=0.3)),
    'firework': ('Chappy', lambda im: _paint(im, 'confetti', [(25, 25, 50), (255, 60, 60), (255, 220, 40), (60, 200, 255), (120, 255, 120), (255, 120, 255)], freq=14, r=0.25), {'deform': [{'op': 'spikes', 'n': 7, 'h': 0.1, 'r': 0.15, 'seed': 49}]}),
    'balloon': ('Chappy', lambda im: _paint(im, 'stripes', [(140, 200, 255), (255, 255, 255)], freq=8, angle=0), {'deform': [{'op': 'inflate', 's': 0.2}]}),
    'magnet': ('Chappy', lambda im: _paint(im, 'stripes', [(215, 30, 30), (200, 205, 215)], freq=3, angle=0), {'deform': [{'op': 'squash', 's': 0.9}, {'op': 'snout', 's': 0.15}]}),
    'shy': ('Chappy', lambda im: _paint(im, 'dots', [(255, 200, 210), (255, 150, 170)], freq=5, r=0.2)),
    'king': ('Chappy', lambda im: _paint(im, 'metal', [(110, 40, 150), (200, 150, 240)], freq=10), {'deform': [{'op': 'inflate', 's': 0.12}]}),
    'porcupine': ('Kochappy', lambda im: _paint(im, 'stripes', [(110, 70, 40), (60, 40, 25)], freq=18, angle=80), {'deform': [{'op': 'spikes', 'n': 18, 'h': 0.1, 'above': 0.4, 'r': 0.12, 'seed': 8}]}),
    'lantern': ('Chappy', lambda im: _paint(im, 'camo', [(40, 50, 90), (60, 70, 120), (30, 35, 70)], seed=17)),
    'party': ('Kochappy', lambda im: _paint(im, 'confetti', [(255, 230, 245), (255, 60, 60), (255, 220, 40), (60, 200, 255), (120, 255, 120)], freq=12, r=0.25)),
    # batch 13 (2026-11-22)
    # Wild Bosses (2026-11-23)
    'avalanche': ('BigTank/BigIceTank', lambda im: _paint(im, 'frost', [(170, 215, 245), (230, 245, 255), (255, 255, 255)]), {'deform': [{'op': 'spikes', 'n': 10, 'h': 0.07, 'r': 0.14, 'seed': 81}]}),
    'conductor': ('NiseBoss', lambda im: _paint(im, 'metal', [(150, 110, 20), (250, 220, 110)], freq=12)),
    'clockqueen': ('Queen', lambda im: _paint(im, 'spiral', [(150, 110, 40), (240, 215, 150)], freq=14), {'deform': [{'op': 'warts', 'amp': 0.01, 'seed': 71}]}),
    'mirrorking': ('BigKingChappy', lambda im: _paint(im, 'metal', [(170, 180, 195), (245, 248, 255)], freq=13)),
    'vortexrat': ('Billy', lambda im: _paint(im, 'spiral', [(40, 120, 150), (220, 250, 255)], freq=9), {'deform': [{'op': 'spikes', 'n': 8, 'h': 0.08, 'r': 0.15, 'seed': 72}]}),
    'gloomking': ('KingChappy', lambda im: _paint(im, 'cracks', [(35, 20, 60), (150, 90, 230)], n=70, width=0.015), {'deform': [{'op': 'spikes', 'n': 14, 'h': 0.08, 'r': 0.14, 'seed': 61}, {'op': 'warts', 'amp': 0.015, 'seed': 62}]}),
    'stormfrog': ('BigFrog', lambda im: _paint(im, 'lightning', [(30, 35, 70), (255, 245, 120)], freq=8, seed=63), {'deform': [{'op': 'spikes', 'n': 12, 'h': 0.07, 'r': 0.14, 'seed': 64}]}),
    'hoardqueen': ('BigUjinko', lambda im: _paint(im, 'metal', [(190, 140, 40), (255, 230, 140)], freq=11), {'deform': [{'op': 'inflate', 's': 0.15}, {'op': 'warts', 'amp': 0.02, 'seed': 65}]}),
    'twintitan': ('BigTank', lambda im: _paint(im, 'stripes', [(220, 60, 30), (80, 170, 240)], freq=4, angle=90)),
    'magician': ('Chappy', lambda im: _paint(im, 'dots', [(60, 20, 90), (240, 200, 60)], freq=8, r=0.18)),
    'bodyguard': ('Chappy', lambda im: _paint(im, 'metal', [(30, 40, 70), (170, 180, 200)], freq=9), {'deform': [{'op': 'inflate', 's': 0.12}, {'op': 'squash', 's': 0.92}]}),
    'piggyback': ('Kochappy', lambda im: _paint(im, 'checker', [(255, 170, 200), (255, 245, 250)], freq=8)),
    'shadow': ('Kochappy', lambda im: _paint(im, 'camo', [(20, 20, 25), (45, 45, 55), (70, 70, 80)], seed=51)),
    'seekerhop': ('Frog', lambda im: _paint(im, 'spiral', [(210, 30, 30), (250, 250, 250)], freq=6)),
    'thief': ('Nomi', lambda im: _paint(im, 'stripes', [(25, 25, 30), (235, 235, 235)], freq=9, angle=0)),
    'moonhop': ('Frog', lambda im: _paint(im, 'dots', [(200, 200, 210), (140, 140, 155)], freq=7, r=0.28), {'deform': [{'op': 'warts', 'amp': -0.05, 'seed': 43, 'freq': 0.2}]}),
    'ravedisco': ('DiscoDamagumo', lambda im: _paint(im, 'confetti', [(20, 10, 40), (255, 40, 220), (40, 255, 230), (255, 255, 60), (90, 120, 255)], freq=16, r=0.22, keep=0.4)),
    'gusthog': ('Tank/WaterTank', lambda im: _paint(im, 'spiral', [(150, 210, 245), (250, 252, 255)], freq=8), {'deform': [{'op': 'inflate', 's': 0.18}]}),
    'swapper': ('Chappy', lambda im: _paint(im, 'checker', [(240, 120, 30), (110, 40, 160)], freq=5)),
    'rewind': ('Kochappy', lambda im: _paint(im, 'spiral', [(30, 60, 140), (235, 240, 255)], freq=12)),
    'leech': ('Chappy', lambda im: _paint(im, 'dots', [(90, 10, 25), (20, 5, 10)], freq=9, r=0.25), {'deform': [{'op': 'warts', 'amp': 0.04, 'seed': 31}]}),
    'stone': ('Chappy', lambda im: _paint(im, 'cracks', [(150, 148, 140), (90, 88, 84)], n=60, width=0.015), {'deform': [{'op': 'warts', 'amp': 0.025, 'seed': 33}, {'op': 'squash', 's': 0.92}]}),
    'chameleon': ('Kochappy', lambda im: _paint(im, 'camo', [(60, 170, 120), (40, 120, 170), (150, 90, 190)], seed=35)),
    'blink': ('Kochappy', lambda im: _paint(im, 'spiral', [(70, 30, 120), (90, 230, 255)], freq=7)),
    'twin': ('Chappy', lambda im: _paint(im, 'checker', [(245, 245, 245), (30, 30, 30)], freq=6)),
    'coward': ('Kochappy', lambda im: _paint(im, 'dots', [(240, 235, 170), (200, 190, 120)], freq=7, r=0.22), {'deform': [{'op': 'squash', 's': 0.82}]}),
    'glutton': ('Chappy', lambda im: _paint(im, 'stripes', [(200, 120, 60), (240, 190, 120)], freq=7, angle=0), {'deform': [{'op': 'inflate', 's': 0.32}, {'op': 'warts', 'amp': 0.03, 'seed': 21}]}),
    # the story-area variants (Wild World / Wild Nights)
    'pinatablinnow': ('Tobiuo', lambda im: _paint(im, 'stripes', [(255, 70, 140), (255, 200, 40), (60, 200, 255), (130, 230, 80)], freq=12, angle=90)),
    'bombsnagret': ('BabyCrow', lambda im: _paint(im, 'cracks', [(40, 30, 30), (255, 90, 20)], n=30)),
    'menderbear': ('KumaKochappy', lambda im: _paint(im, 'camo', [(225, 245, 225), (150, 220, 160), (90, 190, 120)], seed=8)),
    'grudgebear': ('KumaChappy', lambda im: _paint(im, 'cracks', [(80, 10, 10), (20, 0, 0)], n=45, width=0.02)),
    'mosscap': ('Kochappy/KinoKochappy', lambda im: _paint(im, 'camo', [(60, 95, 30), (95, 140, 40), (40, 70, 25)], seed=13)),
    'bombnight': ('Kochappy/NightKochappy', lambda im: _paint(im, 'cracks', [(30, 25, 35), (255, 80, 20)], n=34)),
    'mendernight': ('Chappy', lambda im: _paint(im, 'camo', [(200, 240, 210), (120, 210, 150), (70, 160, 110)], seed=4)),
})


# props hung on a bone (enemies.py e['props']); the body bone B_j000 of both Bulborbs: its X looks forward, its Y up (skeleton rest pose,
# 2026-11-21), so (back, up, 0) in bone space; roll -90 stands a mesh's Z (up) along the bone's Y. Sizes from the objects' own collision:
# the paper balloon about 120 cm across (sphere 57.5-62), the ammonite shell 150 x 140 x 67 (box) -> scaled to a hat / a back plate.
# props hung on bones - FITTED from the creature's own rig and mesh (cache/glb; user 2026-11-21: "dont make guesses"): each entry says WHERE
# (bone, 'f' = cm forward of the bone along the body (negative = towards the back), 'lift' = cm above the body surface there, or 'ground' =
# resting on the ground under the bone) and fit_props() turns that into the bone-space loc + rotator (part up = creature up, part front =
# creature front). Treasure meshes have their pivot at their centre ('half' = half height in cm), the Blender parts at their base.
PROPS = {
    'king': [{'part': 'crown', 'colors': {'PartA': (240, 190, 40), 'PartB': (220, 30, 60)}, 'bone': 'F_j000', 'f': -4, 'lift': -3, 'scale': [0.9, 0.9, 0.9]}],
    'porcupine': [{'part': 'spikes', 'colors': {'PartA': (90, 60, 35)}, 'bone': 'B_j000', 'f': 0, 'lift': -2, 'scale': [0.6, 0.9, 0.6]}],
    'lantern': [{'part': 'lantern', 'colors': {'PartA': (50, 45, 40), 'PartB': (255, 240, 150)}, 'bone': 'B_j000', 'f': -10, 'lift': -2, 'scale': [1.2, 1.2, 1.2]}],
    'party': [{'part': 'partyhat', 'colors': {'PartA': (255, 90, 170), 'PartB': (255, 255, 255)}, 'bone': 'B_j000', 'f': 6, 'lift': -2, 'scale': [0.6, 0.6, 0.6]}],
    'mimic': [{'mesh': '/Game/Carrot4/Objects/Otakara/BilliardBall8/SK_stg_BilliardBall801.SK_stg_BilliardBall801', 'bone': 'root', 'ground': True, 'half': 29, 'scale': [2.2, 2.2, 2.2]}],
    'bombshell': [{'mesh': '/Game/Carrot4/Objects/Items/Bomb/SK_stg_Bomb.SK_stg_Bomb', 'bone': 'B_j000', 'f': -3, 'lift': -2, 'half': 11, 'scale': [0.6, 0.6, 0.6]}],
    'pinata': [{'mesh': '/Game/Carrot4/Objects/Otakara/Paperballoon/SK_stg_Paperballoon01.SK_stg_Paperballoon01', 'bone': 'B_j000', 'f': -5, 'lift': 15, 'half': 58, 'scale': [0.3, 0.3, 0.3]}],
    'balloon': [{'mesh': '/Game/Carrot4/Objects/Otakara/Paperballoon/SK_stg_Paperballoon01.SK_stg_Paperballoon01', 'bone': 'B_j000', 'f': -5, 'lift': 45, 'half': 58, 'scale': [0.7, 0.7, 0.7]}],
    'hermit': [{'mesh': '/Game/Carrot4/Objects/Otakara/DuckM/SK_stg_DuckM01.SK_stg_DuckM01', 'bone': 'B_j000', 'ground': True, 'half': 34, 'scale': [0.9, 0.9, 0.9]}],
    'disco': [{'mesh': '/Game/Carrot4/Objects/Otakara/GolfBall/SK_stg_GolfBall01.SK_stg_GolfBall01', 'bone': 'F_j000', 'f': -6, 'lift': -3, 'half': 21, 'scale': [0.8, 0.8, 0.8]}],
    'firework': [{'mesh': '/Game/Carrot4/Objects/Otakara/Candle/SK_stg_Candle01.SK_stg_Candle01', 'bone': 'B_j000', 'f': -12, 'lift': -2, 'half': 54, 'scale': [0.35, 0.35, 0.35]}],
    'jackpot': [{'mesh': '/Game/Carrot4/Objects/Otakara/Dice6WHT/SK_stg_Dice6WHT01.SK_stg_Dice6WHT01', 'bone': 'B_j000', 'f': 0, 'lift': -1, 'half': 12, 'scale': [0.6, 0.6, 0.6]}],
    'magnet': [{'part': 'horseshoe', 'colors': {'PartA': (220, 30, 30), 'PartB': (215, 220, 230)}, 'bone': 'B_j000', 'f': -5, 'lift': 6, 'scale': [1.0, 1.0, 1.0]}],
    'grudge': [{'part': 'horns', 'colors': {'PartA': (45, 35, 35)}, 'bone': 'F_j000', 'f': -8, 'lift': -3, 'scale': [1.0, 1.0, 1.0]}],
    'frostbulborb': [{'part': 'crystals', 'colors': {'PartA': (190, 230, 255)}, 'bone': 'B_j000', 'f': -5, 'lift': -3, 'scale': [1.0, 1.0, 1.0]}],
    'sporecap': [{'part': 'mushrooms', 'colors': {'PartA': (210, 30, 30), 'PartB': (240, 235, 220)}, 'bone': 'B_j000', 'f': -5, 'lift': -2, 'scale': [1.0, 1.0, 1.0]}],
    'mender': [{'part': 'halo', 'colors': {'PartA': (190, 255, 160)}, 'bone': 'B_j000', 'f': 4, 'lift': 14, 'scale': [0.6, 0.6, 0.6]}],
    'mossback': [{'part': 'moss', 'colors': {'PartA': (70, 130, 40)}, 'bone': 'B_j000', 'f': -5, 'lift': -3, 'scale': [1.2, 1.2, 1.2]}],
    'warded': [{'part': 'spikes', 'colors': {'PartA': (165, 175, 195)}, 'bone': 'B_j000', 'f': 0, 'lift': -3, 'scale': [1.1, 1.1, 1.1]}],
    'puffback': [{'part': 'spikes', 'colors': {'PartA': (250, 225, 130)}, 'bone': 'B_j000', 'f': 0, 'lift': -2, 'scale': [0.55, 0.55, 0.55]}],
    'hotfoot': [{'part': 'spikes', 'colors': {'PartA': (255, 120, 20)}, 'bone': 'B_j000', 'f': 0, 'lift': -2, 'scale': [0.5, 0.7, 0.5]}],
}

_RIGS = {}


def _rig(spec):
    """(bone names, inverse bind matrices, body vertices) of a game model from the editor's GLB cache (gamemeshes.export_glbs makes it)"""
    if spec in _RIGS:
        return _RIGS[spec]
    import json as _j, struct as _s
    d, n = spec.split('/') if '/' in spec else (spec, spec)
    pkg = '/Game/Carrot4/Characters/Teki/%s/SK_chr_%s_00' % (d, n)
    from . import gamemeshes as GM
    f = GM.export_glbs([pkg]).get(pkg)
    if not f:
        raise FileNotFoundError('no rig for ' + spec)
    b = open(f, 'rb').read(); ln = _s.unpack_from('<I', b, 12)[0]; j = _j.loads(b[20:20 + ln]); bin_ = b[20 + ln + 8:]
    def acc(i, k):
        a = j['accessors'][i]; bv = j['bufferViews'][a['bufferView']]; off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
        st = bv.get('byteStride') or 4 * k; cnt = a['count']
        buf = np.frombuffer(bin_, np.uint8, count=st * (cnt - 1) + 4 * k, offset=off)
        idx = (np.arange(cnt)[:, None] * st + np.arange(4 * k)[None, :])
        return np.frombuffer(buf[idx].tobytes(), np.float32).reshape(cnt, k)
    sk = j['skins'][0]
    _RIGS[spec] = ([j['nodes'][i]['name'] for i in sk['joints']], acc(sk['inverseBindMatrices'], 16).reshape(-1, 4, 4),
                   np.concatenate([acc(p['attributes']['POSITION'], 3) for p in j['meshes'][0]['primitives']]))
    return _RIGS[spec]


def _rotator(fwd, up):
    """the Unreal rotator (pitch, yaw, roll; 90 degree steps) that turns a part's X onto fwd and its Z onto up (both in bone space)"""
    import itertools, math
    best, bd = (0.0, 0.0, 0.0), 1e9
    for p, y, r in itertools.product((-90, 0, 90, 180), repeat=3):
        P, Y, R = map(math.radians, (p, y, r)); SP, CP, SY, CY, SR, CR = math.sin(P), math.cos(P), math.sin(Y), math.cos(Y), math.sin(R), math.cos(R)
        X = np.array((CP * CY, CP * SY, SP)); Z = np.array((-(CR * SP * CY + SR * SY), CY * SR - CR * SP * SY, CR * CP))
        d = np.abs(X - fwd).sum() + np.abs(Z - up).sum()
        if d < bd:
            bd, best = d, (float(p), float(y), float(r))
    return list(best)


def fit_prop(spec, pp, deform=None):
    """bone-space loc / rot for a prop described by bone + f + lift (or ground) on the model 'spec' (Dir/Name); deform = the model's reshape
    ops (backend/meshdeform.py), applied to the measured surface too (GLB metres Y up <-> mesh centimetres Z up)"""
    names, ibm, pos = _rig(spec)
    if deform:
        from . import meshdeform as MDF
        dd, nn = spec.split('/') if '/' in spec else (spec, spec)
        ops2, ref = MDF.resolve('/Game/Carrot4/Characters/Teki/%s/SK_chr_%s_00' % (dd, nn), deform)   # the same spike centres as the mesh
        pc = pos[:, [0, 2, 1]].astype(np.float64) * 100.0
        pos = (MDF.deform(pc, ops2, ref)[:, [0, 2, 1]] / 100.0).astype(np.float32)
    G = np.linalg.inv(ibm[names.index(pp['bone'])].T)          # bone -> model space (GLB: metres, Y up, Z forward)
    R, o = G[:3, :3], G[:3, 3]
    up_w, fwd_w = np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0])
    sc = (pp.get('scale') or [1, 1, 1])[2]
    half = pp.get('half', 0) * sc / 100.0
    if pp.get('ground'):
        target = np.array([o[0], half, o[2]])
    else:
        z = o[2] + pp.get('f', 0) / 100.0
        near = pos[(np.abs(pos[:, 0] - o[0]) < 0.07) & (np.abs(pos[:, 2] - z) < 0.07)]
        top = float(near[:, 1].max()) if len(near) else float(o[1])
        target = np.array([o[0], top + pp.get('lift', 0) / 100.0 + half, z])
    Ri = R.T / np.maximum((R.T ** 2).sum(axis=1, keepdims=True) ** 0.5, 1e-9) ** 2
    loc = Ri @ (target - o) * 100.0
    fwd_b, up_b = R.T @ fwd_w, R.T @ up_w
    fwd_b, up_b = fwd_b / np.linalg.norm(fwd_b), up_b / np.linalg.norm(up_b)
    q = {k: v for k, v in pp.items() if k not in ('f', 'lift', 'ground', 'half')}
    q['loc'] = [round(float(v), 1) for v in loc]
    q['rot'] = _rotator(fwd_b, up_b)
    return q

def _natural_tex(rgb, seed=1, n=128):
    """a part texture with life in it: the colour with soft mottling (value noise at three scales) and darker flecks"""
    rng = np.random.default_rng(seed)
    acc = np.zeros((n, n))
    for cells, w in ((4, 0.5), (12, 0.3), (40, 0.2)):
        g = rng.random((cells + 1, cells + 1))
        xs = np.linspace(0, cells, n)
        x0 = np.floor(xs).astype(int).clip(0, cells - 1); fx = xs - x0
        top = g[x0][:, x0] * (1 - fx)[None, :] + g[x0][:, x0 + 1] * fx[None, :]
        bot = g[x0 + 1][:, x0] * (1 - fx)[None, :] + g[x0 + 1][:, x0 + 1] * fx[None, :]
        acc += w * (top * (1 - fx)[:, None] + bot * fx[:, None])
    f = 0.78 + 0.4 * (acc - acc.min()) / max(acc.max() - acc.min(), 1e-6)
    f[rng.random((n, n)) < 0.02] *= 0.7
    a = np.clip(np.array(rgb, float)[None, None, :] * f[:, :, None], 0, 255).astype(np.uint8)
    return Image.fromarray(a, 'RGB')


def _part_mats(name, proj, eid, k, pp):
    """an own part's colours -> a solid-colour texture + a copy of the enemy material per slot (the part's PartA / PartB)"""
    if not pp.get('colors'):
        return pp
    mats = {}
    for slot, rgb in pp['colors'].items():
        tid = 'part_%s_%d_%s' % (eid, k, slot.lower())
        img = _natural_tex(rgb, seed=hash((eid, k, slot)) & 0xffff)      # 2026-11-24: varied, not flat (flat read as plastic)
        out = io.BytesIO(); img.save(out, 'PNG')
        P.write_file(name, 'assets/tex/%s.png' % tid, out.getvalue())
        proj['textures'] = [t for t in proj['textures'] if t['id'] != tid] + [{'id': tid, 'name': tid, 'file': 'assets/tex/%s.png' % tid, 'w': 32, 'h': 32,
                                                                               'srgb': True, 'normal': False, 'alpha': False}]
        mid = 'pm_%s_%d_%s' % (eid, k, slot.lower())
        proj['materials'] = [m for m in proj['materials'] if m['id'] != mid] + [{'id': mid, 'name': mid, 'base': '/Game/Carrot4/Characters/Teki/Chappy/MI_chr_Chappy_00_M00',
                                                                                 'params': {'Diffuse_01': tid}}]
        mats[slot] = 'custom:' + mid
    q = {kk: v for kk, v in pp.items() if kk != 'colors'}
    q['materials'] = mats
    return q


def apply(name, proj, log=print):
    """recoloured textures + one material copy per skinned slot into the project; e['skin'] = the OverrideMaterials list"""
    proj.setdefault('textures', []); proj.setdefault('materials', [])
    n = 0
    for e in proj.get('enemies', []):
        sk = SKINS.get(e['id'])
        if not sk:
            continue
        base, fn = sk[0], sk[1]
        base_spec = base if '/' in base else base + '/' + base
        opt = sk[2] if len(sk) > 2 else {}
        if opt.get('mesh'):                                   # another game model of the same skeleton (Ice Bulborb, Moldy / Night / Spotty Dwarf)
            base = opt['mesh']
        if base in SLOTS and not opt.get('mesh'):
            slots = SLOTS[base]; texof = {k: TEX[(base, k)] for _, k in slots if k}
        else:                                             # any other creature: its slots read from its own mesh
            slots, texof = auto_slots(base)
        texid = {}
        for key in sorted({k for _, k in slots if k}):
            im, pf = decode(texof[key])
            rec = fn(im)
            a_ = im.getchannel('A')                             # 2026-11-25 user: "mamuta skin is not fluffy with hairs" - fur / feather / wing cards
            has_a = a_.getextrema()[0] < 250                    # cut their shape out with the texture's alpha; the recolour kept only RGB
            if has_a:
                rec = rec.convert('RGBA'); rec.putalpha(a_)
            out = io.BytesIO(); rec.save(out, 'PNG')
            tid = 'skin_%s_%s' % (e['id'], key.lower())
            P.write_file(name, 'assets/tex/%s.png' % tid, out.getvalue())
            proj['textures'] = [t for t in proj['textures'] if t['id'] != tid] + [{'id': tid, 'name': tid, 'file': 'assets/tex/%s.png' % tid, 'w': im.size[0], 'h': im.size[1],
                                                                                   'srgb': True, 'normal': False, 'alpha': has_a}]
            texid[key] = tid
        over = []
        if opt.get('glass'):                                  # the whole body in the game's glass material (Ghost Bulborb)
            e['skin'] = {'override': [GLASS for _ in slots]}
            if opt.get('mesh'):
                e['skin']['mesh'] = '/Game/Carrot4/Characters/Teki/%s/SK_chr_%s_00' % tuple(opt['mesh'].split('/'))
            if e['id'] in PROPS:
                e['props'] = [_part_mats(name, proj, e['id'], k, dict(pp) if pp.get('exact') else fit_prop(opt.get('mesh') or base_spec, pp, opt.get('deform'))) for k, pp in enumerate(PROPS[e['id']])]
            n += 1
            continue
        for k, (mi, key) in enumerate(slots):
            if not mi:
                over.append(GLASS); continue
            if not key:                                   # a shared material (auto slots): the game's own, unchanged
                over.append(mi); continue
            mid = 'skin_%s_s%d' % (e['id'], k)
            proj['materials'] = [m for m in proj['materials'] if m['id'] != mid] + [{'id': mid, 'name': mid, 'base': '/Game/Carrot4/Characters/Teki/' + mi, 'params': {'Diffuse_01': texid[key]}}]
            over.append('custom:' + mid)
        e['skin'] = {'override': over}
        if opt.get('deform'):                                 # the model itself reshaped (backend/meshdeform.py)
            e['skin']['deform'] = opt['deform']
        if opt.get('mesh'):
            d, nm = opt['mesh'].split('/') if '/' in opt['mesh'] else (opt['mesh'], opt['mesh'])
            e['skin']['mesh'] = '/Game/Carrot4/Characters/Teki/%s/SK_chr_%s_00' % (d, nm)
        if e['id'] in PROPS:
            e['props'] = [_part_mats(name, proj, e['id'], k, dict(pp) if pp.get('exact') else fit_prop(opt.get('mesh') or base_spec, pp, opt.get('deform'))) for k, pp in enumerate(PROPS[e['id']])]
        n += 1
    log('skins: %d clone(s) recoloured' % n)
    return n


# ======================================================================================================================================
# 2026-11-24 NATURAL LOOKS (user, after the first in-game pictures: "All the things look weird. Not pikmin like ... glowing or purple and
# doesnt look like an enemy nintendo released"). How Nintendo makes a variant: a sibling model of the same family with its own hand-painted
# texture (Orange / Frosty Bulborb, Moldy / Night / Orange Dwarf, Ice Wollyhop, Fire / Ice / Watery Blowhog), shifted to a muted natural
# colour; whites (eyes, spots) kept; no glow, no painted confetti / checks / spirals, nothing stuck on. These replace every look above.
# (base, model or None, hue (0-1, None = keep), saturation x, value x)
_N = {
    'mossback': ('Chappy', None, 0.24, 0.75, 0.75), 'warded': ('Chappy', 'Chappy/IceChappy', 0.58, 0.45, 0.85),
    'pinata': ('Chappy', 'Chappy/TentenChappy', 0.95, 0.9, 1.0), 'gorging': ('Chappy', 'Chappy/TentenChappy', 0.80, 0.5, 0.75),
    'grudge': ('Chappy', None, 0.98, 0.9, 0.55), 'mimic': ('Chappy', None, 0.10, 0.5, 0.9), 'stilt': ('Chappy', None, 0.12, 0.75, 0.95),
    'disco': ('Chappy', 'Chappy/TentenChappy', 0.88, 0.7, 0.95), 'sporecap': ('Chappy', 'Chappy/TentenChappy', 0.75, 0.4, 0.85),
    'frostbulborb': ('Chappy', 'Chappy/IceChappy', None, 1.0, 1.0), 'ghost': ('Chappy', None, 0.60, 0.15, 1.15),
    'hiccup': ('Chappy', None, 0.95, 0.55, 1.0), 'firework': ('Chappy', 'Chappy/TentenChappy', 0.03, 0.9, 0.95),
    'balloon': ('Chappy', None, 0.57, 0.45, 1.0), 'magnet': ('Chappy', None, 0.60, 0.15, 0.7), 'shy': ('Chappy', None, 0.96, 0.35, 1.1),
    'king': ('Chappy', None, 0.78, 0.55, 0.7), 'lantern': ('Chappy', None, 0.63, 0.5, 0.6), 'twin': ('Chappy', None, 0.0, 0.05, 0.9),
    'swapper': ('Chappy', None, 0.48, 0.5, 0.85), 'leech': ('Chappy', None, 0.93, 0.6, 0.45), 'stone': ('Chappy', None, 0.08, 0.2, 0.75),
    'glutton': ('Chappy', 'Chappy/TentenChappy', 0.07, 0.7, 0.8), 'magician': ('Chappy', None, 0.75, 0.45, 0.85),
    'bodyguard': ('Chappy', 'Chappy/IceChappy', 0.60, 0.25, 0.75), 'mendernight': ('Chappy', None, 0.36, 0.5, 0.9),
    'puffback': ('Kochappy', 'Kochappy/TenKochappy', 0.13, 0.7, 1.0), 'bombshell': ('Kochappy', 'Kochappy/NightKochappy', 0.02, 0.7, 0.6),
    'mender': ('Kochappy', None, 0.35, 0.5, 1.0), 'bobble': ('Kochappy', None, 0.92, 0.55, 1.0), 'hotfoot': ('Kochappy', None, 0.05, 0.9, 0.85),
    'jackpot': ('Kochappy', 'Kochappy/TenKochappy', 0.12, 0.8, 1.05), 'porcupine': ('Kochappy', None, 0.08, 0.6, 0.65),
    'party': ('Kochappy', 'Kochappy/TenKochappy', 0.45, 0.55, 0.95), 'blink': ('Kochappy', None, 0.70, 0.5, 0.8),
    'coward': ('Kochappy', None, 0.15, 0.4, 1.05), 'rewind': ('Kochappy', None, 0.60, 0.5, 0.9), 'chameleon': ('Kochappy', 'Kochappy/KinoKochappy', 0.30, 0.6, 0.85),
    'piggyback': ('Kochappy', None, 0.97, 0.45, 1.05), 'shadow': ('Kochappy', 'Kochappy/NightKochappy', 0.70, 0.3, 0.45),
    'bombnight': ('Kochappy/NightKochappy', None, 0.0, 0.7, 0.6), 'mosscap': ('Kochappy/KinoKochappy', None, 0.28, 0.7, 0.85),
    'thunderhop': ('Frog', None, 0.14, 0.85, 1.0), 'bombhop': ('Frog', None, 0.02, 0.7, 0.75), 'icehop': ('Frog', 'Frog/IceFrog', None, 1.0, 1.0),
    'moonhop': ('Frog', None, 0.60, 0.1, 0.85), 'seekerhop': ('Frog', None, 0.0, 0.75, 0.85),
    'wardflea': ('Nomi', None, 0.58, 0.5, 0.9), 'goldflea': ('Nomi', None, 0.12, 0.8, 1.05), 'thief': ('Nomi', None, 0.60, 0.1, 0.45),
    'snapper': ('Kogani', None, 0.03, 0.8, 0.85), 'hermit': ('Kogani', None, 0.55, 0.5, 0.85),
    'toxicdisco': ('DiscoDamagumo', None, 0.28, 0.55, 0.7), 'lavadisco': ('DiscoDamagumo', None, 0.03, 0.7, 0.75), 'ravedisco': ('DiscoDamagumo', None, 0.85, 0.55, 0.85),
    'stormhog': ('Tank/WaterTank', None, 0.14, 0.6, 0.9), 'gusthog': ('Tank/WaterTank', None, 0.55, 0.35, 1.0),
    'pinatablinnow': ('Tobiuo', None, 0.93, 0.6, 0.95), 'bombsnagret': ('BabyCrow', None, 0.02, 0.6, 0.75),
    'menderbear': ('KumaKochappy', None, 0.35, 0.45, 0.95), 'grudgebear': ('KumaChappy', None, 0.98, 0.8, 0.55),
    'gloomking': ('KingChappy', None, 0.78, 0.45, 0.5), 'stormfrog': ('BigFrog', None, 0.15, 0.6, 0.85), 'hoardqueen': ('BigUjinko', None, 0.12, 0.6, 0.95),
    'twintitan': ('BigTank', None, 0.92, 0.6, 0.8), 'clockqueen': ('Queen', None, 0.10, 0.5, 0.9), 'mirrorking': ('BigKingChappy', None, 0.60, 0.1, 0.95),
    'vortexrat': ('Billy', None, 0.50, 0.5, 0.85), 'avalanche': ('BigTank/BigIceTank', None, None, 1.0, 1.0), 'conductor': ('NiseBoss', None, 0.12, 0.7, 0.95),
}
_KEEP_DEFORM = {'grudge', 'stilt', 'gorging', 'puffback', 'king', 'glutton', 'porcupine', 'coward', 'bodyguard', 'hoardqueen', 'stone', 'mossback',
                'moonhop', 'bombhop', 'balloon', 'jackpot', 'thunderhop'}   # the subtle ones + bodies 2026-11-24


def _natural(hue, sat, val):
    if hue is None and sat == 1.0 and val == 1.0:
        return lambda im: im
    return lambda im: hsv_shift(im, hue=hue, sat=sat, val=val, keep_white=0.8)


_old = dict(SKINS)
SKINS = {}
for _cid, (_base, _mesh, _h, _s, _v) in _N.items():
    _opt = {}
    if _mesh:
        _opt['mesh'] = _mesh
    _o = _old.get(_cid)
    if _cid in _KEEP_DEFORM and _o and len(_o) > 2 and isinstance(_o[2], dict) and _o[2].get('deform'):
        _opt['deform'] = _o[2]['deform']
    SKINS[_cid] = (_base, _natural(_h, _s, _v), _opt) if _opt else (_base, _natural(_h, _s, _v))
_OLD_PROPS = dict(PROPS)
# 2026-11-24 BODIES (user: "just colour swaps ... dont have a different body"): body features grown onto the surface, natural colours with
# texture, fitted to the rig (fit_prop) - a pilot of four, judged from in-game pictures before the rest. No treasure props, no glow.
PROPS = {
    'mossback': [dict(_OLD_PROPS['mossback'][0], colors={'PartA': (78, 112, 46)}, scale=[1.35, 1.35, 1.1])],
    'porcupine': [dict(_OLD_PROPS['porcupine'][0], colors={'PartA': (92, 70, 48)}, scale=[0.75, 1.0, 0.8])],
    'grudge': [dict(_OLD_PROPS['grudge'][0], colors={'PartA': (214, 204, 180)})],
    'sporecap': [dict(_OLD_PROPS['sporecap'][0], colors={'PartA': (150, 72, 44), 'PartB': (226, 214, 192)})],
    # the rest of the bodies (designs/wild-bodies-plan.md), same rules: grown on, natural textured colour, judged from pictures
    'puffback': [dict(_OLD_PROPS['puffback'][0], colors={'PartA': (196, 168, 96)}, scale=[0.45, 0.6, 0.45])],
    'warded': [{'part': 'frill', 'colors': {'PartA': (118, 128, 146)}, 'bone': 'B_j000', 'f': 0, 'lift': -2, 'scale': [1.1, 1.3, 1.1]}],
    'mender': [dict(_OLD_PROPS['mossback'][0], colors={'PartA': (122, 160, 84)}, scale=[0.8, 0.8, 0.7])],
    'hermit': [{'part': 'shell', 'colors': {'PartA': (186, 164, 132)}, 'bone': 'B_j000', 'f': 0, 'lift': -1, 'scale': [0.9, 0.9, 0.9]}],
    'pinata': [{'part': 'frill', 'colors': {'PartA': (222, 138, 92)}, 'bone': 'B_j000', 'f': 0, 'lift': -2, 'scale': [1.0, 1.2, 1.0]}],
    'party': [{'part': 'frill', 'colors': {'PartA': (118, 166, 156)}, 'bone': 'B_j000', 'f': 0, 'lift': -2, 'scale': [0.5, 0.6, 0.5]}],
    'disco': [{'part': 'crest', 'colors': {'PartA': (168, 92, 120)}, 'bone': 'F_j000', 'f': -6, 'lift': -3, 'scale': [1.0, 1.0, 1.0]}],
    'king': [dict(_OLD_PROPS['mossback'][0], colors={'PartA': (150, 112, 62)}, scale=[1.0, 1.2, 0.9], f=6)],
    'magnet': [dict(_OLD_PROPS['grudge'][0], colors={'PartA': (82, 82, 88)}, scale=[0.8, 0.8, 0.8])],
    'lantern': [{'part': 'lure', 'colors': {'PartA': (82, 62, 46), 'PartB': (226, 208, 150)}, 'bone': 'F_j000', 'f': -4, 'lift': -3, 'scale': [1.0, 1.0, 1.0]}],
}
# bodies: shape changes for creatures without a part
SKINS['mimic'] = ('Chappy', _natural(0.10, 0.5, 0.9), {'deform': [{'op': 'squash', 's': 0.85}, {'op': 'warts', 'amp': 0.04, 'seed': 91}]})


# ======================================================================================================================================
# 2026-11-24 GLUED PIECES (user: "you can glue stuff onto it and change the body without changing the skeleton"): a piece made from the
# creature's own surface - the patch of the body that one bone carries (skin weights from the GLB), offset outwards into a shell, so it hugs
# the body exactly; it is attached to that bone with no offset (part frame = the bone's frame), so it moves with the body.
_SKIN = {}


def _skin(spec):
    """(positions m Y-up, normals, dominant bone name per vertex, triangles, bone names, inverse bind matrices) from the GLB cache"""
    if spec in _SKIN:
        return _SKIN[spec]
    import json as _j, struct as _s
    d, n = spec.split('/') if '/' in spec else (spec, spec)
    pkg = '/Game/Carrot4/Characters/Teki/%s/SK_chr_%s_00' % (d, n)
    from . import gamemeshes as GM
    b = open(GM.export_glbs([pkg])[pkg], 'rb').read(); ln = _s.unpack_from('<I', b, 12)[0]; j = _j.loads(b[20:20 + ln]); bin_ = b[20 + ln + 8:]
    CT = {5126: ('f', 4), 5123: ('H', 2), 5121: ('B', 1), 5125: ('I', 4)}; NC = {'SCALAR': 1, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16, 'VEC2': 2}
    def acc(i):
        a = j['accessors'][i]; bv = j['bufferViews'][a['bufferView']]; off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
        fmt, sz = CT[a['componentType']]; k = NC[a['type']]; st = bv.get('byteStride') or sz * k
        dt = {'f': '<f4', 'H': '<u2', 'B': 'u1', 'I': '<u4'}[fmt]
        raw = np.frombuffer(bin_, np.uint8, count=st * (a['count'] - 1) + sz * k, offset=off)
        idx = np.arange(a['count'])[:, None] * st + np.arange(sz * k)[None, :]
        return np.frombuffer(raw[idx].tobytes(), dt).reshape(a['count'], k).astype(np.float64)
    names = [j['nodes'][i]['name'] for i in j['skins'][0]['joints']]
    P, N, J, W, F, base = [], [], [], [], [], 0
    for pr in j['meshes'][0]['primitives']:
        A = pr['attributes']; p_ = acc(A['POSITION'])
        P.append(p_); N.append(acc(A['NORMAL'])); J.append(acc(A['JOINTS_0'])); W.append(acc(A['WEIGHTS_0']))
        F.append(acc(pr['indices']).reshape(-1, 3).astype(int) + base); base += len(p_)
    P, N, J, W, F = (np.concatenate(x) for x in (P, N, J, W, F))
    dom = np.array([names[int(J[i][int(np.argmax(W[i]))])] for i in range(len(P))])
    ibm = acc(j['skins'][0]['inverseBindMatrices']).reshape(-1, 4, 4)
    _SKIN[spec] = (P, N, dom, F, names, ibm)
    return _SKIN[spec]


def surface_piece(cid, spec, bone, above=0.5, facing=0.3, lift=0.4, depth=2.5, bumps=2.0, seed=1, deform=None, style='lumpy', n=5):
    """a shell over the part of the body that 'bone' carries, facing up and above 'above' x height: inner face 'lift' cm off the skin,
    outer face 'depth' cm plus soft lumps of up to 'bumps' cm; returns the JSON file for cook/blender_parts.py (kind 'surface')"""
    P, N, dom, F, names, ibm = _skin(spec)
    pc = P[:, [0, 2, 1]] * 100.0; nc = N[:, [0, 2, 1]]                           # model cm, Z up
    if deform:
        from . import meshdeform as MDF
        dd, nn = spec.split('/') if '/' in spec else (spec, spec)
        ops2, ref = MDF.resolve('/Game/Carrot4/Characters/Teki/%s/SK_chr_%s_00' % (dd, nn), deform)
        pc = MDF.deform(pc, ops2, ref, nc).astype(np.float64)
    lo, hi = pc.min(axis=0), pc.max(axis=0)
    sel = (dom == bone) & (nc[:, 2] > facing) & (pc[:, 2] > lo[2] + above * (hi[2] - lo[2]))
    tri = F[sel[F].all(axis=1)]
    if style == 'plates' and len(tri):                                            # armour: bands across the back with gaps between them
        cy_ = pc[tri][:, :, 1].mean(axis=1); y0_, y1_ = cy_.min(), cy_.max()
        fr = (cy_ - y0_) / max(y1_ - y0_, 1e-6) * n; ph = fr - np.floor(fr)
        tri = tri[(ph > 0.1) & (ph < 0.9)]
    if len(tri) < 4:
        raise RuntimeError('surface piece %s: only %d triangles on %s' % (cid, len(tri), bone))
    used = np.unique(tri); remap = -np.ones(len(pc), int); remap[used] = np.arange(len(used))
    v, n = pc[used], nc[used] / np.maximum(np.linalg.norm(nc[used], axis=1, keepdims=True), 1e-9)
    rng = np.random.default_rng(seed); g = rng.normal(size=6)
    lump = 0.5 + 0.5 * np.sin(v[:, 0] * 0.21 + g[0]) * np.sin(v[:, 1] * 0.19 + g[1]) * np.sin(v[:, 2] * 0.23 + g[2])
    if style == 'shaggy':                                                         # fur: many short tufts
        lump = np.abs(np.sin(v[:, 0] * 0.55 + g[3]) * np.sin(v[:, 1] * 0.6 + g[4]) * np.sin(v[:, 2] * 0.5 + g[5])) ** 0.6
    elif style == 'plates':
        lump = np.full(len(v), 0.5)
    inner, outer = v + n * lift, v + n * (depth + bumps * lump)[:, None]
    t = remap[tri]; m = len(v)
    faces = [list(f) for f in t] + [[f[0] + m, f[2] + m, f[1] + m] for f in t]       # outer (as the skin), inner (reversed)
    from collections import Counter
    ec = Counter(tuple(sorted(e)) for f in t for e in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])))
    for f in t:                                                                    # walls along the open rim
        for a_, b_ in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
            if ec[tuple(sorted((a_, b_)))] == 1:
                faces.append([b_, a_, a_ + m]); faces.append([b_, a_ + m, b_ + m])
    allv = np.concatenate([outer, inner])                                          # model cm Z up -> GLB metres Y up -> bone frame
    g_m = np.concatenate([allv[:, [0, 2, 1]] / 100.0, np.ones((len(allv), 1))], axis=1)
    loc = (ibm[names.index(bone)].T @ g_m.T).T[:, :3]                             # glTF bone frame, metres
    part = loc[:, [0, 2, 1]]                                                       # Y/Z swap (glTF -> Unreal axes); checked from an in-game picture
    out = config.CACHE / 'surface' / ('%s_%s.json' % (cid, bone)) if hasattr(config, 'CACHE') else Path('/tmp') / ('%s_%s.json' % (cid, bone))
    out.parent.mkdir(parents=True, exist_ok=True)
    import json as _j
    out.write_text(_j.dumps({'verts': part.round(5).tolist(), 'faces': [[int(i) for i in f] for f in faces]}))
    return str(out), len(used), len(faces)


def anchor(spec, bone, side=0, inset=0.45):
    """a spot on the body for a sculpted bump, from the skin weights: the highest up-facing vertex that 'bone' carries, on the given side
    (x < 0: -1, x > 0: +1, 0 = middle), at least 'inset' of the region's half width out from the middle; model cm, Z up"""
    P, N, dom, F, names, ibm = _skin(spec)
    pc = P[:, [0, 2, 1]] * 100.0; nc = N[:, [0, 2, 1]]
    m = (dom == bone) & (nc[:, 2] > 0.4)
    q = pc[m]
    if side:
        half = np.abs(q[:, 0]).max()
        q = q[(np.sign(q[:, 0]) == side) & (np.abs(q[:, 0]) >= inset * half)]
    else:
        ax = np.abs(q[:, 0]); q = q[ax <= max(np.sort(ax)[min(len(ax) - 1, 7)], 0.25 * ax.max())]     # the 8+ nearest the middle
        hi = q[int(np.argmax(q[:, 2]))]
        return [0.0, round(float(hi[1]), 1), round(float(hi[2]), 1)]                                        # on the centre line
    return [round(float(v), 1) for v in q[int(np.argmax(q[:, 2]))]]

_MOSS_SRC = None
try:
    _MOSS_SRC = surface_piece('mossback', 'Chappy/Chappy', 'B_j000', above=0.5, facing=0.3, lift=0.3, depth=6.0, bumps=4.0, seed=4,
                              deform=(SKINS['mossback'][2] if len(SKINS['mossback']) > 2 else {}).get('deform'))[0]
except Exception as _e:                                                            # never break the look table over a piece
    print('surface piece mossback failed:', _e)
PROPS = {}                                                     # user 2026-11-24: no generic stuck-on parts - only glued pieces from the body itself
if _MOSS_SRC:
    PROPS['mossback'] = [{'part': 'surface', 'src': _MOSS_SRC, 'bone': 'B_j000', 'exact': True, 'loc': [0.0, 0.0, 0.0], 'rot': [0.0, 0.0, 0.0],
                          'scale': [1.0, 1.0, 1.0], 'colors': {'PartA': (70, 104, 42)}}]

# Grudge Bulborb: two blunt horns sculpted out of the crown of its head (anchored on the head bone's own vertices: they move with the head)
try:
    _gh = [anchor('Chappy/Chappy', 'F_j001', -1), anchor('Chappy/Chappy', 'F_j001', 1)]
    SKINS['grudge'] = (SKINS['grudge'][0], SKINS['grudge'][1], {'deform': [{'op': 'bump', 'pos': _gh, 'r': 0.08, 'h': 0.5, 'lean': [0, -0.5, 0.4]}]})
except Exception as _e:
    print('grudge horns failed:', _e)

# 2026-11-24 more bodies (anchored sculpts: grown out of the creature's own skin, moving with its own bones; glued layers from its own back)
def _add_deform(cid, ops):
    sk = SKINS[cid]; opt = dict(sk[2]) if len(sk) > 2 else {}
    opt['deform'] = list(opt.get('deform') or []) + ops
    SKINS[cid] = (sk[0], sk[1], opt)


try:
    _crownL, _crownR, _crownM = anchor('Chappy/Chappy', 'F_j001', -1), anchor('Chappy/Chappy', 'F_j001', 1), anchor('Chappy/Chappy', 'F_j001', 0)
    _add_deform('magnet', [{'op': 'bump', 'pos': [_crownL, _crownR], 'r': 0.07, 'h': 0.3, 'lean': [0.0, 0.2, 0.6]}])          # short iron horns
    _add_deform('disco', [{'op': 'bump', 'pos': [_crownM], 'r': 0.13, 'h': 0.22, 'lean': [0, -0.7, 0.3]}])                    # a swept-back crest
    _add_deform('king', [{'op': 'bump', 'pos': [_crownM], 'r': 0.12, 'h': 0.16}])                                               # a raised crown dome
    _add_deform('lantern', [{'op': 'bump', 'pos': [_crownM], 'r': 0.085, 'h': 0.32, 'lean': [0, 0.6, 0.4]}])                  # an angler's lure stalk
    _add_deform('bodyguard', [{'op': 'ridge', 'y0': 0.1, 'y1': 0.65, 'h': 0.2, 'r': 0.07}])                                    # an armoured spine
except Exception as _e:
    print('anchored sculpts failed:', _e)
for _cid, _kw, _rgb in (('sporecap', dict(above=0.55, facing=0.35, lift=0.3, depth=6.0, bumps=2.0, seed=7), (138, 62, 42)),       # a mushroom cap over the back
                        ('mender', dict(above=0.5, facing=0.35, lift=0.3, depth=4.0, bumps=3.0, seed=9), (112, 150, 78))):        # a light moss
    try:
        _src = surface_piece(_cid, 'Chappy/TentenChappy' if _cid == 'sporecap' else 'Kochappy/Kochappy', 'B_j000',
                             deform=(SKINS[_cid][2] if len(SKINS[_cid]) > 2 else {}).get('deform'), **_kw)[0]
        PROPS[_cid] = [{'part': 'surface', 'src': _src, 'bone': 'B_j000', 'exact': True, 'loc': [0.0, 0.0, 0.0], 'rot': [0.0, 0.0, 0.0],
                        'scale': [1.0, 1.0, 1.0], 'colors': {'PartA': _rgb}}]
    except Exception as _e:
        print('glued piece', _cid, 'failed:', _e)

# 2026-11-24 dwarfs + wollyhops (plan: Puffback short puffer spines, Party a ruffled ridge, Seeker two brow nubs)
try:
    _add_deform('puffback', [{'op': 'spikes', 'n': 12, 'h': 0.12, 'above': 0.4, 'r': 0.12, 'seed': 12}])
    _add_deform('party', [{'op': 'ridge', 'y0': 0.15, 'y1': 0.7, 'h': 0.18, 'r': 0.08}])
    _add_deform('seekerhop', [{'op': 'bump', 'pos': [anchor('Frog/Frog', 'B_j000', -1), anchor('Frog/Frog', 'B_j000', 1)], 'r': 0.1, 'h': 0.2, 'lean': [0, 0.3, 0.5]}])
except Exception as _e:
    print('dwarf/wollyhop sculpts failed:', _e)


# ======================================================================================================================================
# 2026-11-24 BODY SHAPES (user: "make them all look really distinct ... different body shapes and stuff"; sketches artifact QsFHvbbQydaWCo4XwpUjAT).
# Whole-body form per creature, applied after its features (so horns etc. follow the new body). Bone proportions live in the code mod (kShapes).
def _st(x=1.0, y=1.0, z=1.0): return {'op': 'stretch', 'x': x, 'y': y, 'z': z}
def _tp(back, front): return {'op': 'taper', 'back': back, 'front': front}
def _hu(h, y0=0.4): return {'op': 'hunch', 'h': h, 'y0': y0}
def _sg(h, y0=0.5): return {'op': 'sag', 'h': h, 'y0': y0}
def _in(s): return {'op': 'inflate', 's': s}

_BODIES = {
    # Bulborbs
    'mossback': [_hu(0.14, 0.45), _st(1.05, 1.0, 1.0)],              # heavy, humped under the moss
    'warded': [_st(1.15, 1.0, 0.9)],                                  # broad and low, like a pill bug
    'pinata': [_in(0.12), _sg(0.12)],                                 # overstuffed, sagging belly
    'gorging': [_st(1.25, 1.05, 0.85), _sg(0.16)],                    # wider than tall, belly dragging
    'grudge': [_tp(0.85, 1.2)],                                       # front-heavy, big angry head
    'mimic': [_in(0.15)],                                             # round as a ball
    'stilt': [_st(0.85, 0.9, 1.0)],                                   # slim body on stilts
    'disco': [_tp(0.95, 1.1)],
    'sporecap': [_hu(0.1, 0.45)],
    'frostbulborb': [_st(1.0, 1.05, 1.12)],                           # tall
    'ghost': [_st(0.8, 1.05, 1.2), _tp(0.75, 1.0)],                   # thin, tall, fading to the tail
    'hiccup': [_sg(0.18, 0.62)],                                      # throat pouch
    'firework': [_st(1.0, 1.15, 0.9)],                                # long
    'balloon': [_st(0.85, 0.85, 0.9)],                                # small under its bladder
    'magnet': [_st(1.1, 0.95, 0.95)],                                 # blocky
    'shy': [_tp(1.0, 0.85)],                                          # small head
    'king': [_in(0.08), _hu(0.08, 0.5)],
    'lantern': [_tp(1.1, 0.95)],
    'twin': [_st(0.9, 1.1, 1.0)],                                     # slender
    'swapper': [_st(1.0, 0.9, 1.1)],                                  # compact, tall
    'leech': [_st(0.85, 1.3, 0.75)],                                  # long and low
    'stone': [_st(1.15, 1.0, 0.85)],                                  # slab
    'magician': [_tp(0.85, 1.05), _st(1.0, 1.05, 1.1)],
    'bodyguard': [_st(1.25, 1.0, 0.95)],                              # broad shoulders
    'glutton': [_in(0.22), _sg(0.1)],                                 # nearly round
    'mendernight': [_hu(0.1, 0.45)],
    # Dwarfs
    'puffback': [_in(0.12)],                                          # on top of its own inflate: a ball
    'bombshell': [_st(1.15, 1.0, 0.85)],                              # flat, crusty
    'mender': [_hu(0.12, 0.45)],
    'jackpot': [_in(0.1), _sg(0.15, 0.6)],                            # bulging pouch
    'porcupine': [_hu(0.1, 0.4)],
    'coward': [_tp(1.1, 0.8)],                                        # hunched, small head
    'rewind': [_hu(0.2, 0.4)],                                        # round shell back
    'shadow': [_st(0.9, 1.25, 0.8)],                                  # long, low, slinking
    'mosscap': [_hu(0.12, 0.45)],
    'menderbear': [_hu(0.1, 0.45)],
    'chameleon': [_st(0.9, 1.1, 1.05)],
    # Wollyhops
    'bombhop': [_sg(0.15)],
    'icehop': [_st(1.0, 1.0, 1.15)],
    'moonhop': [_st(1.05, 1.05, 0.85)],
    'seekerhop': [_st(0.9, 1.1, 1.0)],
    'thunderhop': [_hu(0.08, 0.5)],
    # others
    'goldflea': [_in(0.18)],
    'thief': [_st(0.85, 1.2, 0.9)],
    'stormhog': [_hu(0.15, 0.45)],
    'gusthog': [{'op': 'snout', 's': 0.35}, _st(1.1, 1.0, 1.0)],
    'pinatablinnow': [_in(0.2)],
    'hoardqueen': [_sg(0.1)],
}
_AMP = 1.8                                                     # 2026-11-24: first pass moved 2-7 cm only - not "really distinct"
def _amp(o):
    o = dict(o)
    if o['op'] == 'stretch':
        for k in 'xyz': o[k] = 1.0 + (o[k] - 1.0) * _AMP
    elif o['op'] == 'taper':
        o['back'] = 1.0 + (o['back'] - 1.0) * _AMP; o['front'] = 1.0 + (o['front'] - 1.0) * _AMP
    elif o['op'] == 'hunch':
        o['h'] = o['h'] * _AMP
    return o
_BODIES = {k: [_amp(o) for o in v] for k, v in _BODIES.items()}
for _cid, _ops in _BODIES.items():
    if _cid in SKINS:
        _add_deform(_cid, _ops)
    else:
        print('body shape: no look entry for', _cid)


def _glue(cid, spec, bone, rgb, **kw):                          # glued pieces again, on the final body (they follow its shape)
    try:
        src = surface_piece(cid, spec, bone, deform=(SKINS[cid][2] if len(SKINS[cid]) > 2 else {}).get('deform'), **kw)[0]
        PROPS[cid] = [{'part': 'surface', 'src': src, 'bone': bone, 'exact': True, 'loc': [0.0, 0.0, 0.0], 'rot': [0.0, 0.0, 0.0],
                       'scale': [1.0, 1.0, 1.0], 'colors': {'PartA': rgb}}]
    except Exception as _e:
        print('glued piece', cid, 'failed:', _e)


_glue('mossback', 'Chappy/Chappy', 'B_j000', (70, 104, 42), above=0.5, facing=0.3, lift=0.3, depth=6.0, bumps=4.0, seed=4)
_glue('sporecap', 'Chappy/TentenChappy', 'B_j000', (138, 62, 42), above=0.55, facing=0.35, lift=0.3, depth=6.0, bumps=2.0, seed=7)
_glue('mender', 'Kochappy/Kochappy', 'B_j000', (112, 150, 78), above=0.5, facing=0.35, lift=0.3, depth=4.0, bumps=3.0, seed=9)

# 2026-11-24 more glued pieces per sketch: armour plates, fur hoods; the Balloon's bladder is sculpted (one big soft bump on the back)
_glue('warded', 'Chappy/IceChappy', 'B_j000', (150, 166, 176), above=0.45, facing=0.25, lift=0.5, depth=5.0, bumps=0.0, seed=2, style='plates', n=5)
_glue('bodyguard', 'Chappy/IceChappy', 'B_j000', (140, 118, 96), above=0.5, facing=0.3, lift=0.5, depth=6.0, bumps=0.0, seed=3, style='plates', n=4)
_glue('stone', 'Chappy/Chappy', 'B_j000', (143, 139, 132), above=0.45, facing=0.25, lift=0.5, depth=7.0, bumps=5.0, seed=5, style='plates', n=3)
_glue('shadow', 'Kochappy/NightKochappy', 'B_j000', (34, 37, 47), above=0.45, facing=0.25, lift=0.3, depth=3.0, bumps=4.0, seed=6, style='shaggy')
_glue('gloomking', 'KingChappy/KingChappy', 'T_j002', (42, 42, 60), above=0.5, facing=0.3, lift=0.5, depth=8.0, bumps=12.0, seed=8, style='shaggy')
try:
    _add_deform('balloon', [{'op': 'bump', 'pos': [anchor('Chappy/Chappy', 'B_j000', 0)], 'r': 0.2, 'h': 0.32, 'lean': [0, -0.2, 1.0]}])
except Exception as _e:
    print('balloon bladder failed:', _e)



# ======================================================================================================================================
# 2026-11-24 NEW BODIES (user: "really distinct due to colour blindness ... already a lot of bulborbs"; approved table): 45 creatures moved to
# other game creatures (samples/wild_clones.py). They keep the game's own multi-colour textures - only a thematic brightness / saturation change
# where the name asks for it - and drop every Bulborb sculpt and glued piece (those were made for the Bulborb skeleton).
_REBASED = {   # id: (mesh spec, sat x, val x)
    'mossback': ('Miulin/Miulin', 1.0, 0.9), 'warded': ('Futakuchi/Futakuchi', 0.8, 1.0), 'pinata': ('Kemekuji/Kemekuji', 1.15, 1.05),
    'gorging': ('Sakadachi/Sakadachi', 1.0, 1.0), 'mimic': ('Yamashinju/Yamashinju', 1.0, 1.0), 'disco': ('Kogane/OoKogane', 1.0, 1.0),
    'sporecap': ('BikkuriKinoko/BikkuriKinoko', 0.85, 0.95), 'frostbulborb': ('YakiSenbei/IceSenbei', 0.7, 1.1),
    'ghost': ('KareHambo/KareHambo', 0.35, 1.15), 'hiccup': ('Patroller/Patroller', 1.0, 1.0), 'firework': ('Otakara/Otakara', 1.0, 1.0),
    'balloon': ('Mar/Mar', 0.85, 1.08), 'magnet': ('ElecMushi/ElecMushi', 0.35, 0.8), 'shy': ('Baby/Baby', 0.8, 1.1),
    'lantern': ('Arikui/Arikui', 1.0, 0.9), 'twin': ('NiseZako/NiseZako', 1.0, 1.0), 'swapper': ('Sarai/Sarai', 1.0, 1.0),
    'leech': ('NumaSuitori/NumaSuitori', 0.8, 0.7), 'stone': ('Iwakko/Iwakko', 0.3, 0.9), 'magician': ('Tobinko/Tobinko', 0.9, 0.85),
    'bodyguard': ('Rusher/Rusher', 1.0, 0.9), 'glutton': ('Suitori/Suitori', 1.0, 1.0), 'puffback': ('Hariuo/Hariuo', 1.0, 1.0),
    'bombshell': ('Kogane/GasKogane', 0.6, 0.7), 'mender': ('Kurione/Kurione', 0.9, 1.0), 'hotfoot': ('Kajiokoshi/Kajiokoshi', 1.0, 1.0),
    'jackpot': ('PanModoki/PanModoki', 1.1, 1.05), 'porcupine': ('Hari/Hari', 0.9, 0.9), 'party': ('MiniMochi/MiniMochi', 1.0, 1.0),
    'blink': ('UjinkoA/UjinkoA', 1.0, 1.0), 'coward': ('Shijimi/RedShijimi', 0.8, 1.0), 'rewind': ('Shako/Shako', 1.0, 1.0),
    'chameleon': ('BikkuriGiku/BikkuriGiku', 1.0, 1.0), 'piggyback': ('TamagoMushi/TamagoMushi', 1.0, 1.0),
    'shadow': ('ThrowEater/ThrowEater', 0.6, 0.55), 'thief': ('UjinkoB/UjinkoB', 0.7, 0.75), 'moonhop': ('MaroFrog/MaroFrog', 0.2, 0.95),
    'bombhop': ('Awadako/Awadako', 0.8, 0.8), 'seekerhop': ('TobiKaburi/TobiKaburi', 1.0, 1.0), 'gusthog': ('Hanachirashi/Hanachirashi', 0.9, 1.05),
    'toxicdisco': ('HageDamagumo/HageDamagumo', 1.0, 1.0), 'ravedisco': ('DamagumoCannon/DamagumoCannon', 1.0, 1.0),
    'mosscap': ('Kajiokoshi/KinoKajiokoshi', 1.0, 1.0), 'bombnight': ('Otakara/GasOtakara', 0.7, 0.8), 'mendernight': ('Kurione/Kurione', 0.7, 0.6),
}
for _cid, (_spec, _sat, _val) in _REBASED.items():
    PROPS.pop(_cid, None)
    if _sat == 1.0 and _val == 1.0:                             # no change asked: the game's own materials, untouched (no copies at all)
        SKINS.pop(_cid, None)
    else:
        SKINS[_cid] = (_spec, _natural(None, _sat, _val), {})


# ======================================================================================================================================
# 2026-11-25 DESIGNS (user: "Make design for all the enemies and make them all"): samples/wild_designs.py is the one table for every
# creature on a new body - its shape ops (fold-checked) and natural colour (saturation / brightness of the game's own texture).
import sys as _sys
from pathlib import Path
_sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'samples'))
import wild_designs as _WD
for _cid, (_body, _ops, _sw, _sat, _val, _lw) in _WD.D.items():
    if _cid in _REBASED:
        _spec = _REBASED[_cid][0]
        if _ops or _sat != 1.0 or _val != 1.0:
            SKINS[_cid] = (_spec, _natural(None, _sat, _val), {'deform': list(_ops)} if _ops else {})
        else:
            SKINS.pop(_cid, None)                               # nothing to change: the game's own materials, untouched
    elif _cid in SKINS and _ops:                                # a creature that keeps its recolour (gold flea): only the shape added
        _add_deform(_cid, list(_ops))
