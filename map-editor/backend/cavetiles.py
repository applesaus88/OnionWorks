"""Cave tiles (user 2026-11-16: "make those cave tiles so we can easily build new caves with those tiles. Also make it so they always connect when
placed on a grid"): the game's own cave kit (CMA_T<nn>_<kind>_<size> blueprint actors in Terrain/Cave/Type/<theme>/BlueprintActor) as a palette.

Measured over the game's 114 cave floors (Maps/Madori/Cave/*/*/Sublevels/*_GameArea, 2026-11-16):
  - grid 275 cm; a tile's origin is a corner of its footprint (local x in [0, W*275], y in [-H*275, 0]) and sits on a multiple of 137.5 cm
    (2088 of 2160 tiles), with the cells' corners on odd multiples of 137.5 (cell middles on multiples of 275); floors on 25 cm steps; turns of 90
  - doors = BP_CaveConnectActor child actors at the middle of a boundary cell edge, yaw = outward; 1189 of 1202 joined doors face exactly
  - open doors are closed with a dead end (CP), a wall plug or an edge piece
  - decoration (12347 DC pieces): mostly scale 1; moss free turn on half and down to 0.4 x (10 %), plants free turn (88 %) 0.75 - 1, stones
    0.75 - 1, edges on the 90 grid (97 %)
Tiles become editor entities of kind 'module' (geometry.build places their meshes and the game's COL collision by reference)."""
import json, math, re
from pathlib import Path
from functools import lru_cache
from . import mapgeom as MG, blockgen as BG

CELL = 275.0
THEMES = [('Soil', 'Soil and roots'), ('Concrete', 'Concrete and sand'), ('Brick', 'Brick and moss'), ('Metal', 'Metal'), ('Aquarium', 'Aquarium'),
          ('Garden', 'Garden (whole floors)'), ('Blocks', 'Blocks and toys'), ('Sand', 'Sand and toys'), ('Last', 'Last floor (Cavern for a King)')]
# (2026-11-17, user: "I have the idea that we miss a lot of cave pieces from other themes") Garden, Blocks and the Last floor are not built from
# tiles: their floors are pieces made for one cave floor (Garden: Pt01..Pt06 + Soft + Col + Black at one origin; Blocks: one RM_CaveNNN_FNN on
# which 2903 block / toy pieces stand, 70 % on the 137.5 cm grid, 94 % on 25 cm heights, 93 % turned in quarters); Sand caves have no floor
# pieces at all (only decoration). Per-floor helpers (BlackFill = the black void, Drone = drone collision) are left out.
HELPER = re.compile(r'_(BlackFill|Drone)\d+$')
TILE_KINDS = {'RM': 'Rooms', 'WY': 'Corridors', 'CP': 'Dead ends', 'SL': 'Slopes', 'ST': 'Stairs', 'CF': 'Floor pieces', 'WL': 'Walls', 'RX': 'Room extras'}
# mushrooms 433 pieces: free turn (90 %), 0.84 - 1.15; plants: free turn; big pieces (walls, pillars, gates ...) 81 % on the 90 grid, scale 1
# decoration groups and how the brush lays them (from the game's own placements, see above)
GRID = {'turn': 'grid', 'xy': [1.0, 1.0], 'z': [1.0, 1.0]}
DECOR = [('Building blocks', r'Arche|Cone|Cube|Triangle|Vshape|Rod\d|Cylinder', GRID),
         ('Floors', r'CarpetTile|FloorTile|BaseGround|PicnicSheet|DeskCloth|Cloth', GRID),
         ('Toys and things', r'BigToy|Chair|Desk|Dish|KidsBall|Mallet|PaperBox|Xylophone|ColorCray|Bucket|Colander|Scoop|Toy|Boot|Shoes|Sneaker|HighHeel|Fork|Spoon|Frisbee|Lunchbox|Plate|IceCup|Tray|Shovel|Cooker|Bowl|Scissors|PaperPack|Sponge|Float|PlasticCap|Pole|Arrow|Cushion', GRID),
         ('Mushrooms', r'take|hokori|Sakazikimodoki', {'turn': 'free', 'xy': [0.84, 1.15], 'z': [0.84, 1.15]}),
         ('Plants', r'Yukimochisou|LilyTurf|Clover|Hakonechloa|Sugina|Umebachisou|Katabami|Kogomi|Gennoshoko|Fuurosou|Ooinu|Grass|Leaf|Leaves|Plant|Fern|Ludwigia|Echinodorus|Koamamo', {'turn': 'free', 'xy': [0.88, 1.0], 'z': [0.75, 1.0]}),
         ('Big pieces', r'Wall|Pillar|Gate|Pipe|Stand|Slope|Block|Can|Pot|Snowdrift|Tunnel|Partition|Fence|Bridge|Treestump|Woodsteps|Rock|Branch|Tucker', {'turn': 'grid', 'xy': [1.0, 1.0], 'z': [1.0, 1.0]}),
         ('Moss', r'Moss|goke', {'turn': 'free', 'xy': [0.4, 1.0], 'z': [1.0, 1.0]}),
         ('Edges', r'Edge', {'turn': 'grid', 'xy': [1.0, 1.0], 'z': [1.0, 1.0]}),
         ('Dirt', r'Dirt|Soil|Debris|Rubble|Sand|Wood ?Chip', {'turn': 'free', 'xy': [1.0, 1.0], 'z': [1.0, 1.0]}),
         ('Stones', r'Pebble|Stone|TilePiece|Brick|Gravel', {'turn': 'free', 'xy': [0.75, 1.0], 'z': [0.75, 1.0]})]
BRUSH_GROUPS = ['Moss', 'Dirt', 'Stones', 'Plants', 'Mushrooms', 'Pebbles']      # what the decoration brush scatters (edges and big pieces are placed one by one)
PEBBLES = {'turn': 'free', 'xy': [1.0, 1.0], 'z': [1.0, 1.0]}     # the foliage pebbles: random yaw, scale 1 (Cave021_F00 foliage, all 20 kinds)


def _dirs(conns):
    return sorted({int(round(c[3])) % 360 for c in conns})


def _shape(kind, conns):
    d = _dirs(conns)
    if kind == 'WY':
        if len(d) == 4: return 'crossing'
        if len(d) == 3: return 'T'
        if len(d) == 2: return 'straight' if (d[1] - d[0]) == 180 else 'corner'
    return ''


