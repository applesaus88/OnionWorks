"""Edits of the game's own level files for a replaced cave floor (p4kit, on the decoded legacy packages):
  - persistent level (<Name>_P.umap): NavMeshBoundsVolume placed/scaled over the new terrain, the 4 NavLinkProxy actors reused
    for the project's nav links (unused ones are made harmless)
  - Player sublevel: the Captain's start (GAvatar2.Sphere), the vanilla drone-collision actors moved far away"""
import math, re, struct, sys
from pathlib import Path
from . import config
from .placements import clone

if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit.uasset import Package      # noqa: E402
from p4kit import properties as P      # noqa: E402

NAV_BOX_HALF = 2000.0        # fallback only: the vanilla NavMeshBoundsVolume brushes differ per map (S84: Cave015 is 2505 x 1542 x 217 cm, Cave003 2000 x 2000 x 250)
FAR = -1.0e6


def _paths(pkg):
    out = {}
    for i, e in enumerate(pkg.exports):
        out[pkg.object_path(i + 1)] = e
    return out


def _prop(body, name):
    for p in body.props:
        if p.name == name:
            return p
    return None


def _vec_prop_template(paths, name, owner_hint):
    for pth, e in paths.items():
        if e['body'].raw is None and getattr(e['body'], 'props', None):
            p = _prop(e['body'], name)
            if p is not None and isinstance(p.value, P.NativeStruct):
                return p
    raise KeyError('no template property ' + name)


def _set_native(body, name, values, template):
    p = _prop(body, name)
    if p is None:
        p = clone(template)
        p.name = name
        body.props.append(p)
    p.value.values[:] = [float(v) for v in values]
    return p


def nav_brush_box(slot):
    """(centre xyz, half extent xyz) of the game map's NavMeshBoundsVolume brush, from its collision box corners (BodySetup AggGeom), or None"""
    import json
    base = slot.rstrip('/').split('/')[-1]
    try:
        ex = json.load(open(config.MAPS_ROOT / slot / (base + '_P.umap.json')))['exports']
    except Exception:
        return None
    for e in ex:
        if (e.get('class') or '').endswith('BodySetup') and re.search(r'NavMeshBoundsVolume[^.]*\.BrushComponent0$', e.get('outer') or '') and 'Zukan' not in (e.get('outer') or ''):
            try:
                vs = [(v['X'], v['Y'], v['Z']) for c in e['properties']['AggGeom']['ConvexElems'] for v in c['VertexData']]
            except Exception:
                continue
            lo = [min(v[k] for v in vs) for k in range(3)]; hi = [max(v[k] for v in vs) for k in range(3)]
            return [(lo[k] + hi[k]) / 2 for k in range(3)], [max((hi[k] - lo[k]) / 2, 1.0) for k in range(3)]
    return None


