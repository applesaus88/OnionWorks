"""Textures for the game models in the 3D view: each model part's material -> its base-colour texture (Diffuse_01 / Color_01 / Texture ...,
following parent material instances), exported once to cache/tex as PNG (CUE4Parse, same tool as the icons).

  info(pkgs)        {pkg: [{start, count, material, tex}]} - face ranges per material in the editor's mesh layout; tex = texture name or None
  tex_path(name)    cached PNG of a texture
"""
import json, os, re, shutil, subprocess, tempfile, threading
from pathlib import Path

from . import config, gamemeshes as GM, meshio

TEX = config.CACHE / 'tex'
COLOR_PARAMS = ('Diffuse_01', 'Color_01', 'BaseColor', 'Texture', 'Texture_01', 'BaseMap', 'Diffuse_02')
_lock = threading.Lock()
_mi = None


def _material_index():
    """material asset name -> its asset JSON (MI_ / M_ / MaterialInstance), cached on disk"""
    global _mi
    if _mi is not None:
        return _mi
    cp = config.CACHE / 'material_index.json'
    if cp.exists():
        _mi = json.load(open(cp)); return _mi
    root = config.ASSETS_JSON / 'Carrot4/Content'
    _mi = {}
    for f in root.rglob('M*_*.uasset.json'):
        if f.name.startswith(('MI_', 'M_')):
            _mi.setdefault(f.name[:-len('.uasset.json')], str(f))
    config.CACHE.mkdir(exist_ok=True)
    json.dump(_mi, open(cp, 'w'))
    return _mi


_mil = None


def _mi_path(name):
    """the material's asset JSON; names may differ in case from the file (Serene Shores jelly palm: object MI_..._Stem in package MI_..._stem)"""
    global _mil
    idx = _material_index()
    p = idx.get(name)
    if p is None and name:
        if _mil is None:
            _mil = {k.lower(): v for k, v in idx.items()}
        p = _mil.get(name.lower())
    if p is None and name:                                  # a material of an imported mod (tsuchi / Kadan map): from the project's files
        from . import modgeom
        p = modgeom.material_json(name)
    return p


def color_texture(material, depth=0):
    """'/Game/.../T_x' of the material's base colour, or None"""
    p = _mi_path(material)
    if not p or depth > 4:
        return None
    try:
        d = json.load(open(p))
    except Exception:
        return None
    for e in d.get('exports', []):
        pr = e.get('properties') or {}
        tv = {t['ParameterInfo']['Name']: (t.get('ParameterValue') or {}).get('object') for t in pr.get('TextureParameterValues') or [] if isinstance(t, dict)}
        for k in COLOR_PARAMS:
            if tv.get(k):
                return tv[k].split('.')[0]
        par = (pr.get('Parent') or {}).get('object') if isinstance(pr.get('Parent'), dict) else None
        if par:
            return color_texture(par.split('.')[-1], depth + 1)
    return None


def _layer_textures(material, depth=0):
    """{'Diffuse_01': '/Game/.../T_x', 'Diffuse_02': ...} of a two-layer ground material (its own values first, then its parents')"""
    p = _mi_path(material)
    if not p or depth > 4:
        return {}
    try:
        d = json.load(open(p))
    except Exception:
        return {}
    out = {}
    for e in d.get('exports', []):
        pr = e.get('properties') or {}
        for t in pr.get('TextureParameterValues') or []:
            if isinstance(t, dict) and t['ParameterInfo']['Name'] in ('Diffuse_01', 'Diffuse_02') and (t.get('ParameterValue') or {}).get('object'):
                out.setdefault(t['ParameterInfo']['Name'], t['ParameterValue']['object'].split('.')[0])
        par = (pr.get('Parent') or {}).get('object') if isinstance(pr.get('Parent'), dict) else None
        if par and len(out) < 2:
            for k, v in _layer_textures(par.split('.')[-1], depth + 1).items():
                out.setdefault(k, v)
    return out


