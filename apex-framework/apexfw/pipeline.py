"""Definition file -> editor project -> test mod.  `build(enemy_id, options, log)` is what the editor's Enemy framework panel and the CLI call."""
import json, shutil, sys, time
from pathlib import Path
from PIL import Image
from . import p3source
_SSD = __import__('pathlib').Path(__file__).resolve().parents[3]      # the drive / folder that holds pikmin4-modkit

FW = Path(__file__).resolve().parent.parent
ED = FW.parent / 'map-editor'
WORK = FW / 'work'


def _paths():
    sys.path.insert(0, str(ED))
    sys.path.insert(0, str(FW))


def load_definition(enemy_id):
    p = FW / 'enemies' / ('%s.enemy.json' % enemy_id)
    return json.loads(p.read_text())


# Mask_01 red channel of our character materials: the game's enemy masks never have 0 there (T_chr_Kochappy_00_T00_M R mean 120, Miulin fur 190,
# NiseZako 111; G 0, B ~123, A ~252 - exported with tools/meshexport 2026-10-17). 0 = mirror-smooth: plastic body, fur cards as white triangles.
MASK_R = 120


TEX_ALIAS = {}       # picture file name -> its Pikmin 3 source + ops (staticobj: tinted copies), for the p3 records below


def _p3src(tex_dir, name, ops=None):
    """the 'p3' field of a texture record: which Pikmin 3 picture (work folder + texture name) and the ops applied to it, so the
    no-Pikmin-3-data release (p3content) can rebuild the pixels from the player's game (user 2026-11-13: no copyrighted material in the mod)"""
    a = TEX_ALIAS.get(name)
    if a:
        return {'dir': str(a['dir']), 'tex': a['tex'], 'ops': list(a.get('ops') or []) + list(ops or [])}
    return {'dir': str(tex_dir), 'tex': name, 'ops': list(ops or [])}


def _tex_record(dst, tid, img, srgb, normal, p3=None):
    img.save(dst / 'assets/tex' / (tid + '.png'))
    rec = {'id': tid, 'name': tid, 'file': 'assets/tex/%s.png' % tid, 'w': img.size[0], 'h': img.size[1], 'alpha': True, 'srgb': srgb, 'normal': normal}
    if p3:
        rec['p3'] = p3
    return rec


def _pow2(img):
    w, h = img.size
    nw, nh = 1 << (w - 1).bit_length(), 1 << (h - 1).bit_length()
    return img if (nw, nh) == (w, h) else img.resize((nw, nh), Image.LANCZOS)


def _rest_worlds(g):
    import math
    import numpy as np
    def rx(a): c, s_ = math.cos(a), math.sin(a); return np.array([[1, 0, 0], [0, c, -s_], [0, s_, c]])
    def ry(a): c, s_ = math.cos(a), math.sin(a); return np.array([[c, 0, s_], [0, 1, 0], [-s_, 0, c]])
    def rz(a): c, s_ = math.cos(a), math.sin(a); return np.array([[c, -s_, 0], [s_, c, 0], [0, 0, 1]])
    W = [None] * len(g['bones'])
    for i, b in enumerate(g['bones']):
        M = np.eye(4); r = b['rot'][:3]
        M[:3, :3] = rz(r[2]) @ ry(r[1]) @ rx(r[0]) @ np.diag(b['scale']); M[:3, 3] = b['pos']
        W[i] = M if b['parent'] < 0 else W[b['parent']] @ M
    return W


def split_plates(geo_path, plates):
    """each shell part (plates: [{name, shapes:[...]}]) gets its own material slots, so the game can hide one part at a time (a material slot is the unit it hides):
    its plate shapes shell_<s>__<mat> -> <mat>_<part>, and the shell ball shell_all__crystal_m is cut by triangle into the parts (nearest part centre) -> crystal_m_<part>.
    Idempotent: edits geo.json in place (also read by the Blender export)."""
    import numpy as np
    gp = Path(geo_path); orig = gp.with_name('geo.orig.json')
    if not orig.exists():
        shutil.copy(gp, orig)                                   # pristine P3 geometry: every build splits from it
    else:
        shutil.copy(orig, gp)
    g = json.load(open(gp))
    have = {m['name']: m for m in g['materials']}
    W = _rest_worlds(g)
    def addmat(old, new):
        if new not in have:
            base = dict(have[old]); base['name'] = new
            g['materials'].append(base); have[new] = base
    owner = {}
    for pl in plates:
        for sn in pl.get('shapes') or [pl['name']]:
            owner[sn] = pl['name']
    cen = {}
    for sh in g['shapes']:
        sn = sh['name'].split('__')[0]
        if sn.startswith('shell_') and sn[6:] in owner and sh['skinCount'] == 0:
            P = np.array(sh['floats']['_p0']).reshape(-1, 4)[:, :3]
            M = W[sh['bone']]; Pw = (M[:3, :3] @ P.T).T + M[:3, 3]
            cen.setdefault(owner[sn[6:]], []).append(Pw)
    cen = {k: np.concatenate(v).mean(0) for k, v in cen.items()}
    changed = False
    for sh in g['shapes']:
        sn = sh['name'].split('__')[0]
        if sn.startswith('shell_') and sn[6:] in owner and not sh['material'].endswith('_' + owner[sn[6:]]):
            new = '%s_%s' % (sh['material'], owner[sn[6:]]); addmat(sh['material'], new); sh['material'] = new; changed = True
    ball = next((sh for sh in g['shapes'] if sh['name'] == 'shell_all__crystal_m'), None)
    if ball is not None and cen:
        P = np.array(ball['floats']['_p0']).reshape(-1, 4)[:, :3]
        M = W[ball['bone']]; Pw = (M[:3, :3] @ P.T).T + M[:3, 3]
        tri = np.array(ball['indices']).reshape(-1, 3)
        tc = Pw[tri].mean(1)
        names = list(cen)
        d = np.stack([np.linalg.norm(tc - cen[n], axis=1) for n in names], 1)
        part = d.argmin(1)
        out = []
        for pi, pn in enumerate(names):
            t = tri[part == pi]
            if not len(t):
                continue
            used = np.unique(t.ravel()); remap = {int(v): k for k, v in enumerate(used)}
            ns = {k: v for k, v in ball.items() if k not in ('floats', 'ints', 'indices')}
            ns['floats'] = {k: np.array(v).reshape(-1, 4)[used].ravel().tolist() for k, v in ball['floats'].items()}
            ns['ints'] = {k: np.array(v).reshape(-1, 4)[used].ravel().tolist() for k, v in ball['ints'].items()}
            ns['indices'] = [remap[int(v)] for v in t.ravel()]
            ns['vtxCount'] = len(used)
            ns['name'] = 'shell_all__crystal_m_%s' % pn
            addmat('crystal_m', 'crystal_m_%s' % pn); ns['material'] = 'crystal_m_%s' % pn
            out.append(ns)
        g['shapes'] = [x for x in g['shapes'] if x is not ball] + out
        changed = True
    if changed:
        json.dump(g, open(geo_path, 'w'))
    return changed


def map_textures(p3, spec, log):
    """definition mapTextures {map: P3 map name} (2026-11-14, the Quaggled Mireclops): Pikmin 3 model materials named replace_* carry 1x1 placeholder
    pictures - the game swaps in the textures of the map the creature lives in (the island on the Mireclops's back: mapB ground / stone / wood /
    plants).  Every picture of the work folder that is a placeholder (<= 4 x 4) and has a picture of the same name in that map is replaced by the map's;
    the map archive is added to work/<id>/source.json (the no-Pikmin-3-data release reads the pictures from the player's own map file)."""
    from PIL import Image
    from . import p3mapcut
    mp = spec['map']
    p3mapcut.map_geo(mp, WORK / ('_map_' + mp))
    mt = WORK / ('_map_' + mp) / 'tex'
    n = 0
    for f in sorted(Path(p3['tex']).glob('*.png')):
        src = mt / f.name
        if src.exists():
            with Image.open(f) as im:
                small = im.size[0] <= 4 and im.size[1] <= 4
            if small:
                shutil.copy2(src, f); n += 1
    sj = Path(p3['work']) / 'source.json'
    j = json.loads(sj.read_text()) if sj.exists() else {'archives': []}
    arc = 'CMCmn/map/%s.szs' % mp
    if arc not in j['archives']:
        j['archives'].append(arc); sj.write_text(json.dumps(j))
    log('  mapTextures: %d placeholder picture(s) replaced by %s pictures' % (n, mp))


def drop_clips(pose_path, names, log):
    """definition dropClips [P3 clip]: clips left out of the atlas (Pikmin 3 variants the port does not use: a smaller animation asset)"""
    pose = json.load(open(pose_path))
    gone = [n for n in names if n in pose['anims']]
    for n in gone:
        del pose['anims'][n]
    if gone:
        json.dump(pose, open(pose_path, 'w'))
    log('  dropClips: %s left out' % (', '.join(gone) or 'nothing'))


