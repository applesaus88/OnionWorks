"""API routes of editor v1.0: object library with pictures, per-object parameters, open game map / import mod, waypoints, setup check."""
import asyncio, json, re
from pathlib import Path
from aiohttp import web
from . import config


def _clean(o):
    if isinstance(o, float):
        return o if o == o and o not in (float('inf'), float('-inf')) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def _dumps(o):
    return json.dumps(_clean(o))


# the player's own requests that must answer at once (Report a problem, the update check, show the zip) get their own two workers
# (user 2026-12-10: "Why does creating a report zip takes so long? shouldnt it get priority"): every other request shares the default pool,
# and while a map opens dozens of model requests wait in it for the model export - a report queued behind all of them
import concurrent.futures as _cf
_PRIO = _cf.ThreadPoolExecutor(max_workers=2, thread_name_prefix='prio')


def _jp(fn):
    return _j(fn, _PRIO)


def _j(fn, pool=None):
    async def h(req):
        try:
            body = await req.json() if req.can_read_body and req.content_type == 'application/json' else {}
            loop = asyncio.get_running_loop()
            res = await loop.run_in_executor(pool, lambda: fn(req.match_info, req.query, body))
            return web.json_response(res, dumps=_dumps)
        except Exception as e:
            return web.json_response({'error': str(e)}, status=400)
    return h


def _library(m, q, b):
    from . import library as L
    return {'items': L.library(), 'extra': L.extra_items(), 'groups': L.groups(), 'icons': L.icon_status()}


async def icon_get(req):
    from . import library as L
    p = L.icon_path(req.match_info['key'])
    if not p.exists():
        return web.Response(status=404)
    return web.FileResponse(p, headers={'Cache-Control': 'max-age=3600'})


async def map_pic_get(req):
    from . import mappics
    import asyncio                                          # the first one may export all the map pictures (a minute): not on the server's own thread
    p = await asyncio.to_thread(mappics.pic_path, req.match_info['level'], req.query.get('kind', 'photo'), req.query.get('mode'))
    if not p:
        return web.Response(status=404)
    return web.FileResponse(p, headers={'Cache-Control': 'max-age=86400'})


async def model_tex_get(req):
    from . import modeltex as MT
    p = MT.tex_path(req.match_info['name'])
    if not p.exists():
        return web.Response(status=404)
    return web.FileResponse(p, headers={'Cache-Control': 'max-age=86400'})


async def material_tex_get(req):
    """the base-colour texture of a game material (for your own ground in the editor: S70), converted on first use: {tex} or {tex: null}"""
    import asyncio
    from . import modeltex as MT
    mat = req.query.get('mat', '')
    def run():
        from . import groundmat
        t = groundmat.ground_texture(mat.split('.')[-1] if '.' in mat else mat.split('/')[-1])     # the texture the game shows on your ground (S77: the Soft twin's)
        if t:
            MT.export_textures([t])
            if MT.tex_path(t.split('/')[-1]).exists():
                return {'tex': t.split('/')[-1]}
        return {'tex': None}
    return web.json_response(await asyncio.get_running_loop().run_in_executor(None, run))


async def scenery_get(req):
    """the terrain editor's Props brush list (S81): {items: [{pkg, name, label, area, cat, solid}]}"""
    import asyncio, math
    from . import gamemeshes as GMx, propcollision as PC
    q, cat = req.query.get('q', ''), req.query.get('cat', '')
    def run():
        items = GMx.scenery(q, cat, int(req.query.get('limit', 150)), req.query.get('area', ''))
        for it in items:
            it['solid'] = PC.plan(it['pkg'])['how'] != 'none'
            it['pose'] = GMx.game_pose(it['name'])                  # S83: tipped over / upside down in the game
            sz = GMx.prop_sizes().get(it['name']); it['wm'] = max(sz[0], sz[1]) if sz else 0      # W4 width in m: props keep room by their size
            it['off'] = [sz[3], sz[4], sz[5]] if sz and (math.hypot(sz[3], sz[4]) > 30 or abs(sz[5]) > 30) else None       # W4 the mesh far from the pivot (built in place): middle x, y and bottom z, cm
        return {'items': items, 'cats': [c for c, _ in GMx.SCENERY_CATS] + ['Other']}
    return web.json_response(await asyncio.get_running_loop().run_in_executor(None, run))


async def scenery_solid_post(req):
    """which placed props are solid (have game collision or their own shape): {pkgs: [...]} -> {pkg: bool}. The Props brush puts new props on
    top of solid ones (user 2026-10-28: 'The brush only works on ground and not on other props')"""
    import asyncio
    from . import propcollision as PC
    pkgs = list(dict.fromkeys((await req.json()).get('pkgs') or []))[:5000]
    def run():
        out = {}
        for p in pkgs:
            try:
                out[p] = PC.plan(p)['how'] != 'none'
            except Exception:
                out[p] = False
        return out
    return web.json_response(await asyncio.get_running_loop().run_in_executor(None, run))


def class_lift():
    """{class path: cm} how high the game places gates and walls above the floor: the median of every copy in the game's areas and caves (pivot z
    minus the walkable floor under it). The editor guessed it from the model (the lowest part's anchor) and put a dirt wall at 38 cm where the game
    has 24 cm (16 - 31, 40 copies): its rubble after breaking sat 14 cm too high (user 2026-10-28). Cached in cache/class_lift.json."""
    import statistics, re as _re
    cp = config.CACHE / 'class_lift3.json'                 # 2: every placeable, not only gates / walls / geysers; 3 (2026-12-02 "place on navmesh for every
                                                           # object"): kinds with 1-2 game copies too, when those stand normally (-40 .. 120 cm)
    if cp.exists():
        return json.load(open(cp))
    from . import gameindex as G, navroute
    offs = {}
    for m in G.list_maps():
        if not ('Main/Area' in m['id'] or 'Madori/Cave' in m['id']):
            continue
        try:
            pl = G.load_placements(m['id'])
        except Exception:
            continue
        for e in pl:
            cls = e.get('cls') or ''
            if len(offs.get(cls, [])) >= 40 or not cls.startswith('/Game/Carrot4/Placeables/'):     # every placeable (user 2026-11-11: the Burrowing Snagret stood 141 cm up - the
                continue                                                                           # model guess - where the game puts it 77 cm over the floor, half in its burrow)
            x, y, z = e['pos']
            try:
                f = navroute.floor_kind_z(m['id'], x, y, z, 250.0, ('walk', 'closed', 'object'))
            except Exception:
                f = None
            if f is not None and -150 < z - f < 300:
                offs.setdefault(cls, []).append(z - f)
    out = {c: round(statistics.median(v)) for c, v in offs.items() if len(v) >= 3 or _re.search(r'Gate|Wall|Geyser', c.split('/')[-1]) or all(-40 <= x <= 120 for x in v)}   # 3 copies, or 1-2 that stand normally (one odd spot is no rule)
    if out:                                          # no game data yet: never keep an empty table
        config.CACHE.mkdir(exist_ok=True)
        json.dump(out, open(cp, 'w'), indent=1)
    return out


