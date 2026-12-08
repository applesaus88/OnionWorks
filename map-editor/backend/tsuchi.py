"""tsuchi mods -> editor projects (user 2026-11-10: "can we translate something that is imported from tsuchi and convert it into the way the editor
can use it. Since the editor is much more practical than tsuchi").

A tsuchi mod (romfs/tsuchi/mods/<id>/: mod.json, maps/<Map>.json, maps/<Map>.nav, <name>_P.utoc/.ucas/.pak, made with Kadan) does not ship changed
game files: the tsuchi loader (a code mod) applies its instructions while the game runs. This module turns each instruction into the editor's own
data, so the result is an ordinary project of the game map that builds into a NORMAL mod (no tsuchi needed):

  mod.json maps[].placement_changes  {game AP file: {remove: [DebugUniqueId], move: {DebugUniqueId: {location, rotation, scale}}}}
                                      -> those game objects removed / moved in the project (matched by GenerateInfo.DebugUniqueId)
  mod.json maps[].placements          the mod's own placement files -> its objects added to the project (kept as the mod made them)
  maps/<Map>.json levels.<L>.remove   scenery actors of the game's level L -> levelEdits {removed: true}
  maps/<Map>.json levels.<L>.set      {actor: {"Component.Property": value}} -> levelEdits {props}
  maps/<Map>.json levels.<L>.move     (if present) {actor: {location, rotation, scale}} -> levelEdits {loc, rot, scale}
  mod.json maps[].levels              the mod's own sublevels -> proj.tsuchi.levels: added to the map's list of sublevels by the build
  mod.json maps[].navigation          P4MNAVM1 file = per navmesh actor the serialised Recast data -> nav/<agent>.bin, written into the map's navmesh
                                      actors by the build (the same data the editor's own bake writes)
  the container's files                -> imported/<time>/ in the project, copied into the build (models, materials, the mod's level, BuiltData)
"""
import json, re, shutil, struct, tempfile, time, zipfile
from pathlib import Path
from . import config, modimport as M, placements as PL, project as PRJ


# ---------------------------------------------------------------- finding the mod
def _root(src: Path):
    """(folder that holds tsuchi/mods/<id>/mod.json, temp folder to remove or None) for a folder or a zip"""
    if src.is_file() and src.suffix.lower() == '.zip':
        tmp = Path(tempfile.mkdtemp(prefix='tsuchi-'))
        with zipfile.ZipFile(src) as z:
            for m in z.namelist():
                if m.startswith('/') or '..' in Path(m).parts:
                    raise ValueError('unsafe path in zip: ' + m)
            z.extractall(tmp)
        return tmp, tmp
    return src, None


def find_mods(src: Path):
    """[(mod folder, mod.json dict)] of every tsuchi mod inside src (folder); [] when it is not a tsuchi mod"""
    out = []
    for mj in sorted(src.rglob('mod.json')):
        if mj.parent.parent.name == 'mods' and mj.parent.parent.parent.name == 'tsuchi':
            try:
                out.append((mj.parent, json.loads(mj.read_text())))
            except ValueError:
                pass
    return out


def is_tsuchi(path) -> bool:
    src = Path(path).expanduser()
    if src.is_file() and src.suffix.lower() == '.zip':
        try:
            with zipfile.ZipFile(src) as z:
                return any(re.search(r'(^|/)tsuchi/mods/[^/]+/mod\.json$', n) for n in z.namelist())
        except zipfile.BadZipFile:
            return False
    return src.is_dir() and bool(find_mods(src))


def _map_id(game_path):
    """'/Game/Carrot4/Maps/Madori/Cave/Cave003/Cave003_F00/Cave003_F00_P' -> 'Madori/Cave/Cave003/Cave003_F00'"""
    m = re.match(r'/Game/Carrot4/Maps/(.+)/[^/]+_P$', game_path)
    return m.group(1) if m else None