def edit_persistent(slot: str, proj: dict, stage: Path, log):
    base = slot.rstrip('/').split('/')[-1]
    rel = 'Carrot4/Content/Carrot4/Maps/%s/%s_P.umap' % (slot, base)
    pkg = Package.load(config.LEGACY / rel).parse_exports()
    paths = _paths(pkg)
    tpl_loc = _vec_prop_template(paths, 'RelativeLocation', None)
    tpl_rot = _vec_prop_template(paths, 'RelativeRotation', None)
    # a RelativeScale3D template: any struct property of a Vector made on the fly from the location template
    tpl_scale = clone(tpl_loc); tpl_scale.name = 'RelativeScale3D'
    T = proj['terrain']
    half = (T['n'] - 1) * T['cell'] / 2.0
    cx, cy = T['origin'][0] + half, T['origin'][1] + half
    # nav bounds over the whole map: 10 m below its lowest ground to 20 m above its highest ground / object (S84: the old guess of a 20 m cube
    # brush made the box only +-4.8 m high - the cursor stopped working and throwing stopped on high ground - and 4.9 m short in y on Cave015)
    try:
        from . import project as PJ
        hh = PJ.load_height(proj['name'])
        zs = [float(hh.min()), float(hh.max())] + [float(e['pos'][2]) for e in proj.get('entities', []) if e.get('pos')]
        zmin, zmax = min(zs) - 1000.0, max(zs) + 2000.0
    except Exception:
        zmin, zmax = T.get('zmin', -2000.0), T.get('zmax', 6000.0)
    hx = hy = max(half, 500.0) * 1.1
    # cave tiles can lie anywhere (Cave builder, 2026-11-17: the plane has no edge): the box grows to hold every placed module + 20 m
    mp = [e['pos'] for e in proj.get('entities', []) if e.get('kind') == 'module' and e.get('pos') and not (e.get('props') or {}).get('parking')]          # (the Colossal live test's hidden parking floor needs no paths)
    mp += [t['pos'] for t in (((proj.get('settings') or {}).get('runtimeTiles') or []) + ((proj.get('settings') or {}).get('liveTiles') or []))]          # tiles the game spawns while it runs (Colossal Caverns proof)
    if mp:
        x0, x1 = min([cx - hx] + [q[0] - 2000.0 for q in mp]), max([cx + hx] + [q[0] + 2000.0 for q in mp])
        y0, y1 = min([cy - hy] + [q[1] - 2000.0 for q in mp]), max([cy + hy] + [q[1] + 2000.0 for q in mp])
        cx, cy, hx, hy = (x0 + x1) / 2.0, (y0 + y1) / 2.0, (x1 - x0) / 2.0, (y1 - y0) / 2.0
    want_c, want_h = [cx, cy, (zmin + zmax) / 2.0], [hx, hy, (zmax - zmin) / 2.0]
    bb = nav_brush_box(slot) or ([0.0, 0.0, 0.0], [NAV_BOX_HALF] * 3)
    scl = [want_h[k] / bb[1][k] for k in range(3)]
    loc = [want_c[k] - bb[0][k] * scl[k] for k in range(3)]
    sxy, sz = scl[0], scl[2]
    key = [k for k in paths if re.search(r'NavMeshBoundsVolume[^.]*\.BrushComponent0$', k) and 'Zukan' not in k]      # caves: NavMeshBoundsVolume_1, areas: _500 etc.
    if not key:
        log('  note: no NavMeshBoundsVolume found, navigation bounds unchanged')
    else:
        body = paths[key[0]]['body']
        for kk in key[:1]:
            body = paths[kk]['body']
            _set_native(body, 'RelativeLocation', loc, tpl_loc)
            _set_native(body, 'RelativeScale3D', scl, tpl_scale)
        log('  navigation bounds: x %.0f..%.0f, y %.0f..%.0f, z %.0f..%.0f cm (brush %s, scale %.2f / %.2f / %.2f)' % (
            want_c[0] - want_h[0], want_c[0] + want_h[0], want_c[1] - want_h[1], want_c[1] + want_h[1], zmin, zmax,
            ' x '.join('%.0f' % (2 * v) for v in bb[1]), scl[0], scl[1], scl[2]))
    navdir = stage.parent / 'nav'
    if navdir.exists():                  # freshly baked navigation of the new map replaces the original map's baked data
        n = 0
        for e in pkg.exports:
            if str(e['name']).startswith('RecastNavMesh') and e['body'].raw is None:
                cfg = next((p for p in e['body'].props if p.name == 'NavDataConfig'), None)
                an = next((str(getattr(q.value, 'text', q.value)) for q in cfg.value.props if q.name == 'Name'), None) if cfg is not None else None
                f = navdir / ((an or '') + '.bin')
                if an and f.exists():
                    e['body'].tail = f.read_bytes(); n += 1
        log('  baked navigation written into %d navmesh actors' % n)
    parked = 0
    for k, e in paths.items():           # overworld areas: the vanilla nav modifier volumes belong to the replaced terrain
        if re.search(r'NavModifierVolume[^.]*\.BrushComponent0$', k) and e['body'].raw is None:
            _set_native(e['body'], 'RelativeLocation', [0, 0, FAR], tpl_loc); parked += 1
    if parked:
        log('  vanilla nav modifier volumes moved away: %d' % parked)
    proxies = sorted(k for k, e in paths.items() if e['body'].raw is None and getattr(e['body'], 'props', None) and _prop(e['body'], 'PointLinks') is not None)
    links = proj.get('navlinks', [])
    # every NavLinkProxy holds an array of point links: spread the user's links over the proxies (several links per proxy)
    for i, key in enumerate(proxies):
        e = paths[key]['body']
        arr = _prop(e, 'PointLinks').value
        tpl_item = arr.items[0]
        root = paths.get(key + '.PositionComponent')
        if root:
            _set_native(root['body'], 'RelativeLocation', [0, 0, 0], tpl_loc)
            _set_native(root['body'], 'RelativeRotation', [0, 0, 0], tpl_rot)
        mine = links[i::len(proxies)] or [{'a': [0.0, 0.0, FAR], 'b': [0.0, 0.0, FAR]}]
        items = []
        for lk in mine:
            it = clone(tpl_item)
            next(q for q in it.props if q.name == 'Left').value.values[:] = [float(v) for v in lk['a']]
            next(q for q in it.props if q.name == 'Right').value.values[:] = [float(v) for v in lk['b']]
            items.append(it)
        arr.items = items
        log('  nav link proxy %d: %s' % (i + 1, '%d links' % len(mine) if links[i::len(proxies)] else 'parked'))
    out = stage / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    if (proj.get('settings') or {}).get('runtimeNav'):
        # Colossal Caverns proof (2026-11-24): every game level runs with the UE navigation system OFF (WorldSettings bEnableNavigationSystem False,
        # NavigationSystemModuleConfig bStrictlyStatic True - all 134 _P levels) and reads the baked navmesh tiles directly. A cave built while the
        # game runs needs the navigation rebuilt then: here the system is switched on, not strictly static, and the 3 navmesh actors get
        # RuntimeGeneration = Dynamic (their baked tiles stay: the start area walks from the first frame). Game-untested.
        from p4kit import properties as PR
        n = 0
        for e in pkg.exports:
            nm, b = str(e['name']), e['body']
            if b.raw is not None or b.props is None:
                continue
            for q in b.props:
                if nm.endswith('WorldSettings') and q.name == 'bEnableNavigationSystem':
                    q.value = True; n += 1
                if nm.startswith('NavigationSystemModuleConfig') and q.name == 'bStrictlyStatic':
                    q.value = False; n += 1
            if nm.startswith('RecastNavMesh'):
                b.props = [q for q in b.props if q.name != 'RuntimeGeneration']
                b.props.insert(0, PR.Prop('RuntimeGeneration', 'EnumProperty', PR.NameValue('ERuntimeGenerationType::Dynamic'), enum_name='ERuntimeGenerationType'))
                n += 1
        log('  runtime navigation: %d settings changed (navigation system on, not strictly static, navmesh actors Dynamic)' % n)
    pkg.save(out)


