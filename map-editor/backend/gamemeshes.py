"""Game static meshes: list, export to glb (CUE4Parse via tools/meshexport) and cache for the viewer; prop browser data."""
import json, math, os, re, subprocess, tempfile, shutil
from pathlib import Path
from . import config

ROOT = config.LEGACY / 'Carrot4/Content/Carrot4'
CACHE = config.CACHE / 'glb'
EXPORT = config.KIT / 'tools/meshexport/bin/Release/net10.0/meshexport.dll'
_index = None


def index():
    """[{pkg:'/Game/Carrot4/..../SM_x', name, group}] of every static mesh asset"""
    global _index
    if _index is not None:
        return _index
    cp = config.CACHE / 'static_meshes.json'
    if cp.exists():
        _index = json.load(open(cp))
        return _index
    out = []
    for f in ROOT.rglob('SM_*.uasset'):
        rel = f.relative_to(ROOT).with_suffix('')
        out.append({'pkg': '/Game/Carrot4/' + rel.as_posix(), 'name': f.stem, 'group': '/'.join(rel.parts[:2]) if len(rel.parts) > 2 else rel.parts[0]})
    out.sort(key=lambda m: m['pkg'])
    config.CACHE.mkdir(exist_ok=True)
    json.dump(out, open(cp, 'w'))
    _index = out
    return out


def search(q='', group='', limit=200):
    q = q.lower()
    res = []
    for m in index():
        if group and m['group'] != group:
            continue
        if q and q not in m['name'].lower():
            continue
        res.append(m)
        if len(res) >= limit:
            break
    return res


def groups():
    g = {}
    for m in index():
        g[m['group']] = g.get(m['group'], 0) + 1
    return [{'group': k, 'count': v} for k, v in sorted(g.items())]


# ---------------------------------------------------------------- scenery for the terrain editor's Props brush (S81)
SCENERY_CATS = [
    ('Rocks', r'Rock|Stone|Cliff|Boulder|Pebble|Gravel|Iwa|Ishi|Crag'),
    ('Flowers', r'Flower|Begonia|Tulip|Hirugao|Fuurosou|Gennoshoko|Sakura|Rose|Daisy|Lily(?!Turf)|Tanpopo|Dandelion|Hydrangea|Ajisai|Pansy|Cosmos|Sumire'),
    ('Shells & coral', r'Shell|Coral|Sponge|Kai[A-Z0-9_]|Starfish'),
    ('Wood', r'Wood|Drift|Log[A-Z0-9_]|Branch|Stick|Twig|Board|Plank|Bamboo|Stump|Root'),
    ('Plants', r'Grass|Fern|Weed|Moss|Palm|Tree|Leaf|Leaves|Foliage|Plant|Clover|Ivy|Bush|Hama|Kusa|Koamamo|Thuarea|Yomogi|LilyTurf|Natuzuta|Maple|Aspidistra|Giboushi|Shida|Aucuba|Sasa|Reed|Ribbon|Leopard|Mint|Dokudami|Zenmai|Oumihirumo|Ooumihirumo|Vine|Turf|Sprout|Mushroom|Kinoko|Nazuna|Ooinu|Katabami|Miyakowasure|Housou|Hotokenoza|Oobako|Gishigishi|Hakobe|Inutade|Tsuyukusa|Dokudami|Seri|Nobiru|Suzuran|Hosta'),
    ('Hills & walls', r'Hill|Mound|Wall|Brick|Block|Slope|Castle|Pillar|Fence|Coliseum|Tower|Dune|Bank|Step|Stair|Ledge|Plinth'),
]
_KEEP_SUFFIX = re.compile(r'^(PT\d+|M\d+|S\d+|L\d+|Soft|Sand|Ground|Wall|Top|Wet|Dry|Moss|Red|Green|Blue|White|Black|Yellow|Small|Big|Large|Base|Off|On|Broken|Half|Back|Side|Front|Left|Right|A|B|C|D)$')
_NOT_SCENERY = re.compile(r'\d+x\d+|Cave\d+_F\d|_SHDW|Shadow|_Far$|_LOD\d|WaterPlane|SkyBox|Sky_|/BG|_BG|BGTree|Mask_|_G_Ground|FarGround|Ground[A-Z]?\d|_SoftOff|Collision|COL_|Dummy|Test')