def geo_edit(geo_path, spec, log):
    """definition geoEdit {dropShapes: [P3 material, ...], slotPerBone: [P3 material, ...]} (2026-11-14, the Armored Mawdad):
    dropShapes - shapes of these materials are left out (Pikmin 3's shadow-casting proxy mesh 'shadow_m': Pikmin 4 casts its own shadow);
    slotPerBone - every RIGID shape (skinCount 0: all of it on its shape bone) of these materials gets its own material slot <mat>_<bone>
    (a copy of the material), so the runtime can show / hide one crystal stage at a time (HideSlot shows as well as hides; HideBoneByName
    cannot show a bone again).  Idempotent."""
    g = json.load(open(geo_path))
    names = [b['name'] for b in g['bones']]
    have = {m['name']: m for m in g['materials']}
    drop = set(spec.get('dropShapes') or []); per = set(spec.get('slotPerBone') or [])
    out, changed, made = [], False, 0
    for ad in spec.get('addShapes') or []:                       # a rigid shape of another Pikmin 3 model (the Maestro's scornet) on one of our bones, own slot
        if any(sh['material'] == ad['material'] for sh in g['shapes']):
            continue
        og = json.load(open(ad['geo'])); osh = next(x for x in og['shapes'] if x['name'] == ad['shape'])
        if osh['skinCount'] != 0:
            raise RuntimeError('geoEdit addShapes: %s is not rigid' % ad['shape'])
        om = next(x for x in og['materials'] if x['name'] == osh['material'])
        ns = json.loads(json.dumps(osh)); ns['bone'] = names.index(ad['bone']); ns['material'] = ad['material']; ns['name'] = '%s__%s' % (ad['shape'].split('__')[0], ad['material'])
        g['shapes'].append(ns); g['materials'].append(dict(json.loads(json.dumps(om)), name=ad['material'])); have[ad['material']] = g['materials'][-1]
        td = Path(geo_path).parent / 'tex'; otd = Path(ad['geo']).parent / 'tex'
        for t in om.get('tex') or []:
            if (otd / (t + '.png')).exists() and not (td / (t + '.png')).exists():
                shutil.copy2(otd / (t + '.png'), td / (t + '.png'))
        changed = True; log('  geoEdit: shape %s of %s added on bone %s (slot %s)' % (ad['shape'], Path(ad['geo']).parent.name, ad['bone'], ad['material']))
    for sh in g['shapes']:
        if sh['material'] in drop:
            changed = True; log('  geoEdit: shape %s (%s) left out' % (sh['name'], sh['material'])); continue
        if sh['name'] in (spec.get('slotPerShape') or {}):          # one named shape on a slot of its own (the Mireclops fruit: its corpse shows only that)
            mat = spec['slotPerShape'][sh['name']]
            if mat not in have:
                base = dict(have[sh['material']]); base['name'] = mat; g['materials'].append(base); have[mat] = base
            sh = dict(sh, material=mat, name='%s__%s' % (sh['name'].split('__')[0], mat)); changed = True; made += 1
            out.append(sh); continue
        if sh['material'] in per and sh['skinCount'] == 0:
            mat = '%s_%s' % (sh['material'], names[sh['bone']])
            if mat not in have:
                base = dict(have[sh['material']]); base['name'] = mat; g['materials'].append(base); have[mat] = base
            sh = dict(sh, material=mat, name='%s__%s' % (sh['name'].split('__')[0], mat)); changed = True; made += 1
        out.append(sh)
    if changed:
        g['shapes'] = out
        g['materials'] = [m for m in g['materials'] if any(x['material'] == m['name'] for x in out)]
        json.dump(g, open(geo_path, 'w'))
        log('  geoEdit: %d shape(s) on their own slot' % made)
    return changed


def bend_local(v):
    """Pikmin 3 local transform [t, Euler XYZ (R = Rz Ry Rx), s] -> 4x4"""
    import math, numpy as np
    x, y, z = v[3:6]
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    R = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) @ np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    M = np.eye(4); M[:3, :3] = R @ np.diag(v[6:9]); M[:3, 3] = v[0:3]
    return M


def bend_euler(R):
    """R = Rz(c) Ry(b) Rx(a) -> [a, b, c] (any solution: the matrix is what counts; gimbal lock handled - the Mawdad root has y = -90 deg)"""
    import math
    b = -math.asin(max(-1.0, min(1.0, R[2, 0])))
    if abs(math.cos(b)) > 1e-6:
        return [math.atan2(R[2, 1], R[2, 2]), b, math.atan2(R[1, 0], R[0, 0])]
    return [0.0, b, math.atan2(-R[0, 1], R[1, 1])]


def bend_frame(bones, f, B, idx, spec, c):
    """bend one frame (bones = {name: [[9 floats] per frame]}, modified in place) to curvature c (1/cm); returns the head error after the fix"""
    import numpy as np
    chain, tail, head = spec['chain'], spec.get('tail') or [], spec['head']
    top = B[idx[chain[0]]]['parent']; tn = B[top]['name']
    seg = {n: abs(float(B[idx[n]]['pos'][0])) for n in chain + [head] + tail}       # a joint's distance from its parent (along the parent's X)
    def key(n):
        return bones[n][f] if n in bones else [*B[idx[n]]['pos'][:3], *B[idx[n]]['rot'][:3], *B[idx[n]]['scale'][:3]]
    def head_world():
        M = bend_local(key(tn))
        for n in chain + [head]:
            M = M @ bend_local(key(n))
        return M
    H0 = head_world()
    for k, n in enumerate(chain):                     # joint k turns the segment after it by c x the mean of its two segments (an arc)
        nxt = chain[k + 1] if k + 1 < len(chain) else head
        bones[n][f][4] += c * 0.5 * (seg[n] + seg[nxt])
    for k, n in enumerate(tail[:-1]):                 # the tail continues the arc (walked from the root backwards: the other sense)
        bones[n][f][4] -= c * 0.5 * (seg[n] + seg[tail[k + 1]])
    H1 = head_world()
    T = bend_local(key(tn))
    Tn = H0 @ np.linalg.inv(np.linalg.inv(T) @ H1)    # the top bone that puts the bent head back where it was
    sc = [float(np.linalg.norm(Tn[:3, i])) for i in range(3)]
    e = bend_euler(Tn[:3, :3] / np.array(sc))
    bones[tn][f] = [float(Tn[0, 3]), float(Tn[1, 3]), float(Tn[2, 3]), *e, *sc]
    return float(np.abs(head_world() - H0).max())


def bend_clips(pose_path, geo_path, spec, log):
    """definition bendClips {clips: [P3 clip], chain: [joint bones from the top bone's child to the one before the head], tail: [joint bones from the
    root backwards], head: bone, levels: [curvature 1/cm, ...]} (2026-11-14, the Armored Mawdad): Pikmin 3 bends a long body procedurally
    (DaiohmukadeBase snake joints BackBone01..05 / Tail01..04 follow the head, mBone_PosDampRatio); a cooked Pikmin 4 creature plays one clip at a time,
    so each listed clip gets bent copies <clip>__b<i> (one per curvature level): every joint turned about its up axis by curvature x the mean length of
    its two segments (an arc of that curvature), the top bone moved so the head keeps its unbent pose - the body trails on the arc behind the head.
    The runtime picks the copy from its turning rate / speed.  Written into pose.json (idempotent: replaced)."""
    pose = json.load(open(pose_path)); g = json.load(open(geo_path))
    B = g['bones']; idx = {b['name']: i for i, b in enumerate(B)}
    top = B[idx[spec['chain'][0]]]['parent']; tn = B[top]['name']
    made = 0
    for cn in spec['clips']:
        a = pose['anims'][cn]
        nf = len(next(iter(a['bones'].values())))
        for li, c in enumerate(spec['levels']):
            bones = {k: [list(map(float, fr)) for fr in v] for k, v in a['bones'].items()}
            for n in spec['chain'] + (spec.get('tail') or []) + [tn]:
                if n not in bones:
                    bones[n] = [[*B[idx[n]]['pos'][:3], *B[idx[n]]['rot'][:3], *B[idx[n]]['scale'][:3]] for _ in range(nf)]
            for f in range(nf):
                err = bend_frame(bones, f, B, idx, spec, float(c))
                if err > 1e-3:
                    raise RuntimeError('bendClips %s level %d frame %d: the head moved %.5f' % (cn, li, f, err))
            pose['anims']['%s__b%d' % (cn, li)] = {'frames': a['frames'], 'loop': a['loop'], 'bones': bones}
            made += 1
    json.dump(pose, open(pose_path, 'w'))
    log('  bendClips: %d bent clip(s) (%s x %d levels)' % (made, ', '.join(spec['clips']), len(spec['levels'])))


