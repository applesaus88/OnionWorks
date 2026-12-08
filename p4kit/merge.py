"""Merge Pikmin 4 mods that change the same game files.

    python3 -m p4kit.merge MOD MOD [MOD ...] --game-paks DIR [--out DIR] [--name NAME] [--prefer MOD ...] [--check-only]

Two mods that change the same game file do not mix in the game: the one in the higher-priority container replaces the whole file and the
other mod's changes to it are lost (a new Pikmin type and a new enemy that both add a row to DT_ActorPool: one of them breaks). This tool
looks inside every file that more than one mod changes, compares each mod's copy with the game's own copy and builds ONE file with all
their changes: rows, properties, struct fields and array items, three-way against the game. Text tables (.locres) are merged entry by
entry.

The result is a small extra mod (default name 'merged') that holds only the merged files. Keep the original mods enabled: the merged
container has a higher priority than every input, so the game takes the merged copies and everything else still comes from the
originals. The input mods are only read, never changed.

MOD: a mod folder (any layout: the tool finds */Paks/*.utoc, *.pak and exefs/), a .zip of one, or a single .utoc / .pak.
--game-paks: the folder with the game's own global.utoc/.ucas and Carrot4-Switch.utoc/.ucas/.pak (from your own dump of the game, same
  version as the mods are made for). --base-legacy DIR can be given instead: a tree of the game's .uasset/.uexp (retoc to-legacy).
--prefer: when two mods change the same value differently, the game's own order decides (the higher container wins); --prefer MOD makes
  that mod win every such conflict (repeat it to give a full order, the last one named wins).
--check-only: write only the report.

What cannot be merged is reported, not guessed: files whose data is not readable as properties (textures, meshes, sounds, widget and
blueprint code), exports that only one side has, map properties, and data that changed in more than one mod. For those the normal game
order decides, as it would without this tool.

Needs retoc (and repak for text tables): found next to p4kit in tools/, on PATH, or through P4_RETOC / P4_REPAK.
"""
import argparse, collections, difflib, json, os, re, shutil, struct, subprocess, sys, tempfile, zipfile
from pathlib import Path

from .uasset import Package
from . import properties as P
from . import locres as LOC
from . import zenfix

KIT = Path(__file__).resolve().parents[1]
CONTENT = 'Carrot4/Content/'


# ---------------------------------------------------------------- tools

def _tool(name, env, candidates):
    if os.environ.get(env):
        return Path(os.environ[env])
    win = os.name == 'nt'
    for c in candidates:
        if c.exists() and (c.suffix == '.exe') == win:      # the package carries both the Mac and the Windows programs
            return c
    w = shutil.which(name)
    return Path(w) if w else None


RETOC = _tool('retoc', 'P4_RETOC', [KIT / 'tools/retoc_cli-aarch64-apple-darwin/retoc', KIT / 'tools/retoc_cli-x86_64-pc-windows-msvc/retoc.exe',
                                     KIT / 'tools/retoc/retoc', KIT / 'tools/retoc/retoc.exe'])
REPAK = _tool('repak', 'P4_REPAK', [KIT / 'tools/repak/repak', KIT / 'tools/repak/repak.exe', Path.home() / '.cargo/bin/repak'])


def _run(args, **kw):
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, **kw)


# ---------------------------------------------------------------- load order

def pak_order(name):
    """The game's mount priority of a container (UE 4.26 FPakPlatformFile::Mount): a name ending in _N_P gets 100 * (N + 1), any other
    _P name 100; 'Carrot4-' names get 4 on top, others 3. Higher wins."""
    stem = re.sub(r'\.(utoc|ucas|pak)$', '', name)
    order = 4 if stem.startswith('Carrot4-') else 3
    if stem.endswith('_P'):
        version = 1
        m = re.search(r'_([^_]*)_P$', stem)
        if m and m.group(1).isdigit() and int(m.group(1)) >= 1:
            version = int(m.group(1)) + 1
        order += 100 * version
    return order


# ---------------------------------------------------------------- reading mods

class Mod:
    def __init__(self, path, tmp):
        self.path = Path(path).expanduser()
        self.name = self.path.stem if self.path.is_file() else self.path.name
        root = self.path
        if self.path.is_file() and self.path.suffix.lower() == '.zip':
            root = tmp / ('zip-' + re.sub(r'\W', '_', self.name))
            with zipfile.ZipFile(self.path) as z:
                for m in z.namelist():
                    if m.startswith('/') or '..' in Path(m).parts:
                        raise ValueError('unsafe path in zip: ' + m)
                z.extractall(root)
        if self.path.is_file() and self.path.suffix.lower() in ('.utoc', '.pak'):
            u = self.path.with_suffix('.utoc')
            self.utocs = [u] if u.exists() and u.with_suffix('.ucas').exists() else []
            self.paks = [self.path.with_suffix('.pak')] if self.path.with_suffix('.pak').exists() else []
            self.exefs = []
        else:
            self.utocs = sorted(u for u in root.rglob('*.utoc') if u.with_suffix('.ucas').exists())
            self.paks = sorted(root.rglob('*.pak'))
            self.exefs = sorted(f for d in root.rglob('exefs') if d.is_dir() for f in d.iterdir() if f.is_file() and not f.name.startswith('.'))
        self.assets = {}         # 'Carrot4/Content/...' stem -> (container utoc, its order); the mod's own highest container wins
        self.texts = {}          # locres path -> (pak, order)
        self.read_utocs = {}     # utoc -> readable copy (zenfix)

    def scan(self, tmp, log):
        for u in self.utocs:
            ru, ztmp = zenfix.readable(u, RETOC, log)
            if ztmp:
                tmp_dirs.append(ztmp)
            self.read_utocs[u] = ru
            order = pak_order(u.name)
            for line in _run([RETOC, 'list', '--path', ru]).stdout.splitlines():
                parts = line.split()
                if len(parts) < 4 or parts[2] != 'ExportBundleData':
                    continue
                rel = parts[-1].replace('\\', '/')
                if CONTENT not in rel:
                    continue
                stem = rel[rel.index(CONTENT):].rsplit('.', 1)[0]
                if stem not in self.assets or self.assets[stem][1] <= order:
                    self.assets[stem] = (u, order)
        for pk in self.paks:
            if pk.with_suffix('.utoc') in self.utocs and pk.stat().st_size < 4096:
                continue                                  # the small companion .pak of an IoStore container
            if REPAK is None:
                log('  %s: repak not found, its text tables are not checked' % pk.name)
                continue
            order = pak_order(pk.name)
            for rel in _run([REPAK, 'list', pk]).stdout.splitlines():
                rel = rel.strip()
                if rel.endswith('.locres') and (rel not in self.texts or self.texts[rel][1] <= order):
                    self.texts[rel] = (pk, order)

    def extract(self, stems, game_paks, out, log):
        """the mod's copies of these assets as legacy files under out (one retoc call per asset; the mod's copy wins over the game's)"""
        by_utoc = {}
        for st in stems:
            by_utoc.setdefault(self.assets[st][0], []).append(st)
        for u, sts in by_utoc.items():
            d = Path(tempfile.mkdtemp(prefix='in-', dir=WORK[0]))
            for f in ('global.utoc', 'global.ucas', 'Carrot4-Switch.utoc', 'Carrot4-Switch.ucas'):
                _link(game_paks / f, d / f)
            ru = self.read_utocs[u]
            _link(ru, d / ru.name)
            _link(ru.with_suffix('.ucas'), d / ru.with_suffix('.ucas').name)
            for st in sts:
                name = st.rsplit('/', 1)[-1]
                for attempt in range(2):
                    p = _run([RETOC, 'to-legacy', '--version', 'UE4_26', '--no-shaders', '-f', '/%s.' % name, d, out])
                    if any((out / (st + ext)).exists() for ext in ('.uasset', '.umap')):
                        break
                else:
                    log('  %s: could not convert %s (%s)' % (self.name, st, ((p.stderr or p.stdout).strip().splitlines() or [''])[-1][:160]))


