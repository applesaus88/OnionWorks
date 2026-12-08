"""Enemies (and other new objects) from installed mods (user 2026-10-19: "if the map and enemy is already built as a mod ... with the Apex enemies only edit
the basic stats and not the code"). No Unreal or Blender: the mod's files are only read.
  * every installed mod is unpacked once (cache/modlib/<mod>, redone when its containers change) and searched for NEW placeable classes (not in the game)
  * each one: its id (CID), name (the mod's own name text), host (the game enemy with the same AI component - placements start from that enemy's entry),
    and its stats row in the mod's copy of DT_TekiParameter
  * a map that places one, or edits its stats, USES that mod: data edits then start from the mod's copy of the table (not the game's), and the hack's
    containers are numbered above the mod's (the highest number wins), so the edits are not hidden by the mod. The mod stays enabled for its model / code."""
import json, re
from pathlib import Path
from . import config

LIB = config.CACHE / 'modlib'
TEKI = 'Carrot4/Core/GActor/DT_TekiParameter'
_num = re.compile(r'_(\d+)_P\.(pak|utoc)$')
_scan = None


def _stamp(mod: Path):
    return sorted([f.relative_to(mod).as_posix(), f.stat().st_size, int(f.stat().st_mtime)] for f in mod.rglob('*') if f.is_file() and f.suffix in ('.pak', '.utoc', '.ucas'))


def _work(mod: Path, log=lambda m: None):
    """the mod unpacked into plain game files (cached)"""
    from . import modimport as MI
    w = LIB / re.sub(r'[^A-Za-z0-9_.-]', '_', mod.name)
    st = _stamp(mod)
    sf = w / '.stamp.json'
    if sf.exists() and json.loads(sf.read_text()) == st:
        return w
    import shutil
    if w.exists():
        shutil.rmtree(w)
    MI._unpack(mod, w, log)
    sf.write_text(json.dumps(st))
    return w


def _content(w: Path):
    """the folder that holds Carrot4/... inside an unpacked mod"""
    for p in w.rglob('Carrot4/Content'):
        if p.is_dir():
            return p
    return None


_AI = None


def _ai_index():
    """AI component class -> the game enemy that uses it (the host for placements)"""
    global _AI
    if _AI is None:
        _AI = {}
        root = config.ASSETS_JSON / 'Carrot4/Content/Carrot4/Placeables'
        files = sorted(root.rglob('G*.uasset.json'), key=lambda p: ('/Teki/' not in p.as_posix(), len(p.name)))      # enemies first, then the shortest (plainest) class
        for f in files:
            try:
                ims = json.load(open(f)).get('imports', [])
            except Exception:
                continue
            short = f.name.split('.')[0]
            for i in ims:
                if isinstance(i, str) and re.search(r'\.[A-Za-z0-9]+AIComponent$', i) and not i.split('.')[-1].startswith('Default__'):
                    pk = '/Game/' + f.relative_to(config.ASSETS_JSON / 'Carrot4/Content').as_posix().split('.')[0]
                    _AI.setdefault(i.split('.')[-1], '%s.%s_C' % (pk, short))
    return _AI


def _names(mod: Path):
    """{key: text} of the mod's own name tables (GenseiName / ItemName / OtakaraName, en-US)"""
    import subprocess
    from .treasures import REPAK
    from p4kit import locres as LOC
    out = {}
    for pak in mod.rglob('*.pak'):
        lst = subprocess.run([str(REPAK), 'list', str(pak)], capture_output=True, text=True).stdout.split()
        for rel in lst:
            if rel.endswith('.locres') and '/en-US/' in rel and re.search(r'/(GenseiName|ItemName|OtakaraName)/', rel):
                data = subprocess.run([str(REPAK), 'get', str(pak), rel], capture_output=True).stdout
                try:
                    for ns, keys in LOC.Locres(data).ns:
                        for k in keys:
                            out.setdefault(k[0], re.sub(r'\[UE:Meta[^\]]*\]', '', k[2]).strip())
                except Exception:
                    pass
    return out


