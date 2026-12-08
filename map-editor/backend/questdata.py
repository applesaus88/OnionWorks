"""Quest editor backend: every quest row of the game (Core/Quest/**/DT_*, 1,455 rows in ~50 tables) fully decoded, cross-linked and writable.

A quest row (QuestNpcData / QuestEtcData / QuestTutorialData ...) has:
  basics      bEnable, Type, DayType, PlaceType, PlayerType, AreaName, bParent, ParentName, UI* (texts / progress)
  starts      TriggerTypes + TriggerEventNames            (map name -> int)
  done when   JudgeEventTypes + JudgeEventNames + JudgeEventItems + JudgePoint(Type)
  on begin    BeginEventType, BeginEventNames (action -> number), BeginItems, BeginUI*, BeginDemo*, BeginQuestNames
  on end      EndEventType/Time/Priority, EndAddTourPoint, EndAddPieces, EndEventNames, EndItems, EndUI*, EndDemo*, EndRewardDemoBranch, EndQuestNames
The Map fields are TMap<FName or enum, int32>, serialised as int32 0, int32 count, (FName, int32)*; decoded and re-encoded here.
Links: ParentName (tree), quest names inside judge / begin / end lists, GeneratorCondition numbers (= QuestEvent conditions of map objects),
QuestClear / QuestActive / QuestOrder conditions of map objects (by quest name), mission texts (MainMission / SideMission / HeroMission)."""
import json, re, struct, sys, threading
from functools import lru_cache
from pathlib import Path
from . import config

if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit.uasset import Package, NameStr      # noqa: E402
from p4kit import properties as P              # noqa: E402

QDIR = 'Carrot4/Content/Carrot4/Core/Quest'
TEXT_TABLES = ('MainMission', 'SideMission', 'HeroMission')
_lock = threading.Lock()

GROUPS = [   # (label, table name pattern)
    ('Main story', r'^DT_Quest(Main_|StoryProgress|Story$|Prologue)|ContinueQuest/MainQuest'),
    ('Olimar (Shipwreck Tale)', r'Hero'),
    ('Side missions (NPC requests)', r'^DT_QuestNpc_|ContinueQuest/SubQuest'),
    ('Tutorials & guides', r'Tutorial|Briefing|Announce'),
    ('Oatchi skills', r'HappySkill'),
    ('Cutscene triggers', r'Demo'),
    ('Rescue Command Post', r'Area500'),
    ('Object generators', r'Generator'),
    ('Unlocks & game flow', r'QuestEtc|QuestUDEtc'),
    ('Other', r'.'),
]
# what the common actions do (from how the game uses them; numbers are the action's parameter)
ACTION_HELP = {
    'GeneratorCondition': 'wake / put to sleep the map objects with the condition "QuestEvent <number>"',
    'UpdateStoryProgress': 'advance the story progress counter', 'QuestStop': 'stop the quest', 'QuestSuccess': 'mark the quest as succeeded',
    'Announce': 'show an announcement', 'AnnounceUIName': 'announcement banner', 'SaveMemo': 'write a memo (save flag)', 'UnlockArea': 'unlock an area',
    'LockCaveSP': 'lock a Dandori Challenge cave', 'LockCaveVS': 'lock a Dandori Battle', 'UnlockCaveVS': 'unlock a Dandori Battle',
    'ActivateSkillHappy': 'give Oatchi a skill', 'ControlLock': 'lock controls', 'TriggerUI': 'open a UI screen', 'QuestBoardMsg': 'message on the quest board',
    'HighlightControlGuide': 'highlight a control hint', 'ActiveQuest': 'make a quest active', 'ActiveQuestName': 'make the named quest active',
    'Recreate': 're-create objects', 'DayEnd': 'end the day', 'SetTimer': 'start a timer', 'TimerStop': 'stop the timer', 'AddRescuer': 'add a rescued member',
    'SetCurrentBaseCamp': 'set the current base camp',
}


# ------------------------------------------------------------------------------------------------ decoding
def _table_files():
    root = config.LEGACY / QDIR
    return sorted(p for p in root.rglob('DT_*.uasset'))