def split_by_bone(geo_path, spec, log):
    """definition splitByBone {material: [bone, ...]}: the shape of that material is cut into one shape per bone - each triangle goes with the bone its
    vertices are bound to (rigid, one bone per vertex) - and each gets its own material slot <bone>_m (a copy of the material), so the game can hide
    one part (HideSlot) without its children: HideBoneByName also hides every child bone (the Dandelfly's nectar eggs are one chain egg1 -> egg5 -> tail2,
    one knocked-off egg hid all the eggs after it).  Idempotent (a material already split has no shape left)."""
    import numpy as np
    g = json.load(open(geo_path))
    have = {m['name']: m for m in g['materials']}
    names = [b['name'] for b in g['bones']]
    smi = g['smoothMatrixIdx']
    out, changed = [], False
    for sh in g['shapes']:
        bones = spec.get(sh['material'])
        if not bones:
            out.append(sh); continue
        if sh['skinCount'] != 1:
            raise RuntimeError('splitByBone %s: shape %s is not rigid (skinCount %d)' % (sh['material'], sh['name'], sh['skinCount']))
        I = np.array(sh['ints']['_i0']).reshape(-1, 4)[:, 0]
        vb = np.array([names[smi[i]] for i in I])
        tri = np.array(sh['indices']).reshape(-1, 3)
        tb = vb[tri]
        if (tb[:, 0] != tb[:, 1]).any() or (tb[:, 0] != tb[:, 2]).any():
            raise RuntimeError('splitByBone %s: a triangle spans two bones' % sh['material'])
        left = set(tb[:, 0]) - set(bones)
        if left:
            raise RuntimeError('splitByBone %s: triangles on bones not listed: %s' % (sh['material'], sorted(left)))
        for bn in bones:
            t = tri[tb[:, 0] == bn]
            if not len(t):
                raise RuntimeError('splitByBone %s: no triangle on bone %s' % (sh['material'], bn))
            used = np.unique(t.ravel()); remap = {int(v): k for k, v in enumerate(used)}
            ns = {k: v for k, v in sh.items() if k not in ('floats', 'ints', 'indices')}
            ns['floats'] = {k: np.array(v).reshape(-1, 4)[used].ravel().tolist() for k, v in sh['floats'].items()}
            ns['ints'] = {k: np.array(v).reshape(-1, 4)[used].ravel().tolist() for k, v in sh['ints'].items()}
            ns['indices'] = [remap[int(v)] for v in t.ravel()]
            ns['vtxCount'] = len(used)
            mat = '%s_m' % bn
            ns['name'] = '%s__%s' % (sh['name'].split('__')[0], mat); ns['material'] = mat
            if mat not in have:
                base = dict(have[sh['material']]); base['name'] = mat; g['materials'].append(base); have[mat] = base
            out.append(ns)
            log('  splitByBone: %s -> %s (%d triangles)' % (sh['material'], mat, len(t)))
        changed = True
    if changed:
        g['shapes'] = out
        g['materials'] = [m for m in g['materials'] if any(x['material'] == m['name'] for x in out)]
        json.dump(g, open(geo_path, 'w'))
    return changed


def p3_material_overrides(dst, geo, tex_dir, overrides):
    """per P3 material: {name: {base: MI, texture: P3 texture (default its own diffuse) or null for a flat colour, tint: [r, g, b] (P3 color_diff, multiplied
    into the texture), alpha: factor on the texture alpha (translucent bases use it as opacity), color: [r, g, b, a] (0..255) for a flat texture, normal: bool}}
    -> (texture records, material records, slot map) for those materials only (e.g. the Medusal Slurker: jelly parts on the Jellyfloat's translucent material)"""
    import numpy as np
    texs, mats, slot_map, made = [], [], {}, {}
    gm = {m['name']: m for m in geo['materials']}
    for name, o in (overrides or {}).items():
        if name not in gm:
            raise ValueError('materials: no Pikmin 3 material %s (%s)' % (name, ', '.join(gm)))
        names = gm[name]['tex']
        diff = o['texture'] if 'texture' in o else next((t for t in names if not t.endswith(('_nrm', '_msk', '_ref', '_normal', '_speq'))), None)
        if o.get('glass'):                                       # the Crushblat shell's look: the game's tinted glass instance, no texture
            gk = json.dumps(['glass', o['base'], o['glass']])
            if gk not in made:
                mid = 'apm%d' % len(made); made[gk] = mid
                t = o['glass']
                mats.append({'id': mid, 'name': 'Apex glass %s' % name, 'base': o['base'], 'params': {},
                             'extraOps': [{'op': 'set_vector_param', 'name': 'BaseColor', 'r': t[0], 'g': t[1], 'b': t[2], 'a': t[3]}]})
            slot_map[name] = 'custom:' + made[gk]
            continue
        key = json.dumps([o.get('base'), diff, o.get('tint'), o.get('alpha'), o.get('color'), o.get('normal'), o.get('alphaFrom'), o.get('alphaRange'), o.get('maskR'), o.get('specFrom'), o.get('solid'), o.get('expandMask')], sort_keys=True)
        if key in made:
            slot_map[name] = 'custom:' + made[key]; continue
        mid = 'apm%d' % len(made)
        params = {}
        dprov = None
        if diff and o.get('alphaFrom'):                          # a P3 mask texture (e.g. the Phosbat fur fringe: green = hair strands, diff_ratio 0): flat colour, alpha = that channel
            dprov = _p3src(tex_dir, diff, [{'op': 'alphaFrom', 'ch': o['alphaFrom'], 'color': list(o.get('color', [0, 0, 0])[:3])}
                                           | ({'range': list(o['alphaRange'])} if o.get('alphaRange') else {}), {'op': 'pow2'}])
            src = np.array(Image.open(tex_dir / (diff + '.png')).convert('RGBA')).astype(np.float32)
            im = np.zeros_like(src); im[..., :3] = np.array(o.get('color', [0, 0, 0])[:3], np.float32)
            im[..., 3] = src[..., 'rgba'.index(o['alphaFrom'])]
            if o.get('alphaRange'):                              # P3 alpha test (e.g. 0.5): solid from hi, soft edge from lo (test 22:22: skin showed through the soft fur)
                lo, hi = o['alphaRange']
                im[..., 3] = np.clip((im[..., 3] - lo) / float(hi - lo), 0, 1) * 255
            img = _pow2(Image.fromarray(np.clip(im, 0, 255).astype(np.uint8), 'RGBA'))
        elif diff:
            dops = ([{'op': 'tint', 'rgb': list(o['tint'][:3])}] if o.get('tint') else []) + ([{'op': 'solid'}] if o.get('solid') else []) \
                + ([{'op': 'alpha', 'k': float(o['alpha'])}] if o.get('alpha') is not None else []) + ([{'op': 'lighten', 'k': float(o['lighten'])}] if o.get('lighten') else [])
            dprov = _p3src(tex_dir, diff, dops + [{'op': 'pow2'}])
            im = np.array(Image.open(tex_dir / (diff + '.png')).convert('RGBA')).astype(np.float32)
            if o.get('tint'):
                im[..., :3] *= np.array(o['tint'][:3], np.float32)
            if o.get('solid'):                                    # the P3 diffuse alpha is a shader mask, not transparency (Shaggy body): fully opaque
                im[..., 3] = 255.0
            if o.get('alpha') is not None:
                im[..., 3] *= float(o['alpha'])
            if o.get('lighten'):                                 # Pikmin 3 reflection_table shader (ref_table_add 1): a pale reflection colour is ADDED on top
                im[..., :3] += (255.0 - im[..., :3]) * float(o['lighten'])
            img = _pow2(Image.fromarray(np.clip(im, 0, 255).astype(np.uint8), 'RGBA'))
        else:
            img = Image.new('RGBA', (64, 64), tuple(int(c) for c in o.get('color', [255, 255, 255, 255])))
        texs.append(_tex_record(dst, mid + 'D', img, True, False, dprov)); params['Diffuse_01'] = mid + 'D'
        # Pikmin 4's translucent character materials take the opacity from the MASK texture's alpha (the Jellyfloat's T00_M: R emissive, G 0, B ~123,
        # A 55..255), not from the diffuse alpha: the mask = R 0, G 0, B 123, A = the Pikmin 3 alpha (x alpha factor)
        ma = np.array(img.convert('RGBA'))[..., 3]
        mk = np.zeros(ma.shape + (4,), np.uint8); mk[..., 0] = int(o.get('maskR', MASK_R)); mk[..., 2] = 123; mk[..., 3] = ma      # R: as the game's own masks (rough: 0 made the Phosbat plastic and its fur cards white mirrors, test 22:22)
        if o.get('specFrom'):                                    # B (specular, ~123 = 0.5 in the game's own masks) per pixel from the Pikmin 3 shine map (<name>_speq):
            sp = Image.open(tex_dir / (o['specFrom'] + '.png')).convert('L').resize((ma.shape[1], ma.shape[0]), Image.BILINEAR)   # Phosbat: dark skin under the fur 8/255,
            mk[..., 2] = np.asarray(sp, np.uint8)                # light skin 214/255 - one flat value made the dark skin shine (picture 2026-10-18)
        mprov = None
        if dprov:                                                # alpha (and the spec map) from Pikmin 3: rebuilt from the diffuse record
            mop = {'op': 'mask', 'r': int(o.get('maskR', MASK_R)), 'b': 123}
            if o.get('specFrom'):
                mop['spec'] = o['specFrom']
            mprov = dict(dprov, ops=list(dprov['ops']) + [mop])
        texs.append(_tex_record(dst, mid + 'M', Image.fromarray(mk, 'RGBA'), False, False, mprov)); params['Mask_01'] = mid + 'M'
        if o.get('expandMask'):                                  # the base's second mask (host UV layout) -> a flat one
            texs.append(_tex_record(dst, mid + 'X', Image.new('RGBA', (16, 16), tuple(int(c) for c in o['expandMask'])), False, False)); params['Mask_01_Expand01'] = mid + 'X'
        nrm = next((t for t in names if t.endswith(('_nrm', '_normal'))), None)
        if o.get('normal') and nrm and (tex_dir / (nrm + '.png')).exists():
            texs.append(_tex_record(dst, mid + 'N', _pow2(Image.open(tex_dir / (nrm + '.png')).convert('RGBA')), False, True, _p3src(tex_dir, nrm, [{'op': 'pow2'}]))); params['Normal_01'] = mid + 'N'
        else:                                                   # flat: the base instance's own normal map belongs to the host's UV layout
            texs.append(_tex_record(dst, mid + 'N', Image.new('RGBA', (16, 16), (128, 128, 255, 255)), False, True)); params['Normal_01'] = mid + 'N'
        mats.append({'id': mid, 'name': 'Apex %s' % name, 'base': o['base'], 'params': params})
        made[key] = mid
        slot_map[name] = 'custom:' + mid
    return texs, mats, slot_map