_CATS = None


def scenery_cat(name):
    """the model's category: from backend/data/scenery_cats.json (names + the plant materials of the game, made once for v1.1.1), else by name"""
    global _CATS
    if _CATS is None:
        try:
            _CATS = json.load(open(Path(__file__).parent / 'data' / 'scenery_cats.json'))
        except Exception:
            _CATS = {}
    if name in _CATS:
        return _CATS[name]
    for cat, rx in SCENERY_CATS:
        if re.search(rx, name):
            return cat
    return 'Other'


def friendly(name):
    """'SM_stg_Area003_BeachRock05' -> 'Beach rock 5'"""
    n = re.sub(r'^SM_(stg_|CMA_T\d+_(DC|RM)_|CMA_T\d+_)?', '', name)
    n = re.sub(r'^Area\d+_', '', n)
    n = re.sub(r'^[A-Z]{2}\d{2}_(?=[A-Z])', '', n)                  # a house set code before the real name: BO01_CorkBoard01, KA01_Toaster01
    parts = n.split('_')
    while len(parts) > 1 and re.search(r'\d$', parts[-2]) and len(parts[-1]) >= 4 and not _KEEP_SUFFIX.match(parts[-1]):
        parts.pop()                                              # a random code after the numbered name: BeachRock03_Td0gaivda, RockMossy01_Tlljeeyva
    n = '_'.join(parts)
    n = n.replace('_', ' ')
    n = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', n)
    n = re.sub(r'\s*0*(\d+)', lambda m: ' ' + m.group(1), n).strip()
    return n[:1].upper() + n[1:].lower() if n else name


def scenery(q='', cat='', limit=150, area=''):
    """[{pkg, name, label, area, cat}] of the game's placeable scenery models (terrain objects: rocks, plants, shells, wood ...)"""
    out = []
    ql = q.lower().strip()
    for m in index():
        p, nm = m['pkg'], m['name']
        if not p.startswith('/Game/Carrot4/Terrain/') or _NOT_SCENERY.search(p):
            continue
        c = scenery_cat(nm)
        if cat and cat != 'All' and c != cat:
            continue
        lab = friendly(nm)
        if ql and ql not in lab.lower() and ql not in nm.lower():
            continue
        a = re.search(r'Area(\d+)', p)
        if area and (('Main/Area/Area' + a.group(1)) if a else 'none') != area:      # the Area filter (user 2026-10-28: 'where is the tv?')
            continue
        out.append({'pkg': p, 'name': nm, 'label': lab, 'area': ('Main/Area/Area' + a.group(1)) if a else '', 'cat': c})
    out.sort(key=lambda x: (x['area'] != 'Main/Area/Area003', x['area'], x['label']))
    return out[:limit]


# ---------------------------------------------------------------- W4 scenery sets (user 2026-10-26: "AI isnt using enough props ... frequently falls back
# on just using walls"): look-based prop mixes (beach, garden, forest, cave ...) from backend/data/scenery_sets.json - each part picks real props by
# area, category, name and size, with a weight; used by the Props brush, Decorate automatically and Along a line
_SIZES = None