def edit_player(slot: str, proj: dict, stage: Path, log):
    base = slot.rstrip('/').split('/')[-1]
    rel = 'Carrot4/Content/Carrot4/Maps/%s/Sublevels/%s_Player.umap' % (slot, base)
    src = config.LEGACY / rel
    if not src.exists():
        log('  note: no Player sublevel for this map')
        return
    pkg = Package.load(src).parse_exports()
    paths = _paths(pkg)
    tpl_loc = _vec_prop_template(paths, 'RelativeLocation', None)
    tpl_rot = _vec_prop_template(paths, 'RelativeRotation', None)
    starts = [e for e in proj['entities'] if e.get('marker') == 'player_start']
    if starts:
        s = starts[0]
        key = [k for k in paths if re.search(r'GAvatar[_0-9]*\.Sphere$', k)]
        if key:
            body = paths[key[0]]['body']
            _set_native(body, 'RelativeLocation', [s['pos'][0], s['pos'][1], s['pos'][2] + float((proj.get('offsets') or {}).get('startSphere', 115.0))], tpl_loc)   # the sphere is the avatar's root (default 115 cm above the feet; vanilla maps use floor + 10)
            _set_native(body, 'RelativeRotation', [0.0, float(s.get('yaw') or 0.0), 0.0], tpl_rot)
            log('  player start: (%.0f, %.0f, %.0f) yaw %.0f' % (s['pos'][0], s['pos'][1], s['pos'][2], s.get('yaw') or 0))
        else:
            log('  note: GAvatar2 not found in the Player sublevel')
    else:
        log('  warning: no player_start marker: the Captain keeps the vanilla start position')
    moved = 0
    if (proj.get('settings') or {}).get('keepDrone'):          # (user 2026-11-24 Colossal Caverns: "dont let colossal caves touch the drone in any way")
        log('  drone collision kept as the game has it (keepDrone)')
    else:
        for k, e in paths.items():
            if k.endswith('.SceneRoot') and ('Drone' in k) and e['body'].raw is None:
                # 9 km sideways, not 10 km down (2026-11-24 Colossal: straight below the cave they still gave the drone a floor to measure
                # from; user: "remove the drone collision pieces") - nothing of them anywhere near the level
                _set_native(e['body'], 'RelativeLocation', [900000.0, 900000.0, 0.0], tpl_loc); moved += 1
        log('  vanilla drone-collision actors removed from the level (9 km away): %d' % moved)
    out = stage / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    pkg.save(out)