def _tname(path: Path):
    rel = path.relative_to(config.LEGACY / QDIR)
    return str(rel.with_suffix(''))                  # e.g. DT_QuestEtc, ContinueQuest/MainQuest/DT_xxx


def _rel_asset(tname):
    return 'Carrot4/Core/Quest/' + tname


def _name(pkg, idx, num):
    return pkg.names[idx] + ('' if num == 0 else '_%d' % (num - 1))


def decode_map(pkg, raw: bytes):
    if len(raw) < 8:
        return []
    _, n = struct.unpack_from('<ii', raw, 0)
    o, out = 8, []
    for _ in range(n):
        idx, num = struct.unpack_from('<II', raw, o); o += 8
        v = struct.unpack_from('<i', raw, o)[0]; o += 4
        out.append([_name(pkg, idx, num), v])
    return out


def encode_map(pkg, items):
    b = bytearray(struct.pack('<ii', 0, len(items)))
    for k, v in items:
        idx, num = pkg.name_ref(str(k))
        b += struct.pack('<IIi', idx, num, int(v))
    return bytes(b)


def _val(pkg, q):
    v = q.value
    if q.type == 'MapProperty':
        return decode_map(pkg, bytes(v.data) if hasattr(v, 'data') else b'')
    if isinstance(v, P.NameValue):
        return str(v.text)
    if isinstance(v, P.SoftPath):
        return str(v.asset)
    if isinstance(v, P.ArrayValue):
        return [str(x.text) if isinstance(x, P.NameValue) else x for x in v.items]
    if isinstance(v, P.StructValue):
        return {str(x.name): _val(pkg, x) for x in v.props}
    if isinstance(v, (bool, int, float)):
        return v
    return None


def _field_types(pkg, row):
    out = {}
    for q in row:
        t = {'type': q.type}
        if q.type in ('EnumProperty', 'ByteProperty'):
            t['enum'] = str(q.enum_name)
        if q.type in ('ArrayProperty', 'MapProperty'):
            t['inner'] = str(q.inner_type)
        out[str(q.name)] = t
    return out


@lru_cache(maxsize=1)
def _load_all():
    """{qid: {table, key, struct, fields, types}} with qid = table + ':' + key"""
    out = {}
    for f in _table_files():
        try:
            pkg = Package.load(f).parse_exports()
        except Exception:
            continue
        body = pkg.exports[0]['body']
        rows = getattr(body, 'rows', None)
        if not rows:
            continue
        tname = _tname(f)
        for key, row in rows:
            if not isinstance(row, list):
                continue
            fields = {str(q.name): _val(pkg, q) for q in row}
            if 'bEnable' not in fields:                 # the quest list table and other non-quest tables
                continue
            out[tname + ':' + str(key)] = {'table': tname, 'key': str(key), 'fields': fields, 'types': _field_types(pkg, row)}
    return out


@lru_cache(maxsize=1)
def _texts():
    from . import texts
    out = {}
    for tb in TEXT_TABLES:
        try:
            for e in texts.entries(tb, '', 100000):
                out.setdefault(e['key'], (tb, e['text']))
        except Exception:
            pass
    return out


@lru_cache(maxsize=1)
def _map_links():
    """map objects that depend on quests: {('name', quest) | ('event', n): [{map, file, cls, cond}]}"""
    from . import gameindex
    out = {}
    for m in gameindex.list_maps():
        mdir = config.MAPS_ROOT / m['id'] / 'ActorPlacementInfo'
        for f in sorted(mdir.glob('AP_*.uasset.json')):
            try:
                d = json.load(open(f))
            except Exception:
                continue
            for e in d['exports']:
                for i, g in enumerate((e.get('properties') or {}).get('ActorGeneratorList') or []):
                    for holder, fld in (('RebirthInfo', 'BirthCond'), ('RebirthInfo', 'EraseCond'), ('GenerateInfo', 'WakeCond'), ('GenerateInfo', 'SleepCond')):
                        for c in (g.get(holder) or {}).get(fld) or []:
                            cond = str(c.get('Condition', '')).split('::')[-1]
                            rec = {'map': m['id'], 'file': f.name.replace('.uasset.json', ''), 'index': i, 'cls': g['SoftRefActorClass']['soft'], 'when': fld, 'cond': cond}
                            if cond.startswith('Quest') and cond != 'QuestEvent' and c.get('CondName') not in (None, 'None'):
                                out.setdefault(('name', c['CondName']), []).append(rec)
                            if cond == 'QuestEvent':
                                out.setdefault(('event', int(c.get('CondInt') or 0)), []).append(rec)
    return out


