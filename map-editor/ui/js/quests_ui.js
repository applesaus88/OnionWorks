// Quests window: every quest of the game (story, side missions, Olimar's tale, tutorials, Oatchi skills, cutscene triggers ...),
// every field editable, links between quests and to the map objects they control, mission texts, new quests (copies).
// Edits: project.questEdits [{table, key, field, value}], new quests: project.questNew [{table, key, from}], texts: project.texts.
import { S, markDirty } from './state.js';
import { h, log, dialog, button, select, textfield, section, add } from './util.js';
import { openWorkspace, frow, changesButton } from './workspace.js';
import * as V1 from './v1.js';
import { taggedEditor } from './dialogue_ui.js';

const get = (u) => fetch(u).then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
const LABEL = {
  bEnable: 'Active (used by the game)', Type: 'Kind', DayType: 'Day / night', PlaceType: 'Where', PlayerType: 'Who', AreaName: 'Area', bParent: 'Group quest (has children)',
  ParentName: 'Belongs to (parent quest)', UIFlags: 'UI flags', UIInfoMsg: 'Info text key', UIPurposeMsg: 'Goal text key', UIEndInfoMsg: 'End text key', UIProgressType: 'Progress display',
  UIRewardShowTriggerQuest: 'Show reward after quest', UIRewardMsg: 'Reward text key', TriggerTypes: 'Starts on', TriggerEventNames: 'Start details',
  bJudgeEventActive: 'Checks its goal', JudgeEventTypes: 'Goal type', JudgeEventNames: 'Goal details (name → number)', JudgeEventItems: 'Goal items (item → number)', JudgePointType: 'Point counting', JudgePoint: 'Points needed',
  BeginEventType: 'Start event', BeginEventNames: 'Actions when it starts', BeginItems: 'Items given at start', BeginUIName: 'Start screen', BeginUIEventName: 'Start screen event',
  BeginDemoPlayParam: 'Cutscene at start', BeginDemoFlag: 'Start cutscene flag', BeginQuestNames: 'Quests it starts',
  EndEventType: 'End event', EndEventTime: 'End delay (s)', EndEventPriority: 'End priority', EndAddTourPoint: 'Reward: tour points', EndAddPieces: 'Reward: pieces',
  EndEventNames: 'Actions when it ends', EndItems: 'Reward items', EndUIName: 'End screen', EndUIEventName: 'End screen event', EndDemoPlayParam: 'Cutscene at end',
  'EndRewardDemoBranch.bIsParentQuestCheck': 'Reward cutscene: check the parent quest', 'EndRewardDemoBranch.ChildQuestClearDPP': 'Reward cutscene (child cleared)',
  'EndRewardDemoBranch.ParentQuestClearDPP': 'Reward cutscene (parent cleared)', EndDemoFlag: 'End cutscene flag', EndQuestNames: 'Quests it ends',
};
const SECTIONS = [
  ['Basics', ['bEnable', 'Type', 'DayType', 'PlaceType', 'PlayerType', 'AreaName', 'bParent', 'ParentName', 'UIProgressType', 'UIFlags']],
  ['Starts when', ['TriggerTypes', 'TriggerEventNames']],
  ['Done when', ['bJudgeEventActive', 'JudgeEventTypes', 'JudgeEventNames', 'JudgeEventItems', 'JudgePointType', 'JudgePoint']],
  ['When it starts', ['BeginEventType', 'BeginEventNames', 'BeginItems', 'BeginQuestNames', 'BeginUIName', 'BeginUIEventName', 'BeginDemoPlayParam', 'BeginDemoFlag']],
  ['When it ends (rewards, next steps)', ['EndAddTourPoint', 'EndAddPieces', 'EndItems', 'EndEventNames', 'EndQuestNames', 'EndEventType', 'EndEventTime', 'EndEventPriority', 'EndUIName', 'EndUIEventName',
    'EndDemoPlayParam', 'EndRewardDemoBranch.bIsParentQuestCheck', 'EndRewardDemoBranch.ChildQuestClearDPP', 'EndRewardDemoBranch.ParentQuestClearDPP', 'EndDemoFlag']],
  ['Text keys', ['UIPurposeMsg', 'UIInfoMsg', 'UIEndInfoMsg', 'UIRewardMsg', 'UIRewardShowTriggerQuest']],
];
const ENUM_OF = { Type: 'EQuestType', DayType: 'EQuestDayType', PlaceType: 'EQuestPlaceType', PlayerType: 'EQuestPlayerType', UIProgressType: 'EQuestUIProgressType', TriggerTypes: 'EQuestTriggerType',
  JudgeEventTypes: 'EQuestJudgeEventType', JudgePointType: 'EQuestJudgePointType', BeginEventType: 'EQuestEventType', EndEventType: 'EQuestEventType', BeginDemoFlag: 'EDemoFlagType', EndDemoFlag: 'EDemoFlagType',
  JudgeEventItems: 'EItemTypeIDEditor', BeginItems: 'EItemTypeIDEditor', EndItems: 'EItemTypeIDEditor' };
