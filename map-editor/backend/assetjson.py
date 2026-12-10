"""Export every cooked game asset of the unpacked game (legacy .uasset/.umap tree) to readable JSON with p4kit - the editor's "decoded game data".
Run by the first-start setup (setupdata.py, ROADMAP_V3 P2) as: python -m backend.assetjson <legacy dir> <out dir> [processes]
Resumable: assets whose .json already exists are skipped. Errors go to errors.tsv. (Same as pikmin4-decompile/scripts/export_assets_json.py.)"""
import base64, json, sys, traceback
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))     # the modkit folder (p4kit) next to map-editor
from p4kit.uasset import Package
from p4kit import properties as P

SRC, OUT = (Path(sys.argv[1]), Path(sys.argv[2])) if len(sys.argv) > 2 else (None, None)
INLINE_BYTES = 4096  # raw/tail blobs up to this size are embedded as base64


def blob(data):
    data = bytes(data)
    out = {'raw_bytes': len(data)}
    if data and len(data) <= INLINE_BYTES:
        out['base64'] = base64.b64encode(data).decode()
    return out


def value(pkg, v):
    if isinstance(v, P.Raw): return blob(v.data)
    if isinstance(v, P.StructValue): return props(pkg, v.props)
    if isinstance(v, P.ArrayValue): return [value(pkg, i) for i in v.items]
    if isinstance(v, P.ObjectRef): return {'object': pkg.object_path(v.index)}
    if isinstance(v, (P.NameValue, P.StrValue)): return str(v.text)
    if isinstance(v, P.SoftPath): return {'soft': str(v.asset), 'sub_path': str(v.sub_path)}
    if isinstance(v, P.NativeStruct):
        return dict(zip(P.NATIVE_FIELDS.get(v.struct_name, range(len(v.values))), v.values))
    if isinstance(v, P.TextValue):
        return {'text': [value(pkg, x) for x in (v.parts or [])], 'history': v.history}
    if isinstance(v, (bytes, bytearray)): return blob(v)
    if isinstance(v, (list, tuple)): return [value(pkg, x) for x in v]
    if isinstance(v, dict): return {str(k): value(pkg, x) for k, x in v.items()}
    if isinstance(v, float) and v != v: return 'NaN'
    if v is None or isinstance(v, (bool, int, float, str)): return v
    return repr(v)


def props(pkg, ps):
    out = {}
    for p in ps:
        key = str(p.name) if p.array_index == 0 else f'{p.name}[{p.array_index}]'
        v = value(pkg, p.value)
        if p.type in ('ByteProperty', 'EnumProperty') and p.enum_name != 'None' and isinstance(v, str):
            v = v  # already "Enum::Value"
        out[key] = v
    return out


def convert(path):
    rel = path.relative_to(SRC)
    dst = (OUT / rel).with_suffix(path.suffix + '.json')
    if dst.exists(): return None
    try:
        pkg = Package.load(path).parse_exports()
        doc = {
            'package': rel.as_posix(),
            'imports': [pkg.object_path(-i - 1) for i in range(len(pkg.imports))],
            'exports': [],
        }
        for i, e in enumerate(pkg.exports):
            b = e['body']
            ex = {'name': str(e['name']), 'class': str(e['class']),
                  'outer': pkg.object_path(e['outer']), 'super': pkg.object_path(e['super_index']),
                  'template': pkg.object_path(e['template_index'])}
            if b.raw is not None:
                ex['undecoded'] = blob(b.raw)
            else:
                ex['properties'] = props(pkg, b.props)
                if b.rows is not None:
                    ex['row_struct'] = str(b.row_struct) if b.row_struct is not None else None
                    ex['rows'] = {str(k): props(pkg, rp) for k, rp in b.rows}
                if b.tail: ex['native_tail'] = blob(b.tail)
            doc['exports'].append(ex)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix('.tmp')
        tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
        tmp.replace(dst)                     # replace: on Windows rename fails when dst exists (a second unpack)
        return None
    except Exception as ex:
        return f'{rel}\t{type(ex).__name__}: {ex}\t{traceback.format_exc().splitlines()[-3].strip()}'


if __name__ == '__main__':
    files = sorted(list(SRC.rglob('*.uasset')) + list(SRC.rglob('*.umap')))
    print(f'{len(files)} assets', flush=True)
    procs = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    errors = []
    with Pool(procs) as pool:
        for n, err in enumerate(pool.imap_unordered(convert, files, chunksize=32), 1):
            if err: errors.append(err)
            if n % 2000 == 0: print(f'{n}/{len(files)} ({len(errors)} errors)', flush=True)
    (OUT / 'errors.tsv').write_text('\n'.join(errors) + '\n')
    print(f'done: {len(files)} assets, {len(errors)} errors', flush=True)
