"""Clone any game asset as a NEW asset (DESIGN_V2: the way to get new materials / effects / widgets / cutscenes without authoring them from scratch):
the copy lives under /Game/Carrot4/Custom/P4/<name>, every internal name is renamed (whole names only, so related assets are not touched), then you edit its
values in the any-asset inspector and point existing things at it (object-reference edits)."""
import re
from pathlib import Path
from . import config, treasures as TR

NEW_DIR = 'Carrot4/Custom/P4'


def new_object_name(name):
    n = re.sub(r'[^A-Za-z0-9_]', '', name.strip().replace(' ', '_'))
    if not n or not n[0].isalpha():
        raise ValueError('use letters, digits and underscores (start with a letter)')
    return n


def source_file(asset):
    for ext in ('.uasset', '.umap'):
        f = config.LEGACY / 'Carrot4/Content' / (asset + ext)
        if f.exists():
            return f
    raise FileNotFoundError(asset)


def main_class(asset):
    """'/Script/Engine', 'MaterialInstanceConstant' of the asset's main export (for object references that should point at the clone)"""
    from . import assetinspect as AI
    d = AI._load(asset)
    obj = asset.rsplit('/', 1)[1]
    e = next((x for x in d['exports'] if x['name'] == obj), d['exports'][0])
    pkg, cls = e['class'].rsplit('.', 1)
    return pkg, cls


def target_path(c):
    return '/Game/%s/%s' % (NEW_DIR, c['name'])


def export(proj, stage: Path, work: Path, log):
    clones = proj.get('assetClones') or []
    n = 0
    for c in clones:
        src = source_file(c['src'])
        obj = c['src'].rsplit('/', 1)[1]
        new_obj = new_object_name(c['name'])
        old_pkg = '/Game/' + c['src']                                    # Carrot4/Terrain/... -> /Game/Carrot4/Terrain/...
        new_pkg = '/Game/%s/%s' % (NEW_DIR, new_obj)
        dst = stage / 'Carrot4/Content' / NEW_DIR / (new_obj + src.suffix)
        dst.parent.mkdir(parents=True, exist_ok=True)
        TR.uasset_edit(src, dst, [{'op': 'rename_token', 'from': old_pkg, 'to': new_pkg}, {'op': 'rename_token', 'from': obj, 'to': new_obj}], work / ('cl_' + new_obj))
        uexp = src.with_suffix('.uexp')
        if uexp.exists():
            dst.with_suffix('.uexp').write_bytes(uexp.read_bytes())
        log('  cloned %s -> %s' % (c['src'], new_pkg))
        n += 1
    return {'clones': n}
