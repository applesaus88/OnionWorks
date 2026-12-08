"""Local HTTP server of the Pikmin 4 map editor: serves the UI and the API. Binds to 127.0.0.1 only.
usage: python3 -m backend.server [--port 8765]"""
import argparse, asyncio, io, json, os, struct, sys, threading, time, traceback, uuid
from pathlib import Path
import numpy as np
from aiohttp import web

from . import config, gameindex, project as P, terrain as T, analysis as A, meshio as M

JOBS = {}


def jres(obj, status=200):
    return web.json_response(obj, status=status)


def err(msg, status=400):
    return web.json_response({'error': str(msg)}, status=status)


@web.middleware
async def errors(request, handler):
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except (FileNotFoundError, KeyError) as e:
        return err('not found: %s' % e, 404)
    except (ValueError, FileExistsError) as e:
        return err(e, 400)
    except Exception as e:
        traceback.print_exc()
        return err('%s: %s' % (type(e).__name__, e), 500)


async def info(request):
    from . import cookbridge
    return jres({
        'app': 'OnionWorks', 'version': os.environ.get('P4_APP_VERSION') or '', 'game': config.GAME_VERSION, 'titleId': config.TITLE_ID,
        'assets_json': config.ASSETS_JSON.exists(), 'legacy111': config.LEGACY.exists(),
        'ue': config.UE_ROOT.exists(), 'ue_project': config.UE_PROJECT.exists(), 'retoc': config.RETOC.exists(),
        'ryujinx_mods': config.RYUJINX_MODS.exists(), 'agents': config.AGENTS, 'budget': config.SWITCH_BUDGET,
        'cook': cookbridge.status(), 'install': __import__('backend.install', fromlist=['x']).target(),
    })


async def maps(request):
    return jres(gameindex.list_maps())


async def map_placements(request):
    return jres(gameindex.load_placements(request.match_info['id']))


async def catalog(request):
    return jres(gameindex.build_catalog())


# ---------------------------------------------------------------- projects
async def projects(request):
    return jres(P.list_projects())


async def project_new(request):
    b = await request.json()
    p = P.create(b['name'], int(b.get('n', 513)), float(b.get('cell', 100.0)), b.get('slot'), b.get('base', 'flat'),
                 int(b.get('seed', 1)), float(b.get('amplitude', 600.0)))
    return jres(p)


async def project_new_level(request):
    """turn a cave-floor project into a level in its own slot (or back): {on: bool, id?: 'Cave9NN'} (user 2026-11-30)"""
    from . import newcave, newarea
    name = request.match_info['name']
    b = await request.json()
    proj = P.load_json(name)
    if b.get('on', True) and 'Main/Area/' in ((proj.get('slot') or {}).get('map') or ''):     # a new OVERWORLD level (2026-12-06): Area100 - Area999
        want = b.get('id') or ((proj.get('build') or {}).get('newAreaId') if proj.get('newEntry') else None)
        try:
            if want:
                newarea.check_id(want)
                if want in newarea.taken_ids(skip=name):
                    return jres({'error': '%s is used by another of your levels' % want})
        except ValueError as ex:
            return jres({'error': str(ex)})
        proj['newEntry'] = True
        proj.setdefault('build', {})['newAreaId'] = want or newarea.free_id(skip=name)
        P.save_json(name, proj)
        return jres({'ok': True, 'newEntry': True, 'id': proj['build']['newAreaId'], 'level': proj['build']['newAreaId']})
    if b.get('on', True):
        if 'Madori/Cave' not in ((proj.get('slot') or {}).get('map') or ''):
            return jres({'error': 'a new level starts from a cave floor or an overworld area'})
        want = b.get('id') or ((proj.get('build') or {}).get('newCaveId') if proj.get('newEntry') else None)
        if want:
            try:
                newcave.check_id(want)
            except ValueError as ex:
                return jres({'error': str(ex)})
        if want and want in newcave.taken_ids(skip=name):
            return jres({'error': '%s is used by another of your levels' % want})
        nid = want or newcave.free_id(skip=name)
        proj['newEntry'] = True
        proj.setdefault('build', {})['newCaveId'] = nid
    else:
        proj['newEntry'] = False
    P.save_json(name, proj)
    return jres({'ok': True, 'newEntry': proj['newEntry'], 'id': (proj.get('build') or {}).get('newCaveId'),
                 'level': newcave.level_name(proj) if proj['newEntry'] else None})


