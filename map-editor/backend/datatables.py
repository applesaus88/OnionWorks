"""Game data table editor (enemy stats, treasure values, Pikmin properties ...): browse DT_* rows, record edits in the project, write patched tables on build."""
import json, sys
from pathlib import Path
from functools import lru_cache
from . import config
if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit.uasset import Package      # noqa: E402
from p4kit import patch as PATCH      # noqa: E402

ROOT = config.ASSETS_JSON / 'Carrot4/Content'


def list_tables():
    return sorted(p.relative_to(ROOT).as_posix()[:-len('.uasset.json')] for p in ROOT.rglob('DT_*.uasset.json'))


@lru_cache(maxsize=8)
def _rows(rel):
    d = json.load(open(ROOT / (rel + '.uasset.json')))
    for e in d['exports']:
        if e.get('rows'):
            return e['rows']
    return {}


def rows(rel):
    return list(_rows(rel))


def row(rel, name):
    r = _rows(rel)[name]
    return {k: v for k, v in r.items() if isinstance(v, (int, float, bool, str)) and not isinstance(v, dict)}


def grid(rel):
    """all rows of a table with their scalar fields (for the spreadsheet editor): {fields: [...], rows: {name: {field: value}}}"""
    rows = _rows(rel)
    out, fields = {}, []
    for n, r in rows.items():
        if not isinstance(r, dict):
            continue
        d = {k: v for k, v in r.items() if isinstance(v, (int, float, bool, str))}
        out[n] = d
        for k in d:
            if k not in fields:
                fields.append(k)
    return {'fields': fields, 'rows': out}


