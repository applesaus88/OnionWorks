"""Placement JSON import/export, project templates, dependency view, project diff, save-game safety notes, interop."""
import hashlib, json, subprocess, sys, tempfile, time, traceback
from pathlib import Path
import numpy as np
from . import config, project as P, terrain as T, gameindex, placements

CREDIT = 'Made with OnionWorks (a level editor for Pikmin 4)'


# ------------------------------------------------------------------ placement JSON (feature 48)
def export_placements(name):
    proj = P.load_json(name)
    out = {'format': 'p4-map-editor-placements', 'version': 1, 'game': config.GAME_VERSION, 'map': proj.get('slot', {}).get('map'), 'entities': []}
    for e in proj['entities']:
        out['entities'].append({'id': e['id'], 'class': e.get('cls'), 'name': e.get('name'), 'category': e.get('category'), 'marker': e.get('marker'),
                                'location': e.get('pos'), 'rotation': e.get('rot'), 'scale': e.get('scale'), 'props': e.get('props') or {}})
    return out


def import_placements(name, data, replace=False):
    proj = P.load_json(name)
    ents = data.get('entities') if isinstance(data, dict) else data
    if not isinstance(ents, list):
        raise ValueError('no entity list found')
    cat = {c['cls']: c for c in gameindex.build_catalog()}
    if replace:
        proj['entities'] = []
    n = 0
    for e in ents:
        # accept both this editor's format and Dandori-style {class/ActorClass, location/Location, rotation, scale}
        cls = e.get('class') or e.get('cls') or e.get('ActorClass') or e.get('actor')
        loc = e.get('location') or e.get('Location') or e.get('pos') or [0, 0, 0]
        if isinstance(loc, dict):
            loc = [loc.get('x', loc.get('X', 0)), loc.get('y', loc.get('Y', 0)), loc.get('z', loc.get('Z', 0))]
        rot = e.get('rotation') or e.get('Rotation') or [0, 0, 0]
        if isinstance(rot, dict):
            rot = [rot.get('pitch', rot.get('Pitch', 0)), rot.get('yaw', rot.get('Yaw', 0)), rot.get('roll', rot.get('Roll', 0))]
        sc = e.get('scale') or e.get('Scale') or [1, 1, 1]
        if isinstance(sc, dict):
            sc = [sc.get('x', sc.get('X', 1)), sc.get('y', sc.get('Y', 1)), sc.get('z', sc.get('Z', 1))]
        c = cat.get(cls, {})
        proj['entities'].append({'id': P.new_id(), 'kind': 'game' if c or e.get('marker') else 'game', 'cls': cls, 'name': e.get('name') or c.get('name') or (cls or '?').split('.')[-1],
                                 'category': e.get('category') or c.get('category', 'Gimmick'), 'marker': e.get('marker'), 'pos': loc, 'rot': rot, 'scale': sc,
                                 'props': e.get('props') or {}})
        n += 1
    P.save_json(name, proj, snapshot=True)
    return n


# ------------------------------------------------------------------ templates (feature 57)
TEMPLATES = {
    'flat-arena': {'label': 'Flat arena (small cave floor, 129x129 @ 50 cm)', 'n': 129, 'cell': 50.0, 'base': 'flat', 'slot': {'kind': 'cave', 'map': None}, 'walls': True},
    'small-cave': {'label': 'Small cave (rolling floor, 257x257 @ 50 cm)', 'n': 257, 'cell': 50.0, 'base': 'hills', 'amplitude': 150, 'slot': {'kind': 'cave', 'map': None}, 'walls': True},
    'mini-overworld': {'label': 'Mini overworld (hills, 513x513 @ 100 cm)', 'n': 513, 'cell': 100.0, 'base': 'hills', 'amplitude': 800, 'slot': {'kind': 'area', 'map': None}, 'walls': False},
}


