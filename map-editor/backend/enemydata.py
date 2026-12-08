"""Enemy workshop backend: everything the game stores about one enemy type, editable.

  settings   every component of the enemy blueprint (AI / behaviour, movement, life & hits, Pikmin interaction ...) and the class defaults,
             with inherited and nested settings, from the reflection dump (types, enum choices) and the asset dump (values):
             source 'this' (this enemy's file), 'parent' (its base blueprint) or 'default' (C++ default, not stored: shown empty)
  tables     every data-table row of the enemy (rows named by its CID: DT_TekiParameter, drops, Piklopedia, textures ...)
  texts      Piklopedia name / descriptions / scientific + family name
  placed     where the game places it (maps, counts)
Edits are normal project dataEdits {asset, export, prop, type, enum?, parents?, was}; 'parents' lets the writer create struct blocks the
file does not store yet (p4kit.patch.set_path)."""
import json, re, sys, threading
from functools import lru_cache
from . import config, gamedata as GD

if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))

ROOT = config.ASSETS_JSON / 'Carrot4/Content'
SCALAR = ('Float', 'Int', 'Bool', 'Name', 'Str', 'Enum', 'Byte', 'Double', 'Int64', 'UInt32', 'Int16', 'UInt16', 'Int8')
SKIP_COMPONENTS = re.compile(r'^(Ak|Cak|SCS_|InheritableComponentHandler|SimpleConstructionScript|DefaultSceneRoot|PointerAssist)')
TREASURE_TEXTS = [('OtakaraName', 'Name'), ('OtakaraName_PictureBook', 'Name (Treasure Catalog)'), ('OtakaraName_Result', 'Name (result screen)'), ('OtakaraDesc', 'Description'),
                  ('OtakaraDescOlimar', "Olimar's note"), ('OtakaraDescLouie', "Louie's note")]
TEXT_TABLES = [('GenseiName', 'Name'), ('GenseiScientificName', 'Scientific name'), ('GenseiFamilyName', 'Family'), ('GenseiDesc', 'Piklopedia note'),
               ('GenseiDescOlimar', "Olimar's note"), ('GenseiDescLouie', "Louie's note")]
TAB_OF = [  # component class pattern -> tab
    (r'AIComponent$', 'Behaviour'), (r'^CarrotMoveComponent$', 'Movement'), (r'^LifeComponent$', 'Health & hits'), (r'Affordance', 'Pikmin interaction'),
    (r'Strategy', 'Drops & rewards'), (r'Carcass', 'Carcass'), (r'Sphere|Capsule|Box|CollTree', 'Collision'), (r'SkeletalMesh', 'Model'),
]
GROUP_HELP = {'TekiAIParameter': 'general enemy behaviour', 'SearchAreaCaution': 'notices Pikmin within', 'SearchAreaRest': 'rest / sleep search', 'Territory': 'territory (leaves it -> goes home)',
              'AIWanderParameter': 'wandering', 'AIFlickParameter': 'shaking Pikmin off', 'AttackParameter': 'attack', 'DropParameter': 'what it drops', 'NightDropParameter': 'night drops',
              'CarryParameter': 'carrying (its carcass)', 'DangerParameter': 'danger for Pikmin', 'CarrotMoveParameter': 'movement', 'MaxSpeed': 'walk speed'}
_lock = threading.Lock()


def _asset_of(cls):
    return cls.split('.')[0].replace('/Game/', '')                      # Carrot4/Placeables/Teki/GKochappy


def _exports(asset):
    try:
        return GD._exports(asset)
    except FileNotFoundError:
        return {}


def _parent_asset(asset):
    name = asset.split('/')[-1]
    e = _exports(asset).get(name + '_C') or {}
    sup = e.get('super') or ''
    if sup.startswith('/Game/'):
        return sup.split('.')[0].replace('/Game/', '')
    return None


def _chain(asset):
    out, a = [], asset
    while a and len(out) < 6:
        out.append(a); a = _parent_asset(a)
    return out