def _rock_pokes(parts, W, H, zmin=30.0, zmax=600.0):
    """{(i, j): depth cm}: cells outside the footprint (i right, j down) its visual rock reaches into, measured from the cell's edge nearest the tile
    (a diagonal cell: the smaller of the two); from the mesh vertices (the editor's cached GLBs), vertices zmin..zmax over the tile's floor"""
    import numpy as np
    from . import gamemeshes as GM, meshio
    pts = []
    for p in parts:
        if p['kind'] != 'visual' or p['mesh'].endswith('_Soft'):
            continue
        f = GM.glb_path(p['mesh'])
        if not f.exists():
            GM.export_glbs([p['mesh']])
        if not f.exists():
            continue
        v = np.asarray(meshio.read_mesh(open(f, 'rb').read(), 'x.glb', 'y').verts, dtype=np.float64)
        M = np.array(p['m']).reshape(4, 4)
        pts.append((M @ np.c_[v, np.ones(len(v))].T).T[:, :3])
    out = {}
    if not pts:
        return out
    P = np.vstack(pts); P = P[(P[:, 2] >= zmin) & (P[:, 2] <= zmax)]
    x, y = P[:, 0], -P[:, 1]
    i = np.floor(x / CELL).astype(int); j = np.floor(y / CELL).astype(int)
    m = ~((i >= 0) & (i < W) & (j >= 0) & (j < H))
    for xx, yy, ii, jj in zip(x[m], y[m], i[m], j[m]):
        dx = ((ii + 1) * CELL - xx) if ii < 0 else (xx - ii * CELL) if ii >= W else None
        dy = ((jj + 1) * CELL - yy) if jj < 0 else (yy - jj * CELL) if jj >= H else None
        d = min(v for v in (dx, dy) if v is not None)
        out[(int(ii), int(jj))] = max(out.get((int(ii), int(jj)), 0.0), float(d))
    return out


