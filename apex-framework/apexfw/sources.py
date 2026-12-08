"""Every tuning value of a creature names where it comes from (user 2026-10-18: "make you work more secure, so we have to test less").

The definition's "sources" map gives each value (key = dotted path, see required()) one source string:
  p3data:<file>:<key>[ *k | /k]   a Pikmin 3 data file of the creature (work/<id>/params_flat.json), e.g. p3data:params:mLifeParam.MaxLife
                                  - checked: the key exists and (times k) equals the value
  p3code:0x<VA> <Name>[=<value>]  Pikmin 3 main32.elf (VA = pseudo_c name), e.g. p3code:0x529600 mBiteRadius=30
                                  - checked: VA in the code segment, Name is a string in main32.elf, value (if given) equals the value
  p3model:<folder>/<archive>      a Pikmin 3 model archive - checked: romfs/CMCmn/<folder>/<archive>.szs exists
  p3mat:<material>:<param>[:<i>]  a Pikmin 3 material value of the model (geo.json) - checked: equal (one source value = every element)
  p3anim:<anim>:<material>:<param>=<value>  a value a Pikmin 3 material animation reaches - checked: the animation drives it, value equal
  p4data:<asset>[:<prop>]         read from a Pikmin 4 asset / class
  p4code:0x<offset> <what>        read from the Pikmin 4 1.1.1 executable
  user:<YYYY-MM-DD> "<quote>"     the user chose it (their words, in quotes)
  log:<ryujinx log name>:<text>   measured in a game log - checked: the log exists and holds the text
  p3gen:<map>/<file>.szs:<txt>:<GeneratorID>:<param>[:<i>]  a Pikmin 3 map PLACEMENT value (romfs/CMCmn/generator) - checked: read from the file
      (param spline:<node> = a path node [x, y, z], splineLength = the path length)
  port:<reason>                   a Pikmin 4-side engineering choice with no source-game value (slot ring size, ...): allowed, never counted as data,
                                  listed separately in every report (python3 -m apexfw.sources <id> --port)
  rule:contract <text>            a framework rule, not a tuning choice (NeverCull on a puppet) - checked: apexfw/contract.py has the text
  rule:mistake <N>                the same, from the blueprint's numbered mistake N - checked: the blueprint has it
Words like "derived", "assumed", "about", "~" are refused: a value without a real source is a guess (Phosbat 2026-10-17: search angle,
bulb model and fur were guesses and each cost a test round).

The user approves the whole table once (python3 -m apexfw.sources <id> --approve, run only after the user said yes); the approval stores
a hash of the values + sources + model + behaviours, so a later change without a new approval stops the build.
usage: python3 -m apexfw.sources <id> [--todo] [--approve] | --all"""
import datetime, hashlib, json, re, struct, sys
from pathlib import Path
_SSD = __import__('pathlib').Path(__file__).resolve().parents[3]      # the drive / folder that holds pikmin4-modkit

FW = Path(__file__).resolve().parent.parent
P3 = (_SSD / 'pikmin3')
P3_ROMFS = P3 / 'romfs/CMCmn'
LOGS = Path.home() / 'Library/Logs/Ryujinx'

BANNED = re.compile(r'\b(derived|deriv|guess\w*|assum\w*|approx\w*|about|probably|maybe|roughly|estimat\w*|should be|seems?)\b|~', re.I)
PREFIXES = ('p2data:', 'p2code:', 'pakstore:', 'p3data:', 'p3code:', 'p3model:', 'p3mat:', 'p3anim:', 'p3gen:', 'port:', 'p4data:', 'p4code:', 'user:', 'log:', 'rule:')

# sections whose numbers / flags are tuning values; names / notes / clip and sound names are not
TUNING = ('bite', 'light', 'walk', 'params', 'body', 'habitat', 'death', 'float', 'pull', 'bulb', 'eyelid', 'circuit', 'hair')
SKIP = {'note', 'clips', 'sounds', 'effects', 'components', 'tables', 'path', 'effect', 'base', 'units', 'sources', 'bulbClass',
        'items', 'corpseClass', 'pod', 'closedSlot', 'material', 'startOn'}