async def slot_base_get(req):
    """the game's own first base of a map (user 2026-10-28: 'the intro cutscene for landing with the onion doesnt get the onion on the correct spot
    and it warps to the correct spot directly after the cutscene'): the arrival cutscene (DPP_*_CourseIn binds GPod, GOnyon, GAvatar, GHappy) lands
    the Onion at the game's offset from the ship. {pod: {pos, yaw}, onion: {pos, yaw}} of GPod_C / GOnyon_C in the map's main Objects list"""
    import asyncio
    from . import gameindex as G
    slot = req.query.get('slot', '')
    def run():
        pl = G.load_placements(slot)
        def pick(cls):
            c = [e for e in pl if (e.get('cls') or '').endswith(cls)]
            c.sort(key=lambda e: (not str(e.get('file', '')).endswith('_P_Objects'), str(e.get('file', ''))))
            return {'pos': c[0]['pos'], 'yaw': c[0].get('yaw') or 0.0} if c else None
        return {'pod': pick('/GPod.GPod_C'), 'onion': pick('/GOnyon.GOnyon_C')}
    return web.json_response(await asyncio.get_running_loop().run_in_executor(None, run))


async def class_lift_get(req):
    import asyncio
    return web.json_response(await asyncio.get_running_loop().run_in_executor(None, class_lift))


async def scenery_sets_get(req):
    """W4 look-based prop mixes for the Props brush (backend/data/scenery_sets.json resolved to real props): {sets: [...]}"""
    import asyncio
    from . import gamemeshes as GMx
    return web.json_response({'sets': await asyncio.get_running_loop().run_in_executor(None, GMx.scenery_sets)})


async def assets_get(req):
    """W5 the asset browser's list of scenery props: {items: [...]}"""
    import asyncio
    from . import gamemeshes as GMx
    return web.json_response({'items': await asyncio.get_running_loop().run_in_executor(None, GMx.assets)})


async def terrain_uv_post(req):
    """the seamless ground texture coordinates (terrainuv.unwrap) for the editor's view, so it shows what the build makes. Body (little-endian):
    int32 n, float32 cell, origin x, origin y, then n*n float32 heights, sideways moves x, sideways moves y (cm). Answer: n*n float32 U then V (cm)"""
    import asyncio, struct
    import numpy as np
    from . import terrainuv
    b = await req.read()
    n = struct.unpack('<i', b[:4])[0]; cell, o0, o1 = struct.unpack('<3f', b[4:16])
    if not (2 <= n <= 4097) or len(b) < 16 + 12 * n * n:
        return web.json_response({'error': 'bad terrain data'}, status=400)
    import hashlib
    cdir = config.CACHE / 'terrainuv'; cdir.mkdir(parents=True, exist_ok=True)
    cf = cdir / (hashlib.sha1(b[:16 + 12 * n * n] + str((terrainuv.ROUNDS, Path(terrainuv.__file__).stat().st_mtime_ns)).encode()).hexdigest() + '.f32')     # the same ground again (reopened, undone): at once
    if cf.exists():
        try:
            cf.touch(); return web.Response(body=cf.read_bytes(), content_type='application/octet-stream')
        except OSError:
            pass
    a = np.frombuffer(b, '<f4', 3 * n * n, 16).reshape(3, n, n).astype(np.float64)
    U, V = await asyncio.get_running_loop().run_in_executor(None, lambda: terrainuv.unwrap(a[0], cell, (o0, o1), a[1], a[2]))
    out = np.concatenate([U.ravel(), V.ravel()]).astype('<f4').tobytes()
    try:
        cf.write_bytes(out)
        old = sorted(cdir.glob('*.f32'), key=lambda f: f.stat().st_mtime)[:-24]       # the newest 24 kept (2 MB each at 513 x 513)
        for f in old:
            f.unlink()
    except OSError:
        pass
    return web.Response(body=out, content_type='application/octet-stream')


async def prop_pose_get(req):
    """how the game lays a model (S83): {pose: {pitch, roll, sink} | null}"""
    from . import gamemeshes as GMx
    return web.json_response({'pose': GMx.game_pose(req.query.get('pkg', ''))})


async def prop_collision_get(req):
    """what collision a placed game model gets in the game (S78): {how, text}"""
    import asyncio
    from . import propcollision as PC
    pkg, setting = req.query.get('pkg', ''), req.query.get('setting', 'game')
    def run():
        pl = PC.plan(pkg, setting)
        txt = {'game': "the game's own collision for it", 'own': 'its own collision (built into the model)',
               'shape': 'solid: its own shape is used as collision', 'none': 'none - Pikmin and the Captain walk through it'}[pl['how']]
        if setting == 'game' and pl['how'] == 'none':
            txt = 'none - a plant / soft model, Pikmin walk through it like in the game'
        return {'how': pl['how'], 'text': txt}
    return web.json_response(await asyncio.get_running_loop().run_in_executor(None, run))


async def model_info_post(req):
    import asyncio
    from . import modeltex as MT
    b = await req.json()
    r = await asyncio.get_running_loop().run_in_executor(None, MT.info, list(b.get('pkgs') or [])[:200])
    return web.json_response(r)


async def icon_put(req):
    from . import library as L
    try:
        return web.json_response(L.save_thumbnail(req.match_info['key'], await req.read()))
    except Exception as e:
        return web.json_response({'error': str(e)}, status=400)


def _params(m, q, b):
    from . import params as PA
    return PA.describe(m['name'], b['entity'])


def _param_code(m, q, b):
    """the selected object's saved settings as a commented Python file (Export parameter code)"""
    from . import paramcode
    name, text = paramcode.code_for(m['name'], b['entity'])
    return {'name': name, 'text': text}


def _redirect_scenes(m, q, b):
    from . import redirects
    s = redirects.scenes()
    return {'challenges': {k: v['level'] for k, v in s['challenges'].items()}, 'arenas': {k: [x['scene'] for x in v] for k, v in s['arenas'].items()}}


def _treasure_holders(m, q, b):
    from . import treasureholders
    return {'holders': treasureholders.holders(m['name'])}


def _open_map(m, q, b):
    from . import modimport as MI
    logs = []
    r = MI.open_game_map(b['name'], b['map'], logs.append, b.get('mode') or None)
    r['log'] = logs
    return r


