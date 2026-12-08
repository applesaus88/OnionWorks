"""Messages (user 2026-11-16: "have dialogue triggered when a captain enters ... a box or a specific enemy or treasure ... or a bridge, box, wall,
sprinkler gets completed, or an enemy or treasure gets found for the first time ... fully customisable for a 12 year old"): one card per message in
the Messages tab; the build turns each card into the game's own pieces (all read from the game files, the same way the game's own messages work):

  - the text: a new line in the WaveMain text table ([Npc:Icon chara=..] speaker portrait, [Npc:Motion name=..] gesture, pages = [System:PageBreak ])
  - a message row in DT_UIFaceMessageInfo (copy of Quest_AnnounceTrigger_MapOpenArea001_00: ContentsFileName WaveMain, LabelName = the line,
    bOnceOnly) + its DT_AnnouncePriority row
  - a quest in DT_QuestAnnounceTrigger (copy of Quest_AnnounceTrigger_DiePanModoki): AreaName = this level, TriggerTypes OnFirstGame (once per save)
    or OnCreate (every visit), the 'done when' check of the card, EndEventNames Announce -> the game shows the row named <quest>_00
  - 'walks into an area': a GQuestAreaBox placed in the level; its DemoTrigger names the quest (QuestNames), like the game's own area messages
    (Area001 GQuestAreaBox -> Quest_AnnounceTrigger_MapOpenArea001); its trigger box = the box object's place / turn / size

proj['messages'] = [{id, when: {type, cid, kind, seconds, count, hurt, item, npc, after, box}, speaker, mood, pages: [text], often: 'once'|'always'}]
prepare(proj) adds the texts / quest rows / table rows / box settings to a COPY of the project before the build runs its normal steps."""
import copy
import math
import re

TEXT_TABLE = 'WaveMain'
QUEST_TABLE = 'DT_QuestAnnounceTrigger'
QUEST_TPL = 'Quest_AnnounceTrigger_DiePanModoki'
AREA_QUEST_TPL = 'Quest_AnnounceTrigger_MapOpenArea001'
FACE = 'Carrot4/Core/UI/DT_UIFaceMessageInfo'
PRIO = 'Carrot4/Core/UI/DT_AnnouncePriority'
ROW_TPL = 'Quest_AnnounceTrigger_MapOpenArea001_00'
AREA_BOX = '/Game/Carrot4/Placeables/Gimmicks/QuestAreaBox/GQuestAreaBox.GQuestAreaBox_C'
LINE = 44          # characters per line in the game's message box (WaveMain/Tutorial/EXCave: p95 43, max 48)
LINES = 2          # lines per page (every game message page has 1 or 2)

# the 'done when' checks: (game judge type, how its parameters are written) - every one is used by the game's own quests
WHEN = {
    'area':      ('None', None),                        # the area box finishes it
    'start':     ('Timer', 'seconds'),                  # level start = after 1 second
    'seconds':   ('Timer', 'seconds'),
    'carryHome': ('SuckDone', 'cid'),
    'carryStart': ('StartCarry', 'cid'),
    'beat':      ('BeatEnemy', 'cid'),
    'complete':  ('CompleteObject', 'cid'),
    'foundEnemy': ('AddGenseiZukan', 'cid'),
    'foundTreasure': ('AddOtakaraZukan', 'cid'),
    'hurt':      ('PikminDamage', 'hurt'),
    'deaths':    ('DeadPikminNum', 'count'),
    'item':      ('UseItem', 'item'),
    'talk':      ('TalkNpc', 'npc'),
    'after':     ('QuestEndOr', 'after'),
}
HURT = {'fire': 'Fire', 'ice': 'Freeze', 'electric': 'Denki'}


def _safe(s):
    return re.sub(r'[^A-Za-z0-9]+', '_', str(s)).strip('_')[:40] or 'x'


def quest_key(proj, m):
    return 'Mod_%s_%s' % (_safe(proj.get('name') or 'map'), _safe(m['id']))


