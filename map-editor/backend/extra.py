"""Additional API routes: game material library."""
from aiohttp import web
import json
import asyncio
from . import naturalpaint as NPT
from . import datatables as DT, texts as TXT, mapgeom as MG, gamemeshes as GM, materials, tools_extra as X, textures as TX, blockgen as BG, project as PRJ, ground as GR, gamedata as GD, saves as SV, modconflicts as MC, logscan as LS, assetinspect as AI, assetclone as AC, placefx as PX


def snap_ground(name):
    proj = PRJ.load_json(name)
    ch = GR.snap(name, proj)
    if ch:
        PRJ.save_json(name, proj)
    return {'changes': ch}


def ref_info(asset):
    """what to write for an object reference to this asset: package, object name, class package, class (a clone resolves to its new path and the source's class)"""
    src = AI.CLONES.get(asset, asset)
    pkg, cls = AC.main_class(src)
    return {'package': '/Game/' + asset, 'object': asset.rsplit('/', 1)[1], 'class_package': pkg, 'class': cls}


async def mats(req):
    q = req.query
    return web.json_response(materials.search(q.get('q', ''), q.get('group', ''), int(q.get('limit', 200)), q.get('lod') == '1'))


async def mat_groups(req):
    return web.json_response(materials.groups())


async def music_names(req):
    from . import datatables
    return web.json_response(datatables.music_names())


async def mat_suggest(req):
    return web.json_response(materials.suggest(req.match_info['kind']))


def _wrap(fn):
    async def h(req):
        try:
            body = await req.json() if req.can_read_body else {}
            return web.json_response(fn(req.match_info, req.query, body))
        except Exception as e:
            return web.json_response({'error': str(e)}, status=400)
    return h


async def tex_upload(req):
    try:
        data = await req.read()
        rec = TX.register(req.match_info['name'], req.query.get('filename', 'texture.png'), data, req.query.get('srgb', '1') == '1', req.query.get('normal') == '1')
        return web.json_response(rec)
    except Exception as e:
        return web.json_response({'error': str(e)}, status=400)


def TX_uninstall(mod):
    import shutil
    from . import config
    mod = ''.join(ch for ch in mod if ch.isalnum() or ch in '-_ ')
    from . import install as INS                        # the place chosen in the setup (an SD card: only the files the editor put there)
    return INS.uninstall(mod)


async def pkg_get(req):
    try:
        data = X.package_project(req.match_info['name'])
        return web.Response(body=data, content_type='application/zip')
    except Exception as e:
        return web.json_response({'error': str(e)}, status=400)


async def pkg_import(req):
    try:
        return web.json_response({'name': req.query['name'], 'entities': len(X.import_package(req.query['name'], await req.read())['entities'])})
    except Exception as e:
        return web.json_response({'error': str(e)}, status=400)


def _warm():
    try:
        PX._all_items()            # one 6 s scan of the game's placement files, needed by contents / buried treasures
    except Exception:
        pass
    try:
        from . import modeltex
        modeltex.precache_all()    # every model + texture converted once in the background, so placing any enemy shows its model at once
    except Exception as ex:
        print('[models] precache stopped: %s' % ex, flush=True)


async def prop_mesh(req):
    try:
        data = await asyncio.get_running_loop().run_in_executor(None, GM.mesh_binary, req.query['pkg'])
        return web.Response(body=data, content_type='application/octet-stream')
    except Exception as e:
        return web.json_response({'error': str(e)}, status=404)



async def props_prepare(req):
    b = await req.json()
    r = await asyncio.get_running_loop().run_in_executor(None, GM.export_glbs, b['pkgs'])
    return web.json_response({'ok': sum(1 for v in r.values() if v), 'failed': [k for k, v in r.items() if not v]})




async def _np_palette(req):
    import asyncio
    try:
        return web.json_response(await asyncio.to_thread(NPT.palette, req.query.get('area', 'Area001')))
    except Exception as e:
        return web.json_response({'error': str(e)}, status=400)