def _mod_scan(m, q, b):
    from . import modimport as MI
    logs = []
    r = MI.scan_mod(b['path'], logs.append)
    r['log'] = logs
    return r


START_JOB = None                         # server.start_job, set by server.py before register()


def _mod_import_job(m, q, b):
    """the import as a background job with a progress bar (user 2026-11-10: "give this a loading bar"); one at a time with builds (two at once
    left files out)"""
    if START_JOB is None:
        raise RuntimeError('background jobs are not available')
    if not (b.get('name') or '').strip():
        raise ValueError('no name for the imported map')
    if config.project_dir(b['name'].strip()).exists() and not b.get('overwrite'):
        raise ValueError('a map called "%s" already exists: choose another name or replace it' % b['name'].strip())
    def run(log):
        r = _mod_import(m, q, b, log)
        return {k: v for k, v in r.items() if k != 'log'}
    return {'job': START_JOB(run, exclusive=True)}


def _mod_import(m, q, b, joblog=None):
    """import a mod's map as a project. A name that is taken (user 2026-11-10: "give the option to rename it before importing or to overwrite the
    existing mod"): refused unless b.overwrite - then the old map goes to the bin first (its single-map hack of the same name too) and the new one
    takes its place in the old map's hack"""
    from . import modimport as MI, project as P, hacks as H
    name = (b.get('name') or '').strip()
    if not name:
        raise ValueError('no name for the imported map')
    logs = []
    if joblog:                                                    # running as a job: every line straight into the job's log (and its progress)
        logs = type('L', (list,), {})()
        logs.append = joblog
        logs.progress = getattr(joblog, 'progress', None)
    exists = config.project_dir(name).exists()
    old_hack = H.hack_of(name) if exists else None
    if exists and not b.get('overwrite'):
        raise ValueError('a map called "%s" already exists: choose another name or replace it' % name)
    if exists:
        P.delete(name)
        logs.append('the old "%s" is in the bin (map-editor/trash)' % name)
        if old_hack:
            h = H.load(old_hack)
            h['maps'] = [x for x in h['maps'] if x != name]
            if not h['maps'] and old_hack == name:
                H.delete(old_hack)                                # its own single-map hack: made again when the new map opens
                old_hack = None
            else:
                H.save(h)
    r = MI.import_mod(name, b['path'], b['map'], logs.append)
    if old_hack:                                                  # the replacement takes the old one's place in its hack
        H.add_map(old_hack, name)
        r['hack'] = old_hack
    r['log'] = logs
    return r


def _links(m, q, b):
    from . import modimport as MI
    return MI._game_links(m['id'])


def _floor(m, q, b):
    from . import modimport as MI
    return MI.game_floor(m['id'])


def _walk(m, q, b):
    """can the Pikmin walk from b.a to b.b on this project's game map (its own path edits included)"""
    from . import navroute, project as PRJ
    proj = b if 'baseMap' in b else PRJ.load_json(m['name'])          # the editor sends its current (maybe unsaved) paths
    if not proj.get('baseMap'):
        return _own_walk(m['name'], b)
    return navroute.route(proj['baseMap'], b['a'], b['b'], proj.get('gameLinks') or [], proj.get('gameLinkEdits') or [], proj.get('navlinks') or [])


# gates on your own ground (user 2026-10-27: "i cant test walkability?"): class -> (centre along its span from the object's origin, half length), cm,
# as samples/garden_engine.py places them (assembly nav boxes); a closed gate blocks 60 cm either side of its line
_GATE_SPAN = {'GVarGateSoftNoPillar': (138.0, 138.0), 'GVarGateSoft': (150.0, 180.0), 'GVarGateDenkiNoPillar': (168.0, 168.0), 'GVarGateDenki': (168.0, 205.0),
              'GVarGateBomb': (175.0, 205.0), 'GVarGateIce': (80.0, 118.0), 'GGateRock300uu': (-13.0, 152.0), 'GGateRock175uu': (5.0, 80.0),
              'GTriggerDoor': (188.0, 188.0), 'GTriggerDoorSwitchOff': (170.0, 200.0)}


def _extras_check(name):
    """for the Build tab: the slot the code extras would take and the ticked extras that are also enabled on their own in Ryujinx"""
    from . import extras as X, hacks as H
    h = H.load(name); mod = (h.get('modName') or name).strip().replace(' ', '-')
    used, _ = X.ryujinx_slots(skip=(mod,))
    free = [s for s in (9, 8, 6, 5, 2, 1, 3, 4, 7) if s not in used]          # never 0: the game's own subsdk0
    return {'used': {str(k): v for k, v in used.items()}, 'slot': h.get('extrasSlot') if h.get('extrasSlot') not in (None, '') else (free[0] if free else None),
            'twins': X.twins_enabled(h, mod), 'npdm': X.npdm_status()}


