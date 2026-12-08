"""Mod export pipeline: project -> game files -> container -> Ryujinx / release zip."""
import json, os, shutil, subprocess, sys, time, zipfile
from pathlib import Path
import numpy as np
from . import config, project as P, placements, geometry, levels_edit, treasures, enemies, gates, assetclone, tools_extra, texts, datatables, newcave, newarea, textures

BUILDS = config.BUILDS


def _pak_name(opts):
    if opts.get('pakName'):                     # a name that sorts after other table mods (e.g. 'ZPortedEnemies_47_P': proven 2026-10-20, the later pak wins)
        return opts['pakName']
    n = int(opts.get('pakIndex', 20))
    return 'Carrot4-Switch_%d_P' % n


def _free_pak_index(n, own_mod):
    """the first index >= n whose containers (n .. n+3: map, treasures, enemies, texts) no other installed mod uses
    (2026-11-14: the boss arena was bumped above apex-creatures to 44 / 47 - the same file names as p3-tropical-wilds-story and pikmin-3)"""
    import re
    used = set()
    try:
        for f in Path(config.RYUJINX_MODS).glob('*/romfs/Carrot4/Content/Paks/Carrot4-Switch_*_P.*'):
            if f.parts[-6] != own_mod:
                m = re.match(r'Carrot4-Switch_(\d+)_P\.', f.name)
                if m:
                    used.add(int(m.group(1)))
    except OSError:
        return n
    while any(n + k in used for k in range(4)):
        n += 1
    return n


def _run(cmd, log, cwd=None, env=None):
    log('$ ' + ' '.join(str(c) for c in cmd)[:200])
    p = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, capture_output=True, text=True)
    for line in (p.stdout + p.stderr).strip().splitlines()[-12:]:
        log('   ' + line)
    if p.returncode:
        raise RuntimeError('command failed (%d): %s' % (p.returncode, cmd[0]))
    return p


def drop_unchanged(stage, log=print, keep_if_none=True):
    """Leave out every staged asset that is byte-identical to the game's own copy (all of its .uasset / .uexp / .ubulk parts):
    the mod then carries only what it changes, and two mods that edit different files of one map no longer replace each other's.
    When nothing at all differs, everything is kept (an untouched edit still builds)."""
    groups = {}
    for f in stage.rglob('*'):
        if f.is_file() and f.suffix in ('.uasset', '.uexp', '.ubulk', '.umap'):
            groups.setdefault(f.with_suffix(''), []).append(f)
    same = []
    for stem, parts in groups.items():
        ok = True
        for f in parts:
            g = config.LEGACY / f.relative_to(stage)
            if not g.exists() or g.stat().st_size != f.stat().st_size or g.read_bytes() != f.read_bytes():
                ok = False
                break
        if ok:
            same.append(stem)
    if not same or (len(same) == len(groups) and keep_if_none):
        return {'dropped': 0, 'kept': len(groups)}
    for stem in same:
        for f in groups[stem]:
            f.unlink()
    log('  %d unchanged game file(s) left out, %d changed kept' % (len(same), len(groups) - len(same)))
    return {'dropped': len(same), 'kept': len(groups) - len(same)}


def _check_edit_target(proj):
    """a game-map edit must build into the map its objects come from"""
    slot = proj.get('slot') or {}
    if not slot.get('edit'):
        return
    srcs = {(e.get('props') or {}).get('_source', {}).get('map') for e in proj.get('entities', []) if (e.get('props') or {}).get('_source', {}).get('map')}
    if srcs and slot.get('map') not in srcs:
        raise RuntimeError('this project edits %s, but is set to build into %s - open it again (the editor sets it back) or use Edit a game map for the other map'
                           % (', '.join(sorted(srcs)), slot.get('map')))