def add_nav_links(slot: str, proj: dict, stage: Path, log):
    """waypoints (project navlinks) -> new off-mesh connections inside the map's baked navigation (every agent: Pikmin, treasure carriers ...).
    The game's maps use static navigation, so this is where links must go; the area of each link (Winged Pikmin flight, Oatchi jump,
    carry path ...) uses the id of that area class in THIS map's own table."""
    from . import navtiles as NT, objlinks as OL
    links = [l for l in proj.get('navlinks', []) if l.get('a') and l.get('b')]
    obj_add, obj_remove = ([], []) if (proj.get('build') or {}).get('objectPaths') is False else OL.project_links(proj, slot)
    if obj_add:
        log('  object paths: %d links for new / moved objects (climbing walls, bridges, boards ...)%s' % (len(obj_add), ', %d old ones switched off' % len(obj_remove) if obj_remove else ''))
    # the game's OWN paths the user moved or switched off (Pikmin paths mode): the original is switched off, a moved one is added again where it now is
    gle = [g for g in proj.get('gameLinkEdits') or [] if g.get('a0') and g.get('b0')]
    if gle:
        obj_remove = list(obj_remove) + [(tuple(map(float, g['a0'])), tuple(map(float, g['b0']))) for g in gle]
        obj_add = list(obj_add) + [{'a': tuple(map(float, g['a'])), 'b': tuple(map(float, g['b'])), 'area': g.get('area') or 'NavArea_Default', 'bidir': bool(g.get('bidir'))}
                                   for g in gle if not g.get('off')]
        log('  game paths: %d switched off, %d moved' % (sum(1 for g in gle if g.get('off')), sum(1 for g in gle if not g.get('off'))))
    decks, deck_links = ([], []) if (proj.get('build') or {}).get('objectPaths') is False else OL.project_decks(proj, slot)
    if decks:
        obj_add = list(obj_add) + deck_links
        log('  bridge decks: %d new bridge floor%s (closed until the bridge is built, like the game\'s own bridges)' % (len(decks), '' if len(decks) == 1 else 's'))
    stamps = [] if (proj.get('build') or {}).get('objectPaths') is False else OL.project_stamps(proj, slot)
    if stamps:
        log('  object floors: %d (pots, raw material piles, gates, bags ... bring their own floor; old places of moved / deleted ones back to normal)' % len(stamps))
    gsd = (proj.get('groundSculpt') or {}).get('d')               # Nintendo's ground pushed up / down (backend/groundsculpt.py): the floor follows
    if not links and not obj_add and not obj_remove and not decks and not stamps and not gsd:
        return {'links': 0}
    base = slot.rstrip('/').split('/')[-1]
    rel = 'Carrot4/Content/Carrot4/Maps/%s/%s_P.umap' % (slot, base)
    src = stage / rel if (stage / rel).exists() else config.LEGACY / rel
    pkg = Package.load(src).parse_exports()
    try:
        areas = NT.area_table(slot)
    except Exception as ex:
        raise RuntimeError('cannot read the navigation area table of %s: %s' % (slot, ex))
    want = [{'a': tuple(map(float, l['a'])), 'b': tuple(map(float, l['b'])), 'kind': l.get('type') or 'walk', 'bidir': bool(l.get('bidir')),
             'rad': float(l.get('snap', 30.0)), 'snapHeight': 50.0} for l in links]
    want += [{'a': tuple(l['a']), 'b': tuple(l['b']), 'area': l['area'], 'bidir': l['bidir'], 'rad': float(l.get('rad', 30.0)), 'snapHeight': 50.0} for l in obj_add]
    rep = {}
    for e in pkg.exports:
        nm = str(e['name'])
        if nm.startswith('RecastNavMesh') and e['body'].raw is None and len(e['body'].tail or b'') > 40:
            ids = areas.get(nm)
            if not ids:
                log('  waypoints: no area table for %s, skipped' % nm); continue
            tail = e['body'].tail
            if nm.endswith('-Pikmin'):                     # a link only joins the floor in its own 10 m tile or the one next to it (Detour): a longer one never connects
                import struct as _st
                o, tw = _st.unpack_from('<3f', tail, 12), _st.unpack_from('<f', tail, 24)[0]
                tix = lambda p: (math.floor((p[0] - o[0]) / tw), math.floor((-p[1] - o[2]) / tw))
                for l in {(tuple(l['a']), tuple(l['b'])): l for l in want if l.get('area') != 'NavArea_Off'}.values():     # a bridge's own long link: its deck floor carries the Pikmin now
                    ta, tb = tix(l['a']), tix(l['b'])
                    if max(abs(ta[0] - tb[0]), abs(ta[1] - tb[1])) > 1:
                        log('  WARNING: a Pikmin path of %.0f m (%s) is too long for the game: Pikmin walking by themselves will not use it - make the bridge shorter or let it rest on something in between'
                            % (math.dist(l['a'][:2], l['b'][:2]) / 100.0, 'a bridge' if l.get('area') == 'NavArea_Off' else 'a waypoint'))
            if gsd:
                from . import groundsculpt as GSB
                tail, gr = GSB.shift_nav(tail, proj['groundSculpt'])
                log('  ground -> %s: the floor follows the reshaped ground in %d tiles (%d points moved)' % (nm.split('-')[-1], gr['tiles'], gr['verts']))
            if obj_remove:
                tail, nrem = NT.remove_links(tail, obj_remove)
            if stamps:
                st = [{'rect': r[0], 'zmin': r[1], 'zmax': r[2], 'area': ids[x['area']], 'only': ids.get(x['only']) if x['only'] else None}
                      for x in stamps if x['area'] in ids and (not x['only'] or x['only'] in ids) for r in x['rects']]
                tail, sr = NT.stamp_areas(tail, st)
                log('  object floors -> %s: %d floor pieces changed in %d tiles' % (nm.split('-')[-1], sr['polys'], sr['tiles']))
            if decks:
                tail, fr = NT.add_floor(tail, decks, ids)
                log('  bridge decks -> %s: %d floor triangles in %d tiles' % (nm.split('-')[-1], fr['polys'], fr['tiles']))
            new, r = NT.add_links(tail, want, ids)
            e['body'].tail = new
            rep[nm] = r
            log('  waypoints -> %s: %d of %d links stored (%d tile copies)%s' % (nm.split('-')[-1], r['placed'], len(want), r['copies'],
                ('; NOT on this navigation: ' + ', '.join('#%d' % (i + 1) for i in r['missing'])) if r['missing'] else ''))
    out = stage / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    pkg.save(out)
    return {'links': len(want), 'agents': rep}


