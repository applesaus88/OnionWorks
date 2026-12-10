"""The 3D view of maps imported from mods that bring their own level (user 2026-11-10, tsuchi / Kadan Fortress of Festivity: "It doesnt look right";
"it doesnt import the custom assets it has?"). The mod's files are in the project (imported/<time>/Carrot4/Content/Mods/...); the game's viewer
reads levels from the decoded game data and meshes from the unpacked game, so the mod's own level and models were never drawn.

  project_geometry(name)  the pieces of the mod's own sublevels (tsuchi levels), in the format of mapgeom.map_geometry; the level files are
                          decoded once into imported/<time>/json/ (backend.assetjson)
  find_root(pkg)          the imported folder that holds a /Game/Mods/... package (meshes / materials / textures of a mod), for the exporters"""
import json
from pathlib import Path
from . import config, mapgeom


def _imported_roots():
    roots = []
    for d in config.all_project_dirs():
        imp = d / 'imported'
        if imp.is_dir():
            roots += [r for r in sorted(imp.iterdir(), reverse=True) if (r / 'Carrot4/Content').is_dir()]
    return roots


def find_root(pkg):
    """folder (with Carrot4/Content/...) that holds the package /Game/<path>; None when no imported mod has it"""
    if not pkg.startswith('/Game/') or pkg.startswith('/Game/Carrot4/'):
        return None
    rel = 'Carrot4/Content/' + pkg[len('/Game/'):].split('.')[0]
    for r in _imported_roots():
        if (r / (rel + '.uasset')).exists() or (r / (rel + '.umap')).exists():
            return r
    return None


def _level_json(root: Path, level_pkg: str):
    """the decoded json of a level of the mod (made on first use)"""
    from . import assetjson as AJ
    rel = 'Carrot4/Content/' + level_pkg[len('/Game/'):] + '.umap'
    src = root / rel
    out = root / 'json' / (rel + '.json')
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        if out.exists():
            out.unlink()                                   # assetjson.convert skips files that already have a json
        AJ.SRC, AJ.OUT = root, root / 'json'
        err = AJ.convert(src)
        if err:
            raise RuntimeError('the mod\'s level %s could not be read: %s' % (src.name, err))
    return out


def project_geometry(name):
    """pieces of the mod's own levels of this project ([] for every other project)"""
    from . import project as PRJ
    try:
        proj = PRJ.load_json(name)
    except Exception:
        return []
    ts = proj.get('tsuchi') or {}
    if not ts.get('levels'):
        return []
    root = config.project_dir(name) / ts['files']
    res = []
    for lp in ts['levels']:
        level = lp.rstrip('/').split('/')[-1]
        try:
            for g in mapgeom.umap_geometry(_level_json(root, lp)):
                g['level'] = level
                g['mod'] = ts.get('mod')
                res.append(g)
        except Exception as ex:
            res.append({'error': '%s: %s' % (level, ex)})
    return res


# ---------------------------------------------------------------- materials / textures of imported mods (for modeltex: the parts' colours)
_names = {}


def _name_index(root: Path):
    """asset name (lower case) -> .uasset path of an imported mod folder (made once per folder)"""
    if root not in _names:
        idx = {}
        for f in (root / 'Carrot4/Content').rglob('*.uasset'):
            idx.setdefault(f.stem.lower(), f)
        _names[root] = idx
    return _names[root]


def material_json(name):
    """decoded json of a material of an imported mod (MI_ / M_ ...), made on first use; None when no imported mod has it"""
    from . import assetjson as AJ
    for r in _imported_roots():
        f = _name_index(r).get((name or '').lower())
        if f is None:
            continue
        out = r / 'json' / (f.relative_to(r).as_posix() + '.json')
        if not out.exists():
            AJ.SRC, AJ.OUT = r, r / 'json'
            if AJ.convert(f):
                return None
        return str(out)
    return None


def export_textures(pkgs, tex_path):
    """mod textures (/Game/Mods/...) -> PNG in the editor's texture cache (tex_path(name)); returns how many were made"""
    import os, shutil, subprocess, tempfile
    from . import gamemeshes as GM
    by_root = {}
    for p in pkgs:
        r = find_root(p)
        if r is not None:
            by_root.setdefault(r, []).append(p)
    n = 0
    for r, ps in by_root.items():
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / 'list.txt').write_text('\n'.join('%s/Carrot4/Content/%s' % (r.name, p[len('/Game/'):]) for p in ps))
            subprocess.run([str(config.DOTNET), str(GM.EXPORT), str(r), '@' + str(tmp / 'list.txt'), '.'], cwd=tmp,
                           env=dict(os.environ, DOTNET_ROLL_FORWARD='Major'), capture_output=True, text=True, timeout=900)
            for f, name in GM.exported(tmp, '.png'):           # Mac: one long name with backslashes; Windows: real folders (2026-12-09)
                n += GM.place(f, tex_path(name.split('/')[-1][:-4]), move=True)
        except (subprocess.TimeoutExpired, OSError):
            pass
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return n