def p3_materials(dst, geo, tex_dir, host_mi, glass=None):
    """one custom material per P3 material (clone of the host material instance with the P3 diffuse / normal textures)"""
    texs, mats, slot_map = [], [], {}
    made = {}
    gl = glass or {}
    for m in geo['materials']:
        if any(m['name'] == sl or m['name'].startswith(sl + '_') for sl in (gl.get('slots') or [])):
            # see-through material: a tinted copy of the game's translucent glass instance (the shell must show the body inside)
            if 'apglass' not in made:
                t = gl.get('tint')
                mats.append({'id': 'apglass', 'name': 'Apex glass', 'base': gl['base'], 'params': {},
                             'extraOps': [{'op': 'set_vector_param', 'name': 'BaseColor', 'r': t[0], 'g': t[1], 'b': t[2], 'a': t[3]}] if t else []})
                made['apglass'] = 'apglass'
            slot_map[m['name']] = 'custom:apglass'
            continue
        names = m['tex']
        diff = next((t for t in names if not t.endswith(('_nrm', '_msk', '_ref'))), names[0] if names else None)
        nrm = next((t for t in names if t.endswith('_nrm')), None)
        key = (diff, nrm)
        if key in made:
            slot_map[m['name']] = 'custom:' + made[key]
            continue
        mid = 'ap' + ''.join(c for c in (diff or 'x') if c.isalnum())[:10] + ('N' if nrm else '')
        params = {}
        if diff and (tex_dir / (diff + '.png')).exists():
            im = _pow2(Image.open(tex_dir / (diff + '.png')).convert('RGBA'))
            texs.append(_tex_record(dst, mid + 'D', im, True, False, _p3src(tex_dir, diff, [{'op': 'pow2'}]))); params['Diffuse_01'] = mid + 'D'
        if nrm and (tex_dir / (nrm + '.png')).exists():
            im = _pow2(Image.open(tex_dir / (nrm + '.png')).convert('RGBA'))
            texs.append(_tex_record(dst, mid + 'N', im, False, True, _p3src(tex_dir, nrm, [{'op': 'pow2'}]))); params['Normal_01'] = mid + 'N'
        texs.append(_tex_record(dst, mid + 'M', Image.new('RGBA', (128, 128), (MASK_R, 0, 119, 255)), False, False)); params['Mask_01'] = mid + 'M'
        mats.append({'id': mid, 'name': 'Apex ' + (diff or 'material'), 'base': host_mi, 'params': params})
        made[key] = mid
        slot_map[m['name']] = 'custom:' + mid
    return texs, mats, slot_map


def life_edits(d, p3params):
    """P3 life / hit parameters -> class edits on the host's LifeComponent (all values read from the source game's own files)"""
    pr = d.get('params') or {}
    ed = []
    ml = pr.get('MaxLife', p3params.get('params', {}).get('mLifeParam.MaxLife'))
    if ml:
        ed.append({'op': 'add_nested_prop', 'export': '{cls}.Life_GEN_VARIABLE', 'path': [], 'name': 'MaxLife', 'type': 'float', 'value': float(ml)})   # added when the class only inherits it (GKochappy)
    rock = pr.get('RockHits', p3params.get('params', {}).get('mLifeParam.NumRockDirectHits'))
    if rock:
        ed.append({'op': 'add_nested_prop', 'export': '{cls}.Life_GEN_VARIABLE', 'path': ['LethalDose'], 'name': 'RockDirectHit', 'type': 'float', 'value': float(rock)})
    return ed


ASSETS_JSON = (_SSD / 'pikmin4-decompile/assets_json')


def host_json(host_cls):
    pkg = host_cls.split('.')[0][len('/Game/'):]
    return json.load(open(ASSETS_JSON / 'Carrot4/Content' / (pkg + '.uasset.json')))


def body_ops(d, host_cls):
    """size the host actor to the new creature: every collision sphere / affordance radius / offset of the host scaled by k = wanted body radius / host body radius,
    the mesh offset set so the creature stands on the ground (root height of the game's own enemies = body radius + about 5)"""
    body = d.get('body') or {}
    hj = host_json(host_cls)
    ops = []
    # the host's collision components attach to ITS bones (e.g. X_j001, S_j000): a missing bone on the new skeleton crashes the actor tick setup, so re-attach them
    amap = d.get('attach') or {}
    tree_bone = {pl['tree']: pl['bone'] for pl in (d.get('shell') or {}).get('plates', [])}
    if (d.get('shell') or {}).get('head'):
        tree_bone[d['shell']['head']['tree']] = d['shell']['head']['bone']
    if 'noattach' in (d.get('diagnostic') or ''):
        amap = {k: 'None' for k in amap}                           # collision parts on the mesh root instead of a bone (crash bisect)
    if 'host_mesh' in (d.get('diagnostic') or ''):
        amap = {}                                                   # host skeleton kept: its own bones exist
    for e in hj['exports']:
        if (e.get('class') or '').endswith('SCS_Node'):
            at = (e.get('properties') or {}).get('AttachToName')
            var_name = (e.get('properties') or {}).get('InternalVariableName')
            if var_name in tree_bone:
                ops.append({'op': 'set_name', 'export': '{cls}.SimpleConstructionScript_0.' + e['name'], 'prop': 'AttachToName', 'value': tree_bone[var_name]})
            elif at and at in amap:
                ops.append({'op': 'set_name', 'export': '{cls}.SimpleConstructionScript_0.' + e['name'], 'prop': 'AttachToName', 'value': amap[at]})
            elif at and 'host_mesh' not in (d.get('diagnostic') or ''):
                raise ValueError('host component %s attaches to bone %s: add it to "attach" in the enemy definition' % (e['name'], at))
    if not body.get('radius'):
        return ops
    hb = None
    for e in hj['exports']:
        if e['name'] == 'CollTree_Body_GEN_VARIABLE':
            hb = (e.get('properties') or {}).get('SphereRadius')
    if not hb:
        return ops
    k = float(body['radius']) / float(hb)
    for e in hj['exports']:
        c = (e.get('class') or '').split('.')[-1]
        pr = e.get('properties') or {}
        ex = '{cls}.' + e['name']
        if c == 'SphereComponent' and pr.get('SphereRadius') is not None:
            rr = round(pr['SphereRadius'] * k, 3)
            if e['name'] == 'Sphere_GEN_VARIABLE' and body.get('rootRadius'):       # the blocking sphere the actor walks with: smaller than the body so it fits under low ledges
                rr = float(body['rootRadius'])
            ops.append({'op': 'set_nested_value', 'export': ex, 'path': ['SphereRadius'], 'value': rr})
            rl = pr.get('RelativeLocation')
            if rl:
                if e['name'] == 'CollTree_Body_GEN_VARIABLE' or (body.get('centreSpheres') and e['name'].startswith('CollTree_')):
                    rl = {'X': 0.0, 'Y': 0.0, 'Z': 0.0}             # offsets along the HOST's bones mean nothing on ours: centre the hit spheres on the bone they now sit on
                ops.append({'op': 'set_vec', 'export': ex, 'prop': 'RelativeLocation', 'x': rl.get('X', 0) * k, 'y': rl.get('Y', 0) * k, 'z': rl.get('Z', 0) * k})
        elif c in ('AttackAffordanceComponent', 'TestCarryAffordanceComponent') and isinstance(pr.get('AffordanceSphere'), dict) and pr['AffordanceSphere'].get('Radius'):
            ops.append({'op': 'set_nested_value', 'export': ex, 'path': ['AffordanceSphere', 'Radius'], 'value': round(pr['AffordanceSphere']['Radius'] * k, 3)})
        elif c == 'CarrotCarryCircleComponent' and pr.get('Radius') is not None:
            # the ring the carrying Pikmin stand on: centred under the body and as wide as the corpse (the host's ring is a 20 cm ring set off to one side)
            cr = float(body.get('carryRadius') or (body['radius'] + 5))
            if 'Wing' in e['name']:
                cr = round(cr * float(pr['Radius']) / 20.0, 3)
            ops.append({'op': 'set_nested_value', 'export': ex, 'path': ['Radius'], 'value': cr})
            rl = pr.get('RelativeLocation') or {}
            if rl:
                ops.append({'op': 'set_vec', 'export': ex, 'prop': 'RelativeLocation', 'x': 0.0, 'y': 0.0, 'z': float(rl.get('Z', 0))})
        elif c == 'LifeComponent' and pr.get('HeightOffset') is not None:
            ops.append({'op': 'set_nested_value', 'export': ex, 'path': ['HeightOffset'], 'value': round(pr['HeightOffset'] * k, 3)})
        elif c == 'CarrotSkeletalMeshComponent' and pr.get('SkeletalMesh') is not None and 'AnimClass' in pr:      # the body mesh (not a shadow mesh)
            # the game keeps the root one blocking-sphere radius above the floor (Sphere_GEN_VARIABLE, scaled like every sphere): the mesh feet must be exactly there
            sph = next((e2 for e2 in hj['exports'] if e2['name'] == 'Sphere_GEN_VARIABLE'), None)
            root_h = float(body['rootRadius']) if body.get('rootRadius') else (float((sph.get('properties') or {}).get('SphereRadius', 0)) * k if sph else 0.0)
            ops.append({'op': 'set_vec', 'export': ex, 'prop': 'RelativeLocation', 'x': 0, 'y': 0, 'z': float(body['meshZ']) if body.get('meshZ') is not None else -(root_h or (body['radius'] + 5))})
            # like every treasure / enemy of the game: GActor.OriginalPhysicsRadiusZ = the root collision's half height (the root stands that high above the floor)
            if root_h:                                           # (a flying host such as the Jellyfloat has no root sphere size and keeps its class default)
                ops.append({'op': 'add_nested_prop', 'export': 'Default__{cls}', 'path': [], 'name': 'OriginalPhysicsRadiusZ', 'type': 'float', 'value': float(root_h)})
    return ops


