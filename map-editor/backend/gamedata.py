"""Game Data editor backend (DESIGN_V2 G-A/G-B): schema from the game's reflection dump, current values from the asset json dump,
edits stored as project['dataEdits'] ({asset, export?, row?, prop, value, type?, enum?}) and written by datatables.apply on build.

Facts that shape the design (learned in earlier mods):
  * values equal to the C++ default are NOT serialised in an asset -> a missing field is shown as 'default' and can be ADDED on a child class
  * editing the shared base classes (GPikminBase, GDweevilBase ...) crashed the boot: this module only edits child classes and refuses known bases
  * LifeComponent / PikminComponent live in '<Name>_GEN_VARIABLE' exports of the actor blueprints."""
import json, re
from functools import lru_cache
from pathlib import Path
from . import config

SDK = config.SDK
ROOT = config.ASSETS_JSON / 'Carrot4/Content'
FORBIDDEN_BASES = ('Placeables/Pikmin/GPikminBase', 'Placeables/Teki/Base/')       # known to crash at boot when edited
KIND = {'Float': 'FloatProperty', 'Double': 'DoubleProperty', 'Int': 'IntProperty', 'Bool': 'BoolProperty', 'Name': 'NameProperty', 'Str': 'StrProperty',
        'Enum': 'EnumProperty', 'Byte': 'ByteProperty', 'Int64': 'Int64Property', 'UInt32': 'UInt32Property', 'UInt16': 'UInt16Property', 'Int16': 'Int16Property'}


# ---------------------------------------------------------------- schema (reflection dump)
@lru_cache(maxsize=1)
def _reflection():
    if not SDK.exists():                                       # a shared copy has no class list (it comes from a decompile of the game):
        return {}, {}, {}                                      # only the values that are in the assets are shown, nothing can be ADDED
    r = json.load(open(SDK))
    return ({c['name']: c for c in r['classes']}, {s['name']: s for s in r['structs']}, {e['name']: e for e in r['enums']})


def _enum_values(name):
    en = _reflection()[2]
    e = en.get(name) or (en.get(name[1:]) if name[:1] == 'E' and False else None)
    if not e:
        return []
    vals = e.get('values') or e.get('names') or e.get('entries') or []
    out = []
    for v in vals:
        n = v['name'] if isinstance(v, dict) else (v[0] if isinstance(v, (list, tuple)) else v)
        out.append(str(n).split('::')[-1])
    return [v for v in out if not v.endswith('_MAX') and v != 'MAX']


def _props_of(cls_name, include_super=True):
    classes, structs, _ = _reflection()
    out, seen = [], set()
    if cls_name and cls_name not in classes and cls_name not in structs and cls_name[:1] in 'FU' and cls_name[1:] in structs:
        cls_name = cls_name[1:]                                # reflection names structs without the C++ F prefix
    cur = classes.get(cls_name) or structs.get(cls_name)
    while cur:
        for p in cur['properties']:
            if p['name'] == 'UnderlyingType' or p['name'] in seen:
                continue
            seen.add(p['name'])
            out.append(p)
        sup = cur.get('super')
        cur = (classes.get(sup) or structs.get(sup)) if (include_super and sup) else None
    return out


def describe(cls_name):
    """fields of a reflected class/struct: [{name, type, ref, enum:[...]}] (arrays and objects flagged)"""
    res = []
    for p in _props_of(cls_name, include_super=False):
        d = {'name': p['name'], 'type': p['type'], 'ref': p.get('ref'), 'array': p.get('array_dim', 1) != 1 or p['type'] == 'Array'}
        if p['type'] in ('Enum', 'Byte') and p.get('ref'):
            d['enum'] = _enum_values(p['ref'])
        res.append(d)
    return res


# ---------------------------------------------------------------- reading assets (json dump)
def _asset_json(asset):
    f = ROOT / (asset + '.uasset.json')
    if not f.exists():
        raise FileNotFoundError(asset)
    return json.load(open(f))


