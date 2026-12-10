"""Project storage: a project (a map) is a folder - hacks/<hack>/maps/<name>/ when it is in a hack, else projects/<name>/ - with project.json + binary layers; autosave snapshots in .snapshots/."""
import json, os, re, shutil, time, uuid
from pathlib import Path
import numpy as np
from . import config, terrain as T

SCHEMA = 1
_name_ok = re.compile(r'^[A-Za-z0-9 _.\-]{1,64}$')
# Windows (2026-12-09): a folder name may not end in a dot or space (Windows drops it) and may not be a device name (CON, NUL, COM1 ...)
_WIN_RESERVED = {'CON', 'PRN', 'AUX', 'NUL'} | {'COM%d' % i for i in range(1, 10)} | {'LPT%d' % i for i in range(1, 10)}
def _win_bad(name):
    import os
    return os.name == 'nt' and bool(name) and (name[-1] in ' .' or name.split('.')[0].strip().upper() in _WIN_RESERVED)


def _dir(name):
    if not _name_ok.match(name) or _win_bad(name):
        raise ValueError('bad project name')
    return config.project_dir(name)


def default_project(name, n=513, cell=100.0, slot=None):
    half = (n - 1) * cell / 2
    return {
        'schema': SCHEMA, 'name': name, 'created': time.time(), 'game': config.GAME_VERSION,
        'slot': slot or {'kind': 'area', 'map': None},
        'terrain': {'n': n, 'cell': cell, 'origin': [-half, -half], 'zmin': -2000.0, 'zmax': 6000.0},
        'layers': [
            {'name': 'Grass', 'material': 'grass', 'color': '#5d8a3a', 'tag': 'Grass'},
            {'name': 'Soil', 'material': 'soil', 'color': '#7a5c3b', 'tag': 'Soil'},
            {'name': 'Stone', 'material': 'stone', 'color': '#8d8d8d', 'tag': 'Stone'},
            {'name': 'Sand', 'material': 'sand', 'color': '#d8c78a', 'tag': 'Sand'},
            {'name': 'Wood', 'material': 'wood', 'color': '#9a7040', 'tag': 'Wood'},
            {'name': 'Metal', 'material': 'metal', 'color': '#7f8a99', 'tag': 'Metal'},
            {'name': 'Ice', 'material': 'ice', 'color': '#bfe3f2', 'tag': 'Ice'},
            {'name': 'Moss', 'material': 'moss', 'color': '#3f6b2b', 'tag': 'Grass'},
        ],
        'entities': [], 'routes': [], 'navlinks': [], 'volumes': [], 'meshes': [],
        'lighting': {'sunYaw': 40.0, 'sunPitch': -45.0, 'sunColor': '#fff2d6', 'sunIntensity': 3.0, 'skyColor': '#9ec8ff',
                     'ambient': 0.35, 'fogColor': '#c8d8e8', 'fogDensity': 0.00002, 'time': 'day', 'bgm': ''},
        'settings': {'agent': 'pikmin', 'boundary': True},
        'notes': '',
    }


def create(name, n=513, cell=100.0, slot=None, base='flat', seed=1, amplitude=600.0):
    d = _dir(name)
    if d.exists():
        raise FileExistsError(name)
    (d / 'terrain').mkdir(parents=True)
    (d / 'assets').mkdir()
    p = default_project(name, n, cell, slot)
    h = T.generate(n, seed=seed, amplitude=amplitude) if base == 'hills' else T.flat(n, 0.0)
    if base == 'starter':
        h = _starter(p, n, cell)
    if base == 'cavebuilder':                     # Cave builder (2026-11-17): tiles only - no own ground, the plane has no edge
        p.setdefault('settings', {}).update({'caveBuilder': True, 'tileOnly': True, 'tileTheme': 'Soil', 'autoDecor': True,
                                             'levelTheme': '/Game/Carrot4/Core/Graphics/GraphicsEnv/Cave/Cave_Soil/EP_Cave_Soil_Bright'})
    (d / 'terrain/height.f32').write_bytes(T.serialize(h))
    (d / 'terrain/tags.u8').write_bytes(np.zeros(n * n, np.uint8).tobytes())
    (d / 'terrain/holes.u8').write_bytes((np.ones if base == 'cavebuilder' else np.zeros)(n * n, np.uint8).tobytes())
    (d / 'terrain/splat0.rgba').write_bytes(np.tile(np.array([255, 0, 0, 0], np.uint8), n * n).tobytes())
    (d / 'terrain/splat1.rgba').write_bytes(np.zeros(n * n * 4, np.uint8).tobytes())
    save_json(name, p)
    return p