tmp_dirs = []


WORK = [None]


def _workdir(game_paks):
    """a work folder where the game's containers can be linked (not copied: they are gigabytes). Windows without developer mode cannot
    make symbolic links and hard links only work on the same drive: then the work folder goes next to the game's folder."""
    d = Path(tempfile.mkdtemp(prefix='p4merge-'))
    probe = game_paks / 'global.utoc'
    for f in (os.symlink, os.link):
        try:
            f(probe.resolve(), d / 'probe')
            os.remove(d / 'probe')
            return d
        except OSError:
            pass
    shutil.rmtree(d, ignore_errors=True)
    return Path(tempfile.mkdtemp(prefix='.p4merge-', dir=game_paks.parent))


def _link(src, dst):
    src = Path(src).resolve()
    try:
        os.symlink(src, dst)
    except OSError:
        try:
            os.link(src, dst)
        except OSError:
            if src.stat().st_size > 256 << 20:
                raise SystemExit('cannot link %s into the work folder (and it is too big to copy). Run from a folder on the same drive, '
                                 'or turn on Windows developer mode (symbolic links).' % src.name)
            shutil.copy2(src, dst)


def _asset_file(root, stem):
    for ext in ('.uasset', '.umap'):
        f = Path(root) / (stem + ext)
        if f.exists():
            return f
    return None


# ---------------------------------------------------------------- values

class Unmergeable(Exception):
    pass


def _is_props(v):
    return isinstance(v, list) and all(isinstance(x, P.Prop) for x in v)


def canon(pkg, v):
    """a plain, comparable form of a decoded value (names as text, object references as object paths)"""
    if isinstance(v, P.Prop):
        return ('prop', str(v.name), v.array_index, str(v.type), str(v.struct_name), str(v.enum_name), str(v.inner_type),
                str(v.value_type), canon(pkg, v.value))
    if isinstance(v, list):
        if _is_props(v):
            return ('props', tuple(sorted((canon(pkg, p) for p in v), key=repr)))
        return ('list', tuple(canon(pkg, x) for x in v))
    if isinstance(v, P.ArrayValue):
        tag = (str(v.inner.name), str(v.inner.struct_name)) if v.inner is not None else None
        return ('array', tag, tuple(canon(pkg, x) for x in v.items))
    if isinstance(v, P.StructValue):
        return ('struct', canon(pkg, v.props))
    if isinstance(v, P.ObjectRef):
        return ('ref', pkg.object_path(v.index))
    if isinstance(v, P.NameValue):
        return ('name', str(v.text))
    if isinstance(v, P.StrValue):
        return ('str', str(v.text))
    if isinstance(v, P.SoftPath):
        return ('soft', str(v.asset), str(v.sub_path))
    if isinstance(v, P.NativeStruct):
        return ('native', v.struct_name, tuple(v.values))
    if isinstance(v, P.TextValue):
        return ('text', v.flags, v.history, tuple(str(x) for x in v.parts), v.has_string)
    if isinstance(v, P.Raw):
        return ('raw', v.data)
    if isinstance(v, (bytes, bytearray)):
        return ('bytes', bytes(v))
    if isinstance(v, float):
        return ('f', struct.pack('<d', v))             # exact, also -0.0
    return ('v', type(v).__name__, v)


def short(pkg, v, limit=70):
    """a short readable form of a value for the report"""
    if v is None:
        return '(not set: game default)'
    if isinstance(v, P.Prop):
        v = v.value
    if isinstance(v, P.NameValue) or isinstance(v, P.StrValue):
        s = str(v.text)
    elif isinstance(v, P.ObjectRef):
        s = str(pkg.object_path(v.index))
    elif isinstance(v, P.SoftPath):
        s = str(v.asset)
    elif isinstance(v, P.NativeStruct):
        s = '(%s)' % ', '.join('%g' % x if isinstance(x, float) else str(x) for x in v.values)
    elif isinstance(v, P.TextValue):
        s = '"%s"' % (v.parts[-1] if v.parts else '')
    elif isinstance(v, P.ArrayValue):
        s = '[%d items]' % len(v.items)
    elif isinstance(v, P.StructValue) or _is_props(v):
        s = '{%d fields}' % len(v.props if isinstance(v, P.StructValue) else v)
    elif isinstance(v, P.Raw):
        s = '<%d bytes>' % len(v.data)
    elif isinstance(v, float):
        s = '%g' % v
    else:
        s = repr(v)
    if len(s) <= limit:
        return s
    if isinstance(v, (P.ObjectRef, P.SoftPath)) or s.startswith('/'):
        return '...' + s[-(limit - 3):]                 # object paths: the end says what it is
    return s[:limit - 3] + '...'