async def _np_camp(req):
    import asyncio
    try:
        return web.json_response(await asyncio.to_thread(NPT.camp_looks))
    except Exception as e:
        return web.json_response({'error': str(e)}, status=400)


async def _np_colors(req):
    import asyncio
    try:
        b = await req.json()
        return web.json_response(await asyncio.to_thread(NPT.material_colors, b.get('mats') or []))
    except Exception as e:
        return web.json_response({'error': str(e)}, status=400)


async def ground_convert(req):
    """{on: true} measure Nintendo's ground into the project's own grid, {on: false} back to Nintendo's ground; runs off the event loop (seconds)"""
    import asyncio
    from . import groundconvert as GC
    try:
        body = await req.json() if req.can_read_body else {}
        lines = []
        fn = GC.convert if body.get('on', True) else GC.revert
        r = await asyncio.to_thread(fn, req.match_info['name'], lines.append)
        return web.json_response(dict(r or {}, log=lines))
    except Exception as e:
        return web.json_response({'error': str(e)}, status=400)


def register(app):
    import threading
    threading.Thread(target=_warm, daemon=True).start()
    r = app.router
    r.add_get('/api/prop.mesh', prop_mesh)                  # game meshes for the 3D view (map geometry, models)
    r.add_post('/api/props/prepare', props_prepare)
    r.add_get('/api/materials', mats)
    r.add_get('/api/materials/groups', mat_groups)
    r.add_get('/api/materials/suggest/{kind}', mat_suggest)
    r.add_get('/api/music-names', music_names)
    r.add_get('/api/project/{name}/placements.json', _wrap(lambda m, q, b: X.export_placements(m['name'])))
    r.add_post('/api/project/{name}/placements.json', _wrap(lambda m, q, b: {'imported': X.import_placements(m['name'], b.get('data'), bool(b.get('replace')))}))
    r.add_get('/api/templates', _wrap(lambda m, q, b: X.list_templates()))
    r.add_post('/api/templates/{tid}/create', _wrap(lambda m, q, b: X.create_from_template(b['name'], m['tid'], int(b.get('seed', 1)))))
    r.add_get('/api/project/{name}/deps', _wrap(lambda m, q, b: X.dependencies(m['name'])))
    r.add_get('/api/project/{name}/diff', _wrap(lambda m, q, b: X.diff_project(m['name'], q.get('snap'))))
    r.add_get('/api/project/{name}/safety', _wrap(lambda m, q, b: X.save_safety(m['name'])))
    r.add_get('/api/interop', _wrap(lambda m, q, b: X.interop(None)))
    r.add_post('/api/project/{name}/texture', tex_upload)
    r.add_get('/api/texparams', _wrap(lambda m, q, b: TX.tex_params(q['base'])))
    r.add_get('/api/map/{id:.+}/geometry', _wrap(lambda m, q, b: MG.map_geometry(m['id'], q.get('mode') or None)
                                                   + (__import__('backend.modgeom', fromlist=['x']).project_geometry(q['project']) if q.get('project') else [])))   # + an imported mod's own level
    r.add_post('/api/project/{name}/snap-ground', _wrap(lambda m, q, b: snap_ground(m['name'])))
    r.add_post('/api/project/{name}/ground-convert', ground_convert)
    r.add_get('/api/natural-paint/palettes', _wrap(lambda m, q, b: NPT.palettes()))                         # Paint like Nintendo (naturalpaint.py)
    r.add_get('/api/natural-paint/palette', _np_palette)
    r.add_get('/api/natural-paint/camp-looks', _np_camp)
    r.add_post('/api/natural-paint/colors', _np_colors)       # a game map's ground made moldable (groundconvert.py) or back
    r.add_post('/api/logs/analyze', _wrap(lambda m, q, b: LS.analyze(b.get('text', ''))))
    r.add_get('/api/placefx/slots', _wrap(lambda m, q, b: PX.slots_for_class(q['cls'])))
    r.add_get('/api/placefx/choices', _wrap(lambda m, q, b: PX.contents_choices()))
    r.add_get('/api/placefx/dig', _wrap(lambda m, q, b: {'mounds': PX.mound_materials(), 'tags': list(PX.TAGS), 'sizes': {k: {'cls': v[0], 'dz': v[1]} for k, v in PX.DIG.items()}}))
    r.add_post('/api/asset/clones', _wrap(lambda m, q, b: (AI.register_clones(b.get('clones', [])), {'ok': True})[1]))
    r.add_get('/api/asset/ref', _wrap(lambda m, q, b: ref_info(q['asset'])))
    r.add_post('/api/asset/exportpath', _wrap(lambda m, q, b: {'path': AI.export_path(b['asset'], b['export'])}))
    r.add_get('/api/asset/search', _wrap(lambda m, q, b: AI.search(q.get('q', ''))))
    r.add_get('/api/asset/exports', _wrap(lambda m, q, b: AI.exports(q['asset'])))
    r.add_post('/api/asset/node', _wrap(lambda m, q, b: AI.node(b['asset'], b['export'], b.get('path', []))))
    r.add_get('/api/mods/conflicts', _wrap(lambda m, q, b: MC.check(q['mod'])))
    r.add_get('/api/saves', _wrap(lambda m, q, b: SV.slots()))
    r.add_post('/api/saves/tree', _wrap(lambda m, q, b: SV.tree(b['copy'], b['slot'], b['file'], b.get('path', []))))
    r.add_post('/api/saves/search', _wrap(lambda m, q, b: SV.search(b['copy'], b['slot'], b['file'], b['q'])))
    r.add_post('/api/saves/set', _wrap(lambda m, q, b: SV.set_values(b['slot'], b['file'], b['edits'], copy=b.get('copy'))))
    r.add_get('/api/saves/where', _wrap(lambda m, q, b: {'emulator': SV.emulator_name(), 'copies': list(SV.roots()), 'logs': LS.where()}))
    r.add_get('/api/gd/pikmin', _wrap(lambda m, q, b: GD.pikmin_list()))
    r.add_get('/api/gd/pikmin/{cls}', _wrap(lambda m, q, b: GD.pikmin_detail(m['cls'])))
    r.add_get('/api/gd/teki', _wrap(lambda m, q, b: GD.teki_list()))
    r.add_get('/api/gd/teki/{cls}', _wrap(lambda m, q, b: GD.teki_detail(m['cls'])))
    r.add_get('/api/gd/search', _wrap(lambda m, q, b: GD.search(q.get('q', ''))))
    r.add_get('/api/gd/value-search', _wrap(lambda m, q, b: GD.value_search(q.get('q', ''))))
    r.add_post('/api/gd/bulk', _wrap(lambda m, q, b: GD.bulk([], b)))
    r.add_post('/api/uninstall', _wrap(lambda m, q, b: TX_uninstall(b['mod'])))
    r.add_get('/api/texts/tables', _wrap(lambda m, q, b: TXT.tables()))
    r.add_get('/api/texts/entries', _wrap(lambda m, q, b: TXT.entries(q['table'], q.get('q', ''), int(q.get('limit', 200)))))
    r.add_get('/api/project/{name}/package', pkg_get)
    r.add_post('/api/package/import', pkg_import)
    r.add_get('/api/dt/list', _wrap(lambda m, q, b: DT.list_tables()))
    r.add_get('/api/dt/grid', _wrap(lambda m, q, b: DT.grid(q['asset'])))
    r.add_get('/api/dt/rows', _wrap(lambda m, q, b: DT.rows(q['asset'])))
    r.add_get('/api/dt/row', _wrap(lambda m, q, b: DT.row(q['asset'], q['row'])))