TEXT_KEYS = {'shape', 'texture', 'archive', 'clip'}     # strings that ARE design choices (which Pikmin 3 shape / texture / model / animation clip)


def _leaves(prefix, v, out):
    if isinstance(v, dict):
        for k, x in v.items():
            if k in SKIP or k.lower().endswith('note') or k.startswith('#'):
                continue
            if isinstance(x, str):
                if k in TEXT_KEYS:
                    out[prefix + k] = x
                continue
            _leaves(prefix + k + '.', x, out)
    elif isinstance(v, bool) or isinstance(v, (int, float)):
        out[prefix[:-1]] = v
    elif isinstance(v, list) and v and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
        out[prefix[:-1]] = v


def required(d):
    """{key: value} of every value that needs a source"""
    out = {'source.archive': (d.get('source') or {}).get('archive')}
    for sec in TUNING:
        if sec in d:
            _leaves(sec + '.', d[sec], out)
    for n, m in (d.get('materials') or {}).items():
        for k in ('maskR', 'alphaRange', 'opacity'):
            if k in m:
                out['materials.%s.%s' % (n, k)] = m[k]
    if 'volume' in (d.get('audio') or {}):
        out['audio.volume'] = d['audio']['volume']
    for o in d.get('classEdits') or []:
        v = o.get('value')
        if isinstance(v, (bool, int, float)) or (isinstance(v, str) and v.startswith('E') and '::' in v):
            exp = o.get('export', '').replace('{cls}.', '').replace('_GEN_VARIABLE', '').replace('Default__{cls}', 'Default')
            path = [str(p) for p in (o.get('path') or [])] + ([o['name']] if o.get('name') else []) + ([o['prop']] if o.get('prop') else [])
            out['classEdits:%s.%s' % (exp, '.'.join(path))] = v
    return out


_ELF = {}


def _p3elf():
    if not _ELF:
        b = (P3 / 'main32.elf').read_bytes()
        ph, n = struct.unpack_from('<I', b, 0x1c)[0], struct.unpack_from('<H', b, 0x2c)[0]
        segs = []
        for i in range(n):
            t, off, va, pa, fs, ms, fl, al = struct.unpack_from('<8I', b, ph + i * 32)
            if t == 1 and fl & 1:
                segs.append((va, va + ms))
        _ELF.update(bytes=b, code=segs)
    return _ELF


def _params(d):
    """the creature's parsed Pikmin 3 data files (p3source.extract -> params_flat.json)"""
    arch = ((d.get('source') or {}).get('archive') or '').split('/')[-1]
    for w in (FW / 'work' / ('%s_%s' % (d['id'], arch)), FW / 'work' / d['id']):      # the current model's folder first (work/phosbatbulb held the OLD bulb)
        f = w / 'params_flat.json'
        if f.exists():
            return json.loads(f.read_text())
    return None


def _geo(d):
    arch = ((d.get('source') or {}).get('archive') or '').split('/')[-1]
    for w in (FW / 'work' / ('%s_%s' % (d['id'], arch)), FW / 'work' / d['id']):
        f = w / 'geo.json'
        if f.exists():
            return json.loads(f.read_text())
    return None


def _num_eq(a, b):
    if isinstance(a, list) or isinstance(b, list):
        return isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and all(_num_eq(x, y) for x, y in zip(a, b))
    try:
        tol = 0.5 if isinstance(a, int) and not isinstance(a, bool) else 1e-3 * max(1.0, abs(float(b)))     # an integer field (a colour byte) holds the rounded value
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return str(a) == str(b)