def build(log, project: str, opts: dict):
    t0 = time.time()
    opts = dict(opts)
    proj = opts.pop('_proj', None) or P.load_json(project)         # a hack hands in a map whose shared lists it merged with its other maps
    _check_edit_target(proj)
    from . import messages                                       # the Messages tab (2026-11-16): texts, quests, table rows, area boxes
    proj = messages.prepare(proj, log) or proj
    from . import levelrules                                     # a goal challenge's own title / intro / counter texts (Rules tab)
    proj = levelrules.prepare(proj, log) or proj
    from . import modenemies
    mods = modenemies.used_mods(proj)
    if mods:                                                    # enemies / objects of installed mods: placed from their host, our containers above theirs
        modenemies.register()
        top = max(modenemies.pak_top(m) for m in mods)
        if int(opts.get('pakIndex', 20)) <= top:
            opts = dict(opts, pakIndex=_free_pak_index(top + 1, (opts.get('modName') or project).strip().replace(' ', '-')))
        log('uses mod(s) %s: keep them enabled in the emulator (models, sounds, code); this mod is numbered from %d so its changes win' % (', '.join(mods), int(opts['pakIndex'])))
    if not opts.get('pakName') and 'pakIndex' not in opts:       # 2026-11-21: the default 20..23 is shared by many editor mods - with two of them on,
        own = (opts.get('modName') or project).strip().replace(' ', '-')   # only one loads (Ryujinx: one copy per container name). Take the first
        n = _free_pak_index(20, own)                             # free block instead (the install replaces the old folder, nothing stale)
        if n != 20:
            log('containers 20..23 are used by another installed mod: this mod is numbered from %d' % n)
        opts = dict(opts, pakIndex=n)
    slot = proj.get('slot', {}).get('map')
    mod = (opts.get('modName') or project).strip().replace(' ', '-')
    out_root = BUILDS / mod
    stage = out_root / 'stage'
    if out_root.exists():
        shutil.rmtree(out_root)
    stage.mkdir(parents=True)
    log('building "%s" (replaces %s)' % (mod, slot or '— nothing chosen —'))
    if not config.LEGACY.exists():
        raise RuntimeError('legacy asset tree missing: ' + str(config.LEGACY))
    result = {'mod': mod, 'slot': slot, 'steps': {}}
    proj['_mod'] = geometry._safe(opts.get('modName') or project)     # the own textures' folder as geometry.build names it (textures.pre_cook)

    paks = out_root / mod / 'romfs/Carrot4/Content/Paks'
    paks.mkdir(parents=True)
    # 0') new enemy types (clones of existing enemies: class copy, stat row, name text)
    if proj.get('enemies'):
        log('[0/4] new enemies')
        result['steps']['enemies'] = enemies.export(dict(proj, build=dict(opts)), stage, paks, out_root / 'enemy_work', log)

    if proj.get('objectClones'):
        log('[0/4] new objects (own models)')
        result['steps']['objectClones'] = gates.export_models(dict(proj, build=dict(opts)), stage, out_root / 'objclone_work', log)

    if proj.get('staticClones'):
        log('[0/4] new objects (own static parts)')
        result['steps']['staticClones'] = gates.export_static(dict(proj, build=dict(opts)), stage, out_root / 'static_work', log)

    if any(((e.get('props') or {}).get('ambush') or {}).get('crush') for e in proj.get('entities', [])):
        from . import crush
        result['steps']['crush'] = crush.export(proj, stage, out_root / 'crush_work', log)

    if any((e.get('props') or {}).get('digHidden') or (e.get('props') or {}).get('digLook') == 'none' for e in proj.get('entities', [])):
        from . import placefx
        result['steps']['hiddenDigs'] = placefx.export_hidden_digs(proj, stage, out_root / 'dig_work', log)

    try:                                                     # the paint map the separate bomb-holes code mod reads (own ground only)
        from . import placefx
        result['steps']['bombHoles'] = placefx.export_bombhole_paint(proj, stage, out_root / 'dig_work', out_root / mod, log)
    except Exception as ex:
        log('  note: bomb-hole paint map not written (%s)' % ex)
    if any((e.get('props') or {}).get('buried') and (e.get('props') or {}).get('digLook') == 'ground' for e in proj.get('entities', [])):
        from . import placefx
        result['steps']['groundMounds'] = placefx.export_ground_mounds(proj, stage, out_root / 'dig_work', log)

    if proj.get('gates'):
        log('[0/4] new gates')
        result['steps']['gates'] = gates.export(dict(proj, build=dict(opts)), stage, out_root / 'gate_work', log)

    # 0) new treasure types (class copies, parameter rows, text pak)
    if proj.get('treasures'):
        log('[0/4] new treasures')
        result['steps']['treasures'] = treasures.export(dict(proj, build=dict(opts)), stage, paks, out_root / 'treasure_work', log)

    new_entry = bool(proj.get('newEntry')) and slot and 'Madori/Cave' in slot
    new_levels = newcave.levels_of(project, proj) if new_entry else []
    own_lv = (newcave.own_floor(new_levels, project) or newcave.assign([newcave.describe(project, proj)])[0]) if new_entry else None
    if new_entry:
        log('[0a] new level %s_%s (sublevel %d of %d) in its own slot, started from %s (the game\'s own level stays as it is)'
            % (own_lv['id'], own_lv['floor'], own_lv['index'] + 1, own_lv['count'], slot))
        result['steps']['newCaveWire'] = newcave.wire(project, proj, own_lv, new_levels, log)     # holes -> next sublevel, exits like sublevel 1's
        result['steps']['newCaveRows'] = newcave.clone_rows(new_levels, stage, log)
        nt = newcave.texts(new_levels)                 # every new level's name (each member of a hack writes all of them: same table rows)
        keys = {(t['table'], t['key']) for t in nt}
        proj['texts'] = [t for t in proj.get('texts', []) if (t['table'], t['key']) not in keys] + nt

    # a new OVERWORLD level in its own slot (newarea.py, user 2026-12-06): rows + names now, map files / scene after the map is built
    new_area = bool(slot) and newarea.is_new(proj)
    if new_area:
        log('[0a] new overworld level %s in its own slot, started from %s (the game\'s own area stays as it is)' % (newarea.new_id(proj), slot))
        result['steps']['newAreaRows'] = newarea.clone_rows(proj, slot, stage, log)
        nt = newarea.texts(proj, project)
        keys = {(t['table'], t['key']) for t in nt}
        proj['texts'] = [t for t in proj.get('texts', []) if (t['table'], t['key']) not in keys] + nt
        if proj.get('groundOwn') or (proj.get('groundSculpt') or {}).get('d'):
            log('  WARNING: Nintendo\'s ground models are shared with %s: hiding or pushing them here changes them in the game\'s %s too' % (slot.split('/')[-1], slot.split('/')[-1]))

    if proj.get('menuName') and slot and not new_entry and not new_area:
        base = slot.rstrip('/').split('/')[-1]
        if 'Madori/Cave' in slot:
            ent = {'table': 'MapName_RadarMap', 'key': base.split('_')[0], 'text': proj['menuName']}
        else:
            ent = {'table': 'MapName', 'key': base + '_00', 'text': proj['menuName']}
        proj['texts'] = [t for t in proj.get('texts', []) if not (t['table'] == ent['table'] and t['key'] == ent['key'])] + [ent]
    if proj.get('texts') and opts.get('collectTexts'):                # part of a hack: the hack writes the texts of all its maps into one pak
        result['texts'] = list(proj['texts'])
    elif proj.get('texts'):
        result['steps']['texts'] = texts.export(dict(proj, build=dict(opts)), paks, out_root / 'text_work', log)

    if not opts.get('collectTexts'):                                   # enemy names + treasure names + texts: one table each in the game
        from . import textmerge
        tm = textmerge.merge(paks, out_root / 'text_work', log)
        if tm:
            result['steps']['textMerge'] = tm

    if proj.get('modClassEdits'):                                     # values inside a mod enemy's own class (Life, AI, movement)
        result['steps']['modClassEdits'] = modenemies.export_class_edits(proj, stage, out_root / 'modcls_work', log)

    if proj.get('classTweaks'):                                       # values of an object TYPE (e.g. Pikmin needed to push a bag / box)
        from . import classtweaks
        log('[0a3] object type settings')
        result['steps']['classTweaks'] = classtweaks.export(proj, stage, out_root / 'tweak_work', log)

    if proj.get('assetClones'):
        log('[0a2] cloned assets')
        result['steps']['assetClones'] = assetclone.export(proj, stage, out_root / 'clone_work', log)

    if proj.get('dataEdits') or datatables.music_edits(proj) or datatables.radar_edits(proj) or proj.get('rules'):
        log('[0b] data table edits')
        result['steps']['dataEdits'] = datatables.apply(proj, stage, log)
        if (proj.get('rules') or {}).get('start') and (proj.get('slot') or {}).get('map'):
            from . import levelrules
            try:
                levelrules.apply_preset(proj['slot']['map'], proj, stage, log)
            except Exception as ex:
                log('  WARNING: start Pikmin not written (%s)' % ex)

    if proj.get('questEdits') or proj.get('questNew'):
        log('[0c] quests')
        from . import questdata
        result['steps']['quests'] = questdata.apply(proj, stage, log)

    if (proj.get('slot') or {}).get('dataOnly'):                    # a 'game changes only' project: quests, enemies, Pikmin, texts, tables - no map
        opts = dict(opts, skipGeometry=True, includeEntities=False)
        log('game changes only: no map is written')
    append = bool((proj.get('slot') or {}).get('append'))          # enemy / object added to a vanilla map: no terrain, no level edits
    edit = bool((proj.get('slot') or {}).get('edit'))              # a game map (or a mod) opened for editing: its own geometry stays
    if append:
        opts = dict(opts, skipGeometry=True)
        log('append mode: the placements are ADDED to %s, terrain and levels stay untouched' % slot)
    elif edit and proj.get('groundOwn'):                          # a game map with moldable ground (groundconvert.py): its own ground is built, the rest stays
        log('edit mode with moldable ground: your ground is built with Unreal into an extra sublevel; Nintendo\'s ground is hidden, every other part of %s stays' % slot)
    elif edit:
        opts = dict(opts, skipGeometry=True)
        log('edit mode: the placement lists of %s are rewritten from the project (untouched objects stay byte-identical); the map geometry stays the game\'s' % slot)
    else:
        from . import ground
        snapped = ground.snap(project, proj, log)           # spawn / exit / ship objects always stand on the floor
        for c in snapped:
            log('  snapped %s to the ground: z %s -> %s' % (c['name'], c['from'], c['to']))

        ground.apply_offsets(proj, log)                     # calibration offsets (pod / exit / start)
    from . import objlinks as _OL                           # S89: an own map's bridges / walls snap to its own ground, not to the game level whose slot it takes
    _OL.OWN_FLOOR.pop(slot, None)
    if slot and not append and not edit and not (proj.get('slot') or {}).get('dataOnly') and not proj.get('baseMap'):
        try:
            _OL.use_own_floor(slot, project, proj)
        except Exception as ex:
            log('  (own ground for bridge ends not read: %s)' % ex)

    # 1) placements
    if opts.get('includeEntities', True):
        log('[1/4] placements')
        result['steps']['placements'] = placements.write_map_placements(proj, stage, log)
        try:                                                 # every placed / moved object on the Pikmin floor? (2026-12-02, log line '[navmesh] ...')
            from . import navcheck
            result['steps']['navmesh'] = navcheck.report(proj, log)
        except Exception as ex:
            log('  [navmesh] not checked: %s' % ex)
    else:
        log('[1/4] placements skipped')

    # 2) terrain geometry + collision + level
    log('[2/4] terrain geometry')
    from . import geocache                                   # the last cooked ground / level when nothing it is made from changed (opts.fullBuild: always bake)
    gkey = None if opts.get('skipGeometry') else geocache.key(project, proj, opts)
    kept = geocache.restore(mod, gkey, stage, log) if gkey and not opts.get('fullBuild') else None
    if kept is not None:
        result['steps']['geometry'] = dict(kept.get('geometry') or {}, reused=True)
        if kept.get('radar') is not None:
            result['steps']['radar'] = kept['radar']
    else:
        if opts.get('fullBuild') and gkey:
            log('  full build: baking the ground and level again')
        before = geocache.snapshot(stage) if gkey else None
        result['steps']['geometry'] = geometry.build(log, project, proj, opts, stage, out_root)
        if not opts.get('skipGeometry') and not (proj.get('slot') or {}).get('edit'):
            result['steps']['radar'] = textures.radar(project, proj, slot, stage, out_root / 'ue', log)      # own map: its own radar picture (assets/radar.png)
        if gkey:
            try:
                geocache.store(mod, gkey, stage, before, {'geometry': result['steps']['geometry'], 'radar': result['steps'].get('radar')}, log)
            except Exception as ex:
                log('  note: the cooked ground / level could not be kept for the next build (%s)' % ex)

    # 2b) edits of the game's own levels (navigation bounds/links, player start, vanilla drone collision)
    conv = bool(edit and proj.get('groundOwn'))
    if conv and not opts.get('skipGeometry'):
        log('[2b/4] moldable ground: extra sublevel, new Pikmin floor, Nintendo\'s paths, Nintendo\'s ground hidden')
        from . import groundconvert
        lvl = (result['steps'].get('geometry') or {}).get('level')
        nd = out_root / 'nav'
        result['steps']['groundOwn'] = {'sublevel': levels_edit.persistent_additions(slot, [lvl] if lvl else [], nd if nd.exists() else None, stage, log)}
        result['steps']['groundOwn']['paths'] = groundconvert.carry_game_links(proj, slot, stage, log)
        result['steps']['groundOwn']['hidden'] = groundconvert.sink(proj, slot, stage, log)
    elif slot and ('Madori/Cave' in slot or 'Main/Area' in slot or 'Madori/Ddb' in slot) and not opts.get('skipGeometry'):   # + battle arenas (2026-11-22)
        log('[2b/4] level edits (persistent + player)')
        levels_edit.edit_persistent(slot, proj, stage, log)
        if 'Madori/Ddb' not in slot:                             # a battle arena's players start at the Onions (no player level edit)
            levels_edit.edit_player(slot, proj, stage, log)

    # 2b-rules) the Rules tab (2026-11-16): time limit / rival strength into the map's game-rule actor (any slot: caves, areas, battles, edits)
    if slot and (proj.get('rules') or {}):
        from . import levelrules
        try:
            levelrules.apply_persistent(slot, proj, stage, log)
        except Exception as ex:
            log('  WARNING: rules not written into the level (%s)' % ex)

    # 2b-theme) the level theme (Cave tiles tab, 2026-11-17): the cave's light / sky / fog scene (EnvParamScene) in the persistent level
    if slot and (proj.get('settings') or {}).get('levelTheme'):
        from . import cavetiles
        try:
            result['steps']['levelTheme'] = cavetiles.apply_level_theme(slot, proj, stage, log)
        except Exception as ex:
            log('  WARNING: level theme not written (%s)' % ex)

    # 2b-picture) the cave's menu picture from the Rules tab (assets/cavepic.png)
    if slot and (proj.get('rules') or {}).get('picture') and P.file_path(project, 'assets/cavepic.png').exists():
        try:
            result['steps']['cavePicture'] = textures.cave_picture(project, proj, slot, stage, out_root / 'ue', log)
        except Exception as ex:
            log('  WARNING: cave picture not built (%s)' % ex)

    # 2b') decoration pieces of a game map (plants, background, effects) moved / removed
    if slot and proj.get('levelEdits'):
        log('[2b/4] map pieces')
        from . import levelparts
        result['steps']['levelParts'] = levelparts.apply(proj, stage, log)

    # 2b-ground) Nintendo's ground pushed up / down with the Terrain brush (backend/groundsculpt.py; user 2026-12-06): the game's ground models
    # and walking collision of this map, changed in place (the navigation follows in the waypoints step)
    if slot and not proj.get('groundOwn') and ((proj.get('groundSculpt') or {}).get('d')):
        log('[2b/4] ground (Terrain on Nintendo\'s ground)')
        from . import groundsculpt
        result['steps']['ground'] = groundsculpt.build_step(proj, slot, stage, log)

    # 2b'') a map imported from a tsuchi mod (backend/tsuchi.py): its files, its own sublevels and its navigation (before the waypoints, which
    # add their links into that navigation)
    if slot and proj.get('tsuchi'):
        log('[2b/4] the tsuchi mod\'s level, files and walking map')
        from . import tsuchi
        result['steps']['tsuchi'] = tsuchi.build_step(proj, slot, stage, log)

    # 2c) waypoints: new links inside the map's baked navigation (walk / Winged Pikmin flight / Oatchi / carry ...) + the floor objects bring;
    # every export of a game map (user 2026-10-22: "always update the navmesh when exporting")
    if slot and ('Madori/' in slot or 'Main/Area' in slot):
        log('[2c/4] waypoints')
        result['steps']['waypoints'] = levels_edit.add_nav_links(slot, proj, stage, log)

    # 2d) an edit in ANOTHER game map's place (mapswap.py, user 2026-12-08): its built files move, renamed, into that map's folder
    from . import mapswap
    if slot and mapswap.into(proj) and not proj.get('newEntry'):
        result['steps']['swap'] = mapswap.build_step(slot, proj, stage, log)
        result['slot'] = mapswap.into(proj)                # the slot it takes is the other map's (saves reset that one)
    if new_entry:
        result['steps']['newCave'] = newcave.relocate(slot, proj, stage, log, own_lv['floor'])
        own = own_lv
        newcave.write_scenes(own, stage, log)
        newcave.write_list([own], out_root / mod, mod, log)
        result['steps']['newCave']['entrance'] = newcave.add_entrances(new_levels, stage, log)
        result['steps']['newCave']['area'] = own.get('area')
        result['slot'] = 'Madori/Cave/%s/%s_%s' % (own['id'], own['id'], own['floor'])      # the slot it takes is its own (saves reset that one, not the source's)
    if new_area:
        result['steps']['newArea'] = newarea.relocate(slot, proj, stage, log)
        newarea.write_scene(proj, slot, stage, log)
        newarea.write_list(proj, out_root / mod, mod, log)
        result['steps']['newArea']['entrance'] = newarea.add_entrance(proj, project, stage, log)
        result['slot'] = 'Main/Area/' + newarea.new_id(proj)
    # 2e) Dandori Challenge / arena redirects of the mod (redirects.py, 2026-12-08): their scene files go into the mod's first map
    if proj.get('_sceneRedirects'):
        from . import redirects
        result['steps']['redirects'] = redirects.write(proj['_sceneRedirects'], stage, log)

    # 3) pack into the game's container format
    log('[3/4] packing (retoc)')
    in_hack = bool(opts.get('collectTexts'))           # part of a hack: an untouched map adds nothing (its game files would hide another map's changes)
    result['steps']['unchanged'] = drop_unchanged(stage, log, keep_if_none=not in_hack)
    files = [p for p in stage.rglob('*') if p.is_file()]
    if not files and in_hack:
        log('  nothing in this map differs from the game: it adds no files')
        result['steps']['pack'] = {'files': 0}
    elif not files:
        raise RuntimeError('nothing to pack')
    else:
        pak = _pak_name(opts)
        _run([config.RETOC, 'to-zen', '--version', 'UE4_26', stage, paks / (pak + '.utoc')], log)
        from . import madewith
        madewith.mark_pak(paks, pak, log)                  # "Made with OnionWorks" in the container's .pak (user 2026-12-08)
        libs = (result['steps'].get('tsuchi') or {}).get('shaderLibs')
        if libs:                                           # a tsuchi mod's own shaders: into the game's Global library, in a pak of their own
            from . import tsuchi
            result['steps']['shaders'] = tsuchi.pack_shaders(libs, paks, pak, log)
        result['steps']['pack'] = {'files': len(files), 'container': pak, 'size': sum(p.stat().st_size for p in paks.iterdir())}
        log('  container %s: %d assets, %.1f MB' % (pak, len(files), result['steps']['pack']['size'] / 1048576))
    (out_root / mod / 'BUILD-INFO.json').write_text(json.dumps({'project': project, 'slot': slot, 'built': time.strftime('%F %T'), 'game': config.GAME_VERSION,
                                                              'version': (opts.get('version') or '1.0')}, indent=1))

    info = json.loads((out_root / mod / 'BUILD-INFO.json').read_text())          # credit stays in the (never shipped) build info: mods ship without credit.json
    info['credit'] = tools_extra.credit_info(proj, mod, (opts.get('version') or '1.0'))
    (out_root / mod / 'BUILD-INFO.json').write_text(json.dumps(info, indent=1))

    # 3b) 'Test this level' of a map on its own (not in a mod): the level the game jumps to + the test-level code extra, as hacks.build does
    # (2026-12-06: the user's test of a single map installed only its romfs - no code, so no Test button on the title)
    if opts.get('testMap') and slot and not (proj.get('slot') or {}).get('dataOnly'):
        try:
            import re
            from . import levelrules as LR, extras as XT
            _, tscene = LR.level_ident(proj, (proj.get('slot') or {}).get('map') or slot)
            tfile = out_root / mod / 'romfs' / 'testlevel' / 'level.txt'
            tfile.parent.mkdir(parents=True, exist_ok=True)
            ttitle = re.sub(r'[^ -~]', '', proj.get('menuName') or project)[:40]
            # line 3 'tools': the Test window's 'Test tools in the game' (test-level.cpp: hold L + R, press Minus; 2026-12-07)
            tfile.write_text('%s\n%s\n%s' % (tscene, ttitle, 'tools\n' if opts.get('testTools') else ''))
            if opts.get('testTools'):
                log('  test tools: in the game hold L + R and press Minus (fly, landing spots, floors, restart, grow Oatchi, reset the map save)')
            xc = XT.build_code({'extras': {'test-level': True}}, mod, out_root / mod, log)
            result['testLevel'] = {'scene': tscene, 'title': ttitle, 'code': xc}
            log('  test: the title screen\'s main button will say "Test: %s"; after your save loads you go to %s' % (ttitle, tscene))
            try:                                       # the test save E (backend/testsave.py; user 2026-12-06)
                from . import testsave
                result['testSave'] = testsave.build((out_root / mod), {'oatchi': opts.get('testOatchi')}, log)
            except Exception as ex2:
                log('  WARNING: no test save E (%s) - the test loads the save you pick' % ex2)
        except Exception as ex:
            log('  WARNING: the test-level code was not added (%s) - the game will not jump to the level by itself' % ex)

    # 4) install / release
    log('[4/4] output')
    folder = out_root / mod
    if opts.get('install', True):
        from . import install as INS                         # Ryujinx, another emulator, any folder or a Switch SD card (Help > Setup)
        dst = INS.install(folder, mod, log)
        if dst:
            result['installed'] = dst
            result['target'] = INS.target()
            base = (slot or '').rstrip('/').split('/')[-1]
            if not slot or result.get('testSave'):           # a test with save E: the player's saves are not used
                pass
            elif not INS.target()['savesReset']:
                log('  NOTE: the game only reads new placements on a map your save has not visited yet (it remembers what each map generated). '
                    'The editor resets that only in emulator saves, not for %s: use a save that has not entered %s yet.' % (INS.name(), base))
            elif (append or edit) and not opts.get('resetGen'):
                log('  NOTE: the game only reads the new placement when %s has no saved generation (save slot gen/%s_P.sav). Use a save that has not entered this area yet, '
                    'or close %s and build with option resetGen (backs the file up first; the area then regenerates).' % (base, base, INS.name()))
            else:
                try:                                                 # the game reloads what the map generated last time (save gen/<Map>_P.sav) instead of our placement files
                    from . import saves
                    result['genReset'] = saves.reset_map_generation(base, log)
                except Exception as ex:
                    log('  note: could not reset the saved map generation: %s' % ex)
    if opts.get('release', False):
        rel = out_root / (mod + '-v' + str((opts.get('version') or '1.0')) + '.zip')
        with zipfile.ZipFile(rel, 'w', zipfile.ZIP_DEFLATED) as z:
            from . import madewith
            z.comment = madewith.text().encode()           # "Made with OnionWorks ..." (user 2026-12-08)
            for f in sorted(folder.rglob('*')):
                if f.is_file() and f.name not in ('BUILD-INFO.json', '.DS_Store'):
                    z.write(f, str(Path(mod) / f.relative_to(folder)))
        dst = config.RELEASE / 'map-mods'                 # release zips live in the modkit release folder on the SSD
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rel, dst / rel.name)
        result['release'] = str(dst / rel.name)
        log('  release zip: ' + str(dst / rel.name))
    log('done in %.1f s' % (time.time() - t0))
    result['folder'] = str(folder)
    return result
