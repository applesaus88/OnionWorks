"""Travel map redirects (user 2026-12-08: "have a way to replace where the game sends you on the overworld map. That way we dont have to replace a
map but just say this level spawns you to this map").

Game fact (read from the game data 2026-12-08): DT_AreaBaseCampTransition has one row per landing spot of every area (Area003_00, _01, _02 ...):
ToLevelName (the level loaded, 'Area003_P') + BaseCampId (the landing spot in it, 1..4). The travel map's area + landing spot choice names a row.
A redirect rewrites ToLevelName of every row of one game area, so choosing that area on the travel map loads another level - a game area or a
new overworld area of the mod (newarea.py, AreaNNN). The game's own area stays as it is (only the travel map no longer leads there).
Landing spots: the row keeps its BaseCampId, cut down to the number of landing spots the destination has. GAME-UNTESTED: the table is read by
reflection (no code string refers to ToLevelName), proof = picking the area on the travel map loads the other level.
"""
import re
from . import datatables as D

TABLE = 'Carrot4/GameScene/PrimaryDataAssets/DT_AreaBaseCampTransition'


def rows():
    return D._rows(TABLE)


def areas():
    """the game areas the travel map can send you to, in order: ['Area001', ...]"""
    return sorted({k.rsplit('_', 1)[0] for k in rows()} - {'Area011', 'Area500'})      # Area011: no travel map card (DT_UIMoveArea); Area500: the base


def camps(area):
    return sorted(v.get('BaseCampId', 1) for k, v in rows().items() if k.rsplit('_', 1)[0] == area)


def edits(travel: dict, new_areas: dict, log=print):
    """dataEdits for {game area: destination level id}. new_areas: {new id: the game area it is made from} (for its landing spots)"""
    out = []
    for src, dst in sorted((travel or {}).items()):
        if not dst or dst == src or src not in areas():
            continue
        base = new_areas.get(dst, dst)
        n = len(camps(base)) or 1
        for key, v in rows().items():
            if key.rsplit('_', 1)[0] != src:
                continue
            out.append({'asset': TABLE, 'row': key, 'prop': 'ToLevelName', 'value': dst + '_P', 'type': 'NameProperty'})
            cid = int(v.get('BaseCampId', 1))
            if cid > n:
                out.append({'asset': TABLE, 'row': key, 'prop': 'BaseCampId', 'value': n})
        log('  travel map: choosing %s now goes to %s%s' % (src, dst, (' (a new area made from %s)' % base) if dst in new_areas else ''))
    return out


def check(src, dst):
    if src not in areas():
        raise ValueError('%s is not on the travel map' % src)
    if dst and not re.fullmatch(r'Area\d{3}', dst):
        raise ValueError('a travel map place leads to an overworld area (AreaNNN), not %r' % dst)