def _glb_size(f):
    """[x, y, z] metres of a cached glb (POSITION min / max in its JSON chunk; y is up)"""
    import struct
    b = open(f, 'rb').read(); n = struct.unpack('<I', b[12:16])[0]; j = json.loads(b[20:20 + n])
    mn, mx = [1e9] * 3, [-1e9] * 3
    for m in j.get('meshes', []):
        for pr in m['primitives']:
            a = j['accessors'][pr['attributes']['POSITION']]
            if 'min' in a:
                mn = [min(x, y) for x, y in zip(mn, a['min'])]; mx = [max(x, y) for x, y in zip(mx, a['max'])]
    return [round(b - a, 2) for a, b in zip(mn, mx)] + [round((mn[0] + mx[0]) / 2, 2), round((mn[2] + mx[2]) / 2, 2), round(mn[1], 2)] if mx[0] > -1e9 else None   # + the middle (glb x, z = Unreal x, y) and the bottom (glb y = Unreal z), m


def prop_sizes():
    """{model name: [width m, depth m, height m, Unreal x, y cm of the mesh middle from the pivot, z cm of the mesh bottom from the pivot]} of
    the scenery models whose glb is cached (cache/prop_sizes4.json, filled once). 1261 of 3011 models were built in place in their level: the pivot is 10 - 60 m from the mesh, so they
    landed far from where they were put - the editor places them shifted back by that offset (W4)"""
    global _SIZES
    if _SIZES is not None:
        return _SIZES
    cp = config.CACHE / 'prop_sizes4.json'
    try:
        _SIZES = {k: v for k, v in json.load(open(Path(__file__).parent / 'data' / 'prop_sizes.json')).items() if len(v) >= 6}      # shipped (measured 2026-10-26), so sets work without the model cache
    except Exception:
        _SIZES = {}
    try:
        _SIZES.update(json.load(open(cp)))
    except Exception:
        pass
    new = 0
    for x in scenery('', '', 100000):
        if x['name'] in _SIZES:
            continue
        f = glb_path(x['pkg'])
        if f.exists():
            try:
                s = _glb_size(f)
            except Exception:
                s = None
            if s:
                _SIZES[x['name']] = [s[0], s[2], s[1], round(s[3] * 100), round(s[4] * 100), round(s[5] * 100)]; new += 1
    if new:
        json.dump(_SIZES, open(cp, 'w'))
    return _SIZES


def scenery_sets():
    """[{key, name, look, about, per100, spacing, parts: [{role, label, w, size, items: [{pkg, name, label, w, h, pose}]}]}]"""
    sets = json.load(open(Path(__file__).parent / 'data' / 'scenery_sets.json'))
    allp, sz = scenery('', '', 100000), prop_sizes()
    out = []
    for st in sets:
        parts = []
        for pt in st['parts']:
            items = []
            for x in allp:
                nm, s = x['name'], sz.get(x['name'])
                if not s or re.search(r'_Soft$|Soft_|[Dd]ither', nm):
                    continue                                       # a softened copy of another model / no size known
                if pt.get('area') and not re.search(pt['area'], x['pkg']):
                    continue
                if pt.get('cat') and not re.search(pt['cat'], x['cat']):
                    continue
                if pt.get('rx') and not re.search(pt['rx'], nm):
                    continue
                if pt.get('not') and re.search(pt['not'], nm):
                    continue
                w = max(s[0], s[1])
                if w < pt.get('minW', 0.3) or w > pt.get('maxW', 1e9) or s[2] < pt.get('minH', 0) or s[2] > pt.get('maxH', 1e9 if st.get('edge') else 2.0):      # area dressing stays low unless a part asks for tall pieces (L3 'tall' parts)
                    continue
                items.append({'pkg': x['pkg'], 'name': nm, 'label': x['label'], 'w': w, 'h': s[2], 'ax': 'x' if s[0] >= s[1] else 'y', 'off': [s[3], s[4], s[5]] if math.hypot(s[3], s[4]) > 30 or abs(s[5]) > 30 else None, 'pose': game_pose(nm)})
            items.sort(key=lambda i: i['label'])
            if len(items) > pt.get('max', 24):                     # spread over the list (not only the first 24 names)
                k = len(items) / pt.get('max', 24); items = [items[int(i * k)] for i in range(pt.get('max', 24))]
            if items:
                parts.append(dict({k: v for k, v in pt.items() if k in ('role', 'label', 'w', 'size', 'turn')}, items=items))
        if parts:
            out.append(dict({k: v for k, v in st.items() if k != 'parts'}, parts=parts))
    return out