const QUEST_NAME_FIELDS = ['ParentName', 'UIRewardShowTriggerQuest', 'BeginQuestNames', 'EndQuestNames'];
// technical fields (cutscene play parameters, UI event names, demo flags, timing): only in Expert mode
const ADV_FIELDS = new Set(['UIProgressType', 'UIFlags', 'BeginUIName', 'BeginUIEventName', 'BeginDemoPlayParam', 'BeginDemoFlag', 'EndUIName', 'EndUIEventName', 'EndDemoPlayParam',
  'EndDemoFlag', 'EndEventTime', 'EndEventPriority', 'EndEventType', 'BeginEventType', 'bJudgeEventActive', 'JudgePointType']);

let LIST = [], VOCAB = {}, q = '', group = 'Main story', cur = null;
const P = () => S.project;
const edits = () => (P().questEdits ||= []);
const news = () => (P().questNew ||= []);
const getEdit = (t, k, f) => edits().find((e) => e.table === t && e.key === k && e.field === f);
function setEdit(t, k, f, value, vanilla) {
  const E = edits(); const i = E.findIndex((e) => e.table === t && e.key === k && e.field === f); if (i >= 0) E.splice(i, 1);
  if (JSON.stringify(value) !== JSON.stringify(vanilla)) E.push({ table: t, key: k, field: f, value });
  markDirty('json');
}