def list_projects():
    out = []
    if True:
        for d in config.all_project_dirs():
            f = d / 'project.json'
            if f.exists():
                try:
                    p = json.load(open(f))
                    out.append({'name': p['name'], 'n': p['terrain']['n'], 'entities': len(p['entities']), 'mtime': f.stat().st_mtime,
                                'slot': p.get('slot', {}).get('map'), 'mode': p.get('slot', {}).get('mode'), 'edit': bool(p.get('slot', {}).get('edit')),
                                'data': bool(p.get('slot', {}).get('dataOnly')), 'menuName': p.get('menuName') or '', 'kind': p.get('slot', {}).get('kind'),
                                # in another game map's place (mapswap.py, 2026-12-08): warps to it lead there
                                'into': (p.get('build') or {}).get('intoMap') if not p.get('newEntry') else None,
                                'newFloor': int((p.get('build') or {}).get('newFloor') or 0) if p.get('newEntry') else None,
                                'caveId': ((p.get('build') or {}).get('newCaveId') or p.get('newCaveId') or 'Cave900') if p.get('newEntry') and 'Madori/Cave' in (p.get('slot', {}).get('map') or '') else None,
                                # a level in its own slot (2026-11-30): warps lead to newLevel (Cave9NN_F00), not to the floor it started from
                                'newLevel': ((p.get('build') or {}).get('newCaveId') or p.get('newCaveId') or 'Cave900') + '_F00'
                                if p.get('newEntry') and 'Madori/Cave' in (p.get('slot', {}).get('map') or '')
                                # a new OVERWORLD level (newarea.py, 2026-12-06): warps lead to Area1NN
                                else ((p.get('build') or {}).get('newAreaId') or 'Area900') if p.get('newEntry') and 'Main/Area/' in (p.get('slot', {}).get('map') or '') else None})
                except Exception:
                    pass
    return out


def load_json(name):
    return json.load(open(_dir(name) / 'project.json'))


def save_json(name, proj, snapshot=False):
    d = _dir(name)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / 'project.json.tmp'
    json.dump(proj, open(tmp, 'w'), indent=1)
    os.replace(tmp, d / 'project.json')
    if snapshot:
        make_snapshot(name)


def make_snapshot(name, label=''):
    d = _dir(name)
    snap = d / '.snapshots' / (time.strftime('%Y%m%d-%H%M%S') + (('-' + re.sub(r'[^A-Za-z0-9_-]', '', label)) if label else ''))
    k = 1
    base = snap
    while snap.exists():
        k += 1; snap = base.with_name(base.name + '_%d' % k)
    snap.mkdir(parents=True)
    shutil.copy2(d / 'project.json', snap / 'project.json')
    if (d / 'terrain').exists():
        shutil.copytree(d / 'terrain', snap / 'terrain')
    # keep the newest 20
    snaps = sorted((d / '.snapshots').iterdir())
    for old in snaps[:-20]:
        shutil.rmtree(old, ignore_errors=True)
    return snap.name


def list_snapshots(name):
    sd = _dir(name) / '.snapshots'
    return sorted(p.name for p in sd.iterdir()) if sd.exists() else []


def restore_snapshot(name, snap):
    d = _dir(name)
    s = d / '.snapshots' / snap
    if not s.exists():
        raise FileNotFoundError(snap)
    make_snapshot(name, 'before-restore')
    shutil.copy2(s / 'project.json', d / 'project.json')
    if (s / 'terrain').exists():
        shutil.rmtree(d / 'terrain', ignore_errors=True)
        shutil.copytree(s / 'terrain', d / 'terrain')


def file_path(name, rel):
    d = _dir(name).resolve()
    p = (d / rel).resolve()
    if d not in p.parents and p != d:
        raise ValueError('path outside project')
    return p


def read_file(name, rel):
    return file_path(name, rel).read_bytes()


def write_file(name, rel, data: bytes):
    p = file_path(name, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + '.tmp')
    tmp.write_bytes(data)
    os.replace(tmp, p)