async def new_level_check(request):
    """may this map use this level number? never one of the game's (user 2026-12-05 "make sure it can never make one in the range of the normal
    game"), never one of another map in a mod"""
    from . import newcave, newarea
    n, skip = request.query.get('id', '').strip(), request.query.get('skip') or None
    M = newarea if n.startswith('Area') else newcave
    try:
        M.check_id(n)
    except ValueError as ex:
        return jres({'ok': False, 'error': str(ex)})
    if n in M.taken_ids(skip=skip):
        return jres({'ok': False, 'error': '%s is used by another of your levels: pick another number' % n})
    return jres({'ok': True})


async def new_level_free(request):
    from . import newcave, newarea
    return jres({'id': (newarea if request.query.get('kind') == 'area' else newcave).free_id(skip=request.query.get('skip'))})


async def project_get(request):
    return jres(P.load_json(request.match_info['name']))


async def project_put(request):
    name = request.match_info['name']
    proj = await request.json()
    P.save_json(name, proj, snapshot=request.query.get('snapshot') == '1')
    return jres({'ok': True, 'saved': time.time()})


async def project_delete(request):
    P.delete(request.match_info['name'])
    return jres({'ok': True})


async def file_get(request):
    data = P.read_file(request.match_info['name'], request.match_info['path'])
    return web.Response(body=data, content_type='application/octet-stream')


async def file_put(request):
    P.write_file(request.match_info['name'], request.match_info['path'], await request.read())
    return jres({'ok': True})


async def snapshots(request):
    return jres(P.list_snapshots(request.match_info['name']))


async def snapshot_make(request):
    return jres({'snapshot': P.make_snapshot(request.match_info['name'], request.query.get('label', ''))})


async def snapshot_restore(request):
    P.restore_snapshot(request.match_info['name'], request.match_info['snap'])
    return jres({'ok': True})


# ---------------------------------------------------------------- tools (heavy terrain work on the backend)
def bin_resp(arr: np.ndarray, extra=None):
    hdr = json.dumps(extra or {}).encode()
    body = struct.pack('<I', len(hdr)) + hdr + arr.tobytes()
    return web.Response(body=body, content_type='application/octet-stream')