# W5 asset browser (user 2026-10-26: finding assets is clunky): every scenery prop with its look (the game area it comes from), its size, its
# offset and the scenery sets it is in - searched and filtered in the browser
AREA_LOOK = {'Area001': 'garden', 'Area002': 'garden', 'Area003': 'beach', 'Area004': 'backyard', 'Area006': 'forest', 'Area010': 'house', 'Area500': 'garden'}
_ASSETS = None


def assets():
    """[{pkg, name, label, cat, look, w, d, h, off, pose, sets}]"""
    global _ASSETS
    if _ASSETS is not None:
        return _ASSETS
    sz, ins = prop_sizes(), {}
    try:
        for st in scenery_sets():
            for pt in st['parts']:
                for it in pt['items']:
                    ins.setdefault(it['pkg'], []).append(st['name'])
    except Exception:
        pass
    out = []
    for x in scenery('', '', 100000):
        a = re.search(r'(Area\d+)', x['pkg'])
        look = 'cave' if '/Cave/' in x['pkg'] else AREA_LOOK.get(a.group(1), 'other') if a else 'other'
        if x['cat'] == 'Other' and a and a.group(1) == 'Area002':
            look = 'playground'                                    # the toys of Blossoming Arcadia
        s = sz.get(x['name'])
        out.append({'pkg': x['pkg'], 'name': x['name'], 'label': x['label'], 'cat': x['cat'], 'look': look,
                    'w': s[0] if s else None, 'd': s[1] if s else None, 'h': s[2] if s else None,
                    'off': [s[3], s[4], s[5]] if s and (math.hypot(s[3], s[4]) > 30 or abs(s[5]) > 30) else None, 'pose': game_pose(x['name']), 'sets': sorted(set(ins.get(x['pkg'], [])))})
    _ASSETS = out
    return out


def retry(fn, *args, tries=12, wait=0.25):
    """fn(*args), tried again for ~3 s while Windows keeps the file locked (2026-12-10 Windows report: WinError 32 'being used by another
    process' - Windows Defender scans every new file, or the editor is sending that picture to the window); other errors at once"""
    import time
    for i in range(tries):
        try:
            return fn(*args)
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(wait)


def place(src, dst, move=False):
    """a file the export tool made -> its cache place, safe on Windows: retried while locked; a file that stays locked is skipped (False) so the
    rest still comes (one locked picture stopped the whole object-picture loop)"""
    try:
        if move:
            retry(shutil.move, str(src), str(dst))
        else:
            part = Path(dst).with_name(Path(dst).name + '.%s.part' % os.urandom(6).hex())     # into place in one step (a reader never sees half a file)
            retry(shutil.copy, str(src), str(part))
            retry(os.replace, str(part), str(dst))
        return True
    except OSError as e:
        print('[models] skipped %s: %s' % (Path(dst).name, e), flush=True)
        return False


def exported(tmp, suffix):
    """the files the export tool wrote into tmp, as (file, package path joined with '/').
    The tool builds each output path from the whole output folder joined with backslashes. On the Mac that is ONE long file name in tmp;
    on Windows the backslashes are real folders (tmp/legacy111/Carrot4/...), so search the folders too
    (2026-12-09: Windows players saw no models, cave tiles or ground: only the top level was searched)"""
    out = []
    for f in sorted(tmp.rglob('*')):
        if f.is_file() and f.suffix.lower() == suffix:
            out.append((f, f.relative_to(tmp).as_posix().replace('\\', '/')))
    return out