def _label(kind, W, H, conns, name):
    num = re.search(r'_(\d{3})$', name)
    n = ' ' + num.group(1).lstrip('0') if num else ''
    doors = len(conns)
    if kind == 'RM': return 'Room %dx%d%s (%d door%s)' % (W, H, n, doors, '' if doors == 1 else 's')
    if kind == 'WY': return 'Corridor %s%s' % (_shape(kind, conns) or '%dx%d' % (W, H), n)
    if kind == 'CP': return ('Dead end' if doors else 'Closed cell') + n
    if kind == 'SL': return 'Slope%s (up %d cm)' % (n, round(max([c[2] for c in conns] or [0]) - min([c[2] for c in conns] or [0])))
    if kind == 'ST': return 'Stairs' + n
    if kind == 'CF': return 'Floor piece' + n
    if kind == 'WL': return 'Wall' + n
    if kind == 'RX':
        m = re.search(r'RM_(\d+x\d+)_(\d{3})_(.+)$', name)
        return 'For room %s %s: %s' % (m.group(1), m.group(2).lstrip('0'), re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', m.group(3))) if m else name
    return name


def _nice_dc(name):
    s = re.sub(r'^CMA_T\d+_DC_', '', name)
    s = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', s).replace('_', ' ')
    return s.strip()


@lru_cache(maxsize=1)
def _cave_names():
    """'Cave007_F00' -> 'Secluded Courtyard - floor 1'"""
    try:
        from .routes_v2 import _map_names
        return {k.split('/')[-1]: v for k, v in _map_names(None, {}, None).items()}
    except Exception:
        return {}


KIT_VERSION = 11
HALF = 137.5


@lru_cache(maxsize=16)
def _kit(theme):
    """the theme's kit, kept on disk (reading every blueprint takes ~2 s a theme)"""
    from . import config
    f = config.CACHE / ('cavetiles_%s.json' % theme)
    try:
        d = json.load(open(f))
        if d.get('v') == KIT_VERSION:
            return d['kit']
    except Exception:
        pass
    k = _kit_build(theme)
    config.CACHE.mkdir(parents=True, exist_ok=True)
    json.dump({'v': KIT_VERSION, 'kit': k}, open(f, 'w'))
    return k


def _kit_build(theme):
    tiles, decor, floors = [], [], {}
    for it in MG.list_modules('', theme, all=True):
        if HELPER.search(it['name']):
            continue
        m = re.search(r'_RM_(Cave\d{3}_F\d{2})', it['name']) or (theme == 'Last' and re.search(r'_RM_(BaseWall)', it['name']))
        if m or (theme == 'Last' and '_RM_' in it['name']):
            floors.setdefault('LastFloor' if theme == 'Last' else m.group(1), []).append(it)      # a whole floor (its parts share one origin)
            continue
        if re.search(r'_Cave\d{3}_', it['name']):
            continue
        k = it['kind']
        if k not in TILE_KINDS and k not in ('DC', 'BG'):
            continue
        try:
            info = MG.module_parts(it['pkg'])
        except Exception:
            continue
        if not any(p['kind'] == 'visual' for p in info['parts']):
            continue
        _snap_doors(info['connectors'])
        conns = [[round(c['loc'][0], 1), round(c['loc'][1], 1), round(c['loc'][2], 1), round(c['yaw'])] for c in info['connectors']]
        if k in ('DC', 'BG'):
            g = 'Backgrounds' if k == 'BG' or 'FarSet' in it['name'] else 'Team colours (battles)' if re.search(r'_Team[AB]$', it['name']) else next((g for g, rx, _ in DECOR if re.search(rx, it['name'])), 'Other')
            rule = next((r for gg, _, r in DECOR if gg == g), {'turn': 'grid', 'xy': [1.0, 1.0], 'z': [1.0, 1.0]})
            lo, hi = BG._piece_bbox([p for p in info['parts'] if p['kind'] == 'visual'])
            decor.append({'pkg': it['pkg'], 'name': it['name'], 'label': _nice_dc(it['name']), 'group': g, 'mode': 'module', 'rule': rule,
                          'parts': info['parts'], 'connectors': [], 'kind': 'BG' if g == 'Backgrounds' else 'DC', 'snap': theme in ('Blocks', 'Sand') or g in ('Big pieces', 'Building blocks', 'Floors', 'Team colours (battles)'),
                          'foot': [round(float(v), 1) for v in (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2])] if lo[0] <= hi[0] else None})
            continue
        if k == 'RM' and not conns and re.search(r'_\d{3}_[A-Za-z]', it['name']):
            k = 'RX'                                      # a room's add-on (its sand / sink / cover layer): same origin as its room, no doors
        lo, hi = BG._piece_bbox(info['parts'])
        if lo[0] > hi[0]:
            continue
        # the cells it covers: from its floor collision and its doors (the outer wall shells of some rooms reach 1.5 m past the grid:
        # RM_5x5_003 drew 6 x 6 and so never met its neighbours)
        glo, ghi = BG._piece_bbox([dict(p, kind='visual') for p in info['parts'] if p['kind'] == 'collision' and p['mesh'].endswith('_G')])
        if glo[0] <= ghi[0]:
            lo, hi = glo, ghi
        W = max(1, int(math.ceil(hi[0] / CELL - 0.25)), *[int(round(c[0] / CELL)) for c in conns])
        H = max(1, int(math.ceil(-lo[1] / CELL - 0.25)), *[int(round(-c[1] / CELL)) for c in conns])
        if W > 12 or H > 12:                              # one-off whole-floor pieces
            continue
        Wc, Hc = W * CELL, H * CELL
        side = lambda c: (0 if abs(c[0] - Wc) < 2 else 180 if abs(c[0]) < 2 else 90 if abs(c[1]) < 2 else 270 if abs(c[1] + Hc) < 2 else None)
        # a door not on its footprint's edge or not facing out (Metal CP_1x1_008: two doors 50 cm apart = a plug, Brick SL_1x1_005 ...):
        # placeable by hand, never picked by the brush / door closing
        odd = any(side(c) is None or side(c) != c[3] % 360 or not (-2 < c[0] < Wc + 2 and -Hc - 2 < c[1] < 2) for c in conns)
        # a door between two cells (Metal RM_2x2_005: one door in the middle of its 2-cell side) puts what joins it half a cell off the grid
        mid = lambda v: abs((v % CELL) - HALF) < 2
        odd = odd or any(not (mid(c[0]) if side(c) in (90, 270) else mid(-c[1])) for c in conns if side(c) is not None)
        # the cells its look reaches over past its own grid (rock walls of some rooms: Soil RM_5x4_002 3.6 m, Concrete RM_6x5_001 a whole cell):
        # the game never puts another tile there, except in front of its own doors (Concrete RM_3x2_005 has a corridor under its rock at a door)
        vlo, vhi = BG._piece_bbox([p for p in info['parts'] if p['kind'] == 'visual'])
        outs = set()
        for c in conns:
            v = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}.get(round(c[3]) % 360, (0, 0))
            outs.add((int(math.floor((c[0] + v[0] * HALF) / CELL)), int(math.floor(-(c[1] + v[1] * HALF) / CELL))))
        reach = []
        if vlo[0] <= vhi[0]:
            for i in range(int(math.floor(vlo[0] / CELL)) - 1, int(math.ceil(vhi[0] / CELL)) + 1):
                for j in range(int(math.floor(-vhi[1] / CELL)) - 1, int(math.ceil(-vlo[1] / CELL)) + 1):
                    if 0 <= i < W and 0 <= j < H or (i, j) in outs:
                        continue
                    cx, cy = (i + .5) * CELL, -(j + .5) * CELL
                    if vlo[0] + 40 < cx < vhi[0] - 40 and vlo[1] + 40 < cy < vhi[1] - 40:
                        reach.append([i, j])
        # (user 2026-11-17 screenshot: "some cave parts are slightly bigger than the layout ... make sure that they dont overlap"): also every cell its
        # rock (30 cm and more over its floor; not the flat moss layers) reaches 25 cm or more into - in Nintendo's own caves rock of a room,
        # corridor or dead end goes at most 10 - 20 cm into a cell where another tile has its floor (8 special pieces aside)
        if k in ('RM', 'WY', 'CP', 'SL'):
            try:
                for (i, j), dpt in _rock_pokes(info['parts'], W, H).items():
                    if dpt >= 25 and (i, j) not in outs and [i, j] not in reach:
                        reach.append([i, j])
            except Exception:
                pass
        # a dead end that is only a cover in front of the door (Aquarium CP_1x1_003/004/007/008/009: 2-50 cm deep, Soil 002, Metal 001): the game
        # closes a room's door with it; a corridor that ends needs a piece that fills its cell (user 2026-11-17: "these are not ending rooms?")
        plug = False
        if k == 'CP' and len(conns) == 1 and vlo[0] <= vhi[0]:
            c0 = conns[0]; d0 = round(c0[3]) % 360
            depth = {90: c0[1] - vlo[1], 270: vhi[1] - c0[1], 0: c0[0] - vlo[0], 180: vhi[0] - c0[0]}.get(d0, CELL)
            plug = bool(depth < 0.8 * CELL)
        tiles.append({'pkg': it['pkg'], 'name': it['name'], 'kind': k, 'group': TILE_KINDS[k], 'label': _label(k, W, H, conns, it['name']) + (' (door cover)' if plug else ''), 'odd': odd, 'reach': reach, 'plug': plug,
                      'shape': _shape(k, conns), 'W': W, 'H': H, 'conns': conns, 'parts': info['parts'], 'connectors': info['connectors'],
                      'top': round(float(hi[2]), 1)})
    # whole floors: every part of one cave floor as one piece (placed at the game's own origin, like the game)
    names = _cave_names()
    for key, its in sorted(floors.items()):
        parts, conns = [], []
        for it in sorted(its, key=lambda x: x['name']):
            try:
                info = MG.module_parts(it['pkg'])
            except Exception:
                continue
            parts += info['parts']; conns += info['connectors']
        seen = any(p['kind'] == 'visual' for p in parts)
        if not seen and theme != 'Blocks':
            continue                                      # collision only (Aquarium's _Col floors go with its tiles)
        lo, hi = BG._piece_bbox(parts if seen else [dict(p, kind='visual') for p in parts])
        label = ('Floor of ' if seen else 'Ground of ') + (names.get(key) or key) if key != 'LastFloor' else 'The last floor (Cavern for a King)'
        if not seen:
            label += ' (invisible: lay floor tiles on it)'   # Blocks floors: only the ground the Pikmin walk on; the game lays FloorTile / CarpetTile pieces on it
        decor.append({'pkg': its[0]['pkg'], 'name': 'Floor_' + key, 'label': label, 'group': 'Whole floors', 'mode': 'module', 'kind': 'RF', 'snap': True,
                      'rule': {'turn': 'grid', 'xy': [1.0, 1.0], 'z': [1.0, 1.0]}, 'parts': parts, 'connectors': conns,
                      'size': [round(float(hi[0] - lo[0]) / 100, 1), round(float(hi[1] - lo[1]) / 100, 1)], 'bbox': [round(float(v), 1) for v in (lo[0], hi[0], lo[1], hi[1])]})
    # the theme's foliage pebbles (static meshes painted as foliage in the game): props, never solid
    for f in sorted((MG.MODULE_ROOT / theme / 'Foliages/Meshes').glob('SM_*.uasset.json')):
        nm = f.name[:-len('.uasset.json')]
        pk = '/Game/Carrot4/Terrain/Cave/Type/%s/Foliages/Meshes/%s' % (theme, nm)
        b = BG._sm_bounds(pk)
        decor.append({'pkg': pk, 'name': nm, 'label': 'Pebbles ' + nm.split('_')[-1].replace('PT', ''), 'group': 'Pebbles', 'mode': 'prop', 'rule': PEBBLES,
                      'foot': [round(float(v), 1) for v in (b[0][0] - b[1][0], b[0][0] + b[1][0], b[0][1] - b[1][1], b[0][1] + b[1][1], b[0][2] - b[1][2], b[0][2] + b[1][2])] if b else None})
    order = list(TILE_KINDS)
    tiles.sort(key=lambda t: (order.index(t['kind']), t['W'] * t['H'], t['name']))
    return {'theme': theme, 'tiles': tiles, 'decor': decor}


def _snap_doors(connectors):
    """doors sit on cell-edge middles (137.5 cm grid) at 25 cm heights; a few game pieces are a little off (Metal corner slopes SL_1x1_004 /
    006: 130 cm) - the game meets them within 30 cm, the editor slid every next piece 7.5 cm further off the grid"""
    for c in connectors:
        L = c['loc']
        for i in (0, 1):
            g = round(L[i] / HALF) * HALF
            if abs(L[i] - g) <= 12:
                L[i] = g
        g = round(L[2] / 25) * 25
        if abs(L[2] - g) <= 6:
            L[2] = g


DECOR_USES_VERSION = 1