def apply(proj, stage: Path, log):
    from . import levelrules
    edits = (proj.get('dataEdits') or []) + music_edits(proj) + radar_edits(proj) + levelrules.rule_edits(proj)      # + the Rules tab (2026-11-16)
    if not edits:
        return {}
    by = {}
    for e in edits:
        by.setdefault(e['asset'], []).append(e)
    from . import gamedata, modenemies
    mods = modenemies.used_mods(proj)                 # tables a used mod replaces (its new enemy rows): edit the MOD's copy, not the game's
    for rel, lst in by.items():
        full = 'Carrot4/Content/' + rel
        out = stage / (full + ('.umap' if (config.LEGACY / (full + '.umap')).exists() else '.uasset'))
        mb = modenemies.base_file(rel, mods) if mods else None
        src = out if out.exists() else mb if mb else config.LEGACY / (full + ('.umap' if out.suffix == '.umap' else '.uasset'))
        if mb and not out.exists():
            log('  %s: starting from the copy in mod %s' % (rel.split('/')[-1], ', '.join(mods)))
        pkg = Package.load(src).parse_exports()
        done = 0
        # new rows first (Rules tab, 2026-11-16: a level turned into a challenge gets its own menu card / medal / list / goal row), copied from a game row
        for ed in [x for x in lst if x.get('addRow')]:
            body = PATCH.pick_export(pkg, ed.get('export'))
            if any(str(n) == ed['addRow'] for n, _ in body.rows):
                continue
            src_props = next((rp for n, rp in body.rows if str(n) == ed['from']), None)
            if src_props is None:
                log('  row %s not added: no row %s to copy in %s' % (ed['addRow'], ed['from'], rel)); continue
            from .placements import clone as _clone
            body.rows.append((ed['addRow'], _clone(src_props)))
            done += 1
            log('  %s: new row %s (copy of %s)' % (rel.split('/')[-1], ed['addRow'], ed['from']))
        for ed in [x for x in lst if x.get('delRow')]:              # 2026-12-05 a battle spawn row whose spawn points were all removed
            body = PATCH.pick_export(pkg, ed.get('export'))
            n0 = len(body.rows)
            body.rows[:] = [(n, rp) for n, rp in body.rows if str(n) != ed['delRow']]
            if len(body.rows) < n0:
                done += 1
                log('  %s: row %s removed' % (rel.split('/')[-1], ed['delRow']))
        for ed in [x for x in lst if x.get('soft')]:                # a level path (SoftObjectPath) in a row
            body = PATCH.pick_export(pkg, ed.get('export'))
            props = next((rp for n, rp in body.rows if str(n) == ed['row']), None)
            p_ = next((q for q in props or [] if str(q.name) == ed['prop']), None)
            if p_ is None:
                log('  path not set: %s.%s' % (ed.get('row'), ed['prop'])); continue
            from p4kit import properties as _PR
            p_.value = _PR.SoftPath(ed['soft'], '')
            done += 1
        refs = [x for x in lst if x.get('ref')]
        cls_eds = [x for x in lst if x.get('classes')]
        gone = {x['delRow'] for x in lst if x.get('delRow')}
        lst = [x for x in lst if not x.get('ref') and not x.get('classes') and not x.get('addRow') and not x.get('soft') and not x.get('delRow') and x.get('row') not in gone]
        for ed in cls_eds:                            # a row's list of classes (Rules tab: which creature a battle spawn rule makes, 2026-11-16)
            try:
                set_classes(pkg, ed['row'], ed['prop'], ed['classes'])
                done += 1
            except Exception as ex:
                log('  class edit skipped (%s %s): %s' % (rel.split('/')[-1], ed.get('row'), ex))
        for ed in lst:
            bad = gamedata.validate(ed)
            if bad:
                log('  edit skipped (%s): %s' % (ed['prop'], bad)); continue
            try:
                if ed.get('row'):
                    body = PATCH.pick_export(pkg, ed.get('export'))
                    props = next((rp for n, rp in body.rows if str(n) == ed['row']), None)
                    if props is None:
                        log('  data edit skipped: no row %s in %s' % (ed['row'], rel)); continue
                else:
                    props = PATCH.pick_export(pkg, ed.get('export')).props
                PATCH.set_path(props, ed['prop'], {k: ed[k] for k in ('value', 'type', 'enum', 'parents') if k in ed})
                done += 1
            except (KeyError, ValueError) as ex:
                log('  data edit skipped (%s.%s): %s' % (rel.split('/')[-1], ed['prop'], ex))
        if done:
            out.parent.mkdir(parents=True, exist_ok=True)
            pkg.save(out)
        if refs:                                     # object references (point a property at another asset, e.g. at one of your clones)
            from . import treasures as TR
            ops = [{'op': 'set_import_ref', 'export': r['exportPath'], 'prop': r['prop'], 'package': r['ref']['package'], 'object': r['ref']['object'],
                    'class_package': r['ref']['class_package'], 'class': r['ref']['class']} for r in refs]
            tmp = out.with_name(out.stem + '.refs' + out.suffix)
            out.parent.mkdir(parents=True, exist_ok=True)
            TR.uasset_edit(out if out.exists() else src, tmp, ops, stage / '_refwork')
            tmp.replace(out)
            if tmp.with_suffix('.uexp').exists():
                tmp.with_suffix('.uexp').replace(out.with_suffix('.uexp'))
            done += len(refs)
        log('  %s: %d edits' % (rel.split('/')[-1], done))
    return {'tables': len(by), 'edits': len(edits)}


CAVE_SOUND, AREA_SOUND = 'Carrot4/Core/Audio/DT_CaveSoundInfo', 'Carrot4/Core/Audio/DT_AreaSoundInfo'


def music_names():
    """Music names the game's caves and areas use (MusicName of DT_CaveSoundInfo / DT_AreaSoundInfo)."""
    names = {r.get('MusicName') for r in _rows(CAVE_SOUND).values() if isinstance(r, dict)}
    for r in _rows(AREA_SOUND).values():
        for k in ('Day', 'Night', 'HeroStory'):
            if isinstance(r.get(k), dict):
                names.add(r[k].get('MusicName'))
    return sorted(n for n in names if n and n != 'None')


RADAR = 'Carrot4/Core/UI/DT_UIRadarTextureParameter'