class Porter:
    """copies decoded values from one package into another: names become plain text (the target adds them to its name map), object
    references are found in the target by object path, missing imports are added"""

    def __init__(self, dst):
        self.dst = dst
        self._paths = None

    def _index(self):
        if self._paths is None:
            self._paths = {}
            for i in range(len(self.dst.imports)):
                self._paths.setdefault(self.dst.object_path(-i - 1), -i - 1)
            for i in range(len(self.dst.exports)):
                self._paths.setdefault(self.dst.object_path(i + 1), i + 1)
        return self._paths

    def ref(self, src, index):
        if index == 0:
            return 0
        path = src.object_path(index)
        found = self._index().get(path)
        if found is not None:
            return found
        if index > 0:
            raise Unmergeable('refers to an object of its own file that the merged file does not have (%s)' % path)
        im = src.imports[-index - 1]
        outer = self.ref(src, im['outer']) if im['outer'] else 0
        if outer > 0:
            raise Unmergeable('import inside an export (%s)' % path)
        self.dst.imports.append(dict(class_package=str(im['class_package']), class_name=str(im['class_name']), outer=outer, name=str(im['name'])))
        new = -len(self.dst.imports)
        self._paths[path] = new
        return new

    def value(self, src, v, guid_ok=False):
        if src is self.dst:
            return v
        if isinstance(v, P.Prop):
            q = P.Prop(str(v.name), str(v.type), None, v.array_index, _s(v.struct_name), v.struct_guid, _s(v.enum_name), _s(v.inner_type),
                       _s(v.value_type), v.guid)
            q.value = self.value(src, v.value, guid_ok=(v.type == 'StructProperty' and v.struct_name == 'Guid'))
            return q
        if isinstance(v, list):
            return [self.value(src, x, guid_ok) for x in v]
        if isinstance(v, P.ArrayValue):
            inner = self.value(src, v.inner) if v.inner is not None else None
            g = v.inner is not None and v.inner.struct_name == 'Guid'
            return P.ArrayValue([self.value(src, x, g) for x in v.items], inner)
        if isinstance(v, P.StructValue):
            return P.StructValue(self.value(src, v.props))
        if isinstance(v, P.ObjectRef):
            return P.ObjectRef(self.ref(src, v.index))
        if isinstance(v, P.NameValue):
            return P.NameValue(str(v.text))
        if isinstance(v, P.StrValue):
            return P.StrValue(v.text if not hasattr(v.text, 'ref') else str(v.text))
        if isinstance(v, P.SoftPath):
            return P.SoftPath(str(v.asset), v.sub_path)
        if isinstance(v, P.NativeStruct):
            return P.NativeStruct(v.struct_name, list(v.values))
        if isinstance(v, P.TextValue):
            return P.TextValue(v.flags, v.history, [str(x) if hasattr(x, 'ref') else x for x in v.parts], v.has_string)
        if isinstance(v, P.Raw):
            if guid_ok:
                return P.Raw(v.data)
            raise Unmergeable('data the tool cannot read (%d bytes) changed' % len(v.data))
        return v


def _s(x):
    return None if x is None else str(x)


def _leaves(pkg, v, pre, out):
    if v is None:
        return out
    if isinstance(v, P.StructValue):
        v = v.props
    if _is_props(v):
        for p in v:
            _leaves(pkg, p.value, '%s%s%s' % (pre, '.' if pre else '', p.name) + ('[%d]' % p.array_index if p.array_index else ''), out)
    elif isinstance(v, P.ArrayValue) and v.items and isinstance(v.items[0], P.StructValue):
        for i, x in enumerate(v.items):
            _leaves(pkg, x, '%s[%d]' % (pre, i), out)
        out[pre + '.count'] = (('n', len(v.items)), str(len(v.items)))
    else:
        out[pre] = (canon(pkg, v), short(pkg, v, 30))
    return out


def field_diff(versions, limit=8):
    """for a conflict between whole rows / structs: the fields whose values differ, 'Field: a | b'"""
    if not all(x[2] is not None and (_is_props(x[2]) or isinstance(x[2], P.StructValue)) for x in versions):
        return []
    flats = [(x[0], _leaves(x[1], x[2], '', {})) for x in versions]
    keys = []
    for _, f in flats:
        keys += [k for k in f if k not in keys]
    out = []
    for k in keys:
        vals = [f.get(k) for _, f in flats]
        if len(set(v[0] if v else None for v in vals)) > 1:
            out.append('%s: %s' % (k, ' | '.join('%s=%s' % (l, v[1] if v else '-') for (l, _), v in zip(flats, vals))))
    return out[:limit] + (['... %d more fields differ' % (len(out) - limit)] if len(out) > limit else [])


# ---------------------------------------------------------------- three-way merge