@lru_cache(maxsize=64)
def _exports(asset):
    return {e['name']: e for e in _asset_json(asset)['exports']}


def export_props(asset, export):
    return (_exports(asset).get(export) or {}).get('properties') or {}


def find_export(asset, cls_suffix):
    """export of a given component class, e.g. PikminComponent -> its name"""
    for n, e in _exports(asset).items():
        if e['class'].endswith('.' + cls_suffix) and n.endswith('_GEN_VARIABLE'):
            return n
    return None


def _get(props, path):
    cur = props
    for part in path.split('.'):
        if not isinstance(cur, dict) or part not in cur:
            return None, False
        cur = cur[part]
    return cur, True


def fields(asset, export, cls_name, parent=None, only=None):
    """editable scalar fields of a component: current value (this asset, else its parent class, else 'default' = C++ default, not stored)"""
    mine = export_props(asset, export)
    par = {}
    if parent:
        try:
            par = export_props(parent, find_export(parent, cls_name) or export)
        except FileNotFoundError:
            par = {}
    out = []
    for f in describe(cls_name):
        if only and f['name'] not in only:
            continue
        if f['array'] or f['type'] not in ('Float', 'Int', 'Bool', 'Name', 'Str', 'Enum', 'Byte', 'Double', 'Struct'):
            continue
        if f['type'] == 'Struct':
            sub = describe(f['ref'])
            for g in sub:
                if g['array'] or g['type'] not in ('Float', 'Int', 'Bool', 'Enum', 'Byte', 'Double'):
                    continue
                path = f['name'] + '.' + g['name']
                v, ok = _get(mine, path)
                src = 'this'
                if not ok:
                    v, ok = _get(par, path); src = 'parent'
                out.append(dict(g, path=path, group=f['name'], value=v if ok else None, source=src if ok else 'default', structPresent=f['name'] in mine,
                                kind=kind_for(g['type'], g.get('ref')), enumName=g.get('ref') if g['type'] in ('Enum', 'Byte') else None))
            continue
        v, ok = (mine.get(f['name']), f['name'] in mine)
        src = 'this'
        if not ok:
            v, ok = par.get(f['name']), f['name'] in par; src = 'parent'
        out.append(dict(f, path=f['name'], group='', value=v if ok else None, source=src if ok else 'default', structPresent=True,
                        kind=kind_for(f['type'], f.get('ref')), enumName=f.get('ref') if f['type'] in ('Enum', 'Byte') else None))
    return out


# ---------------------------------------------------------------- Pikmin
PIKMIN_TYPES = [('Red', 'GPikminRed'), ('Yellow', 'GPikminYellow'), ('Blue', 'GPikminBlue'), ('Purple', 'GPikminPurple'), ('White', 'GPikminWhite'),
                ('Rock', 'GPikminRock'), ('Winged', 'GPikminWing'), ('Ice', 'GPikminIce'), ('Glow', 'GPikminPhoton'), ('Glow flash (not a Pikmin)', 'GPikminFlash')]
# GPikminFlash is no Pikmin: a plain GActor without a model (CID PIKMINFLASH), most likely the Glow Pikmin's flash (user 2026-10-30: 'pikmin flash is probably the
# glow pikmin'); its settings stay editable here, but it is not offered as a Pikmin to place (enemydata._extra_pikmin)
NOT_PLACEABLE_PIKMIN = {'GPikminFlash'}
PIKMIN_MAIN = ['AttackPower', 'DokuPower', 'CarryPower', 'Weight', 'WorkPower', 'DigPower', 'ThrowHeight', 'CarrySpeedFactor', 'PickSpeedFactor', 'WallMoveSpeedRate',
               'ColdTime', 'NoColdTime', 'FloatingTimeInWater', 'ShibireFlickGetupTime', 'FlashbangRate']
PIKMIN_RESIST = ['bWaterResist', 'bFireResist', 'bDenkiResist', 'bDokuResist', 'bFreezeResist', 'bShibireThunderResist', 'bInkResist']
PIKMIN_DIR = 'Carrot4/Content/Carrot4/Placeables/Pikmin/'


