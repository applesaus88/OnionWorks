"""Dandori Challenge + Dandori Battle redirects (user 2026-12-08, after the travel map: "Also make the same thing for the dandori levels and
challenges" / "and battle arenas"): a challenge or an arena opens another level, nothing is replaced.

Game facts (read from the game's scene files, legacy111 GameScene/Game/Cave):
  - every Dandori Challenge has a scene SD_CaveSPnnn_F00 (Cave/CaveAreaNNN/CaveSPnnn/) naming its level (/Game/Carrot4/Maps/Madori/Cave/CaveXXX/
    CaveXXX_F00/CaveXXX_F00_P + its APN_ count file). The challenge's entrance, its select card, its name, medals and goal rows all go by the
    SCENE name (levelrules._scenes_of_levels), so pointing the scene at another level keeps the challenge's name / medals and plays that level.
  - every arena has two scenes: SD_CaveVSnnn_F00 (the match against the CPU / online) and SD_CaveLVSnnn_F00 (local), naming /Game/Carrot4/Maps/
    Madori/Ddb/DDB_AI00k/DDB_AI00k_P (LVS000 / LVS001 name the other arena's APN count file: a game quirk, both names are swapped).
The build writes the changed scene copies into the mod's first map pak (same-length name swap, as newcave.write_scenes does for new caves).
Stored in hack.json 'redirects': {'CaveSP001': 'Cave101', 'DDB_AI001': 'DDB_AI004'}.
GAME-untested."""
import re
from functools import lru_cache
from . import config

GSG = 'Carrot4/Content/Carrot4/GameScene/Game/Cave'
_LV = re.compile(rb'/Game/Carrot4/Maps/Madori/(?:Cave/(Cave\d{3})/Cave\d{3}_F00/Cave\d{3}_F00_P\.|Ddb/(DDB_AI\d{3})/DDB_AI\d{3}_P\.)')


@lru_cache(maxsize=1)
def scenes():
    """{'challenges': {scene: {level, file}}, 'arenas': {DDB level: [scene files]}}"""
    root = config.LEGACY / GSG
    ch, ar = {}, {}
    for f in sorted(root.rglob('SD_Cave*_F00.uasset')):
        sc = f.name[3:-len('_F00.uasset')]
        if not re.match(r'Cave(SP|VS|LVS)\d{3}$', sc):
            continue
        m = _LV.search(f.read_bytes())
        if not m:
            continue
        rel = f.relative_to(config.LEGACY).as_posix()[:-len('.uasset')]
        if sc.startswith('CaveSP'):
            ch[sc] = {'level': m.group(1).decode(), 'file': rel}
        elif m.group(2):
            ar.setdefault(m.group(2).decode(), []).append({'scene': sc, 'file': rel})
    return {'challenges': ch, 'arenas': ar}


def check(red):
    """the stored choices are valid: CaveSPnnn -> CaveNNN, DDB_AInnn -> DDB_AInnn"""
    s = scenes()
    out = {}
    for k, v in (red or {}).items():
        if k in s['challenges'] and re.match(r'^Cave\d{3}$', str(v)) and v != s['challenges'][k]['level']:
            out[k] = v
        elif k in s['arenas'] and re.match(r'^DDB_AI\d{3}$', str(v)) and v != k:
            out[k] = v
        elif v not in (None, ''):
            raise ValueError('cannot send %s to %s' % (k, v))
    return out


def write(red, stage, log):
    """the changed scene files into stage; returns how many scenes were written"""
    s, n = scenes(), 0
    for k, v in check(red).items():
        if k in s['challenges']:
            old = s['challenges'][k]['level']
            jobs = [(s['challenges'][k]['file'], [(old.encode(), v.encode())])]
            what = 'Dandori Challenge %s (%s) now plays %s_F00' % (k, old, v)
        else:
            jobs = [(x['file'], [(a.encode(), v.encode()) for a in sorted(scenes()['arenas'])]) for x in s['arenas'][k]]
            what = 'arena %s now plays %s (%s)' % (k, v, ', '.join(x['scene'] for x in s['arenas'][k]))
        for rel, pairs in jobs:
            for ext in ('.uasset', '.uexp'):
                data = (config.LEGACY / (rel + ext)).read_bytes()
                for a, b in pairs:
                    assert len(a) == len(b)
                    data = data.replace(a, b)
                out = stage / (rel + ext)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
            n += 1
        log('  redirect: ' + what)
    return n