HOST_ADAPTERS = {      # host class -> where the Apex marker goes (the runtime reads it from the host brain's parameter block)
    '/Game/Carrot4/Placeables/Teki/GIwakko.GIwakko_C': {'export': '{cls}.IwakkoAI_GEN_VARIABLE', 'path': ['IwakkoAIParameter', 'EncounterXY']},
    # Wollywog: FrogAIParameter.FaceWashRate (only the frog's own states read it; not stored in the Blueprint -> added)
    '/Game/Carrot4/Placeables/Teki/GBigFrog.GBigFrog_C': {'export': '{cls}.BigFrogAI_GEN_VARIABLE', 'path': ['FrogAIParameter', 'FaceWashRate'], 'add': True},
    # PullNekko (pullable root, host of pull objects such as the Flukeweed): PullNekkoAIParameter.TutorialAddPower (only the tutorial root's own states read it,
    # never serialised into a placement, so the class default reaches the brain); index = position among the pull objects of the build
    '/Game/Carrot4/Placeables/WorkObjects/PullNekko/GPullNekko.GPullNekko_C': {'export': '{cls}.PullNekkoAI_GEN_VARIABLE', 'path': ['PullNekkoAIParameter', 'TutorialAddPower']},
    # Kurage (Jellyfloat, host of floaters such as the Medusal Slurker): KurageAIParameter.IgnoreStopConditionBlendTime (only the Jellyfloat's own states read it;
    # not stored in the Blueprint -> added); the brain reaches the parameter block at *(brain+0x98)+0x17f8; index = position among the floaters of the build
    '/Game/Carrot4/Placeables/Teki/GKurage.GKurage_C': {'export': '{cls}.KurageAI_GEN_VARIABLE', 'path': ['KurageAIParameter', 'IgnoreStopConditionBlendTime'], 'add': True},
}
MARKER_BASE = 7777.0
# the neutral host: an enemy body whose brain the runtime locks and whose movement it switches off - only the Apex code moves it (no Jellyfloat flight,
# height or turning to fight; user 2026-10-31: "remove the jellyfish stuff from the modframe")
NEUTRAL_HOSTS = {'/Game/Carrot4/Placeables/Teki/GBigFrog.GBigFrog_C'}
NEUTRAL_FLOAT_MARKER = 500                                 # = runtime kNeutralFloatMarker (apex-ai.cpp)


def shell_ops(d):
    """The host's CrystalComponent is the shell, split into parts: one CrystalParameter per part.  A part's collision sphere (one of the host's own spheres, moved onto the part)
    absorbs the hits until that part's life is gone (the game applies the hits itself); after that the same sphere passes hits on to the body, so only the exposed part of the
    head takes damage.  A damage-rate event hides the part's material slots and plays the break effect at its bone.
    shell: {life, rockHits (per part), bombHits, effect, plates:[{name, tree, bone, radius, shapes?}]}"""
    sh = d.get('shell')
    if sh and sh.get('enabled') is False:
        # no shell: one inert crystal entry (no collision tree, no life) so the host code still finds a crystal component; the head sphere is the only hitbox
        ex0 = '{cls}.Crystal_GEN_VARIABLE'                      # the host's own single entry, made inert (its event list is kept as the host has it)
        has_crystal = any(e['name'] == 'Crystal_GEN_VARIABLE' for e in host_json(d['host']['class'])['exports'])
        ops = [] if not has_crystal else [{'op': 'set_name_nested', 'export': ex0, 'path': ['CrystalParameters', 0, 'CollTreeName'], 'value': 'None'},
               {'op': 'set_nested_value', 'export': ex0, 'path': ['CrystalParameters', 0, 'MaxLife'], 'value': 1.0},
               {'op': 'set_nested_value', 'export': ex0, 'path': ['CrystalParameters', 0, 'Life'], 'value': 0.0}]
        hd = sh.get('head')
        if hd:
            e2 = '{cls}.%s_GEN_VARIABLE' % hd['tree']
            ops.append({'op': 'set_nested_value', 'export': e2, 'path': ['SphereRadius'], 'value': float(hd['radius'])})
            hx = next((e for e in host_json(d['host']['class'])['exports'] if e['name'] == hd['tree'] + '_GEN_VARIABLE'), {})
            if 'RelativeLocation' in (hx.get('properties') or {}):
                o = hd.get('offset', [0, 0, 0])
                ops.append({'op': 'set_vec', 'export': e2, 'prop': 'RelativeLocation', 'x': float(o[0]), 'y': float(o[1]), 'z': float(o[2])})
        return ops
    if not sh or not sh.get('plates'):
        return []
    if sh.get('mode') == 'runtime':
        # the shell kept by the Apex runtime (host without a CrystalComponent): the class only gets the spheres - each plate's on its bone (body_ops re-attaches
        # them), sized to the plate; the bare head sphere inside them, given a hit sphere's collision when the host has it switched off (the Wollywog's corpse sphere)
        ops = []
        hd = sh.get('head')
        if hd and hd.get('bodyFrom'):
            ops.append({'op': 'copy_prop', 'from': '{cls}.%s_GEN_VARIABLE' % hd['bodyFrom'], 'to': '{cls}.%s_GEN_VARIABLE' % hd['tree'], 'prop': 'BodyInstance'})
        for pl in list(sh['plates']) + ([hd] if hd else []):
            ops.append({'op': 'set_nested_value', 'export': '{cls}.%s_GEN_VARIABLE' % pl['tree'], 'path': ['SphereRadius'], 'value': float(pl['radius'])})
        return ops
    ex = '{cls}.Crystal_GEN_VARIABLE'
    life = float(sh.get('life', 100.0))
    params = []
    eff = sh.get('effect')
    for pl in sh['plates']:
        hide = ['%s_%s' % (m, pl['name']) for m in sh.get('plateMaterials', ['crack_m', 'crystal_part_m', 'crystal_m'])]
        ev = {'rate': 0.0, 'hide': hide, 'show': [], 'effects': []}
        pe = pl.get('effect') or eff                              # each part can have its own break effect
        if pe:
            ev['effects'].append({'bone': pl.get('effectBone') or pl['bone'], 'package': pe.split('.')[0], 'object': pe.split('.')[-1], 'class_package': '/Script/Engine', 'class': 'ParticleSystem'})
        params.append({'coll': pl['tree'], 'maxLife': life, 'life': life, 'bomb': float(sh.get('bombHits', 1)), 'rock': float(sh.get('rockHits', 10)), 'purple': 0.0, 'events': [ev]})
    ops = [{'op': 'set_crystal_params', 'export': ex, 'params': params}]
    for pl in sh['plates']:                                   # the corpse sphere has no collision in the host (it is switched on at death): as a shell part it needs a shell sphere's collision setup
        if pl['tree'] == 'CollTree_Carcass':
            ops.append({'op': 'copy_prop', 'from': '{cls}.CollTree_Crystal_GEN_VARIABLE', 'to': '{cls}.CollTree_Carcass_GEN_VARIABLE', 'prop': 'BodyInstance'})
    spheres = list(sh['plates']) + ([sh['head']] if sh.get('head') else [])      # the head collider is the body's own sphere, small and inside the shell parts: only reachable where a part is broken
    for pl in spheres:                                        # the part's sphere: on the part, sized to it
        e2 = '{cls}.%s_GEN_VARIABLE' % pl['tree']
        ops.append({'op': 'set_nested_value', 'export': e2, 'path': ['SphereRadius'], 'value': float(pl['radius'])})
        if pl['tree'] == 'CollTree_Body':                       # the only host sphere with a stored offset (5 cm along its bone)
            o = pl.get('offset', [0, 0, 0])
            ops.append({'op': 'set_vec', 'export': e2, 'prop': 'RelativeLocation', 'x': float(o[0]), 'y': float(o[1]), 'z': float(o[2])})
    return ops