def pikmin_list():
    out = []
    for label, cls in PIKMIN_TYPES:
        asset = 'Carrot4/Placeables/Pikmin/' + cls
        if not (ROOT / (asset + '.uasset.json')).exists():
            continue
        out.append({'id': cls, 'label': label, 'asset': asset})
    return out


_PB = None


def _pikmin_builtin():
    """{field path: value} the game sets in C++ (decoded from the UPikminComponent constructor; backend/data/pikmin_builtin.json)"""
    global _PB
    if _PB is None:
        try:
            _PB = json.load(open(Path(__file__).parent / 'data' / 'pikmin_builtin.json'))
        except Exception:
            _PB = {}
    return _PB


def pikmin_detail(cls):
    asset = 'Carrot4/Placeables/Pikmin/' + cls
    exp = find_export(asset, 'PikminComponent') or 'Pikmin_GEN_VARIABLE'
    fl = fields(asset, exp, 'PikminComponent', parent='Carrot4/Placeables/Pikmin/GPikminBase')
    builtin = _pikmin_builtin()
    for f in fl:                                  # not stored in any file: the game's built-in number (UPikminComponent constructor, FUN_017fe2e0)
        if f.get('value') is None and f.get('source') == 'default' and f['path'] in builtin:
            f['value'] = builtin[f['path']]; f['source'] = 'built-in'
    byname = {f['path']: f for f in fl}
    res = {'asset': asset, 'export': exp, 'main': [byname[n] for n in PIKMIN_MAIN if n in byname], 'resist': [byname[n] for n in PIKMIN_RESIST if n in byname],
           'advanced': [f for f in fl if f['path'] not in PIKMIN_MAIN and f['path'] not in PIKMIN_RESIST]}
    res['speeds'] = pikmin_speeds(cls)
    return res


def pikmin_speeds(cls):
    """walk speeds etc. of the type from DT_PikminProperty (row name = colour)"""
    from . import datatables as DT
    rel = 'Carrot4/Core/GActor/DT_PikminProperty'
    rows = DT.rows(rel)
    key = cls.replace('GPikmin', '').upper()
    alias = {'WING': 'WING', 'PHOTON': 'PHOTON'}
    pick = [r for r in rows if key[:4] in r.upper()] or []
    return {'asset': rel, 'rows': {r: DT.row(rel, r) for r in pick[:2]}}


# ---------------------------------------------------------------- enemies
def teki_list():
    d = ROOT / 'Carrot4/Placeables/Teki'
    out = []
    for f in sorted(d.glob('G*.uasset.json')):
        n = f.name[:-len('.uasset.json')]
        out.append({'id': n, 'asset': 'Carrot4/Placeables/Teki/' + n})
    return out


def teki_detail(cls):
    asset = 'Carrot4/Placeables/Teki/' + cls
    exp = find_export(asset, 'LifeComponent')
    life = fields(asset, exp, 'LifeComponent') if exp else []
    from . import datatables as DT
    rel = 'Carrot4/Core/GActor/DT_TekiParameter'
    cid = None
    try:
        cid = str(export_props(asset, 'Default__%s_C' % cls).get('CID') or '')
    except Exception:
        pass
    row = None
    if cid and cid in set(DT.rows(rel)):
        row = DT.row(rel, cid)
    return {'asset': asset, 'lifeExport': exp, 'life': life, 'cid': cid, 'table': {'asset': rel, 'row': cid, 'values': row} if row else None,
            'forbidden': any(x in asset for x in FORBIDDEN_BASES)}


# ---------------------------------------------------------------- edits
def make_edit(asset, prop, value, export=None, row=None, kind=None, enum=None):
    e = {'asset': asset, 'prop': prop, 'value': value}
    if export:
        e['export'] = export
    if row:
        e['row'] = row
    if kind:
        e['type'] = kind
    if enum:
        e['enum'] = enum
    return e