_FAIL_LOGGED = set()
# 2026-12-09 ("it runs really slow on windows"): each tool run first scans the whole unpacked game (143,000 files, ~4-6 s on a Mac, more on
# Windows). A game model that could not be made is remembered for this session (the view asked again and again: one slow run each time);
# a restart tries again. _LAST['made'] = models the last game-model run made (the start-up preparing stops when the tool makes nothing).
_BAD = set()
_LAST = {'made': None}


def _tool_failed(run, n):
    """the export tool made no model at all: its exit code and last lines into the editor log, once per different message
    (2026-12-09: a Windows player's log only said '[models] 0 models ready' - the tool's own output was thrown away, so the cause was unknown)"""
    out = ((run.stdout or '') + '\n' + (run.stderr or '')).strip().splitlines()
    tail = ' | '.join(l.strip() for l in out if l.strip() and not l.startswith('key '))[-600:]
    msg = 'exit code %s: %s' % (run.returncode, tail or '(no output)')
    if msg not in _FAIL_LOGGED and len(_FAIL_LOGGED) < 5:
        _FAIL_LOGGED.add(msg)
        print('[models] the model export tool made none of %d model(s): %s' % (n, msg), flush=True)


def glb_path(pkg):
    return CACHE / (re.sub(r'[^A-Za-z0-9_]', '_', pkg.replace('/Game/Carrot4/', '')) + '.glb')


def export_glbs(pkgs):
    """exports the packages that are not cached yet in one tool run; returns {pkg: path|None}"""
    CACHE.mkdir(parents=True, exist_ok=True)
    todo = [p for p in pkgs if not glb_path(p).exists() and p not in _BAD]     # a game model that failed once this session is not tried again
    mod = [p for p in todo if not p.startswith('/Game/Carrot4/')]      # meshes of an imported mod (/Game/Mods/...): from the project's imported files
    if mod:
        from . import modgeom
        by_root = {}
        for p in mod:
            r = modgeom.find_root(p)
            if r is not None:
                by_root.setdefault(r, []).append(p)
        for r, ps in by_root.items():
            _export_from(r, ps)
        todo = [p for p in todo if p.startswith('/Game/Carrot4/')]
    if todo:
        tmp = Path(tempfile.mkdtemp())
        lst = tmp / 'list.txt'
        lst.write_text('\n'.join('%s/Content%s' % ('legacy111/Carrot4', p[len('/Game/Carrot4'):]) if False else 'legacy111/Carrot4/Content/Carrot4' + p[len('/Game/Carrot4'):] for p in todo))
        env = dict(os.environ, DOTNET_ROLL_FORWARD='Major')
        run = subprocess.run([str(config.DOTNET), str(EXPORT), str(config.LEGACY), '@' + str(lst), '.'], cwd=tmp, env=env, capture_output=True, text=True, timeout=1800)
        if not exported(tmp, '.glb'):
            _tool_failed(run, len(todo))
        _LAST['made'] = len(exported(tmp, '.glb'))
        # the tool joins the output path with backslashes on this platform: files appear in cwd with '\' in their names
        for f, name in exported(tmp, '.glb'):
            if '/' in name:
                full = name[:-4]            # the whole package path is in the name: match on it (two folders can hold meshes with the same name)
                stem = full.split('/')[-1]
                hits = [p for p in todo if full.endswith(p[len('/Game/Carrot4'):])] or [p for p in todo if p.split('/')[-1] == stem]
                for p in hits:                                    # S92: into place in one step (place(): a .part name per export, then replace) -
                    place(f, glb_path(p))                          # a reader at the same time saw a half-written file; Windows: retried while locked
        shutil.rmtree(tmp, ignore_errors=True)
    _BAD.update(p for p in todo if p.startswith('/Game/Carrot4/') and not glb_path(p).exists())
    return {p: (glb_path(p) if glb_path(p).exists() else None) for p in pkgs}


