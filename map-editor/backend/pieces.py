"""Saved pieces (S115, user 2026-10-24: "make the edit a lot better ... easier to edit things and create better levels"): a piece of ground
copied in Quick shapes (Draw an area > Copy: heights, water, paint and the objects on it) saved under a name, to paste again in any map.
One JSON file per piece in <user files>/pieces/ (next to projects/ and hacks/)."""
import json, re, time
from . import config

DIR = config.DATA / 'pieces'
BUILTIN = config.EDITOR / 'share' / 'pieces'          # S134: ready-made pieces that ship with the editor (read-only)


def _path(name):
    safe = re.sub(r'[^A-Za-z0-9 _\-]', '', str(name)).strip()[:60]
    if not safe:
        raise ValueError('a piece needs a name (letters, digits, spaces)')
    return DIR / (safe + '.json'), safe


def list_pieces():
    """the user's own pieces, then the ready-made ones (builtin: true) - a ready-made one with the name of an own one is left out"""
    out, names = [], set()
    for folder, builtin in ((DIR, False), (BUILTIN, True)):
        for f in sorted(folder.glob('*.json')) if folder.is_dir() else []:
            if f.stem in names:
                continue
            try:
                d = json.loads(f.read_text())
                out.append({'name': f.stem, 'size': d.get('size'), 'objects': len(d.get('objs') or []), 'saved': d.get('saved'), 'builtin': builtin, 'about': d.get('about', ''), 'kind': d.get('kind', 'ground'), 'landmark': bool(d.get('landmark')), 'height': d.get('height')})
                names.add(f.stem)
            except Exception:
                continue
    return out


def load(name):
    p, safe = _path(name)
    if not p.exists() and (BUILTIN / (safe + '.json')).exists():
        p = BUILTIN / (safe + '.json')
    return json.loads(p.read_text())


def save(name, clip):
    p, safe = _path(name)
    DIR.mkdir(parents=True, exist_ok=True)
    clip = dict(clip, saved=time.strftime('%Y-%m-%d %H:%M'))
    p.write_text(json.dumps(clip))
    return {'name': safe, 'bytes': p.stat().st_size}


def delete(name):
    p, safe = _path(name)
    if not p.exists() and (BUILTIN / (safe + '.json')).exists():
        return {'error': 'a ready-made piece can not be deleted'}
    if p.exists():
        p.unlink()
    return {'deleted': safe}