def persistent_additions(slot: str, levels, navdir, stage: Path, log):
    """tsuchi imports (backend/tsuchi.py): extra sublevels added to the map's list of sublevels, and navigation written into its navmesh actors.
    levels: game paths of the mod's levels ('/Game/Mods/<mod>/Maps/.../Cave003_F00_GameArea_Lit'); navdir: folder of <agent>.bin.
    A new sublevel = a copy of the map's LevelStreamingAlwaysLoaded entry with the mod's WorldAsset, and its reference appended to the World's
    native StreamingLevels list (the World's tail: PersistentLevel, ExtraReferencedObjects count + refs, StreamingLevels count + refs).
    The World lists none of its sublevel entries as preload dependencies (checked on Cave003_F00), so a new entry loads like the others."""
    import copy
    from p4kit import properties as PR
    base = slot.rstrip('/').split('/')[-1]
    rel = 'Carrot4/Content/Carrot4/Maps/%s/%s_P.umap' % (slot, base)
    src = stage / rel if (stage / rel).exists() else config.LEGACY / rel
    pkg = Package.load(src).parse_exports()
    out = {'levels': 0, 'nav': 0}
    if levels:
        idx = next((i for i, e in enumerate(pkg.exports, 1) if e['class'].endswith('.LevelStreamingAlwaysLoaded') and e['body'].raw is None), None)
        if not idx:
            raise RuntimeError('%s has no always-loaded sublevel entry to copy' % rel)
        like = pkg.exports[idx - 1]
        wi = like['outer']
        world = pkg.exports[wi - 1]
        if not world['class'].endswith('.World'):
            raise RuntimeError('the sublevel entry\'s outer is not the World (%s)' % world['class'])
        t = bytearray(world['body'].tail or b'')
        nero = struct.unpack_from('<i', t, 4)[0]
        pos = 8 + 4 * nero
        nsl = struct.unpack_from('<i', t, pos)[0]
        if len(t) != pos + 4 + 4 * nsl:
            raise RuntimeError('the World\'s sublevel list has an unexpected layout (%d bytes, %d sublevels)' % (len(t), nsl))
        refs = list(struct.unpack_from('<%di' % nsl, t, pos + 4))
        names = {e['name'] for e in pkg.exports}
        known = set()
        for r in refs:
            wa = next((p for p in pkg.exports[r - 1]['body'].props if p.name == 'WorldAsset'), None) if pkg.exports[r - 1]['body'].raw is None else None
            if wa is not None:
                known.add(str(getattr(wa.value, 'asset', '')))
        deps = [list(d) for d in pkg.preload_deps(idx)]
        for lp in levels:
            soft = lp + '.' + lp.rstrip('/').split('/')[-1]
            if soft in known:
                continue
            body = PR.ExportBody()                         # a copy of the entry's body (clone: p4kit names become plain text for the new export)
            body.props = clone(like['body'].props)
            body.guid_flag = clone(like['body'].guid_flag)
            body.tail = bytes(like['body'].tail or b'')
            wa = next(p for p in body.props if p.name == 'WorldAsset')
            wa.value = PR.SoftPath(soft, '')
            k = 0
            while 'LevelStreamingAlwaysLoaded_%d' % k in names:
                k += 1
            nm = 'LevelStreamingAlwaysLoaded_%d' % k
            names.add(nm)
            new = pkg.add_export(idx, like['class_index'], like['template_index'], wi, nm, like['flags'], body, deps)
            refs.append(new)
            out['levels'] += 1
            log('  sublevel added: %s' % lp)
        world['body'].tail = bytes(t[:pos]) + struct.pack('<i', len(refs)) + struct.pack('<%di' % len(refs), *refs)
        # the World must CREATE the new entries before it is serialized (it reads them from its sublevel list): without this the converter put
        # them after the World and the game read an empty slot - the Fortress level never loaded (2026-11-10, found in the built package)
        added = refs[nsl:]
        if added:
            wd = [list(x) for x in pkg.preload_deps(wi)]
            wd[1] += [r for r in added if r not in wd[1]]          # create-before-serialize
            world['deps'] = wd
            world['deps_changed'] = True
    if navdir and Path(navdir).exists():
        from .navbake import inspect_tail
        for e in pkg.exports:
            if str(e['name']).startswith('RecastNavMesh') and e['body'].raw is None:
                cfg = next((p for p in e['body'].props if p.name == 'NavDataConfig'), None)
                an = next((str(getattr(q.value, 'text', q.value)) for q in cfg.value.props if q.name == 'Name'), None) if cfg is not None else None
                f = Path(navdir) / ((an or '') + '.bin')
                if an and f.exists():
                    data = f.read_bytes()
                    chk = inspect_tail(data)
                    if not chk['ok']:
                        log('  navigation %s not used: %s' % (an, '; '.join(chk['why']))); continue
                    e['body'].tail = data
                    out['nav'] += 1
                    log('  navigation %s: %d tiles' % (an, chk['tiles']))
    o = stage / rel
    o.parent.mkdir(parents=True, exist_ok=True)
    pkg.save(o)
    return out