def _export_from(root, pkgs):
    """meshexport run over another folder than the game's (an imported mod: root/Carrot4/Content/Mods/...); the tool names files by the
    package path under the folder's own name, as for the game's legacy111"""
    tmp = Path(tempfile.mkdtemp())
    try:
        lst = tmp / 'list.txt'
        lst.write_text('\n'.join('%s/Carrot4/Content/%s' % (root.name, p[len('/Game/'):]) for p in pkgs))
        env = dict(os.environ, DOTNET_ROLL_FORWARD='Major')
        subprocess.run([str(config.DOTNET), str(EXPORT), str(root), '@' + str(lst), '.'], cwd=tmp, env=env, capture_output=True, text=True, timeout=1800)
        for f, name in exported(tmp, '.glb'):
            full = name[:-4]
            hits = [p for p in pkgs if full.endswith(p[len('/Game'):])] or [p for p in pkgs if p.split('/')[-1] == full.split('/')[-1]]
            for p in hits:
                place(f, glb_path(p))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def mesh_binary(pkg):
    """the game mesh in the editor's binary mesh layout (u32 nv, u32 nf, f32 verts, f32 normals, f32 uvs, u32 faces); Unreal units"""
    import struct
    import numpy as np
    from . import meshio
    f = export_glbs([pkg])[pkg]
    if f is None:
        raise FileNotFoundError('could not export ' + pkg)
    data = open(f, 'rb').read()
    m = meshio.read_mesh(data, 'x.glb', 'y')
    try:
        posed = pose_vertices(pkg, data, m.verts)            # enemies: frame 0 of their idle animation instead of the raw model pose (E18)
    except Exception:
        posed = None
    if posed is not None:
        m.verts = posed.astype(np.float32); m.normals = None
    if m.normals is None:
        m.compute_normals()
    uv = m.uvs if m.uvs is not None else np.zeros((len(m.verts), 2), np.float32)
    return struct.pack('<II', len(m.verts), len(m.faces)) + m.verts.astype('<f4').tobytes() + m.normals.astype('<f4').tobytes() + uv.astype('<f4').tobytes() + m.faces.astype('<u4').tobytes()


# ---------------------------------------------------------------- rest pose of enemies (E18): frame 0 of the idle animation
_POSES = None


def _poses():
    """{skeleton path: {bones, refs, parents}} from cache/animpose/wait_poses.json (tools/animpose over every enemy's AS_*Wait* animation)"""
    global _POSES
    if _POSES is None:
        _POSES = {}
        try:
            raw = json.load(open(config.CACHE / 'animpose' / 'wait_poses.json'))
        except Exception:
            raw = {}
        for anim, d in sorted(raw.items(), key=lambda kv: (not kv[0].endswith('_Wait'), len(kv[0]))):     # the plain "<Name>_Wait" first
            sk = d['skeleton'].split('.')[0]
            sk = '/Game/' + sk[len('Carrot4/Content/'):] if sk.startswith('Carrot4/Content/') else sk
            _POSES.setdefault(sk, d)
    return _POSES


def _mesh_skeleton(pkg):
    try:
        d = json.load(open(config.ASSETS_JSON / (pkg.replace('/Game/', 'Carrot4/Content/') + '.uasset.json')))
    except Exception:
        return None
    for i in d.get('imports', []):
        if isinstance(i, str) and '/SKEL_' in i:
            return i.split('.')[0]
    return None


def _mat(t):
    """Unreal FTransform [px, py, pz, qx, qy, qz, qw, sx, sy, sz] -> 4x4 for row vectors (v' = v @ M)"""
    import numpy as np
    x, y, z, w = t[3:7]
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4)
    M[:3, :3] = np.diag(t[7:10]) @ R.T
    M[3, :3] = t[0:3]
    return M