def wrap(text):
    """the game's box: lines of at most LINE characters, LINES lines per page; returns [page lines]"""
    out = []
    for para in str(text).replace('\r', '').split('\n\n'):
        words, lines, cur = para.replace('\n', ' ').split(), [], ''
        for w in words:
            if len(cur) + len(w) + (1 if cur else 0) > LINE and cur:
                lines.append(cur); cur = w
            else:
                cur = (cur + ' ' + w) if cur else w
        if cur:
            lines.append(cur)
        for i in range(0, len(lines), LINES):
            out.append(lines[i:i + LINES])
    return out or [['']]


def line_text(m):
    """the full game line: speaker portrait + gesture, then the pages ('\\n' inside a page, page breaks between)"""
    head = '[Npc:Icon chara="%s"/]' % (m.get('speaker') or 'Normal01')
    mood = m.get('mood')
    pages = []
    for p in m.get('pages') or ['']:
        for pg in wrap(p):
            pages.append(('[Npc:Motion name="%s"/]' % mood if mood else '') + '\n'.join(pg))
    return head + '[System:PageBreak ]'.join(pages)


def _level_area_name(proj):
    from . import levelrules
    slot = (proj.get('slot') or {}).get('map')
    if not slot:
        return 'None'
    lv, _ = levelrules.level_ident(proj, slot)
    return lv + '_P'


def _yaw_quat(yaw):
    a = math.radians(yaw or 0) / 2
    return [0.0, 0.0, math.sin(a), math.cos(a)]