export async function questsWindow(focusKey) {
  if (!S.project) { log('open a project first (the quest changes are saved in it)', 'warn'); return; }
  [LIST, VOCAB] = await Promise.all([get('/api/quests'), get('/api/quest-vocab')]);
  const ws = openWorkspace('Quests', { sub: LIST.length + ' quests of the game · changes are part of this project\'s mod', list: (listEl, body) => {
    const draw = () => {
      const all = LIST.concat(news().map((n) => ({ id: n.table + ':' + n.key, table: n.table, key: n.key, group: (LIST.find((x) => x.table === n.table) || {}).group || 'Other', title: '(new) copy of ' + n.from, enabled: true, fresh: n })));
      const groups = [...new Set(all.map((x) => x.group))];
      const f = q.toLowerCase();
      let shown = all.filter((x) => (f ? (x.key + ' ' + (x.title || '') + ' ' + x.table).toLowerCase().includes(f) : x.group === group));
      if (!f) {                                   // tree: children right under their parent quest
        const keys = new Set(shown.map((x) => x.key)); const kids = {}; const roots = [];
        shown.forEach((x) => { if (x.parent && x.parent !== 'None' && x.parent !== 'Dummy' && keys.has(x.parent)) (kids[x.parent] ||= []).push(x); else roots.push(x); });
        const out = []; const walk = (x, d) => { out.push(Object.assign(x, { depth: d })); (kids[x.key] || []).forEach((c) => walk(c, d + 1)); };
        roots.forEach((x) => walk(x, 0)); shown = out;
      } else shown.forEach((x) => (x.depth = 0));
      listEl.replaceChildren(
        h('input', { type: 'search', placeholder: 'Search ' + all.length + ' quests…', value: q, oninput: (e) => { q = e.target.value; draw(); } }),
        h('div', { class: 'chips groupchips' }, groups.map((g) => h('span', { class: 'chip' + (g === group && !q ? ' active' : ''), onclick: () => { group = g; q = ''; draw(); } }, g, h('b', {}, String(all.filter((x) => x.group === g).length))))),
        h('div', { class: 'ws-items' }, shown.slice(0, 800).map((x) => h('div', { class: 'item' + (cur && cur.id === x.id ? ' sel' : '') + (x.enabled === false ? ' dim' : '') + (edits().some((e) => e.table === x.table && e.key === x.key) ? ' edited' : ''), title: x.table + ' · ' + x.key, style: { marginLeft: Math.min(x.depth || 0, 4) * 14 + 'px' },
          onclick: () => { cur = x; draw(); showQuest(body, x); } }, h('div', {}, x.title || x.key), x.title ? h('div', { class: 'sub' }, x.key) : null))));
      const sel = listEl.querySelector('.item.sel'); if (sel) sel.scrollIntoView({ block: 'center' });
    };
    draw();
    const head = document.querySelector('.ws-head');
    const addBtn = () => { head.querySelector('.chg')?.remove(); const b = changesButton(() => edits().concat(news().map((n) => ({ table: n.table, key: n.key, field: '(new quest, copy of ' + n.from + ')', isNew: n })), (P().texts || []).filter((t) => /Mission/.test(t.table)).map((t) => ({ table: t.table, key: t.key, field: '(text)', isText: t }))),
      (e) => e.key + ' · ' + e.field + (e.value !== undefined ? ' = ' + JSON.stringify(e.value).slice(0, 60) : ''),
      (e) => { if (e.isNew) P().questNew = news().filter((n) => n !== e.isNew); else if (e.isText) P().texts = P().texts.filter((t) => t !== e.isText); else P().questEdits = edits().filter((x) => x !== e); markDirty('json'); },
      () => questsWindow(cur && cur.key)); b.classList.add('chg'); head.insertBefore(b, head.lastChild); };
    addBtn();
    const nw = focusKey && news().find((n) => n.key === focusKey);
    const start = focusKey && (LIST.find((x) => x.key === focusKey) || (nw && { id: nw.table + ':' + nw.key, table: nw.table, key: nw.key, group: (LIST.find((x) => x.table === nw.table) || {}).group || 'Other', fresh: nw }));
    if (start) { cur = start; group = start.group; draw(); showQuest(body, start); }
  } });
}