def main_layer(material):
    """1 or 2: which texture of a game ground material (M_stg_Ground_Layer_* masters: Diffuse_01 + Diffuse_02, blended by vertex alpha) is the one
    its name is about - MI_..._SandHill01_DrySand01 shows Diffuse_02 (DrySand01), MI_..._SandHill01_WetSand01 shows Diffuse_01 (WetSand01).
    In the game's meshes alpha 255 shows Diffuse_02 and alpha 0 Diffuse_01 (measured on SM_stg_Area003_SandHill01: wet sand low, dry sand high)."""
    tx = _layer_textures(material)
    if 'Diffuse_02' not in tx:
        return 1
    if 'Diffuse_01' not in tx:
        return 2
    nm = re.sub(r'^MI_', '', (material or '').split('.')[-1].split('/')[-1])
    toks = [t for t in nm.split('_') if t and not re.fullmatch(r'stg|Area\d+|G|LOD\d', t)]
    def score(tex):
        tn = tex.split('/')[-1]
        return sum(1 for t in toks if re.search(r'(^|_)' + re.escape(t) + r'(_|$)', tn))
    return 1 if score(tx['Diffuse_01']) > score(tx['Diffuse_02']) else 2


def ground_texture(material):
    """the texture your own ground shows in the game for a layer's game material (the main layer of a two-layer material, else its base colour)"""
    tx = _layer_textures(material)
    if tx:
        return tx.get('Diffuse_%02d' % main_layer(material)) or next(iter(tx.values()))
    return color_texture(material)


def material_look(material, depth=0):
    """how an untextured part looks: 'black', 'shadow' (blob-shadow plane: not drawn), 'effect' (light shaft / glow / UI plane: not drawn),
    'water', or an [r, g, b] colour from the material's own colour parameter; None = neutral"""
    m = material or ''
    if re.search(r'Shadow', m):
        return 'shadow'
    if m.startswith(('MI_eft_', 'M_eft_')) or re.search(r'LightShaft|SafeArea|TunnelPlane_BK|_Ray$|LightPillar', m):
        return 'effect'
    if re.search(r'Black_Translucent', m):
        return 'dark'                                           # see-through darkness at the edges of caves
    if re.search(r'_Black\b|_Black_|Black$', m):
        return 'black'
    if re.search(r'Water(Plane|Surface)', m):
        return 'water'
    p = _mi_path(m)
    if not p or depth > 4:
        return None
    try:
        d = json.load(open(p))
    except Exception:
        return None
    for e in d.get('exports', []):
        pr = e.get('properties') or {}
        for t in pr.get('VectorParameterValues') or []:
            if isinstance(t, dict) and t['ParameterInfo']['Name'] in ('BaseColor', 'Color', 'Color_01', 'BaseColor_01', 'Diffuse_Color'):
                c = t.get('ParameterValue') or {}
                return [round(min(1, max(0, c.get(k, 0.5))) ** (1 / 2.2), 3) for k in 'RGB']      # linear -> sRGB
        par = (pr.get('Parent') or {}).get('object') if isinstance(pr.get('Parent'), dict) else None
        if par:
            return material_look(par.split('.')[-1], depth + 1)
    return None


def tex_path(name):
    return TEX / (re.sub(r'[^A-Za-z0-9_]', '_', name) + '.png')


_BAD = config.CACHE / 'tex_failed-v2.json'          # v2 (2026-12-10): Windows beta 2/3 put EVERY texture in the old list (the export tool made none) - ignored now


def export_textures(pkgs):
    """export the textures that are not cached yet: batches of 80 (one tool run each); a batch that leaves some out is retried one by one,
    and textures that fail alone are remembered so they are not tried on every map load (2026-10-19: Blossoming Arcadia stayed grey after one cut-off run)"""
    TEX.mkdir(parents=True, exist_ok=True)
    bad = set(json.load(open(_BAD))) if _BAD.exists() else set()
    todo = sorted({p for p in pkgs if p and p not in bad and not tex_path(p.split('/')[-1]).exists()})
    n = 0
    mod = [p for p in todo if not p.startswith('/Game/Carrot4/')]          # textures of an imported mod: from the project's files
    if mod:
        from . import modgeom
        n += modgeom.export_textures(mod, tex_path)
        todo = [p for p in todo if p.startswith('/Game/Carrot4/')]
    for i in range(0, len(todo), 80):
        part = todo[i:i + 80]
        made = _export_run(part)
        n += made
        left = [p for p in part if not tex_path(p.split('/')[-1]).exists()]
        if left and len(part) > 1 and not made:
            # the whole batch made nothing: the export tool does not work here (2026-12-10, Windows beta 2/3: 80 single retries per batch, a few
            # seconds each, and every texture remembered as broken for good) - stop; nothing is marked broken, the next start tries again
            print('[models] texture export made none of %d: stopped (nothing marked as broken)' % len(part), flush=True)
            break
        if left and len(part) > 1:
            for p in left:
                n += _export_run([p])
                if not tex_path(p.split('/')[-1]).exists():
                    bad.add(p)
            json.dump(sorted(bad), open(_BAD, 'w'))
    return n


