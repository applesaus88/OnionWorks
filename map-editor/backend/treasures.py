"""New treasure types (experimental): a copy of an existing treasure blueprint class with its own CID, a new DT_OtakaraParameter row
(carry weight, value) and name/description text in a separate plain pak (en-US + en-GB only).
Not done: Zukan/picture-book registration and the model (the copied treasure's model is used)."""
import json, os, re, shutil, subprocess, sys, uuid
from pathlib import Path
from . import config
from .placements import clone

if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit.uasset import Package      # noqa: E402
from p4kit import patch as PATCH      # noqa: E402
from p4kit import locres as LOC       # noqa: E402

OTAKARA_DIR = 'Carrot4/Content/Carrot4/Placeables/Objects/Otakara'
DT_REL = 'Carrot4/Content/Carrot4/Core/GActor/DT_OtakaraParameter.uasset'
GAME_PAK = config.GAME_PAKS / 'Carrot4-Switch.pak'
TEXT_TABLES = [('OtakaraName', 'name'), ('OtakaraName_PictureBook', 'name'), ('OtakaraName_Result', 'name'),
               ('OtakaraDesc', 'desc'), ('OtakaraDescLouie', 'desc'), ('OtakaraDescOlimar', 'desc')]
LANGS = ['en-US', 'en-GB']
UASSET_EDIT = config.UASSET_EDIT / 'bin/Release/net9.0/uasset-edit.dll'
REPAK = config.REPAK                    # the shared copy's tools/repak (was ~/.cargo/bin/repak: only on this Mac)

CUSTOM_CLASS = {}        # new class path -> base class path (read by placements.template_struct)


def class_name(t):
    return 'GOtaP4' + re.sub(r'[^A-Za-z0-9]', '', t['id'])[:10]


def class_path(t):
    n = class_name(t)
    return '/Game/Carrot4/Placeables/Objects/Otakara/%s.%s_C' % (n, n)


def cid_of(t):
    return ('OTAP4' + re.sub(r'[^A-Za-z0-9]', '', t['id']).upper())[:24]


def uasset_edit(src: Path, dst: Path, ops: list, work: Path):
    work.mkdir(parents=True, exist_ok=True)
    opf = work / 'ops.json'
    opf.write_text(json.dumps(ops))
    env = dict(os.environ, DOTNET_ROLL_FORWARD='Major')
    p = subprocess.run([str(config.DOTNET), str(UASSET_EDIT), str(src), str(dst), str(opf)], capture_output=True, text=True, env=env)
    if p.returncode:
        raise RuntimeError('uasset-edit failed: ' + (p.stderr or p.stdout)[-300:])


def _base_cid(base_pkg_file: Path, base_name: str):
    pkg = Package.load(base_pkg_file).parse_exports()
    for e in pkg.exports:
        if str(e['name']) == 'Default__%s_C' % base_name:
            for p in e['body'].props:
                if p.name == 'CID':
                    return str(p.value.text)
    # 2026-11-21: a class that keeps its parent's CID (GNightChappy is a GChappy with ETekiDayActionType::Night, no CID of its own): the parent's
    cls = next((e for e in pkg.exports if str(e['name']) == base_name + '_C'), None)
    sup = cls.get('super_index') if cls else None
    if isinstance(sup, int) and sup < 0:                  # the class's own parent (SuperStruct), not just any blueprint it imports
        im = pkg.imports[-sup - 1]
        nm, outer = str(im.get('name', '')), im.get('outer')
        pk = str(pkg.imports[-outer - 1].get('name', '')) if isinstance(outer, int) and outer < 0 else ''
        if nm.endswith('_C') and pk.startswith('/Game/'):
            f = config.LEGACY / ('Carrot4/Content' + pk[len('/Game'):] + '.uasset')
            if f.exists():
                return _base_cid(f, nm[:-2])
    raise KeyError('CID of ' + base_name)


def _text_with_meta(text: str) -> str:
    return '[UE:Meta key="%s" Scale="1"/]%s' % (uuid.uuid4().hex, text.replace('\n', '\r\n'))