async function showQuest(body, item) {
  body.replaceChildren(h('div', { class: 'muted' }, 'loading…'));
  const srcId = item.fresh ? item.fresh.table + ':' + item.fresh.from : item.id;
  let d;
  try { d = await get('/api/quest?id=' + encodeURIComponent(srcId)); } catch (e) { body.replaceChildren(h('div', { class: 'lvl-error' }, e.message)); return; }
  const T = item.table, K = item.key;
  const val = (f) => { const e = getEdit(T, K, f); if (e) return e.value; return f.includes('.') ? (d.fields[f.split('.')[0]] || {})[f.split('.')[1]] : d.fields[f]; };
  const van = (f) => (f.includes('.') ? (d.fields[f.split('.')[0]] || {})[f.split('.')[1]] : d.fields[f]);
  const redraw = () => showQuest(body, item);
  const dl = (id, opts) => h('datalist', { id }, opts.map((o) => h('option', { value: o })));
  const lists = h('div', {}, dl('qkeys', d.questKeys), ...Object.entries(VOCAB).map(([k, v]) => dl('voc-' + k, v)));
  const editor = (f) => {
    const t = (d.types[f.split('.')[0]] || {}).type || (typeof van(f) === 'boolean' ? 'BoolProperty' : 'NameProperty');
    const v = val(f), changed = !!getEdit(T, K, f);
    const set = (x) => { setEdit(T, K, f, x, van(f)); redraw(); };
    const reset = () => { setEdit(T, K, f, van(f), van(f)); redraw(); };
    const en = ENUM_OF[f] ? d.enums[ENUM_OF[f]] || [] : null;
    const pre = ENUM_OF[f] ? ENUM_OF[f] + '::' : '';
    let inp;
    if (typeof van(f) === 'boolean' || t === 'BoolProperty') { inp = h('input', { type: 'checkbox' }); inp.checked = !!v; inp.onchange = () => set(inp.checked); }
    else if (t === 'MapProperty') inp = mapEditor(v || [], set, en ? en.map((x) => pre + x) : null, 'voc-' + f, d.actionHelp);
    else if (t === 'ArrayProperty') {
      const items = v || [];
      inp = h('div', { class: 'chiplist' }, items.map((x, i) => h('span', { class: 'chip' }, String(x).split('::').pop(), h('b', { style: { cursor: 'pointer' }, onclick: () => set(items.filter((_, j) => j !== i)) }, ' ✕'))),
        en ? select('', [{ value: '', label: '+ add' }, ...en.map((x) => ({ value: pre + x, label: x }))], '', (x) => x && set([...items, x]))
          : h('input', { type: 'text', placeholder: '+ quest name', list: 'qkeys', onchange: (e) => e.target.value && set([...items, e.target.value]) }));
    } else if (en) inp = select('', en.map((x) => ({ value: pre + x, label: x })), String(v), set);
    else if (t === 'IntProperty' || t === 'FloatProperty') inp = h('input', { type: 'number', step: t === 'IntProperty' ? '1' : 'any', value: v, onchange: (e) => set(t === 'IntProperty' ? Math.round(+e.target.value) : +e.target.value) });
    else inp = h('input', { type: 'text', value: v ?? '', list: QUEST_NAME_FIELDS.includes(f) ? 'qkeys' : null, style: { width: '100%' }, onchange: (e) => set(e.target.value || 'None') });
    const link = QUEST_NAME_FIELDS.includes(f) && typeof v === 'string' && v !== 'None' && LIST.find((x) => x.key === v) ? button('→', () => { const x = LIST.find((y) => y.key === v); cur = x; showQuest(body, x); }, 'mini') : null;
    const row = frow(LABEL[f] || f, h('span', { class: 'fwrap' }, inp, link), { changed, reset });
    if (ADV_FIELDS.has(f) || f.startsWith('EndRewardDemoBranch')) row.classList.add('adv');          // expert-only (Simple mode hides it)
    return row;
  };
  const known = new Set(SECTIONS.flatMap(([, fs]) => fs).map((f) => f.split('.')[0]));
  const other = Object.keys(d.fields).filter((f) => !known.has(f));
  const textRows = d.texts.map((t) => {
    const ov = (P().texts || []).find((x) => x.table === t.table && x.key === t.key);
    const ta = taggedEditor(ov ? ov.text : t.text, (nt) => { P().texts = (P().texts || []).filter((x) => !(x.table === t.table && x.key === t.key)); if (nt !== t.text) P().texts.push({ table: t.table, key: t.key, text: nt }); markDirty('json'); });
    return frow(t.key.replace(K, '…') || t.key, ta, { changed: !!ov, hint: t.table + ' · ' + t.key });
  });
  const addText = button('+ text for this quest', async () => {
    const f = { key: K + '_Purpose', table: 'SideMission', text: '' };
    const r = await dialog('New quest text', h('div', {}, select('Table', ['MainMission', 'SideMission', 'HeroMission'], f.table, (v) => (f.table = v)), textfield('Key', f.key, (v) => (f.key = v)), textfield('Text', f.text, (v) => (f.text = v)),
      h('div', { class: 'hint' }, 'Point a text key field (Goal text key …) at this key so the game shows it. English (US + UK).')), [{ label: 'Cancel', value: null }, { label: 'Add', primary: true, value: 'ok' }]);
    if (r !== 'ok') return; P().texts = (P().texts || []).filter((x) => !(x.table === f.table && x.key === f.key)); P().texts.push(f); markDirty('json'); redraw();
  }, 'mini');
  const objs = d.objects.length ? h('div', {}, d.objects.slice(0, 120).map((o) => h('div', { class: 'item' }, (() => { const it = V1.findItem(o.cls); return it ? V1.picture(it, 22) : null; })(), h('b', {}, o.name), h('span', { class: 'sub' }, V1.mapName(o.map) + ' · ' + { BirthCond: 'appears', EraseCond: 'disappears', WakeCond: 'wakes', SleepCond: 'sleeps' }[o.when] + ' (' + o.link + ')'),
        button('show', () => V1.showGameObject(o.map, o.file, o.index), 'mini')))) : h('div', { class: 'hint' }, 'No map object depends on this quest.');
  const refs = d.refs.length ? h('div', {}, d.refs.map((r) => h('div', { class: 'item', onclick: () => { const x = LIST.find((y) => y.id === r.id); if (x) { cur = x; showQuest(body, x); } } }, r.key, h('span', { class: 'sub' }, r.why.join(', '))))) : h('div', { class: 'hint' }, 'No other quest refers to this one.');
  const keys = new Set(d.questKeys);
  const go = (k) => { const x = LIST.find((y) => y.key === k); if (x) { cur = x; showQuest(body, x); } };
  const chip = (k, why) => h('span', { class: 'qchip', title: why, onclick: () => go(k) }, (LIST.find((y) => y.key === k) || {}).title || k, h('small', {}, why));
  const before = [], after = [];
  const parent = val('ParentName'); if (parent && keys.has(parent)) before.push([parent, 'parent']);
  (val('JudgeEventNames') || []).forEach(([n]) => { if (keys.has(n)) before.push([n, 'waits for it']); });
  d.refs.forEach((r) => { if (r.why.includes('starts / ends it')) before.push([r.key, 'starts it']); if (r.why.includes('child')) after.push([r.key, 'child']); if (r.why.includes('waits for it')) after.push([r.key, 'waits for this']); });
  [...(val('EndQuestNames') || []), ...(val('BeginQuestNames') || [])].forEach((k) => keys.has(k) && after.push([k, 'started / ended by this']));
  const flow = h('div', { class: 'qflow' }, h('div', { class: 'qcol' }, h('div', { class: 'subsec' }, 'Before'), ...(before.length ? before.map(([k, w]) => chip(k, w)) : [h('span', { class: 'muted' }, '—')])),
    h('div', { class: 'qcol qmid' }, h('div', { class: 'subsec' }, 'This quest'), h('span', { class: 'qchip cur' }, d.title || K)),
    h('div', { class: 'qcol' }, h('div', { class: 'subsec' }, 'After'), ...(after.length ? after.map(([k, w]) => chip(k, w)) : [h('span', { class: 'muted' }, '—')])));
  body.replaceChildren(lists,
    h('div', { class: 'qhead' }, h('div', {}, h('div', { class: 'insname' }, d.title || K), h('div', { class: 'muted' }, K + ' · ' + T + (item.fresh ? ' · NEW (copy of ' + item.fresh.from + ')' : ''))),
      h('span', { class: 'grow' }), button('Start it after…', () => startAfter(item, d)), button('Copy as new quest…', () => newQuest(item, body)), item.fresh ? button('Remove this new quest', () => { P().questNew = news().filter((n) => n !== item.fresh); P().questEdits = edits().filter((e) => !(e.table === T && e.key === K)); markDirty('json'); questsWindow(); }, 'danger') : null),
    flow,
    h('div', { class: 'qgrid' },
      h('div', {}, ...SECTIONS.map(([title, fs]) => h('div', { class: 'qsec' + (title === 'Text keys' ? ' adv' : '') }, section(title), ...fs.filter((f) => val(f) !== undefined).map(editor))),
        other.length ? h('div', { class: 'qsec adv' }, section('Other fields'), ...other.map(editor)) : null),
      h('div', {}, h('div', { class: 'qsec' }, section('Texts'), ...textRows, addText), h('div', { class: 'qsec' }, section('Linked quests'), refs), h('div', { class: 'qsec' }, section('Map objects it controls (' + d.objects.length + ')'), objs),
        h('div', { class: 'qsec hint' }, 'Actions are "name → number" pairs. ' + Object.entries(d.actionHelp).slice(0, 8).map(([k, v]) => k + ': ' + v).join(' · ')))));
}