def group_of(table):
    for label, rx in GROUPS:
        if re.search(rx, table):
            return label
    return 'Other'


def _title(q):
    T = _texts()
    f = q['fields']
    for k in (q['key'], f.get('UIPurposeMsg'), q['key'] + '_Purpose'):
        if k and k != 'None' and k in T:
            return re.sub(r'\[[^\]]*\]', '', T[k][1]).strip()
    return None


def quest_list():
    Q = _load_all()
    out = []
    for qid, q in Q.items():
        f = q['fields']
        out.append({'id': qid, 'table': q['table'], 'key': q['key'], 'group': group_of(q['table']), 'title': _title(q), 'enabled': f.get('bEnable'),
                    'type': str(f.get('Type', '')).split('::')[-1], 'parent': f.get('ParentName'), 'isParent': f.get('bParent')})
    out.sort(key=lambda x: (x['group'], x['table'], x['key']))
    return out


def _refs_to(key):
    """quests that mention this quest name (judge / begin / end lists, parent, reward trigger)"""
    out = []
    for qid, q in _load_all().items():
        f = q['fields']
        why = []
        if f.get('ParentName') == key:
            why.append('child')
        if any(n == key for n, _ in (f.get('JudgeEventNames') or [])):
            why.append('waits for it')
        if key in (f.get('BeginQuestNames') or []) or key in (f.get('EndQuestNames') or []):
            why.append('starts / ends it')
        if any(n == key for n, _ in (f.get('EndEventNames') or []) + (f.get('BeginEventNames') or [])):
            why.append('action')
        if f.get('UIRewardShowTriggerQuest') == key:
            why.append('reward display')
        if why:
            out.append({'id': qid, 'key': q['key'], 'why': why})
    return out


def detail(qid):
    from . import gamedata, library, gameindex
    Q = _load_all()
    q = Q[qid]
    f = q['fields']
    T = _texts()
    keys = {q['key'], q['key'] + '_Info', q['key'] + '_Purpose', q['key'] + '_End'}
    for k in ('UIInfoMsg', 'UIPurposeMsg', 'UIEndInfoMsg', 'UIRewardMsg'):
        if f.get(k) and f[k] != 'None':
            keys.add(f[k])
    texts = [{'key': k, 'table': T[k][0], 'text': T[k][1]} for k in sorted(keys) if k in T]
    enums = {}
    for name, t in q['types'].items():
        en = t.get('enum') if t.get('enum') not in (None, 'None') else (t.get('inner') if t['type'] in ('ArrayProperty',) else None)
    for nm in ('EQuestType', 'EQuestDayType', 'EQuestPlaceType', 'EQuestPlayerType', 'EQuestTriggerType', 'EQuestJudgeEventType', 'EQuestJudgePointType',
               'EQuestEventType', 'EDemoFlagType', 'EQuestUIProgressType', 'EItemTypeIDEditor'):
        enums[nm] = gamedata._enum_values(nm)
    ML = _map_links()
    objs = []
    for rec in ML.get(('name', q['key']), []):
        objs.append(dict(rec, link='by name'))
    for nm, v in (f.get('EndEventNames') or []) + (f.get('BeginEventNames') or []):
        if nm == 'GeneratorCondition':
            for rec in ML.get(('event', v), []):
                objs.append(dict(rec, link='event %d' % v))
    names = {}
    for o in objs:
        it = library.lookup(o['cls'])
        o['name'] = it['name'] if it else gameindex.short_name(o['cls'])
    children = [x for x in _refs_to(q['key'])]
    return {'id': qid, 'table': q['table'], 'key': q['key'], 'group': group_of(q['table']), 'title': _title(q), 'fields': f, 'types': q['types'],
            'texts': texts, 'enums': enums, 'objects': objs[:400], 'refs': children, 'actionHelp': ACTION_HELP,
            'questKeys': sorted({x['key'] for x in Q.values()})}


