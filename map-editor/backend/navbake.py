"""Baked navigation for new maps. THE GAME'S MAPS USE STATIC NAVIGATION ONLY (NavigationSystemModuleConfig bStrictlyStatic = true): the walkable surface that
pods, exits, enemies, treasures, the Captain's start and every Pikmin path are snapped to / routed on is the baked data stored in the persistent level
(RecastNavMesh* exports). Replacing the terrain without re-baking leaves the ORIGINAL cave's walkable surface in the level (objects then land at the original
heights, e.g. pod -125 / exit +100 in Cave000_F00).
Here: put the collision geometry of the new map (terrain, your meshes, game cave modules / props) into a temporary Unreal level, let Unreal bake it for the
same agents (radius / height / step taken from the original level's own RecastNavMesh settings) and return the serialised nav data per agent."""
import json, re, struct
from pathlib import Path
import numpy as np
from . import config, cookbridge, meshio, gamemeshes as GM

INI = cookbridge.PROJECT_DIR / 'Config/DefaultEngine.ini'
MARK_A, MARK_B = '; --- p4 nav bake begin', '; --- p4 nav bake end'


def agents_of(persistent_pkg):
    """[{name, radius, height, step, extent}] from the RecastNavMesh exports of the persistent level (their NavDataConfig)"""
    out = []
    for e in persistent_pkg.exports:
        if not str(e['name']).startswith('RecastNavMesh') or e['body'].raw is not None:
            continue
        cfg = next((p for p in e['body'].props if p.name == 'NavDataConfig'), None)
        if cfg is None:
            continue
        d = {q.name: q.value for q in cfg.value.props}
        ext = d.get('DefaultQueryExtent')
        out.append({'export': str(e['name']), 'name': str(getattr(d.get('Name'), 'text', d.get('Name'))), 'radius': float(d.get('AgentRadius', 35.0)), 'height': float(d.get('AgentHeight', 144.0)),
                    'step': float(d['AgentStepHeight']) if 'AgentStepHeight' in d else -1.0, 'extent': list(getattr(ext, 'values', [50.0, 50.0, 250.0])) if ext is not None else [50.0, 50.0, 250.0]})
    return out


GAME_CELL, GAME_CELL_HEIGHT, GAME_SLOPE = 5.0, 9.0, 44.0


def _ini_block(agents, slope, cell):
    lines = [MARK_A, '[/Script/NavigationSystem.NavigationSystemV1]', 'bAutoCreateNavigationData=True']
    for a in agents:
        lines.append('+SupportedAgents=(Name="%s",Color=(B=0,G=255,R=0,A=164),DefaultQueryExtent=(X=%.1f,Y=%.1f,Z=%.1f),NavigationDataClassName=/Script/NavigationSystem.RecastNavMesh,AgentRadius=%.2f,AgentHeight=%.2f,AgentStepHeight=%.2f)'
                     % (a['name'], a['extent'][0], a['extent'][1], a['extent'][2], a['radius'], a['height'], a['step']))
    # the game's own values (work/ini/Carrot4/Config/DefaultEngine.ini, sections [/Script/Carrot4.RecastNavMeshPikmin / OtakaraBig / OtakaraSmall]).
    # The first bake used cell 6 / height 6 / slope 25: tiles came out 996 cm wide instead of the game's 1000 (all 122 originals have exactly 1000) and
    # the game crashed on load. (Tile pool size is NOT a limit: the originals use 96 ... 1144.)
    lines += ['[/Script/NavigationSystem.RecastNavMesh]', 'AgentMaxSlope=%.1f' % GAME_SLOPE, 'CellSize=%.1f' % GAME_CELL, 'CellHeight=%.1f' % GAME_CELL_HEIGHT,
              'TileSizeUU=1000.0', 'MinRegionArea=0.0', 'MergeRegionSize=500.0', 'RegionPartitioning=ChunkyMonotone', 'bUseBetterOffsetsFromCorners=True',
              'DefaultMaxSearchNodes=8192.0', 'HeuristicScale=1.2', MARK_B]
    return '\n'.join(lines) + '\n'


def _set_ini(block):
    txt = INI.read_text() if INI.exists() else ''
    txt = re.sub(re.escape(MARK_A) + r'.*?' + re.escape(MARK_B) + r'\n?', '', txt, flags=re.S)
    INI.write_text(txt + ('\n' + block if block else ''))