// GeneratorCondition N = an event number: say what it does (click: the Events window)
function eventHint(k, n, plain) {
  const el = h('span', { class: 'muted small' }, plain);
  if (String(k).split('::').pop() === 'GeneratorCondition') {
    import('./events_ui.js').then((m) => m.eventText(n)).then((t) => { el.textContent = t.replace(/^Event \d+: /, '→ '); el.style.cursor = 'pointer'; el.title = 'open in the Events window'; el.onclick = () => window.P4.eventsWindow(n); });
  }
  return el;
}
function mapEditor(items, set, enumOpts, listId, help) {
  const rows = items.map(([k, n], i) => h('div', { class: 'maprow' },
    enumOpts ? select('', enumOpts.map((x) => ({ value: x, label: x.split('::').pop() })), k, (v) => set(items.map((it, j) => (j === i ? [v, it[1]] : it))))
      : h('input', { type: 'text', value: k, list: listId, title: help[k] || '', onchange: (e) => set(items.map((it, j) => (j === i ? [e.target.value, it[1]] : it))) }),
    h('input', { type: 'number', value: n, style: { width: '90px' }, onchange: (e) => set(items.map((it, j) => (j === i ? [it[0], Math.round(+e.target.value)] : it))) }),
    eventHint(k, n, help[k] || ''), button('✕', () => set(items.filter((_, j) => j !== i)), 'mini')));
  return h('div', { class: 'mapedit' }, rows, button('+ add', () => set([...items, [enumOpts ? enumOpts[0] : 'None', 0]]), 'mini'));
}

