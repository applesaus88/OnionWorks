"""Apply a JSON patch file to game assets and pack the result as a mod.

    python3 -m p4kit.patch <patch.json> [--legacy work/legacy111] [--no-build]

Patch file:
{
  "name": "my-mod",
  "pak": "Carrot4-Switch_9_P",   (optional container name, must end in _P; default Carrot4-Switch_P)
  "edits": [
    {"asset": "Carrot4/Content/Carrot4/Core/GActor/DT_TekiParameter",
     "row": "CHAPPY", "prop": "MaxLife", "value": 5000.0},
    {"asset": "Carrot4/Content/Carrot4/Placeables/Pikmin/GPikminRock",
     "export": "Pikmin_GEN_VARIABLE", "prop": "AttackPower", "value": 999,
     "type": "IntProperty"}
  ]
}
- "asset": package path without extension (.uasset or .umap is found automatically).
- "export": export name; optional when the asset has one export with properties/rows.
- "row": data-table row name (for DataTable assets).
- "prop": dotted path, with [n] for array items, e.g. "Params.Attack[2].Power".
- "type": needed only when the property is absent (the game omits values equal to
  the C++ default); then the property is added. Supported: Int/Float/Double/Bool/
  Byte(with "enum")/Enum(with "enum")/Name/Str properties.
Asset paths and property names match the JSON dump in pikmin4-decompile/assets_json.
"""
import argparse, json, re, shutil
from pathlib import Path

from .uasset import Package
from . import properties as P
from .build_mod import build, KIT


def find_asset(legacy, rel):
    for ext in ('.uasset', '.umap'):
        f = legacy / (rel + ext)
        if f.exists():
            return f
    raise FileNotFoundError(f'asset not found: {rel}')


def pick_export(pkg, name):
    cands = [e for e in pkg.exports if e['body'].raw is None]
    if name and '#' in name:                      # 'Name#k' = the k-th export called Name (sequences have many equally named exports)
        base, k = name.rsplit('#', 1)
        same = [e for e in cands if str(e['name']) == base]
        if int(k) >= len(same):
            raise ValueError(f'export {name!r}: only {len(same)} exports are called {base!r}')
        return same[int(k)]['body']
    if name:
        cands = [e for e in cands if str(e['name']) == name]
    elif len(cands) > 1:
        cands = [e for e in cands if e['body'].rows is not None] or cands
    if len(cands) != 1:
        raise ValueError(f'export {name!r}: {len(cands)} matches; set "export" to one of '
                         f'{[str(e["name"]) for e in pkg.exports]}')
    return cands[0]['body']


def to_value(kind, value, old=None):
    if kind == 'BoolProperty': return bool(value)
    if kind in ('FloatProperty', 'DoubleProperty'): return float(value)
    if kind in P.SCALARS: return int(value)
    if kind == 'ByteProperty' and not isinstance(old, P.NameValue) and isinstance(value, int): return value
    if kind in ('NameProperty', 'ByteProperty', 'EnumProperty'): return P.NameValue(str(value))
    if kind == 'StrProperty': return P.StrValue(str(value))
    raise ValueError(f'setting {kind} values is not supported by patch.py; edit with p4kit directly')


def _array_value(prop, value):
    """a whole list of simple values for an ArrayProperty (names, enums, numbers, bools)"""
    if not isinstance(value, (list, tuple)):
        raise ValueError('a list property needs a list value')
    inner = prop.inner_type
    if inner in (None, 'StructProperty'):
        raise ValueError('only lists of simple values can be set (this list holds %s)' % inner)
    return P.ArrayValue([to_value(inner, x) for x in value], prop.value.inner)


def _set_native(v, rest, edit):
    """edit one field of a natively serialized struct (Vector.X, Rotator.Yaw, FrameNumber.Value ...)"""
    if len(rest) != 1 or rest[0][1]:
        raise ValueError(f'{v.struct_name} fields cannot be indexed further')
    fields = P.NATIVE_FIELDS.get(v.struct_name)
    if not fields or rest[0][0] not in fields:
        raise KeyError(f'{v.struct_name} has no field {rest[0][0]!r} (fields: {fields})')
    i = fields.index(rest[0][0])
    fmt = P.NATIVE_STRUCTS[v.struct_name]
    code = fmt.strip('<0123456789')
    v.values[i] = float(edit['value']) if code == 'f' else int(edit['value'])