def scan(path, log=print):
    """the maps a tsuchi mod changes, in the format of modimport.scan_mod"""
    src = Path(path).expanduser()
    root, tmp = _root(src)
    try:
        maps, mods = [], []
        for folder, mj in find_mods(root):
            mods.append({'id': mj.get('id'), 'name': mj.get('name'), 'version': mj.get('version')})
            for m in mj.get('maps') or []:
                mid = _map_id(m.get('map', ''))
                if mid:
                    maps.append({'id': mid, 'ap': [Path(p).name for p in (m.get('placements') or [])] + [Path(k).name for k in (m.get('placement_changes') or {})],
                                 'level': bool(m.get('levels')), 'tsuchi': mj.get('id')})
        names = {m['id']: m['name'] for m in M.gameindex.list_maps()}
        for m in maps:
            m['name'] = names.get(m['id'], m['id'].split('/')[-1])
        log('  tsuchi mod%s: %s' % ('' if len(mods) == 1 else 's', ', '.join('%s %s' % (x['name'], x['version'] or '') for x in mods)))
        return {'path': str(src), 'maps': maps, 'otherAssets': 0, 'tsuchi': mods}
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- the navigation file
def read_nav(data: bytes):
    """P4MNAVM1 -> (map path, {navmesh actor name: serialised navmesh data})"""
    if data[:8] != b'P4MNAVM1':
        raise ValueError('not a tsuchi navigation file')
    ver = struct.unpack_from('<I', data, 8)[0]
    pos = 12
    n = struct.unpack_from('<H', data, pos)[0]; pos += 2
    mpath = data[pos:pos + n].decode('utf-8', 'replace'); pos += n
    count = struct.unpack_from('<I', data, pos)[0]; pos += 4
    out = {}
    for _ in range(count):
        n = struct.unpack_from('<H', data, pos)[0]; pos += 2
        name = data[pos:pos + n].decode('utf-8', 'replace'); pos += n
        size = struct.unpack_from('<I', data, pos)[0]; pos += 4
        blob = data[pos:pos + size]; pos += size
        # the block = u32 0 + the navmesh actor's serialised data (u32 version 13, u32 size, tiles ...), as the game file holds it after the actor's
        # properties (checked on Fortress of Festivity: block 42196 bytes, size field 42188)
        if blob[:4] == b'\0\0\0\0' and blob[4:8] == struct.pack('<I', 13):
            blob = blob[4:]
        out[name] = blob
    if pos != len(data):
        raise ValueError('tsuchi navigation file v%d: %d bytes left over' % (ver, len(data) - pos))
    return mpath, out


# ---------------------------------------------------------------- import
def _uid(item):
    gi = PL._prop(item, 'GenerateInfo').value
    return str(PL._prop(gi, 'DebugUniqueId').value)