async function newQuest(item, body) {
  const src = item.fresh ? item.fresh.from : item.key;
  const f = { key: src + '_Copy' };
  const r = await dialog('New quest', h('div', {}, textfield('Name (unique key)', f.key, (v) => (f.key = v.replace(/[^A-Za-z0-9_]/g, ''))),
    h('div', { class: 'hint' }, 'The new quest starts as an exact copy of "' + src + '" in the same table (' + item.table + '), then you change it. Experimental: the game reads quests from these tables, but brand-new rows are not tested in the game yet.')),
  [{ label: 'Cancel', value: null }, { label: 'Create', primary: true, value: 'ok' }]);
  if (r !== 'ok' || !f.key) return;
  if (LIST.some((x) => x.key === f.key) || news().some((n) => n.key === f.key)) { log('that quest name exists already', 'warn'); return; }
  news().push({ table: item.table, key: f.key, from: src }); markDirty('json');
  log('new quest ' + f.key + ' (copy of ' + src + ')');
  await questsWindow(f.key);
}

// make this quest start when another quest ends: adds it to that quest's "Quests it starts" (EndQuestNames)
async function startAfter(item, d) {
  let other = '';
  const inp = h('input', { type: 'text', list: 'qkeys', placeholder: 'quest name', style: { width: '100%' }, oninput: (e) => (other = e.target.value) });
  const r = await dialog('Start "' + item.key + '" after …', h('div', {}, inp, h('datalist', { id: 'qkeys' }, d.questKeys.map((k) => h('option', { value: k }))),
    h('div', { class: 'hint' }, 'When that quest ends, the game starts this one (it is added to that quest\'s "Quests it starts" list).')), [{ label: 'Cancel', value: null }, { label: 'Link', primary: true, value: 'ok' }]);
  if (r !== 'ok' || !other) return;
  const o = LIST.find((x) => x.key === other); if (!o) { log('no quest named ' + other, 'warn'); return; }
  const od = await get('/api/quest?id=' + encodeURIComponent(o.id));
  const cur = (getEdit(o.table, o.key, 'EndQuestNames') || {}).value || od.fields.EndQuestNames || [];
  if (cur.includes(item.key)) { log('already linked'); return; }
  setEdit(o.table, o.key, 'EndQuestNames', [...cur, item.key], od.fields.EndQuestNames || []);
  log(other + ' now starts ' + item.key);
}
