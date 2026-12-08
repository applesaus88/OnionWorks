"""Generic asset inspector (DESIGN_V2 G10 / A10-A15 at data level): browse any asset of the game's json dump (effects, materials, UI widgets, blueprints, levels ...),
see the properties of an export as a tree and change existing scalar values. Edits are ordinary dataEdits ({asset, export, prop, value}) written by datatables.apply.
Only properties that already exist in the file can be changed here (adding needs a type: use the Pikmin / enemy editors)."""
import json, re
from functools import lru_cache
from . import config

ROOT = config.ASSETS_JSON / 'Carrot4/Content'
INDEX = config.CACHE / 'asset_index.json'
SUFFIXES = ('.uasset.json', '.umap.json')


def index():
    if INDEX.exists():
        return json.load(open(INDEX))
    out = []
    for f in ROOT.rglob('*.json'):
        n = f.name
        if n.endswith(SUFFIXES):
            out.append(f.relative_to(ROOT).as_posix()[:-len('.json')][:-len(n.split('.', 1)[1]) + len('.json')] if False else f.relative_to(ROOT).as_posix().rsplit('.', 2)[0])
    out.sort()
    config.CACHE.mkdir(parents=True, exist_ok=True)
    json.dump(out, open(INDEX, 'w'))
    return out


def search(q, limit=60):
    q = q.lower().strip()
    if not q:
        return []
    terms = q.split()
    return [a for a in index() if all(t in a.lower() for t in terms)][:limit]


CLONES = {}          # 'Carrot4/Custom/P4/<name>' -> source asset (registered by the UI from project.assetClones)


def register_clones(clones):
    from . import assetclone as AC
    CLONES.clear()
    for c in clones or []:
        CLONES['%s/%s' % (AC.NEW_DIR, AC.new_object_name(c['name']))] = c['src']
    _load.cache_clear()


@lru_cache(maxsize=24)
def _load(asset):
    asset = CLONES.get(asset, asset)
    for suf in SUFFIXES:
        f = ROOT / (asset + suf)
        if f.exists():
            return json.load(open(f))
    raise FileNotFoundError(asset)


def _tok(asset, s):
    """export labels / outer paths of a clone use the clone's object name instead of the source's"""
    if asset in CLONES:
        old, new = CLONES[asset].rsplit('/', 1)[1], asset.rsplit('/', 1)[1]
        return re.sub(r'(?<![A-Za-z0-9_])' + re.escape(old) + r'(?=(_C)?(?![A-Za-z0-9_]))', new, s)
    return s


def _labels(d):
    """unique export labels: names that occur once stay as they are, repeated names become 'Name#0', 'Name#1' ... (matches p4kit.patch.pick_export)"""
    total = {}
    for e in d['exports']:
        total[e['name']] = total.get(e['name'], 0) + 1
    seen, out = {}, []
    for e in d['exports']:
        k = seen.get(e['name'], 0)
        seen[e['name']] = k + 1
        out.append(e['name'] if total[e['name']] == 1 else '%s#%d' % (e['name'], k))
    return out


def exports(asset):
    d = _load(asset)
    return [{'name': _tok(asset, lab), 'class': e['class'].split('.')[-1], 'props': len(e.get('properties') or {}), 'rows': len(e['rows']) if e.get('rows') else 0}
            for lab, e in zip(_labels(d), d['exports'])]


def _walk(node, path):
    for seg in path:
        m = re.fullmatch(r'(.*?)\[(\d+)\]', seg)
        if m:
            node = node[m.group(1)][int(m.group(2))] if m.group(1) else node[int(m.group(2))]
        else:
            node = node[seg]
    return node


def node(asset, export, path):
    """children of a property path inside an export: [{name, type, value?, children?, editable}]"""
    d = _load(asset)
    ex = next(e for lab, e in zip(_labels(d), d['exports']) if _tok(asset, lab) == export)
    cur = _walk(ex.get('properties') or {}, path) if path else (ex.get('properties') or {})
    items = list(cur.items()) if isinstance(cur, dict) else list(enumerate(cur))
    out = []
    for k, v in items[:300]:
        name = str(k) if isinstance(cur, dict) else '[%d]' % k
        if isinstance(v, bool):
            out.append({'name': name, 'type': 'bool', 'value': v, 'editable': True})
        elif isinstance(v, int):
            out.append({'name': name, 'type': 'int', 'value': v, 'editable': True})
        elif isinstance(v, float):
            out.append({'name': name, 'type': 'float', 'value': v, 'editable': True})
        elif isinstance(v, str):
            out.append({'name': name, 'type': 'text', 'value': v, 'editable': True})
        elif isinstance(v, dict) and set(v) <= {'object'}:
            out.append({'name': name, 'type': 'object', 'value': str(v.get('object')), 'editable': False, 'ref': True})
        elif isinstance(v, dict):
            out.append({'name': name, 'type': 'struct', 'children': len(v)})
        elif isinstance(v, list):
            out.append({'name': name, 'type': 'array', 'children': len(v)})
        else:
            out.append({'name': name, 'type': type(v).__name__, 'value': str(v)[:60], 'editable': False})
    return out


def prop_path(path):
    """tree path ['A', '[2]', 'B'] -> patch path 'A[2].B' """
    s = ''
    for seg in path:
        if seg.startswith('['):
            s += seg
        else:
            s += ('.' if s else '') + seg
    return s


def export_path(asset, export):
    """dotted path of an export as uasset-edit addresses it (Outer.Name)"""
    d = _load(asset)
    for lab, e in zip(_labels(d), d['exports']):
        if _tok(asset, lab) == export:
            return _tok(asset, ((e.get('outer') + '.') if e.get('outer') else '') + e['name'])
    raise KeyError(export)