def export(proj: dict, stage: Path, paks_dir: Path, work: Path, log) -> dict:
    tre = [t for t in proj.get('treasures', []) if t.get('base')]
    if not tre:
        return {}
    log('  new treasures (experimental): %d' % len(tre))
    rows = {}
    for t in tre:
        base_pkg = t['base'].split('.')[0]                           # /Game/Carrot4/Placeables/Objects/Otakara/GOtaKaki
        base_name = base_pkg.split('/')[-1]
        src = config.LEGACY / 'Carrot4/Content' / (base_pkg[len('/Game/'):] + '.uasset')
        new_name = class_name(t)
        cid = cid_of(t)
        base_cid = _base_cid(src, base_name)
        dst = stage / OTAKARA_DIR / (new_name + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        uasset_edit(src, dst, [{'op': 'rename_package', 'from': base_name, 'to': new_name},
                               {'op': 'set_name', 'export': 'Default__%s_C' % new_name, 'prop': 'CID', 'value': cid}], work / ('te_' + new_name))
        CUSTOM_CLASS[class_path(t)] = t['base']
        rows[cid] = (base_cid, t, new_name)
        log('    %s: class %s, row %s (copy of %s)' % (t['name'], new_name, cid, base_cid))
    # parameter table rows
    pkg = Package.load(config.LEGACY / DT_REL).parse_exports()
    body = next(e['body'] for e in pkg.exports if e['body'].raw is None and getattr(e['body'], 'rows', None) is not None)
    for cid, (base_cid, t, new_name) in rows.items():
        src_row = next(rp for n, rp in body.rows if str(n) == base_cid)
        props = clone(src_row)
        PATCH.set_path(props, 'ActorName', {'value': new_name})
        n = max(1, int(t.get('carry', 5)))
        PATCH.set_path(props, 'CarryWeightMin', {'value': n})
        PATCH.set_path(props, 'CarryWeightMax', {'value': max(n, int(t.get('carryMax', n)))})     # carryMax: most Pikmin that fit (Pikmin 3 fruit: 2 x weight)
        PATCH.set_path(props, 'Poko', {'value': max(0, int(t.get('value', 100)))})
        body.rows.append((cid, props))
    out = stage / DT_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    pkg.save(out)
    log('  DT_OtakaraParameter: %d rows added' % len(rows))
    _zukan(rows, stage, log)
    # text
    tstage = work / 'text'
    if tstage.exists():
        shutil.rmtree(tstage)
    for table, kind in TEXT_TABLES:
        for lang in LANGS:
            rel = 'Carrot4/Content/Localization/%s/%s/%s.locres' % (table, lang, table)
            data = subprocess.run([str(REPAK), 'get', str(GAME_PAK), rel], capture_output=True).stdout
            L = LOC.Locres(data)
            ns = next(n for n in L.ns)
            for cid, (base_cid, t, new_name) in rows.items():
                txt = t.get('desc', '') if kind == 'desc' else t.get('name', '')
                ns[1].append([cid, LOC.ue_text_hash(txt), _text_with_meta(txt)])
            dst = tstage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(L.save())
    pak = paks_dir / ('Carrot4-Switch_%d_P.pak' % (int(proj.get('build', {}).get('pakIndex', 20)) + 1))
    subprocess.run([str(REPAK), 'pack', '--version', 'V11', str(tstage), str(pak)], check=True, capture_output=True)
    log('  text pak: %s (%d tables x %d languages)' % (pak.name, len(TEXT_TABLES), len(LANGS)))
    return {'treasures': len(tre), 'textPak': pak.name}


ZUKAN_BP = 'Carrot4/Content/Carrot4/Placeables/Zukan/DT_ZukanBP.uasset'
ZUKAN_OTA = 'Carrot4/Content/Carrot4/Placeables/Zukan/DT_ZukanOtakaraParameter.uasset'


def _table(rel):
    pkg = Package.load(config.LEGACY / rel).parse_exports()
    return pkg, next(e['body'] for e in pkg.exports if e['body'].raw is None and getattr(e['body'], 'rows', None) is not None)


def _zukan(rows, stage: Path, log):
    """Piklopedia (Zukan) entries (experimental, only for treasures with 'zukan': true): a DT_ZukanBP row (CID -> class) and a
    DT_ZukanOtakaraParameter row cloned from the base treasure's row with the next ZukanNo; the display stage spawns the new treasure beside the base one."""
    want = {cid: v for cid, v in rows.items() if v[1].get('zukan')}
    if not want:
        return
    pkg1, bp = _table(ZUKAN_BP)
    pkg2, ot = _table(ZUKAN_OTA)
    def ids(rp):
        for p in rp:
            if p.name == 'OtakaraZukanIDInfo':
                d = {q.name: int(q.value) for q in p.value.props}
                return d.get('ZukanNo', 0), d.get('SeriesID', 0)
        return 0, 0
    series_max = {}
    for n, rp in ot.rows:
        no, ser = ids(rp)
        if no < 900:                       # 999 = the series' completion row
            series_max[ser] = max(series_max.get(ser, -1), no)
    for cid, (base_cid, t, new_name) in want.items():
        src_bp = next((rp for n, rp in bp.rows if str(n) == base_cid), None)
        src_ot = next((rp for n, rp in ot.rows if str(n) == base_cid), None)
        if src_bp is None or src_ot is None:
            log('  Zukan: base treasure %s has no Piklopedia row, skipped' % base_cid); continue
        r1 = clone(src_bp)
        next(p for p in r1 if p.name == 'DayCookBlueprint').value.asset = class_path(t)
        bp.rows.append((cid, r1))
        r2 = clone(src_ot)
        ser = ids(src_ot)[1]
        nxt = series_max.get(ser, -1) + 1
        series_max[ser] = nxt
        PATCH.set_path(r2, 'OtakaraZukanIDInfo.ZukanNo', {'value': nxt})
        for i, d in enumerate(next(p for p in r2 if p.name == 'DayParams').value.items):
            PATCH.set_path(d.props, 'ActorName', {'value': cid})
            loc = next(q for q in d.props if q.name == 'Location').value
            loc.values[0] += 120.0 * (i + 1)
        ot.rows.append((cid, r2))
        log('  Zukan entry for %s (series %d, No. %d)' % (t['name'], ser, nxt))
    for rel, pkg in ((ZUKAN_BP, pkg1), (ZUKAN_OTA, pkg2)):
        o = stage / rel
        o.parent.mkdir(parents=True, exist_ok=True)
        pkg.save(o)


def class_path_map(proj):
    return {class_path(t): t for t in proj.get('treasures', []) if t.get('base')}
