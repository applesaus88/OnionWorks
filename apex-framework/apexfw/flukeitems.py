"""The Flukeweed's item list = every item and creature of the game (user 2026-11-11: "make the flukeweed hold be able to select every item or enemy in
the game"): treasures, creatures, pellets, eggs, items, mushrooms, lost items, Pikmin, + the map editor's Pikmin 3 treasures (fruit and key items, own
treasure classes GOtaP4p3*: only in a Pikmin 3 map that builds them). The first entries stay where they were (placed Flukeweeds keep their item).
Weight (count mode: the Winged Pikmin needed by default) = the game's carry weight (DT_OtakaraParameter / DT_TekiParameter CarryWeightMin; pellets
their number; else 1), at most 100. Writes enemies/flukeweed.enemy.json pull.items.
usage: python3 -m apexfw.flukeitems"""
import json, re, sys
from pathlib import Path
from .pipeline import FW, ED

KINDS = ('Treasure', 'Enemy', 'Pellet', 'Egg', 'Item', 'Mushroom', 'LostItem', 'Pikmin')
SKIP = re.compile(r'Spline|Point|Pool|Capture|Demo|PerchTakeOff|HideArea|Generic|Kitchen|LivingRoom|Dummy|Test')


def main():
    sys.path.insert(0, str(ED))
    from backend import library, gamedata as GD, config, modenemies as ME, p3lib, p3maps, treasures as TR
    import zlib
    p = FW / 'enemies/flukeweed.enemy.json'
    d = json.load(open(p))
    keep = d['pull']['items'][:13]
    items = list(keep)
    have = {i['item'] for i in items}
    names = {i['cls']: i for i in library.library()}
    teki = ME._rows(config.LEGACY / ('Carrot4/Content/' + ME.TEKI + '.uasset'))
    ota = ME._rows(config.LEGACY / 'Carrot4/Content/Carrot4/Core/GActor/DT_OtakaraParameter.uasset')

    def weight_of(cls, cat):
        m = re.search(r'/GPellet(\d+)\.', cls)
        if m:
            return int(m.group(1))
        try:
            ex = GD._exports(cls.split('.')[0][len('/Game/'):])
            dflt = next((v for k, v in ex.items() if k.startswith('Default__')), {})
            cid = (dflt.get('properties') or {}).get('CID')
            cid = cid if isinstance(cid, str) else (cid or {}).get('value') if isinstance(cid, dict) else None
        except Exception:
            cid = None
        rows = ota if cat == 'Treasure' else teki
        rp = rows.get(cid) if cid else None
        if rp is not None:
            for q in rp:
                if str(q.name) == 'CarryWeightMin':
                    v = getattr(q, 'value', None)
                    return int(getattr(v, 'value', v) or 1)
        return 1
    order = {k: i for i, k in enumerate(KINDS)}
    game = [c for c in library.library() if c.get('category') in KINDS and c['cls'].startswith('/Game/Carrot4/Placeables/')
            and not SKIP.search(c['cls'].split('.')[-1]) and '/GOtaP4' not in c['cls'] and '/GTekP4' not in c['cls'] and '/GApex' not in c['cls']]
    game.sort(key=lambda c: (order[c['category']], (c.get('name') or '').lower()))
    for c in game:
        if c['cls'] in have:
            continue
        w = max(1, min(100, weight_of(c['cls'], c['category'])))
        items.append({'name': c.get('name') or c['cls'].split('.')[-1], 'item': c['cls'], 'weight': w, 'lifeFactor': 1.0, 'kind': c['category']})
        have.add(c['cls'])
    for c in p3lib.catalog():                                # the Pikmin 3 treasures (map editor own classes, p3maps.fruit_treasure / keyitem_treasure)
        if c['kind'] == 'fruit':
            v = p3lib.fruit_values(c['id']); tid = 'p3' + re.sub(r'[^A-Za-z0-9]', '', c['id'])[:8]
        elif c['kind'] == 'keyitem' and not c['id'].startswith('test'):
            v = p3lib.keyitem_values(c['id']); tid = 'p3' + re.sub(r'[^A-Za-z0-9]', '', c['id'])[:5] + '%03d' % (zlib.crc32(c['id'].encode()) % 1000)
        else:
            continue
        if not v:
            continue
        path = TR.class_path({'id': tid})
        if path in have:
            continue
        items.append({'name': '%s (Pikmin 3)' % c['name'], 'item': path, 'weight': max(1, min(100, v['weight'])), 'lifeFactor': 1.0, 'kind': 'Pikmin 3 treasure',
                      'note': 'own treasure of the map editor: only in a Pikmin 3 map that builds it'})
        have.add(path)
    d['pull']['items'] = items
    d['pull']['itemsNote3'] = 'user 2026-11-11 ("make the flukeweed hold be able to select every item or enemy in the game"): apexfw/flukeitems.py writes this list; keep the first 13 in place'
    json.dump(d, open(p, 'w'), indent=1, ensure_ascii=False)
    print('flukeweed items:', len(items))


if __name__ == '__main__':
    main()