def _cls_chain(cname):
    cl = GD._reflection()[0]
    out = []
    while cname and cname in cl:
        out.append(cname); cname = cl[cname].get('super')
    return out


def _walk(type_name, values, parents_values, path, group, depth, out, parents):
    """flatten a reflected struct/class into editable rows"""
    for p in GD._props_of(type_name, include_super=True):
        nm, t = p['name'], p['type']
        if nm in ('UnderlyingType',):
            continue
        sub = path + [nm]
        mine = values.get(nm) if isinstance(values, dict) else None
        par = [pv.get(nm) if isinstance(pv, dict) else None for pv in parents_values]
        if t == 'Struct' and p.get('ref'):
            ref = p['ref'][1:] if p['ref'][:1] == 'F' and p['ref'][1:] in GD._reflection()[1] else p['ref']
            from p4kit import properties as P
            native = ref in P.NATIVE_STRUCTS
            if native:
                for k in P.NATIVE_FIELDS[ref]:
                    v = mine.get(k) if isinstance(mine, dict) else None
                    pv = next((x.get(k) for x in par if isinstance(x, dict) and k in x), None)
                    out.append(_row(sub + [k], group or nm, 'Float' if ref not in ('IntPoint', 'IntVector', 'Color', 'FrameNumber') else 'Int', None, v, pv, parents,
                                    native_missing=not isinstance(mine, dict)))
                continue
            if depth >= 4:
                continue
            _walk(ref, mine or {}, [x or {} for x in par], sub, group or nm, depth + 1, out, dict(parents, **{nm: ref}))
            continue
        if p.get('array_dim', 1) != 1 or t not in SCALAR:
            continue
        enum = p.get('ref') if t in ('Enum', 'Byte') and p.get('ref') else None
        pv = next((x for x in par if x is not None), None)
        out.append(_row(sub, group, t, enum, mine, pv, parents))


def _row(path, group, t, enum, mine, pv, parents, native_missing=False):
    src = 'this' if mine is not None else ('parent' if pv is not None else 'default')
    r = {'path': '.'.join(path), 'name': path[-1], 'group': group, 'type': t, 'value': mine if mine is not None else pv, 'source': src,
         'kind': GD.kind_for(t, enum), 'enumName': enum, 'enum': GD._enum_values(enum) if enum else None, 'parents': {k: v for k, v in parents.items() if k in path[:-1]}}
    if native_missing:
        r['readonly'] = 'stored as one block; only editable once the game file has it'
    return r


