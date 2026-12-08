"""Apex creatures in the Enemies window: their tuning values (the definition file apex-framework/enemies/<id>.enemy.json) as a form.

User 2026-10-18: "I can edit the mods for the editor. Since they are mine mods" - a value typed into the form is the user's choice, so it is
written with the source user:<date> "<that quote>" (apexfw/sources.py accepts it). The approval stamp is renewed only when the creature was
fully approved before the edit (then the only change is the user's own values); otherwise the gate keeps reporting what was already open.

  form(id)                  {id, name, status, sections: [{key, label, note, fields: [{key, label, value, type, source, problem, editable}]}], texts}
  save(id, edits, texts)    edits [{key, value}], texts {name, scientific, family, description} -> form(id); the old file is backed up first
"""
import datetime, json, re, shutil, sys
from pathlib import Path

from . import config

FW = config.KIT / 'apex-framework'
DEFS = FW / 'enemies'                    # tests point this (and BACKUPS) at a temporary copy
BACKUPS = config.BACKUPS / 'apex-definitions'
QUOTE = 'I can edit the mods for the editor. Since they are mine mods'
QUOTE_DATE = '2026-10-18'
LABELS = {'params': 'Stats', 'body': 'Body', 'walk': 'Movement', 'bite': 'Bite (attack)', 'habitat': 'Where it lives', 'death': 'Death',
          'light': 'Light', 'float': 'Floating', 'pull': 'Pulling', 'bulb': 'Bulb', 'eyelid': 'Eyes', 'circuit': 'Circuit',
          'materials': 'Materials', 'audio': 'Sound', 'classEdits': 'Class settings', 'source': 'Source model'}
NICE = {'MaxLife': 'Max life', 'RockHits': 'Rock Pikmin hits to kill', 'Poko': 'Pokos', 'Kira': 'Sparklium', 'walkSpeed': 'Walk speed',
        'caveOnly': 'Caves only', 'radius': 'Radius', 'height': 'Height', 'angle': 'Angle (°)', 'damage': 'Damage', 'vaporize': 'Vanishes (no body)',
        'effectScale': 'Effect size', 'escapeSpeed': 'Escape speed (× walk)', 'escapeAngle': 'Escape angle (°)', 'glowRadius': 'Glow radius',
        'maxRadius': 'Max light radius', 'scanSec': 'Light scan interval (s)', 'threshold': 'Light threshold', 'maxLevel': 'Max light level',
        'intervalFrames': 'Interval (frames)', 'intervalRnd': 'Interval random (frames)', 'escapeFrames': 'Escape time (frames)', 'calmFrames': 'Calm-down time (frames)'}


def _sr():
    if str(FW) not in sys.path:
        sys.path.insert(0, str(FW))
    from apexfw import sources
    return sources


def _path(eid):
    p = DEFS / ('%s.enemy.json' % eid)
    if not re.fullmatch(r'[a-z0-9_]+', eid or '') or not p.exists():
        raise KeyError('no Apex creature ' + str(eid))
    return p


