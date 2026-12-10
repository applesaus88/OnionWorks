"""A hack (user 2026-10-19: "a project isn't 1 map, it is a total hack"): one mod made of many maps (game-map edits, own maps, imported mods)
plus game changes. Each hack is ONE folder (user 2026-10-19: "a project folder per big project, not scattered"):
    hacks/<hack>/hack.json      its settings and the list of its maps
    hacks/<hack>/maps/<map>/    every map of the hack (a map that leaves the hack goes back to projects/)
    hacks/<hack>/build/         the last built mod (and its release zip)
One build makes one mod: every member is built on its own pak numbers, texts of all members go into one text pak, files two members both change are reported."""
import json, os, re, shutil, subprocess, time
from pathlib import Path
from . import config, project as P, newcave

_name_ok = re.compile(r'^[A-Za-z0-9 _.\-]{1,64}$')
# Windows (2026-12-09): a folder name may not end in a dot or space (Windows drops it) and may not be a device name (CON, NUL, COM1 ...)
_WIN_RESERVED = {'CON', 'PRN', 'AUX', 'NUL'} | {'COM%d' % i for i in range(1, 10)} | {'LPT%d' % i for i in range(1, 10)}
def _win_bad(name):
    import os
    return os.name == 'nt' and bool(name) and (name[-1] in ' .' or name.split('.')[0].strip().upper() in _WIN_RESERVED)
PAK_BASE = 20
PAK_STRIDE = 5          # a member uses N (map), N+1 (treasures), N+2 (enemies), N+3 (texts); the merged text tables go last


def folder(name):
    if not _name_ok.match(name or '') or name in ('.', '..') or _win_bad(name):
        raise ValueError('bad hack name')
    return config.HACKS / name


def _file(name):
    return folder(name) / 'hack.json'


def load(name):
    h = json.load(open(_file(name)))
    h.setdefault('maps', [])
    return h


def save(h):
    f = _file(h['name'])
    (f.parent / 'maps').mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix('.tmp')
    json.dump(h, open(tmp, 'w'), indent=1)
    os.replace(tmp, f)
    return h


def _all():
    out = []
    if config.HACKS.exists():
        for f in sorted(config.HACKS.glob('*/hack.json')):
            try:
                out.append(json.load(open(f)))
            except Exception:
                pass
    return out


def _move_map(project, dst_dir):
    """moves a map's folder (it keeps its name); nothing happens when it is there already"""
    src = config.project_dir(project)
    dst = dst_dir / project
    if not src.exists() or src.resolve() == dst.resolve():
        return
    if dst.exists():
        raise FileExistsError('there is already a folder %s' % dst)
    dst_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))


def _reconcile():
    """an older editor that was still running saved into projects/<map> after the map moved into its hack: the newer copy of each file wins,
    the older one goes to the bin (trash/stray-<map>-<time>)"""
    out = []
    for h in _all():
        for m in h.get('maps', []):
            stray, home = config.PROJECTS / m, folder(h['name']) / 'maps' / m
            if not (stray.is_dir() and home.is_dir()):
                continue
            bin_ = config.trash_spot('stray-%s-%s' % (m, time.strftime('%Y%m%d-%H%M%S')))
            for f in sorted(stray.rglob('*')):
                if not f.is_file():
                    continue
                dst = home / f.relative_to(stray)
                old = None
                if dst.exists():
                    old = f if dst.stat().st_mtime >= f.stat().st_mtime else dst
                    keep = dst if old is f else f
                else:
                    keep = f
                if old is not None:
                    b = bin_ / old.relative_to(stray if old is f else home)
                    b.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(old, b)
                if keep is f:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dst)
            shutil.rmtree(stray)
            out.append(m)
    return out


def migrate():
    """older editors kept hacks/<name>.json and every map in projects/: move each hack and its maps into its own folder (once, at start)"""
    if not config.HACKS.exists():
        return []
    moved = []
    for f in sorted(config.HACKS.glob('*.json')):
        try:
            h = json.load(open(f))
            name = h.get('name') or f.stem
            if _file(name).exists():
                continue
            h['name'] = name
            save(h)
            for m in h.get('maps', []):
                try:
                    _move_map(m, folder(name) / 'maps')
                except Exception as ex:
                    print('[hacks] could not move map %s into hack %s: %s' % (m, name, ex))
            old = config.TRASH / 'old-hack-lists'
            old.mkdir(parents=True, exist_ok=True)
            dst, i = old / f.name, 2
            while dst.exists():                             # never over an older list of the same name
                dst = old / ('%s-%d%s' % (f.stem, i, f.suffix)); i += 1
            shutil.move(str(f), str(dst))
            moved.append(name)
        except Exception as ex:
            print('[hacks] could not move hack %s: %s' % (f.name, ex))
    try:
        for m in _reconcile():
            print('[hacks] %s: the newer files from projects/ were moved into its hack folder' % m)
    except Exception as ex:
        print('[hacks] could not tidy stray copies: %s' % ex)
    return moved


def hack_of(project):
    for h in _all():
        if project in h.get('maps', []):
            return h['name']
    return None


def create(name, maps=()):
    if _file(name).exists():
        raise FileExistsError('a hack called "%s" already exists' % name)
    h = {'name': name, 'created': time.time(), 'maps': [], 'modName': re.sub(r'[^A-Za-z0-9_-]+', '-', name).strip('-') or 'my-hack', 'version': '1.0'}
    save(h)
    for m in maps:
        add_map(name, m)
    return load(name)


def add_map(name, project):
    """a map belongs to one hack: adding it here takes it out of any other; its folder moves into this hack's maps/"""
    P._dir(project)
    if not (config.project_dir(project) / 'project.json').exists():
        raise FileNotFoundError('no project ' + project)
    for o in _all():
        if o['name'] != name and project in o.get('maps', []):
            o['maps'].remove(project); save(o)
    h = load(name)
    if project not in h['maps']:
        h['maps'].append(project)
    save(h)
    _move_map(project, folder(name) / 'maps')
    _keep_number(project)
    return h


FIRST_CAVE = 'Madori/Cave/Cave000/Cave000_F00'      # what an own map with no game map yet is made from (the game's first cave floor)


def _can_be_floor(pj):
    sl = pj.get('slot') or {}
    if sl.get('dataOnly'):
        return False
    return 'Madori/Cave/' in (sl.get('map') or '') or (not sl.get('map') and sl.get('kind') == 'cave')


