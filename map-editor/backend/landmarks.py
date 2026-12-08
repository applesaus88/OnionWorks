"""Landmarks (user 2026-10-26: "I want that big scenery things are made just like the grill in giants hearth ... giant structure made as focal
point of the map. Just like the sand castle in serene shores"): Nintendo's own multi-piece structures copied piece for piece out of the game's
maps - every scenery mesh with its own turn, tilt and size, at its exact place relative to the others - and saved as rigid set pieces
(share/pieces/<name>.json, kind 'set', rigid: the pieces keep their heights to each other). Gameplay objects (fires, gates, lights, materials)
are left out: only scenery meshes under /Game/Carrot4/Terrain/.

    python3 -m backend.landmarks            (re)make the landmark library (share/pieces)
"""
import json, math, re, time
from pathlib import Path
import numpy as np
from . import config, mapgeom as MG, gamemeshes as GM

OUT = config.EDITOR / 'share' / 'pieces'

# name: (map, anchor mesh regex (the structure's own pieces, their middle = the centre), radius cm around the centre,
#        include regex (pieces to take inside the radius), exclude regex, about)
LIBRARY = {
    'Sand castle': ('Main/Area/Area003', r'G_SandCastleM\d+(_Soft)?$', 2600, r'G_SandCastle', None,
                    "Serene Shores' sand castle: 44 sand castle pieces exactly as Nintendo placed them"),
    'Grill': ('Main/Area/Area004', r'Furnace01$', 1100,
              r'Furnace|IronPlate|Kettle|DutchOven|CampCooker|SteakCover|ChopSticks|HangingCloth|Charcoal|FireWood|BurnedStick|BrickRough|OldBricks|'
              r'ConcreteBrick|FoundationStone|LavaStonePlate|MetalRustyAxe|WoodPacker|AluminumFoil|Block\d|FireJar|FireScissors|BonFireCircle',
              None, "Giant's Hearth's grill: the furnace with its iron plate, kettle, Dutch oven, camp cooker, charcoal, firewood and bricks"),
    # L4 (user 2026-10-26: "the focal structure doesn't look interesting ... make it a real nintendo pikmin map"): Sun-Speckled Terrace's toppled
    # flower cart - the bed full of soil with its garden on top (pots, boots, tools), two wheels and the handle. The soil slope and small hills
    # under it are left out: the map's own terrain makes the ground it stands on and the soil you walk up (pieces are scenery, terrain is walkable)
    'Flower cart': ('Main/Area/Area001', r'FlowerCart(01|Wall0[234]|Wheel0[12]|Handle01)$', 2700,
                    r'FlowerCart|BootL|BootR|Canning|FlowerPot0|Gloves|Kijimusiro|Begonia|Rake|RibbonGrass|SeedBag|Shovel|WateringCan|WoodBox01|'
                    r'ArchFence|WoodToolBox|Block0|CanPlanter|PlantTag|SmallBricks|StoneFence|StonePlanter|ThinBricks|WheelParts|WoodFenceM04_Plate|'
                    r'WoodBoxPlanter|EnglishIvy|Pebbles',
                    r'G_Ground|Mask_Ground|SmallHill|LemonGrass|OutsideWall|MediumTree|WoodFenceM02|WoodPicket|FlowerPot05UpDown',
                    "Sun-Speckled Terrace's flower cart: the cart bed full of soil and its garden (pots, boots, tools), two wheels and the handle, as Nintendo placed them"),
}


def _decompose(M):
    """4x4 (translation in the last column, columns = turned and scaled X / Y / Z axes) -> loc, (pitch, yaw, roll) degrees, scale xyz
    (Unreal FRotator, the inverse of geometry.rot_matrix)"""
    A = M[:3, :3]
    sc = np.linalg.norm(A, axis=0)
    R = A / np.where(sc == 0, 1, sc)
    if np.linalg.det(R) < 0:                       # a mirrored piece: flip one axis into the scale
        sc[2] = -sc[2]; R[:, 2] = -R[:, 2]
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, R[2, 0]))))
    yaw = math.degrees(math.atan2(R[1, 0], R[0, 0]))
    roll = math.degrees(math.atan2(-R[2, 1], R[2, 2]))
    return M[:3, 3].copy(), (pitch, yaw, roll), sc