def components(cls):
    """[{export, cls, tab, rows}] for the enemy's own components + class defaults"""
    asset = _asset_of(cls)
    chain = _chain(asset)
    ex = _exports(asset)
    out = []
    # class defaults (Default__<Name>_C): CID, score, theme, rebirth ...
    name = asset.split('/')[-1]
    cdo = 'Default__%s_C' % name
    if cdo in ex:
        actor_cls = None
        for a in chain:                               # the native actor class of the blueprint chain
            sup = (_exports(a).get(a.split('/')[-1] + '_C') or {}).get('super') or ''
            if sup.startswith('/Script/'):
                actor_cls = sup.split('.')[-1]
                break
        rows = []
        if actor_cls:
            _walk(actor_cls, ex[cdo].get('properties') or {}, [(_exports(a).get('Default__%s_C' % a.split('/')[-1]) or {}).get('properties') or {} for a in chain[1:]],
                  [], '', 1, rows, {})
        rows = [r for r in rows if not re.match(r'^(bReplicates|bCanBeDamaged|Tags|Net|Replicat|bHidden|InitialLifeSpan|CustomTimeDilation|bAlwaysRelevant|bOnlyRelevant|bNet|Min|Spawn|Pivot|AutoReceive|Input|bBlock|bFind|bEnable|bGenerate|bAllow|bRelevant|bCan|bIgnore|bActor|bAuto|bCollide|bIs|Instigator|RayTracing)', r['path'])]
        out.append({'export': cdo, 'cls': actor_cls or '?', 'tab': 'General', 'rows': rows, 'asset': asset, 'sharedWith': []})
    seen = set()
    for a in chain:
        for en, e in _exports(a).items():
            c = e['class'].split('.')[-1]
            if not en.endswith('_GEN_VARIABLE') or SKIP_COMPONENTS.match(en) or en in seen:
                continue
            seen.add(en)
            if c not in GD._reflection()[0]:
                continue
            chainc = _cls_chain(c)
            if 'CarrotActorComponent' not in chainc and not re.search(r'Sphere|Capsule|Box|SkeletalMesh', c):
                continue
            mine = (ex.get(en) or {}).get('properties') or {}
            par = [(_exports(b).get(en) or {}).get('properties') or {} for b in chain[chain.index(a) + (0 if a != asset else 1):] if b != asset]
            rows = []
            if re.search(r'Sphere|Capsule|Box|SkeletalMesh', c):     # engine components: only size / scale / mesh look
                for f in ('RelativeScale3D', 'SphereRadius', 'CapsuleRadius', 'CapsuleHalfHeight', 'BoxExtent', 'RelativeLocation'):
                    pr = next((p for p in GD._props_of(c) if p['name'] == f), None)
                    if pr:
                        tmp = []
                        _walk_one(pr, mine, par, tmp)
                        rows += tmp
            else:
                _walk(c, mine, par, [], '', 1, rows, {})
            if not rows:
                continue
            tab = next((t for rx, t in TAB_OF if re.search(rx, c)), 'Other parts')
            owner = 'this enemy' if en in ex else a.split('/')[-1]
            sharers = [] if en in ex else _children_of(a)
            forbidden = any(b in a for b in GD.FORBIDDEN_BASES) and en not in ex
            out.append({'export': en, 'cls': c, 'tab': tab, 'rows': rows, 'definedIn': owner, 'asset': asset if en in ex else a, 'sharedWith': sharers, 'forbidden': forbidden})
    return out


def _walk_one(prop, mine, par, out):
    nm = prop['name']
    if prop['type'] == 'Struct':
        from p4kit import properties as P
        ref = prop['ref'][1:] if prop['ref'][:1] == 'F' else prop['ref']
        v = mine.get(nm)
        pv = next((x.get(nm) for x in par if nm in x), None)
        for k in P.NATIVE_FIELDS.get(ref, ()):
            out.append(_row([nm, k], nm, 'Float', None, v.get(k) if isinstance(v, dict) else None, pv.get(k) if isinstance(pv, dict) else None, {}, native_missing=not isinstance(v, dict)))
    elif prop['type'] in SCALAR:
        out.append(_row([nm], '', prop['type'], None, mine.get(nm), next((x.get(nm) for x in par if nm in x), None), {}))


@lru_cache(maxsize=1)
def _parents_map():
    out = {}
    for f in (ROOT / 'Carrot4/Placeables').rglob('G*.uasset.json'):
        a = f.relative_to(ROOT).as_posix().replace('.uasset.json', '')
        p = _parent_asset(a)
        if p:
            out.setdefault(p, []).append(a)
    return out


def _children_of(asset):
    """every blueprint that inherits from asset (directly or not): the enemies a change of a base part affects"""
    out, todo = [], [asset]
    while todo:
        for c in _parents_map().get(todo.pop(), []):
            out.append(c.split('/')[-1]); todo.append(c)
    return sorted(out)


# ------------------------------------------------------------------------------------------------ tables, texts, placements
@lru_cache(maxsize=1)
def _row_index():
    """row name -> [table asset] over every data table of the game (one scan, cached on disk)"""
    cp = config.CACHE / 'dt_row_index.json'
    if cp.exists():
        return json.load(open(cp))
    out = {}
    for f in (ROOT / 'Carrot4').rglob('DT_*.uasset.json'):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        for e in d.get('exports', []):
            for k in (e.get('rows') or {}):
                out.setdefault(k.upper(), []).append(f.relative_to(ROOT).as_posix().replace('.uasset.json', ''))
    json.dump(out, open(cp, 'w'))
    return out