def _own_walk(name, b):
    """the walk test on a project with its own ground: the editor's walkable cells (the light-blue ones: the same rule as the carry check), your solid
    models, water boxes and closed gates in the way; bridges, climbing walls and your waypoints join the ground. An estimate: the game's floor is
    baked when the mod is built."""
    import math
    import numpy as np
    from . import analysis as A, project as P, objlinks, propcollision, gameindex as G
    proj = P.load_json(name)
    n = proj['terrain']['n']; cell = proj['terrain']['cell']; origin = tuple(proj['terrain']['origin'])
    h = P.load_height(name)
    holes = P.load_u8(name, 'terrain/holes.u8', n) if P.file_path(name, 'terrain/holes.u8').exists() else None
    nn_ = P.load_nonav(name, n)                                                  # the No navmesh paint: no floor
    if nn_ is not None:
        holes = (holes.astype(bool) if holes is not None else np.zeros((n, n), bool)) | nn_
    water = P.load_u8(name, 'terrain/water.u8', n) if P.file_path(name, 'terrain/water.u8').exists() else None
    cls, ok = A.walkable_mask(h, cell, 'pikmin', holes, water, None)
    solid, who = propcollision.blocked_cells(name, proj, h, cell, origin)
    ys, xs = np.mgrid[0:n, 0:n]; X = origin[0] + xs * cell; Y = origin[1] + ys * cell
    wet = np.zeros((n, n), bool); gate = np.zeros((n, n), bool)
    for e in proj['entities']:
        c = e.get('cls') or ''
        if 'WaterBox' in c:
            sc = e.get('scale') or [1, 1, 1]; x0, y0, z0 = e['pos']
            top = z0 + 50.0 * float(sc[2])
            wet |= (np.abs(X - x0) <= 50.0 * float(sc[0])) & (np.abs(Y - y0) <= 50.0 * float(sc[1])) & (h < top - 5)
        short = G.short_name(c) if c else ''
        if short in _GATE_SPAN:
            c0, hl = _GATE_SPAN[short]; a = math.radians(e.get('yaw') or 0); ux, uy = math.cos(a), math.sin(a)
            cx, cy = e['pos'][0] + ux * c0, e['pos'][1] + uy * c0
            u = (X - cx) * ux + (Y - cy) * uy; v = -(X - cx) * uy + (Y - cy) * ux
            gate |= (np.abs(u) <= hl + 30) & (np.abs(v) <= 60)
    links = list(b.get('navlinks') if b.get('navlinks') is not None else (proj.get('navlinks') or [])) + objlinks.carry_links(name, proj) + objlinks.geyser_links(proj)
    from scipy import ndimage
    from collections import deque
    ai, aj = A.world_to_cell(b['a'][0], b['a'][1], origin, cell); bi, bj = A.world_to_cell(b['b'][0], b['b'][1], origin, cell)

    def snap(m_, x, y, r=10):                     # the nearest walkable cell within r cells (2 m)
        i, j = A.world_to_cell(x, y, origin, cell)
        for rr in range(r + 1):
            win = m_[max(i - rr, 0):i + rr + 1, max(j - rr, 0):j + rr + 1]
            if win.any():
                k = np.argwhere(win)[0]; return (max(i - rr, 0) + int(k[0]), max(j - rr, 0) + int(k[1]))
        return None

    def route(m_):
        """components of the ground joined by the links IN THEIR DIRECTION (a drop off a ledge is one way), then A* inside each piece"""
        lab, _n = ndimage.label(m_, structure=np.ones((3, 3)))
        s_, t_ = snap(m_, *b['a'][:2], r=3), snap(m_, *b['b'][:2], r=3)
        if not s_ or not t_:
            return None
        edges = {}
        for l in links:
            ca, cb = snap(m_, *l['a'][:2]), snap(m_, *l['b'][:2])
            if not ca or not cb or lab[ca] == lab[cb]:
                continue
            two = l.get('bidir') or l.get('type') in ('bridge', 'climb', 'zipline', 'string')
            edges.setdefault(lab[ca], []).append((lab[cb], ca, cb, l))
            if two:
                edges.setdefault(lab[cb], []).append((lab[ca], cb, ca, l))
        src, dst = lab[s_], lab[t_]
        prev = {src: None}; q = deque([src])
        while q:
            k = q.popleft()
            if k == dst:
                break
            for k2, ca, cb, l in edges.get(k, []):
                if k2 not in prev:
                    prev[k2] = (k, ca, cb, l); q.append(k2)
        if dst not in prev:
            return None
        hops, k = [], dst
        while prev[k]:
            k0, ca, cb, l = prev[k]; hops.append((ca, cb, l)); k = k0
        hops = hops[::-1]
        pts, length, here, used = [], 0.0, s_, {}
        for ca, cb, l in hops + [(t_, None, None)]:
            seg = A.astar(m_, h, cell, here, ca) or [here, ca]
            length += sum(math.hypot(seg[k + 1][0] - seg[k][0], seg[k + 1][1] - seg[k][1]) for k in range(len(seg) - 1)) * cell
            pts += [A.cell_to_world(i, j, origin, cell) + (float(h[i, j]),) for i, j in seg[::max(1, len(seg) // 40)]]
            if cb is None:
                break
            length += math.hypot(l['b'][0] - l['a'][0], l['b'][1] - l['a'][1]); here = cb
            kind = l.get('type') or 'walk'; used[kind] = used.get(kind, 0) + 1
        return pts, length, used

    res = {'own': True, 'note': 'your own ground: worked out on the editor\'s walkable (light-blue) cells; the game bakes its floor when you build'}
    base = ok & ~solid
    for m_, extra in ((base & ~wet & ~gate, {}), (base & ~gate, {'water': True}), (base & ~wet, {'needsOpening': True}), (base, {'needsOpening': True, 'water': True})):
        r = route(m_)
        if r:
            pts, length, used = r
            res.update(extra)
            res['ok'] = not extra.get('needsOpening')
            res['path'] = [[round(float(v), 1) for v in p_] for p_ in pts]
            res['length_m'] = round(length / 100.0, 1)
            if used:
                res['uses'] = used
            if extra.get('needsOpening'):
                res['reason'] = 'only after a gate on the way is opened (dirt wall, electric gate, crystal ...)' + (' - and through water: only Blue / Ice Pikmin are safe' if extra.get('water') else '')
            return res
    inside = lambda i, j: 0 <= i < n and 0 <= j < n
    if not (inside(ai, aj) and ok[ai, aj]) or not (inside(bi, bj) and ok[bi, bj]):
        res.update(ok=False, reason=('the start' if not (inside(ai, aj) and ok[ai, aj]) else 'the end') + ' is not on walkable ground (too steep, a hole or off the map)')
    else:
        res.update(ok=False, reason='no way on foot: the two spots are on separate pieces of ground (a cliff, bed or wall between them, and no bridge or waypoint)')
    return res


def _assembly(m, q, b):
    from . import assembly
    return assembly.of(q.get('cls', '')) or {}


def _kinds(m, q, b):
    from . import navtiles as NT
    return [{'id': k, 'area': v[0], 'label': v[1]} for k, v in NT.KINDS.items() if k != 'jump']


def _map_names(m, q, b):
    """friendly names of every game map (MapName text table): {map id: name}"""
    from . import gameindex, texts
    T = {}
    try:
        for e in texts.entries('MapName', '', 500):
            T[e['key']] = e['text']
    except Exception:
        pass
    out = {}
    for mp in gameindex.list_maps():
        base = mp['id'].split('/')[-1]
        nm = None
        if mp['kind'] == 'area':
            nm = T.get(base + '_00')
        elif mp['kind'] == 'cave':
            cave = base.split('_')[0]
            fl = base.split('_')[1] if '_' in base else 'F00'
            cn = T.get(cave) or T.get(cave + '_F00_P')
            if cave == 'Cave035' and T.get('CaveESP000_Title'):         # the post-game Trial of the Sage Leaf: its names are kept as CaveESP000 (2026-10-30)
                ttl = re.sub(r'\[[^\]]*\]', '', T['CaveESP000_Title']); st = T.get('CaveESP000_' + fl)
                nm = '%s - %s' % (ttl, st) if st else '%s - floor %d' % (ttl, int(fl[1:]) + 1)
            elif cn:
                nm = '%s - floor %d' % (cn, int(fl[1:]) + 1) if fl[1:].isdigit() else cn
        elif mp['kind'] == 'ddb':
            nm = T.get(base) or T.get(base + '_P')
        elif mp['kind'] == 'special':
            nm = {'Ending_Area500': 'Ending (Rescue Command Post)', 'Zukan': 'Piklopedia room', 'CharaEdit001': 'Character creator room'}.get(base)
        out[mp['id']] = nm or base
    return out


def _open_folder(d):
    """show a folder in Finder / Explorer"""
    import subprocess, sys, os
    d = Path(d)
    if not d.exists():
        raise ValueError('not there: %s' % d)
    subprocess.Popen(['open', str(d)] if sys.platform == 'darwin' else ['explorer', str(d)] if os.name == 'nt' else ['xdg-open', str(d)])
    return {'opened': str(d)}


def _health(m, q, b):
    """first-run check: what the editor needs and what is missing"""
    from . import library as L
    items = [
        ('Decoded game data (assets_json)', config.ASSETS_JSON.exists(), str(config.ASSETS_JSON), True),
        ('Game files v1.1.1 (legacy tree)', config.LEGACY.exists(), str(config.LEGACY), True),
        ('Game containers (global.utoc, for mod import)', (config.GAME_PAKS / 'global.utoc').exists(), str(config.GAME_PAKS), False),
        ('retoc (packing)', config.RETOC.exists(), str(config.RETOC), True),
        ('.NET runtime (asset tools)', config.DOTNET.exists(), str(config.DOTNET), True),
        ('Unreal Engine 4.26 (optional: only for your own terrain, textures, new models)', config.has_ue(), str(config.UE_ROOT), False),
        ('Unreal project of the editor (made by the first build that needs Unreal)', config.UE_PROJECT.exists() or config.has_ue(), str(config.UE_PROJECT.parent), False),
        ('repak (game text, treasures, enemy tables)', config.REPAK.exists(), str(config.REPAK), True),
        ('Code extras module (Build tab extras)', (config.EXTRAS_DIR / 'extras.json').exists(), str(config.EXTRAS_DIR), False),
        ('Your ExeFS (optional: code extras on a real Switch)', __import__('backend.extras', fromlist=['x']).game_npdm() is not None,
         str(__import__('backend.extras', fromlist=['x']).game_npdm() or config.GAME_EXEFS or 'not found'), False),
        ('Class field list (optional: shows and adds fields that are not in an asset yet, Game ▸ data)', config.SDK.exists(), str(config.SDK), False),
        ('Blender (optional: only for an enemy with its own 3D model)', config.has_blender(), str(config.BLENDER or 'not found'), False),
        ('Where mods are installed (%s)' % __import__('backend.install', fromlist=['x']).name(), __import__('backend.install', fromlist=['x']).target()['ok'],
         __import__('backend.install', fromlist=['x']).target()['dir'] or 'not set', False),
    ]
    st = L.icon_status()
    return {'items': [{'name': n, 'ok': ok, 'path': p, 'required': r} for n, ok, p, r in items], 'icons': st,
            'ready': all(ok for _, ok, _, r in items if r)}


def _prepare_icons(m, q, b):
    from . import library as L
    return L.prepare_icons_async()


def _teki_row(m, q, b):
    """the enemy type's stat row (DT_TekiParameter) for the inspector: {row, fields:{name: value}}"""
    import re
    cls = q['cls']
    short = cls.split('.')[-1].replace('_C', '')
    d = json.load(open(config.ASSETS_JSON / 'Carrot4/Content/Carrot4/Core/GActor/DT_TekiParameter.uasset.json'))
    rows = d['exports'][0]['rows']
    from . import library as L
    for k in L._keys(short):
        if k in rows:
            return {'row': k, 'fields': {f: v for f, v in rows[k].items() if isinstance(v, (int, float, bool))}}
    return {'row': None, 'fields': {}}


def _quests(m, q, b):
    from . import questdata as Q
    return Q.quest_list()


def _quest(m, q, b):
    from . import questdata as Q
    return Q.detail(q['id'])


def _quest_vocab(m, q, b):
    from . import questdata as Q
    return Q.vocab()


def _enemies(m, q, b):
    from . import enemydata as E
    return E.enemy_list()


def _enemy(m, q, b):
    from . import enemydata as E
    return E.detail(q['cls'], q.get('base') or None, q.get('clone') or None)


def _drops(m, q, b):
    from . import params as PA
    return {'drops': PA.drops_of(m['name'], b['entity']), 'choices': PA.drop_choices()}


def _look(m, q, b):
    from . import levelparts as LP
    return LP.look_settings(m['id'])


# favourites (user 2026-12-05 "The stars are global and are part of the editor ... the same no matter what hack you have opened"): one file in the
# editor's own folder (config.DATA), for every hack and map; P4_FAVS moves it (the tests)
def _fav_file():
    import os
    from . import config
    return Path(os.environ['P4_FAVS']) if os.environ.get('P4_FAVS') else config.DATA / 'favourites.json'


def _favs_get(m, q, b):
    f = _fav_file()
    try:
        d = json.loads(f.read_text())
    except Exception:
        d = {}
    return {'ids': list(d.get('ids') or []), 'names': dict(d.get('names') or {}), 'exists': f.exists()}


def _favs_put(m, q, b):
    f = _fav_file()
    d = {'ids': [str(x) for x in (b.get('ids') or [])], 'names': {str(k): str(v) for k, v in (b.get('names') or {}).items()}}
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix('.tmp'); tmp.write_text(json.dumps(d, indent=1)); tmp.replace(f)
    return {'ok': True, 'n': len(d['ids'])}


def _part(m, q, b):
    from . import levelparts as LP
    return LP.part_info(q['map'], q['level'], q['actor'])


def _dlg_speakers(m, q, b):
    from . import texts
    names = {e['key']: e['text'] for e in texts.entries('NpcName', '', 500)}
    tabs = texts.tables()
    groups = [('Rescue Corps', [t for t in tabs if re.fullmatch(r'SV\d{3}', t)]), ('Leaflings', [t for t in tabs if re.fullmatch(r'LF\d{3}', t)]),
              ('Story & characters', [t for t in ('Story', 'StoryOutline', 'Olimar', 'Louie', 'Hero', 'Opening', 'Ending', 'Telop', 'OrimarMemo', 'OrimarMemoCave') if t in tabs]),
              ('Missions', [t for t in ('MainMission', 'SideMission', 'HeroMission', 'MissionUI', 'RescueInfo') if t in tabs]),
              ('Quest talk by area', [t for t in tabs if t.startswith('QuestArea') or t in ('QuestCave', 'QuestCommon')]),
              ('Guides & tips', [t for t in ('Tutorial', 'Tips', 'Announce', 'HowToPlay', 'ActionGuide', 'ControlGuide', 'Dialog', 'InGame', 'Night', 'Challenge', 'DDB', 'DDBMessage') if t in tabs])]
    out = []
    for g, ts in groups:
        for t in ts:
            out.append({'group': g, 'table': t, 'label': names.get(t, t)})
    return out


def _dlg_search(m, q, b):
    """every dialogue line (all text tables) whose text or key holds the words, with the table's speaker label"""
    from . import texts
    words = (q.get('q') or '').strip()
    if len(words) < 2:
        return []
    labels = {x['table']: x['label'] for x in _dlg_speakers(m, q, b)}
    out = []
    for t in texts.tables():
        for e in texts.entries(t, words, 60):
            out.append({'table': t, 'label': labels.get(t, t), 'key': e['key'], 'text': e['text']})
            if len(out) >= 400:
                return out
    return out


def _dlg_lines(m, q, b):
    from . import texts
    return texts.entries(q['table'], q.get('q', ''), 5000)


def _npc_ids():
    """the characters an NPC can be (DT_NpcInfo rows) with their English names; the hub's own ids (npc5xx) are not in the table"""
    from . import datatables as DT, texts
    names = {e['key']: e['text'] for e in texts.entries('NpcName', '', 2000)}
    kinds = (('SVSleep', 'sleeping castaway'), ('SV', 'Rescue Corps'), ('LFSleep', 'sleeping leafling'), ('LF', 'leafling'))
    out = []
    for k in DT._rows('Carrot4/Core/GActor/DT_NpcInfo'):
        if k == 'TEST':
            continue
        kind = next((n for p, n in kinds if k.startswith(p)), 'story')
        out.append({'id': k, 'name': names.get(k) or names.get(k.replace('Sleep', '')) or k, 'kind': kind})
    return out


def _hk():
    from . import hacks
    return hacks


def register(app):
    r = app.router
    r.add_get('/api/project/{name}/tilts', _j(lambda m, q, b: __import__('backend.placements', fromlist=['x']).source_tilts(m['name'], __import__('backend.project', fromlist=['x']).load_json(m['name']))))
    r.add_get('/api/mod-items', _j(lambda m, q, b: __import__('backend.modenemies', fromlist=['x']).scan_all(refresh=q.get('refresh') == '1')))
    r.add_get('/api/mod-enemy/blueprint', _j(lambda m, q, b: __import__('backend.modenemies', fromlist=['x']).blueprint(q['cls'])))
    r.add_get('/api/mod-enemy/stats', _j(lambda m, q, b: __import__('backend.modenemies', fromlist=['x']).stats(q['cls'])))
    r.add_get('/api/class-tweak', _j(lambda m, q, b: __import__('backend.classtweaks', fromlist=['x']).info(q['cls'], q['key'])))
    # hacks: one mod made of many maps (user 2026-10-19)
    r.add_get('/api/hacks', _j(lambda m, q, b: _hk().list_hacks()))
    r.add_get('/api/hack/{name}', _j(lambda m, q, b: _hk().info(m['name'])))
    r.add_post('/api/hack/new', _j(lambda m, q, b: _hk().create(b['name'].strip(), b.get('maps') or [])))
    r.add_post('/api/hack/{name}/add', _j(lambda m, q, b: _hk().add_map(m['name'], b['project'])))
    r.add_post('/api/hack/{name}/remove', _j(lambda m, q, b: _hk().remove_map(m['name'], b['project'])))
    r.add_post('/api/hack/{name}/rename', _j(lambda m, q, b: _hk().rename(m['name'], b['to'].strip())))
    r.add_get('/api/hack/{name}/where', _j(lambda m, q, b: _hk().where(m['name'])))           # 2026-12-08 where every map goes
    r.add_post('/api/hack/{name}/target', _j(lambda m, q, b: _hk().set_target(m['name'], b['project'], b['to'], b.get('map'))))
    r.add_get('/api/hack/{name}/caves', _j(lambda m, q, b: _hk().caves(m['name'])))           # 2026-12-05 caves made of sublevels
    r.add_post('/api/hack/{name}/cave', _j(lambda m, q, b: _hk().set_cave(m['name'], b.get('id'), b.get('floors') or [], b.get('name'))))
    r.add_post('/api/map-copy', _j(lambda m, q, b: _hk().copy_map(b.get('from'), b.get('to'), bool(b.get('newLevel')))))          # 2026-12-05 copy one of your maps
    r.add_post('/api/hack/{name}/rename-map', _j(lambda m, q, b: _hk().rename_map(m['name'], b['from'], b.get('to') or b['from'], b.get('menuName'))))     # 2026-12-05
    r.add_post('/api/hack/{name}/settings', _j(lambda m, q, b: _hk().save(dict(_hk().load(m['name']), **{k: b[k] for k in ('modName', 'version', 'resetGen', 'extras', 'extrasSlot', 'travel', 'redirects') if k in b}))))
    r.add_get('/api/hack-extras', _j(lambda m, q, b: __import__('backend.extras', fromlist=['x']).catalog()))          # the extras the Build tab offers
    r.add_get('/api/hack/{name}/extras-check', _j(lambda m, q, b: _extras_check(m['name'])))
    r.add_delete('/api/hack/{name}', _j(lambda m, q, b: _hk().delete(m['name'])))
    r.add_post('/api/hack/{name}/show-folder', _j(lambda m, q, b: _hk().show_folder(m['name'])))
    r.add_post('/api/hack-attach', _j(lambda m, q, b: _hk().attach(b['project'], b.get('current'))))
    r.add_get('/api/dialogue/speakers', _j(_dlg_speakers))
    r.add_get('/api/objlinks/classes', _j(lambda m, q, b: {k: len(v['links']) for k, v in __import__('backend.objlinks', fromlist=['x']).templates().items()}))
    r.add_post('/api/project/{name}/logiccheck', _j(lambda m, q, b: __import__('backend.logiccheck', fromlist=['x']).check(m['name'], b.get('proj') or __import__('backend.project', fromlist=['x']).load_json(m['name']))))
    r.add_get('/api/rules', _j(lambda m, q, b: __import__('backend.rulesdata', fromlist=['x']).groups()))
    r.add_get('/api/rules/table', _j(lambda m, q, b: __import__('backend.rulesdata', fromlist=['x']).table(q['t'])))
    r.add_get('/api/apex-form', _j(lambda m, q, b: __import__('backend.apexedit', fromlist=['x']).form(q['id'])))
    r.add_post('/api/apex-form', _j(lambda m, q, b: __import__('backend.apexedit', fromlist=['x']).save(b['id'], b.get('edits'), b.get('texts'))))
    r.add_post('/api/project/{name}/connections', _j(lambda m, q, b: __import__('backend.connections', fromlist=['x']).connections(m['name'], b.get('proj') or __import__('backend.project', fromlist=['x']).load_json(m['name']))))
    r.add_get('/api/portals', _j(lambda m, q, b: __import__('backend.portals', fromlist=['x']).portals_of(q['level'], q.get('project'))))
    r.add_get('/api/npc-ids', _j(lambda m, q, b: _npc_ids()))
    r.add_get('/api/cavetiles/themes', _j(lambda m, q, b: __import__('backend.cavetiles', fromlist=['x']).themes()))
    r.add_get('/api/cavetiles/spots', _j(lambda m, q, b: __import__('backend.cavetiles', fromlist=['x']).spots(q['pkg'])))
    r.add_get('/api/cavetiles/density', _j(lambda m, q, b: __import__('backend.cavetiles', fromlist=['x']).density()))
    r.add_get('/api/cavetiles/slots', _j(lambda m, q, b: __import__('backend.cavetiles', fromlist=['x']).room_slots()['slots']))
    r.add_get('/api/cavetiles/levelthemes', _j(lambda m, q, b: __import__('backend.cavetiles', fromlist=['x']).level_themes()))
    r.add_get('/api/cavetiles/colossal', _j(lambda m, q, b: __import__('backend.cavetiles', fromlist=['x']).colossal_pool(q.get('slot') or 'Madori/Cave/Cave001/Cave001_F00')))
    r.add_get('/api/cavetiles/kit', _j(lambda m, q, b: __import__('backend.cavetiles', fromlist=['x']).kit(q.get('theme') or 'Soil')))
    r.add_get('/api/messages/vocab', _j(lambda m, q, b: __import__('backend.messages', fromlist=['x']).vocab()))
    r.add_post('/api/messages/preview', _j(lambda m, q, b: {'text': __import__('backend.messages', fromlist=['x']).line_text(b), 'pages': [p for t in (b.get('pages') or ['']) for p in __import__('backend.messages', fromlist=['x']).wrap(t)]}))
    r.add_get('/api/levelrules', _j(lambda m, q, b: __import__('backend.levelrules', fromlist=['x']).info(q.get('slot') or '', q.get('project'))))
    r.add_post('/api/levelrules', _j(lambda m, q, b: __import__('backend.levelrules', fromlist=['x']).info(b.get('slot') or '', b.get('project'), b.get('entities'))))   # with the editor's current objects (spawn points)
    r.add_post('/api/project/{name}/spawnpoints', _j(lambda m, q, b: __import__('backend.levelrules', fromlist=['x']).spawn_points(m['name'], b.get('entities') or [])))
    r.add_get('/api/project/{name}/spawnpoints', _j(lambda m, q, b: __import__('backend.levelrules', fromlist=['x']).spawn_points(m['name'])))
    r.add_get('/api/levelrules/slots', _j(lambda m, q, b: __import__('backend.levelrules', fromlist=['x']).slots_of(q.get('kind') or 'challenge')))
    r.add_get('/api/events', _j(lambda m, q, b: __import__('backend.events', fromlist=['x']).index()))
    r.add_get('/api/map-modes', _j(lambda m, q, b: __import__('backend.modimport', fromlist=['x']).modes_of(q['map'])))
    r.add_get('/api/night', _j(lambda m, q, b: __import__('backend.nightdata', fromlist=['x']).overview()))
    r.add_get('/api/caves', _j(lambda m, q, b: __import__('backend.cavedata', fromlist=['x']).caves()))
    r.add_get('/api/cave', _j(lambda m, q, b: __import__('backend.cavedata', fromlist=['x']).detail(q['id'])))
    r.add_post('/api/new-data-project', _j(lambda m, q, b: __import__('backend.modimport', fromlist=['x']).new_data_project(b['name'])))
    r.add_get('/api/dialogue/lines', _j(_dlg_lines))
    r.add_get('/api/dialogue/search', _j(_dlg_search))
    r.add_get('/api/map/{id:.+}/look', _j(_look))
    r.add_get('/api/level-part', _j(_part))
    r.add_get('/api/favourites', _j(_favs_get))
    r.add_post('/api/favourites', _j(_favs_put))
    r.add_post('/api/project/{name}/drops', _j(_drops))
    r.add_get('/api/project/{name}/treasure-holders', _j(_treasure_holders))
    r.add_get('/api/redirect-scenes', _j(_redirect_scenes))      # 2026-12-08 Dandori Challenge / arena redirects      # 2026-12-08 enemies / objects that drop a treasure
    r.add_post('/api/project/{name}/conds', _j(lambda m, q, b: __import__('backend.placements', fromlist=['x']).conds_of(m['name'], b['entity'])))
    r.add_post('/api/project/{name}/path', _j(lambda m, q, b: __import__('backend.params', fromlist=['x']).path_of(m['name'], b['entity'])))
    r.add_get('/api/enemies', _j(_enemies))
    r.add_get('/api/enemy', _j(_enemy))
    r.add_get('/api/quests', _j(_quests))
    r.add_get('/api/quest', _j(_quest))
    r.add_get('/api/quest-vocab', _j(_quest_vocab))
    r.add_get('/api/library', _j(_library))
    r.add_get('/api/icon/{key}.png', icon_get)
    r.add_get('/api/model-tex/{name}.png', model_tex_get)
    r.add_get('/api/material-tex', material_tex_get)
    r.add_get('/api/prop-collision', prop_collision_get)
    r.add_get('/api/scenery', scenery_get)
    r.add_get('/api/class-lift', class_lift_get)
    r.add_get('/api/slot-base', slot_base_get)
    r.add_get('/api/scenery/sets', scenery_sets_get)
    r.add_post('/api/scenery/solid', scenery_solid_post)
    r.add_get('/api/assets', assets_get)
    r.add_get('/api/prop-pose', prop_pose_get)
    r.add_post('/api/terrain-uv', terrain_uv_post)
    r.add_get('/api/map-pic/{level}.jpg', map_pic_get)
    r.add_get('/api/describe', _j(lambda m, q, b: __import__('backend.library', fromlist=['x']).describe(q.get('cls', ''))))
    r.add_get('/api/radar-info', _j(lambda m, q, b: __import__('backend.mappics', fromlist=['x']).radar_info(q.get('level', ''))))
    r.add_post('/api/model-info', model_info_post)
    r.add_put('/api/icon/{key}', icon_put)
    r.add_post('/api/icons/prepare', _j(_prepare_icons))
    r.add_post('/api/project/{name}/params', _j(_params))
    r.add_post('/api/project/{name}/param-code', _j(_param_code))
    r.add_post('/api/open-game-map', _j(_open_map))
    r.add_post('/api/mod/scan', _j(_mod_scan))
    r.add_post('/api/mod/import', _j(_mod_import))
    r.add_post('/api/mod/import-job', _j(_mod_import_job))           # the same as a background job with progress (the import window's bar)
    r.add_get('/api/mods/installed', _j(lambda m, q, b: __import__('backend.modimport', fromlist=['x']).installed_mods()))
    r.add_get('/api/map/{id:.+}/links', _j(_links))
    r.add_get('/api/map/{id:.+}/floor', _j(_floor))
    r.add_post('/api/project/{name}/walk', _j(_walk))
    r.add_get('/api/assembly', _j(_assembly))
    r.add_get('/api/navkinds', _j(_kinds))
    r.add_get('/api/map-names', _j(_map_names))
    r.add_get('/api/health', _j(_health))
    async def camera_guard_mesh(req):                    # S95: the camera shell over your ground, for the editor's Hidden walls view
        import struct as _st, asyncio as _aio
        from . import geometry as G, project as P
        name = req.match_info['name']

        def run():
            pj = P.load_json(name)
            if pj.get('baseMap') or not (pj.get('settings') or {}).get('cameraGuard', False):
                return b''
            h, holes, _ = G.load_arrays(name, pj)
            t = pj['terrain']
            m = G.camera_guard_mesh(h, holes, t['cell'], tuple(t['origin']))
            if m is None:
                return b''
            return _st.pack('<II', len(m.verts), len(m.faces)) + m.verts.astype('<f4').tobytes() + m.faces.astype('<u4').tobytes()
        data = await _aio.get_running_loop().run_in_executor(None, run)
        return web.Response(body=data, content_type='application/octet-stream')
    r.add_get('/api/project/{name}/camera-guard.mesh', camera_guard_mesh)
    r.add_post('/api/project/{name}/campguard', _j(lambda m, q, b: __import__('backend.campguard', fromlist=['x']).info(m['name'], b.get('proj') or __import__('backend.project', fromlist=['x']).load_json(m['name']), b['entity'])))     # 2026-12-03 landing spots
    r.add_get('/api/numgate/countables', _j(lambda m, q, b: __import__('backend.numgate', fromlist=['x']).countables()))      # S94: numbered gates
    r.add_post('/api/project/{name}/numgate', _j(lambda m, q, b: __import__('backend.numgate', fromlist=['x']).info(m['name'], b.get('proj') or __import__('backend.project', fromlist=['x']).load_json(m['name']), b['entity'])))
    r.add_post('/api/project/{name}/wall-plan', _j(lambda m, q, b: __import__('backend.climbwall', fromlist=['x']).plan(m['name'], b['a'], b['b'])))      # S88: draw a climbing wall
    r.add_post('/api/project/{name}/zipline-plan', _j(lambda m, q, b: __import__('backend.zipline', fromlist=['x']).plan(m['name'], b['a'], b['b'])))      # S87: draw a zipline
    r.add_post('/api/project/{name}/zipline-check', _j(lambda m, q, b: __import__('backend.zipline', fromlist=['x']).check(m['name'], b['path'])))
    r.add_post('/api/project/{name}/bridge-plan', _j(lambda m, q, b: __import__('backend.navroute', fromlist=['x']).bridge_plan_project(m['name'], b['a'], b['b'])))      # S89: own maps too
    r.add_post('/api/project/{name}/dig-look', _j(lambda m, q, b: __import__('backend.placefx', fromlist=['x']).dig_texture(m['name'], b.get('entity'))))
    from . import setupdata as SU                      # first-start setup: the user's own game dump -> unpacked game data (ROADMAP_V3 P2)
    r.add_get('/api/setup/status', _j(lambda m, q, b: SU.status()))
    r.add_post('/api/setup/check', _j(lambda m, q, b: {'game': SU.check_game(b.get('game')) if 'game' in b else None, 'work': SU.check_work(b.get('work')) if 'work' in b else None}))
    r.add_post('/api/setup/paths', _j(lambda m, q, b: SU.save_paths(b.get('game'), b.get('work'), b.get('force'))))
    r.add_post('/api/setup/exefs', _j(lambda m, q, b: SU.save_exefs(b.get('exefs'))))
    r.add_post('/api/setup/ue', _j(lambda m, q, b: SU.save_ue(b.get('ue'))))
    r.add_post('/api/setup/install', _j(lambda m, q, b: SU.save_install(b.get('kind'), b.get('dir'), b.get('name'))))
    r.add_get('/api/shader-store', _j(lambda m, q, b: __import__('backend.shaderstore', fromlist=['x']).listing()))         # saved shaders of imported mods
    r.add_post('/api/shader-store/{mod}/remove', _j(lambda m, q, b: __import__('backend.shaderstore', fromlist=['x']).remove(m['mod'])))
    r.add_post('/api/shader-store/{mod}/open', _j(lambda m, q, b: _open_folder(__import__('backend.shaderstore', fromlist=['x']).ROOT / __import__('backend.shaderstore', fromlist=['x'])._safe(m['mod']))))
    # update notice + Report a problem (user 2026-12-08)
    r.add_get('/api/update-check', _jp(lambda m, q, b: __import__('backend.support', fromlist=['x']).latest(force=q.get('force') == '1')))
    r.add_post('/api/report', _jp(lambda m, q, b: __import__('backend.support', fromlist=['x']).report(b.get('note') or '', b.get('project'), b.get('hack'))))
    r.add_post('/api/report/show', _jp(lambda m, q, b: _open_folder(Path(b.get('folder') or ''))))
    r.add_post('/api/setup/apex', _j(lambda m, q, b: SU.save_apex(b.get('apex'))))      # the Apex creatures mod (optional)
    r.add_get('/api/flukeweed-items', _j(lambda m, q, b: [{'i': i, 'name': x.get('name'), 'weight': x.get('weight'), 'kind': x.get('kind') or ''} for i, x in enumerate(
        json.load(open(__import__('backend.library', fromlist=['x']).APEX / 'enemies/flukeweed.enemy.json'))['pull']['items'])]))      # what an Apex Flukeweed can hold (apexfw/flukeitems.py)
    r.add_post('/api/setup/pick', _j(lambda m, q, b: {'path': SU.pick_folder(b.get('prompt') or 'Choose a folder')}))
    r.add_post('/api/setup/unpack', _j(lambda m, q, b: SU.start_unpack()))
    r.add_post('/api/setup/restart', _j(lambda m, q, b: SU.restart_soon()))
    # bring the files of an older OnionWorks along (user 2026-12-10, update option A)
    r.add_post('/api/setup/old-check', _j(lambda m, q, b: __import__('backend.oldcopy', fromlist=['x']).check(b.get('folder') or '')))
    r.add_post('/api/setup/old-start', _j(lambda m, q, b: __import__('backend.oldcopy', fromlist=['x']).start(b.get('folder') or '')))
    r.add_get('/api/setup/old-job', _j(lambda m, q, b: __import__('backend.oldcopy', fromlist=['x']).job()))
    r.add_get('/api/teki-row', _j(_teki_row))
