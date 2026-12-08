"""Logic check of a project before a build: links that only work in pairs and names that must exist.
  - switch ids (switches / doors / conveyors / fans / water boxes): at least two objects share an id
  - warp ids (tunnels, pup tunnels, warp carry): exactly two ends
  - enemy paths: some enemy uses the path's name; enemies that follow a path name find it
  - quests: names in parent / begin / end lists exist; new quests are started by something
  - drops / spawners: the object class exists in the game or in the project
Every message: {level: error|warn|info, text, entity?}"""
from . import params as PA, placements as PL, ddtlayout as DL, gameindex


def _fields(project, e):
    try:
        d = PA.describe(project, e)
    except Exception:
        return {}
    out = {}
    for b in d['blocks']:
        for f in b['fields']:
            if f.get('label'):
                out.setdefault(f['label'], f['edited'] if f.get('edited') is not None else f['value'])
    return out


def _exists(cls):
    from . import config
    return (config.ASSETS_JSON / (cls.split('.')[0].replace('/Game/', 'Carrot4/Content/') + '.uasset.json')).exists()


_vg_cache = {}


def _vanilla_groups(proj):
    """{('switch' | 'warp', id): number of objects with that id in the game's own placements of this map (the part this project holds)}"""
    mp = (proj.get('slot') or {}).get('map') if (proj.get('slot') or {}).get('edit') else None
    if not mp:
        return {}
    key = (mp, tuple(sorted((proj.get('slot') or {}).get('files') or [])))
    if key in _vg_cache:
        return _vg_cache[key]
    from . import connections as CN
    own = set((proj.get('slot') or {}).get('files') or [])
    out = {}
    for p in gameindex.load_placements(mp):
        if not CN.LINKABLE.search(p['cls']):
            continue
        suf = p['file'].split('_P_', 1)[1] if '_P_' in p['file'] else p['file']
        if own and suf not in own:
            continue
        f = CN._fields(None, {'kind': 'game', 'cls': p['cls'], 'props': {'_source': {'map': mp, 'file': p['file'], 'index': p['index']}}})
        for kind in ('switch', 'warp'):
            v = (f.get(kind) or {}).get('value')
            if v not in (None, '', 'None', 'null'):
                out[(kind, str(v))] = out.get((kind, str(v)), 0) + 1
    _vg_cache[key] = out
    return out


def _moved(e):
    o = (e.get('props') or {}).get('_orig')
    return not o or any(abs(float(a) - float(b)) > 0.5 for a, b in zip(list(e['pos']) + [e.get('yaw') or 0], list(o['pos']) + [o.get('yaw') or 0]))


def _nm(e):
    """S190 the object's name for a 12-year-old: a game object named after its class (GCirculatorLean) gets its editor name (Fan (tilted))"""
    n = (e or {}).get('name') or ''
    short = ((e or {}).get('cls') or '').split('.')[-1].replace('_C', '')
    if short and (not n or n == short or n == short.lstrip('G')):
        try:
            from . import library
            return library.display_name(short, (e or {}).get('category') or '') or n
        except Exception:
            return n
    return n