def check_source(d, key, value, src):
    """'' when the source is good, else what is wrong"""
    if not isinstance(src, str) or not src.strip():
        return 'no source'
    if BANNED.search(src):
        return 'a guess word in the source (%s): name the Pikmin 3 file / address or the user\'s choice' % BANNED.search(src).group(0)
    if not src.startswith(PREFIXES):
        return 'unknown source kind (use %s)' % ', '.join(p[:-1] for p in PREFIXES)
    kind, _, rest = src.partition(':')
    if kind == 'p2data':
        # Pikmin 2 parameter file values (sources/pikmin2/<enemy>_params.json, copied from the Pikipedia tables): p2data:<table>.<id>[ *k | /k]
        m = re.match(r'(\w+)\.(\w+)(?:\s*([*/])\s*([\d.]+))?$', rest.strip())
        if not m:
            return 'p2data:<table>.<id>[ *k | /k]'
        f = FW / 'sources/pikmin2' / ('%s_params.json' % ((d.get('source') or {}).get('p2name') or d['id']))
        if not f.exists():
            return 'no %s' % f.name
        P = json.loads(f.read_text())
        if m.group(1) not in P or m.group(2) not in P[m.group(1)]:
            return 'Pikmin 2 %s has no %s.%s' % (f.name, m.group(1), m.group(2))
        pv = float(P[m.group(1)][m.group(2)])
        if m.group(3):
            pv = pv * float(m.group(4)) if m.group(3) == '*' else pv / float(m.group(4))
        return '' if _num_eq(value, pv) else 'value %s differs from Pikmin 2 %s.%s = %s' % (value, m.group(1), m.group(2), pv)
    if kind == 'p2code':
        # the Pikmin 2 decompilation (sources/pikmin2/<file>): p2code:<file>:<text that is in it>
        fn, _, text = rest.strip().partition(':')
        f = FW / 'sources/pikmin2' / fn.strip()
        if not f.exists():
            return 'no sources/pikmin2/%s' % fn
        return '' if text.strip() and text.strip() in f.read_text() else '%s has no "%s"' % (fn, text.strip())
    if kind == 'pakstore':
        # a package of a prebuilt model in the container it ships in (sources/pikmin2/<id>_pakstore.json = retoc manifest)
        f = FW / 'sources/pikmin2' / ('%s_pakstore.json' % d['id'])
        if not f.exists():
            return 'no %s' % f.name
        names = [e['packagestoreentry']['packagename'] for e in json.loads(f.read_text())['oplog']['entries']]
        return '' if rest.strip() in names else 'the container has no package %s' % rest.strip()
    if kind == 'p3data':
        m = re.match(r'([\w.]+):(\S+)(?:\s*([*/])\s*([\d.]+))?$', rest.strip())
        if not m:
            return 'p3data:<file>:<key>[ *k | /k]'
        P = _params(d)
        if P is None:
            return 'no Pikmin 3 data extracted for %s (run the build once: p3source.extract)' % d['id']
        f, k = m.group(1), m.group(2)
        if f not in P or k not in P[f]:
            return 'Pikmin 3 %s has no %s' % (f, k)
        pv = P[f][k]
        if m.group(3):
            k_ = float(m.group(4)); f_ = (lambda x: float(x) * k_) if m.group(3) == '*' else (lambda x: float(x) / k_)
            pv = [f_(x) for x in pv] if isinstance(pv, list) else f_(pv)
        if not _num_eq(value, pv):
            return 'value %s differs from Pikmin 3 %s:%s = %s (your own choice? then user:<date> "<quote>")' % (value, f, k, pv)
        return ''
    if kind == 'p3code':
        m = re.match(r'(0x[0-9a-fA-F]+)\s+(\w+)(?:=(\S+))?$', rest.strip())
        if not m:
            return 'p3code:0x<VA> <Name>[=<value>]'
        E = _p3elf()
        va = int(m.group(1), 16)
        if not any(a <= va < b for a, b in E['code']):
            return 'address %s is not in the Pikmin 3 code segment' % m.group(1)
        if m.group(2).encode() not in E['bytes']:
            return 'Pikmin 3 main32.elf has no string %s' % m.group(2)
        if m.group(3) is not None and not _num_eq(value, m.group(3)):
            return 'value %s differs from Pikmin 3 %s = %s' % (value, m.group(2), m.group(3))
        return ''
    if kind in ('p3mat', 'p3anim'):
        G = _geo(d)
        if G is None:
            return 'no Pikmin 3 model extracted for %s (the build extracts it first)' % d['id']
        if kind == 'p3mat':
            m = re.match(r'(\w+):(\w+)(?::(\d+))?$', rest.strip())
            if not m:
                return 'p3mat:<material>:<param>[:<index>]'
            mat = next((x for x in G.get('materials', []) if x['name'] == m.group(1)), None)
            prm = next((x for x in (mat or {}).get('prm', []) if x['name'] == m.group(2)), None)
            if prm is None:
                return 'Pikmin 3 material %s has no %s' % (m.group(1), m.group(2))
            try:
                vals = [float(x) for x in str(prm['val']).split(',')]
            except ValueError:
                return 'Pikmin 3 %s.%s is not numeric (%s)' % (m.group(1), m.group(2), prm['val'])
            if m.group(3) is not None:
                vals = [vals[int(m.group(3))]]
            if isinstance(value, list):
                want = vals * len(value) if len(vals) == 1 else vals[:len(value)]
            else:
                want = vals[0] if len(vals) == 1 else None
            if want is None or not _num_eq(value, want):
                return 'value %s differs from Pikmin 3 %s.%s = %s' % (value, m.group(1), m.group(2), prm['val'])
            return ''
        m = re.match(r'(\w+):(\w+):(\w+)=(\S+)$', rest.strip())
        if not m:
            return 'p3anim:<anim>:<material>:<param>=<value>'
        an = next((a for a in G.get('matAnimData') or [] if a.get('name') == m.group(1)), None)
        mt = next((x for x in (an or {}).get('materials', []) if x['name'] == m.group(2)), None)
        if not mt or not any(i['name'] == m.group(3) for i in mt.get('infos', [])):
            return 'Pikmin 3 animation %s does not drive %s.%s' % (m.group(1), m.group(2), m.group(3))
        target = float(m.group(4))
        ends = [c['keys'][-4] if c.get('keyCols') == 4 and len(c['keys']) >= 4 else None for c in mt.get('curves', [])]
        if ends and not any(e is not None and abs(e - target) < 1e-3 for e in ends):
            return 'animation %s never reaches %s for %s.%s (curve ends %s)' % (m.group(1), target, m.group(2), m.group(3), ends)
        want = [target] * len(value) if isinstance(value, list) else target
        return '' if _num_eq(value, want) else 'value %s is not the animation value %s' % (value, target)
    if kind == 'p3model':
        a = rest.strip()
        folder, _, arch = a.rpartition('/')
        if not (P3_ROMFS / (folder or 'enemy') / (arch + '.szs')).exists():
            return 'no Pikmin 3 archive %s' % a
        if key == 'source.archive' and a.split('/')[-1] != str(value).split('/')[-1]:
            return 'the source names %s but the model is %s' % (a, value)
        if key.endswith('.clip'):                                  # an animation clip of that archive (e.g. the Pikmin's `connect`): it must be in it
            from . import p3source
            pz = p3source.extract(a, FW / 'work' / ('_p3_' + arch), log=lambda *x: None)['pose']
            if str(value) not in json.load(open(pz))['anims']:
                return 'Pikmin 3 %s has no clip %s' % (a, value)
        return ''
    if kind in ('p4data', 'p4code'):
        if kind == 'p4code' and not re.match(r'0x[0-9a-fA-F]+\s+\S', rest.strip()):
            return 'p4code:0x<offset> <what>'
        return '' if rest.strip() else 'empty'
    if kind == 'user':
        if not re.match(r'\d{4}-\d{2}-\d{2}\s+"[^"]{3,}"', rest.strip()):
            return 'user:<YYYY-MM-DD> "<the user\'s words>"'
        return ''
    if kind == 'p3gen':
        m = re.match(r'([\w/]+\.szs):([\w.]+):(\w+):(\w+)(?::(\d+))?$', rest.strip())
        if not m:
            return 'p3gen:<map>/<file>.szs:<txt>:<GeneratorID>:<param>[:<index>]'
        from . import szs
        f = P3_ROMFS / 'generator' / m.group(1)
        if not f.exists():
            return 'no Pikmin 3 generator file %s' % m.group(1)
        t = szs.read_szs(f).get(m.group(2), b'').decode('utf-8', 'replace').replace('\r', '')
        mm = re.search(r'"%s" "\w*" "\w*" # GeneratorID' % re.escape(m.group(3)), t)     # the full 3-part id line (a 2-part "lb01" "" of another class exists too)
        i = mm.start() if mm else -1
        if i < 0:
            return 'no GeneratorID %s in %s' % (m.group(3), m.group(2))
        end = t.find('\n# \n', i)
        blk = t[i:end if end > 0 else i + 4000]
        if m.group(4) in ('spline', 'splineLength'):              # the placement's path (ConnectLine: where the Pikmin chain stands): nodes, then its length
            sm = re.search(r'"spline" #[^\n]*\n\s*(\d+) # node num\n((?:\s*[-\d. ]+// Vector3\n)+)\s*([-\d.]+)', blk)
            if not sm:
                return '%s has no spline' % m.group(3)
            nodes = [[float(x) for x in ln.split('//')[0].split()] for ln in sm.group(2).strip().split('\n')]
            if m.group(4) == 'splineLength':
                pv = float(sm.group(3))
            elif m.group(5) is None or int(m.group(5)) >= len(nodes):
                return 'spline needs a node index 0..%d' % (len(nodes) - 1)
            else:
                pv = nodes[int(m.group(5))]
            return '' if _num_eq(value, pv) else 'value %s differs from Pikmin 3 %s %s = %s' % (value, m.group(3), m.group(4), pv)
        pm = re.search(r'"%s"\s*\n\s*#[^\n]*\n\s*([-\d. ]+)' % m.group(4), blk)
        if not pm:
            return '%s has no %s' % (m.group(3), m.group(4))
        vals = [float(x) for x in pm.group(1).split()]
        pv = vals[int(m.group(5))] if m.group(5) is not None else (vals[0] if len(vals) == 1 else vals)
        return '' if _num_eq(value, pv) else 'value %s differs from Pikmin 3 %s %s = %s' % (value, m.group(3), m.group(4), pv)
    if kind == 'port':
        return '' if len(rest.strip()) >= 12 else 'port:<the reason, in words>'
    if kind == 'rule':
        m = re.match(r'(contract|mistake)\s+(.+)$', rest.strip())
        if not m:
            return 'rule:contract <text> | rule:mistake <N>'
        if m.group(1) == 'contract':
            return '' if m.group(2).strip() in (FW / 'apexfw/contract.py').read_text() else 'apexfw/contract.py has no "%s"' % m.group(2).strip()
        return '' if re.search(r'^%s\. ' % re.escape(m.group(2).strip()), (FW / 'APEX_ENEMY_BLUEPRINT.md').read_text(), re.M) else 'the blueprint has no mistake %s' % m.group(2)
    if kind == 'log':
        name, _, text = rest.partition(':')
        f = LOGS / name.strip()
        if not f.exists():                                   # Ryujinx keeps only its last 3 logs: the ones a value comes from are kept in apex-framework/logs-kept
            f = FW / 'logs-kept' / name.strip()
        if not f.exists():
            return 'no log %s' % name
        if not text.strip() or text.strip().encode() not in f.read_bytes():
            return 'the log has no "%s"' % text.strip()
        return ''
    return 'unknown source kind'