def decor_uses():
    """{piece name: times Nintendo placed it} over the 114 cave floors' levels (user 2026-12-05: the Decorations tab starts on the most used
    pieces; 633 of 871 pieces are used, 13,428 placements). Kept on disk (cache/cave_decoruses.json)."""
    from . import config
    import collections
    f = config.CACHE / 'cave_decoruses.json'
    try:
        d = json.load(open(f))
        if d.get('v') == DECOR_USES_VERSION:
            return d['uses']
    except Exception:
        pass
    names = set()
    for th, _ in THEMES:
        try:
            names |= {x['pkg'].split('/')[-1] for x in _kit(th).get('decor') or []}
        except Exception:
            continue
    c = collections.Counter()
    for fl in sorted((config.MAPS_ROOT / 'Madori/Cave').glob('*/*')):
        for uf in list(fl.glob('*.umap.json')) + list((fl / 'Sublevels').glob('*.umap.json')):
            try:
                dd = json.load(open(uf))
            except Exception:
                continue
            for e in dd.get('exports', []):
                if not (e.get('outer') or '').endswith('PersistentLevel'):
                    continue
                m = re.search(r'/BlueprintActor/(CMA_\w+)\.', e.get('class') or '')
                if m and m.group(1) in names:
                    c[m.group(1)] += 1
    out = dict(c)
    if out:
        config.CACHE.mkdir(exist_ok=True)
        json.dump({'v': DECOR_USES_VERSION, 'uses': out}, open(f, 'w'))
    return out


def kit(theme):
    if theme not in dict(THEMES):
        raise ValueError('unknown cave theme ' + theme)
    k = _kit(theme)
    try:
        uses = decor_uses()
        for d in k.get('decor') or []:
            d['uses'] = uses.get(d['pkg'].split('/')[-1], 0)
    except Exception:
        pass
    try:
        ex = room_extras()
        for t in k['tiles']:
            if t['kind'] == 'RM' and t['name'] in ex:
                t['extras'] = ex[t['name']]
    except Exception:
        pass
    return k


ROOM_EXTRAS_VERSION = 1


def room_extras():
    """Nintendo's own add-ons and water per room type (user 2026-11-17: "Room 4x4 5 is missing the underfloor ... also fill things with water so
    there are some water hazards in a cave. Only do it if it can and it makes sense"): {room name: {'n': times placed, 'sets': [{'addon': RX pkg
    | None, 'water': [{'cls', 'src': {map, file, index}, 'rel': [x, y, z] in the room's frame, 'yaw': turn against the room, 'scale'}]}]}} - every
    placement of the room in the game's caves that has an add-on (same origin) or a water / swamp box over it. Kept on disk."""
    from . import config, objlinks as OL, placements as PL
    import numpy as np
    f = config.CACHE / 'cave_roomextras.json'
    try:
        d = json.load(open(f))
        if d.get('v') == ROOM_EXTRAS_VERSION:
            return d['rooms']
    except Exception:
        pass
    names = {}
    for th, _ in THEMES:
        try:
            for t in _kit(th)['tiles']:
                names[t['pkg'].split('/')[-1].split('.')[0]] = t
        except Exception:
            continue
    out = {}
    for fl in sorted((config.MAPS_ROOT / 'Madori/Cave').glob('*/*')):
        map_id = 'Madori/Cave/%s/%s' % (fl.parent.name, fl.name)
        tiles = []
        for uf in list(fl.glob('*.umap.json')) + list((fl / 'Sublevels').glob('*.umap.json')):
            try:
                dd = json.load(open(uf))
            except Exception:
                continue
            byname, world = OL._world_mats(dd)
            for e in dd['exports']:
                if not (e.get('outer') or '').endswith('PersistentLevel'):
                    continue
                m = re.search(r'/BlueprintActor/(CMA_\w+)\.', e['class'])
                if not m or m.group(1) not in names:
                    continue
                rc = (e.get('properties') or {}).get('RootComponent', {}); rc = rc.get('object') if isinstance(rc, dict) else None
                comp = byname.get(rc) if rc else None
                if comp is not None:
                    tiles.append((m.group(1), world(comp)))
        water = []
        apd = config.LEGACY / 'Carrot4/Content/Carrot4/Maps' / map_id / 'ActorPlacementInfo'
        for af in sorted(apd.glob('AP_*.uasset')):
            try:
                items = PL._gen_list_prop(PL._load(af)).value.items
            except Exception:
                continue
            for ix, it in enumerate(items):
                try:
                    cls = str(PL._prop(it, 'SoftRefActorClass').value.asset)
                    if not re.search(r'/G(WaterBox|SwampBox)\w*\.', cls):
                        continue
                    T = PL._prop(it, 'Transform').value
                    tr = [float(v) for v in PL._prop(T, 'Translation').value.values]
                    q = [float(v) for v in PL._prop(T, 'Rotation').value.values]
                    sc = [float(v) for v in PL._prop(T, 'Scale3D').value.values]
                    yaw = math.degrees(math.atan2(2 * (q[3] * q[2] + q[0] * q[1]), 1 - 2 * (q[1] * q[1] + q[2] * q[2])))
                    water.append({'cls': cls, 'src': {'map': map_id, 'file': af.stem, 'index': ix}, 'pos': tr, 'yaw': yaw, 'scale': sc})
                except Exception:
                    continue
        for nm, M in tiles:
            t = names[nm]
            if t['kind'] != 'RM':
                continue
            r = out.setdefault(nm, {'n': 0, 'sets': []}); r['n'] += 1
            addon = next((names[n2]['pkg'] for n2, M2 in tiles if names[n2]['kind'] == 'RX' and np.linalg.norm(M2[:3, 3] - M[:3, 3]) < 5 and n2.startswith(nm + '_')), None)
            inv = np.linalg.inv(M); ryaw = math.degrees(math.atan2(M[1, 0], M[0, 0]))
            ws = []
            for w in water:
                q = inv @ np.array(w['pos'] + [1.0])
                if -10 < q[0] < t['W'] * CELL + 10 and -t['H'] * CELL - 10 < q[1] < 10 and abs(q[2]) < 400:
                    ws.append({'cls': w['cls'], 'src': w['src'], 'rel': [round(float(v), 1) for v in q[:3]], 'yaw': round(w['yaw'] - ryaw, 2), 'scale': [round(v, 4) for v in w['scale']]})
            if addon or ws:
                r['sets'].append({'addon': addon, 'water': ws})
    out = {k: v for k, v in out.items() if v['sets']}
    config.CACHE.mkdir(parents=True, exist_ok=True)
    json.dump({'v': ROOM_EXTRAS_VERSION, 'rooms': out}, open(f, 'w'))
    return out


@lru_cache(maxsize=1)
def themes():
    """the tile sets (cheap: counts from the file names, no blueprint is read)"""
    out = []
    for th, label in THEMES:
        L = MG.list_modules('', th, all=True)
        n = sum(1 for it in L if it['kind'] in TILE_KINDS and not re.search(r'_Cave\d{3}_', it['name']))
        fl = len({m.group(1) for it in L for m in [re.search(r'_RM_(Cave\d{3}_F\d{2})', it['name'])] if m})
        out.append({'id': th, 'name': label, 'tiles': n, 'floors': fl, 'decor': sum(1 for it in L if it['kind'] in ('DC', 'BG'))})
    return out