HOST_BONE_PATHS = {      # host class -> properties that name one of the HOST skeleton's bones (they must point at a bone of the new skeleton, else carrying / effects break)
    '/Game/Carrot4/Placeables/Teki/GIwakko.GIwakko_C': [
        ('carry', '{cls}.TestCarryAffordance_GEN_VARIABLE', ['AffordanceSphere', 'BoneName']),
        ('drop', '{cls}.IwakkoAI_GEN_VARIABLE', ['IwakkoAIParameter', 'KaraDropParam', 'DropActorParameter', 'BoneName'])] +
        [('effect', 'Default__{cls}', ['CommonEffectParam', k, 'OverrideSetting', 'OverrideLocationParam', 'BoneName'])
         for k in ('FreezeStart', 'FreezeLoop', 'FreezeEnd', 'FreezeBurnEnd', 'FreezeDead', 'FreezeDeadGhost', 'PoisonDamage')],
}


HOST_BONE_PATHS['/Game/Carrot4/Placeables/Teki/GBigFrog.GBigFrog_C'] = [
    ('effect', '{cls}.BigFrogAI_GEN_VARIABLE', ['FrogAIParameter', 'FlyEffectParam', 'BoneName']),
    ('effect', '{cls}.BigFrogAI_GEN_VARIABLE', ['DemoCameraLookAtParameter', 'BoneName'])]

HOST_BONE_PATHS['/Game/Carrot4/Placeables/Teki/GKurage.GKurage_C'] = [
    ('drop', '{cls}.KurageAI_GEN_VARIABLE', ['TekiAIParameter', 'DropParameter', 'DropActorParameter', 'BoneName']),
    ('camera', '{cls}.KurageAI_GEN_VARIABLE', ['CameraLookAtParameter', 'BoneName'])] + \
    [('effect', 'Default__{cls}', ['CommonEffectParam', k, 'OverrideSetting', 'OverrideLocationParam', 'BoneName'])
     for k in ('FreezeStart', 'FreezeLoop', 'FreezeEnd', 'FreezeBurnEnd', 'FreezeDead', 'FreezeDeadGhost', 'PoisonDamage', 'ShibireLoop')]

HOST_NULL_PATHS = {      # host class -> references to the host's own assets that must not survive in the new enemy
    '/Game/Carrot4/Placeables/Teki/GIwakko.GIwakko_C': [('{cls}.IwakkoAI_GEN_VARIABLE', ['IwakkoAIParameter', 'KaraActor'])],      # the host's dropped shell actor
}


def host_null_ops(d):
    return [{'op': 'set_null_nested', 'export': ex, 'path': path} for ex, path in HOST_NULL_PATHS.get(d['host']['class'], [])]


def host_bone_ops(d):
    bones = d.get('bones') or {}
    return [{'op': 'set_name_nested', 'export': ex, 'path': path, 'value': bones[role]} for role, ex, path in HOST_BONE_PATHS.get(d['host']['class'], []) if role in bones]


def is_object(d):
    """a creature definition of kind 'object' (e.g. the Flukeweed): no enemy tables, Piklopedia or name text; its runtime part is a pull object, not an AI graph"""
    return d.get('kind') == 'object'


