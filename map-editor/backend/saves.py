"""Save-game editor (DESIGN_V2 G12): browse and edit the GVAS save files of the emulator's save, always with a backup first.
Ryujinx: bis/user/save/0000000000000001, both copies 0 and 1. Eden / Citron / Sudachi / Suyu / yuzu (2026-12-02): nand/user/save/0000000000000000/
<user>/0100B7C00933A000, one save per emulator user (the 'copy' is the user folder). Which one: the place mods are installed to (Help > Setup).
Scalars (numbers, bools, names, strings, enums) are editable, structs / arrays of scalars or structs are walked; maps and other unmodelled blobs are shown read-only.
Close the game before editing; the game rewrites its saves."""
import os, re, shutil, time
from pathlib import Path
from . import config
import sys
if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit.gvas import Save, unpack      # noqa: E402
from p4kit import properties as PR       # noqa: E402

SAVE_ROOT = config.RYUJINX / 'bis/user/save/0000000000000001'
BACKUPS = Path.home() / 'p4-save-backups'
FILES = ['single.sav', 'quest.sav', 'player.sav', 'prepo.sav']
SCALAR_TYPES = ('IntProperty', 'UInt32Property', 'UInt64Property', 'Int64Property', 'Int16Property', 'UInt16Property', 'Int8Property', 'FloatProperty', 'DoubleProperty',
                'BoolProperty', 'NameProperty', 'StrProperty', 'EnumProperty', 'ByteProperty')


def roots():
    """{copy id: folder with the slot folders A, B, C ...} of the emulator the mods go to"""
    from . import install as INS
    if INS.kind() == 'ryujinx':
        root = ryujinx_save_root()
        return {c: root / c for c in ('0', '1')}
    nand = INS.emu_nand()
    base = nand / 'user/save/0000000000000000' if nand else None
    out = {}
    if base and base.is_dir():
        for u in sorted(p for p in base.iterdir() if p.is_dir()):
            for t in (config.TITLE_ID, config.TITLE_ID.lower()):
                if (u / t).is_dir():
                    out[u.name] = u / t
                    break
    return out


def ryujinx_save_root():
    """Pikmin 4's save in Ryujinx (or a fork): bis/user/save/<number> - Ryujinx numbers the saves in the order games were first played, so it is
    0000000000000001 only when Pikmin 4 was the first (2026-12-02): the folder whose slots hold Pikmin 4's own files; the newest when several"""
    base = config.RYUJINX / 'bis/user/save'
    try:
        hits = [d for d in sorted(base.iterdir()) if d.is_dir() and any(next((d / c).glob('[A-Z]/single.sav'), None) for c in ('0', '1'))]
    except OSError:
        hits = []
    if not hits:
        return SAVE_ROOT
    if SAVE_ROOT in hits:
        return SAVE_ROOT
    return max(hits, key=lambda d: max((f.stat().st_mtime for f in d.glob('*/[A-Z]/single.sav')), default=0))


def emulator_name():
    from . import install as INS
    return INS.name()


def slots():
    out = []
    for c, d in roots().items():
        if d.exists():
            for s in sorted(p.name for p in d.iterdir() if p.is_dir() and len(p.name) == 1):
                out.append({'copy': c, 'slot': s, 'files': [f for f in FILES if (d / s / f).exists()]})
    return out


_EMU_EXE = {'eden': ('eden', 'Eden Nightly'), 'citron': ('citron',), 'sudachi': ('sudachi',), 'suyu': ('suyu',), 'yuzu': ('yuzu',)}


def emulator_running():
    """is the emulator the mods go to open (it rewrites the save when the game ends)"""
    from . import install as INS
    if INS.kind() == 'ryujinx':
        return ryujinx_running()
    import subprocess
    nm = (INS.name() or '').lower()
    names = [n for k, v in _EMU_EXE.items() if k in nm or not any(k2 in nm for k2 in _EMU_EXE) for n in v]
    try:
        if os.name == 'nt':
            out = subprocess.run(['tasklist', '/NH'], capture_output=True, text=True).stdout.lower()
            return any((n.split()[0] + '.exe') in out for n in names)
        for n in names:
            pat = ('/%s.app/Contents/MacOS/' % n) if sys.platform == 'darwin' else ('(^|/)%s( |$)' % n.split()[0])
            if subprocess.run(['pgrep', '-if', pat], capture_output=True).stdout.strip():
                return True
    except OSError:
        pass
    return False