class Merge:
    """merges the versions of one file. Versions are (label, package, value); the base is the game's copy. Every result value is a value
    of the target package (ported when it comes from another one)."""

    def __init__(self, base_pkg, target_pkg, prefer):
        self.base, self.target, self.prefer = base_pkg, target_pkg, prefer
        self.port = Porter(target_pkg)
        self.conflicts = []        # (path, [(label, short)], winner label)
        self.changes = []          # (path, label) applied changes (for the report)

    def _rank(self, versions):
        """versions in priority order, lowest first (the game's own order, --prefer on top)"""
        return sorted(versions, key=lambda x: (self.prefer.get(x[0], -1), x[3]))

    def value(self, path, base, versions):
        """base: value in the base package (None = absent); versions: [(label, pkg, value or None, order)] -> (pkg, value) of the result"""
        cb = canon(self.base, base) if base is not None else None
        changed = [x for x in versions if (canon(x[1], x[2]) if x[2] is not None else None) != cb]
        if not changed:
            own = next((x for x in versions if x[1] is self.target), None)
            if own is not None:
                return self.target, own[2]
            return self.base, base
        kinds = set(canon(x[1], x[2]) if x[2] is not None else None for x in changed)
        if len(kinds) == 1:
            for x in changed:
                self.changes.append((path, x[0]))
            pick = next((x for x in changed if x[1] is self.target), changed[-1])
            return pick[1], pick[2]
        # several different changes: go inside when every side has the same kind of container
        sides = [base] + [x[2] for x in changed]
        if base is not None and all(s is not None for s in sides):
            if all(_is_props(s) for s in sides):
                return self.target, self.props(path, base, changed)
            if all(isinstance(s, P.StructValue) for s in sides):
                return self.target, P.StructValue(self.props(path, base.props, [(l, p, v.props, o) for l, p, v, o in changed]))
            if all(isinstance(s, P.ArrayValue) for s in sides):
                r = self.array(path, base, changed)
                if r is not None:
                    return self.target, r
        ranked = self._rank(changed)
        win = ranked[-1]
        self.conflicts.append((path, [(x[0], short(x[1], x[2])) for x in ranked], win[0], field_diff(ranked)))
        return win[1], win[2]

    def _ported(self, pkg, v):
        return self.port.value(pkg, v) if v is not None else None

    def props(self, path, base, versions):
        """tagged property lists, by (name, array index)"""
        keyf = lambda p: (str(p.name), p.array_index)
        bmap = {keyf(p): p for p in base}
        vmaps = [(l, pk, {keyf(p): p for p in v}, o) for l, pk, v, o in versions]
        keys = [keyf(p) for p in base]
        for _, _, m, _ in vmaps:
            keys += [k for k in m if k not in keys]
        out = []
        for k in keys:
            name = '%s.%s' % (path, k[0]) + ('[%d]' % k[1] if k[1] else '')
            pkg, p = self.prop(name, bmap.get(k), [(l, pk, m.get(k), o) for l, pk, m, o in vmaps])
            if p is not None:
                out.append(self._ported(pkg, p))
        return out

    def prop(self, path, base, versions):
        """one property: merges its value, keeps the tag of the side that won"""
        cb = canon(self.base, base) if base is not None else None
        changed = [x for x in versions if (canon(x[1], x[2]) if x[2] is not None else None) != cb]
        same_tag = base is not None and all(x[2] is not None and (str(x[2].type), str(x[2].struct_name), str(x[2].inner_type)) ==
                                            (str(base.type), str(base.struct_name), str(base.inner_type)) for x in changed)
        if len(changed) > 1 and same_tag and len(set(canon(x[1], x[2]) for x in changed)) > 1:
            pkg, val = self.value(path, base.value, [(l, pk, p.value, o) for l, pk, p, o in versions])
            if self.base is self.target:
                q = P.Prop(base.name, base.type, None, base.array_index, base.struct_name, base.struct_guid, base.enum_name, base.inner_type,
                           base.value_type, base.guid)
            else:
                q = P.Prop(str(base.name), str(base.type), None, base.array_index, _s(base.struct_name), base.struct_guid, _s(base.enum_name),
                           _s(base.inner_type), _s(base.value_type), base.guid)
            q.value = self.port.value(pkg, val) if pkg is not self.target else val
            return self.target, q
        return self.value(path, base, versions)

    def rows(self, path, base, versions):
        """data table rows, by row name (rows added by several mods: in priority order)"""
        bmap = {str(n): p for n, p in base}
        vmaps = [(l, pk, {str(n): p for n, p in v}, o) for l, pk, v, o in versions]
        keys = [str(n) for n, _ in base]
        for _, _, m, _ in sorted(vmaps, key=lambda x: x[3]):
            keys += [k for k in m if k not in keys]
        out = []
        for k in keys:
            pkg, props = self.value('%s[%s]' % (path, k), bmap.get(k), [(l, pk, m.get(k), o) for l, pk, m, o in vmaps])
            if props is not None:
                out.append((k, self._ported(pkg, props)))
        return out

    def array(self, path, base, versions):
        """arrays, like diff3: every side's edits against the game's list (items added, removed or changed in place) are combined when
        they touch different parts of the list; items added at the same place by several sides are all kept (in priority order, identical
        ones once); the same items changed in place by several sides merge field by field; other overlaps: the winner's edit, a conflict"""
        ids = {}
        key = lambda c: ids.setdefault(c, len(ids))
        bk = [key(canon(self.base, x)) for x in base.items]
        hunks = []                                  # [i1, i2, label, pkg, items, order, keys]
        for l, pk, v, o in versions:
            vk = [key(canon(pk, x)) for x in v.items]
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, bk, vk, autojunk=False).get_opcodes():
                if tag != 'equal':
                    hunks.append((i1, i2, l, pk, v.items[j1:j2], o, tuple(vk[j1:j2])))
        hunks.sort(key=lambda h: (h[0], h[1], self.prefer.get(h[2], -1), h[5]))
        clusters = []
        for h in hunks:
            if clusters:
                c = clusters[-1]
                c1, c2 = c['range']
                if (h[0] < c2 and c1 < h[1]) or (h[0] == h[1] == c1 == c2) or (c1 < h[0] < c2) or (h[0] < c1 < h[1]):
                    c['hunks'].append(h)
                    c['range'] = (min(c1, h[0]), max(c2, h[1]))
                    continue
            clusters.append({'range': (h[0], h[1]), 'hunks': [h]})
        out, pos = [], 0
        base_item = lambda i: self._ported(self.base, base.items[i])
        for c in clusters:
            c1, c2 = c['range']
            out += [base_item(i) for i in range(pos, c1)]
            pos = c2
            hs = c['hunks']
            labels = {h[2] for h in hs}
            if len(labels) == 1 or len({(h[0], h[1], h[6]) for h in hs}) == 1:
                for h in hs if len(labels) == 1 else hs[-1:]:
                    out += [self._ported(h[3], x) for x in h[4]]
                    self.changes.append(('%s[%d:%d]' % (path, h[0], h[1]), h[2]))
                continue
            if c1 == c2:                            # items added at the same place by several sides
                seen = set()
                for h in hs:
                    for x, k in zip(h[4], h[6]):
                        if k not in seen:
                            seen.add(k)
                            out.append(self._ported(h[3], x))
                    self.changes.append(('%s[%d+]' % (path, c1), h[2]))
                continue
            if all((h[0], h[1]) == (c1, c2) and len(h[4]) == c2 - c1 for h in hs):
                for k in range(c2 - c1):            # the same items changed in place by several sides
                    pkg, x = self.value('%s[%d]' % (path, c1 + k), base.items[c1 + k], [(h[2], h[3], h[4][k], h[5]) for h in hs])
                    out.append(self._ported(pkg, x))
                continue
            win = self._rank([(h[2], h[3], h, h[5]) for h in hs])[-1]
            wl = win[0]
            self.conflicts.append(('%s[%d:%d]' % (path, c1, c2), [(h[2], '%d items -> %d' % (h[1] - h[0], len(h[4]))) for h in hs], wl, []))
            wh = sorted((h for h in hs if h[2] == wl), key=lambda h: h[0])
            p = c1
            for h in wh:
                out += [base_item(i) for i in range(p, h[0])]
                out += [self._ported(h[3], x) for x in h[4]]
                p = h[1]
            out += [base_item(i) for i in range(p, c2)]
        out += [base_item(i) for i in range(pos, len(base.items))]
        inner = base.inner if self.base is self.target else (self.port.value(self.base, base.inner) if base.inner is not None else None)
        return P.ArrayValue(out, inner)