# ---------------------------------------------------------------- automatic decorations: where on a tile they may lie, how many
# decoration pieces per tile cell in the game's own caves (2026-11-17, 114 floors: DC actors by group / tile cells; pebbles = foliage instances)
DENSITY = {'Soil': {'Plants': 1.13, 'Moss': 0.74, 'Mushrooms': 0.28, 'Dirt': 0.12, 'Pebbles': 4.87},
           'Brick': {'Dirt': 1.76, 'Moss': 0.93, 'Stones': 0.11, 'Pebbles': 3.08},
           'Metal': {'Dirt': 0.04, 'Pebbles': 3.48},
           'Aquarium': {'Plants': 0.40, 'Stones': 0.21, 'Dirt': 0.04, 'Moss': 0.03},
           'Concrete': {'Dirt': 0.18, 'Stones': 0.09, 'Moss': 0.05, 'Pebbles': 2.32}}
SPOTS_FILE = None


def _spots_cache():
    global SPOTS_FILE
    from . import config
    SPOTS_FILE = config.CACHE / 'tile_spots.json'
    try:
        return json.load(open(SPOTS_FILE))
    except Exception:
        return {}


SPOTS_V = 2


def spots(pkg, res=10.0):
    """(2026-11-17 user: "make sure pieces can never clip through walls") where on a tile a decoration may stand and how big it may be:
    the tile's game collision rasterised at 10 cm - floor = up-facing COL_*_G, blocked = no floor, a wall (COL_*_W or a steep G face) above
    the floor, or a step of more than 25 cm to the next cell. Every second cell (20 cm grid, centres on 20k+5) that is free:
    [x, y, z, clearance cm to the nearest blocked cell] in the tile's own frame (cached on disk). A piece fits when its footprint circle
    (turned any way) is inside the clearance."""
    import numpy as np
    from scipy import ndimage
    from . import gamemeshes as GM, meshio
    cache = _spots_cache()
    if cache.get('_v') != SPOTS_V:
        cache = {'_v': SPOTS_V}
    if pkg in cache:
        return cache[pkg]
    info = MG.module_parts(pkg)
    cols = [p for p in info['parts'] if p['kind'] == 'collision' and re.search(r'_(G|W)$', p['mesh'])]
    glbs = GM.export_glbs([p['mesh'] for p in cols])
    up, wall = [], []
    for p in cols:
        f = glbs.get(p['mesh'])
        if not f:
            continue
        m = meshio.read_mesh(open(f, 'rb').read(), 'x.glb', 'y')
        M = np.array(p['m']).reshape(4, 4)
        v = (np.c_[m.verts, np.ones(len(m.verts))] @ M.T)[:, :3]
        tri = v[np.asarray(m.faces)]
        if p['mesh'].endswith('_G'):
            n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]); nz = np.abs(n[:, 2]) / (np.linalg.norm(n, axis=1) + 1e-9)
            up.append(tri[nz > 0.8]); wall.append(tri[nz <= 0.8])
        else:
            wall.append(tri)
    up = np.concatenate(up) if up else np.zeros((0, 3, 3))
    if not len(up):
        cache[pkg] = []
        json.dump(cache, open(SPOTS_FILE, 'w'))
        return []
    wall = np.concatenate(wall) if wall else np.zeros((0, 3, 3))
    x0 = math.floor(up[:, :, 0].min() / 20) * 20 - 20; y0 = math.floor(up[:, :, 1].min() / 20) * 20 - 20
    nx = int(math.ceil((up[:, :, 0].max() - x0) / res)) + 3; ny = int(math.ceil((up[:, :, 1].max() - y0) / res)) + 3
    zf = np.full((nx, ny), -1e9)
    for t in up:                                       # floor height per cell centre (highest floor)
        a, b, c = t
        i0, i1 = max(0, int((t[:, 0].min() - x0) / res) - 1), min(nx - 1, int((t[:, 0].max() - x0) / res) + 1)
        j0, j1 = max(0, int((t[:, 1].min() - y0) / res) - 1), min(ny - 1, int((t[:, 1].max() - y0) / res) + 1)
        X, Y = np.meshgrid(x0 + (np.arange(i0, i1 + 1) + 0.5) * res, y0 + (np.arange(j0, j1 + 1) + 0.5) * res, indexing='ij')
        v0, v1 = c[:2] - a[:2], b[:2] - a[:2]; d00, d01, d11 = v0 @ v0, v0 @ v1, v1 @ v1; den = d00 * d11 - d01 * d01
        if abs(den) < 1e-9:
            continue
        px, py = X - a[0], Y - a[1]
        d02, d12 = v0[0] * px + v0[1] * py, v1[0] * px + v1[1] * py
        u = (d11 * d02 - d01 * d12) / den; w = (d00 * d12 - d01 * d02) / den
        ok = (u >= -0.02) & (w >= -0.02) & (u + w <= 1.02)
        z = a[2] + u * (c[2] - a[2]) + w * (b[2] - a[2])
        sub = zf[i0:i1 + 1, j0:j1 + 1]; sub[ok] = np.maximum(sub[ok], z[ok])
    wz = np.full((nx, ny), -1e9)
    for t in wall:                                     # walls: points over each triangle every ~5 cm, the highest per cell
        a, b, c = t
        k = int(max(np.linalg.norm(b - a), np.linalg.norm(c - a), np.linalg.norm(c - b)) / (res / 2)) + 1
        uu, vv = np.meshgrid(np.arange(k + 1), np.arange(k + 1), indexing='ij'); keep = uu + vv <= k
        uu, vv = uu[keep] / k, vv[keep] / k
        P = a + uu[:, None] * (b - a) + vv[:, None] * (c - a)
        ii = ((P[:, 0] - x0) / res).astype(int); jj = ((P[:, 1] - y0) / res).astype(int)
        g = (ii >= 0) & (ii < nx) & (jj >= 0) & (jj < ny)
        np.maximum.at(wz, (ii[g], jj[g]), P[g, 2])
    floor = zf > -1e8
    blocked = ~floor | (wz > zf + 5)
    zz = np.where(floor, zf, np.nan)
    for dx, dy in ((1, 0), (0, 1)):                    # steps: a ledge is an edge too
        d = np.abs(zz - np.roll(np.roll(zz, dx, 0), dy, 1)) > 25
        d = np.nan_to_num(d, nan=0).astype(bool)
        blocked |= d | np.roll(np.roll(d, -dx, 0), -dy, 1)
    blocked[0, :] = blocked[-1, :] = blocked[:, 0] = blocked[:, -1] = True
    clear = ndimage.distance_transform_edt(~blocked) * res - res / 2
    out = []
    for i in range(0, nx, 2):
        for j in range(0, ny, 2):
            if not blocked[i, j] and clear[i, j] >= 10:
                out.append([round(x0 + (i + 0.5) * res, 1), round(y0 + (j + 0.5) * res, 1), round(float(zf[i, j]), 1), round(float(clear[i, j]))])
    import random
    random.Random(pkg).shuffle(out)
    cache[pkg] = out[:6000]
    json.dump(cache, open(SPOTS_FILE, 'w'))
    return cache[pkg]