def _world_box(mesh_pkg, M):
    """the piece's mesh corners in the world (cm), from the model's own bounds"""
    import struct
    b = GM.mesh_binary(mesh_pkg)
    nv = struct.unpack('<I', b[:4])[0]
    v = np.frombuffer(b[8:8 + nv * 12], '<f4').reshape(-1, 3).astype(np.float64)
    lo, hi = v.min(0), v.max(0)
    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    return corners @ M[:3, :3].T + M[:3, 3]


def extract(name):
    """the landmark's pieces: [{'mesh', 'm', 'loc', 'rot', 'scale'}] and its box"""
    mp, anchor, radius, inc, exc, about = LIBRARY[name]
    g = [x for x in MG.map_geometry(mp) if x.get('kind') == 'visual' and '/Terrain/' in x.get('mesh', '')]
    def mid(x):
        M = np.array(x['m'], float).reshape(4, 4)
        return M, M[:3, 3]
    anchors = [x for x in g if re.search(anchor, x['mesh'].split('/')[-1])]
    if not anchors:
        raise ValueError('%s: no anchor piece in %s' % (name, mp))
    # the anchor pieces' world boxes give the centre (pivots of pieces built in place are far from their meshes)
    boxes = np.concatenate([_world_box(x['mesh'], np.array(x['m'], float).reshape(4, 4)) for x in anchors])
    centre = (boxes.min(0) + boxes.max(0)) / 2
    pieces = []
    for x in g:
        nm = x['mesh'].split('/')[-1]
        if not re.search(inc, nm) or (exc and re.search(exc, nm)):
            continue
        M = np.array(x['m'], float).reshape(4, 4)
        wb = _world_box(x['mesh'], M)
        c = (wb.min(0) + wb.max(0)) / 2
        if math.hypot(c[0] - centre[0], c[1] - centre[1]) > radius:
            continue
        loc, rot, sc = _decompose(M)
        pieces.append({'mesh': x['mesh'], 'm': M.tolist(), 'loc': loc, 'rot': rot, 'scale': sc, 'box': wb})
    allb = np.concatenate([p['box'] for p in pieces])
    lo, hi = allb.min(0), allb.max(0)
    return pieces, lo, hi, about, mp


def build(name):
    pieces, lo, hi, about, mp = extract(name)
    cx, cy, base = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]
    objs = []
    for p in pieces:
        pitch, yaw, roll = p['rot']
        e = {'kind': 'prop', 'cls': '', 'meshPkg': p['mesh'], 'name': GM.friendly(p['mesh'].split('/')[-1]), 'category': 'Prop',
             'yaw': round(yaw, 3), 'scale': [round(float(s), 4) for s in p['scale']], 'props': {}}
        if abs(pitch) > 0.01 or abs(roll) > 0.01:
            e['tilt'] = [round(pitch, 3), round(roll, 3)]
        objs.append({'e': e, 'dx': round(float(p['loc'][0] - cx), 2), 'dy': round(float(p['loc'][1] - cy), 2), 'dz': round(float(p['loc'][2] - base), 2)})
    size = [round(float(hi[0] - lo[0])), round(float(hi[1] - lo[1]))]
    d = {'kind': 'set', 'rigid': True, 'landmark': True, 'v': 1, 'objs': objs, 'radius': round(max(size) / 2 + 100),
         'size': size, 'height': round(float(hi[2] - lo[2])), 'about': about, 'source': mp, 'saved': time.strftime('%Y-%m-%d %H:%M')}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / (name + '.json')).write_text(json.dumps(d))
    return d


def check(name):
    """recompose every piece from the saved turn / tilt / scale and compare its matrix with the game map's (largest error in cm at the
    piece's own box corners) - proof that the copy is exact"""
    from .geometry import rot_matrix
    pieces, lo, hi, about, mp = extract(name)
    worst = 0.0
    for p in pieces:
        pitch, yaw, roll = p['rot']
        R = rot_matrix(pitch, yaw, roll).astype(np.float64) * np.array(p['scale'])
        M = np.array(p['m'])
        own = np.linalg.solve(M[:3, :3], (p['box'] - M[:3, 3]).T).T          # box corners in the piece's own frame
        a = own @ M[:3, :3].T + M[:3, 3]
        b = own @ R.T + p['loc']
        worst = max(worst, float(np.abs(a - b).max()))
    return len(pieces), worst


if __name__ == '__main__':
    for nm in LIBRARY:
        d = build(nm)
        n, err = check(nm)
        print('%s: %d pieces, %d x %d m, %d m high, recomposed within %.3f cm' % (nm, len(d['objs']), d['size'][0] / 100, d['size'][1] / 100, d['height'] / 100, err))