def exempt(d):
    """signed-off creatures (and the ones made before this rule) are reported, never blocked"""
    return bool(d.get('signedOff')) or d.get('sourceRule') == 'legacy'


def table(d):
    """[(key, value, source, problem)]"""
    src = d.get('sources') or {}
    rows = [(k, v, src.get(k), check_source(d, k, v, src.get(k))) for k, v in required(d).items()]
    stale = [(k, None, s, 'no such value in the definition (left over)') for k, s in src.items() if k not in required(d)]
    return rows + stale


def approval_hash(d):
    blob = {'values': required(d), 'sources': d.get('sources') or {}, 'behaviors': sorted(d.get('behaviors') or [])}
    return hashlib.sha256(json.dumps(blob, sort_keys=True, default=str).encode()).hexdigest()[:16]


def problems(d):
    """everything that stops a build of this creature"""
    out = ['%s: %s' % (k, p) for k, v, s, p in table(d) if p]
    ap = d.get('approved') or {}
    if not ap.get('hash'):
        out.append('the design table was never approved by the user (show it: python3 -m apexfw.sources %s; after a yes: --approve)' % d['id'])
    elif ap['hash'] != approval_hash(d):
        out.append('values / sources / behaviours changed since the user approved them on %s: show the changes and approve again' % ap.get('date'))
    return out


