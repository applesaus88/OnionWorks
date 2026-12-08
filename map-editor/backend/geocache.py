"""Reuse the last cooked ground / level when nothing it is made from changed (user 2026-10-29: "when only things like enemies got placed and not
ground or object changes ... it doesnt have to bake everything again. Also give the option to do a full bake").

Step 2 of a build (terrain geometry: meshes, collision, navigation bake, level, Unreal cook, radar) is most of a build's time. Its result is the set of
files it writes into the stage, plus the baked navigation it leaves next to the stage (nav/*.bin: step 2b writes it into the map's navmesh actors -
2026-10-29: the first reusing build missed it and shipped the game's own navigation). After a full step 2 those files are kept here with a fingerprint of everything step 2 reads:
  - the project's own files except project.json (terrain/, assets/ ...),
  - project.json without the placed game objects (enemies, treasures, gates ... - placements are step 1) and without notes / texts / test times,
    but WITH every scenery prop, own model and cave piece (kind prop / mesh / module) and anything using an own material,
  - the build options that shape the level (chunk, LODs, collision, light bake, mod name),
  - the code that makes it (backend/*.py, cook/ue_scripts/*.py), so a fix of the build code never reuses an old level.
The next build with the same fingerprint copies those files back instead of running step 2; opts.fullBuild always runs it."""
import hashlib, json, shutil
from pathlib import Path
from . import config

ROOT = Path(__file__).resolve().parent.parent
GEO_KINDS = ('prop', 'mesh', 'module')
NOT_GEO = ('entities', 'testedAt', 'notes', 'texts', 'menuName', 'aiBuilt', 'created', 'routes', 'dataEdits', 'build', 'navlinks', 'links', 'levelEdits')
NOT_OPTS = ('install', 'release', 'resetGen', 'version', 'collectTexts', 'pakIndex', '_proj', 'fullBuild', 'keepWork')


def _dir():
    d = config.CACHE / 'geocache'
    d.mkdir(parents=True, exist_ok=True)
    return d


def _geo_entity(e):
    return e.get('kind') in GEO_KINDS or str((e.get('props') or {}).get('material') or '').startswith('custom:')


def key(project, proj, opts):
    h = hashlib.sha1()
    part = {k: v for k, v in proj.items() if k not in NOT_GEO}
    part['entities'] = [e for e in proj.get('entities', []) if _geo_entity(e)]
    part['opts'] = {k: v for k, v in (opts or {}).items() if k not in NOT_OPTS}
    h.update(json.dumps(part, sort_keys=True, default=str).encode())
    pdir = config.project_dir(project)
    for f in sorted(pdir.rglob('*')):
        rel = f.relative_to(pdir).as_posix()
        if not f.is_file() or rel == 'project.json' or rel.startswith(('snapshots/', 'history/', '.')) or f.name == '.DS_Store':
            continue
        h.update(rel.encode()); h.update(f.read_bytes())
    for f in sorted(list((ROOT / 'backend').glob('*.py')) + list((ROOT / 'cook/ue_scripts').glob('*.py'))):
        h.update(f.name.encode()); h.update(f.read_bytes())
    return h.hexdigest()


def snapshot(stage):
    """{relative path: (size, mtime)} of the stage before step 2"""
    return {p.relative_to(stage).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in stage.rglob('*') if p.is_file()} if stage.exists() else {}


def store(mod, k, stage, before, result, log):
    """keep the files step 2 wrote (new or changed since the snapshot) with the fingerprint"""
    d = _dir() / mod
    tmp = _dir() / (mod + '.new')
    shutil.rmtree(tmp, ignore_errors=True)
    n = 0
    for p in stage.rglob('*'):
        if not p.is_file():
            continue
        rel = p.relative_to(stage).as_posix(); st = p.stat()
        if before.get(rel) == (st.st_size, st.st_mtime_ns):
            continue
        dst = tmp / 'files' / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst); n += 1
    nav, nn = stage.parent / 'nav', 0
    if nav.exists():
        shutil.copytree(nav, tmp / 'nav')
        nn = sum(1 for q in (tmp / 'nav').rglob('*') if q.is_file())
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / 'key.json').write_text(json.dumps({'key': k, 'files': n, 'navFiles': nn, 'result': result}, default=str))
    shutil.rmtree(d, ignore_errors=True)
    tmp.rename(d)
    log('  kept the cooked ground / level (%d files) for the next build: it is reused until the ground, scenery, light or build options change' % n)


def restore(mod, k, stage, log):
    """the kept step 2 files copied into the stage when the fingerprint is the same: its result, else None"""
    d = _dir() / mod
    try:
        info = json.loads((d / 'key.json').read_text())
    except Exception:
        return None
    if info.get('key') != k or not (d / 'files').exists() or 'navFiles' not in info:      # kept before the navigation was kept too: bake again
        return None
    n = 0
    for p in (d / 'files').rglob('*'):
        if p.is_file():
            dst = stage / p.relative_to(d / 'files')
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst); n += 1
    nav, nn = stage.parent / 'nav', 0
    if (d / 'nav').exists():
        shutil.rmtree(nav, ignore_errors=True)
        shutil.copytree(d / 'nav', nav)
        nn = sum(1 for q in nav.rglob('*') if q.is_file())
    if n != info.get('files') or nn != info.get('navFiles'):
        log('  the kept ground / level is incomplete (%d of %s files, %d of %s navigation files): baking it again' % (n, info.get('files'), nn, info.get('navFiles')))
        return None
    log('  ground, scenery, light and build options unchanged since the last build: reused its cooked ground / level (%d files, no Unreal run), with its baked navigation (%d files).'
        ' Tick "Full build" to bake everything again.' % (n, nn))
    return info.get('result') or {}