def caves(name):
    """the new caves of a hack (user 2026-12-05 "let me chain things together even if they are different caves ... easily move floors around"):
    [{id, name, floors: [{project, title, slot}] in order}] + 'free': maps of the hack that can become a sublevel"""
    h = load(name)
    out, free = {}, []
    for m in h['maps']:
        try:
            pj = P.load_json(m)
        except Exception:
            continue
        if newcave.is_new(pj):
            cid = newcave.new_id(pj)
            out.setdefault(cid, []).append({'project': m, 'title': pj.get('menuName') or m, 'slot': (pj.get('slot') or {}).get('map'),
                                            'order': newcave.floor_no(pj), 'edit': bool((pj.get('slot') or {}).get('edit'))})
        elif _can_be_floor(pj):
            free.append({'project': m, 'title': pj.get('menuName') or m, 'slot': (pj.get('slot') or {}).get('map')})
    names = h.get('caves') or {}
    res, loose = [], []
    for cid in sorted(out):
        fl = sorted(out[cid], key=lambda x: (x['order'], x['project']))
        # user 2026-12-08 ("when I make a cave dont automatically add it to the caves menu. Just add it as a sublevel and let me make full caves in
        # the menu"): a cave is one you made in the Caves menu (its name is kept in hack.json caves) or one of several sublevels; a new cave map
        # on its own is a loose sublevel until you put it in a cave
        if cid in names or len(fl) > 1:
            res.append({'id': cid, 'name': (names.get(cid) or {}).get('name') or fl[0]['title'], 'floors': fl})
        else:
            loose.append(dict(fl[0], id=cid))
    return {'caves': res, 'free': free, 'loose': loose}


def set_cave(name, cid, floors, title=None):
    """make these maps of the hack the sublevels of cave cid, in this order (cid None: a new cave with a free number). Maps that were in it and
    are not any more become a one-floor cave of their own (a free number). Empty floors: the cave goes."""
    h = load(name)
    floors = [f for f in floors if f in h['maps']]
    if cid:
        newcave.check_id(cid)
        mine = set(h['maps'])
        other = {d.name for d in config.all_project_dirs() if config.HACKS in d.parents and d.parent.name == 'maps' and d.name not in mine}
        for d in config.all_project_dirs():
            if d.name in other:
                try:
                    p = json.load(open(d / 'project.json'))
                except Exception:
                    continue
                if p.get('newEntry') and ((p.get('build') or {}).get('newCaveId') or p.get('newCaveId')) == cid:
                    raise ValueError('%s is used by a map of another mod: pick another number' % cid)
    else:
        cid = newcave.free_id(skip=floors[0] if floors else None)
    for m in h['maps']:                                   # maps that leave this cave: a cave of their own
        if m in floors:
            continue
        pj = P.load_json(m)
        if newcave.is_new(pj) and newcave.new_id(pj) == cid:
            pj['build']['newCaveId'] = newcave.free_id(skip=m)
            pj['build']['newFloor'] = 0
            P.save_json(m, pj)
    for i, m in enumerate(floors):
        pj = P.load_json(m)
        if not _can_be_floor(pj):
            raise ValueError('"%s" is not a cave floor: only cave floors (your own or copies of game floors) can be sublevels' % m)
        sl = pj.setdefault('slot', {})
        if not sl.get('map'):
            sl['map'], sl['kind'] = FIRST_CAVE, 'cave'
        pj['newEntry'] = True
        pj.setdefault('build', {})['newCaveId'] = cid
        pj['build']['newFloor'] = i
        P.save_json(m, pj)
    cv = h.setdefault('caves', {})
    if floors:
        cv[cid] = dict(cv.get(cid) or {}, **({'name': title.strip()} if title and title.strip() else {}))
    else:
        cv.pop(cid, None)
    save(h)
    return dict(caves(name), id=cid)


# ---------------------------------------------------------------- where every map of the mod goes (user 2026-12-08: "make a big overview of
# what mod get replaced with what ... it is confusing now"): one list for the overview window, the Export mod and Test windows
BUTTON_WORDS = {'cancel', 'ok', 'close', 'done', 'use this map', 'make zip', 'yes', 'no'}      # a name that is a button's word: the old Cancel bug


def where(name):
    """{'maps': [{project, title, kind (edit / own / append / data), base, target, mode, newLevel, problems: [{level stop|warn, code, text}]}],
    'caves': caves(name)['caves'], 'stops': n} - 'stop' problems make the build fail, the windows block the build on them"""
    from . import exporter, newarea
    h = load(name)
    rows, seen = [], {}
    cv = {f['project']: (c, i) for c in caves(name)['caves'] for i, f in enumerate(c['floors'])}
    for m in h['maps']:
        try:
            pj = P.load_json(m)
        except Exception as ex:
            rows.append({'project': m, 'title': m, 'kind': '?', 'problems': [{'level': 'stop', 'code': 'unreadable', 'text': 'this map cannot be read: %s' % ex}]})
            continue
        sl = pj.get('slot') or {}
        kind = 'data' if sl.get('dataOnly') else 'edit' if sl.get('edit') else 'append' if sl.get('append') else 'own'
        swap = (pj.get('build') or {}).get('intoMap') if not pj.get('newEntry') else None
        r = {'project': m, 'title': pj.get('menuName') or m, 'kind': kind, 'base': pj.get('baseMap'), 'target': swap or sl.get('map'), 'mode': sl.get('mode'),
             'slotKind': sl.get('kind'), 'newLevel': None, 'into': swap, 'problems': [], 'rule': (pj.get('rules') or {}).get('kind')}
        prob = lambda lv, code, text: r['problems'].append({'level': lv, 'code': code, 'text': text})
        if pj.get('newEntry') and kind != 'data':
            if 'Main/Area/' in (sl.get('map') or ''):
                r['newLevel'] = {'id': newarea.new_id(pj), 'kind': 'area'}
            else:
                c, i = cv.get(m, (None, 0))
                r['newLevel'] = {'id': newcave.new_id(pj), 'kind': 'cave', 'floor': i, 'floors': len(c['floors']) if c else 1, 'cave': c['name'] if c else r['title'], 'loose': c is None}
        if kind == 'edit' and not pj.get('newEntry') and pj.get('baseMap') and sl.get('map') != pj.get('baseMap'):
            prob('stop', 'wrong', 'This map only fits its own place')
        else:
            try:
                exporter._check_edit_target(pj)
            except RuntimeError as ex:
                prob('stop', 'wrong', str(ex).split(' - ')[0])
        if kind != 'data' and not pj.get('newEntry') and not sl.get('map'):
            prob('stop', 'none', 'Pick where this map goes')
        if swap:
            from . import mapswap
            why = mapswap.check(sl.get('map'), swap)
            if why:
                prob('stop', 'swap', 'This map cannot go there')
        eff = r['target']
        if kind != 'data' and not pj.get('newEntry') and eff:
            for o, omode in seen.get(eff, []):
                if not omode or not sl.get('mode') or omode == sl.get('mode') or swap:
                    prob('warn', 'clash', '"%s" goes there too: only one of them shows in the game' % o)
            seen.setdefault(eff, []).append((r['title'], None if swap else sl.get('mode')))
        rows.append(r)
    # (2026-12-08: no same-name or story notes on the rows - user "I shouldnt get all these errors"; the Leads to list tells same names apart,
    # the story note shows once in the place picker)
    return {'maps': rows, 'caves': caves(name)['caves'], 'stops': sum(1 for r in rows for p in r['problems'] if p['level'] == 'stop')}