def import_map(name, path, map_id, log=print):
    """new editor project: the game map with the tsuchi mod's changes applied as editor data"""
    src = Path(path).expanduser()
    root, tmp = _root(src)
    try:
        hit = None
        for folder, mj in find_mods(root):
            for m in mj.get('maps') or []:
                if _map_id(m.get('map', '')) == map_id:
                    hit = (folder, mj, m)
        if not hit:
            raise ValueError('the tsuchi mod does not change ' + map_id)
        folder, mj, mm = hit
        log('tsuchi mod "%s" %s: %s' % (mj.get('name'), mj.get('version') or '', map_id))
        prog = getattr(log, 'progress', None) or (lambda pct, step: None)
        # 1) the game map as an editable project (every object, written back exactly when untouched)
        prog(3, 'reading the game map')
        M.open_game_map(name, map_id, log)
        proj = PRJ.load_json(name)
        pdir = config.project_dir(name)
        stamp = time.strftime('%Y%m%d-%H%M%S')
        files = pdir / 'imported' / stamp
        # 2) the mod's files (models, materials, its own level, placements, BuiltData), converted to the editor's plain files
        M._unpack(folder, files, log)
        if M.UNPACK_FAILED:
            raise RuntimeError('%d of the mod\'s files could not be converted (%s ...): import again (another import or build running at the same time '
                               'can cause this)' % (len(M.UNPACK_FAILED), ', '.join(M.UNPACK_FAILED[:3])))
        from . import shaderstore                         # its own shaders (if any) also kept outside the project (work folder/shaders/<mod>)
        shaderstore.save(files, mj.get('id') or folder.name, mj.get('name'), mj.get('version'), log)
        prog(88, 'applying the mod\'s changes')
        # 3) game objects removed / moved
        by_file = {}
        for e in proj['entities']:
            s = (e.get('props') or {}).get('_source') or {}
            if s.get('file') and s.get('index') is not None:
                by_file.setdefault(s['file'], []).append(e)
        removed, moved, missing = 0, 0, []
        drop = set()
        for gp, ch in (mm.get('placement_changes') or {}).items():
            stem = Path(gp).name
            ents = by_file.get(stem, [])
            if not ents:
                missing.append(stem); continue
            items = PL._gen_list_prop(PL._load(config.LEGACY / ('Carrot4/Content/Carrot4/Maps/%s/ActorPlacementInfo/%s.uasset' % (map_id, stem)))).value.items
            by_uid = {}
            for e in ents:
                i = e['props']['_source']['index']
                if 0 <= i < len(items):
                    by_uid[_uid(items[i])] = e
            for uid in ch.get('remove') or []:
                e = by_uid.get(str(uid))
                if e:
                    drop.add(id(e)); removed += 1
                else:
                    missing.append('%s #%s' % (stem, uid))
            for uid, t in (ch.get('move') or {}).items():
                e = by_uid.get(str(uid))
                if not e:
                    missing.append('%s #%s' % (stem, uid)); continue
                if t.get('location'):
                    e['pos'] = [float(v) for v in t['location']]
                if t.get('rotation'):
                    p, y, r = (float(v) for v in t['rotation'])
                    e['yaw'] = round(y, 3)
                    if abs(p) > 0.05 or abs(r) > 0.05:
                        e['tilt'] = [round(p, 3), round(r, 3)]
                    else:
                        e.pop('tilt', None)
                if t.get('scale'):
                    e['scale'] = [float(v) for v in t['scale']]
                moved += 1
        proj['entities'] = [e for e in proj['entities'] if id(e) not in drop]
        log('  game objects: %d removed, %d moved' % (removed, moved))
        for m_ in missing[:8]:
            log('  note: not found in the game map: %s' % m_)
        # 4) the mod's own placements -> objects of the project (kept as the mod made them: their source is the imported file)
        added = 0
        for gp in mm.get('placements') or []:
            rel = 'Carrot4/Content/' + gp[len('/Game/'):] + '.uasset' if gp.startswith('/Game/') else None
            f = files / rel if rel else None
            if not f or not f.exists():
                log('  note: placement file %s not in the mod' % gp); continue
            prel = f.relative_to(pdir).as_posix()
            ents = M._entities_from_files({f.stem: (f, (lambda r: lambda i: {'path': r, 'index': i, 'map': map_id})(prel))}, map_id, name, log)
            for e in ents:
                e['id'] = 'ts_' + e['id']
                e['props']['tsuchi'] = mj.get('id')
            proj['entities'] += ents
            added += len(ents)
        log('  the mod\'s own objects: %d' % added)
        # 5) scenery / level actors
        edits = [x for x in proj.get('levelEdits') or []]
        ch = {}
        if mm.get('changes') and (folder / mm['changes']).exists():
            ch = json.loads((folder / mm['changes']).read_text())
        nrem = nset = nmov = 0
        for level, lc in (ch.get('levels') or {}).items():
            for actor in lc.get('remove') or []:
                edits.append({'level': level, 'actor': actor, 'removed': True}); nrem += 1
            for actor, props in (lc.get('set') or {}).items():
                edits.append({'level': level, 'actor': actor, 'props': props}); nset += 1
            for actor, t in (lc.get('move') or {}).items():
                ed = {'level': level, 'actor': actor}
                if t.get('location'): ed['loc'] = [float(v) for v in t['location']]
                if t.get('rotation'): ed['rot'] = [float(v) for v in t['rotation']]
                if t.get('scale'): ed['scale'] = [float(v) for v in t['scale']]
                edits.append(ed); nmov += 1
            other = [k for k in lc if k not in ('remove', 'set', 'move')]
            if other:
                log('  note: level %s: tsuchi instructions the editor does not know yet: %s' % (level, ', '.join(other)))
        proj['levelEdits'] = edits
        log('  scenery: %d pieces removed, %d moved, %d settings' % (nrem, nmov, nset))
        prog(95, 'the walking map')
        # 6) navigation
        nav_rel = None
        if mm.get('navigation') and (folder / mm['navigation']).exists():
            mpath, navs = read_nav((folder / mm['navigation']).read_bytes())
            nd = files / 'nav'
            nd.mkdir(parents=True, exist_ok=True)
            for actor, data in navs.items():
                agent = actor.split('-', 1)[1] if '-' in actor else actor
                (nd / (agent + '.bin')).write_bytes(data)
            nav_rel = nd.relative_to(pdir).as_posix()
            log('  walking map: %d navmesh%s (%s)' % (len(navs), '' if len(navs) == 1 else 'es', ', '.join(sorted(navs))))
        # 7) what the build adds: the mod's files, its sublevels, the navigation
        proj['tsuchi'] = {'mod': mj.get('id'), 'name': mj.get('name'), 'version': mj.get('version'), 'files': files.relative_to(pdir).as_posix(),
                          'levels': list(mm.get('levels') or []), 'nav': nav_rel, 'placements': list(mm.get('placements') or []), 'at': time.strftime('%F %T')}
        proj['importedFrom'] = {'path': str(src), 'at': time.strftime('%F %T'), 'files': [], 'tsuchi': mj.get('id')}
        PRJ.save_json(name, proj)
        log('project "%s" from the tsuchi mod %s: %d objects; builds as a normal mod (no tsuchi needed)' % (name, mj.get('name'), len(proj['entities'])))
        return {'name': name, 'entities': len(proj['entities'])}
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- build
def build_step(proj, slot, stage: Path, log):
    """copy the mod's files into the build, add its sublevels to the map, write its navigation (before the waypoints step)"""
    ts = proj.get('tsuchi') or {}
    if not ts or not slot:
        return {}
    pdir = config.project_dir(proj['name'])
    files = pdir / ts['files']
    own_placements = {('Carrot4/Content/' + p[len('/Game/'):]) for p in ts.get('placements') or [] if p.startswith('/Game/')}
    n = 0
    libs = []
    for f in files.rglob('*'):
        if not f.is_file() or f.parent.name == 'nav' and f.suffix == '.bin':
            continue
        if f.suffix == '.ushaderbytecode':
            libs.append(str(f))                           # the mod's shaders: merged into the game's Global library after packing (pack_shaders)
            continue
        rel = f.relative_to(files)
        r = rel.as_posix()
        if r.rsplit('.', 1)[0] in own_placements or r.endswith('_Placements.uasset') or r.endswith('_Placements.uexp'):
            continue                                      # the mod's placements are now the project's objects (written into the game's lists)
        dst = stage / rel
        if dst.exists():
            continue                                      # a file the editor wrote itself wins (edited level, placements)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        n += 1
    log('  tsuchi mod %s: %d of its files added' % (ts.get('name') or ts.get('mod'), n))
    if not libs:                                          # the project's copy is gone: the saved shaders of this mod (backend/shaderstore.py)
        from . import shaderstore
        libs = shaderstore.libraries(ts.get('mod'))
        if libs:
            log('  the mod\'s shaders: from the saved shaders (%s)' % ', '.join(Path(x).name for x in libs))
    from . import levels_edit
    nav = pdir / ts['nav'] if ts.get('nav') else None
    r = levels_edit.persistent_additions(slot, ts.get('levels') or [], nav, stage, log)
    return dict(r, files=n, shaderLibs=libs)