def ryujinx_running():
    """is the emulator open (it rewrites the save files when the game ends): pgrep on a Mac / Linux, tasklist on Windows"""
    import subprocess
    try:
        if os.name == 'nt':
            out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq Ryujinx.exe', '/NH'], capture_output=True, text=True).stdout
            return 'ryujinx.exe' in out.lower()
        pat = 'Ryujinx.app/Contents/MacOS/Ryujinx' if sys.platform == 'darwin' else 'Ryujinx'
        return bool(subprocess.run(['pgrep', '-f', pat], capture_output=True).stdout.strip())
    except OSError:
        return False


def reset_map_generation(map_base, log=lambda m: None, slots=None):
    """The game keeps what each map generated (pods, exits, treasures, enemies, ...) in <slot>/gen/<Map>_P.sav and reloads THAT on entering the map; the placement files
    of a mod are only used when no such file exists. A mod that replaces a map therefore needs this file removed once (after every placement change).
    Backs the file up to ~/p4-save-backups first. Refuses while Ryujinx is running (it rewrites the file when the game ends). Returns the list of removed files."""
    if emulator_running():
        log('  %s is running: close it, then the generation save of %s can be reset (the game rewrites it when it ends)' % (emulator_name(), map_base))
        return []
    removed = []
    name = map_base if map_base.endswith('_P') else map_base + '_P'
    stamp = time.strftime('%Y%m%d-%H%M%S')
    for c, root in roots().items():
        for f in sorted(root.glob('*/gen/%s.sav' % name)):
            if slots and f.parent.parent.name not in slots:
                continue                                       # only the chosen save slot letters (A, B, C ...)
            dst = BACKUPS / stamp / c / f.parent.parent.name
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst / f.name)
            f.unlink()
            removed.append(str(f))
    if removed:
        log('  reset the saved generation of %s in %d save slot(s) (backup in %s)' % (name, len(removed), BACKUPS))
    return removed


def _file(copy, slot, fn):
    R = roots()
    if fn not in FILES or not re.fullmatch(r'[A-Z]', slot) or copy not in R:
        raise ValueError('bad save file')
    return R[copy] / slot / fn


def _kind(p):
    return p.type


def _raw_text(v):
    """bytes the reader did not decode: the text of a length-prefixed string (int32 length + text + 0), else hex"""
    d = bytes(getattr(v, 'data', b'') or b'')
    try:
        n = int.from_bytes(d[:4], 'little', signed=True)
        if 0 < n <= len(d) - 4:
            return d[4:4 + n].rstrip(b'\x00').decode('utf-8')
    except (UnicodeDecodeError, ValueError):
        pass
    return d.hex()


def _scalar_value(v):
    if isinstance(v, PR.Raw):
        return _raw_text(v)
    if isinstance(v, (PR.NameValue, PR.StrValue)):
        return str(getattr(v, 'text', v))
    return v


def _children(node):
    """list of (label, prop-or-value holder) of a struct / array node"""
    v = node.value
    if isinstance(v, PR.StructValue):
        return [(p.name + ('' if p.array_index == 0 else '[%d]' % p.array_index), p) for p in v.props]
    if isinstance(v, PR.ArrayValue):
        out = []
        for i, it in enumerate(v.items):
            out.append(('[%d]' % i, it))
        return out
    return []


def _describe(label, x, inner_type=None):
    if isinstance(x, PR.Prop):
        t, val = x.type, x.value
        if t in SCALAR_TYPES and isinstance(val, PR.Raw):        # a value the save reader kept as bytes (LastAreaName in single.sav: 2026-12-02 it broke
            return {'name': label, 'type': t, 'value': _raw_text(val), 'editable': False}     # "Browse all" for every save): shown, not editable
        if t in SCALAR_TYPES:
            return {'name': label, 'type': t, 'value': _scalar_value(val), 'editable': True}
        if isinstance(val, PR.StructValue):
            return {'name': label, 'type': 'struct ' + str(x.struct_name or ''), 'children': len(val.props)}
        if isinstance(val, PR.ArrayValue):
            return {'name': label, 'type': 'array of ' + str(x.inner_type), 'children': len(val.items)}
        return {'name': label, 'type': t, 'value': repr(val)[:60], 'editable': False}
    if isinstance(x, PR.StructValue):
        return {'name': label, 'type': 'struct', 'children': len(x.props)}
    if isinstance(x, (int, float, bool, str, PR.NameValue, PR.StrValue)):
        return {'name': label, 'type': inner_type or type(x).__name__, 'value': _scalar_value(x), 'editable': True}
    return {'name': label, 'type': type(x).__name__, 'value': repr(x)[:60], 'editable': False}