def scan_mod(mod: Path, log=lambda m: None):
    from p4kit.uasset import Package
    w = _work(mod, log)
    c = _content(w)
    if c is None:
        return []
    out, names = [], None
    teki = c / (TEKI + '.uasset')
    # every blueprint class of the mod, not only G* (2026-11-10: the Apex bulb is 'PhosbatBulb' - it was never found, its objects had no type)
    for f in sorted((c / 'Carrot4/Placeables').rglob('*.uasset')) if (c / 'Carrot4/Placeables').exists() else []:
        rel = f.relative_to(c.parent)                                # Content/Carrot4/Placeables/...
        if (config.LEGACY / 'Carrot4' / rel).exists():
            continue                                                 # the game's own class (changed by the mod): not new
        short = f.stem
        try:
            pkg = Package.load(f).parse_exports()
        except Exception as ex:
            log('  %s: %s' % (short, ex)); continue
        if not any(str(e.get('name', '')) == short + '_C' for e in pkg.exports):
            continue                                                 # a data table, material ... in Placeables: not a class
        cid = None
        for e in pkg.exports:
            if str(e.get('name', '')) == 'Default__%s_C' % short:
                for p in getattr(e.get('body'), 'props', []) or []:
                    if str(p.name) == 'CID':
                        v = p.value; cid = str(getattr(v, 'text', None) or getattr(v, 'value', None) or v); break
        ai = next((str(i.get('name')) for i in pkg.imports if str(i.get('name', '')).endswith('AIComponent') and not str(i.get('name')).startswith('Default__')), None)
        host = _ai_index().get(ai) if ai else None
        if names is None:
            names = _names(mod)
        sub = str(rel.parent).split('Placeables/')[-1]
        pkgpath = '/Game/Carrot4/' + str(rel.with_suffix(''))[len('Content/Carrot4/'):]
        out.append({'mod': mod.name, 'cls': '%s.%s_C' % (pkgpath, short), 'short': short, 'cid': cid, 'ai': ai, 'host': host,
                    'name': names.get(cid or '', '') or names.get(short, '') or re.sub(r'([a-z])([A-Z])', r'\1 \2', re.sub(r'^G(TekP4|Apex)?', '', short)).capitalize(), 'category': 'Enemy' if sub.startswith('Teki') else 'Object',
                    'statsRow': cid if cid and teki.exists() and cid in _rows(teki) and cid not in _game_rows() else None})      # only a row the mod ADDS (not a shared game row)
    return out


_GR = None


def _game_rows():
    global _GR
    if _GR is None:
        _GR = set(_rows(config.LEGACY / ('Carrot4/Content/' + TEKI + '.uasset')))
    return _GR


def _rows(path: Path):
    from p4kit.uasset import Package
    from p4kit import patch as PATCH
    body = PATCH.pick_export(Package.load(path).parse_exports(), None)
    return {str(n): rp for n, rp in body.rows}


def apex_dirs():
    """the Apex creatures mod chosen in Help > Setup (settings 'apex_mod', user 2026-11-11: "a specific folder to select the apex creatures mod. So
    that the editor can grab them from that or otherwise just load the pikmin 3 placeholders"): one mod folder (romfs/ inside) or a folder of mods"""
    p = config.SETTINGS.get('apex_mod')
    if not p:
        return []
    p = Path(p).expanduser()
    if not p.is_dir():
        return []
    if (p / 'romfs').is_dir():
        return [p]
    return sorted(d for d in p.iterdir() if d.is_dir() and (d / 'romfs').is_dir())


def mod_dir(name):
    """an installed mod's folder by name: Ryujinx's mods, else the chosen Apex creatures folder"""
    d = config.RYUJINX_MODS / name
    if d.exists():
        return d
    return next((x for x in apex_dirs() if x.name == name), d)