def _starter(p, n, cell):
    """a ready-to-play first level: flat ground, a 3 m plateau with a ramp, the ship + Captain start, 3 treasures (one up on the plateau), 2 Dwarf Bulborbs"""
    h = np.zeros((n, n), np.float32)
    i, j = np.mgrid[0:n, 0:n] / float(n - 1)                       # i = y, j = x (0..1)
    plateau = (j > 0.62) & (i > 0.55)
    h[plateau] = 300.0
    ramp = (j > 0.45) & (j <= 0.62) & (i > 0.68) & (i < 0.8)       # a straight ramp from the low ground up the plateau's west side
    h[ramp] = np.maximum(h[ramp], ((j[ramp] - 0.45) / 0.17 * 300.0).astype(np.float32))
    edge = np.minimum(np.minimum(i, 1 - i), np.minimum(j, 1 - j))
    h -= np.clip((0.06 - edge) / 0.06, 0, 1) * 250.0                 # gentle shore all round
    o = p['terrain']['origin']

    def at(fx, fy):
        ii, jj = int(round(fy * (n - 1))), int(round(fx * (n - 1)))
        return [o[0] + jj * cell, o[1] + ii * cell, float(h[ii, jj])]
    base_props = {'num': 1, 'radius': 0.0, 'activity': 'EActivityTime::Allday', 'rebirth': 'ERebirthType::NoRebirth', 'birthCond': [], 'notes': ''}
    game = lambda eid, cls, name, cat, pos, yaw=0: {'id': eid, 'kind': 'game', 'cls': cls, 'name': name, 'category': cat, 'pos': pos, 'yaw': yaw, 'scale': [1, 1, 1], 'props': dict(base_props)}
    marker = lambda eid, m, name, pos: {'id': eid, 'kind': 'marker', 'marker': m, 'cls': '', 'name': name, 'category': 'Marker', 'pos': pos, 'yaw': 0, 'scale': [1, 1, 1], 'props': {}}
    OTA = '/Game/Carrot4/Placeables/Objects/Otakara/'
    p['entities'] = [
        marker('st_ship', 'ship', 'Ship (landing site)', at(0.2, 0.45)), marker('st_start', 'player_start', 'Captain start', at(0.27, 0.45)),
        game('st_t1', OTA + 'GOtaKaki.GOtaKaki_C', 'Portable Sunset', 'Treasure', at(0.42, 0.25)),
        game('st_t2', OTA + 'GOtaCherry.GOtaCherry_C', "Cupid's Grenade", 'Treasure', at(0.35, 0.72)),
        game('st_t3', OTA + 'GOtaDuckM.GOtaDuckM_C', 'Planetary Rubber Cutie', 'Treasure', at(0.82, 0.8)),
        game('st_e1', '/Game/Carrot4/Placeables/Teki/GKochappy.GKochappy_C', 'Dwarf Bulborb', 'Enemy', at(0.55, 0.3), 200),
        game('st_e2', '/Game/Carrot4/Placeables/Teki/GKochappy.GKochappy_C', 'Dwarf Bulborb', 'Enemy', at(0.75, 0.66), 230)]
    p['notes'] = 'Starter island: walk from the ship, find the 3 treasures (one is up the ramp on the plateau), watch out for the 2 Dwarf Bulborbs. Change anything!'
    return h


def load_height(name):
    return T.deserialize(read_file(name, 'terrain/height.f32'))


def load_nonav(name, n):
    """the No navmesh paint (terrain/nonav.u8) as a bool n x n mask, or None"""
    p = file_path(name, 'terrain/nonav.u8')
    if not p.exists():
        return None
    m = load_u8(name, 'terrain/nonav.u8', n) > 0
    return m if m.any() else None


def load_u8(name, rel, n):
    return np.frombuffer(read_file(name, rel), np.uint8)[:n * n].reshape(n, n)


def delete(name):
    """a deleted map goes to map-editor/trash/<name>-<time> (put it back into projects/ or its hack's maps/ folder to undo); test maps (zz_) are removed"""
    d = _dir(name)
    if not d.exists():
        return
    if name.startswith('zz_'):
        shutil.rmtree(d, ignore_errors=True); return
    shutil.move(str(d), str(config.trash_spot('%s-%s' % (name, time.strftime('%Y%m%d-%H%M%S')))))      # a free name: never into / over an older one


def new_id():
    return uuid.uuid4().hex[:10]