def radar_edits(proj):
    """S86: an own map's map screen and cursor area from its real size (the replaced floor's row kept the original cave's: Cave015 lets the cursor
    move only 52 x 40 m - a bigger own map had places the cursor could not reach). The map's own edits of the same row / field win."""
    slot = proj.get('slot') or {}
    if not slot.get('map') or slot.get('edit') or slot.get('append') or slot.get('dataOnly') or not proj.get('terrain'):
        return []
    row = slot['map'].split('/')[-1]
    from . import newarea
    if newarea.is_new(proj):                             # a new overworld level: its own cloned radar row (2026-12-06), never the game area's
        row = newarea.new_id(proj)
    try:
        if row not in _rows(RADAR) and not newarea.is_new(proj):
            return []
    except Exception:
        return []
    T = proj['terrain']; w = (T['n'] - 1) * T['cell']; x0, y0 = T['origin']
    have = {(e.get('row'), e.get('prop')) for e in proj.get('dataEdits') or [] if (e.get('asset') or '').endswith('DT_UIRadarTextureParameter')}
    size = float((proj.get('radar') or {}).get('size') or w)
    vals = {'CaptureSize': size, 'CursorMoveLimit.Left': x0, 'CursorMoveLimit.Right': x0 + w, 'CursorMoveLimit.Top': y0 + w, 'CursorMoveLimit.Bottom': y0}
    return [{'asset': RADAR, 'row': row, 'prop': k, 'value': float(v)} for k, v in vals.items() if (row, k) not in have]


def music_edits(proj):
    """The project's 'Background music' setting as a data table edit of the replaced slot's sound row."""
    bgm = ((proj.get('lighting') or {}).get('bgm') or '').strip()
    slot = proj.get('slot') or {}
    if not bgm or not slot.get('map'):
        return []
    row = slot['map'].split('/')[-1]
    if proj.get('newEntry') and slot.get('kind') == 'cave':
        from . import newcave
        row = newcave.level_name(proj)                  # the new level's cloned sound row (always floor F00)
    if slot.get('kind') == 'cave':
        return [{'asset': CAVE_SOUND, 'row': row, 'prop': 'MusicName', 'value': bgm}] if (row in _rows(CAVE_SOUND) or proj.get('newEntry')) else []
    if slot.get('kind') == 'area' and proj.get('newEntry') and 'Main/Area/' in (slot.get('map') or ''):
        from . import newarea                            # a new overworld level: its own cloned sound row (2026-12-06)
        return [{'asset': AREA_SOUND, 'row': newarea.new_id(proj), 'prop': 'Day.MusicName', 'value': bgm}]
    if slot.get('kind') == 'area' and row in _rows(AREA_SOUND):
        return [{'asset': AREA_SOUND, 'row': row, 'prop': 'Day.MusicName', 'value': bgm}]
    return []


def set_classes(pkg, row, prop, classes):
    """point a data-table row's class list (TArray<TSubclassOf<...>>, e.g. FVsPopSettinsTable.GenerateClassArray) at blueprint classes: imports as the
    game's cooked tables hold them (package, BlueprintGeneratedClass, its Default__ object) and the Default__ object in the table export's
    create-before-serialize list (DT_Pop_GenseiAI01: list 3 = Default__GKochappy_C ...)"""
    from p4kit import patch as PATCH, properties as PR
    body = PATCH.pick_export(pkg, None)
    props = next((rp for n, rp in body.rows if str(n) == row), None)
    if props is None:
        raise KeyError('no row %s' % row)
    p = next((x for x in props if str(x.name) == prop), None)
    if p is None or p.type != 'ArrayProperty':
        raise KeyError('%s is not a list in this row' % prop)
    idx = next(i for i, e in enumerate(pkg.exports) if e['body'] is body) + 1
    deps = [list(d) for d in pkg.preload_deps(idx)]
    items = []
    for c in classes:
        path, obj = c.split('.') if '.' in c else (c, c.split('/')[-1] + '_C')
        pk = pkg.add_import('/Script/CoreUObject', 'Package', 0, path)
        ci = pkg.add_import('/Script/Engine', 'BlueprintGeneratedClass', pk, obj)
        di = pkg.add_import(path, obj, pk, 'Default__' + obj)
        if di not in deps[2]:
            deps[2].append(di)
        items.append(PR.ObjectRef(ci))
    p.value = PR.ArrayValue(items, p.value.inner)
    pkg.exports[idx - 1]['deps'] = deps
    pkg.exports[idx - 1]['deps_changed'] = True