def set_path(props, path, edit):
    parts = re.findall(r'([^.\[\]]+)(?:\[(\d+)\])?', path)
    for i, (name, idx) in enumerate(parts):
        last = i == len(parts) - 1
        prop = None
        if idx and sum(1 for p in props if str(p.name) == name) > 1:      # several tagged properties with this name = a fixed-size array: NAME[n] is the one with array_index n
            prop = next((p for p in props if str(p.name) == name and p.array_index == int(idx)), None)
            if prop is not None:
                idx = ''
        if prop is None:
            prop = next((p for p in props if str(p.name) == name and p.array_index == 0), None)
        if prop is None and not last and (edit.get('parents') or {}).get(name):
            # a parent struct the file does not store yet (all its fields at C++ defaults): create it empty, then descend
            sname = edit['parents'][name]
            if sname in P.NATIVE_STRUCTS:
                raise KeyError(f'cannot create native struct {name!r} ({sname})')
            prop = P.Prop(name, 'StructProperty', struct_name=sname)
            prop.value = P.StructValue([])
            props.append(prop)
        if prop is None:
            if not (last and 'type' in edit):
                raise KeyError(f'property {name!r} not present; add "type" to create it')
            kind = edit['type']
            prop = P.Prop(name, kind, enum_name=edit.get('enum', 'None'))
            if kind in ('ByteProperty', 'EnumProperty') and edit.get('enum') is None:
                raise ValueError('ByteProperty/EnumProperty need "enum" (e.g. "EPikminKind")')
            prop.value = to_value(kind, edit['value'])
            props.append(prop)
            return
        if idx:
            item = prop.value.items[int(idx)]
            if last:
                prop.value.items[int(idx)] = to_value(prop.inner_type, edit['value'], item)
                return
            if isinstance(item, P.NativeStruct):
                return _set_native(item, parts[i + 1:], edit)
            props = item.props
        elif last:
            if prop.type == 'ArrayProperty' and isinstance(prop.value, P.ArrayValue):
                prop.value = _array_value(prop, edit['value'])
            else:
                prop.value = to_value(prop.type, edit['value'], prop.value)
        else:
            if isinstance(prop.value, P.NativeStruct):
                return _set_native(prop.value, parts[i + 1:], edit)
            props = prop.value.props


def apply(patch, legacy, staging):
    pkgs = {}
    for edit in patch['edits']:
        rel = edit['asset']
        if rel not in pkgs:
            pkgs[rel] = Package.load(find_asset(legacy, rel)).parse_exports()
            from .merge import unresolved
            if unresolved(pkgs[rel]):
                print('WARNING: %s has %d references retoc could not resolve (/Engine/UnknownPackage); the saved file keeps them as '
                      'null references, which can break it in the game' % (rel, unresolved(pkgs[rel])))
        body = pick_export(pkgs[rel], edit.get('export'))
        props = body.props
        if 'row' in edit:
            props = next((rp for name, rp in body.rows if str(name) == edit['row']), None)
            if props is None:
                raise KeyError(f'row {edit["row"]!r} not in {rel}')
        set_path(props, edit['prop'], edit)
    for rel, pkg in pkgs.items():
        src = find_asset(legacy, rel)
        dst = staging / src.relative_to(legacy)
        dst.parent.mkdir(parents=True, exist_ok=True)
        pkg.save(dst)
    return list(pkgs)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('patch', type=Path)
    ap.add_argument('--legacy', type=Path, default=KIT / 'work/legacy111')
    ap.add_argument('--no-build', action='store_true')
    a = ap.parse_args()
    patch = json.loads(a.patch.read_text())
    staging = KIT / 'work/patch' / patch['name']
    if staging.exists():
        shutil.rmtree(staging)
    changed = apply(patch, a.legacy, staging)
    print(f'{len(patch["edits"])} edits in {len(changed)} assets -> {staging}')
    if not a.no_build:
        print('Mod written to', build(staging, patch['name'], patch.get('pak', 'Carrot4-Switch_P')))


if __name__ == '__main__':
    main()