def inspect_tail(b: bytes):
    """header of a serialised static navmesh (same layout as the originals': u32 version 13, u32 size, u32 tile count, f32 origin x3, f32 tile width / height, u32 maxTiles, u32 maxPolys)"""
    if len(b) < 0x30:
        return {'ok': False, 'why': 'empty'}
    ver, size, tiles = struct.unpack_from('<III', b, 0)
    tw, th = struct.unpack_from('<ff', b, 0x18)
    mt, mp = struct.unpack_from('<II', b, 0x20)
    why = []
    if ver != 13: why.append('version %d (originals: 13)' % ver)
    if size != len(b) - 4: why.append('size field %d != %d' % (size, len(b) - 4))
    if abs(tw - 1000.0) > 0.01: why.append('tile width %g (originals: 1000)' % tw)
    if tiles > mt: why.append('%d tiles > pool %d' % (tiles, mt))
    return {'ok': not why, 'why': why, 'tiles': tiles, 'tileWidth': tw, 'maxTiles': mt}


def nav_standins(game_cols, mod, fbx_dir: Path, log):
    """the game's collision pieces (COL_*_G / _W) have no geometry in our Unreal project (stub cubes): export them as real meshes for the bake. returns import specs"""
    specs, names = [], {}
    pkgs = sorted({p for p in game_cols if re.search(r'_(G|W)$', p.split('/')[-1])})
    glbs = GM.export_glbs(pkgs)
    for i, pkg in enumerate(pkgs):
        f = glbs.get(pkg)
        if not f:
            continue
        try:
            m = meshio.read_mesh(open(f, 'rb').read(), 'x.glb', 'y')
        except Exception as ex:
            log('    nav stand-in %s skipped: %s' % (pkg.split('/')[-1], ex)); continue
        if m.normals is None:
            m.compute_normals()
        nm = 'NAV_%s_%d' % (mod, i)
        fb = fbx_dir / (nm + '.fbx')
        meshio.write_fbx_ascii(m, fb)
        specs.append({'name': nm, 'fbx': str(fb), 'dest': '/Game/Carrot4/Maps/Custom/%s/Nav' % mod, 'materials': [], 'collision': 'complex', 'nav': True, 'lods': 0})
        names[pkg] = '/Game/Carrot4/Maps/Custom/%s/Nav/%s' % (mod, nm)
    return specs, names


def unique_agents(agents):
    """the agents to bake, and which agents only repeat another one's size (2026-10-23: the overworld areas have six navmeshes, the
    Olimar's-story ones (BigOtakaraHero ...) repeat BigOtakara / SmallOtakara / Pikmin exactly; Unreal refuses a second agent of the same size
    ('RegistrationFailed_AgentAlreadySupported', then a CrowdManager error and exit 1), so every area bake failed and kept the original navigation).
    Returns (unique agents, {repeating agent name: the agent it repeats})."""
    uniq, alias = [], {}
    for a in agents:
        key = (round(a['radius'], 1), round(a['height'], 1), round(a['step'], 1), tuple(round(float(v), 1) for v in a['extent']))
        first = next((u for u, k in uniq if k == key), None)
        if first is not None:
            alias[a['name']] = first['name']
        else:
            uniq.append((a, key))
    return [u for u, k in uniq], alias


