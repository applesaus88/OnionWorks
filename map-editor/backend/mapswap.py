"""An edit of a game map in ANOTHER game map's place (user 2026-12-08: "how can I change that serene-shores-day goes over sun-speckled terrace?"
-> "Build the swap option"). The edit is built as usual (into its own map's files in the stage), then those files move, renamed, into the other
map's folder - the same renamed copy as a new level of its own (newarea.relocate / newcave.relocate), only the number is a game map's:
  - overworld: Area003 -> Area001 = the whole area folder (day and night live in it), same length, shared models / plants / lighting stay.
    The other area's scene (SD_Area001: its cutscene list, its place in the story) stays the game's.
  - cave floor: Cave014_F00 -> Cave000_F00 = the floor's folder; the cave's own rows (name, treasure list) stay the other cave's.
  - rows of the other map are REPLACED by the edited map's (camera / drone base, radar map, music, base camp names, area info ...), so it looks,
    sounds and shows on the radar like the map you edited.
  - the edited map itself stays the game's (its stage files are moved away).
GAME-untested (2026-12-08). Known risk: Area001 is where the story starts (crash landing, first Pikmin, Oatchi) - in a NEW game that part
most likely breaks; later saves / the test save should be fine."""
import re
from pathlib import Path
from . import config, newarea, newcave
from .placements import clone
from .newcave import Package, PATCH, C4

AREA = re.compile(r'^Main/Area/(Area\d{3})$')
FLOOR = re.compile(r'^Madori/Cave/(Cave\d{3})/(Cave\d{3})_(F\d{2})$')
STORY_START = 'Main/Area/Area001'


def into(proj):
    return (proj.get('build') or {}).get('intoMap') or None


def check(base, target):
    """'' when an edit of base can take target's place, else why not"""
    if not base or not target:
        return 'no game map'
    if base == target:
        return 'that is its own map'
    if AREA.match(base) and AREA.match(target):
        return '' if target != 'Main/Area/Area500' and base != 'Main/Area/Area500' else 'the Rescue Command Post cannot be swapped'
    if FLOOR.match(base) and FLOOR.match(target):
        return ''
    return 'only an overworld area into another area, or a cave floor into another cave floor'


def _replace_rows(tables, pairs, stage: Path, log):
    """tables: [(rel, mode, sceneprop)]; pairs(mode) -> [(src key, dst key, scene value)]: dst's row becomes a copy of src's (added when missing)"""
    done = 0
    for rel, mode, sceneprop in tables:
        keys = pairs(mode)
        if not keys:
            continue
        full = C4 + rel
        out = stage / (full + '.uasset')
        srcp = out if out.exists() else config.LEGACY / (full + '.uasset')
        if not srcp.exists():
            continue
        pkg = Package.load(srcp).parse_exports()
        body = next(e['body'] for e in pkg.exports if e['body'].raw is None and getattr(e['body'], 'rows', None) is not None)
        rows = {str(n): (i, n, rp) for i, (n, rp) in enumerate(body.rows)}
        changed = 0
        for sk, dk, scene in keys:
            if callable(sk):                                    # prefix tables: every src row with this prefix
                matches = [(k, sk(k)) for k in list(rows) if sk(k)]
            else:
                matches = [(sk, dk)] if sk in rows else []
            for k, nk in matches:
                props = clone(rows[k][2])
                if sceneprop and scene:
                    try:
                        PATCH.set_path(props, sceneprop, {'value': scene})
                    except Exception:
                        pass
                if nk in rows:
                    i, n, _ = rows[nk]
                    body.rows[i] = (n, props)
                else:
                    body.rows.append((nk, props))
                changed += 1
        if changed:
            out.parent.mkdir(parents=True, exist_ok=True)
            pkg.save(out)
            done += changed
            log('  %s: %d row(s) now the edited map\'s' % (rel.split('/')[-1], changed))
    return done


def build_step(slot, proj, stage: Path, log) -> dict:
    target = into(proj)
    why = check(slot, target)
    if why:
        raise RuntimeError('this map cannot take the place of %s: %s' % (target, why))
    m = AREA.match(slot)
    if m:
        src, dst = m.group(1), AREA.match(target).group(1)
        log('[2d] in the place of %s: %s with your changes, renamed to %s (the game\'s %s stays as it is)' % (dst, src, dst, src))
        r = newarea.relocate(slot, proj, stage, log, dst=dst)

        def pairs(mode):
            if mode == 'exact':
                return [(src, dst, dst)]
            if mode == 'p':
                return [(src + '_P', dst + '_P', dst)]
            if mode == 'prefix':
                return [(lambda k: (dst + k[len(src):]) if k.startswith(src + '_') else None, None, dst)]
            return []
        r['rows'] = _replace_rows(newarea.TABLES, pairs, stage, log)
        r['leftover'] = _leftover(config.LEGACY / (newarea.AREAS + src), config.LEGACY / (newarea.AREAS + dst), src, dst, log)
        if target == STORY_START:
            log('  NOTE: %s is where the story starts: in a NEW game the start (crash landing, first Pikmin, Oatchi) most likely breaks' % dst)
        return r
    s_cave, _, s_floor = FLOOR.match(slot).groups()
    d_cave, _, d_floor = FLOOR.match(target).groups()
    sfl, dfl = '%s_%s' % (s_cave, s_floor), '%s_%s' % (d_cave, d_floor)
    log('[2d] in the place of %s: %s with your changes, renamed to %s (the game\'s %s stays as it is)' % (dfl, sfl, dfl, sfl))
    r = newcave.relocate(slot, proj, stage, log, d_floor, dst=d_cave)
    r['rows'] = _replace_rows(newcave.TABLES, lambda mode: [(sfl, dfl, dfl)] if mode == 'floor' else [], stage, log)
    base = config.LEGACY / (C4 + 'Maps/Madori/Cave')
    r['leftover'] = _leftover(base / s_cave / sfl, base / d_cave / dfl, sfl, dfl, log)
    return r


def _leftover(src_dir: Path, dst_dir: Path, src, dst, log):
    """files only the other map has (no counterpart in the edited map): they stay the game's - named in the log so a game test can look for them
    (2026-12-08 Area003 -> Area001: AP_Area001_P_Demo story cutscene objects, AP_Area001_P_Sound_Night, 3 Shipwreck Tale lighting files)"""
    stems = lambda d, a, b: {p.relative_to(d).as_posix().split('.')[0].replace(a, b) for p in d.rglob('*') if p.is_file()} if d.exists() else set()
    only = sorted(stems(dst_dir, dst, dst) - stems(src_dir, src, dst))
    if only:
        log('  NOTE: %d file(s) only %s has stay the game\'s and may show up on the new ground (or do nothing): %s'
            % (len(only), dst, ', '.join(x.split('/')[-1] for x in only)))
    return only