# ---------------------------------------------------------------- one file

def unresolved(pkg):
    """imports retoc's converter could not resolve: it writes them as /Engine/UnknownPackage(.UnknownExport); saving such a package
    would turn them into null references"""
    return sum(1 for im in pkg.imports if str(im['name']) in ('UnknownExport', 'UnknownPackage') or
               str(pkg.object_path(-pkg.imports.index(im) - 1)).startswith('/Engine/UnknownPackage'))


def _exports(pkg):
    return {pkg.object_path(i + 1): e for i, e in enumerate(pkg.exports)}


def _opaque(e):
    b = e['body']
    return (b.raw, b.tail, repr(b.guid_flag), b.rows is None, b.props is None)


def merge_asset(stem, base_file, sides, prefer, out_root):
    """sides: [(mod label, legacy file, order)], lowest order first. Writes the merged file under out_root; returns a report dict."""
    rep = {'asset': stem, 'mods': [s[0] for s in sides], 'status': '', 'conflicts': [], 'changes': 0, 'note': ''}
    base = Package.load(base_file).parse_exports()
    pkgs = [(label, Package.load(f).parse_exports(), order, f) for label, f, order in sides]
    for label, pkg in [('the game', base)] + [(l, p) for l, p, _, _ in pkgs]:
        n = unresolved(pkg)
        if n:
            raise Unmergeable('retoc could not resolve %d of its references in %s\'s copy (they read as /Engine/UnknownPackage); '
                              'a merged copy would break them in the game' % (n, label))
    bex = _exports(base)
    # the target: the game's copy, or the one mod that changes what cannot be merged (added exports, unreadable data)
    special = []
    for label, pkg, order, f in pkgs:
        ex = _exports(pkg)
        if set(bex) - set(ex):
            raise Unmergeable('%s removes objects from this file' % label)
        if set(ex) - set(bex) or any(_opaque(ex[k]) != _opaque(bex[k]) for k in bex):
            special.append((label, pkg, order, f))
    if len(special) > 1:
        raise Unmergeable('%s change parts of this file that cannot be merged (added objects or unreadable data)'
                          % ' and '.join(s[0] for s in special))
    target = special[0][1] if special else base
    tsrc = special[0][3] if special else base_file
    m = Merge(base, target, prefer)
    tex = _exports(target)
    for path, be in bex.items():
        te = tex[path]
        if be['body'].raw is not None:
            continue                                   # unreadable and unchanged by everyone but the target (checked above)
        versions = [(l, pk, _exports(pk)[path]['body'], o) for l, pk, o, _ in pkgs]
        pkg, props = m.value(path.rsplit('.', 1)[-1], be['body'].props, [(l, pk, b.props, o) for l, pk, b, o in versions])
        te['body'].props = m._ported(pkg, props)
        if be['body'].rows is not None:
            te['body'].rows = m.rows(path.rsplit('.', 1)[-1], be['body'].rows, [(l, pk, b.rows, o) for l, pk, b, o in versions])
    dst = Path(out_root) / Path(tsrc).relative_to(_legacy_root(tsrc, stem))
    target.save(dst)
    for comp in Path(tsrc).parent.glob(Path(tsrc).stem + '.*'):     # .ubulk / .uptnl next to the target's copy
        if comp.suffix not in ('.uasset', '.umap', '.uexp'):
            shutil.copy2(comp, dst.with_suffix(comp.suffix))
    rep['changes'] = len(m.changes)
    rep['conflicts'] = [{'at': p, 'values': v, 'winner': w, 'fields': f} for p, v, w, f in m.conflicts]
    rep['status'] = 'merged with conflicts' if m.conflicts else 'merged'
    if special:
        rep['note'] = 'built on %s\'s copy (it changes parts that cannot be merged; the others do not touch them)' % special[0][0]
    rep['_check'] = (base_file, [(l, f) for l, _, _, f in pkgs], dst, [c['at'] for c in rep['conflicts']])
    return rep


def _legacy_root(f, stem):
    s = Path(f).as_posix()
    return Path(s[:s.index(stem)])


# ---------------------------------------------------------------- check (independent of the merge code above)

def kept(bp, b, mp, mv, rp, r):
    """True when every change of the mod (base b -> mod mv) is present in the result r"""
    cb = canon(bp, b) if b is not None else None
    cm = canon(mp, mv) if mv is not None else None
    if cm == cb:
        return True
    cr = canon(rp, r) if r is not None else None
    if cr == cm:
        return True
    if b is None or mv is None or r is None:
        return False
    if _is_props(b) and _is_props(mv) and _is_props(r):
        k = lambda p: (str(p.name), p.array_index)
        B, M, R = ({k(p): p for p in x} for x in (b, mv, r))
        return all(kept(bp, B.get(key), mp, M.get(key), rp, R.get(key)) for key in set(B) | set(M))
    if isinstance(b, P.Prop) and isinstance(mv, P.Prop) and isinstance(r, P.Prop):
        return kept(bp, b.value, mp, mv.value, rp, r.value)
    if all(isinstance(x, P.StructValue) for x in (b, mv, r)):
        return kept(bp, b.props, mp, mv.props, rp, r.props)
    if all(isinstance(x, P.ArrayValue) for x in (b, mv, r)):
        cbs = [canon(bp, x) for x in b.items]
        cms = [canon(mp, x) for x in mv.items]
        crs = [canon(rp, x) for x in r.items]
        CB, CM, CR = (collections.Counter(x) for x in (cbs, cms, crs))
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, cbs, cms, autojunk=False).get_opcodes():
            if tag == 'equal':
                continue
            if tag == 'replace' and i2 - i1 == j2 - j1:          # changed in place: some item of the result carries the change
                for k in range(i2 - i1):
                    if not any(kept(bp, b.items[i1 + k], mp, mv.items[j1 + k], rp, x) for x in r.items):
                        return False
                continue
            if any(CR[x] < CM[x] - CB[x] for x in cms[j1:j2]):  # added items are there
                return False
            if any(CM[x] < CB[x] and CR[x] > CM[x] for x in cbs[i1:i2]):   # removed items are gone
                return False
        return True
    return False