def set_target(name, project, to, gamemap=None):
    """where one map of the mod goes: 'own' = back into the game map it edits, 'new' = a new level of its own (a copy for an edit),
    'map' = replace this game map (own maps only: an edit's walls and ground are its own game map's files)"""
    from . import newarea
    h = load(name)
    if project not in h['maps']:
        raise ValueError('"%s" is not a map of this mod' % project)
    pj = P.load_json(project)
    sl = pj.setdefault('slot', {})
    if sl.get('dataOnly'):
        raise ValueError('game changes go into no map')
    b = pj.setdefault('build', {})
    if to == 'into':                                   # an edit in another game map's place (mapswap.py, 2026-12-08)
        from . import mapswap
        if not (sl.get('edit') and pj.get('baseMap')):
            raise ValueError('only an edit of a game map can take another game map\'s place (your own map: pick the game map it replaces)')
        why = mapswap.check(pj['baseMap'], gamemap)
        if why:
            raise ValueError('cannot take the place of %s: %s' % ((gamemap or '').split('/')[-1], why))
        sl['map'] = pj['baseMap']
        b['intoMap'] = gamemap
        pj.pop('newEntry', None)
        for k in ('newCaveId', 'newFloor', 'newAreaId'):
            b.pop(k, None)
        P.save_json(project, pj)
        return where(name)
    b.pop('intoMap', None)
    if to in ('own', 'map'):
        if to == 'own':
            if not (sl.get('edit') and pj.get('baseMap')):
                raise ValueError('this map is not an edit of a game map')
            gamemap = pj['baseMap']
        else:
            if sl.get('edit'):
                raise ValueError('an edit of a game map only goes into its own game map (%s) or becomes a new level of its own'
                                 % (pj.get('baseMap') or sl.get('map') or '').split('/')[-1])
            if not gamemap or not re.match(r'^(Main/Area/|Madori/)', gamemap):
                raise ValueError('not a game map: %s' % gamemap)
        sl['map'] = gamemap
        sl['kind'] = 'ddb' if '/Ddb/' in gamemap else 'cave' if gamemap.startswith('Madori/') else 'area'
        pj.pop('newEntry', None)
        for k in ('newCaveId', 'newFloor', 'newAreaId'):
            b.pop(k, None)
    elif to == 'new':
        area = (sl.get('kind') or ('area' if 'Main/Area/' in (sl.get('map') or '') else 'cave')) == 'area'
        if area:
            if not (sl.get('map') or '').startswith('Main/Area/'):
                sl['map'] = 'Main/Area/Area001'
            b['newAreaId'] = b.get('newAreaId') or newarea.free_id(skip=project)
        else:
            if '/Ddb/' in (sl.get('map') or ''):
                raise ValueError('a Dandori challenge or battle map cannot become a new level of its own')
            if not (sl.get('map') or '').startswith('Madori/Cave/'):
                sl['map'], sl['kind'] = FIRST_CAVE, 'cave'
            b['newCaveId'] = b.get('newCaveId') or newcave.free_id(skip=project)
            b.setdefault('newFloor', 0)
        pj['newEntry'] = True
    else:
        raise ValueError('unknown choice: %s' % to)
    P.save_json(project, pj)
    return where(name)


def _keep_number(project):
    """a new level that joins a hack: its number may have gone to another map while it was in no hack (numbers are freed then, user
    2026-12-05) - it gets a free one"""
    try:
        pj = P.load_json(project)
        from . import newarea
        if newarea.is_new(pj):                                  # a new overworld level (2026-12-06)
            cur = (pj.get('build') or {}).get('newAreaId')
            try:
                ok = bool(cur) and newarea.check_id(cur) and cur not in newarea.taken_ids(skip=project)
            except ValueError:
                ok = False
            if not ok:
                pj.setdefault('build', {})['newAreaId'] = newarea.free_id(skip=project)
                P.save_json(project, pj)
            return
        if not newcave.is_new(pj):
            return
        cur = (pj.get('build') or {}).get('newCaveId') or pj.get('newCaveId')
        try:
            ok = bool(cur) and newcave.check_id(cur) and cur not in newcave.taken_ids(skip=project)
        except ValueError:
            ok = False
        if not ok:
            pj.setdefault('build', {})['newCaveId'] = newcave.free_id(skip=project)
            P.save_json(project, pj)
    except Exception:
        pass


def remove_map(name, project):
    h = load(name)
    h['maps'] = [m for m in h['maps'] if m != project]
    save(h)
    if (folder(name) / 'maps' / project).exists():
        _move_map(project, config.PROJECTS)
    return h


def copy_map(src, new, as_new_level=False):
    """a copy of one of your maps under a new name, to edit on its own (user 2026-12-05: "when making a new level have an option to make a copy of an
    old level to edit"): the whole folder (ground, objects, own models) except the undo snapshots; it is not in any mod yet and holds no new-level
    number (the new level window gives it one)"""
    new = (new or '').strip()
    P._dir(new)
    if any(d.name == new for d in config.all_project_dirs()) or config.project_dir(new).exists():
        raise FileExistsError('there is already a map called "%s" - pick another name' % new)
    s = config.project_dir(src)
    if not (s / 'project.json').exists():
        raise FileNotFoundError('no map called "%s"' % src)
    shutil.copytree(str(s), str(config.project_dir(new)), ignore=shutil.ignore_patterns('.snapshots'))
    pj = P.load_json(new)
    pj['name'] = new
    pj.pop('newEntry', None)
    for k in ('newCaveId', 'newFloor', 'newAreaId'):
        (pj.get('build') or {}).pop(k, None)
    pj.pop('newCaveId', None)
    if as_new_level and _can_be_floor(pj) and not (pj.get('slot') or {}).get('map'):     # own ground: a new level is made from the first cave floor's slot
        pj.setdefault('slot', {}).update({'map': FIRST_CAVE, 'kind': 'cave'})
    P.save_json(new, pj)
    return {'name': new}