def scan_all(log=lambda m: None, refresh=False):
    """[items] of every installed mod (cached in memory and on disk; a mod is unpacked again only when its containers changed)"""
    global _scan
    if _scan is not None and not refresh:
        return _scan
    items = []
    dirs = sorted(p for p in config.RYUJINX_MODS.iterdir() if p.is_dir()) if config.RYUJINX_MODS.exists() else []
    seen = {d.resolve() for d in dirs}
    dirs += [d for d in apex_dirs() if d.resolve() not in seen]          # the Apex creatures mod chosen in Help > Setup, wherever it is
    if dirs:
        for mod in dirs:
            if not any(mod.rglob('*.utoc')) and not any(mod.rglob('*.pak')):
                continue
            cf = LIB / (re.sub(r'[^A-Za-z0-9_.-]', '_', mod.name) + '.items2.json')      # 2: every class, not only G* (older lists are read again)
            st = _stamp(mod)
            try:
                if cf.exists() and json.loads(cf.read_text())['stamp'] == st:
                    items += json.loads(cf.read_text())['items']; continue
            except Exception:
                pass
            try:
                its = scan_mod(mod, log)
            except Exception as ex:
                log('  %s: could not read (%s)' % (mod.name, ex))
                continue                                         # not cached: a failed read (2026-11-10) must not stick as "this mod has nothing"
            LIB.mkdir(parents=True, exist_ok=True)
            cf.write_text(json.dumps({'stamp': st, 'items': its}))
            items += its
    _scan = items
    register(items)
    return items


def register(items=None):
    """placements of a mod's class start from its host enemy's entry"""
    from . import enemies, gates
    for it in items if items is not None else scan_all():
        if it.get('host'):
            (enemies.CUSTOM_CLASS if it['category'] == 'Enemy' else gates.CUSTOM_CLASS).setdefault(it['cls'], it['host'])


def item(cls):
    return next((i for i in scan_all() if i['cls'] == cls), None)


def _cover(classes):
    """{class: mod} - the fewest installed mods that carry these classes (a class can be in two mods: the Crushblat is in apex-crushblat-normal and
    in ported-enemies); ties go to a mod Ryujinx has on"""
    carriers = {}
    for i in scan_all():
        carriers.setdefault(i['cls'], set()).add(i['mod'])
    on = _enabled() or set()
    left, out = {c for c in classes if c in carriers}, {}
    while left:
        cand = {}
        for c in left:
            for m in carriers[c]:
                cand.setdefault(m, set()).add(c)
        m = max(cand, key=lambda k: (len(cand[k]), k in on, k))
        for c in cand[m]:
            out[c] = m
        left -= cand[m]
    return out


def _mods_json():
    return config.RYUJINX / 'games' / config.TITLE_ID.lower() / 'mods.json' if hasattr(config, 'RYUJINX') else None


def _enabled():
    """the mod folders Ryujinx has switched on (None when this is not Ryujinx / no list)"""
    try:
        from . import install as INS
        if INS.kind() != 'ryujinx':
            return None
        return {Path(e['path']).name for e in json.load(open(_mods_json()))['mods'] if e.get('enabled')}
    except Exception:
        return None


def code_slots(mod):
    d = mod_dir(mod) / 'exefs'
    return sorted(int(f.name[6:]) for f in d.glob('subsdk*') if f.name[6:].isdigit()) if d.exists() else []


def used_mods(proj):
    """the installed mods this map needs: it places one of their classes or edits one of their stats rows"""
    by_cls = _cover({e['cls'] for e in (proj.get('entities') or []) + (proj.get('modClassEdits') or []) if e.get('cls')})
    rows = {(TEKI, i['statsRow']): i['mod'] for i in scan_all() if i.get('statsRow')}
    out = {by_cls[e['cls']] for e in proj.get('entities', []) if e.get('cls') in by_cls}
    out |= {rows[(e['asset'], e.get('row'))] for e in proj.get('dataEdits') or [] if (e.get('asset'), e.get('row')) in rows}
    out |= {by_cls[e['cls']] for e in proj.get('modClassEdits') or [] if e.get('cls') in by_cls}
    return sorted(out)