def add_circuit(d, p3, log):
    """the definition's `circuit`: the Pikmin 3 map circuit of one bulb (cables, copper contacts, battery box) as rigid shapes of the model, with
    their map textures -> a merged geo json next to the model's own.  gapA / gapB = the ends of the ConnectLine placement's spline (where the
    Pikmin stand).  noArc: the model's own shapes (the connect_line current) are left out - user 2026-10-18 "there shouldnt be a sprite but a
    gap between cables"; the model keeps its bones (the grab bone)"""
    from . import p3mapcut as MC
    c = d['circuit']
    mwork = WORK / ('_map_' + c['map'])
    g = MC.map_geo(c['map'], mwork)
    keep = [tuple(k) for k in c.get('keepOut') or []]
    shapes, _ = MC.circuit_for_wire(g, tuple(c['centre']), float(c['radius']), tuple(c['gapA']), tuple(c['gapB']), keep_out=keep,
                                    drape=bool(c.get('drape', True)))
    geo = json.load(open(p3['geo']))
    own = [s for s in geo['shapes'] if not s['name'].startswith('circuit__')]
    if c.get('noArc'):
        log('  circuit: the model\'s own shapes left out (no arc): %s' % ', '.join(s['name'] for s in own))
        own = []
        geo['materials'] = [m for m in geo['materials'] if any(s['material'] == m['name'] for s in shapes)]
    geo['shapes'] = own + shapes
    have = {m['name'] for m in geo['materials']}
    for m in g['materials']:
        if m['name'] in {s['material'] for s in shapes} and m['name'] not in have:
            geo['materials'].append(m)
            for t in m['tex']:
                src = mwork / 'tex' / (t + '.png')
                if src.exists():
                    shutil.copy2(src, Path(p3['tex']) / src.name)
    out = Path(p3['work']) / 'geo_circuit.json'
    out.write_text(json.dumps(geo))
    log('  circuit: %s' % ', '.join('%s %d triangles' % (s['name'], len(s['indices']) // 3) for s in shapes))
    return str(out)


def needs_runtime(d):
    return bool((d.get('ai') or {}).get('states') or d.get('pull') or d.get('float') or d.get('walk') or d.get('hair'))


def marker_ops(d, index):
    ad = HOST_ADAPTERS.get(d['host']['class'])
    if not ad or not needs_runtime(d):
        return []
    if d.get('pull'):                                       # pull objects: their own number, unique over all Apex mods (two mods' list positions both 0 claimed each other's objects)
        index = int(d.get('markerId', 0))
    if d.get('float') and d['host']['class'] in NEUTRAL_HOSTS:   # a floater on the neutral host: 500 + its floater index (the host's own enemies use 0..)
        index = NEUTRAL_FLOAT_MARKER + index
    if ad.get('add'):
        return [{'op': 'add_nested_prop', 'export': ad['export'], 'path': ad['path'][:-1], 'name': ad['path'][-1], 'type': 'float', 'value': MARKER_BASE + index}]
    return [{'op': 'set_nested_value', 'export': ad['export'], 'path': ad['path'], 'value': MARKER_BASE + index}]


def double_sided(geo_path, materials, log):
    """the shapes of these Pikmin 3 materials get a reversed copy of every triangle (own vertices, normals flipped): Pikmin 3 draws its jelly parts
    without back-face culling; a Pikmin 4 material copy cannot be switched to two-sided (that shader permutation is not in the game). Idempotent."""
    import numpy as np
    g = json.load(open(geo_path)); n = 0
    for sh in g['shapes']:
        if sh['material'] not in materials or sh.get('doubled'):
            continue
        vc = sh['vtxCount']
        for k, v in sh['floats'].items():
            a = np.array(v).reshape(vc, -1)
            b = a.copy()
            if k.startswith('_n'):
                b[:, :3] = -b[:, :3]
            sh['floats'][k] = np.concatenate([a, b]).ravel().tolist()
        for k, v in sh['ints'].items():
            a = np.array(v).reshape(vc, -1); sh['ints'][k] = np.concatenate([a, a]).ravel().tolist()
        tri = np.array(sh['indices']).reshape(-1, 3)
        sh['indices'] = np.concatenate([tri, tri[:, [0, 2, 1]] + vc]).ravel().tolist()
        sh['vtxCount'] = vc * 2; sh['doubled'] = True; n += 1
    json.dump(g, open(geo_path, 'w'))
    if n:
        log('  double-sided: %d shape(s) (%s)' % (n, ', '.join(sorted(materials))))


def rename_bones(p3, names, log):
    """rename source bones before the Blender export (geo.json + pose.json, idempotent), e.g. the Flukeweed root -> S_j000: the PullNekko affordance
    builds its pull slots at the mesh bone named S_j000 (1.1.1 0xd339a0); without it every slot stays at the world origin"""
    g = json.load(open(p3['geo'])); pz = json.load(open(p3['pose'])); n = 0
    for b in g['bones']:
        if b['name'] in names:
            b['name'] = names[b['name']]; n += 1
    pz['bones'] = [names.get(b, b) for b in pz['bones']]
    for a in pz['anims'].values():
        a['bones'] = {names.get(k, k): v for k, v in a['bones'].items()}
    json.dump(g, open(p3['geo'], 'w')); json.dump(pz, open(p3['pose'], 'w'))
    if n:
        log('  bones renamed: %s' % ', '.join('%s -> %s' % kv for kv in names.items()))


def closed_eyelid(geo_path, ey, log):
    """Pikmin 3 eyelids are a texture shift (tex_mtx0 V: 0 = open, the dark eye; -0.5 = closed, the skin half of the lid texture) that Pikmin 4
    materials cannot animate.  So the lid shapes get a copy with the closed half of the texture (UV V - 0.5), a hair outside the open one, in its own
    material slot (eyelid.closedSlot) that the runtime shows while the P3 lid curve of the clip says 'closed' (idempotent)"""
    g = json.load(open(geo_path))
    slot = ey['closedSlot']
    if any(s['material'] == slot for s in g['shapes']):
        return
    src = [s for s in g['shapes'] if s['material'] == ey['material']]
    if not src:
        raise ValueError('eyelid: no shape with material %s' % ey['material'])
    for s in src:
        c = json.loads(json.dumps(s))
        c['name'] = s['name'].replace(ey['material'], slot) if ey['material'] in s['name'] else s['name'] + '_closed'
        c['material'] = slot
        uv = c['floats']['_u0']
        for i in range(1, len(uv), 4):
            uv[i] += float(ey.get('uvShift', -0.5))
        p, n = c['floats']['_p0'], c['floats'].get('_n0')
        if n:
            k = float(ey.get('lift', 0.04))
            for i in range(0, len(p), 4):
                for j in range(3):
                    p[i + j] += n[i + j] * k
        g['shapes'].append(c)
    m = next(x for x in g['materials'] if x['name'] == ey['material'])
    g['materials'].append(dict(json.loads(json.dumps(m)), name=slot))
    json.dump(g, open(geo_path, 'w'))
    log('  eyelid: %d closed-lid shape(s) in slot %s (UV V %+.2f)' % (len(src), slot, float(ey.get('uvShift', -0.5))))


def make_project(d, p3, log, ai_index=0):
    _paths()
    from backend import project as P, enemies as EN
    eid = d['id']
    name = 'apex_' + eid
    src = ED / 'projects/arena_empty'
    dst = ED / 'projects' / name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    (dst / 'assets/tex').mkdir(parents=True, exist_ok=True)
    if (d.get('shell') or {}).get('plates'):
        split_plates(p3['geo'], d['shell']['plates'])
    gp = Path(p3['geo'])
    if d.get('splitByBone'):
        split_by_bone(p3['geo'], d['splitByBone'], log)
    if d.get('geoEdit'):
        geo_edit(p3['geo'], d['geoEdit'], log)
    if d.get('mapTextures'):
        map_textures(p3, d['mapTextures'], log)
    if d.get('bendClips'):
        bend_clips(p3['pose'], p3['geo'], d['bendClips'], log)
    if d.get('dropClips'):
        drop_clips(p3['pose'], d['dropClips'], log)
    if d.get('renameBones'):
        rename_bones(p3, d['renameBones'], log)
    if d.get('doubleSided'):
        double_sided(p3['geo'], set(d['doubleSided']), log)
    if d.get('eyelid'):
        closed_eyelid(p3['geo'], d['eyelid'], log)
    gj = json.load(open(gp)); gj['rigid_scale_bones'] = d.get('rigid') or {}; gj['first_clip'] = d.get('idle'); gj['rest_pose'] = {'anim': d['idle'], 'frame': 0} if d.get('idle') and d.get('restPose') != 'bind' else None;   # restPose 'bind': the Pikmin 3 bind pose (a creature run by Pikmin 3's own code: its idle frame 0 hides bones at scale 0 = a degenerate reference pose, 2026-11-15 Mawdad tongue)
    gj['carcass_pose'] = d.get('carcassPose'); gj['track_bones'] = d.get('trackBones') or {}; gj['track_anims'] = d.get('trackAnims') or []; json.dump(gj, open(gp, 'w'))      # bones whose squash & stretch is dropped
    geo = json.load(open(p3['geo']))
    host = d['host']['class']
    host_dir = host.rsplit('/', 1)[0]
    info = EN.base_model_info(host)
    host_mi = d.get('materialBase') or next(iter(info['materials'].values()))      # the body material copies this instance (its texture parameter names)
    texs, mats, slot_map = p3_materials(dst, geo, Path(p3['tex']), host_mi, d.get('glass'))
    if d.get('materials'):                                     # per-material overrides (translucent parts, P3 colour tints, flat glass layers)
        t2, m2, s2 = p3_material_overrides(dst, geo, Path(p3['tex']), d['materials'])
        used = set(slot_map[k] for k in slot_map if k not in s2)
        texs = [t for t in texs if any(t['id'].startswith(u[len('custom:'):]) for u in used)] + t2
        mats = [m for m in mats if 'custom:' + m['id'] in used] + m2
        slot_map.update(s2)
    stats = {}
    pr = d.get('params') or {}
    if pr.get('MaxLife'):
        stats['MaxLife'] = float(pr['MaxLife'])
    if pr.get('Poko') is not None:
        stats['Poko'] = int(pr['Poko'])
    for k, v in (pr.get('tables') or {}).items():
        stats[k] = v
    enemy = {'id': eid, 'className': d.get('className'), 'name': d['name'], 'desc': (d.get('piklopedia') or {}).get('description') or d['name'], 'base': host, 'stats': stats, 'object': is_object(d),
             'classEdits': (life_edits(d, p3) + list(d.get('classEdits') or [])) if d.get('puppet') else      # puppet: the host blueprint unchanged (no resizing, bones or marker)
                           (life_edits(d, p3) + body_ops(d, host) + shell_ops(d) + host_bone_ops(d) + host_null_ops(d) + marker_ops(d, ai_index) + list(d.get('classEdits') or [])),
             'model': {'id': eid, 'materials': slot_map},
             'zukan': dict((d.get('piklopedia') or {}), enabled=bool((d.get('piklopedia') or {}).get('enabled', True)) and not is_object(d)),
             'apex': {'work': p3['work'], 'name': d.get('assetName') or eid, 'diagnostic': ('host_mesh ' + (d.get('diagnostic') or '')) if d.get('puppet') else d.get('diagnostic'), 'puppet': d.get('puppet'), 'puppetBody': d.get('puppetBody'), 'audio': d.get('audio'), 'shard': d.get('shard'), 'breakEffect': d.get('breakEffect'), 'idle': d.get('idle') or 'wait_stand', 'icon': str(FW / 'enemies' / d['icon']) if d.get('icon') else None, 'extraClasses': d.get('extraClasses') or [], 'holdAnim': (d.get('pull') or {}).get('holdAnim')}}       # idle: the spawn pose (first frame of that clip) until the AI ticks
    proj = json.load(open(dst / 'project.json'))
    proj['name'] = name
    proj['textures'] = texs
    proj['materials'] = mats
    proj['enemies'] = [enemy]
    proj['gates'] = []; proj['objectClones'] = []; proj['meshes'] = []
    proj['slot'] = {'kind': 'area', 'map': '', 'append': True}       # no map files: the creatures under test are placed by the separate test-spawn mod (apexfw/testmod.py, test-spawns.json)
    proj['entities'] = []
    json.dump(proj, open(dst / 'project.json', 'w'), indent=1)
    return name, proj


def prebuilt_atlas(d):
    """the virtual atlas of a prebuilt model: clip i (definition prebuilt.order) from frame i x stride, its own length (prebuilt.frames) -> work/<id>/atlas.json"""
    pb = d['prebuilt']; stride = int(pb.get('stride', 200))
    clips = {}
    for i, c in enumerate(pb['order']):
        n = int(pb['frames'][c])
        if n >= stride:
            raise ValueError('%s: clip %s has %d frames, the stride is %d' % (d['id'], c, n, stride))
        clips[c] = {'start': float(i * stride), 'end': float(i * stride + n)}
    atlas = {'clips': clips, 'frames': len(pb['order']) * stride, 'fps': 30.0}
    w = WORK / d['id']; w.mkdir(parents=True, exist_ok=True)
    (w / 'atlas.json').write_text(json.dumps(atlas, indent=1))
    return atlas


def make_project_prebuilt(d, log, ai_index=0):
    """as make_project, for a prebuilt model: the class wears the cooked mesh and clips named in the definition (they ship in their own container);
    nothing is imported or cooked, no materials (the mesh keeps its own)"""
    _paths()
    from backend import enemies as EN
    eid = d['id']
    name = 'apex_' + eid
    src = ED / 'projects/arena_empty'
    dst = ED / 'projects' / name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    atlas = prebuilt_atlas(d)
    host = d['host']['class']
    stats = {}
    pr = d.get('params') or {}
    if pr.get('MaxLife'):
        stats['MaxLife'] = float(pr['MaxLife'])
    if pr.get('Poko') is not None:
        stats['Poko'] = int(pr['Poko'])
    for k, v in (pr.get('tables') or {}).items():
        stats[k] = v
    enemy = {'id': eid, 'className': d.get('className'), 'name': d['name'], 'desc': (d.get('piklopedia') or {}).get('description') or d['name'], 'base': host, 'stats': stats,
             'object': is_object(d),
             'classEdits': life_edits(d, {}) + body_ops(d, host) + host_bone_ops(d) + host_null_ops(d) + marker_ops(d, ai_index) + list(d.get('classEdits') or []),
             'model': {'id': eid, 'materials': {}},
             'zukan': dict((d.get('piklopedia') or {}), enabled=bool((d.get('piklopedia') or {}).get('enabled', True)) and not is_object(d)),
             'apex': {'work': str(WORK / eid), 'name': d.get('assetName') or eid, 'prebuilt': dict(d['prebuilt'], atlas=atlas), 'diagnostic': d.get('diagnostic'),
                      'puppet': None, 'audio': d.get('audio'), 'idle': d.get('idle'), 'icon': None, 'extraClasses': d.get('extraClasses') or [], 'holdAnim': None}}
    proj = json.load(open(dst / 'project.json'))
    proj['name'] = name
    proj['textures'] = []; proj['materials'] = []
    proj['enemies'] = [enemy]
    proj['gates'] = []; proj['objectClones'] = []; proj['meshes'] = []
    proj['slot'] = {'kind': 'area', 'map': '', 'append': True}
    proj['entities'] = []
    json.dump(proj, open(dst / 'project.json', 'w'), indent=1)
    log('  prebuilt model: %s (%d clips on a virtual atlas, stride %d)' % (d['prebuilt']['mesh']['object'], len(atlas['clips']), int(d['prebuilt'].get('stride', 200))))
    return name, proj


def build(enemy_id, options=None, log=print):
    """Build the enemy's test mod. options: modName (default apex-<id>), install, release, version, pakIndex."""
    _paths()
    options = dict(options or {})
    d = load_definition(enemy_id)
    if d.get('bulb'):                                       # a static-part object (the Phosbat bulb): its own build (apexfw/staticobj.py)
        from .staticobj import build as build_static
        return build_static(enemy_id, options, log)
    t0 = time.time()
    log('Apex build: %s' % d['name'])
    from . import sources
    sources.gate(d, log)                                    # every value has a checked source and the user approved the table (else nothing is built)
    src = d.get('source') or {}
    if not src.get('archive'):
        raise ValueError('definition has no source.archive (only Pikmin 3 sources are implemented)')
    if d.get('prebuilt'):                                   # a prebuilt model (cooked packages of its own, e.g. the Pikmin 2 Dirigibug): no Pikmin 3 extraction
        pname, proj = make_project_prebuilt(d, log)
    else:
        p3 = p3source.extract(src['archive'], WORK / enemy_id, log)
        if d.get('circuit'):                                # Pikmin 3 map pieces fixed to the model's root (the wire's cables + terminal caps, apexfw/p3mapcut.py)
            p3['geo'] = add_circuit(d, p3, log)
        pname, proj = make_project(d, p3, log)
    from backend import exporter
    opts = {'install': False, 'release': False, 'modName': options.get('modName') or 'apex-' + enemy_id,
            'version': options.get('version', '0.1'), 'pakIndex': options.get('pakIndex', d.get('pakIndex', 20)), 'includeEntities': False}     # own pak number per creature mod: two mods with the same pak file name hide each other
    res = exporter.build(log, pname, opts)
    if needs_runtime(d) and (d.get('codeMod') or {}).get('in'):
        log('[code] no code part of its own: it runs in apex-%s (both mods must be enabled)' % d['codeMod']['in'])
    elif needs_runtime(d):
        slot = pick_code_slot(opts['modName'], int((d.get('codeMod') or {}).get('slot', 8)), log)
        res['codeMod'] = build_code_mod([enemy_id], Path(res['folder']), log, slot=slot)
    folder = Path(res['folder'])
    mod = opts['modName']
    (folder / 'credit.json').unlink(missing_ok=True)       # the credits are in the code mod itself (apex-ai.cpp: two plain copies + a checked secret one)
    if d.get('ddt'):                      # Dandori Desktop files (ddt/), only when the definition asks for them (paused 2026-10-15: DDT gets its own modding plugin)
        from . import ddtpack
        from backend import enemies as EN
        cid = ('TEKP4' + ''.join(c for c in enemy_id if c.isalnum()).upper())[:24]
        try:
            ddtpack.write(d, folder, EN.class_path(proj['enemies'][0]), cid, log)
        except Exception as ex:
            log('  WARNING: ddt/ folder not written: %s' % ex)
    if options.get('install'):
        from backend import config
        dst = config.RYUJINX_MODS / mod
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(folder, dst, ignore=shutil.ignore_patterns('BUILD-INFO.json', '.DS_Store'))
        res['installed'] = str(dst)
        log('installed into Ryujinx: %s' % dst)
        from . import modstate
        res['ryujinx'] = modstate.report([mod], log)          # disabled in Ryujinx / a subsdk clash = nothing to test
    if options.get('release'):
        import zipfile
        z = folder.parent / ('%s-v%s.zip' % (mod, opts['version']))
        with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(folder.rglob('*')):
                if f.is_file() and f.name not in ('BUILD-INFO.json', '.DS_Store'):
                    zf.write(f, str(Path(mod) / f.relative_to(folder)))
        res['release'] = str(z)
        log('release zip: %s' % z)
    log('Apex build done in %.0f s' % (time.time() - t0))
    return res


NPDM = FW.parent / 'release/glow-pikmin-v1.5/glow-pikmin/exefs/main.npdm'


GAME_SUBSDK = {0}                                           # Pikmin 4 itself ships exefs/subsdk0 (rtld, main, sdk, subsdk0)


def used_code_slots(own_mod):
    """{slot: [mod names]} of the exefs/subsdk<N> files of every other mod in the Ryujinx mods folder (enabled or not)"""
    from backend import config
    used = {}
    for m in sorted(config.RYUJINX_MODS.iterdir()) if config.RYUJINX_MODS.exists() else []:
        if m.name == own_mod or m.name.startswith(own_mod + ' ') or not (m / 'exefs').is_dir():     # 'apex-crushblat 2' = a Finder copy of the same mod (only one may be enabled)
            continue
        for f in (m / 'exefs').glob('subsdk*'):
            if f.name[6:].isdigit():
                used.setdefault(int(f.name[6:]), []).append(m.name)
    return used


def pick_code_slot(own_mod, preferred, log):
    """exefs/subsdk<N> for this mod: the preferred number unless another mod already uses it, else the highest free one (1..9).
    Two mods with the same subsdk number cannot both load (only one file of that name is used)."""
    used = used_code_slots(own_mod)
    if __import__('os').environ.get('APEX_FORCE_SLOT') == '1' and preferred not in GAME_SUBSDK:      # bundles: every slot 1..9 is taken by some installed mod; modstate checks the ENABLED ones
        log('[code] subsdk%d (forced; also in installed mod(s) %s - never enable those together)' % (preferred, '/'.join(used.get(preferred, [])) or 'none'))
        return preferred
    if preferred not in GAME_SUBSDK and preferred not in used:
        log('[code] subsdk%d (free; other mods use %s)' % (preferred, ', '.join('%d: %s' % (k, '/'.join(v)) for k, v in sorted(used.items())) or 'none'))
        return preferred
    free = [n for n in range(9, 0, -1) if n not in used and n not in GAME_SUBSDK]
    if not free:
        raise RuntimeError('no free exefs/subsdk slot: 1..9 are all used by other mods (%s)' % used)
    log('[code] subsdk%d is used by %s: using subsdk%d instead' % (preferred, '/'.join(used.get(preferred, ['the game'])), free[0]))
    return free[0]


def paks_hash(folder: Path):
    """short hash of the mod's pak files (romfs/.../Paks): the build stamp ties a game log to the exact model / texture / sound build"""
    import hashlib
    h = hashlib.md5()
    for f in sorted((Path(folder) / 'romfs/Carrot4/Content/Paks').glob('*')) if (Path(folder) / 'romfs').exists() else []:
        h.update(f.name.encode()); h.update(f.read_bytes())
    return h.hexdigest()[:8]


def build_stamp(folder: Path):
    """"<mod> <yyyy-mm-dd hh:mm> paks <hash>" - logged at start by test builds (apexfw.testplan finds which build a log is from)"""
    return '%s %s paks %s' % (Path(folder).name, time.strftime('%Y-%m-%d %H:%M'), paks_hash(folder))


def build_code_mod(ids, folder: Path, log, slot=8, release=False):
    """compile the AI graphs of `ids`, build the runtime (codemod/mods_src/apex-ai.cpp) and put exefs/subsdk<slot> + main.npdm into the mod folder.
    release=True: no log text in the file (the zip people download; test builds keep the [apex] log lines)"""
    import subprocess, os
    from . import aicompile
    aicompile.main(ids)
    log('[code] building the Apex runtime (exlaunch)%s' % (' - RELEASE: no log text' if release else ''))
    r = subprocess.run(['/bin/zsh', str(FW.parent / 'codemod/build.sh'), 'apex-ai', str(slot)], capture_output=True, text=True,
                       env=dict(os.environ, APEX_RELEASE='1' if release else '0', APEX_BUILD_STAMP='' if release else build_stamp(folder)))
    if r.returncode:
        raise RuntimeError('code mod build failed:\n' + (r.stdout + r.stderr)[-1500:])
    sub = FW.parent / 'mods/apex-ai/exefs' / ('subsdk%d' % slot)
    ex = folder / 'exefs'
    ex.mkdir(parents=True, exist_ok=True)
    shutil.copy2(sub, ex / sub.name)
    if NPDM.exists():
        shutil.copy2(NPDM, ex / 'main.npdm')
    else:
        log('  WARNING: reference main.npdm not found (%s): add one before releasing' % NPDM)
    log('[code] exefs/%s (%d bytes) + main.npdm added' % (sub.name, sub.stat().st_size))
    return {'subsdk': str(ex / sub.name)}


if __name__ == '__main__':
    r = build(sys.argv[1], {'install': '--install' in sys.argv})
    print('RESULT', r.get('folder'))