def _import_scene(name, mesh, fn, min_tris=8, max_parts=200):
    """Whole-scene import: disjoint pieces of one mesh file become separate mesh assets (origin = bottom centre of each piece) placed where they were."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    nv = len(mesh.verts); f = mesh.faces
    a = np.concatenate([f[:, 0], f[:, 1]]); b = np.concatenate([f[:, 1], f[:, 2]])
    g = coo_matrix((np.ones(len(a)), (a, b)), shape=(nv, nv))
    ncomp, lab = connected_components(g, directed=False)
    flab = lab[f[:, 0]]
    order = np.argsort(-np.bincount(flab, minlength=ncomp))[:max_parts]
    parts = []
    for ci in order:
        fi = np.nonzero(flab == ci)[0]
        if len(fi) < min_tris:
            continue
        used, inv = np.unique(f[fi].ravel(), return_inverse=True)
        m = M.Mesh(mesh.verts[used].copy(), inv.reshape(-1, 3), None, mesh.uvs[used].copy() if mesh.uvs is not None else None, name=fn)
        lo, hi = m.bounds()
        origin = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]], np.float32)
        m.verts = (m.verts - origin).astype(np.float32)
        m.compute_normals()
        mid = P.new_id()
        P.write_file(name, 'assets/%s.mesh' % mid, struct.pack('<II', len(m.verts), len(m.faces)) + m.verts.astype('<f4').tobytes() + m.normals.astype('<f4').tobytes() +
                     (m.uvs if m.uvs is not None else np.zeros((len(m.verts), 2), np.float32)).astype('<f4').tobytes() + m.faces.astype('<u4').tobytes())
        lo2, hi2 = m.bounds()
        parts.append({'id': mid, 'name': '%s_%d' % (fn.rsplit('.', 1)[0], len(parts) + 1), 'verts': len(m.verts), 'tris': len(m.faces), 'pos': origin.tolist(),
                      'bounds': [lo2.tolist(), hi2.tolist()], 'index16': M.index_ok(m)})
    return {'scene': True, 'parts': parts, 'skipped': int(ncomp - len(parts))}


async def mesh_split(request):
    """S101: split an own model into its separate pieces (backend/meshsplit.py); body {entity}"""
    from . import meshsplit
    q = await request.json()
    return web.json_response(meshsplit.split(request.match_info['name'], q['entity']))


async def mesh_join(request):
    """S104: join several own models into one (backend/meshsplit.join); body {entities, name?}"""
    from . import meshsplit
    q = await request.json()
    return web.json_response(meshsplit.join(request.match_info['name'], q['entities'], q.get('name')))


async def pieces_list(request):
    """S115 saved pieces of ground (backend/pieces.py)"""
    from . import pieces
    return web.json_response(pieces.list_pieces())


async def piece_get(request):
    from . import pieces
    try:
        return web.json_response(pieces.load(request.match_info['piece']))
    except (FileNotFoundError, ValueError) as ex:
        return web.json_response({'error': str(ex)}, status=404)


async def piece_save(request):
    from . import pieces
    try:
        return web.json_response(pieces.save(request.match_info['piece'], await request.json()))
    except ValueError as ex:
        return web.json_response({'error': str(ex)}, status=400)


async def piece_delete(request):
    from . import pieces
    return web.json_response(pieces.delete(request.match_info['piece']))


async def wall_box(request):
    """the invisible block (user 2026-10-29: "an extra object that also moves in the editor ... bright purple but hidden in the real game"): a 1 m box model
    of the project (origin: its bottom middle, so Size scales it from the floor), placed as an own model with 'hidden' - the build makes it collision only
    (geometry.py: no visual mesh), the editor draws hidden models purple. Returns its model entry for proj.meshes."""
    name = request.match_info['name']
    mid = 'p4_invisible_block'
    s = 50.0
    faces = [((0, 0, 1), [(-s, -s, 2 * s), (s, -s, 2 * s), (s, s, 2 * s), (-s, s, 2 * s)]), ((0, 0, -1), [(-s, -s, 0), (-s, s, 0), (s, s, 0), (s, -s, 0)]),
             ((1, 0, 0), [(s, -s, 0), (s, s, 0), (s, s, 2 * s), (s, -s, 2 * s)]), ((-1, 0, 0), [(-s, -s, 0), (-s, -s, 2 * s), (-s, s, 2 * s), (-s, s, 0)]),
             ((0, 1, 0), [(-s, s, 0), (-s, s, 2 * s), (s, s, 2 * s), (s, s, 0)]), ((0, -1, 0), [(-s, -s, 0), (s, -s, 0), (s, -s, 2 * s), (-s, -s, 2 * s)])]
    v, n, uv, f = [], [], [], []
    for nrm, q in faces:                                    # counter-clockwise seen from outside (the mesh importer's winding)
        b = len(v); v += q; n += [nrm] * 4; uv += [(0, 0), (1, 0), (1, 1), (0, 1)]; f += [(b, b + 1, b + 2), (b, b + 2, b + 3)]
    P.write_file(name, 'assets/%s.mesh' % mid, struct.pack('<II', len(v), len(f)) + np.array(v, '<f4').tobytes() + np.array(n, '<f4').tobytes() +
                 np.array(uv, '<f4').tobytes() + np.array(f, '<u4').tobytes())
    return web.json_response({'id': mid, 'name': 'Invisible block', 'verts': len(v), 'tris': len(f), 'index16': True})


async def mesh_get(request):
    d = P.read_file(request.match_info['name'], 'assets/%s.mesh' % request.match_info['mid'])
    return web.Response(body=d, content_type='application/octet-stream')


# ---------------------------------------------------------------- analysis
async def analyse(request):
    q = await request.json()
    name = q['project']
    proj = P.load_json(name)
    n = proj['terrain']['n']; cell = proj['terrain']['cell']; origin = tuple(proj['terrain']['origin'])
    loop = asyncio.get_running_loop()

    def run():
        h = P.load_height(name)
        holes = P.load_u8(name, 'terrain/holes.u8', n) if P.file_path(name, 'terrain/holes.u8').exists() else None
        nn_ = P.load_nonav(name, n)                       # the No navmesh paint counts as no floor
        if nn_ is not None:
            holes = (holes.astype(bool) if holes is not None else np.zeros((n, n), bool)) | nn_
        wp = P.file_path(name, 'terrain/water.u8')
        water = P.load_u8(name, 'terrain/water.u8', n) if wp.exists() else None
        sp = q.get('start')
        if sp is None:
            starts = [e for e in proj['entities'] if e.get('marker') == 'player_start']
            sp = starts[0]['pos'] if starts else [origin[0] + (n - 1) * cell / 2, origin[1] + (n - 1) * cell / 2, 0]
        s_ij = A.world_to_cell(sp[0], sp[1], origin, cell)
        from . import objlinks                                   # S91: waypoints, bridges, climbing walls and ziplines join the ground
        cls, reach, stats = A.analyse(h, cell, q.get('agent', 'pikmin'), s_ij, holes, water, q.get('params'), objlinks.reach_links(name, proj), origin)
        return cls, stats

    cls, stats = await loop.run_in_executor(None, run)
    return bin_resp(cls, {'n': n, 'stats': stats, 'classNames': A.CLASS_NAMES})


async def carry(request):
    q = await request.json()
    name = q['project']
    proj = P.load_json(name)
    n = proj['terrain']['n']; cell = proj['terrain']['cell']; origin = tuple(proj['terrain']['origin'])
    loop = asyncio.get_running_loop()

    def run():
        h = P.load_height(name)
        holes = P.load_u8(name, 'terrain/holes.u8', n) if P.file_path(name, 'terrain/holes.u8').exists() else None
        nn_ = P.load_nonav(name, n)                       # the No navmesh paint counts as no floor
        if nn_ is not None:
            holes = (holes.astype(bool) if holes is not None else np.zeros((n, n), bool)) | nn_
        wp = P.file_path(name, 'terrain/water.u8')
        water = P.load_u8(name, 'terrain/water.u8', n) if wp.exists() else None
        ents = proj['entities']
        carriers = [{'id': e['id'], 'name': e.get('name', ''), 'pos': e['pos'], 'cls': e.get('cls')} for e in ents if e.get('category') in ('Treasure', 'Pellet')]
        goals = [{'id': e['id'], 'pos': e['pos']} for e in ents if e.get('category') in ('Onion', 'Pod')]
        if not goals:                                 # a level made from scratch: the ship / Captain start is home
            goals = [{'id': e['id'], 'pos': e['pos']} for e in ents if e.get('marker') in ('ship', 'player_start')]
        from . import propcollision
        solid, who = propcollision.blocked_cells(name, proj, h, cell, origin)        # S80: solid rocks / coral / your models block like in the game
        from . import objlinks
        links = list(proj.get('navlinks') or []) + objlinks.carry_links(name, proj)    # S90: + your clay bridges (carried over once built)
        rep_by = A.carry_by_size(h, cell, origin, carriers, goals, links, holes, water, solid, q.get('agent', 'pikmin'), q.get('params'))
        rep = [rep_by[c['id']] for c in carriers]
        if solid.any() and any(not r['reachable'] for r in rep):                       # stuck only because of models: say which ones are in the way
            free = {}
            for c, r0 in zip(carriers, rep):
                if not r0['reachable']:
                    free[c['id']] = A.carry_report(r0['_ok'], h, cell, origin, [c], goals, links)[0]      # (all waypoints: only the models are taken away)
            for r in rep:
                f = free.get(r['id'])
                if r['reachable'] or not f or not f['reachable'] or not f['path']:
                    continue
                pts, names = f['path'], {}
                rk = int(np.ceil(A.CARRY_RADIUS.get(r.get('size'), 0.0) / cell))   # the carrier's width: a model beside its way blocks it too
                for (x0, y0, _), (x1, y1, _) in zip(pts, pts[1:]):
                    for t in np.linspace(0, 1, max(2, int(np.hypot(x1 - x0, y1 - y0) / (cell / 2)))):
                        ci, cj = A.world_to_cell(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, origin, cell)
                        for di in range(-rk, rk + 1):
                            for dj in range(-rk, rk + 1):
                                e = who.get((ci + di, cj + dj)) if di * di + dj * dj <= rk * rk else None
                                if e:
                                    names[e['id']] = e.get('name') or e['id']
                if names:
                    r['blockedBy'] = [{'id': k, 'name': v} for k, v in names.items()]
        for r in rep:
            r.pop('_ok', None)
        return rep, len(goals)

    rep, ng = await loop.run_in_executor(None, run)
    return jres({'results': rep, 'goals': ng})


async def checklist(request):
    q = await request.json()
    proj = P.load_json(q['project'])
    return jres(A.checklist(proj))


async def budget(request):
    q = await request.json()
    proj = P.load_json(q['project'])
    t = proj['terrain']
    b = A.terrain_budget(t['n'], t['cell'], q.get('chunk', 128), q.get('lods', 3), q.get('materials', 4))
    b['meshes'] = [{'name': m['name'], 'tris': m['tris'], 'verts': m['verts'], 'index16': m.get('index16', True)} for m in proj.get('meshes', []) if not m.get('piece')]   # S101: split pieces build joined with their model
    b['limits'] = config.SWITCH_BUDGET
    return jres(b)


# ---------------------------------------------------------------- export jobs
# build progress (user 2026-10-28: 'give a progress bar for the baking and navmesh and stuff'): (log text, % of one map at that step, step name, seconds
# the step usually takes - the Allotment's builds of 2026-10-28; inside a step the bar creeps on towards the next step's %)
BUILD_STEPS = [('[1/4] placements', 2, 'placements', 5), ('[2/4] terrain geometry', 4, 'ground and collision meshes', 20),
               ('Unreal: importing meshes', 10, 'Unreal: importing meshes', 140), ('baking navigation', 52, 'Pikmin floor (navmesh)', 25),
               ('Unreal: building', 62, 'Unreal: building the level', 15), ('light bake: Lightmass', 67, 'light bake', 40),
               ('light bake: nothing changed', 67, 'light bake (reused)', 3), ('Unreal: cooking', 76, 'Unreal: cooking', 30),
               ('collision settings of the game applied', 86, 'collision and terrain tags', 10), ('[3/4] packing', 92, 'packing', 15),
               ('[4/4] output', 97, 'installing', 5)]


def job_progress(job):
    """{pct, step} of a build from its log so far (one map = one pass of BUILD_STEPS; a hack: '=== map i of n ===' splits the bar)"""
    if job['done']:
        return {'pct': 100, 'step': 'done' if job['ok'] else 'failed'}
    if job.get('manual'):                                   # a job that reports its own progress (log.progress: mod import, 2026-11-10)
        return dict(job['manual'])
    i, n, k, t0 = 0, 1, -1, job['started']
    import re as _re
    for ln in job['log']:
        m = _re.search(r'=== map (\d+) of (\d+)', ln)
        if m:
            i, n, k = int(m.group(1)) - 1, int(m.group(2)), -1
            continue
        for q, (txt, _, _, _) in enumerate(BUILD_STEPS):
            if txt in ln and q >= k:
                k = q; t0 = job['stamps'].get(id(ln), time.time())
                break
    if k < 0:
        return {'pct': round(100 * i / n), 'step': 'starting' + (' map %d of %d' % (i + 1, n) if n > 1 else '')}
    a = BUILD_STEPS[k][1]; b = BUILD_STEPS[k + 1][1] if k + 1 < len(BUILD_STEPS) else 100
    import math as _m
    f = a + (b - a) * (1 - _m.exp(-(time.time() - t0) / max(BUILD_STEPS[k][3], 1)))
    return {'pct': round(100 * (i + f / 100) / n, 1), 'step': BUILD_STEPS[k][2] + (' (map %d of %d)' % (i + 1, n) if n > 1 else '')}


BUILD_LOCK = threading.Lock()          # one build at a time (user 2026-10-28: two builds of one hack ran together and the second failed in Unreal)


def start_job(target, *args, exclusive=False):
    jid = uuid.uuid4().hex[:8]
    job = {'id': jid, 'log': [], 'done': False, 'ok': None, 'result': None, 'started': time.time(), 'stamps': {}}
    JOBS[jid] = job

    def log(msg):
        ln = '%s  %s' % (time.strftime('%H:%M:%S'), msg)
        job['log'].append(ln); job['stamps'][id(ln)] = time.time()      # when each line came (the progress bar's creep)
        try:
            print('[job %s] %s' % (jid, ln), flush=True)                 # also into the app's log file (app/main.js, Help > Open log folder)
        except Exception:
            pass

    log.progress = lambda pct, step: job.update(manual={'pct': round(float(pct), 1), 'step': step})     # exact progress, when the job knows it

    def run():
        got = False
        try:
            if exclusive:
                if not BUILD_LOCK.acquire(blocking=False):
                    log('another build is still running: this one starts when it is done')
                    BUILD_LOCK.acquire()
                got = True
            job['result'] = target(log, *args)
            job['ok'] = True
        except Exception as e:
            log('FAILED: %s: %s' % (type(e).__name__, e))
            log(traceback.format_exc())
            job['ok'] = False
        finally:
            if got:
                BUILD_LOCK.release()
        job['done'] = True

    threading.Thread(target=run, daemon=True).start()
    return jid


async def export_start(request):
    from . import exporter
    q = await request.json()
    jid = start_job(exporter.build, q['project'], q.get('options', {}), exclusive=True)
    return jres({'job': jid})


async def hack_build(request):                  # one mod from every map of a hack
    from . import hacks
    q = await request.json()
    return jres({'job': start_job(hacks.build, request.match_info['name'], q.get('options', {}), exclusive=True)})


async def doctor_start(request):                # the ground doctor (backend/grounddoctor.py): check / try (measure, write nothing) / fix (write the kept fixes)
    from . import grounddoctor as GD
    q = await request.json() if request.can_read_body else {}
    name, mode, kinds = request.match_info['name'], q.get('mode', 'check'), q.get('kinds')

    def run(log):
        if mode == 'check':
            rep = GD.run(name, log, tuple(kinds) if kinds else GD.KINDS)
            return {'summary': rep['summary'], 'findings': rep['findings'][:600], 'labels': GD.LABEL}
        res = GD.treat(name, log, write=(mode == 'fix'), kinds=kinds)
        return {'before': res['before'], 'after': res['after'], 'steps': res['steps'], 'snapshot': res['snapshot'], 'findings': res['findings'][:600], 'labels': GD.LABEL, 'settings': res.get('settings') or {}, 'moved': res.get('moved') or []}
    return jres({'job': start_job(run, exclusive=True)})


async def job_get(request):
    j = JOBS.get(request.match_info['id'])
    if not j:
        return err('no such job', 404)
    since = int(request.query.get('since', 0))
    return jres({'id': j['id'], 'done': j['done'], 'ok': j['ok'], 'result': j['result'], 'log': j['log'][since:], 'next': len(j['log']), 'progress': job_progress(j)})


async def index(request):
    return web.FileResponse(config.UI / 'index.html', headers={'Cache-Control': 'no-store'})


@web.middleware
async def nocache(request, handler):
    resp = await handler(request)
    if request.path.startswith('/ui/') or request.path == '/':
        resp.headers['Cache-Control'] = 'no-store'
    return resp


async def random_challenge(request):
    """W-R (free-rein 2026-11-22): a complete Dandori Challenge drawn from a seed by samples/make_random_challenge.py, saved as a project;
    /api/random-arena: a Dandori Battle arena for one of the six game arenas (samples/make_random_arena.py, body slot 1..6)"""
    import asyncio, re as _re, sys as _sys
    body = await request.json()
    arena = request.path.endswith('random-arena')
    seed = int(body.get('seed') or 0) or __import__('random').randrange(1, 100000)
    slot = int(body.get('slot') or 1)
    if arena and not 1 <= slot <= 6:
        return jres({'error': 'arena slot must be 1..6'})
    name = str(body.get('name') or ('random-arena-%d' % slot if arena else 'random-challenge-%d' % seed))
    if not _re.fullmatch(r'[A-Za-z0-9_.-]{1,60}', name):
        return jres({'error': 'bad project name'})
    script = Path(__file__).resolve().parent.parent / 'samples' / ('make_random_arena.py' if arena else 'make_random_challenge.py')
    diff = str(body.get('difficulty') or 'normal')
    if diff not in ('easy', 'normal', 'hard'):
        return jres({'error': 'difficulty must be easy, normal or hard'})
    extra = ['--slot', str(slot)] if arena else ['--difficulty', diff]
    proc = await asyncio.create_subprocess_exec(_sys.executable, str(script), '--seed', str(seed), '--name', name, *extra, cwd=str(script.parent.parent),
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=1500)
    except asyncio.TimeoutError:
        proc.kill()
        return jres({'error': 'the generator took too long'})
    text = out.decode('utf-8', 'replace')
    if proc.returncode != 0 or ('saved %s' % name) not in text:
        return jres({'error': 'the generator failed: ' + text.strip().splitlines()[-1][:300] if text.strip() else 'the generator failed'})
    lines = text.splitlines()
    pitch = next((l for l in lines if l.startswith('seed ')), '')
    route = [l.strip() for l in lines if l.startswith('  ') and not l.startswith('   ')]
    return jres({'name': name, 'seed': seed, 'pitch': pitch, 'route': route})


def make_app():
    app = web.Application(middlewares=[errors, nocache], client_max_size=2 * 1024 ** 3)
    r = app.router
    r.add_get('/', index)
    r.add_static('/ui/', config.UI, show_index=False)
    r.add_get('/api/info', info)
    r.add_get('/api/maps', maps)
    r.add_get('/api/map/{id:.+}/placements', map_placements)
    r.add_get('/api/catalog', catalog)
    r.add_post('/api/hack/{name}/build', hack_build)
    r.add_get('/api/projects', projects)
    r.add_post('/api/project/new', project_new)
    r.add_post('/api/project/{name}/new-level', project_new_level)
    r.add_get('/api/new-level/free', new_level_free)
    r.add_get('/api/new-level/check', new_level_check)
    r.add_post('/api/random-challenge', random_challenge)
    r.add_post('/api/random-arena', random_challenge)
    r.add_get('/api/project/{name}', project_get)
    r.add_put('/api/project/{name}', project_put)
    r.add_delete('/api/project/{name}', project_delete)
    r.add_get('/api/project/{name}/file/{path:.+}', file_get)
    r.add_put('/api/project/{name}/file/{path:.+}', file_put)
    r.add_get('/api/project/{name}/snapshots', snapshots)
    r.add_post('/api/project/{name}/snapshot', snapshot_make)
    r.add_post('/api/project/{name}/snapshot/{snap}/restore', snapshot_restore)
    r.add_get('/api/project/{name}/mesh/{mid}', mesh_get)
    r.add_post('/api/project/{name}/invisible-block', wall_box)
    r.add_post('/api/project/{name}/split-mesh', mesh_split)
    r.add_post('/api/project/{name}/join-meshes', mesh_join)
    r.add_get('/api/pieces', pieces_list)
    r.add_get('/api/pieces/{piece}', piece_get)
    r.add_post('/api/pieces/{piece}', piece_save)
    r.add_delete('/api/pieces/{piece}', piece_delete)
    r.add_post('/api/analyse', analyse)
    r.add_post('/api/carry', carry)
    r.add_post('/api/checklist', checklist)
    r.add_post('/api/budget', budget)
    r.add_post('/api/export', export_start)
    r.add_get('/api/job/{id}', job_get)
    r.add_post('/api/project/{name}/doctor', doctor_start)
    from . import extra
    extra.register(app)
    from . import routes_v2
    routes_v2.START_JOB = start_job          # the running server's own job list (run as python -m backend.server, this module is __main__)
    routes_v2.register(app)
    return app


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8765)
    a = ap.parse_args()
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    config.CACHE.mkdir(parents=True, exist_ok=True)
    from . import hacks
    moved = hacks.migrate()                     # older layout (hacks/<name>.json + maps in projects/) -> one folder per hack
    if moved:
        print('[hacks] moved into their own folders: ' + ', '.join(moved), flush=True)
    try:                                        # game data there now: drop empty caches made before it was (first start before setup)
        from . import setupdata
        if setupdata._decoded():
            n = setupdata.sweep_empty_caches()
            if n:
                print('[setup] %d empty cache file(s) from before the game data removed' % n, flush=True)
    except Exception as ex:
        print('[setup] cache check skipped: %s' % ex, flush=True)
    web.run_app(make_app(), host='127.0.0.1', port=a.port, print=lambda s: print(s, flush=True))


if __name__ == '__main__':
    main()