def pose_vertices(pkg, glb, verts):
    """skin the model's vertices (Unreal space) to frame 0 of its skeleton's idle animation; None when there is none"""
    import numpy as np, struct as st
    if '/SK_' not in pkg or '/Characters/Teki/' not in pkg:
        return None
    sk = _mesh_skeleton(pkg)
    pose = _poses().get(sk) if sk else None
    if not pose:
        return None
    n = st.unpack_from('<I', glb, 12)[0]
    js = json.loads(glb[20:20 + n]); binc = glb[20 + n + 8:]
    skin = (js.get('skins') or [None])[0]
    if not skin:
        return None
    names = [js['nodes'][j].get('name') for j in skin['joints']]

    def acc(i, comps):
        a = js['accessors'][i]; bv = js['bufferViews'][a['bufferView']]
        dt = np.dtype({5126: '<f4', 5121: 'u1', 5123: '<u2', 5125: '<u4'}[a['componentType']])
        stride = bv.get('byteStride') or dt.itemsize * comps
        off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
        raw = np.frombuffer(binc, np.uint8, stride * (a['count'] - 1) + dt.itemsize * comps, off)
        idx = (np.arange(a['count'])[:, None] * stride + np.arange(dt.itemsize * comps)[None, :])
        return raw[idx].view(dt).reshape(a['count'], comps).astype(np.float64)
    J, W = [], []
    for ni, nd in enumerate(js['nodes']):
        if nd.get('skin') is None or 'mesh' not in nd:
            continue
        for prim in js['meshes'][nd['mesh']]['primitives']:
            if prim.get('mode', 4) != 4:
                continue
            at = prim['attributes']
            if 'JOINTS_0' not in at:
                return None
            J.append(acc(at['JOINTS_0'], 4).astype(int)); W.append(acc(at['WEIGHTS_0'], 4))
    if not J:
        return None
    J, W = np.vstack(J), np.vstack(W)
    if len(J) != len(verts):
        return None
    world = {}

    def wm(name, which):
        key = (name, which)
        if key in world:
            return world[key]
        t = pose[which].get(name)
        if t is None:
            world[key] = np.eye(4); return world[key]
        M = _mat(t); par = pose['parents'].get(name)
        if par:
            M = M @ wm(par, which)
        world[key] = M
        return M
    skinm = np.stack([np.linalg.inv(wm(nm, 'refs')) @ wm(nm, 'bones') if nm in pose['bones'] else np.eye(4) for nm in names])
    V = np.c_[np.asarray(verts, np.float64), np.ones(len(verts))]
    out = np.zeros((len(V), 4))
    wsum = W.sum(1, keepdims=True); wsum[wsum == 0] = 1
    for k in range(4):
        out += (W[:, k:k + 1] / wsum) * np.einsum('ni,nij->nj', V, skinm[J[:, k]])
    return out[:, :3]




_PROP_POSES = None


def game_pose(name):
    """how the game lays this model when it is tipped over / upside down (S83: an open pail lying at 65 degrees, a toy bucket upside down):
    {pitch, roll, sink (cm the model's origin sits below the floor, at scale 1; negative = above)} from backend/data/prop_poses.json, or None when the game stands it up normally"""
    global _PROP_POSES                                     # S93: its own cache - it shared _POSES with the enemies' rest poses (E18), so whichever was
    if _PROP_POSES is None:                                # read first broke the other: props lost their game pose, or enemies their idle pose
        try:
            _PROP_POSES = json.load(open(Path(__file__).parent / 'data' / 'prop_poses.json'))
        except Exception:
            _PROP_POSES = {}
    p = _PROP_POSES.get(name.split('/')[-1].split('.')[0])
    if not p or not p.get('open') or (abs(p['pitch']) < 60 and abs(p['roll']) < 60):     # lying on its side / upside down AND open where the ground hides it (a rock stays upright)
        return None
    return {'pitch': p['pitch'], 'roll': p['roll'], 'sink': p['sink']}           # sink < 0: the origin sits above the floor (an upside-down bucket's base is on top)