def cid_of(cls):
    asset = _asset_of(cls)
    for a in _chain(asset):
        v = (_exports(a).get('Default__%s_C' % a.split('/')[-1]) or {}).get('properties', {}).get('CID')
        if v:
            return str(v)
    return None


def tables(cid, cls=None):
    from . import datatables as DT
    out = []
    keys = [cid, cid + '_NIGHT', 'NIGHT' + cid] if cid else []
    if cls:
        keys.append(cls.split('.')[-1])                          # tables keyed by class name (GKochappy_C)
    for key in keys:
        for t in _row_index().get(key.upper(), []):
            real = next((k for k in DT.rows(t) if k.upper() == key.upper()), None)
            if not real:
                continue
            out.append(row_view(t, real))
    return out


def row_view(t, real):
    """one data-table row as editable fields: flat scalars + nested values (reflection of the row struct) + names of the rest"""
    from . import datatables as DT
    if True:
        if True:
            row = DT.row(t, real)
            fields = [{'name': k, 'value': v, 'type': 'Bool' if isinstance(v, bool) else 'Int' if isinstance(v, int) else 'Float' if isinstance(v, float) else 'Str' if isinstance(v, str) else None}
                      for k, v in (row or {}).items()]
            deep = []
            try:                                                 # nested values (vectors, camera / stage settings ...) through the row struct's reflection
                d = json.load(open(ROOT / (t + '.uasset.json')))
                rs = ((d['exports'][0].get('properties') or {}).get('RowStruct') or {}).get('object', '').split('.')[-1]
                raw = (d['exports'][0].get('rows') or {}).get(real) or {}
                if rs:
                    rows = []
                    _walk(rs, raw, [], [], '', 1, rows, {})
                    flat = {f['name'] for f in fields if f['type']}
                    deep = [r for r in rows if r['path'] not in flat and r['source'] == 'this'
                            and not (isinstance(r.get('value'), dict) and 'raw_bytes' in r['value'])]       # a value not read (a map / list of the game's own layout) is no number to type
                                                                                                             # (2026-10-30: Start items 'Items' was offered as a number, the edit could never be built)
            except Exception:
                deep = []
            raw_names = list(raw.keys()) if 'raw' in dir() else []
            return {'table': t, 'row': real, 'fields': [f for f in fields if f['type']], 'deep': deep,
                    'other': [k for k in raw_names if k not in {f['name'] for f in fields if f['type']} and not any(r['path'].startswith(k + '.') for r in deep)]}


def texts_of(cid, kind='Enemy'):
    from . import texts
    out = []
    if not cid:
        return out
    for tb, label in (TREASURE_TEXTS if kind == 'Treasure' else TEXT_TABLES):
        try:
            e = next((x for x in texts.entries(tb, cid, 50) if x['key'].upper() == cid.upper()), None)
        except Exception:
            e = None
        out.append({'table': tb, 'label': label, 'key': e['key'] if e else cid, 'text': e['text'] if e else ''})
    return out


@lru_cache(maxsize=1)
def _placed_index():
    from . import gameindex
    out = {}
    for m in gameindex.list_maps():
        for f in sorted((config.MAPS_ROOT / m['id'] / 'ActorPlacementInfo').glob('AP_*.uasset.json')):
            try:
                d = json.load(open(f))
            except Exception:
                continue
            for e in d['exports']:
                for g in (e.get('properties') or {}).get('ActorGeneratorList') or []:
                    c = g['SoftRefActorClass']['soft']
                    rec = out.setdefault(c, {}).setdefault(m['id'], [0, 0])
                    rec[0] += 1; rec[1] += int((g.get('GenerateInfo') or {}).get('GenerateNum') or 1)
    return out


def placed(cls):
    return [{'map': k, 'entries': v[0], 'count': v[1]} for k, v in sorted(_placed_index().get(cls, {}).items(), key=lambda kv: -kv[1][1])]