def nonav_modifiers(name, proj):
    """the No navmesh paint as boxes for the bake: [{loc, size}] cm. 2026-10-27 (user: "I painted this as no navmesh but the pikmin still carried the
    ducky over that patch"): the in-game path blockers (GNavMeshTrigger) did nothing - the game's maps use STATIC navigation only, so a blocker can only
    close floor that was marked for it when it was baked. Instead every painted patch is a NavModifierVolume with NavArea_Null in the bake level: the
    baked floor simply has no polygons there. Boxes merged from 40 cm blocks (coarser when there are very many), each 2 m above / below the ground."""
    from . import project as PRJ
    t = (proj or {}).get('terrain') or {}
    if not name or not t.get('n'):
        return []
    try:
        m = PRJ.load_nonav(name, t['n'])
    except Exception:
        m = None
    if m is None:
        return []
    n, cell, (ox, oy) = t['n'], float(t['cell']), t['origin']
    h = PRJ.load_height(name)
    for k in (2, 4, 8, 16):
        nb = -(-n // k)
        pad = np.zeros((nb * k, nb * k), bool); pad[:n, :n] = m
        blk = pad.reshape(nb, k, nb, k).any(axis=(1, 3))
        rects, open_ = [], {}
        for r in range(nb + 1):
            row = blk[r] if r < nb else np.zeros(nb, bool)
            d = np.diff(np.r_[0, row.astype(np.int8), 0]); runs = list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))
            nxt = {}
            for run in runs:
                nxt[run] = open_.pop(run, r)
            rects += [(c0, c1, r0, r) for (c0, c1), r0 in open_.items()]
            open_ = nxt
        if len(rects) <= 300:
            break
    out = []
    for c0, c1, r0, r1 in rects:
        i0, i1, j0, j1 = r0 * k, min(r1 * k, n) - 1, c0 * k, min(c1 * k, n) - 1
        hz = h[i0:i1 + 1, j0:j1 + 1]; zlo, zhi = float(hz.min()), float(hz.max())
        out.append({'loc': [ox + (j0 + j1) / 2 * cell, oy + (i0 + i1) / 2 * cell, (zlo + zhi) / 2], 'size': [(j1 - j0 + 1) * cell, (i1 - i0 + 1) * cell, zhi - zlo + 400.0]})
    return out


def bake(mod, actors, bounds, agents, slope, work: Path, log, cell=5.0, modifiers=None):
    """actors: [{label, mesh (UE asset path), loc, rot, scale}] collision only; modifiers: [{loc, size}] boxes with no floor (NavArea_Null);
    returns {agent name: tail bytes}"""
    agents, alias = unique_agents(agents)
    if alias:
        log('  navigation agents of the same size are baked once: ' + ', '.join('%s = %s' % kv for kv in alias.items()))
    level = '/Game/Carrot4/Maps/Custom/%s/Nav/NavBake' % mod
    res = cookbridge.run_script('build_nav_level.py', {'level': level, 'actors': actors, 'bounds': bounds, 'modifiers': modifiers or []}, work, log, 'navlevel_' + mod)
    if modifiers:
        log('  no-navmesh paint: %d box(es) with no Pikmin floor in the bake (%s placed)' % (len(modifiers), res.get('modifiers', '?')))
        for er in (res.get('modifier_errors') or [])[:3]:
            log('    !! ' + er.splitlines()[-1][:200])
    if res['errors']:
        raise RuntimeError('nav level: ' + res['errors'][0].splitlines()[-1])
    _set_ini(_ini_block(agents, slope, cell))
    try:
        cookbridge._run_ue(['-run=ResavePackages', '-PackageFolder=/Game/Carrot4/Maps/Custom/%s/Nav' % mod, '-MapsOnly', '-BuildNavigationData', '-AllowNewFiles', '-Save'], log, tag='navbake_' + mod)
    finally:
        _set_ini('')
    # the cook drops the nav tiles, the editor-saved level keeps them: read each navmesh's serialised data (the 'extras' after its properties) straight from the level
    from . import treasures as TR
    lvl = cookbridge.PROJECT_DIR / 'Content/Carrot4/Maps/Custom' / mod / 'Nav/NavBake.umap'
    out = {}
    for a in agents:
        dst = work / ('nav_%s.bin' % a['name'])
        tmp = work / 'navbake_copy.umap'
        TR.uasset_edit(lvl, tmp, [{'op': 'get_extras', 'export': 'NavBake.PersistentLevel.RecastNavMesh-%s' % a['name'], 'path': str(dst)}], work / ('nav_ops_' + a['name']))
        out[a['name']] = dst.read_bytes() if dst.exists() else b''
    for dup, orig in alias.items():
        out[dup] = out.get(orig, b'')
    for k, v in out.items():
        r = inspect_tail(v)
        log('  nav %s: %d tiles, tile %g cm, pool %d%s' % (k, r.get('tiles', 0), r.get('tileWidth', 0), r.get('maxTiles', 0), '' if r['ok'] else '  !! ' + '; '.join(r['why'])))
    log('  baked navigation: ' + ', '.join('%s %d KB' % (k, len(v) // 1024) for k, v in out.items()))
    return out
