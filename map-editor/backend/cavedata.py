"""Caves window backend: every cave (Cave000 ...) with its overworld area, floors (map + scene file), names and the rows of the cave
and floor tables (UI info, item panel, music, drone camera, radar texture, treasure collect ranks, Olimar's special caves, Dandori lists)."""
import json, re
from functools import lru_cache
from . import config, gameindex

TABLES = [  # (table, key kind, label)
    ('Carrot4/Core/Cave/DT_UICaveInfo', 'cave', 'Cave info (rules, unlock, recommended Pikmin, timer, darkness)'),
    ('Carrot4/Core/UI/DT_UICaveInfoItem_2048_512_Table', 'cave', 'Cave info panel'),
    ('Carrot4/Core/Audio/DT_CaveSoundInfo', 'floor', 'Music & sound'),
    ('Carrot4/Core/Camera/Parameter/DT_DroneBaseCoodinate', 'floor', 'Drone camera'),
    ('Carrot4/Core/UI/DT_UIRadarTextureParameter', 'floor', 'Radar map picture'),
    ('Carrot4/Core/Cave/CaveOtakaraCollectRankTable', 'floor_P', 'Treasure collection ranks (gold / silver / copper)'),
    ('Carrot4/Core/Cave/DT_ExtraCaveThemeTable', 'floor', "Olimar's special floor theme"),
]


@lru_cache(maxsize=1)
def _scene_area():
    """cave id -> overworld area of its scene folder (CaveArea001 ...)"""
    out = {}
    root = config.ASSETS_JSON / 'Carrot4/Content/Carrot4/GameScene/Game/Cave'
    for f in root.rglob('SD_Cave*.uasset.json'):
        m = re.search(r'/(CaveArea\w+)/', f.as_posix())
        cid = re.match(r'SD_(Cave\w+?)(_F\d+)?\.uasset', f.name)
        if m and cid:
            out.setdefault(cid.group(1), m.group(1).replace('CaveArea', 'Area'))
    return out


def caves():
    from .routes_v2 import _map_names
    names = _map_names(None, None, None)
    by = {}
    for m in gameindex.list_maps():
        if m['kind'] != 'cave':
            continue
        base = m['id'].split('/')[-1]
        cid = base.split('_')[0]
        c = by.setdefault(cid, {'id': cid, 'floors': [], 'area': _scene_area().get(cid)})
        c['floors'].append({'map': m['id'], 'floor': base, 'name': names.get(m['id'], base)})
    out = []
    for cid, c in sorted(by.items()):
        c['floors'].sort(key=lambda f: f['floor'])
        c['name'] = re.sub(r' - (floor \d+|\w+ Story: .*)$', '', c['floors'][0]['name']) if c['floors'] else cid      # the Trial of the Sage Leaf names its floors '1st Story: ...'
        areas = {m['id'].split('/')[-1]: v for m in gameindex.list_maps() for v in [names.get(m['id'])] if m['kind'] == 'area'}
        c['areaName'] = areas.get(c['area'] or '', c['area'] or 'Dandori Challenges & special caves')
        out.append(c)
    return out


def detail(cid):
    from . import datatables as DT, enemydata as ED, texts
    c = next(x for x in caves() if x['id'] == cid)
    rows = []
    for t, kind, label in TABLES:
        try:
            keys = set(DT.rows(t))
        except Exception:
            continue
        want = [cid] if kind == 'cave' else [f['floor'] for f in c['floors']] if kind == 'floor' else [f['floor'] + '_P' for f in c['floors']]
        for k in want:
            if k in keys:
                v = ED.row_view(t, k)
                v['label'] = label + ('' if kind == 'cave' else ' · ' + k.replace('_P', ''))
                rows.append(v)
    txt = []
    for tb in ('MapName', 'MapName_RadarMap'):
        for k in (cid, cid + '_F00_P'):
            e = next((x for x in texts.entries(tb, k, 20) if x['key'] == k), None)
            if e:
                txt.append({'table': tb, 'key': k, 'text': e['text'], 'label': 'Name' if tb == 'MapName' else 'Radar map name'})
    return dict(c, tables=rows, texts=txt)
