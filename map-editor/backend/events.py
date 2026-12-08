"""Quest events in plain words (user 2026-10-19: "events are hard to follow since they have just a number"). A quest sends an event number
(BeginEventNames / EndEventNames: GeneratorCondition N, or waits for it: JudgeEventNames); map objects react to it (conditions QuestEvent N:
BirthCond = appears, EraseCond = disappears, WakeCond = wakes up, SleepCond = goes to sleep).

  index()            [{number, text, setBy: [{key, title, when}], users: [{map, mapName, name, cls, how}]}] sorted by number
  describe(n)        one-line plain description of event n
"""
from functools import lru_cache

from . import questdata as Q

HOW = {'BirthCond': 'appears', 'EraseCond': 'disappears', 'WakeCond': 'wakes up', 'SleepCond': 'goes to sleep'}
WHEN = {'BeginEventNames': 'starts', 'EndEventNames': 'ends', 'JudgeEventNames': 'waits for it'}


@lru_cache(maxsize=1)
def _quests():
    out = {}
    titles = {x['key']: x.get('title') for x in Q.quest_list()}
    for qid, q in Q._load_all().items():
        f = q['fields']
        for fld, when in WHEN.items():
            for pair in f.get(fld) or []:
                if isinstance(pair, (list, tuple)) and len(pair) == 2 and str(pair[0]).split('::')[-1] == 'GeneratorCondition':
                    try:
                        n = int(pair[1])
                    except (TypeError, ValueError):
                        continue
                    out.setdefault(n, []).append({'key': q['key'], 'title': titles.get(q['key']) or q['key'], 'when': when, 'area': str(f.get('AreaName') or 'None')})
    return out


@lru_cache(maxsize=1)
def index():
    from . import gameindex, library
    from .routes_v2 import _map_names
    names = _map_names(None, None, None)
    by = {}
    for n, L in _quests().items():
        by.setdefault(n, {'number': n, 'setBy': [], 'users': []})['setBy'] = L
    for key, recs in Q._map_links().items():
        if key[0] != 'event':
            continue
        n = key[1]
        e = by.setdefault(n, {'number': n, 'setBy': [], 'users': []})
        for r in recs:
            short = gameindex.short_name(r['cls'])
            e['users'].append({'map': r['map'], 'mapName': names.get(r['map'], r['map'].split('/')[-1]), 'name': library.display_name(short, gameindex.category_of(r['cls'])[0]),
                               'cls': r['cls'], 'how': HOW.get(r['when'], r['when']), 'file': r['file'], 'index': r['index']})
    out = []
    for n, e in sorted(by.items()):
        e['text'] = describe_entry(e)
        out.append(e)
    return out


def describe_entry(e):
    send = [s for s in e['setBy'] if s['when'] in ('starts', 'ends')]
    wait = [s for s in e['setBy'] if s['when'] == 'waits for it']
    parts = []
    if send:
        parts.append('sent when ' + ', '.join('"%s" %s' % (s['title'], s['when']) for s in send[:3]) + (' …' if len(send) > 3 else ''))
    else:
        parts.append('sent by the game itself (no quest sends it)')
    if e['users']:
        groups = {}
        for u in e['users']:
            groups.setdefault((u['mapName'], u['how']), []).append(u['name'])
        parts.append('then ' + '; '.join('in %s: %s %s' % (m, ', '.join(sorted(set(v))[:3]) + (' …' if len(set(v)) > 3 else ''), how) for (m, how), v in list(groups.items())[:3])
                     + (' …' if len(groups) > 3 else ''))
    if wait:
        parts.append('quests waiting for it: ' + ', '.join('"%s"' % s['title'] for s in wait[:3]))
    return 'Event %d: %s' % (e['number'], ' - '.join(parts))


def describe(n):
    for e in index():
        if e['number'] == int(n):
            return e['text']
    return 'Event %d: nothing in the game sends or uses it' % int(n)


def senders(n, map_id=None):
    """the quests that send event n; for a map: the ones of that area when the game says which (most quests do not)"""
    L = [s for s in _quests().get(int(n), []) if s['when'] in ('starts', 'ends')]
    if map_id:
        base = map_id.rstrip('/').split('/')[-1] + '_P'
        own = [s for s in L if s['area'] == base]
        if own:
            return own
    return L


def reaction_text(n, how, map_id=None):
    """'Appears when "X" ends (event 2)' for an object with a QuestEvent condition"""
    verb = {'BirthCond': 'Appears', 'EraseCond': 'Disappears', 'WakeCond': 'Wakes up', 'SleepCond': 'Goes to sleep'}.get(how, how)
    L = senders(n, map_id)
    if not L:
        return '%s on event %d (the game sends it itself)' % (verb, int(n))
    q = ' or '.join('"%s" %s' % (s['title'], s['when']) for s in L[:2]) + (' (or %d other quests)' % (len(L) - 2) if len(L) > 2 else '')
    return '%s when %s (event %d)' % (verb, q, int(n))