def check_asset(rep, merged=None):
    base_file, mods, staged, conflict_paths = rep['_check']
    merged = merged or staged
    bp = Package.load(base_file).parse_exports()
    rp = Package.load(merged).parse_exports()          # the merged file must read back completely
    lost = []
    bex, rex = _exports(bp), _exports(rp)
    for label, f in mods:
        mp = Package.load(f).parse_exports()
        mex = _exports(mp)
        for path, be in bex.items():
            if be['body'].raw is not None:
                continue
            short_path = path.rsplit('.', 1)[-1]
            mb, rb = mex[path]['body'], rex[path]['body']
            if rb.raw is not None:
                lost.append('%s: %s is no longer readable' % (label, short_path))
                continue
            k = lambda p: (str(p.name), p.array_index)
            for key in set(map(k, be['body'].props)) | set(map(k, mb.props)):
                at = '%s.%s' % (short_path, key[0]) + ('[%d]' % key[1] if key[1] else '')
                pick = lambda props: next((p for p in props if k(p) == key), None)
                if not kept(bp, pick(be['body'].props), mp, pick(mb.props), rp, pick(rb.props)) and not _under(at, conflict_paths):
                    lost.append('%s: %s' % (label, at))
            if be['body'].rows is not None:
                B, M, R = ({str(n): p for n, p in x} for x in (be['body'].rows, mb.rows or [], rb.rows or []))
                for row in set(B) | set(M):
                    at = '%s[%s]' % (short_path, row)
                    if not kept(bp, B.get(row), mp, M.get(row), rp, R.get(row)) and not _under(at, conflict_paths):
                        lost.append('%s: %s' % (label, at))
    return lost


def _under(at, paths):
    return any(at == p or at.startswith(p + '.') or at.startswith(p + '[') or p.startswith(at + '.') or p.startswith(at + '[') for p in paths)


# ---------------------------------------------------------------- text tables

def merge_texts(mods, game_pak, prefer, stage, log):
    holders = {}
    for m in mods:
        for rel, (pk, order) in m.texts.items():
            holders.setdefault(rel, []).append((m.name, pk, order))
    shared = {rel: hs for rel, hs in holders.items() if len(hs) > 1}
    reports = []
    for rel, hs in sorted(shared.items()):
        hs.sort(key=lambda h: (prefer.get(h[0], -1), h[2]))
        g = _run_bytes([REPAK, 'get', game_pak, rel]) if game_pak else None
        if not g:
            reports.append({'asset': rel, 'mods': [h[0] for h in hs], 'status': 'not merged', 'note': 'the game has no such text table', 'conflicts': []})
            continue
        base = LOC.Locres(g)
        game = {(ns, k[0]): k[2] for ns, keys in base.ns for k in keys}
        cur = {(ns, k[0]): k for ns, keys in base.ns for k in keys}
        who, conflicts, n = {}, [], 0
        for label, pk, order in hs:
            data = _run_bytes([REPAK, 'get', pk, rel])
            if not data:
                continue
            for ns, keys in LOC.Locres(data).ns:
                for k in keys:
                    key = (ns, k[0])
                    if key in game and _visible(game[key]) == _visible(k[2]):
                        continue                                  # the game's text (the hidden UE:Meta key may differ, it is only an id)
                    if key in who and _visible(cur[key][2]) != _visible(k[2]):
                        conflicts.append({'at': '%s/%s' % key, 'values': [(who[key], _visible(cur[key][2])[:60]), (label, _visible(k[2])[:60])],
                                          'winner': label})
                    if key in cur:
                        cur[key][1], cur[key][2] = k[1], k[2]
                    else:
                        grp = next((gr for gr in base.ns if gr[0] == ns), None)
                        if grp is None:
                            grp = [ns, []]
                            base.ns.append(grp)
                        row = [k[0], k[1], k[2]]
                        grp[1].append(row)
                        cur[key] = row
                    who[key] = label
                    n += 1
        dst = stage / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(base.save())
        reports.append({'asset': rel, 'mods': [h[0] for h in hs], 'status': 'merged with conflicts' if conflicts else 'merged',
                        'changes': n, 'conflicts': conflicts, 'note': ''})
    return reports


def _visible(text):
    return re.sub(r'^\[UE:Meta [^\]]*/\]', '', text)


def _run_bytes(args):
    r = subprocess.run([str(a) for a in args], capture_output=True)
    return r.stdout if r.returncode == 0 and r.stdout else None


# ---------------------------------------------------------------- code mods

def check_code(mods):
    out = []
    slots = {}
    for m in mods:
        for f in m.exefs:
            if f.name.startswith('subsdk') or f.name == 'main':
                slots.setdefault(f.name, []).append(m.name)
    for slot, names in sorted(slots.items()):
        if len(names) > 1:
            out.append('%s is in %s: only one of them can run (the emulator loads one file per slot). Move one mod to a free slot.'
                       % (slot, ', '.join(names)))
    return out


# ---------------------------------------------------------------- main

