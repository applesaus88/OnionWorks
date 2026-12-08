"""Portals of a map (cave entrances, exits, holes, special portals) for the "Leads to" picker: which entrance of the destination you come out of.

  portals_of(level)  level = the destination's base name ('Cave004_F00', 'Area001') -> [{number, type, name, file, index}]
A portal's "Arrives at portal id" is the destination portal's "Portal number" (read from the PortalTrigger block).
"""
from . import gameindex, placements as PL, params as PA, ddtlayout as DL


def _map_id(level):
    base = str(level).split('/')[-1]
    for m in gameindex.list_maps():
        if m['id'].split('/')[-1] == base:
            return m['id']
    return None


PORTAL_CLS = ('DungeonExit', 'MadoriRuins', 'MadoriPoko', 'MadoriArena', 'DownPortal', 'ExtraCavePortal', 'Portal')


def own_portals(project, level):
    """the portals of the hack map that takes the slot `level` (user 2026-11-16: "when I create a new overworld or map the cave entrance and exits
    dont support it" - the list only read the game map's own portals); None when no map of the project's hack builds into that slot"""
    try:
        from . import hacks as H, project as PJ, connections as CN
        hk = H.hack_of(project) if project else None
        if not hk:
            return None
        base = str(level).split('/')[-1]
        for m in H.info(hk)['members']:
            if not m.get('slot') or (m.get('newLevel') or m['slot'].split('/')[-1]) != base:
                continue
            proj = PJ.load_json(m['name'])
            out = []
            for e in proj.get('entities', []):
                if e.get('kind') != 'game' or not any('/G' + c in (e.get('cls') or '') for c in PORTAL_CLS):
                    continue
                f = CN._fields(m['name'], e)
                if 'portalno' not in f:
                    continue
                typ = (f.get('portaltype') or {}).get('value')
                out.append({'number': f['portalno']['value'], 'type': DL.PORTAL.get(typ, typ) if isinstance(typ, int) else typ, 'name': e.get('name'), 'entity': e['id'],
                            'leadsTo': (f.get('level') or {}).get('value'), 'map': m['name']})
            return sorted(out, key=lambda x: (x['number'] if isinstance(x['number'], (int, float)) else 0))
    except Exception:
        return None
    return None


def portals_of(level, project=None):
    own = own_portals(project, level) if project else None
    if own is not None:
        return own
    mid = _map_id(level)
    if not mid:
        return []
    out, seen = [], set()
    for p in gameindex.load_placements(mid):
        try:
            s = PL.source_struct({'map': mid, 'file': p['file'], 'index': p['index']})
            b = PA.blocks_of_struct(s).get(('PortalTrigger', 'Static'))
        except Exception:
            continue
        if not b:
            continue
        r = DL.portal(b)
        f = {x['label']: x['value'] for x in (r[0] if r else [])}
        if 'Portal number' not in f:
            continue
        key = (f['Portal number'], f.get('Portal type'))
        if key in seen:
            continue
        seen.add(key)
        typ = f.get('Portal type')
        out.append({'number': f['Portal number'], 'type': DL.PORTAL.get(typ, typ) if isinstance(typ, int) else typ, 'name': p['name'], 'file': p['file'], 'index': p['index'],
                    'leadsTo': f.get('Goes to level')})
    return sorted(out, key=lambda x: x['number'])
