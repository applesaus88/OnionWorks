"""Readable JSON of a Pikmin 4 package (.uasset/.umap with its .uexp): every export's properties, data-table rows by row name.

    python3 -m p4kit dump Carrot4/Content/Carrot4/Core/GActor/DT_TekiParameter.uasset [--row CHAPPY] [--out file.json]

Values: numbers and text as they are; names as text; object references as their object path; native structs (Vector, Rotator, Color...)
as {X: .., Y: ..}; data the reader does not model as {"raw_bytes": n}. A property path shown here (Row.Field.Sub[2]) is the "prop" a
p4kit patch file takes.
"""
import json
from pathlib import Path

from .uasset import Package
from . import properties as P


def plain(pkg, v):
    if isinstance(v, list) and all(isinstance(x, P.Prop) for x in v):
        out = {}
        for p in v:
            key = str(p.name) + ('[%d]' % p.array_index if p.array_index else '')
            out[key] = plain(pkg, p.value)
        return out
    if isinstance(v, P.StructValue):
        return plain(pkg, v.props)
    if isinstance(v, P.ArrayValue):
        return [plain(pkg, x) for x in v.items]
    if isinstance(v, list):
        return [plain(pkg, x) for x in v]
    if isinstance(v, P.ObjectRef):
        return pkg.object_path(v.index)
    if isinstance(v, (P.NameValue, P.StrValue)):
        return str(v.text)
    if isinstance(v, P.SoftPath):
        return str(v.asset) + (':' + v.sub_path if v.sub_path else '')
    if isinstance(v, P.NativeStruct):
        names = P.NATIVE_FIELDS.get(v.struct_name)
        vals = [float('%.7g' % x) if isinstance(x, float) else x for x in v.values]
        return dict(zip(names, vals)) if names else vals
    if isinstance(v, P.TextValue):
        return str(v.parts[-1]) if v.parts else ''
    if isinstance(v, P.Raw):
        return {'raw_bytes': len(v.data)}
    if isinstance(v, (bytes, bytearray)):
        return {'raw_bytes': len(v)}
    if isinstance(v, float):
        return float('%.7g' % v)                         # the game stores float32: show what it means, not 0.7300000190734863
    return v


def dump(path, row=None):
    pkg = Package.load(Path(path)).parse_exports()
    out = {'file': str(path), 'exports': []}
    for i, e in enumerate(pkg.exports):
        b = e['body']
        ex = {'name': str(e['name']), 'class': str(e.get('class')), 'path': pkg.object_path(i + 1)}
        if b.raw is not None:
            ex['unreadable_bytes'] = len(b.raw)
        else:
            ex['properties'] = plain(pkg, b.props)
            if b.rows is not None:
                ex['rows'] = {str(n): plain(pkg, p) for n, p in b.rows if row is None or str(n) == row}
            if b.tail:
                ex['tail_bytes'] = len(b.tail)
        out['exports'].append(ex)
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog='python3 -m p4kit dump', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('file')
    ap.add_argument('--row', help='only this data-table row')
    ap.add_argument('--out', help='write to this file instead of printing')
    a = ap.parse_args(argv)
    text = json.dumps(dump(a.file, a.row), indent=1, ensure_ascii=False, default=str)
    if a.out:
        Path(a.out).write_text(text, encoding='utf-8')
        print('written', a.out)
    else:
        print(text)


if __name__ == '__main__':
    main()
