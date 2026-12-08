"""Things that hold a treasure (user 2026-12-08: "The no treasures check should also check if enemies hold a treasure. Also make a highlighter that
shows all enemies that drop a treasure. Dont highlight them if they drop nothing or only drop raw materials. Do the highlight also other things that
drop a treasure"): every object whose drop list or contents slots name a treasure class (GOta*, incl. the Shipwreck Tale ship parts GOtaHeroParts*).
Raw material (GPiecePick), nectar, pellets, enemies ... do not count. Sources, the same the build writes:
  - the drop list: the object's own edited list (props.drops) or the game's list in its placement (params.drops_of)
  - the contents slots: the class paths in its AI block (placefx.class_slots) with the edited slots (props.contents) on top;
    a placed object of yours starts from the class's game template slots (placefx.slots_for_class)
"""
import re
from . import params, placefx as PX, placements as PL, project as P

TREASURE = re.compile(r'/GOta[A-Z][A-Za-z0-9]*\.')


def _short(cls):
    return cls.split('/')[-1].split('.')[0]


def holders(name):
    pj = P.load_json(name)
    out = []
    for e in pj.get('entities') or []:
        cls = e.get('cls') or ''
        if TREASURE.search(cls) or e.get('kind') not in ('game', None):
            continue                                       # a treasure itself is no holder; markers / meshes hold nothing
        pr = e.get('props') or {}
        found = []
        drops = pr.get('drops') if isinstance(pr.get('drops'), list) else None
        if drops is None:
            try:
                drops = params.drops_of(pj, e)
            except Exception:
                drops = None
        for d in drops or []:
            if TREASURE.search(d.get('cls') or '') and (d.get('max') or 0) > 0 and (d.get('chance') or 0) > 0:
                found.append(_short(d['cls']))
        try:
            if pr.get('_source'):
                slots = [p for _, p in PX.class_slots(PL.source_struct(pr['_source'], pj))]
            else:
                slots = [s['cls'] for s in PX.slots_for_class(cls)]
        except Exception:
            slots = []
        for i, c in (pr.get('contents') or {}).items():
            i = int(i)
            if i < len(slots):
                slots[i] = c
        found += [_short(c) for c in slots if TREASURE.search(c or '')]
        if found:
            out.append({'id': e['id'], 'name': e.get('name') or _short(cls), 'category': e.get('category'), 'treasures': sorted(set(found))})
    return out