def _export_run(todo):
    if not todo:
        return 0
    tmp = Path(tempfile.mkdtemp())
    (tmp / 'list.txt').write_text('\n'.join('legacy111/Carrot4/Content/Carrot4' + p[len('/Game/Carrot4'):] for p in todo if p.startswith('/Game/Carrot4/')))
    try:
        subprocess.run([str(config.DOTNET), str(GM.EXPORT), str(config.LEGACY), '@' + str(tmp / 'list.txt'), '.'], cwd=tmp,
                       env=dict(os.environ, DOTNET_ROLL_FORWARD='Major'), capture_output=True, text=True, timeout=900)
    except (subprocess.TimeoutExpired, OSError):
        pass                                                   # what was written so far is kept; the rest is retried one by one
    n = 0
    for f, name in GM.exported(tmp, '.png'):                   # Mac: one long name with backslashes; Windows: real folders (2026-12-09)
        n += GM.place(f, tex_path(name.split('/')[-1][:-4]), move=True)      # Windows: retried while locked, a locked one skipped (2026-12-10)
    shutil.rmtree(tmp, ignore_errors=True)
    return n


def info(pkgs):
    out, want = {}, []
    with _lock:
        GM.export_glbs(pkgs)
        for pkg in pkgs:
            f = GM.glb_path(pkg)
            if not f.exists():
                out[pkg] = None; continue
            m = meshio.read_mesh(open(f, 'rb').read(), 'x.glb', 'y')
            gs = []
            for a, n, mat in getattr(m, 'groups', []):
                t = color_texture(mat) if mat else None
                gs.append({'start': int(a), 'count': int(n), 'material': mat, 'tex': t.split('/')[-1] if t else None})
                want.append(t)
            out[pkg] = gs
        export_textures(want)
        for gs in out.values():
            for g in gs or []:
                if g['tex'] and not tex_path(g['tex']).exists():
                    g['tex'] = None                            # texture not convertible: that part stays tinted
                if not g['tex']:
                    g['look'] = material_look(g['material'])
    return out


# ---------------------------------------------------------------- every model ready before it is needed (user 2026-10-21: "only the models of the
# enemies in the current map are loaded ... it takes a lot of time. Maybe precache everything?")
PRECACHE = {'running': False, 'done': 0, 'total': 0}
_DONE = config.CACHE / 'models_precached.json'


def precache_all(batch=60):                               # 60 per tool run (was 12): the run's start-up (scanning the game) costs more than the models (2026-12-09)
    """convert every object model (mesh + its textures) once, in small batches so a model the user is waiting for gets in between; the models already
    done are listed in cache/models_precached.json and skipped on later starts"""
    from . import library as L
    if PRECACHE['running']:
        return
    PRECACHE['running'] = True
    try:
        done = set(json.load(open(_DONE))) if _DONE.exists() else set()
        items = L.library() + L.extra_items()
        meshes = sorted({i['model']['mesh'] for i in items if i.get('model') and i['model'].get('mesh')} - done)
        PRECACHE.update(total=len(meshes), done=0)
        empty = 0
        for k in range(0, len(meshes), batch):
            part = meshes[k:k + batch]
            try:
                GM._LAST['made'] = None
                info(part)                                     # glb + textures (the same work the view does on first sight)
                done.update(p for p in part if GM.glb_path(p).exists())
            except Exception:
                pass
            empty = empty + 1 if GM._LAST['made'] == 0 else 0
            if empty >= 3:                                     # the tool made nothing 3 runs in a row: it does not work here - stop instead of
                print('[models] stopped preparing models: the export tool made none in 3 tries (the reason is in the [models] line above)', flush=True)
                break                                          # churning through every model at every start (2026-12-09 Windows slowness)
            PRECACHE['done'] = k + len(part)
            tmp = _DONE.with_suffix('.tmp'); tmp.write_text(json.dumps(sorted(done))); tmp.replace(_DONE)
        print('[models] %d of %d models ready' % (len(done), len(done) + len(meshes) - sum(1 for p in meshes if p in done)), flush=True)
    finally:
        PRECACHE['running'] = False