GLOBAL_LIB = 'Carrot4/Content/ShaderArchive-Global-GLSL_SWITCH.ushaderbytecode'


def pack_shaders(libs, paks: Path, pak: str, log):
    """the mod's own shader libraries -> merged into a copy of the game's Global library, in a .pak of its own next to the mod's container
    (Carrot4-Switch-Shaders_<n>_P.pak): the game opens Global at start and finds the mod's shader maps there - no tsuchi, no code.
    Only one mod can replace Global: two converted mods with their own shaders need one build together (a hack)."""
    import subprocess
    from . import shaderlib, treasures
    data = subprocess.run([str(config.REPAK), 'get', str(treasures.GAME_PAK), GLOBAL_LIB], capture_output=True).stdout
    if not data:
        raise RuntimeError('the game\'s Global shader library was not found in %s' % treasures.GAME_PAK)
    total = 0
    for lib in libs:
        if not Path(lib).name.endswith('-GLSL_SWITCH.ushaderbytecode'):
            log('  shader library %s is not for the Switch: left out' % Path(lib).name); continue
        data, n = shaderlib.merge(data, Path(lib).read_bytes())
        total += n
        log('  shaders of %s: %d shader maps merged into the game\'s Global library' % (Path(lib).name, n))
    tmp = Path(tempfile.mkdtemp(prefix='shaders-'))
    try:
        out = tmp / GLOBAL_LIB
        out.parent.mkdir(parents=True)
        out.write_bytes(data)
        name = pak.replace('Carrot4-Switch_', 'Carrot4-Switch-Shaders_', 1) if pak.startswith('Carrot4-Switch_') else pak + '-Shaders'
        dst = paks / (name + '.pak')
        subprocess.run([str(config.REPAK), 'pack', '--version', 'V11', str(tmp), str(dst)], check=True, capture_output=True)
        log('  %s: the game\'s Global shaders + the mod\'s (%.1f MB)' % (dst.name, dst.stat().st_size / 1048576))
        return {'pak': dst.name, 'maps': total}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