def rename_map(name, old, new, menu=None):
    """a map of the hack gets another name (user 2026-12-05: "an easy way to rename a map"): its folder, its project.json 'name' and the
    hack's list (same place in it: the container numbers stay); menu = its name in the game (menuName), '' clears it, None keeps it"""
    new = (new or '').strip()
    h = load(name)
    if old not in h['maps']:
        raise ValueError('"%s" is not a map of %s' % (old, name))
    src = config.project_dir(old)
    if new and new != old:
        P._dir(new)                                                  # a valid name
        if any(d.name == new for d in config.all_project_dirs()) or config.project_dir(new).exists():
            raise FileExistsError('there is already a map called "%s" - pick another name' % new)
        dst = src.parent / new
        shutil.move(str(src), str(dst))
        src = dst
        h['maps'] = [new if m == old else m for m in h['maps']]
        save(h)
    pj = P.load_json(new or old)
    pj['name'] = new or old
    if menu is not None:
        pj['menuName'] = menu.strip()
    P.save_json(new or old, pj)
    return {'name': pj['name'], 'menuName': pj.get('menuName') or ''}


def rename(name, new):
    h = load(name)
    if new != name and folder(new).exists():
        raise FileExistsError('a hack called "%s" already exists' % new)
    if new != name:
        shutil.move(str(folder(name)), str(folder(new)))
    h['name'] = new
    save(h)
    return h


def delete(name):
    """the hack goes; its maps (those not put in the bin) go back to projects/ and show up under 'older single maps'; the rest of its folder goes to the bin"""
    d = folder(name)
    for m in load(name).get('maps', []):
        if (d / 'maps' / m).exists():
            try:
                _move_map(m, config.PROJECTS)
            except Exception as ex:
                print('[hacks] could not move map %s out of hack %s: %s' % (m, name, ex))
    if name.startswith('zz'):
        shutil.rmtree(d, ignore_errors=True)
    else:
        shutil.move(str(d), str(config.trash_spot('hack-%s-%s' % (name, time.strftime('%Y%m%d-%H%M%S')))))
    return {'ok': True}


def attach(project, current=None):
    """called whenever a map opens: a map already in a hack opens that hack; a new map joins the open hack; an old single map becomes its own hack"""
    have = hack_of(project)
    if have:
        return load(have)
    if current and _file(current).exists():
        return add_map(current, project)
    nm, k = project, 2
    while folder(nm).exists():
        nm = '%s-%d' % (project, k); k += 1
    return create(nm, [project])


def info(name):
    h = load(name)
    projs = {p['name']: p for p in P.list_projects()}
    h['maps'] = [m for m in h['maps'] if m in projs]
    h['members'] = [projs[m] for m in h['maps']]
    h['mtime'] = max([p['mtime'] for p in h['members']] + [_file(name).stat().st_mtime])
    h['folder'] = str(folder(name))
    return h


def list_hacks():
    out = []
    projs = {p['name']: p for p in P.list_projects()}
    used = set()
    for h in _all():
        mem = [projs[m] for m in h.get('maps', []) if m in projs]
        used.update(p['name'] for p in mem)
        out.append({'name': h['name'], 'maps': [p['name'] for p in mem], 'members': mem, 'folder': str(folder(h['name'])),
                    'mtime': max([p['mtime'] for p in mem] + [_file(h['name']).stat().st_mtime])})
    loose = [p for n, p in projs.items() if n not in used]
    return {'hacks': sorted(out, key=lambda x: -x['mtime']), 'loose': sorted(loose, key=lambda x: -x['mtime'])}


# ---------------------------------------------------------------- one build for the whole hack
def _pak_files(pak):
    from .treasures import REPAK
    try:
        r = subprocess.run([str(REPAK), 'list', str(pak)], capture_output=True, text=True, timeout=120)
        return [l.strip() for l in r.stdout.splitlines() if l.strip()]
    except Exception:
        return []


def overlaps(members):
    """[(asset, [members that change it])] for files more than one member writes: the later one wins in the game"""
    seen = {}
    for m, stage, paks in members:
        files = set()
        if stage and stage.exists():
            files.update(f.relative_to(stage).with_suffix('').as_posix() for f in stage.rglob('*') if f.is_file() and f.suffix in ('.uasset', '.umap'))
        for pak in (paks.glob('*.pak') if paks and paks.exists() else []):
            files.update(re.sub(r'\.[^./]+$', '', f) for f in _pak_files(pak))
        for f in files:
            seen.setdefault(f.lstrip('/'), []).append(m)
    return sorted((f, ms) for f, ms in seen.items() if len(ms) > 1)


def _canon(e):
    """compare objects by content: 220 and 220.0 are the same (the editor saves whole numbers without .0)"""
    return json.dumps(json.loads(json.dumps({k: v for k, v in e.items() if k != 'id'}), parse_int=float), sort_keys=True)


def _target(proj, e, byfile):
    """the placement list an object is written into (same rules as placements.write_map_placements)"""
    from . import placements as PL
    own = (e.get('props') or {}).get('_apFile')
    if own and own in byfile:
        return own
    suf = PL.suffix_for(e)
    if (e.get('props') or {}).get('birthCond') and suf == 'Teki' and 'Teki_Night' in byfile:
        suf = 'Teki_Night'
    sl = proj.get('slot') or {}
    if sl.get('files'):
        suf = PL._mode_suffix(suf, sl.get('mode'), set(sl['files']), byfile)
    return suf if suf in byfile else ('Objects' if 'Objects' in byfile else next(iter(byfile)))