def _walk(props, path):
    """Prop list -> the node at path (list of labels)"""
    cur = props
    node = None
    for seg in path:
        if isinstance(cur, list):
            m = re.fullmatch(r'(.*?)(?:\[(\d+)\])?', seg)
            name, idx = m.group(1), int(m.group(2) or 0)
            node = next(p for p in cur if p.name == name and p.array_index == idx)
        elif isinstance(cur, PR.ArrayValue):
            node = cur.items[int(seg.strip('[]'))]
        else:
            raise KeyError(seg)
        v = node.value if isinstance(node, PR.Prop) else node
        cur = v.props if isinstance(v, PR.StructValue) else v
    return node


def tree(copy, slot, fn, path):
    s = Save(_file(copy, slot, fn).read_bytes())
    if not path:
        return [_describe(p.name + ('' if p.array_index == 0 else '[%d]' % p.array_index), p) for p in s.props]
    node = _walk(s.props, path)
    inner = getattr(node, 'inner_type', None) if isinstance(node, PR.Prop) else None
    return [_describe(l, x, inner) for l, x in _children(node if isinstance(node, PR.Prop) else PR.Prop('', 'StructProperty', node))]


def search(copy, slot, fn, q, limit=120):
    s = Save(_file(copy, slot, fn).read_bytes())
    q = q.lower()
    out = []

    def rec(props, path):
        for p in props:
            lab = p.name + ('' if p.array_index == 0 else '[%d]' % p.array_index)
            if len(out) >= limit:
                return
            if q in p.name.lower() and p.type in SCALAR_TYPES:
                out.append({'path': path + [lab], 'type': p.type, 'value': _scalar_value(p.value)})
            v = p.value
            if isinstance(v, PR.StructValue):
                rec(v.props, path + [lab])
            elif isinstance(v, PR.ArrayValue):
                for i, it in enumerate(v.items[:200]):
                    if isinstance(it, PR.StructValue):
                        rec(it.props, path + [lab, '[%d]' % i])
    rec(s.props, [])
    return out


def _convert(node, value):
    t = node.type if isinstance(node, PR.Prop) else None
    old = node.value if isinstance(node, PR.Prop) else node
    if t == 'BoolProperty':
        return bool(value)
    if t in ('FloatProperty', 'DoubleProperty'):
        return float(value)
    if t in ('NameProperty', 'EnumProperty', 'ByteProperty') and not isinstance(old, int):
        return PR.NameValue(str(value))
    if t == 'StrProperty':
        return PR.StrValue(str(value))
    return int(value)


def set_values(slot, fn, edits, both=True, copy=None):
    """edits: [{path:[...], value}] applied to both save copies (Ryujinx 0 and 1) of the slot - on an Eden-type emulator only to the chosen user's
    save (copy = its user folder); the original files are backed up first. Returns the backup folder."""
    from . import install as INS
    stamp = time.strftime('%Y%m%d-%H%M%S')
    done = []
    R = list(roots())
    pick = [copy] if (copy and INS.kind() != 'ryujinx' and copy in R) else (R if both else R[:1])
    for copy in pick:
        f = _file(copy, slot, fn)
        if not f.exists():
            continue
        raw = f.read_bytes()
        bdir = BACKUPS / stamp / copy / slot
        bdir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, bdir / fn)
        s = Save(raw)
        for e in edits:
            node = _walk(s.props, e['path'])
            if isinstance(node, PR.Prop):
                node.value = _convert(node, e['value'])
            else:                                                     # an array item: replace inside its parent
                parent = _walk(s.props, e['path'][:-1])
                idx = int(e['path'][-1].strip('[]'))
                parent.value.items[idx] = _convert(PR.Prop('', parent.inner_type, node), e['value'])
        new = s.bytes()
        if unpack(Save(new).bytes()) != unpack(new):
            raise RuntimeError('save would not read back identically; nothing written')
        f.write_bytes(new)
        done.append(copy)
    return {'backup': str(BACKUPS / stamp), 'copies': done}