def list_templates():
    return [{'id': k, 'label': v['label']} for k, v in TEMPLATES.items()]


def create_from_template(name, tid, seed=1):
    t = TEMPLATES[tid]
    P.create(name, t['n'], t['cell'], t['slot'], t['base'], seed, t.get('amplitude', 600.0))
    proj = P.load_json(name)
    half = (t['n'] - 1) * t['cell'] / 2
    proj['entities'].append({'id': P.new_id(), 'kind': 'game', 'marker': 'player_start', 'name': 'player start', 'category': 'Marker', 'pos': [0, -half * 0.5, 0], 'rot': [0, 0, 0], 'scale': [1, 1, 1], 'props': {}})
    if t.get('walls'):
        h = P.load_height(name).reshape(t['n'], t['n']).copy()
        ring = max(3, t['n'] // 32)
        for k in range(ring):                                  # raised rim so Pikmin/Captain cannot leave the arena
            v = 400.0 * (ring - k) / ring
            h[k, :] = np.maximum(h[k, :], v * 3); h[-1 - k, :] = np.maximum(h[-1 - k, :], v * 3)
            h[:, k] = np.maximum(h[:, k], v * 3); h[:, -1 - k] = np.maximum(h[:, -1 - k], v * 3)
        P.write_file(name, 'terrain/height.f32', T.serialize(h))
    proj['notes'] = 'Created from template: ' + t['label']
    P.save_json(name, proj)
    return proj


# ------------------------------------------------------------------ dependency view (feature 52)
def dependencies(name):
    proj = P.load_json(name)
    new, overridden, used = [], [], []
    slot = proj.get('slot', {}).get('map')
    if slot:
        overridden.append({'asset': slot + ' (all sublevels)', 'why': 'replaced slot'})
    for l in proj['layers']:
        if l.get('gameMaterial'):
            used.append({'asset': l['gameMaterial'], 'why': 'terrain layer ' + l['name']})
    for m in proj.get('meshes', []):
        new.append({'asset': 'mesh ' + str(m.get('name') or m.get('id')), 'why': 'imported mesh'})
    seen = {}
    for e in proj['entities']:
        if e.get('cls'):
            seen[e['cls']] = seen.get(e['cls'], 0) + 1
    from . import treasures
    for c, n in sorted(seen.items()):
        (new if c in treasures.class_path_map(proj) else used).append({'asset': c, 'why': '%d placed' % n})
    for t in proj.get('treasures', []):
        new.append({'asset': 'treasure ' + t['name'], 'why': 'class copy + DT_OtakaraParameter row + text pak'})
        overridden.append({'asset': 'Core/GActor/DT_OtakaraParameter', 'why': 'new row'})
    if proj['entities']:
        overridden.append({'asset': 'placement/generator files of the slot', 'why': 'entities written'})
    return {'new': new, 'overridden': overridden, 'used': used}


# ------------------------------------------------------------------ diff (feature 8)
def diff_project(name, snap=None):
    cur = P.load_json(name)
    if snap:
        base = _snapshot_json(name, snap)
    else:
        base = {'entities': [], 'volumes': [], 'treasures': [], 'layers': [], 'lighting': {}}
    a = {e['id']: e for e in base.get('entities', [])}
    b = {e['id']: e for e in cur.get('entities', [])}
    d = {'added': [b[i].get('name') for i in b if i not in a], 'removed': [a[i].get('name') for i in a if i not in b],
         'moved': [b[i].get('name') for i in b if i in a and (a[i].get('pos') != b[i].get('pos') or a[i].get('rot') != b[i].get('rot'))],
         'changed': [b[i].get('name') for i in b if i in a and a[i].get('props') != b[i].get('props')]}
    d['lighting'] = [k for k in cur.get('lighting', {}) if cur['lighting'].get(k) != base.get('lighting', {}).get(k)]
    d['treasures'] = len(cur.get('treasures', [])) - len(base.get('treasures', []))
    d['volumes'] = len(cur.get('volumes', [])) - len(base.get('volumes', []))
    return d


def _snapshot_json(name, snap):
    f = config.project_dir(name) / '.snapshots' / snap / 'project.json'
    if not f.exists():
        raise FileNotFoundError(snap)
    return json.loads(f.read_text())


# ------------------------------------------------------------------ save-game safety (feature 53)
def save_safety(name):
    proj = P.load_json(name)
    notes = [{'level': 'info', 'text': 'Replacing a map changes placement files only for that slot. Saves made before the mod keep working in other maps.'},
             {'level': 'warn', 'text': 'Back up your save before the first launch with a new map (in the emulator: right click the game -> Open Save Data Directory).'}]
    if proj.get('treasures'):
        notes.append({'level': 'warn', 'text': 'New treasures add rows/text. A save that collected them will contain unknown treasure IDs: do not remove the mod afterwards without a save backup.'})
    if proj.get('slot', {}).get('kind') == 'area':
        notes.append({'level': 'warn', 'text': 'Overworld areas hold story progress. Prefer a cave floor slot so the main save is not affected.'})
    if proj.get('slot', {}).get('map') is None:
        notes.append({'level': 'error', 'text': 'No slot chosen: nothing will be replaced.'})
    return notes


# ------------------------------------------------------------------ interop (feature 58)
def interop(name):
    rel = config.RELEASE
    found = []
    for mod, label in (('glow-pikmin', 'Glow Pikmin'), ('drone-freecam', 'Drone Freecam')):
        d = rel / mod
        if d.exists():
            paks = sorted(p.name for p in (d / 'romfs/Carrot4/Content/Paks').glob('*.pak')) if (d / 'romfs/Carrot4/Content/Paks').exists() else []
            found.append({'mod': label, 'folder': str(d), 'paks': paks})
    return {'mods': found, 'advice': 'Each mod needs its own pak index (Carrot4-Switch_<n>_P). The editor defaults to 20; Glow and Drone Freecam use other numbers. Copy the exported mod folder next to the other mod folders - code mods (exefs) and map paks do not conflict.'}


def credit_info(proj, mod, version):
    d = {'title': mod, 'version': str(version), 'tool': CREDIT, 'author': proj.get('author') or 'piook', 'built': time.strftime('%F'), 'game': config.GAME_VERSION}
    if proj.get('cave', {}).get('name'):
        d['cave'] = proj['cave']
    if proj.get('links'):
        d['links'] = len(proj['links'])
    return d


# ------------------------------------------------------------------ sharing (feature 63)
def package_project(name) -> bytes:
    """self-contained project package (project.json, terrain layers, imported assets) for other editor users"""
    import io, zipfile
    d = config.project_dir(name)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(d.rglob('*')):
            if f.is_file() and '.snapshots' not in f.parts and f.name != '.DS_Store':
                z.write(f, f.relative_to(d).as_posix())
        z.writestr('PACKAGE.json', json.dumps({'format': 'p4-map-editor-package', 'version': 1, 'name': name, 'game': config.GAME_VERSION, 'tool': CREDIT}))
    return buf.getvalue()


def import_package(name, data: bytes):
    import io, zipfile
    z = zipfile.ZipFile(io.BytesIO(data))
    if 'PACKAGE.json' not in z.namelist() or 'project.json' not in z.namelist():
        raise ValueError('not an OnionWorks package')
    d = config.project_dir(name)
    if d.exists():
        raise FileExistsError('a project called "%s" exists' % name)
    for n in z.namelist():
        if n == 'PACKAGE.json' or n.startswith('/') or '..' in n.split('/'):
            continue
        (d / n).parent.mkdir(parents=True, exist_ok=True)
        (d / n).write_bytes(z.read(n))
    proj = P.load_json(name)
    proj['name'] = name
    P.save_json(name, proj)
    return proj