# ---------------------------------------------------------------- big pieces: only where the game itself put them (user 2026-11-17: "Big pieces
# can only generate in specific rooms and look how each piece fits"). Every big piece (pillars, moss walls, tree stumps, cans ...) the game's
# 114 cave floors place inside a room tile, in the room's own frame: {room pkg: [[piece pkg, x, y, z, yaw, scale xy, scale z], ...]}
# (near-equal ones from different floors kept once); a new room gets some of its own game spots, never a spot that overlaps another piece.
SLOTS_V = 1


def _placed(path):
    """the cave pieces placed in one game level file: [(class package, 4x4 matrix)]"""
    import numpy as np
    d = json.load(open(path)); ex = d['exports']
    byname = {((e.get('outer') or '') + '.' + e['name']) if e.get('outer') else e['name']: e for e in ex}
    out = []
    for e in ex:
        if not (e.get('outer') or '').endswith('.PersistentLevel') or '/Terrain/Cave/Type/' not in e['class']:
            continue
        rc = (e.get('properties') or {}).get('RootComponent')
        r = byname.get(rc['object']) if isinstance(rc, dict) else None
        props = (r or {}).get('properties') or {}
        rel = {k: json.loads(v) for k, v in MG._template_rel(r.get('template'))} if r else {}
        rel.update({k: props[k] for k in MG._REL if k in props})
        out.append((e['class'].split('.')[0], np.array(MG._local(rel))))
    return out


@lru_cache(maxsize=1)
def room_slots():
    """{'slots': {room pkg: [...]}, 'density': {theme: big pieces per room cell in the game}} (cached on disk)"""
    import glob, numpy as np
    from . import config
    f = config.CACHE / 'cave_slots.json'
    try:
        d = json.load(open(f))
        if d.get('v') == SLOTS_V:
            return d
    except Exception:
        pass
    T, G = {}, {}
    for th, _ in THEMES:
        k = kit(th)
        for t in k['tiles']:
            T[t['pkg']] = (th, t)
        for dd in k['decor']:
            G[dd['pkg']] = dd['group']
    slots, big, cells = {}, {}, {}
    for p in sorted(glob.glob(str(MG.ASSETS / 'Maps/Madori/Cave/*/*/Sublevels/*_GameArea.umap.json'))):
        L = _placed(p)
        rooms = [(pkg, M, np.linalg.inv(M), T[pkg]) for pkg, M in L if pkg in T and T[pkg][1]['kind'] == 'RM']
        for pkg, M, Mi, (th, t) in rooms:
            cells[th] = cells.get(th, 0) + t['W'] * t['H']
        for pkg, M in L:
            if G.get(pkg) != 'Big pieces':
                continue
            for rp, RM, Ri, (th, t) in rooms:
                q = Ri @ np.append(M[:3, 3], 1)
                if -5 <= q[0] <= t['W'] * CELL + 5 and -t['H'] * CELL - 5 <= q[1] <= 5:
                    R = Ri @ M
                    s = [pkg, round(float(q[0]), 1), round(float(q[1]), 1), round(float(q[2]), 1), round(math.degrees(math.atan2(R[1, 0], R[0, 0])) % 360, 1),
                         round(float(np.linalg.norm(R[:3, 0])), 2), round(float(np.linalg.norm(R[:3, 2])), 2)]
                    big[th] = big.get(th, 0) + 1
                    L2 = slots.setdefault(rp, [])
                    if not any(a[0] == s[0] and abs(a[1] - s[1]) < 30 and abs(a[2] - s[2]) < 30 and abs(a[3] - s[3]) < 30 for a in L2):
                        L2.append(s)
                    break
    d = {'v': SLOTS_V, 'slots': slots, 'density': {th: round(big[th] / cells[th], 2) for th in big if cells.get(th)}}
    json.dump(d, open(f, 'w'))
    return d


def density():
    """pieces per tile cell for each group (the game's), big pieces counted in rooms"""
    out = {th: dict(v) for th, v in DENSITY.items()}
    try:
        for th, v in room_slots()['density'].items():
            out.setdefault(th, {})['Big pieces'] = v
    except Exception:
        pass
    return out


# ---------------------------------------------------------------- level themes: the cave's light / sky / fog scene (EnvParamScene) that the
# level's BP_EnvController uses (EnvParamSceneDay in <slot>_P.umap); 20 in the game, e.g. EP_Cave_Soil_Bright (Last-Frost Cavern)
ENV_ROOT = 'Carrot4/Core/Graphics/GraphicsEnv/Cave'
THEME_WORDS = {'Bright': 'bright', 'Normal': 'normal', 'Dark': 'dark', 'Swamp': 'swamp', 'Water': 'water'}


@lru_cache(maxsize=1)
def level_themes():
    import glob
    from . import config, levelparts as LP
    names = {}
    try:
        from .routes_v2 import _map_names
        names = _map_names(None, {}, None)
    except Exception:
        pass
    used = {}
    for f in sorted(glob.glob(str(config.MAPS_ROOT / 'Madori/Cave/*/*/*_P.umap.json'))):
        m = '/'.join(f.split('/')[-5:-1])
        try:
            day = LP.look_assets(m).get('Day', '')
        except Exception:
            continue
        nm = names.get(m) or m.split('/')[-1]
        if nm not in used.setdefault(day.split('/')[-1], []):
            used[day.split('/')[-1]].append(nm)
    out = []
    for f in sorted(glob.glob(str(MG.ASSETS / 'Core/Graphics/GraphicsEnv/Cave' / '*/**/EP_Cave_*.uasset.json'), recursive=True)):
        nm = f.split('/')[-1][:-len('.uasset.json')]
        if nm not in used:
            continue                                      # only the scenes the game's own caves use (the Common ones are parts, not themes)
        parts = nm.split('_')[2:]
        label = parts[0] + ' · ' + ' '.join(THEME_WORDS.get(p, p.lower()) for p in parts[1:])
        rel = f.split('/Content/Carrot4/', 1)[1][:-len('.uasset.json')]
        out.append({'id': '/Game/Carrot4/' + rel, 'name': nm, 'label': label,
                    'tiles': parts[0] if parts[0] in dict(THEMES) else None, 'caves': used[nm][:6], 'count': len(used[nm])})
    return out