# ------------------------------------------------------------------------------------------------ API
def enemy_list():
    from . import library
    out = []
    for it in library.library():
        if (it['group'] in ('Enemies', 'Custom') and it['category'] == 'Enemy') or it['category'] in ('Pikmin', 'Treasure'):
            out.append({'cls': it['cls'], 'name': it['name'], 'short': it['short'], 'icon': it.get('icon'), 'mesh': it.get('mesh'), 'glyph': it.get('glyph'),
                        'custom': it.get('custom'), 'apexId': it.get('apexId'), 'base': it.get('base'), 'count': it.get('count', 0), 'color': it.get('color'), 'kind': it['category'] if it['category'] in ('Pikmin', 'Treasure') else 'Enemy'})
    out += _extra_pikmin({x['cls'] for x in out})
    return out


def _extra_pikmin(have):
    """Pikmin types the game never places in a map (Purple, White, Rock, Ice, Glow ...): listed from the Pikmin blueprints"""
    from . import library
    out = []
    for label, short in GD.PIKMIN_TYPES:
        cls = '/Game/Carrot4/Placeables/Pikmin/%s.%s_C' % (short, short)
        if cls in have or short in GD.NOT_PLACEABLE_PIKMIN or not (ROOT / ('Carrot4/Placeables/Pikmin/%s.uasset.json' % short)).exists():
            continue
        if not library.icon_path(short).exists():
            try:
                library.export_game_icons([short])
            except Exception:
                pass
        out.append({'cls': cls, 'name': label + ' Pikmin', 'short': short, 'icon': short if library.icon_path(short).exists() else None, 'mesh': None, 'glyph': None,
                    'custom': None, 'base': None, 'count': 0, 'color': '#ff8f6b', 'kind': 'Pikmin'})
    return out


def detail(cls, base=None, clone=None):
    """clone = id of a project enemy copy (Enemy designer / Copy as a new enemy): its settings start from the base enemy and
    every edit is written to the COPY's own class / stat row / texts (they exist in the build after the copy step)"""
    from . import library, enemies as EN
    it = library.lookup(cls) or {}
    src = base or it.get('base') or EN.CUSTOM_CLASS.get(cls) or cls
    cid = cid_of(src)
    from . import gameindex
    kind = 'Treasure' if (gameindex.catalog_lookup().get(src) or {}).get('category') == 'Treasure' else 'Enemy'
    comps, tabs, txts = components(src), tables(cid, src), texts_of(cid, kind)
    readonly = None
    if clone:
        e = {'id': clone, 'base': src}
        new_asset = _asset_of(EN.class_path(e)); host = _asset_of(src); ncid = EN.cid_of(e)
        for c in comps:
            if c['asset'] == host:
                c['asset'] = new_asset
                if c['export'] == 'Default__%s_C' % host.split('/')[-1]:
                    c['export'] = 'Default__%s_C' % new_asset.split('/')[-1]
        for t in tabs:
            if t['row'] == cid:
                t['row'] = ncid
        tabs = [t for t in tabs if t['row'] == ncid and re.search(r'DT_(TekiParameter|ActorTexture)$', t['table'])]   # the rows the copy step creates
        for t in txts:
            t['key'] = ncid
        cid = ncid
    elif it.get('custom') == 'apex':
        readonly = 'Apex creature: these tabs show the game enemy it is built on (read-only). Its own values are in the "Apex settings" tab (apex-framework/enemies/%s.enemy.json).' % it.get('apexId')
    return {'cls': cls, 'source': src, 'name': it.get('name') or cls.split('.')[-1], 'cid': cid, 'asset': _asset_of(src),
            'components': comps, 'tables': tabs, 'texts': txts, 'placed': placed(cls),
            'custom': 'project' if clone else it.get('custom'), 'apexId': it.get('apexId'), 'requires': it.get('requires'), 'help': GROUP_HELP, 'readonly': readonly,
            'forbidden': any(b in _asset_of(src) for b in GD.FORBIDDEN_BASES)}