def merge_shared(projs, log, merged_files=None):
    """Day and Night (and Shipwreck Tale) of one area share placement lists (objects there day and night). Each map writes the whole list, so
    the later map would hide the other's changes: give the LAST map of the area (its file wins) one list with the changes of all of them,
    object by object against the game's own list. Returns {project: merged project} for the maps that need it."""
    from . import modimport as MI
    by_map = {}
    for name, proj in projs:
        sl = proj.get('slot') or {}
        if sl.get('edit') and sl.get('map') and not proj.get('newEntry'):        # a new level is a copy in its own slot: nothing to merge
            by_map.setdefault(sl['map'], []).append((name, proj))
    out = {}
    for map_id, mem in by_map.items():
        if len(mem) < 2:
            continue
        sets = []
        for name, proj in mem:
            fs = (proj.get('slot') or {}).get('files')
            sets.append(set(fs) if fs else None)                     # None = the project owns every file of the map
        def owns(i, suf):
            return sets[i] is None or suf in sets[i]
        mdir = config.LEGACY / 'Carrot4/Content/Carrot4/Maps' / map_id / 'ActorPlacementInfo'
        stems = {MI.file_suffix(f.stem): f for f in mdir.glob('AP_*.uasset') if not f.stem.startswith('APL_')}
        shared = sorted(s for s in stems if sum(owns(i, s) for i in range(len(mem))) > 1)
        last_name, last = mem[-1]
        merged = json.loads(json.dumps(last))
        for suf in shared:
            who = [i for i in range(len(mem)) if owns(i, suf)]
            if len(who) < 2 or who[-1] != len(mem) - 1:
                continue
            f = stems[suf]
            vanilla = {e['props']['_source']['index']: e for e in MI._entities_from_files({f.stem: (f, (lambda i, s=f.stem: {'map': map_id, 'file': s, 'index': i}))}, map_id, '', lambda m: None)}
            have = []
            for i in who:
                es = [e for e in mem[i][1].get('entities', []) if e.get('kind') == 'game' and e.get('cls') and _target(mem[i][1], e, stems) == suf]
                have.append(({e['props']['_source']['index']: e for e in es if e['props'].get('_source')}, [e for e in es if not e['props'].get('_source')]))
            lst, gone, changed, clash = [], 0, 0, []
            for idx in sorted(vanilla):
                vs = [h[0].get(idx) for h in have]
                if any(v is None for v in vs):                      # removed in one of the maps: removed
                    gone += 1; continue
                ch = [v for v in vs if _canon(v) != _canon(vanilla[idx])]
                if len({_canon(v) for v in ch}) > 1:
                    clash.append(vs[-1].get('name'))
                pick = ch[-1] if ch else vs[-1]
                changed += bool(ch)
                lst.append(pick)
            for h in have:                                          # new objects that went into the shared list
                lst += h[1]
            mine = [e for e in last.get('entities', []) if e.get('kind') == 'game' and e.get('cls') and _target(last, e, stems) == suf]
            if sorted(map(_canon, mine)) == sorted(map(_canon, lst)):
                continue                                            # the last map already holds everything
            merged['entities'] = [e for e in merged['entities'] if not (e.get('kind') == 'game' and e.get('cls') and _target(last, e, stems) == suf)] + \
                [dict(e, props=dict(e.get('props') or {}, _apFile=suf)) for e in lst]          # pinned to this list (a Day object must not move to a Night list)
            if merged_files is not None:
                merged_files[f.stem] = last_name
            log('  shared list %s: changes of %s merged (%d changed, %d removed)%s' % (f.stem, ' + '.join(mem[i][0] for i in who), changed, gone,
                ('; changed differently in more than one map, %s wins for: %s' % (last_name, ', '.join(clash[:5]))) if clash else ''))
            out[last_name] = merged
    return out


def test_group(loaded, only):
    """the maps a Test this level build of `only` contains (user 2026-12-07 "If the test this level is part of a cave build the whole cave"):
    every floor of its cave - a new cave of the editor (same cave number), or the edited floors of one game cave (same CaveNNN slot) -
    else the map alone. In the cave's floor order."""
    pj0 = next((pj for m, pj in loaded if m == only), None)
    if pj0 is None:
        return [only]
    if newcave.is_new(pj0):
        cid = newcave.new_id(pj0)
        fl = [(newcave.floor_no(pj), m) for m, pj in loaded if newcave.is_new(pj) and newcave.new_id(pj) == cid]
        return [m for _, m in sorted(fl)]
    mt = re.search(r'Madori/Cave/.*?(Cave\d+)_F(\d+)', (pj0.get('slot') or {}).get('map') or '')
    if mt:
        fl = []
        for m, pj in loaded:
            x = re.search(r'Madori/Cave/.*?(Cave\d+)_F(\d+)', (pj.get('slot') or {}).get('map') or '')
            if x and x.group(1) == mt.group(1) and not newcave.is_new(pj):
                fl.append((int(x.group(2)), m))
        return [m for _, m in sorted(fl)] or [only]
    return [only]


def _entrance_back(m, pj, ent):
    """{'level': overworld level of the map m, 'arrive': the portal number the entrance ent gets in the build} (placements._unique_portals run on the
    same objects, so a copied entrance's new number is the one the exit arrives at); None when it is no portal"""
    from . import placements as PL, newarea, connections as CN
    try:
        sl = (pj.get('slot') or {}).get('map') or ''
        level = newarea.new_id(pj) if newarea.is_new(pj) else (((pj.get('build') or {}).get('intoMap') or sl).split('/')[-1])
        ents = [e for e in pj.get('entities', []) if e.get('kind') == 'game' and e.get('cls')]
        old = dict(PL._ctx)
        try:
            PL._ctx['slot'] = sl
            PL._ctx['files'] = list(pj['slot']['files']) if (pj.get('slot') or {}).get('files') else None
            out = PL._unique_portals(pj, ents, sl, lambda *a: None)
        finally:
            PL._ctx.clear(); PL._ctx.update(old)
        e2 = next((e for e in out if e.get('id') == ent.get('id')), ent)
        f = CN._fields(m, e2)
        if 'portalno' not in f:
            return None
        return {'level': level, 'arrive': int(f['portalno'].get('value')), 'map': m}
    except Exception:
        return None


def _rcp_back():
    """no entrance of the mod leads into the cave: the build puts one beside the Rescue Command Post's first cave entrance (newcave.add_entrances,
    a copy that keeps that entrance's portal number) - the exit comes out there"""
    try:
        from . import portals
        p = next(p for p in portals.portals_of('Area500') if p['name'] == 'GMadoriRuins')
        return {'level': 'Area500', 'arrive': int(p['number']), 'map': None}
    except Exception:
        return None


def new_levels_of(loaded, log=None, hack_caves=None):
    """[newcave.describe(...)] for the maps of a hack built as a new level (own slot), each with 'warped' (a warp of a map of the hack leads there:
    its 'Leads to' is the level's name) and 'area' (the overworld area of that warp: the level belongs to that area's caves)"""
    out = newcave.assign([newcave.describe(m, pj) for m, pj in loaded if newcave.is_new(pj)])
    for lv in out:
        want = lv['id'] + '_F00'
        for m, pj in loaded:
            sl = (pj.get('slot') or {}).get('map') or ''
            ent = None if m == lv['project'] else next((e for e in pj.get('entities', []) if any(str(x.get('value')) == want for x in ((e.get('props') or {}).get('blobEdits') or []))), None)
            if ent is None:
                continue
            lv['warped'] = True
            if 'Main/Area/' in sl:
                lv['area'] = sl.split('/')[-1]
                lv['entrance'] = (m, pj, ent)
                break
    # maps with the same number are the sublevels of one cave (user 2026-12-05): one area (where a warp leads into its first floor) and one name
    names = (hack_caves or {})
    for cid, fl in newcave.caves_of(out).items():
        area = next((x['area'] for x in fl if x.get('warped') and x['area'] != newcave.DEFAULT_AREA), fl[0]['area'])
        warped = any(x.get('warped') for x in fl)
        title = (names.get(cid) or {}).get('name') or fl[0]['title']
        # user 2026-12-08 "the last subfloor takes you back to the overworld next to the cave start": every cave exit of this cave goes to the
        # overworld level of the entrance that leads into it, arriving at that entrance's portal (its number after the build's renumbering)
        ent = next((x['entrance'] for x in fl if x.get('entrance')), None)
        back = _entrance_back(*ent) if ent else _rcp_back()
        for x in fl:
            x.pop('entrance', None)
            x.update(area=area, warped=warped, caveTitle=title, back=back)
    for lv in out if log else []:
        log('new level "%s" = %s_%s, sublevel %d of %d of "%s" (from %s): %s' % (lv['title'], lv['id'], lv['floor'], lv['index'] + 1, lv['count'], lv['caveTitle'], lv['slot'].split('/')[-1],
            ('a warp in %s leads there' % lv['area']) if lv['warped'] and lv['area'] != newcave.DEFAULT_AREA else 'a warp of the hack leads there' if lv['warped']
            else 'no warp leads there yet: the build puts an entrance in the Rescue Command Post'))
    return out