def apply_level_theme(slot, proj, stage, log):
    """point the level's environment controller at the chosen theme's EnvParamScene (imports added the way the game's own levels hold them)"""
    th = ((proj.get('settings') or {}).get('levelTheme') or '')
    if not slot or not th:
        return None
    import sys
    from . import config, levelrules as LR
    if str(config.KIT) not in sys.path:
        sys.path.insert(0, str(config.KIT))
    from p4kit.uasset import Package
    from p4kit.properties import ObjectRef
    rel = LR.persistent_rel(slot)
    out = stage / rel
    src = out if out.exists() else config.LEGACY / rel
    if not src.exists():
        log('  level theme: no level file for %s' % slot)
        return None
    pkg = Package.load(src).parse_exports()
    path = th.split('.')[0]; name = path.split('/')[-1]
    for e in pkg.exports:
        if 'EnvController' not in pkg.object_path(e['class_index']) or e['body'].raw is not None:
            continue
        pr = next((p for p in e['body'].props if str(p.name) == 'EnvParamSceneDay'), None)
        if pr is None:
            continue
        old = pkg.object_path(pr.value.index).split('.')[-1]
        if old == name:
            log('  level theme: %s (the map\'s own)' % name)
            return name
        pk = pkg.add_import('/Script/CoreUObject', 'Package', 0, path)
        pr.value = ObjectRef(pkg.add_import('/Script/Carrot4', 'EnvParamScene', pk, name))
        out.parent.mkdir(parents=True, exist_ok=True)
        pkg.save(out)
        log('  level theme: %s (was %s)' % (name, old))
        return name
    log('  level theme: %s has no environment controller - not written' % slot)
    return None


# ---------------------------------------------------------------- Colossal Caverns (user 2026-11-17: "recreate the colossal caverns mod but then
# for pikmin 4" - one giant floor with every enemy and treasure; 2026-11-24 "finish the colossal caves mod"). What may go in a generated cave, from
# the game's own data: the creatures Nintendo places in caves (their placements in Maps/Madori/Cave), their MaxLife (bosses: one per big room), the
# water creatures (only in a pool), the ones left out because they need a path or an arena of their own; the treasures with their carry weights.
# Water creatures (they swim or skate: Water Dumple, Puckering Blinnow, Wolpole, Skeeterskate, Pricklepuff, Muckerskate, Bogswallow)
POOL_WATER = {'GNamazu', 'GTobiuo', 'GOtama', 'GAmembo', 'GHariuo', 'GDorombo', 'GNumaSuitori'}
# need a path or a set piece of their own in the game (GSpline* / hide areas placed with them) or are the final boss: left out
POOL_OUT = {'GAmeBozu': 'walks a path (GSplineAmeBozu)', 'GHageDamagumo': 'walks a path (GSplineHageDamagumo)', 'GPatroller': 'walks a path (GSplinePatroller)',
            'GDokuNameko': 'walks a path (GSplineDokuNameko)', 'GBossInu2': 'the final boss (its own arena and scenes)', 'GBossInu': 'the final boss',
            'GChaser': 'Hero chase only', 'GGenericPoolActor': 'not a creature', 'GIwakkoCrystal': 'a Skutterchuck crystal (placed with them)',
            'GBurrowDemejakoClose': 'a variant of a burrow', 'GBurrow': 'a burrow hole (not a creature)'}
POOL_NOT_BOSS = {'GMar', 'GIceMar'}          # Puffy / Icy Blowhog: 3000 life, but ordinary creatures
POOL_BOSS_EXTRA = {'GBigFireTank', 'GBigIceTank', 'GOoPanModoki', 'GKanitama', 'GMiulin', 'GBigUjinko', 'GDamagumoCannon', 'GDiscoDamagumo', 'GHageDamagumo'}     # bosses with under 2500 life
# with a partner the game always puts near them
POOL_PARTNER = {'GIwakko': 'GIwakkoCrystal', 'GPanModoki': 'GPanModokiHideArea', 'GOoPanModoki': 'GPanModokiHideArea'}
POOL_TREASURE_OUT = re.compile(r'HeroParts|VS|Kinkai')          # Shipwreck Tale ship parts, Dandori Battle items, gold piles


# 2026-11-24 (user: "make the waterwraith work without a path like in p2, same for the baldy longlegs, bloyster and toxstool" + "the final boss ...
# just as freeroaming"): each is copied from one of Nintendo's own placements with its path taken away (game-untested except where noted):
#  - Baldy Long Legs: 'Path name to follow' None + 'Walk the path from the start' 0 - exactly Nintendo's Shipwreck Tale Baldy (Area002 Hero_Teki 28,
#    no spline on that map), so the safest;
#  - Waterwraith: its own settings are read from each placement (AmeBozuAIComponent vf156, module 0xee6450: bAppearSearch, SearchTagName,
#    HideTimeMin/Max, bAppearFixedLocation, AppearSearchRadius, WalkType u8, face message); Nintendo's 8 all use WalkType 1 Search along the spline
#    tagged 'AmeBozuRootPoint'. Here WalkType 4 = EAmeBozuWalkType::ChasePlayer (in the game, never used by Nintendo), no tag, appears after 60-90 s;
#    and the level is added to its CanAttackLevelNames (class tweak 'attackLevel'), else it cannot be hurt outside Cave014 F04 / Cave016 F15;
#  - Bloomcap Bloyster: 'Path name to follow' None; Toxstool: placed as it is (no path field; its spline only marks where it spreads poison);
#  - final boss (own option): its cutscene binding (DemoBindName GBossInu2) cleared so it does not wait for its arena scene.
ROAMERS = [('GHageDamagumo', ('Madori/Cave/Cave016/Cave016_F14', 'AP_Cave016_F14_P_Teki', None), 'roamers'),          # the cave Baldy (all day; Area006's is daytime only)
           ('GAmeBozu', ('Madori/Cave/Cave014/Cave014_F04', 'AP_Cave014_F04_P_Teki', None), 'roamers'),
           ('GPatroller', ('Madori/Cave/Cave016/Cave016_F10', 'AP_Cave016_F10_P_Teki', 3), 'roamers'),
           ('GDokuNameko', ('Madori/Cave/Cave016/Cave016_F00', 'AP_Cave016_F00_P_Teki', 4), 'roamers'),
           ('GBossInu2', ('Madori/Cave/Cave016/Cave016_F19', 'AP_Cave016_F19_P_Teki', 0), 'finalBoss')]


def _roamer(name, src):
    import struct
    from . import gameindex as GI, params as PA
    mid, f, idx = src
    P = GI.load_placements(mid)
    p = next(x for x in P if x['name'] == name and x['file'] == f and (idx is None or x['index'] == idx))
    e = {'cls': p['cls'], 'props': {'_source': {'map': mid, 'file': f, 'index': p['index']}}}
    F = {(fl.get('label')): dict(fl, sec=b['sec'], part=b.get('part') or 'Static') for b in PA.describe({'name': 'x', 'entities': []}, e)['blocks'] for fl in b.get('fields', []) if fl.get('label')}
    ed = lambda fl, v: {'sec': fl['sec'], 'part': fl['part'], 'off': fl['off'], 'type': fl['type'], 'old': fl['old'], 'value': v}
    edits, drops = [], []
    if 'Path name to follow' in F:
        edits.append(ed(F['Path name to follow'], 'None'))
    if 'Walk the path from the start' in F:
        edits.append(ed(F['Walk the path from the start'], 0))
    if name == 'GBossInu2':
        edits.append(ed(F['Cutscene name (DemoBindName)'], 'None'))
    if name == 'GAmeBozu':
        ai = bytes(GI.raw_entry(mid, f, p['index'])['ActorSerializeParameter']['AI']['Static'])
        t = ai.rfind(b'AmeBozuRootPoint\x00'); o = t - 4
        n = struct.unpack('<i', ai[o:t])[0]
        assert ai[o + 4 + n - 1] == 0, 'tag layout'
        q = o + 4 + n                                          # HideTimeMin, HideTimeMax, bAppearFixedLocation, AppearSearchRadius, WalkType
        edits += [{'sec': 'AI', 'part': 'Static', 'off': o, 'type': 'str', 'old': ai[o:q].hex(), 'value': 'None'},
                  # hidden for 3.5 minutes, then it drops in (user 2026-11-24: "make him spawn after 3,5 minutes"; Nintendo: 275 - 325 s)
                  {'sec': 'AI', 'part': 'Static', 'off': q, 'type': 'f32', 'old': ai[q:q + 4].hex(), 'value': 210.0},
                  {'sec': 'AI', 'part': 'Static', 'off': q + 4, 'type': 'f32', 'old': ai[q + 4:q + 8].hex(), 'value': 210.0},
                  {'sec': 'AI', 'part': 'Static', 'off': q + 16, 'type': 'u8', 'old': ai[q + 16:q + 17].hex(), 'value': 4}]
    for k, fl in F.items():
        if k.startswith('Drop') and k.endswith('object (class)') and '/Otakara/' in str(fl.get('value')):
            drops.append(str(fl['value']).split('.')[-1][:-2])
    return {'cls': p['cls'], 'src': {'map': mid, 'file': f, 'index': p['index']}, 'edits': edits, 'drops': drops}