def _label(key):
    if key.startswith('classEdits:'):
        parts = [x for x in key.split(':', 1)[1].split('.') if x and x != 'Default']
        return ' › '.join(re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', x) for x in parts[-2:]) or key
    last = key.split(':')[-1].split('.')[-1]
    if last in NICE:
        return NICE[last]
    return re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', last).replace('_', ' ').capitalize()


def _type(v):
    if isinstance(v, bool):
        return 'bool'
    if isinstance(v, int):
        return 'int'
    if isinstance(v, float):
        return 'float'
    if isinstance(v, list):
        return 'list'
    return 'str'


def _status(SR, d):
    pr = SR.problems(d)
    ap = d.get('approved') or {}
    if d.get('signedOff'):
        st = 'signed off: builds always run'
    elif d.get('sourceRule') == 'legacy':
        st = 'made before the source rule: builds always run'
    elif not pr:
        st = 'every value has a source and is approved (%s)' % ap.get('date')
    else:
        st = '%d open point(s): the build stops until they are fixed' % len(pr)
    return {'text': st, 'open': pr, 'blocks': bool(pr) and not SR.exempt(d)}


def form(eid):
    SR = _sr()
    d = json.loads(_path(eid).read_text())
    secs = {}
    for key, value, src, prob in SR.table(d):
        if value is None:
            continue
        sec = key.split(':')[0] if key.startswith('classEdits:') else key.split('.')[0]
        t = _type(value)
        editable = t in ('bool', 'int', 'float') or (t == 'list' and all(isinstance(x, (int, float)) for x in value))
        s = secs.setdefault(sec, {'key': sec, 'label': LABELS.get(sec, sec), 'note': ((d.get(sec) or {}).get('note') if isinstance(d.get(sec), dict) else '') or '', 'fields': []})
        s['fields'].append({'key': key, 'label': _label(key), 'value': value, 'type': t, 'source': src or '', 'problem': prob or '',
                            'editable': editable, 'user': bool(src and src.startswith('user:'))})
    order = list(LABELS)
    sections = sorted(secs.values(), key=lambda s: order.index(s['key']) if s['key'] in order else 99)
    pk = d.get('piklopedia') or {}
    return {'id': d['id'], 'name': d.get('name') or d['id'], 'host': (d.get('host') or {}).get('class'), 'status': _status(SR, d), 'sections': sections,
            'texts': {'name': pk.get('name', d.get('name', '')), 'scientific': pk.get('scientific', ''), 'family': pk.get('family', ''), 'description': pk.get('description', '')},
            'hasPiklopedia': 'piklopedia' in d, 'file': str(_path(eid))}


def _cast(old, v):
    if isinstance(old, bool):
        return bool(v)
    if isinstance(old, int):
        f = float(v)
        return int(f) if f == int(f) else f
    if isinstance(old, float):
        return float(v)
    if isinstance(old, list):
        if not isinstance(v, list) or len(v) != len(old):
            raise ValueError('a list of %d numbers is needed' % len(old))
        return [_cast(o, x) for o, x in zip(old, v)]
    raise ValueError('this value is not editable here')


def _set(raw, SR, key, value):
    if key.startswith('classEdits:'):
        for o in raw.get('classEdits') or []:
            if key in SR.required({'classEdits': [o]}):
                o['value'] = _cast(o.get('value'), value)
                return o['value']
        raise KeyError(key)
    parts = key.split('.')
    if parts[0] == 'materials':                              # materials.<name with dots?>.<prop>: the name is everything between
        node = raw['materials']['.'.join(parts[1:-1])]
        node[parts[-1]] = _cast(node[parts[-1]], value)
        return node[parts[-1]]
    node = raw
    for p in parts[:-1]:
        node = node[p]
    node[parts[-1]] = _cast(node[parts[-1]], value)
    return node[parts[-1]]


def save(eid, edits=None, texts=None):
    SR = _sr()
    p = _path(eid)
    raw = json.loads(p.read_text())
    was_clean = not SR.problems(raw)
    req = SR.required(raw)
    BACKUPS.mkdir(parents=True, exist_ok=True)
    shutil.copy2(p, BACKUPS / ('%s.%s.enemy.json' % (eid, datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))))
    changed = []
    for ed in edits or []:
        k = ed['key']
        if k not in req:
            raise KeyError('not a value of %s: %s' % (eid, k))
        if req[k] == ed['value']:
            continue
        new = _set(raw, SR, k, ed['value'])
        raw.setdefault('sources', {})[k] = 'user:%s "%s"' % (QUOTE_DATE, QUOTE)
        changed.append(k)
    if texts:
        pk = raw.setdefault('piklopedia', {})
        for k in ('name', 'scientific', 'family', 'description'):
            if k in texts and isinstance(texts[k], str):
                pk[k] = texts[k]
        if texts.get('name'):
            raw['name'] = texts['name']
    if changed and was_clean and not [x for x in SR.problems(raw) if not x.startswith('values / sources / behaviours changed')]:
        raw['approved'] = {'date': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'), 'hash': SR.approval_hash(raw),
                           'by': 'map editor: the user edited %s' % ', '.join(changed)}
    p.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + '\n')
    out = form(eid)
    out['changed'] = changed
    return out