def build(log, name, opts):
    from . import exporter, texts
    t0 = time.time()
    h = load(name)
    maps = [m for m in h['maps'] if (config.project_dir(m) / 'project.json').exists()]
    if not maps:
        raise RuntimeError('this hack has no maps yet: add one first')
    mod = (opts.get('modName') or h.get('modName') or name).strip().replace(' ', '-')
    full_mod = mod
    # (user 2026-12-07: a one-level test says so on the mod) Test this level installs as <mod>-test-<level>: Ryujinx's list shows it is a test of
    # one level, and the full mod's own install stays as it is (switched off while the test is on, see the install step)
    if opts.get('testMap') and not opts.get('release'):
        tm0 = str(opts['testMap'])
        short = tm0[len(full_mod) + 1:] if tm0.startswith(full_mod + '-') and len(tm0) > len(full_mod) + 1 else tm0
        # 'test-' FIRST (2026-12-07): Ryujinx gives a mod the on/off of the first mods.json entry whose path is INSIDE the mod's path, so a
        # name that starts with another mod's name ('my-hack-3-test-...' after 'my-hack-3') always got that mod's setting - the tick never stayed
        mod = re.sub(r'[^A-Za-z0-9_.-]+', '-', 'test-%s-%s' % (full_mod, short)).strip('-')
    out_root = folder(name) / 'build'                         # the built mod lives in the hack's own folder
    # "only this map" (user 2026-10-29: "when testing give me an option to only build this map or all the maps"): the other maps' finished files and
    # texts come from the last build of the hack (build/members.json + its mod folder, kept as build.prev while this one is made)
    prev = folder(name) / 'build.prev'
    shutil.rmtree(prev, ignore_errors=True)
    if out_root.exists():
        out_root.rename(prev)
    try:
        prev_members = json.loads((prev / 'members.json').read_text())
    except Exception:
        prev_members = {}
    only = None if opts.get('release') else opts.get('onlyMap')
    mod_dir = out_root / mod
    paks = mod_dir / 'romfs/Carrot4/Content/Paks'
    paks.mkdir(parents=True)
    log('building your mod "%s": %d map%s into one mod "%s"' % (name, len(maps), '' if len(maps) == 1 else 's', mod))
    result = {'mod': mod, 'hack': name, 'maps': {}, 'slots': []}
    all_texts, built = [], []
    loaded = [(m, P.load_json(m)) for m in maps]
    from . import modenemies
    used = sorted({u for _, pj in loaded for u in modenemies.used_mods(pj)})
    base = max([int(h.get('pakBase') or PAK_BASE)] + [modenemies.pak_top(u) + 1 for u in used])        # above every mod the hack builds on (the highest number wins); a hack can keep its own numbers (pakBase) so two hacks never share container names
    if used:
        log('this mod builds on the mod(s) %s: keep them turned on where you play; its containers start at %d' % (', '.join(used), base))
    # an edit of a game map set to build into another map (user 2026-12-08: Engulfed Castle floor 1 set to Cave000_F00): stop BEFORE any map
    # is built, naming the map and the fix, instead of failing at map 8 of 9
    for m, pj in loaded:
        try:
            exporter._check_edit_target(pj)
        except RuntimeError:
            sl, bm = pj.get('slot') or {}, pj.get('baseMap') or ''
            raise RuntimeError('the map "%s" edits %s but is set to build into %s. An edit only goes into its own game map: open the map and '
                               'in the Build tab set Map back to %s (or pick "A new level of its own" for a copy in a new slot)'
                               % (m, bm.split('/')[-1] or 'a game map', (sl.get('map') or '').split('/')[-1], bm.split('/')[-1] or 'its own map'))
    # two maps that replace the same game map (user 2026-12-05): Day / Night of one area are fine (their shared lists are merged), the same game twice is not
    seen = {}
    for m, pj in ([] if only and only in maps else loaded):                    # (a test build has one map only)
        sl = dict(pj.get('slot') or {})
        if (pj.get('build') or {}).get('intoMap') and not pj.get('newEntry'):
            sl['map'] = pj['build']['intoMap']                 # in another game map's place (mapswap.py)
        if not sl.get('map') or sl.get('dataOnly') or pj.get('newEntry'):
            continue
        for o, omode in seen.get(sl['map'], []):
            if not omode or not sl.get('mode') or omode == sl.get('mode'):
                log('  WARNING: %s and %s both replace %s%s: one overwrites the other in the game - take one out of the mod (map button > x) or give it another game map'
                    % (o, m, sl['map'].split('/')[-1], (' (%s)' % sl['mode']) if sl.get('mode') else ''))
        seen.setdefault(sl['map'], []).append((m, sl.get('mode')))
    merged_files = {}
    # Test this level (user 2026-12-05: "only build the current map for test this level and doesnt build any other maps"): the open map alone, with
    # its own lists (no Day + Night merge) - the other maps are left out of the test mod, not built and not copied from an older build; game
    # changes (quests, enemies ...: no map) still go in
    group = test_group(loaded, only) if only and only in maps else []
    if only and only in maps:
        alone = lambda m, pj: m in group or bool((pj.get('slot') or {}).get('dataOnly'))
        left = [m for m, pj in loaded if not alone(m, pj)]
        if len(group) > 1:
            log('this level is floor %d of a cave of %d floors: the whole cave is built for the test (%s); the test starts on this floor'
                % (group.index(only) + 1, len(group), ', '.join(group)))
        if left:
            log('only %s is built for the test (%s): left out of the test mod: %s' % ('this cave' if len(group) > 1 else 'this level', only, ', '.join(left)))
        mine = [(m, pj) for m, pj in loaded if alone(m, pj)]
        merged, new_levels = {}, new_levels_of(loaded, log, h.get('caves'))      # every sublevel counts for the numbering; only the test's are built
    else:
        merged = merge_shared(loaded, log, merged_files)                          # Day + Night of one area: one list with the changes of both
        new_levels = new_levels_of(loaded, log, h.get('caves'))                                   # levels in their own slot (user 2026-11-30)
    from . import extras as XT                                                    # the Build tab's extras (user 2026-10-27): data rows go into the first map
    x_edits = XT.data_edits(h)
    if h.get('travel'):                                   # travel map redirects (travel.py, 2026-12-08): rows of the mod's first map pak
        from . import travel as TR, newarea as _NA
        _new = {_NA.new_id(_pj): (_pj.get('slot') or {}).get('map', '').split('/')[-1] for _m, _pj in loaded if _NA.is_new(_pj)}
        x_edits = list(x_edits) + TR.edits(h['travel'], _new, log)
    if XT.chosen(h):
        log('extras: ' + ', '.join(e['name'] for e, _ in XT.chosen(h)))
        for nm_, twin in XT.twins_enabled(h, mod):
            log('  NOTE: "%s" is also enabled on its own in the emulator (mod %s): turn that one off, or it runs twice' % (nm_, twin))
    members = {}
    for i, (m, proj) in enumerate(loaded):
        if only and only in maps and m not in group and not (proj.get('slot') or {}).get('dataOnly'):
            continue                                                             # Test this level: the other maps are not in the test mod (2026-12-05); a cave's floors are (2026-12-07)
        if only and only in maps and m != only and False:                        # (before 2026-12-05: kept as built last time, or built again)
            pm = prev_members.get(m) or {}
            why = None if pm else 'it has no earlier build'
            if not why and pm.get('pakIndex') != base + PAK_STRIDE * i:
                why = 'its container numbers changed'
            if not why and pm.get('mod') != mod:
                why = 'the mod name changed'
            if not why and m in merged:
                why = 'it shares an area with another map of the hack (their lists are merged)'
            if not why and not all((prev / mod / f).exists() for f in pm.get('files') or []):
                why = 'files of its last build are missing'
            if not why:
                log('')
                log('=== map %d of %d: %s - not built again (only %s): its files of the last build are used ===' % (i + 1, len(maps), m, only))
                for f in pm.get('files') or []:
                    dst = mod_dir / f
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(prev / mod / f, dst)
                all_texts += pm.get('texts') or []
                members[m] = pm
                result['maps'][m] = {'reused': True}
                continue
            log('')
            log('  %s is built too (%s)' % (m, why))
        mo = dict(proj.get('build') or {})
        mo.update(pakIndex=base + PAK_STRIDE * i, install=False, release=False, collectTexts=True, fullBuild=bool(opts.get('fullBuild')),
                  modName='_hack_%s__%s' % (re.sub(r'[^A-Za-z0-9_-]+', '-', name), m), version=opts.get('version', h.get('version', '1.0')))
        log('')
        log('=== map %d of %d: %s ===' % (i + 1, len(maps), m))
        if m in merged:
            mo['_proj'] = merged[m]
        if i == 0 and x_edits:                                                   # data extras: rows in this map's own data pak
            base_proj = dict(mo.get('_proj') or proj)
            base_proj['dataEdits'] = list(base_proj.get('dataEdits') or []) + x_edits
            mo['_proj'] = base_proj
            log('  extras: %d data row edit(s) go into this map\'s pak' % len(x_edits))
        if i == 0 and h.get('redirects'):                                        # challenge / arena redirects (redirects.py): scene files in this map's pak
            mo['_proj'] = dict(mo.get('_proj') or proj, _sceneRedirects=h['redirects'])
        if new_levels and newcave.is_new(proj):                                  # every new level of the hack: shared tables + doors
            mo['_proj'] = dict(mo.get('_proj') or proj, _newLevels=new_levels)
        r = exporter.build(log, m, mo)
        all_texts += r.get('texts') or []
        mroot = exporter.BUILDS / mo['modName']
        built.append((m, mroot / 'stage', mroot / mo['modName'] / 'romfs/Carrot4/Content/Paks', proj))
        members[m] = {'pakIndex': mo['pakIndex'], 'mod': mod, 'texts': r.get('texts') or [], 'files': []}
        for f in (mroot / mo['modName']).rglob('*'):           # every member's containers go into the one mod folder (numbers never repeat)
            if f.is_file() and f.name not in ('BUILD-INFO.json', '.DS_Store'):
                members[m]['files'].append(f.relative_to(mroot / mo['modName']).as_posix())
                dst = mod_dir / f.relative_to(mroot / mo['modName'])
                dst.parent.mkdir(parents=True, exist_ok=True)
                if dst.exists():
                    raise RuntimeError('two maps made the same file %s' % dst.name)
                shutil.copy2(f, dst)
        result['maps'][m] = {k: v for k, v in r.items() if k in ('slot', 'steps')}
        if r.get('slot'):
            result['slots'].append({'project': m, 'slot': r['slot'], 'edit': bool((proj.get('slot') or {}).get('edit') or (proj.get('slot') or {}).get('append')),
                                    'dataOnly': bool((proj.get('slot') or {}).get('dataOnly'))})
    # texts of every map (menu names, dialogue ...) in one text pak, after all member paks
    if all_texts:
        merged = {}
        for t in all_texts:
            merged[(t['table'], t['key'])] = t
        log('')
        log('=== texts of all maps ===')
        idx = base + PAK_STRIDE * len(maps)
        result['texts'] = texts.export({'texts': list(merged.values()), 'build': {'pakIndex': idx}}, paks, out_root / 'text_work', log)
    from . import textmerge                                         # names / texts of every map in one set of tables (the highest pak alone would win)
    tm = textmerge.merge(paks, out_root / 'text_work', log)
    if tm:
        result['textMerge'] = tm
    ov = [(f, ms) for f, ms in overlaps([(m, st, pk) for m, st, pk, _ in built if st is not None])
          if merged_files.get(f.split('/')[-1]) != ms[-1] and not (tm and '/Localization/' in '/' + f)]             # a merged list holds the changes of every map: not a clash
    result['overlaps'] = [{'file': f, 'maps': ms} for f, ms in ov]
    for f, ms in ov[:20]:
        log('  NOTE: %s and %s both change %s - the game uses the one of %s' % (', '.join(ms[:-1]), ms[-1], f.split('/')[-1], ms[-1]))
    if len(ov) > 20:
        log('  NOTE: %d more files are changed by more than one map' % (len(ov) - 20))
    hx = h
    # 'Test this level' (2026-11-30): the level the game jumps to after the save loads, and the code extra that does it; any other build has neither
    hx = dict(hx, extras={k: v for k, v in (hx.get('extras') or {}).items() if k not in ('test-level', 'new-levels')})      # both automatic (2026-12-07: a tick is ignored)
    tm = opts.get('testMap')
    if tm and tm in maps:
        from . import levelrules as LR
        tp = P.load_json(tm)
        tsl = (tp.get('slot') or {}).get('map')
        from . import mapswap
        if tsl and mapswap.into(tp) and not tp.get('newEntry'):          # in another game map's place (2026-12-08): the test goes there
            tsl = mapswap.into(tp)
        if tsl and not (tp.get('slot') or {}).get('dataOnly'):
            _, tscene = LR.level_ident(tp, tsl)
            tfile = mod_dir / 'romfs' / 'testlevel' / 'level.txt'
            tfile.parent.mkdir(parents=True, exist_ok=True)
            ttitle = re.sub(r'[^ -~]', '', tp.get('menuName') or tm)[:40]
            # line 3 'tools': the Test window's 'Test tools in the game' (test-level.cpp: hold L + R, press Minus; 2026-12-07)
            tfile.write_text('%s\n%s\n%s' % (tscene, ttitle, 'tools\n' if opts.get('testTools') else ''))
            if opts.get('testTools'):
                log('  test tools: in the game hold L + R and press Minus (fly, landing spots, floors, restart, grow Oatchi, reset the map save)')
            hx = dict(hx, extras=dict(hx.get('extras') or {}, **{'test-level': True}))
            result['testLevel'] = {'scene': tscene, 'title': ttitle}
            log('  test: the game starts save E by itself (no title / file screen, nothing pressed) and goes to %s (%s)' % (tscene, ttitle))
            try:                                       # the test save E (backend/testsave.py; user 2026-12-06)
                from . import testsave
                result['testSave'] = testsave.build(mod_dir, {'oatchi': opts.get('testOatchi'), 'scene': tscene}, log)
            except Exception as ex:
                log('  WARNING: no test save E (%s) - the test loads the save you pick' % ex)
    from . import newarea
    n_new = len(new_levels) + sum(1 for _, pj in loaded if newarea.is_new(pj))      # + new overworld levels (2026-12-06)
    if n_new:                          # new levels: the game finds them only with this code extra - always on then (user 2026-12-05, no off switch)
        hx = dict(hx, extras=dict(hx.get('extras') or {}, **{'new-levels': True}))
        log('  extras: "New levels" is on (this mod has %d new level%s)' % (n_new, '' if n_new == 1 else 's'))
    _r0 = None
    try:
        from . import install as _INS
        _r0 = _INS.mods_root()
    except Exception:
        pass
    _same = [full_mod] + (sorted(p.name for p in _r0.iterdir() if p.is_dir() and (p.name.startswith('test-' + full_mod + '-') or p.name.startswith(full_mod + '-test-'))) if _r0 and _r0.exists() else [])
    xc = XT.build_code(hx, mod, mod_dir, log, release=bool(opts.get('release')), same_mod=_same)     # code extras: one subsdk + main.npdm in the same mod
    if xc:
        result['extras'] = xc
    try:
        (out_root / 'members.json').write_text(json.dumps(members, default=str))
    except Exception as ex:
        log('  note: the maps\' build list was not kept (%s) - the next "only this map" build builds every map' % ex)
    shutil.rmtree(prev, ignore_errors=True)
    (mod_dir / 'BUILD-INFO.json').write_text(json.dumps({'hack': name, 'maps': maps, 'built': time.strftime('%F %T'), 'game': config.GAME_VERSION,
                                                       'version': opts.get('version', '1.0')}, indent=1))
    log('')
    log('[output]')
    if opts.get('install', True):
        from . import install as INS                                 # Ryujinx, another emulator, any folder or a Switch SD card (Help > Setup)
        dst = INS.install(mod_dir, mod, log)
        if dst:
            result['installed'] = dst
            try:                                                     # the full mod and its one-level tests: only one of them on
                r0 = INS.mods_root()
                tests = sorted(p.name for p in r0.iterdir() if p.is_dir() and (p.name.startswith('test-' + full_mod + '-') or p.name.startswith(full_mod + '-test-'))) if r0 and r0.exists() else []
                INS.ryujinx_switch(mod, ([full_mod] if mod != full_mod else []) + tests, log)
            except Exception as ex:
                log('  NOTE: the other installs of this mod were not switched off (%s)' % ex)
            result['target'] = INS.target()
            if not INS.target()['savesReset']:
                log('  NOTE: the game only reads new placements on maps your save has not visited yet; the editor resets that only in emulator saves, not for %s.' % INS.name())
            for s in result['slots'] if INS.target()['savesReset'] and not result.get('testSave') else []:   # (a test with save E: the player's saves are not used)   # the game reloads what a map generated last time: reset the maps this hack changes
                if s['dataOnly'] or (s['edit'] and not opts.get('resetGen')):
                    continue
                try:
                    from . import saves
                    saves.reset_map_generation(s['slot'].rstrip('/').split('/')[-1], log)
                except Exception as ex:
                    log('  note: could not reset the saved map generation of %s: %s' % (s['slot'], ex))
    if opts.get('release', False):
        import zipfile
        rel = out_root / (mod + '-v' + str(opts.get('version', '1.0')) + '.zip')
        with zipfile.ZipFile(rel, 'w', zipfile.ZIP_DEFLATED) as z:
            from . import madewith
            z.comment = madewith.text().encode()           # "Made with OnionWorks ..." (user 2026-12-08)
            for f in sorted(mod_dir.rglob('*')):
                if f.is_file() and f.name not in ('BUILD-INFO.json', '.DS_Store'):
                    z.write(f, str(Path(mod) / f.relative_to(mod_dir)))
        dst = config.RELEASE / 'map-mods'
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rel, dst / rel.name)
        result['release'] = str(dst / rel.name)
        log('  release zip: ' + str(dst / rel.name))
    for m, *_ in built:                                             # the per-map work folders are not needed any more (keepWork: kept for checks)
        if opts.get('keepWork'):
            continue
        shutil.rmtree(exporter.BUILDS / ('_hack_%s__%s' % (re.sub(r'[^A-Za-z0-9_-]+', '-', name), m)), ignore_errors=True)
    log('done in %.1f s' % (time.time() - t0))
    result['folder'] = str(mod_dir)
    return result


def show_folder(name):
    """opens the hack's folder in Finder / Explorer / the file manager (user 2026-10-19: "make me see the folder")"""
    import sys
    d = folder(name)
    if not d.exists():
        raise FileNotFoundError('no hack ' + name)
    cmd = ['open', str(d)] if sys.platform == 'darwin' else ['explorer', str(d)] if os.name == 'nt' else ['xdg-open', str(d)]
    subprocess.Popen(cmd)
    return {'ok': True, 'folder': str(d)}