@lru_cache(maxsize=4)
def colossal_pool(slot='Madori/Cave/Cave001/Cave001_F00'):
    from . import config, gameindex as GI
    def rows(rel):
        d = json.load(open(config.ASSETS_JSON / ('Carrot4/Content/Carrot4/%s.uasset.json' % rel)))
        return next(e.get('rows') or (e.get('properties') or {}).get('Rows') for e in d['exports'] if (e.get('rows') or (e.get('properties') or {}).get('Rows')))
    TEKI = {v['ActorName']: v for v in rows('Core/GActor/DT_TekiParameter').values()}
    OTA = {v['ActorName']: v for v in rows('Core/GActor/DT_OtakaraParameter').values()}
    cat = {c['name']: c for c in GI.build_catalog()}
    seen, groups = {}, {}
    for m in GI.list_maps():
        if '/Cave/' not in m['id']:
            continue
        try:
            P = GI.load_placements(m['id'])
        except Exception:
            continue
        for p in P:
            if p['category'] == 'Enemy':
                seen[p['name']] = seen.get(p['name'], 0) + 1
                groups.setdefault(p['name'], []).append(int(p.get('num') or 1))
    foes, out = [], {}
    for n, c in sorted(seen.items()):
        if n in POOL_OUT or n.startswith(('GSpline', 'GPerch', 'GPanModokiHideArea')) or n not in TEKI or n not in cat:
            out[n] = POOL_OUT.get(n, 'not a creature' if n not in TEKI else 'not placeable')
            continue
        t = TEKI[n]
        life = float(t.get('MaxLife') or 0)
        boss = (life >= 2500 and n not in POOL_NOT_BOSS) or n in POOL_BOSS_EXTRA
        foes.append({'short': n, 'life': life, 'carry': int(t.get('CarryWeightMin') or 0), 'boss': boss, 'water': n in POOL_WATER,
                     'size': 'boss' if boss else 'big' if life >= 1000 else 'small', 'inCaves': c, 'group': max(groups.get(n) or [1]),
                     'partner': POOL_PARTNER.get(n)})
    tre = []
    from . import library as LB
    extra = {it['short'] for it in LB.extra_items() if it.get('category') == 'Treasure'}          # treasures the game never places (only creatures drop them): placeable via a placed treasure's entry
    for n, v in sorted(OTA.items()):
        if not n.startswith('GOta') or POOL_TREASURE_OUT.search(n) or (n not in cat and n not in extra):          # (2026-11-24: + the drop-only treasures - user: 239 in the game)
            continue
        tre.append({'short': n, 'weight': int(v.get('CarryWeightMin') or 1), 'max': int(v.get('CarryWeightMax') or 1), 'value': int(v.get('Poko') or 0)})
    roam = []
    for n, src, opt in ROAMERS:
        if n not in cat:
            continue
        try:
            r = _roamer(n, src)
        except Exception as ex:
            out[n] = 'could not read its game placement: %s' % ex
            continue
        t = TEKI.get(n) or TEKI.get(n.rstrip('0123456789')) or {}          # GBossInu2 has the row of GBossInu
        life = float(t.get('MaxLife') or 0)
        roam.append(dict(r, short=n, life=life, carry=int(t.get('CarryWeightMin') or 0), boss=True, water=False, size='boss', inCaves=seen.get(n, 1), group=1,
                         partner=None, option=opt, attackLevel=(n == 'GAmeBozu')))
    # the Smoky Progg egg (user 2026-11-24: "make 1 smokey progg egg hatches after 5 minute ... pathfind slowly to the players location"): Nintendo's
    # egg from Cave016 F09 (Teki entry 0), its route tag (DodoroRoutePoint000 - a path of that floor) cleared; hatch time + chase are set by the code mod
    dodoro = None
    try:
        import struct
        src = ('Madori/Cave/Cave016/Cave016_F09', 'AP_Cave016_F09_P_Teki', 0)
        ai = bytes(GI.raw_entry(*src)['ActorSerializeParameter']['AI']['Static'])
        t = ai.rfind(b'DodoroRoutePoint000\x00'); o = t - 4; n = struct.unpack('<i', ai[o:t])[0]; q = o + 4 + n
        dodoro = {'short': 'GDodoroEgg', 'src': {'map': src[0], 'file': src[1], 'index': src[2]},
                  'edits': [{'sec': 'AI', 'part': 'Static', 'off': o, 'type': 'str', 'old': ai[o:q].hex(), 'value': 'None'}]}
    except Exception as ex:
        out['GDodoroEgg'] = 'could not read its game placement: %s' % ex
    # each creature's drop list as the build starts from it (2026-11-24, user: "every boss has 1 treasure in it", "every treasure exactly 1 time in the
    # whole cave"): 16 of them drop a treasure in the game - Shipwreck Tale ship parts too (Sovereign Bulblax, Man-at-Legs, Bug-Eyed Crawmad ...);
    # the generator writes every creature's list itself: the game's non-treasure drops kept, treasures out, one chosen treasure in each boss
    from . import params as PA
    proj = {'name': 'colossal', 'entities': [], 'slot': {'kind': 'cave', 'map': slot}}
    for f in foes + roam:
        try:
            f['drops'] = PA.drops_of(proj, {'cls': f.get('cls') or cat[f['short']]['cls'], 'props': ({'_source': f['src']} if f.get('src') else {})})
        except Exception:
            f['drops'] = None
    # the 500 creature combos (user 2026-11-24: "Give me 500 fun and unique combos" -> "Just insert them all"; samples/gen_colossal_combos.py)
    try:
        combos = json.load(open(Path(__file__).parent / 'data' / 'colossal_combos.json'))
    except Exception:
        combos = []
    return {'foes': foes, 'treasures': tre, 'left': out, 'roamers': roam, 'dodoro': dodoro, 'combos': combos}