@lru_cache(maxsize=1)
def vocab():
    """every action / judge / trigger name the game uses in each map field (for suggestions)"""
    out = {}
    for q in _load_all().values():
        for fld, v in q['fields'].items():
            if isinstance(v, list) and v and isinstance(v[0], list):
                s = out.setdefault(fld, {})
                for n, _ in v:
                    s[n] = s.get(n, 0) + 1
    return {k: sorted(v, key=lambda n: -v[n]) for k, v in out.items()}


# ------------------------------------------------------------------------------------------------ writing
def _to_prop_value(pkg, q, value):
    t = q.type
    if t == 'MapProperty':
        return P.Raw(encode_map(pkg, value))
    if t in ('EnumProperty', 'NameProperty') or (t == 'ByteProperty' and isinstance(q.value, P.NameValue)):
        return P.NameValue(str(value))
    if t == 'BoolProperty':
        return bool(value)
    if t == 'IntProperty':
        return int(value)
    if t == 'FloatProperty':
        return float(value)
    if t == 'SoftObjectProperty':
        return P.SoftPath(str(value) if value else 'None', '')
    if t == 'ArrayProperty':
        if q.inner_type in ('EnumProperty', 'NameProperty'):
            return P.ArrayValue([P.NameValue(str(x)) for x in value], q.value.inner if hasattr(q.value, 'inner') else None)
        raise ValueError('array of %s not editable' % q.inner_type)
    raise ValueError('field type %s not editable' % t)


def _set_field(pkg, row, field, value):
    path = field.split('.')
    props = row
    for part in path[:-1]:
        q = next((x for x in props if str(x.name) == part), None)
        if q is None or not isinstance(q.value, P.StructValue):
            raise KeyError(field)
        props = q.value.props
    q = next((x for x in props if str(x.name) == path[-1]), None)
    if q is None:
        raise KeyError(field)
    if q.type == 'ArrayProperty':
        q.value.items = _to_prop_value(pkg, q, value).items
    else:
        q.value = _to_prop_value(pkg, q, value)


def apply(proj, stage: Path, log):
    """project questEdits [{table, key, field, value}] and questNew [{table, key, from}] -> edited quest tables in the stage"""
    edits = proj.get('questEdits') or []
    news = proj.get('questNew') or []
    if not edits and not news:
        return {}
    from .placements import clone
    tables = sorted({e['table'] for e in edits} | {n['table'] for n in news})
    done = 0
    for tname in tables:
        rel = QDIR + '/' + tname + '.uasset'
        out = stage / rel
        src = out if out.exists() else config.LEGACY / rel
        pkg = Package.load(src).parse_exports()
        body = pkg.exports[0]['body']
        for n in [x for x in news if x['table'] == tname]:
            if any(str(k) == n['key'] for k, _ in body.rows):
                continue
            base = next((r for k, r in body.rows if str(k) == n['from']), None)
            if base is None:
                log('  new quest %s skipped: no row %s to copy' % (n['key'], n['from'])); continue
            pkg.name_ref(n['key'])
            body.rows.append((n['key'], clone(base)))
            log('  new quest %s (copy of %s) in %s' % (n['key'], n['from'], tname)); done += 1
        for e in [x for x in edits if x['table'] == tname]:
            row = next((r for k, r in body.rows if str(k) == e['key']), None)
            if row is None:
                log('  quest edit skipped: no quest %s in %s' % (e['key'], tname)); continue
            try:
                _set_field(pkg, row, e['field'], e['value']); done += 1
            except (KeyError, ValueError) as ex:
                log('  quest edit skipped (%s.%s): %s' % (e['key'], e['field'], ex))
        out.parent.mkdir(parents=True, exist_ok=True)
        pkg.save(out)
        log('  %s: saved' % tname)
    return {'tables': len(tables), 'changes': done}


def reload():
    _load_all.cache_clear(); vocab.cache_clear()