def validate(edit):
    for bad in FORBIDDEN_BASES:
        if bad in edit['asset']:
            return 'refused: %s is a shared base class (editing it crashed the game at boot). Edit a child class instead.' % bad
    return None


def kind_for(ftype, ref):
    k = KIND.get(ftype)
    if ftype == 'Enum' or (ftype == 'Byte' and ref):
        return 'EnumProperty' if ftype == 'Enum' else 'ByteProperty'
    return k


def bulk(projectEdits, spec):
    """spec: {assets:[...], export, prop, op: 'set'|'mul'|'add', value, kind, enum} -> new edit list (mul/add use the vanilla value)"""
    out = []
    for a in spec['assets']:
        cur = None
        exp = spec.get('export') or find_export(a, spec.get('component', 'LifeComponent'))
        if spec['op'] != 'set':
            v, ok = _get(export_props(a, exp), spec['prop'])
            if not ok:
                continue
            cur = v
        val = spec['value'] if spec['op'] == 'set' else (cur * spec['value'] if spec['op'] == 'mul' else cur + spec['value'])
        if isinstance(cur, int) and spec['op'] != 'set':
            val = int(round(val))
        out.append(make_edit(a, spec['prop'], val, export=exp, kind=spec.get('kind'), enum=spec.get('enum')))
    return out


# ---------------------------------------------------------------- search across every data table
INDEX = config.CACHE / 'gd_index.json'


def build_index(log=lambda m: None):
    """{asset: {rows: n, fields: [names], sample: first row's {field: value}}} for all DT_* assets; also used for text search"""
    idx = {}
    for f in sorted(ROOT.rglob('DT_*.uasset.json')):
        rel = f.relative_to(ROOT).as_posix()[:-len('.uasset.json')]
        try:
            d = json.load(open(f))
        except Exception:
            continue
        for e in d['exports']:
            rows = e.get('rows')
            if rows:
                first = next(iter(rows.values()))
                idx[rel] = {'rows': len(rows), 'fields': [k for k in first.keys()] if isinstance(first, dict) else [], 'names': list(rows.keys())[:400]}
                break
    config.CACHE.mkdir(parents=True, exist_ok=True)
    json.dump(idx, open(INDEX, 'w'))
    log('indexed %d tables' % len(idx))
    return idx


def index():
    if INDEX.exists():
        return json.load(open(INDEX))
    return build_index()


def search(q, limit=80):
    """tables whose name / row names / field names contain q (case-insensitive); each hit says why"""
    q = q.lower().strip()
    if not q:
        return []
    out = []
    for asset, d in index().items():
        why = []
        if q in asset.lower():
            why.append('table name')
        rows = [r for r in d['names'] if q in r.lower()]
        if rows:
            why.append('rows: ' + ', '.join(rows[:4]))
        fl = [f for f in d['fields'] if q in f.lower()]
        if fl:
            why.append('fields: ' + ', '.join(fl[:4]))
        if why:
            out.append({'asset': asset, 'rows': d['rows'], 'why': '; '.join(why)})
    out.sort(key=lambda h: (0 if 'table name' in h['why'] else 1, h['asset']))
    return out[:limit]


def value_search(q, limit=60):
    """find rows of tables whose value equals / contains q (numbers: exact) - slow path over the json dump of the common Core tables"""
    hits = []
    for f in sorted((ROOT / 'Carrot4/Core').rglob('DT_*.uasset.json')):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        rel = f.relative_to(ROOT).as_posix()[:-len('.uasset.json')]
        for e in d['exports']:
            for rn, row in (e.get('rows') or {}).items():
                if not isinstance(row, dict):
                    continue
                for k, v in row.items():
                    if (isinstance(v, (int, float)) and str(v) == q.strip()) or (isinstance(v, str) and q.lower() in v.lower()):
                        hits.append({'asset': rel, 'row': rn, 'prop': k, 'value': v})
                        if len(hits) >= limit:
                            return hits
    return hits