def run(mod_paths, game_paks=None, base_legacy=None, out=None, name='merged', prefer=(), check_only=False, log=print):
    if RETOC is None:
        raise SystemExit('retoc not found (put it in tools/ next to p4kit, on PATH, or set P4_RETOC)')
    out = Path(out or Path.cwd() / name)
    if out.exists() and any(out.iterdir()) and not (out / 'merge-report.json').exists():
        raise SystemExit('%s already exists and was not made by this tool: pick another output folder' % out)
    if any(Path(m).expanduser().resolve() == out.resolve() for m in mod_paths):
        raise SystemExit('the output folder is one of the mods')
    game_paks = Path(game_paks) if game_paks else None
    if game_paks and not (game_paks / 'global.utoc').exists():
        raise SystemExit('no global.utoc in %s: give the folder that holds the game\'s own containers' % game_paks)
    if not game_paks:
        raise SystemExit('--game-paks is needed to read the mods (their files refer to the game\'s)')
    prefer = {n: i for i, n in enumerate(prefer)}
    tmp = _workdir(game_paks)
    tmp_dirs.append(tmp)
    WORK[:] = [tmp]
    try:
        mods = [Mod(p, tmp) for p in mod_paths]
        names = [m.name for m in mods]
        if len(set(names)) != len(names):
            raise SystemExit('two mods have the same folder name: %s' % names)
        for m in mods:
            m.scan(tmp, log)
            log('%s: %d game files, %d text tables%s' % (m.name, len(m.assets), len(m.texts), ', code: ' + ' '.join(f.name for f in m.exefs) if m.exefs else ''))
        holders = {}
        for m in mods:
            for st in m.assets:
                holders.setdefault(st, []).append(m)
        shared = {st: ms for st, ms in holders.items() if len(ms) > 1}
        report = {'mods': names, 'shared': len(shared), 'files': [], 'code': check_code(mods), 'container': None}
        # same container file names: one file replaces the other before the game even sees it
        seen = {}
        for m in mods:
            for f in m.utocs + m.paks:
                seen.setdefault(f.name, []).append(m.name)
        report['samename'] = {k: v for k, v in seen.items() if len(v) > 1}
        log('%d game files are changed by more than one mod' % len(shared))
        stage = tmp / 'stage'
        if not check_only:
            legacy = {m.name: tmp / ('legacy-' + m.name) for m in mods}
            for m in mods:
                sts = [st for st, ms in shared.items() if m in ms]
                if sts:
                    m.extract(sts, game_paks, legacy[m.name], log)
            base_root = Path(base_legacy) if base_legacy else tmp / 'base'
            if not base_legacy and shared:
                d = Path(tempfile.mkdtemp(prefix='game-', dir=tmp))
                for f in ('global.utoc', 'global.ucas', 'Carrot4-Switch.utoc', 'Carrot4-Switch.ucas'):
                    _link(game_paks / f, d / f)
                for st in shared:
                    _run([RETOC, 'to-legacy', '--version', 'UE4_26', '--no-shaders', '-f', '/%s.' % st.rsplit('/', 1)[-1], d, base_root])
        for st, ms in sorted(shared.items()):
            ms = sorted(ms, key=lambda m: m.assets[st][1])
            orders = [m.assets[st][1] for m in ms]
            rep = {'asset': st, 'mods': [m.name for m in ms], 'status': '', 'conflicts': [], 'note': ''}
            tie = 'two of these mods have containers of the same priority: the game\'s own choice between them is not known' \
                if len(set(orders)) < len(orders) else None
            if check_only:
                rep['status'] = 'shared'
                report['files'].append(rep)
                continue
            bf = _asset_file(base_root, st)
            sides = [(m.name, _asset_file(legacy[m.name], st), m.assets[st][1]) for m in ms]
            if bf is None:
                fs = [f for _, f, _ in sides]
                same = None not in fs and all(_same_file(f, fs[0]) for f in fs[1:])
                rep.update(status='same' if same else 'not merged',
                           note='a new file (not in the game), the same in every mod' if same else
                           'a new file (not in the game), different in each mod: %s wins' % _winner(ms, st, prefer))
            elif any(f is None for _, f, _ in sides):
                rep.update(status='not merged', note='could not convert it from %s' % ', '.join(n for n, f, _ in sides if f is None))
            else:
                try:
                    same = [n for n, f, _ in sides if _same_file(f, bf)]
                    rep = merge_asset(st, bf, sides, prefer, stage)
                    if same:
                        rep['note'] = (rep['note'] + '; ' if rep['note'] else '') + 'the copy in %s is the same as the game\'s' % ', '.join(same)
                    lost = check_asset(rep)
                    if lost:
                        rep['status'] = 'not merged'
                        rep['note'] = 'self-check failed, left out: ' + '; '.join(lost[:6]) + (' ...' if len(lost) > 6 else '')
                        for ext in ('.uasset', '.umap', '.uexp', '.ubulk', '.uptnl'):
                            f = stage / (st + ext)
                            if f.exists():
                                f.unlink()
                except Unmergeable as e:
                    rep.update(status='not merged', note='%s; %s wins' % (e, _winner(ms, st, prefer)))
                except Exception as e:                  # a file p4kit cannot read: reported, never guessed
                    rep.update(status='not merged', note='could not read it (%s: %s); %s wins' % (type(e).__name__, str(e)[:120], _winner(ms, st, prefer)))
            if tie:
                rep['tie'] = tie
            report['files'].append(rep)
        texts_stage = tmp / 'texts'
        game_pak = game_paks / 'Carrot4-Switch.pak'
        if REPAK is not None:
            report['files'] += merge_texts(mods, game_pak if game_pak.exists() else None, prefer, texts_stage, log) if not check_only else \
                [{'asset': rel, 'mods': [m.name for m in mods if rel in m.texts], 'status': 'shared', 'conflicts': [], 'note': ''}
                 for rel in sorted({r for m in mods for r in m.texts}) if sum(rel in m.texts for m in mods) > 1]
        out.mkdir(parents=True, exist_ok=True)
        if not check_only:
            top = max([o for m in mods for _, o in m.assets.values()] + [o for m in mods for _, o in m.texts.values()] + [0])
            n = max(1, (top // 100))                    # container 'Carrot4-Merged_<n>_P' -> order 100 * (n + 1) + 4: above every input
            cname = 'Carrot4-Merged_%d_P' % n
            assert pak_order(cname) > top
            paks = out / 'romfs/Carrot4/Content/Paks'
            if paks.exists():
                shutil.rmtree(paks)
            if any(stage.rglob('*.uexp')):
                paks.mkdir(parents=True)
                p = _run([RETOC, 'to-zen', '--version', 'UE4_26', stage, paks / (cname + '.utoc')])
                if p.returncode:
                    raise SystemExit('retoc to-zen failed: ' + (p.stderr or p.stdout)[-400:])
                report['container'] = cname
                verify(report, mods, game_paks, paks / (cname + '.utoc'), stage, tmp, log)
            if texts_stage.exists():
                paks.mkdir(parents=True, exist_ok=True)
                tname = 'Carrot4-MergedText_%d_P.pak' % n
                p = _run([REPAK, 'pack', '--version', 'V11', texts_stage, paks / tname])
                if p.returncode:
                    raise SystemExit('repak pack failed: ' + (p.stderr or p.stdout)[-400:])
                report['texts'] = tname
        for f in report['files']:
            f.pop('_check', None)
        (out / 'merge-report.json').write_text(json.dumps(report, indent=1, default=str))
        (out / 'merge-report.txt').write_text(format_report(report))
        return report
    finally:
        for d in tmp_dirs:
            shutil.rmtree(d, ignore_errors=True)
        tmp_dirs.clear()


def _same_file(a, b):
    a, b = Path(a), Path(b)
    return a.read_bytes() == b.read_bytes() and a.with_suffix('.uexp').exists() == b.with_suffix('.uexp').exists() and \
        (not a.with_suffix('.uexp').exists() or a.with_suffix('.uexp').read_bytes() == b.with_suffix('.uexp').read_bytes())


def verify(report, mods, game_paks, utoc, stage, tmp, log):
    """the real test: convert the packed container back, next to the game and every input mod (their new files resolve the merged
    files' references), and check every mod's changes again on what comes out"""
    d = tmp / 'verify-in'
    d.mkdir()
    for f in ('global.utoc', 'global.ucas', 'Carrot4-Switch.utoc', 'Carrot4-Switch.ucas'):
        _link(game_paks / f, d / f)
    for m in mods:
        for u, ru in m.read_utocs.items():
            if not (d / ru.name).exists():
                _link(ru, d / ru.name)
                _link(ru.with_suffix('.ucas'), d / ru.with_suffix('.ucas').name)
    _link(utoc, d / utoc.name)
    _link(utoc.with_suffix('.ucas'), d / utoc.with_suffix('.ucas').name)
    back = tmp / 'verify-out'
    for f in report['files']:
        if '_check' not in f or not f['status'].startswith('merged'):
            continue
        st = f['asset']
        _run([RETOC, 'to-legacy', '--version', 'UE4_26', '--no-shaders', '-f', '/%s.' % st.rsplit('/', 1)[-1], d, back])
        got = _asset_file(back, st)
        if got is None:
            f['verify'] = 'FAILED: could not read it back from the packed container'
            continue
        try:
            lost = check_asset(f, got)
        except Exception as e:
            lost = ['%s: %s' % (type(e).__name__, str(e)[:100])]
        f['verify'] = 'ok' if not lost else 'FAILED: ' + '; '.join(lost[:6])
    bad = [f['asset'] for f in report['files'] if f.get('verify', 'ok') != 'ok']
    log('read back from %s: %d files checked, %d failed' % (utoc.name, sum('verify' in f for f in report['files']), len(bad)))
    report['verified'] = not bad


def _winner(ms, st, prefer):
    return sorted(ms, key=lambda m: (prefer.get(m.name, -1), m.assets[st][1]))[-1].name


def format_report(r):
    L = ['Merge of: ' + ', '.join(r['mods']), '']
    if r.get('samename'):
        L.append('SAME FILE NAMES (one replaces the other before the game sees them, nothing can merge that; rename one mod\'s container):')
        L += ['  %s: %s' % (k, ', '.join(v)) for k, v in r['samename'].items()] + ['']
    if r['code']:
        L.append('CODE MODS:')
        L += ['  ' + c for c in r['code']] + ['']
    files = r['files']
    ok = [f for f in files if f['status'] == 'merged']
    cf = [f for f in files if f['status'] == 'merged with conflicts']
    no = [f for f in files if f['status'] == 'not merged']
    sm = [f for f in files if f['status'] == 'same']
    sh = [f for f in files if f['status'] == 'shared']
    L.append('%d files changed by more than one mod: %d merged, %d merged with conflicts, %d not merged, %d identical in every mod%s'
             % (len(files), len(ok), len(cf), len(no), len(sm), ', %d listed (check only)' % len(sh) if sh else ''))
    if 'verified' in r:
        L.append('Read back from the packed container and checked: ' + ('every merged file keeps every mod\'s changes' if r['verified'] else
                                                                         'SOME FILES FAILED, see below'))
    if r.get('container') or r.get('texts'):
        L.append('Output: ' + ' + '.join(x for x in (r.get('container') and r['container'] + '.utoc/.ucas', r.get('texts')) if x)
                 + '  (keep the original mods enabled too)')
    L.append('')
    for title, group in (('MERGED', ok), ('MERGED WITH CONFLICTS (the winner\'s value is used)', cf), ('NOT MERGED (the game\'s normal order decides)', no),
                         ('IDENTICAL IN EVERY MOD (no problem)', sm), ('CHANGED BY MORE THAN ONE MOD', sh)):
        if not group:
            continue
        L.append(title + ':')
        for f in group:
            L.append('  %s   [%s]' % (f['asset'].replace(CONTENT, ''), ', '.join(f['mods'])))
            if f.get('note'):
                L.append('      ' + f['note'])
            if f.get('verify', 'ok') != 'ok':
                L.append('      ' + f['verify'])
            if f.get('tie'):
                L.append('      ' + f['tie'])
            for c in f['conflicts'][:12]:
                if c.get('fields'):
                    L.append('      %s: differs in %s -> %s wins' % (c['at'], ', '.join(a for a, _ in c['values']), c['winner']))
                    L += ['          ' + x for x in c['fields']]
                else:
                    L.append('      %s: %s -> %s' % (c['at'], '; '.join('%s = %s' % (a, b) for a, b in c['values']), c['winner']))
            if len(f['conflicts']) > 12:
                L.append('      ... %d more' % (len(f['conflicts']) - 12))
        L.append('')
    return '\n'.join(L) + '\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('mods', nargs='+')
    ap.add_argument('--game-paks', required=True)
    ap.add_argument('--base-legacy')
    ap.add_argument('--out')
    ap.add_argument('--name', default='merged')
    ap.add_argument('--prefer', action='append', default=[])
    ap.add_argument('--check-only', action='store_true')
    a = ap.parse_args()
    if len(a.mods) < 2:
        ap.error('give at least two mods')
    r = run(a.mods, a.game_paks, a.base_legacy, a.out, a.name, a.prefer, a.check_only)
    print()
    print(format_report(r))


if __name__ == '__main__':
    main()