def prepare(proj, log=lambda m: None):
    """a copy of the project with every message turned into texts, quest rows, table rows and area-box settings (None when it has no messages)"""
    msgs = [m for m in proj.get('messages') or [] if m.get('pages')]
    if not msgs:
        return None
    P = copy.deepcopy(proj)
    P.setdefault('texts', []); P.setdefault('questNew', []); P.setdefault('questEdits', []); P.setdefault('dataEdits', [])
    area = _level_area_name(P)
    keys = {m['id']: quest_key(P, m) for m in msgs}
    ents = {e['id']: e for e in P.get('entities', [])}
    n_box = 0
    for m in msgs:
        q = keys[m['id']]
        when = m.get('when') or {'type': 'start'}
        typ = when.get('type') or 'start'
        judge, par = WHEN.get(typ, WHEN['start'])
        once = (m.get('often') or 'once') == 'once'
        text_key = q + '_00_P00'
        # the text (English US + UK through the normal text step)
        P['texts'] = [t for t in P['texts'] if not (t['table'] == TEXT_TABLE and t['key'] == text_key)] + [{'table': TEXT_TABLE, 'key': text_key, 'text': line_text(m)}]
        # the message row the quest's Announce shows (<quest>_00) and its priority row
        row = q + '_00'
        P['dataEdits'] += [{'asset': FACE, 'addRow': row, 'from': ROW_TPL}, {'asset': PRIO, 'addRow': row, 'from': ROW_TPL},
                           {'asset': FACE, 'row': row, 'prop': 'LabelName', 'value': [text_key]},
                           {'asset': FACE, 'row': row, 'prop': 'bOnceOnly', 'value': bool(once)},
                           {'asset': FACE, 'row': row, 'prop': 'RegistMemoName', 'value': ''},
                           # the template row only plays while Quest_AnnounceTrigger_MapOpenCave001 is NOT cleared (= the first hours of a save) and
                           # only in Story + Night (EnableGameMode 67 = 64 | Story 1 | Night 2): clear the list, allow every mode (127, as 13 game rows)
                           {'asset': FACE, 'row': row, 'prop': 'QuestNotClearedList', 'value': []},
                           {'asset': FACE, 'row': row, 'prop': 'QuestClearList', 'value': []},
                           {'asset': FACE, 'row': row, 'prop': 'EnableGameMode', 'value': 127}]
        # the quest
        tpl = AREA_QUEST_TPL if typ == 'area' else QUEST_TPL
        P['questNew'].append({'table': QUEST_TABLE, 'key': q, 'from': tpl})
        qe = lambda f, v: P['questEdits'].append({'table': QUEST_TABLE, 'key': q, 'field': f, 'value': v})
        qe('AreaName', area)
        qe('TriggerTypes', ['EQuestTriggerType::' + ('OnFirstGame' if once else 'OnCreate')])
        qe('JudgeEventTypes', ['EQuestJudgeEventType::' + judge])
        qe('JudgePointType', 'EQuestJudgePointType::TotalPoint')
        names, items, point = [], [], 1
        if par == 'seconds':
            names, point = [['Second', 0]], max(1, int(when.get('seconds') or 1))
        elif par == 'cid':
            names, point = [[str(when.get('cid') or 'None'), 0]], max(1, int(when.get('count') or 1))
        elif par == 'hurt':
            names = [[HURT.get(when.get('hurt') or 'fire', 'Fire'), 0]]
        elif par == 'count':
            point = max(1, int(when.get('count') or 1))
        elif par == 'item':
            items = [['EItemTypeIDEditor::' + str(when.get('item') or 'Bomb'), 0]]
        elif par == 'npc':
            names = [[str(when.get('npc') or 'SV000'), 0]]
        elif par == 'after':
            prev = keys.get(when.get('after'))
            if not prev:
                log('  message %s: the message it comes after is missing - it shows when the level starts' % m['id'])
                judge, names, point = 'Timer', [['Second', 0]], 1
                P['questEdits'] = [x for x in P['questEdits'] if not (x['key'] == q and x['field'] == 'JudgeEventTypes')]
                qe('JudgeEventTypes', ['EQuestJudgeEventType::Timer'])
            else:
                names = [[prev, 0]]
        if typ == 'area':
            point = 0
        qe('JudgeEventNames', names)
        qe('JudgeEventItems', items)
        qe('JudgePoint', point)
        qe('EndEventNames', [['Announce', 0]])
        qe('EndQuestNames', [])
        # the area box: its DemoTrigger names this quest; its box = the object's place, turn and size (the game keeps it in world space)
        if typ == 'area':
            e = ents.get(when.get('box'))
            if not e:
                log('  WARNING: message "%s" waits for an area box that is not in the level any more' % (m.get('pages') or [''])[0][:30]); continue
            e['props'] = dict(e.get('props') or {})
            e['props']['_msgQuest'] = q
            e['props']['_msgOnce'] = once
            try:
                be = area_box_edits(P.get('name'), e)
                e['props']['blobEdits'] = [x for x in (e['props'].get('blobEdits') or []) if x.get('sec') != 'DemoTrigger'] + be
                n_box += 1
            except Exception as ex:
                log('  WARNING: area box of message %s not set up (%s)' % (m['id'], ex))
    log('  messages: %d (%d with an area box)' % (len(msgs), n_box))
    return P


def area_box_edits(project, e):
    """the typed setting edits that point a placed GQuestAreaBox at its message quest and give its trigger box the object's place / turn / size"""
    from . import params as PA
    q = (e.get('props') or {}).get('_msgQuest')
    if not q:
        return []
    d = PA.describe(project, dict(e, props={k: v for k, v in (e.get('props') or {}).items() if k != 'blobEdits'}))
    blk = next((b for b in d['blocks'] if b['sec'] == 'DemoTrigger' and b['part'] == 'Static'), None)
    if not blk:
        return []
    F = blk['fields']
    name = next((f for f in F if f['type'] == 'str' and f['value'] not in ('None', '') and f['off'] > 60), None)
    head = next((f for f in F if f['off'] == 0 and f['type'] == 'i32'), None)
    out = []
    if name:
        out.append({'sec': 'DemoTrigger', 'part': 'Static', 'off': name['off'], 'type': 'str', 'old': name['old'], 'value': q})
    if head:   # DemoType Quest (3) + 'discarded after use' (byte 1) for a message that shows once
        once = (e.get('props') or {}).get('_msgOnce', True)
        out.append({'sec': 'DemoTrigger', 'part': 'Static', 'off': 0, 'type': 'i32', 'old': head['old'], 'value': 3 | (256 if once else 0)})
    # the trigger box: the 13 floats after the name lists (quat x y z w, position, scale, half size) - found as the last 13 four-byte fields
    tail = [f for f in F if f['type'] in ('f32', 'i32') and f['off'] >= (name['off'] + name['len'] if name else 0)][-13:]
    if len(tail) == 13:
        sc = e.get('scale') or [1, 1, 1]
        half = (e.get('props') or {}).get('boxHalf') or [150.0, 150.0, 150.0]
        vals = _yaw_quat(e.get('yaw')) + [float(v) for v in e['pos']] + [1.0, 1.0, 1.0] + [float(half[i]) * float(sc[i] or 1) for i in range(3)]
        for f, v in zip(tail, vals):
            out.append({'sec': 'DemoTrigger', 'part': 'Static', 'off': f['off'], 'type': 'f32', 'old': f['old'], 'value': v})
    return out