def check(project, proj):
    msgs = []
    ents = [e for e in proj.get('entities', []) if e.get('kind') == 'game' and e.get('cls')]
    switch, warp, paths, followers = {}, {}, {}, []
    known = set(gameindex.catalog_lookup()) | {e['cls'] for e in ents}
    try:
        from . import enemies as EN, treasures as TR
        known |= set(EN.class_path_map(proj)) | set(TR.class_path_map(proj))
    except Exception:
        pass
    for e in ents:
        f = _fields(project, e)
        for k, v in f.items():
            if k.startswith('Switch id') and v not in (None, '', 'None', 'null'):
                switch.setdefault(v, []).append(e)
            if k.startswith(('Water switch id', 'Water box id')) and v not in (None, '', 'None', 'null'):     # 2026-12-05 + drain plugs (Giant's Hearth water was flagged)
                switch.setdefault(v, []).append(e)
            if k.startswith('Warp id') and v not in (None, '', 'None'):
                warp.setdefault(v, []).append(e)
            if k in ('Path name to follow', 'Path name', 'Route name') and v not in (None, '', 'None'):
                followers.append((v, e))
            if (k.endswith('object (class)') or k == 'Spawned object (class)') and v not in (None, '', 'None') and v.startswith('/Game/') and v not in known and not _exists(v):
                msgs.append({'level': 'warn', 'text': '%s drops something that does not exist (%s): in the game it would drop nothing, or worse. Pick another drop.' % (_nm(e), v.split('.')[-1]), 'entity': e['id'], 'fix': 'select'})
        if '/GSpline' in e['cls']:
            try:
                p = PA.path_of(project, e)
                if p and p.get('tag'):
                    paths.setdefault(p['tag'], []).append(e)
            except Exception:
                pass
    vg = _vanilla_groups(proj)
    untouched = lambda e: bool((e.get('props') or {}).get('_source')) and not (e.get('props') or {}).get('blobEdits')
    same_as_game = lambda kind, gid, lst: all(untouched(e) for e in lst) and vg.get((kind, gid)) == len(lst)     # the game has it exactly like this: it works its own way
    for sid, lst in switch.items():
        if len(lst) < 2 and not same_as_game('switch', sid, lst):
            # S185 the editor gave it a switch id of its own although the game's original had none ('null'): before S185 every new water box /
            # fan got one - with nothing using it, it should have none (plain water works on its own)
            pr = lst[0].get('props') or {}
            if pr.get('_freshId') and any(b.get('value') == sid and str(b.get('old', '')).endswith('6e756c6c00') for b in pr.get('blobEdits') or []):
                msgs.append({'level': 'warn', 'text': 'The %s got a switch id of its own from the editor (by mistake: the game\'s original has none) and nothing uses it. Make it work on its own, or connect it to a button.' % _nm(lst[0]), 'entity': lst[0]['id'], 'fix': 'clear-switch'})
                continue
            if 'WaterBox' in lst[0]['cls']:                                 # water still is water: it only never drains (2026-10-30, the Allotment's 'switch00')
                msgs.append({'level': 'warn', 'text': 'The %s waits for switch "%s", but nothing in the level has that switch: the water stays and never drains. Connect a drain plug or button to it, or let it work on its own.' % (_nm(lst[0]), sid), 'entity': lst[0]['id'], 'fix': 'connect-switch'})
                continue
            from .connections import BUTTONS, SWITCH_GATE
            fx = 'add-gate' if BUTTONS.search(lst[0]['cls']) else 'add-button' if SWITCH_GATE.search(lst[0]['cls']) else 'connect-switch'
            msgs.append({'level': 'warn', 'text': 'The %s is not connected to anything: it does nothing in the game. Connect it to a button, gate, walkway or fan (switch id "%s").' % (_nm(lst[0]), sid), 'entity': lst[0]['id'], 'fix': fx})
    for wid, lst in warp.items():
        if len(lst) != 2 and not same_as_game('warp', wid, lst):
            msgs.append({'level': 'warn', 'text': 'A tunnel needs exactly two ends, this one has %d (%s, warp id "%s"). Connect it to its other end.' % (len(lst), ', '.join(_nm(x) for x in lst), wid), 'entity': lst[0]['id'], 'fix': 'connect-warp'})
    for tag, e in followers:
        if not any(tag == t or tag.startswith(t) or t.startswith(tag) for t in paths):
            msgs.append({'level': 'info', 'text': '%s walks along the path "%s", but that path is not in this map: it will probably stand still.' % (_nm(e), tag), 'entity': e['id'], 'fix': 'select'})
    # quests
    if proj.get('questEdits') or proj.get('questNew'):
        from . import questdata as Q
        keys = {q['key'] for q in Q.quest_list()} | {n['key'] for n in proj.get('questNew') or []}
        for ed in proj.get('questEdits') or []:
            v = ed.get('value')
            names = [v] if ed['field'] in ('ParentName', 'UIRewardShowTriggerQuest') and isinstance(v, str) else v if ed['field'] in ('BeginQuestNames', 'EndQuestNames') else []
            for n in names or []:
                if n not in ('None', 'Dummy') and n not in keys:
                    msgs.append({'level': 'error', 'text': 'Quest %s waits for / names the quest "%s", which does not exist (%s). Pick an existing quest.' % (ed['key'], n, ed['field']), 'fix': 'quest', 'quest': ed['key']})
        for n in proj.get('questNew') or []:
            started = any(n['key'] in (ed.get('value') or []) for ed in proj.get('questEdits') or [] if ed['field'] in ('BeginQuestNames', 'EndQuestNames'))
            if not started:
                msgs.append({'level': 'warn', 'text': 'Your new quest %s never starts: no other quest starts it. Use "Start it after…" in the Quests window (unless its own trigger starts it).' % n['key'], 'fix': 'quest', 'quest': n['key']})
    # path openers with nothing inside their box never open
    try:
        from . import connections as CN
        cx = CN.connections(project, proj)
        for eid, L in cx.get('needs', {}).items():          # partners of things you added / changed (game objects work their own way)
            for n in L:
                if not n['ok'] and not n['game'] and any(k in n['fix'] for k in ('add-gate', 'add-button', 'leads-to')) and not any(m.get('entity') == eid for m in msgs):
                    fx = next((k for k in n['fix'] if k.startswith('add-')), 'select')
                    msgs.append({'level': 'warn', 'text': n['text'] + '.', 'entity': eid, 'fix': fx})
        for eid, L in cx['info'].items():
            for x in L:
                oe = next((o for o in ents if o['id'] == eid), None)
                if oe is not None and untouched(oe) and not _moved(oe):
                    continue                     # the game's own opener, as the game has it: it works its own way (2026-12-05 sweep: Cave016_F00 + Area011 wait for big objects whose middle is outside the box)
                if x['kind'] == 'warn' and 'nothing inside' in x['text']:
                    msgs.append({'level': 'warn', 'text': 'A path opener has nothing inside its box, so the path stays closed forever. Add what it waits for (a gate, bag or rock).', 'entity': eid, 'fix': 'put-over'})
        # S92: clay bridges and climbing walls you placed / changed: their warnings (a stretched or leaning bridge, a wall whose top does not meet the cliff)
        from . import objlinks as OL
        byid = {e['id']: e for e in ents}
        for eid, L in cx['info'].items():
            e = byid.get(eid)
            if not e or 'BridgeFlexible' not in e['cls']:               # climbing walls: no check (user 2026-12-07)
                continue
            changed = OL.bridge_changed(e, proj.get('baseMap'))
            for x in L:
                if changed and x['kind'] == 'warn':
                    msgs.append({'level': 'warn', 'text': '%s: %s' % (_nm(e) or 'clay object', x['text']), 'entity': eid, 'fix': 'select'})
    except Exception:
        pass
    # S94: numbered gates you placed / changed: something to count inside the box, nothing of the list left outside it
    try:
        from . import numgate as NG
        for e in ents:
            pr = e.get('props') or {}
            if not NG.is_gate(e['cls']) or (pr.get('_source') and not pr.get('numGate') and not _moved(e)):
                continue
            gi = NG.info(project, proj, e)
            if gi.get('error'):
                continue
            nm = _nm(e) or 'Numbered gate'
            if not gi['settings']['cids']:
                msgs.append({'level': 'warn', 'text': '%s counts nothing yet: put enemies (or treasures) in front of it and press "Count what is in the box"' % nm, 'entity': e['id'], 'fix': 'select'})
            elif gi['number'] == 0:
                msgs.append({'level': 'warn', 'text': '%s shows 0: none of its %s stand inside its box - move them in, or make the box bigger' % (nm, ', '.join(gi['names'].get(c, c) for c in gi['settings']['cids'])), 'entity': e['id'], 'fix': 'select'})
            if gi['outside']:
                msgs.append({'level': 'warn', 'text': '%s: %d of the creatures it counts stand outside its box (they do not count): %s' % (nm, len(gi['outside']), ', '.join(r['name'] for r in gi['outside'][:4])), 'entity': e['id'], 'fix': 'select'})
    except Exception:
        pass
    # S92: ziplines you placed or whose wire you changed: the checks of Draw a zipline (block on the ground, a landing, down, not through the ground)
    try:
        from . import zipline as ZL
        for e in ents:
            pr = e.get('props') or {}
            if '/GZipline' not in e['cls'] or (pr.get('_source') and not pr.get('path') and not _moved(e)):
                continue
            p = pr.get('path') or (PA.path_of(project, e) or {}).get('points')
            if not p:
                continue
            for ok, text in ZL.check(project, p, proj)['checks']:
                if not ok:
                    msgs.append({'level': 'warn', 'text': '%s: %s' % (_nm(e) or 'Zipline', text), 'entity': e['id'], 'fix': 'select'})
    except Exception:
        pass
    # game data edits the build can never make (2026-10-30: the Allotment's start items edit was a number typed into a list field; every build skips
    # it with a line in the log only)
    for d in proj.get('dataEdits') or []:
        if isinstance(d.get('was'), dict) and 'raw_bytes' in d['was']:
            msgs.append({'level': 'warn', 'text': 'A game data change cannot be built and is skipped every time: %s, row %s, %s = %s (that field is a list the editor cannot read). Remove it (Remove this change).'
                         % (str(d.get('asset', '')).split('/')[-1], d.get('row'), d.get('prop'), d.get('value')), 'fix': 'drop-dataedit',
                         'dataEdit': {'asset': d.get('asset'), 'row': d.get('row'), 'prop': d.get('prop')}})
    if not msgs:
        msgs.append({'level': 'info', 'text': 'no logic problems found'})
    return msgs