def gate(d, log=print):
    """called at the start of every build: refuse a creature with unsourced or unapproved values"""
    pr = problems(d)
    if not pr:
        log('  sources: every value has a checked source, approved %s' % d['approved']['date'])
        return
    if exempt(d):
        log('  sources: %d open point(s) - not blocking (%s)' % (len(pr), 'signed off' if d.get('signedOff') else 'made before the source rule'))
        return
    if d.get('sourceRule') == 'autonomous':
        # user 2026-10-30 ("Ported Enemies", away until Saturday): every value still needs a checked source; only the approval waits for the user
        open_ = [x for x in pr if not x.startswith(('the design table was never', 'values / sources / behaviours changed'))]
        if not open_:
            log('  sources: every value has a checked source; user approval pending (autonomous build, show: python3 -m apexfw.sources %s)' % d['id'])
            return
        pr = open_
    raise RuntimeError('build stopped - %d value(s) without a checked source or approval:\n  ' % len(pr) + '\n  '.join(pr[:40])
                       + ('\n  ... %d more' % (len(pr) - 40) if len(pr) > 40 else '') + '\n(python3 -m apexfw.sources %s)' % d['id'])


def main(argv):
    from .pipeline import load_definition
    if not argv or argv[0] == '--all':
        bad = 0
        for p in sorted((FW / 'enemies').glob('*.enemy.json')):
            d = json.loads(p.read_text())
            pr = problems(d)
            tag = 'ok' if not pr else ('exempt' if exempt(d) else 'OPEN')
            print('%-12s %-6s %d open point(s)' % (d['id'], tag, len(pr)))
            bad += bool(pr) and not exempt(d)
        return 0
    d = load_definition(argv[0])
    rows = table(d)
    if '--approve' in argv:
        pr = [x for x in problems(d) if not x.startswith(('the design table was never', 'values / sources / behaviours changed'))]
        if pr:
            print('cannot approve: fix these first\n  ' + '\n  '.join(pr))
            return 1
        p = FW / 'enemies' / ('%s.enemy.json' % d['id'])
        raw = json.loads(p.read_text())
        raw['approved'] = {'date': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'), 'hash': approval_hash(d)}
        p.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + '\n')
        print('approved %s (%s)' % (d['id'], raw['approved']['hash']))
        return 0
    if '--port' in argv:
        for k, v, src_, p_ in rows:
            if (src_ or '').startswith('port:'):
                print('%-50s %-14s %s' % (k, json.dumps(v)[:14], src_))
        return 0
    todo = '--todo' in argv
    for k, v, s, p in rows:
        if todo and not p:
            continue
        print('%-4s %-58s %-22s %s%s' % ('ok' if not p else 'OPEN', k, json.dumps(v)[:22], s or '-', ('\n       -> ' + p) if p else ''))
    pr = problems(d)
    print('%s: %d value(s), %d open point(s)%s' % (d['id'], len(rows), len(pr), ' (exempt: not blocking)' if exempt(d) else ''))
    for x in pr:
        if not x.split(':')[0] in {r[0] for r in rows}:
            print('  ' + x)
    return 1 if pr and not exempt(d) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
