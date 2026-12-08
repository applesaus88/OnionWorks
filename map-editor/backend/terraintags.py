"""The game's terrain tags on our collision (user 2026-10-27: the cursor is still broken on own maps; fix found on a test arena,
'tagged-terrain-v7'). The cursor aims from a ground position cached on the controller, and the game only updates it on contact with collision
that reports a terrain tag (contact handler 0x1b87f80 skips a surface whose tag is the 0xfffe sentinel). A plain StaticMeshComponent has no
tag, so on our maps the aim origin stayed at the start point. Their working build: visible meshes without collision, collision in separately
named native StaticCollisionComponents (/Script/Carrot4) with a one-entry C4TerrainTagContainer.

Here, after the cook, every collision actor of the GameArea level gets one new StaticCollisionComponent 'TaggedCollision' (not a default
subobject, so its template is the class default object) attached to the actor's root: same mesh, the mesh's own collision settings
(bUseDefaultCollision, like StaticMeshActor) with the game's CP_Terrain body as fallback, hidden, one terrain tag. The actor's own
StaticMeshComponent loses its mesh, so only the tagged piece collides. Tags: Nintendo's most common Area001 values (ground 0x80400000,
wall 0xC0400008, ceiling 0x45C00020); bit 31 = terrain, bit 30 = wall. GAME-UNTESTED."""
import sys
from pathlib import Path
from . import config
from .placements import clone

if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit.uasset import Package      # noqa: E402
from p4kit import properties as P      # noqa: E402

TAGS = {'ground': 0x80400000, 'wall': 0xC0400008, 'ceiling': 0x45C00020, 'air': 0xC0400008}
# a game blueprint whose StaticCollisionComponent template carries a tag: source of the property layout and the CP_Terrain body
SRC_BP = 'Carrot4/Content/Carrot4/Terrain/Area/Area001/BlueprintActor/Objects/MDL_stg_Area001_MetalBarrel01_teufceuda.uasset'
SRC_COMP = 'COL_stg_Area001_MetalBarrel01_teufceuda_G_GEN_VARIABLE'
NEW_NAME = 'TaggedCollision'
_tpl = {}


def kind_of_mesh(path: str) -> str:
    """tag kind of a game collision mesh from its name (COL_..._G / _W / _C / _Air)"""
    n = path.split('/')[-1].split('.')[0]
    for suf, k in (('_W', 'wall'), ('_C', 'ceiling'), ('_Air', 'air'), ('_G', 'ground')):
        if n.endswith(suf) or (suf + '_') in n:
            return k
    return 'ground'


def _template():
    if not _tpl:
        pkg = Package.load(config.LEGACY / SRC_BP).parse_exports()
        e = next(x for x in pkg.exports if x['name'] == SRC_COMP)
        props = {p.name: clone(p) for p in e['body'].props}
        _tpl['tags'] = props['C4TerrainTagContainer']
        _tpl['body'] = props['BodyInstance']
    return _tpl


def _tag_prop(value):
    p = clone(_template()['tags'])
    arr = p.value.props[0].value                     # TerrainTags: [ {TerrainTag: u32} ]
    item = arr.items[0]
    item.props[0].value = int(value) & 0xFFFFFFFF
    arr.items = [item]
    return p


def tag_level(level_uasset: Path, kinds: dict, log=print):
    """kinds: {actor label: 'ground' | 'wall' | 'ceiling' | 'air'}. Edits the cooked level in place; returns the number of tagged pieces."""
    pkg = Package.load(level_uasset).parse_exports()
    if any(e['name'] == NEW_NAME for e in pkg.exports):
        log('  terrain tags: already in the level')
        return 0
    script = pkg.add_import('/Script/CoreUObject', 'Package', 0, '/Script/Carrot4')
    cls = pkg.add_import('/Script/CoreUObject', 'Class', script, 'StaticCollisionComponent')
    cdo = pkg.add_import('/Script/Carrot4', 'StaticCollisionComponent', script, 'Default__StaticCollisionComponent')
    n_exports = len(pkg.exports)
    comps = {}                                           # actor index -> its StaticMeshComponent index
    for i in range(n_exports):
        e = pkg.exports[i]
        if e['class'].endswith('.StaticMeshComponent') and e['outer'] > 0:
            comps.setdefault(e['outer'], i + 1)
    done = 0
    missing = []
    for ai in range(1, n_exports + 1):
        a = pkg.exports[ai - 1]
        kind = kinds.get(str(a['name']))
        if kind is None or not a['class'].endswith('.StaticMeshActor'):
            continue
        ci = comps.get(ai)
        old = pkg.exports[ci - 1]['body'] if ci else None
        if old is None or old.props is None:
            missing.append(str(a['name']))
            continue
        byname = {p.name: p for p in old.props}
        mesh = byname.get('StaticMesh')
        if mesh is None or not getattr(mesh.value, 'index', 0):
            missing.append(str(a['name']))
            continue
        props = [_tag_prop(TAGS.get(kind, TAGS['ground'])),
                 P.Prop('StaticMesh', 'ObjectProperty', P.ObjectRef(mesh.value.index)),
                 P.Prop('bUseDefaultCollision', 'BoolProperty', True),
                 clone(_template()['body'])]
        if 'Mobility' in byname:
            props.append(clone(byname['Mobility']))
        props += [P.Prop('AttachParent', 'ObjectProperty', P.ObjectRef(ci)),
                  P.Prop('CastShadow', 'BoolProperty', False),
                  P.Prop('bHiddenInGame', 'BoolProperty', True)]
        body = P.ExportBody()
        body.props = props
        body.guid_flag = old.guid_flag
        body.tail = old.tail
        # loads after: its mesh and the root it attaches to (create), class + template (serialize before create), the actor (create)
        pkg.add_export(ci, cls, cdo, ai, NEW_NAME, 0x8, body, [[], [mesh.value.index, ci], [cls, cdo], [ai]])
        old.props = [p for p in old.props if p.name != 'StaticMesh']        # the untagged component no longer collides
        done += 1
    if missing:
        log('  terrain tags: %d collision actors without a mesh component skipped (%s)' % (len(missing), ', '.join(missing[:4])))
    pkg.save(level_uasset)
    return done