# ------------------------------------------------------------------ the words the Messages tab offers
SPEAKERS = [('Normal01', 'Rescue Corps member 1'), ('Normal02', 'Rescue Corps member 2'), ('Normal03', 'Rescue Corps member 3'), ('Normal06', 'Rescue Corps member 6'),
            ('Normal10', 'Rescue Corps member 10'), ('Olimar', 'Olimar'), ('OlimarLeaf', 'Olimar (as a leafling)'), ('Louie', 'Louie'), ('LeafHermit', 'The Sage Leaf'),
            ('GNpcLeaf_00', 'A leafling'), ('SceneNpc', 'Dandori Challenge host'), ('Pilot', 'The pilot'), ('GAvatarDDB', 'Your captain'), ('NoChara', 'No picture')]
MOODS = [('', 'normal'), ('Talk', 'talking'), ('Glad', 'happy'), ('Surprise', 'surprised'), ('Think', 'thinking'), ('Command', 'giving orders'), ('Sad', 'sad'),
         ('Question', 'asking'), ('Yes', 'nodding'), ('Angry', 'angry'), ('GoodJob', 'good job!'), ('Yare', 'tired')]
ITEMS = [('Gekikara', 'Ultra-spicy spray'), ('Bomb', 'Bomb rock'), ('IceBomb', 'Ice blast'), ('SensorBomb', 'Mine'), ('HomingBomb', 'Homing bomb'),
         ('ThunderAll', 'Lightning (shock everything)'), ('YuudouEsa', 'Lure'), ('DogFood', 'Oatchi food'), ('RecoveryKit', 'Emergency kit'), ('PhotonBall', 'Glow ball'),
         ('Honey', 'Nectar'), ('BirthPikminHead10', '10 Pikmin sprouts')]


def vocab():
    from . import numgate, gameindex, library
    by_cid, by_cls = numgate.cid_map()
    cat = gameindex.catalog_lookup()
    things = {'Enemy': {}, 'Treasure': {}, 'Object': {}}
    for cls, cid in sorted(by_cls.items()):
        c = (cat.get(cls) or {}).get('category')
        short = cls.split('.')[-1][:-2]
        name = library.display_name(short) or short
        if c == 'Enemy':
            things['Enemy'].setdefault(cid.upper(), name)
        elif c == 'Treasure':
            things['Treasure'].setdefault(cid.upper(), name)
        elif library.group_of({'name': short, 'category': c or ''}) in ('Walls & gates', 'Bridges & climbing', 'Moving parts', 'Containers & dig spots', 'Hazards'):
            things['Object'].setdefault(cid.upper(), name)
    out = {k: sorted(({'cid': c, 'name': n} for c, n in v.items()), key=lambda x: x['name']) for k, v in things.items()}
    return {'speakers': [{'id': a, 'name': b} for a, b in SPEAKERS], 'moods': [{'id': a, 'name': b} for a, b in MOODS], 'items': [{'id': a, 'name': b} for a, b in ITEMS],
            'enemies': out['Enemy'], 'treasures': out['Treasure'], 'objects': out['Object'], 'line': LINE, 'lines': LINES, 'areaBox': AREA_BOX}
