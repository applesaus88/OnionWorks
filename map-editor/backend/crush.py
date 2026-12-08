"""An enemy that falls from above crushes the Pikmin it lands on (user 2026-10-21: "a setting that the enemy can crush pikmin when it falls").
Nothing in the game's data makes a spawned enemy crush, but the game's icicle (GIcicle, Objects/Icicle) does exactly that: it waits above, falls when
a target comes into its territory and crushes everything within IcicleAIParameter.PressRadius where it lands. So next to the falling enemy the build
places an invisible copy of the icicle class (model + shadow hidden, normal gravity, the crush radius you chose), hanging at the same height, with the same
trigger range. They fall together; the icicle does the crushing (its ice-break effect and camera shake show at the landing spot). GAME-untested."""
from pathlib import Path
from . import config

ICICLE = '/Game/Carrot4/Placeables/Objects/Icicle/GIcicle.GIcicle_C'
RADIUS = {'S': 60.0, 'M': 120.0, 'L': 200.0}             # crush radius (cm) per size choice


def class_name(size):
    return 'GIcicleP4Crush' + size


def class_path(size):
    n = class_name(size)
    return '/Game/Carrot4/Placeables/Objects/Icicle/%s.%s_C' % (n, n)


def sizes_used(ents):
    return sorted({(e.get('props') or {}).get('ambush', {}).get('crush') for e in ents
                   if (e.get('props') or {}).get('ambush') and (e.get('props') or {}).get('ambush', {}).get('crush') in RADIUS})


def export(proj, stage: Path, work: Path, log):
    """write the invisible crushing icicle copies the project uses"""
    from . import treasures as TR
    out = []
    for size in sizes_used(proj.get('entities', [])):
        new = class_name(size); c = new + '_C'
        src = config.LEGACY / 'Carrot4/Content/Carrot4/Placeables/Objects/Icicle/GIcicle.uasset'
        dst = stage / 'Carrot4/Content/Carrot4/Placeables/Objects/Icicle' / (new + '.uasset')
        dst.parent.mkdir(parents=True, exist_ok=True)
        ops = [{'op': 'rename_class', 'from': 'GIcicle', 'to': new}]
        for comp in ('CarrotSkeletalMesh_GEN_VARIABLE', 'CircleShadowMesh_GEN_VARIABLE'):
            ops += [{'op': 'add_nested_prop', 'export': c + '.' + comp, 'path': [], 'name': 'bVisible', 'type': 'bool', 'value': False},
                    {'op': 'add_nested_prop', 'export': c + '.' + comp, 'path': [], 'name': 'bHiddenInGame', 'type': 'bool', 'value': True}]
        ai = c + '.IcicleAI_GEN_VARIABLE'
        ops += [{'op': 'add_nested_prop', 'export': ai, 'path': ['IcicleAIParameter'], 'name': 'PressRadius', 'type': 'float', 'value': RADIUS[size]},
                {'op': 'add_nested_prop', 'export': ai, 'path': ['IcicleAIParameter'], 'name': 'GravityRate', 'type': 'float', 'value': 1.0},
                {'op': 'add_nested_prop', 'export': ai, 'path': ['IcicleAIParameter'], 'name': 'bFallSearchInTerritory', 'type': 'bool', 'value': True}]
        TR.uasset_edit(src, dst, ops, work / ('crush_' + new))
        log('  crushing landing (%s, %.1f m): invisible icicle copy %s' % (size, RADIUS[size] / 100, new))
        out.append(new)
    return out


def icicle_entity(e, r, hgt, size):
    """the invisible icicle placed with a falling enemy: hangs at its fall height, falls when the Captain / Pikmin come within r"""
    from . import placements as PL
    s = PL.template_struct(ICICLE)
    PL._prop(s, 'SoftRefActorClass').value.asset = class_path(size)
    PL._patch_blob(s, 'AI', 'Static', 'Icicle', {'Territory centre X': 0.0, 'Territory centre Y': 0.0, 'Territory centre Z': -hgt,
                                                  'Territory half height': hgt + 150.0, 'Territory radius': r})
    pr = e.get('props') or {}
    x, y, z = e['pos']
    return {'id': e['id'] + '_crush', 'kind': 'game', 'cls': class_path(size), 'name': 'crush: ' + (e.get('name') or ''), 'category': 'Gimmick',
            'pos': [x, y, z + hgt], 'yaw': e.get('yaw', 0), 'scale': [1, 1, 1],
            'props': {'num': 1, 'radius': 300.0, '_template': s, 'activity': pr.get('activity'), 'rebirth': pr.get('rebirth'), 'birthCond': pr.get('birthCond', [])}}