def base_file(rel, mods):
    """the mod's copy of a game file (rel = 'Carrot4/Core/...', no extension) when one of the used mods carries it; the last mod (highest containers) wins"""
    best = None
    for m in sorted(mods, key=pak_top):
        c = _content(_work(mod_dir(m)))
        for ext in ('.uasset', '.umap'):
            p = c / (rel + ext) if c else None
            if p and p.exists():
                best = p
    return best


def pak_top(mod):
    """the highest container number of an installed mod"""
    d = mod_dir(mod)
    nums = [int(_num.search(f.name).group(1)) for f in d.rglob('*') if _num.search(f.name)] if d.exists() else []
    return max(nums or [0])


def stats(cls):
    """{asset, row, values} of a mod enemy's stats row (from the mod's copy of DT_TekiParameter)"""
    it = item(cls)
    if not it or not it.get('statsRow'):
        return None
    path = base_file(TEKI, [it['mod']])
    rp = _rows(path)[it['statsRow']]
    vals, types = {}, {}
    for p in rp:
        v = getattr(p, 'value', None)
        v = getattr(v, 'value', v)
        if isinstance(v, (int, float, bool)) or (isinstance(v, str) and '::' in v):
            vals[str(p.name)] = v; types[str(p.name)] = str(p.type)          # FloatProperty / IntProperty / UInt32Property ...
    return {'asset': TEKI, 'row': it['statsRow'], 'values': vals, 'types': types, 'mod': it['mod'], 'name': it['name']}


# ---------------------------------------------------------------- values inside the mod's own class file (J5): Life, AI, movement parts
PARTS = ('Life_GEN_VARIABLE', 'CarrotMove_GEN_VARIABLE', 'AttackAffordance_GEN_VARIABLE')


def _class_file(it):
    c = _content(_work(mod_dir(it['mod'])))
    rel = it['cls'].split('.')[0][len('/Game/'):]
    p = c / ('Carrot4/' + rel[len('Carrot4/'):] + '.uasset') if c else None
    return p if p and p.exists() else None


def blueprint(cls):
    """[{export, path, label, value, type}] - the plain numbers / switches of the class's Life, AI and movement parts (one struct level deep)"""
    from p4kit.uasset import Package
    it = item(cls)
    f = _class_file(it) if it else None
    if not f:
        return []
    out = []

    def walk(exp, props, path, depth):
        for p in props or []:
            v = getattr(p, 'value', None)
            name = str(p.name)
            if str(p.type) in ('FloatProperty', 'IntProperty', 'BoolProperty'):
                out.append({'export': exp, 'path': path + [name], 'label': ' · '.join(path + [name]), 'value': getattr(v, 'value', v), 'type': str(p.type)})
            elif str(p.type) == 'StructProperty' and depth < 2 and hasattr(v, 'props'):
                walk(exp, v.props, path + [name], depth + 1)
    for e in Package.load(f).parse_exports().exports:
        n = str(e['name'])
        if n in PARTS or n.endswith('AI_GEN_VARIABLE'):
            walk(n, getattr(e['body'], 'props', None), [], 0)
    return out


def export_class_edits(proj, stage, work, log):
    """proj['modClassEdits'] = [{cls, export, path, value}] -> the mod's class file with those values, at the same path (loads above the mod)"""
    from .treasures import uasset_edit
    by = {}
    for ed in proj.get('modClassEdits') or []:
        by.setdefault(ed['cls'], []).append(ed)
    out = {}
    for cls, lst in by.items():
        it = item(cls)
        f = _class_file(it) if it else None
        if not f:
            log('  %s: its mod is not installed, skipped' % cls.split('.')[-1]); continue
        rel = f.relative_to(_content(_work(mod_dir(it['mod']))).parent)
        dst = stage / 'Carrot4' / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        ops = [{'op': 'set_nested_value', 'export': ed['export'] if '.' in ed['export'] else '%s_C.%s' % (it['short'], ed['export']), 'path': ed['path'], 'value': ed['value']} for ed in lst]
        uasset_edit(f, dst, ops, work / ('modcls_' + it['short']))
        log('  %s (from mod %s): %d value(s) changed in its own class' % (it['name'], it['mod'], len(lst)))
        out[cls] = len(lst)
    return out
