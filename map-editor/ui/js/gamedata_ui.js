// Game Data editor (DESIGN_V2 G-A / G-B): Pikmin stats + resistance grid, enemy stats, any table, search, change list.
// Edits live in project.dataEdits ({asset, export?, row?, prop, value, type?, enum?, was?}) and are written into the mod on build.
import { S, markDirty } from './state.js';
import { api } from './api.js';
import { h, log, dialog, button, select, checkbox, pickFile, download, promptBox } from './util.js';
import { saveProject } from './projectio.js';

const TEKI_TABLE = 'Carrot4/Core/GActor/DT_TekiParameter';
const PIKMIN_TABLE = 'Carrot4/Core/GActor/DT_PikminProperty';
const same = (a, b) => a.asset === b.asset && (a.export || '') === (b.export || '') && (a.row || '') === (b.row || '') && a.prop === b.prop;
const edits = () => (S.project.dataEdits ||= []);
const findEdit = (k) => edits().find((e) => same(e, k));
function setEdit(key, value, was, extra = {}) {
  const P = S.project;
  P.dataEdits = edits().filter((e) => !same(e, key));
  const vanilla = was === undefined ? undefined : was;
  if (vanilla === undefined || value !== vanilla) P.dataEdits.push({ ...key, ...extra, value, was: vanilla ?? null });
  markDirty('json');
}
const num = (v) => (v === null || v === undefined ? '' : (Number.isInteger(v) ? v : +(+v).toFixed(4)));

// one editable field (number / bool / enum / text); `field` comes from the backend schema, `key` identifies the edit
function fieldRow(label, field, key, extraForNew, onChange) {
  const cur = findEdit(key);
  const vanilla = field.value;
  const val = cur ? cur.value : vanilla;
  const changed = !!cur;
  const mark = () => (row.classList.toggle('changed', !!findEdit(key)), onChange && onChange());
  let input;
  const commit = (v) => { setEdit(key, v, vanilla === null ? undefined : vanilla, extraForNew); mark(); };
  if (field.type === 'Bool') {
    input = h('input', { type: 'checkbox' }); input.checked = !!val;
    input.addEventListener('change', () => commit(input.checked));
  } else if ((field.type === 'Enum' || field.type === 'Byte') && field.enum && field.enum.length) {
    const opts = field.enum;
    const full = typeof vanilla === 'string' && vanilla.includes('::') ? vanilla.split('::')[0] + '::' : (field.ref ? field.ref + '::' : '');
    input = h('select', {}, opts.map((o) => h('option', { value: full + o, selected: String(val) === full + o || String(val) === o }, o)));
    input.addEventListener('change', () => commit(input.value));
  } else if (['Float', 'Double', 'Int', 'Int64', 'Int16', 'UInt32', 'UInt16'].includes(field.type) || typeof vanilla === 'number') {
    input = h('input', { type: 'number', step: 'any', value: num(val), placeholder: field.source === 'default' ? 'default' : '', style: { width: '110px' } });
    input.addEventListener('change', () => {
      if (input.value === '') { S.project.dataEdits = edits().filter((e) => !same(e, key)); markDirty('json'); mark(); return; }
      let v = parseFloat(input.value); if (field.type === 'Int' || Number.isInteger(vanilla)) v = Math.round(v);
      commit(v);
    });
  } else {
    input = h('input', { type: 'text', value: val ?? '', style: { width: '160px' } });
    input.addEventListener('change', () => commit(input.value));
  }
  const info = field.source === 'default' ? 'not stored in the game file (C++ default); typing a value adds it' : field.source === 'parent' ? 'value inherited from the parent class' : 'vanilla: ' + vanilla;
  const reset = h('span', { style: { cursor: 'pointer', marginLeft: '6px', opacity: 0.6 }, title: 'back to vanilla', onclick: () => { S.project.dataEdits = edits().filter((e) => !same(e, key)); markDirty('json'); if (input.type === 'checkbox') input.checked = !!vanilla; else input.value = num(vanilla); mark(); } }, '↺');
  const row = h('div', { class: 'row' + (changed ? ' changed' : ''), title: info }, h('label', {}, label), input, reset);
  return row;
}

// ---------------------------------------------------------------- Pikmin tab
async function pikminTab() {
  const root = h('div', {});
  const list = await api.gdPikmin();
  const det = {};
  await Promise.all(list.map(async (p) => { det[p.id] = await api.gdPikminDetail(p.id); }));
  let cur = list[0].id;
  const keyOf = (d, f) => ({ asset: d.asset, export: d.export, prop: f.path });
  const extra = (f) => ({ type: f.kind, ...(f.enumName ? { enum: f.enumName } : {}) });
  const body = h('div', {});
  const draw = () => {
    const d = det[cur];
    body.replaceChildren(
      h('div', { class: 'section' }, 'Stats of ' + list.find((p) => p.id === cur).label),
      h('div', { class: 'hint' }, 'Values shown as "default" are not stored in the game\'s file; typing a number adds it to this Pikmin only (editing the shared base class crashes the game, so it is never touched). ↺ = back to vanilla.'),
      ...d.main.map((f) => fieldRow(f.name, f, keyOf(d, f), extra(f))),
      h('div', { class: 'section' }, 'Walk speed (DT_PikminProperty)'),
      ...Object.entries(d.speeds.rows).flatMap(([rn, vals]) => Object.entries(vals).filter(([, v]) => typeof v === 'number').map(([k, v]) => fieldRow(rn + ' · ' + k, { type: 'Float', value: v, source: 'this' }, { asset: PIKMIN_TABLE, row: rn, prop: k }, {}))),
      h('details', {}, h('summary', {}, 'All other fields (' + d.advanced.length + ')'), ...d.advanced.map((f) => fieldRow((f.group ? f.group + ' · ' : '') + f.name, f, keyOf(d, f), extra(f)))));
  };
  const tabs = h('div', { class: 'chips' }, list.map((p) => h('span', { class: 'chip' + (p.id === cur ? ' active' : ''), onclick: (ev) => { cur = p.id; tabs.querySelectorAll('.chip').forEach((c) => c.classList.remove('active')); ev.currentTarget.classList.add('active'); draw(); } }, p.label)));
  // resistance grid: Pikmin type x hazard
  const names = { bWaterResist: 'Water', bFireResist: 'Fire', bDenkiResist: 'Electric', bDokuResist: 'Poison', bFreezeResist: 'Ice (freeze)', bShibireThunderResist: 'Shock stun', bInkResist: 'Ink' };
  const makeGrid = () => h('table', { style: { borderCollapse: 'collapse', margin: '6px 0' } },
    h('tr', {}, h('th', {}, ''), ...Object.values(names).map((n) => h('th', { style: { padding: '2px 8px', fontWeight: 'normal', fontSize: '11px' } }, n))),
    ...list.map((p) => h('tr', {}, h('td', { style: { padding: '2px 8px' } }, p.label), ...Object.keys(names).map((k) => {
      const f = det[p.id].resist.find((x) => x.path === k); if (!f) return h('td', {}, '');
      const key = keyOf(det[p.id], f); const c = findEdit(key); const box = h('input', { type: 'checkbox' }); box.checked = c ? !!c.value : !!f.value;
      const td = h('td', { style: { textAlign: 'center', background: c ? '#3b4a2a' : '' }, title: f.source === 'default' ? 'not stored (C++ default)' : 'vanilla ' + f.value });
      box.addEventListener('change', () => { setEdit(key, box.checked, f.value === null ? undefined : f.value, extra(f)); td.style.background = findEdit(key) ? '#3b4a2a' : ''; });
      td.append(box); return td;
    }))));
  const gridHolder = h('div', {}, makeGrid());
  const bulkResist = (k, v) => {
    for (const p of list) for (const f of det[p.id].resist) {
      const key = keyOf(det[p.id], f);
      if (k === null) { S.project.dataEdits = edits().filter((e) => !same(e, key)); } else if (f.path === k) setEdit(key, v, f.value === null ? undefined : f.value, extra(f));
    }
    markDirty('json'); gridHolder.replaceChildren(makeGrid());
  };
  const presets = h('div', { class: 'row' }, button('Everyone fire-proof', () => bulkResist('bFireResist', true)), button('Everyone water-proof', () => bulkResist('bWaterResist', true)), button('Reset all resistances', () => bulkResist(null, null)));
  root.append(h('div', { class: 'section' }, 'Resistance grid (tick = immune)'), h('div', { class: 'hint' }, 'Hazard immunities per Pikmin type. Values not stored in the file default to the game\'s built-in setting (usually not immune; Red is fire-proof, Blue water-proof, Yellow shock-proof, White poison-proof in the vanilla game via their own settings).'), gridHolder, presets, h('div', { class: 'section' }, 'Pikmin'), tabs, body);
  draw();
  return root;
}

// ---------------------------------------------------------------- Enemies tab
async function tekiTab() {
  const root = h('div', {});
  const list = await api.gdTeki();
  let cur = null, q = '';
  const listEl = h('div', { style: { maxHeight: '200px', overflow: 'auto', border: '1px solid #333', borderRadius: '6px', margin: '6px 0' } });
  const body = h('div', {});
  const groups = {
    'Life': ['MaxLife', 'PlayerDamage', 'OtherDamage'],
    'Damage multipliers (1 = normal, 0 = immune, higher = weak)': ['BombHit', 'BombInsideHit', 'PoisonHit', 'PurpleDirectHit', 'PressHit', 'IceBombHit', 'IceBombInsideHit', 'FreezeHit', 'FreezeInsideHit', 'FreezeDamageRatio', 'CrushHit', 'FrozenCrushDamageRate', 'SnowBallDamage', 'StoneDamage'],
    'Carrying, drops and score': ['CarryWeightMin', 'CarryWeightMax', 'CarryIncPikmins', 'Kira', 'Poko', 'VsScore', 'DropStationPieceNum', 'FreezeDropType'],
    'Stun / knock-back': ['ThunderStopTime', 'CrushStopTime', 'CrushKnockBackSpeed', 'FlashbangRate', 'FlashBangTargetWeight'],
  };
  const open = async (id) => {
    cur = id;
    const d = await api.gdTekiDetail(id);
    body.replaceChildren();
    if (d.forbidden) { body.append(h('div', { class: 'hint' }, 'This is a shared base class: not editable.')); return; }
    body.append(h('div', { class: 'section' }, id + (d.cid ? '  (' + d.cid + ')' : '')));
    if (d.table && d.table.values) {
      const vals = d.table.values; const seen = new Set();
      for (const [g, ks] of Object.entries(groups)) {
        const rows = ks.filter((k) => k in vals); if (!rows.length) continue;
        body.append(h('div', { class: 'section' }, g));
        rows.forEach((k) => { seen.add(k); body.append(fieldRow(k, { type: typeof vals[k] === 'number' ? 'Float' : 'Str', value: vals[k], source: 'this' }, { asset: TEKI_TABLE, row: d.table.row, prop: k }, {})); });
      }
      const rest = Object.keys(vals).filter((k) => !seen.has(k) && k !== 'ActorName');
      body.append(h('details', {}, h('summary', {}, 'Other table fields (' + rest.length + ')'), ...rest.map((k) => fieldRow(k, { type: typeof vals[k] === 'number' ? 'Float' : typeof vals[k] === 'boolean' ? 'Bool' : 'Str', value: vals[k], source: 'this' }, { asset: TEKI_TABLE, row: d.table.row, prop: k }, {}))));
    } else body.append(h('div', { class: 'hint' }, 'No DT_TekiParameter row for this actor.'));
    if (d.lifeExport) {
      const fl = d.life.filter((f) => ['RockDirectHitDamageType', 'PurpleDirectHitDamageType', 'TanebiHitReactionType', 'bInstantDeathByNormalRockAttack', 'bEnableWaterDamage', 'WaterDamageTime', 'bEnableFreezeDamage', 'DamageScaleMag'].includes(f.path) || f.group === 'LethalDose' || f.group === 'DamageMitigation');
      body.append(h('div', { class: 'section' }, 'Life component (how Pikmin hits / hazards hurt it)'), h('div', { class: 'hint' }, 'Rock & purple hit types: "RefLethalDose" uses the LethalDose numbers, "NormalDamage" the Pikmin attack power, "InstantDeath" kills. Nested values can only be edited when the game file already stores that struct.'),
        ...fl.map((f) => fieldRow((f.group ? f.group + ' · ' : '') + f.name, f, { asset: d.asset, export: d.lifeExport, prop: f.path }, { type: f.kind, ...(f.enumName ? { enum: f.enumName } : {}) })));
    }
  };
  const drawList = () => listEl.replaceChildren(...list.filter((t) => !q || t.id.toLowerCase().includes(q)).map((t) => h('div', { class: 'item' + (t.id === cur ? ' sel' : ''), onclick: () => { open(t.id); drawList(); } }, t.id)));
  const search = h('input', { type: 'text', placeholder: 'search enemy…', style: { width: '100%' }, oninput: (e) => { q = e.target.value.toLowerCase(); drawList(); } });
  // bulk tools
  const bulkVal = h('input', { type: 'number', step: 'any', value: '2', style: { width: '70px' } });
  const bulkProp = h('select', {}, ['MaxLife', 'BombHit', 'PoisonHit', 'PurpleDirectHit', 'PressHit', 'IceBombHit', 'FreezeHit', 'CrushHit', 'Poko', 'Kira'].map((k) => h('option', {}, k)));
  const bulkOp = h('select', {}, [['mul', 'multiply by'], ['set', 'set to'], ['add', 'add']].map(([v, l]) => h('option', { value: v }, l)));
  const bulkBtn = button('Apply to the enemies in the list above', async () => {
    const ids = list.filter((t) => !q || t.id.toLowerCase().includes(q)).map((t) => t.id);
    let n = 0;
    const tbl = await api.dtRows(TEKI_TABLE);
    for (const id of ids) {
      const d = await api.gdTekiDetail(id); if (!d.table || !d.table.values || !(bulkProp.value in d.table.values)) continue;
      const was = d.table.values[bulkProp.value]; const v = parseFloat(bulkVal.value);
      let nv = bulkOp.value === 'mul' ? was * v : bulkOp.value === 'add' ? was + v : v; if (Number.isInteger(was)) nv = Math.round(nv);
      setEdit({ asset: TEKI_TABLE, row: d.table.row, prop: bulkProp.value }, nv, was); n++;
    }
    log('bulk edit: ' + n + ' enemies, ' + bulkProp.value + ' ' + bulkOp.value + ' ' + bulkVal.value, 'ok'); if (cur) open(cur);
  });
  root.append(search, listEl, h('div', { class: 'section' }, 'Bulk edit (filtered list)'), h('div', { class: 'row' }, bulkProp, bulkOp, bulkVal), h('div', { class: 'row' }, bulkBtn), body);
  drawList();
  return root;
}

// ---------------------------------------------------------------- Tables + search tab
async function searchTab() {
  const root = h('div', {});
  const out = h('div', { style: { maxHeight: '240px', overflow: 'auto' } });
  const editor = h('div', {});
  const openRow = async (asset, row) => {
    const vals = await api.dtRow(asset, row);
    editor.replaceChildren(h('div', { class: 'section' }, asset.split('/').pop() + ' / ' + row), ...Object.entries(vals).map(([k, v]) => fieldRow(k, { type: typeof v === 'number' ? 'Float' : typeof v === 'boolean' ? 'Bool' : 'Str', value: v, source: 'this' }, { asset, row, prop: k }, {})));
  };
  const openTable = async (asset) => {
    const rows = await api.dtRows(asset);
    out.replaceChildren(h('div', { class: 'section' }, asset.split('/').pop() + ' (' + rows.length + ' rows)'), ...rows.map((r) => h('div', { class: 'item', onclick: () => openRow(asset, r) }, r)));
  };
  const q = h('input', { type: 'text', placeholder: 'search tables, rows, field names (e.g. Teki, MaxLife, Poko) …', style: { width: '100%' } });
  const doSearch = async () => {
    const v = q.value.trim(); if (!v) return;
    const [t, vs] = await Promise.all([api.gdSearch(v), /^-?[0-9.]+$|\w{3,}/.test(v) ? api.gdValueSearch(v) : []]);
    out.replaceChildren(
      h('div', { class: 'section' }, 'Tables (' + t.length + ')'), ...t.map((x) => h('div', { class: 'item', onclick: () => openTable(x.asset) }, x.asset.split('/').pop(), h('span', { class: 'sub' }, x.rows + ' rows · ' + x.why))),
      h('div', { class: 'section' }, 'Values containing "' + v + '" (' + vs.length + ')'), ...vs.map((x) => h('div', { class: 'item', onclick: () => openRow(x.asset, x.row) }, x.asset.split('/').pop() + ' · ' + x.row, h('span', { class: 'sub' }, x.prop + ' = ' + x.value))));
  };
  q.addEventListener('keydown', (e) => { if (e.key === 'Enter') doSearch(); });
  const all = await api.dtList();
  const sel = select('All tables (' + all.length + ')', [''].concat(all), '', (v) => { if (v) openTable(v); });
  // friendly categories (what each folder of tables controls)
  const CATS = [
    ['Quests & story (enable / disable, order, day, place)', 'Core/Quest/'], ['Shop prices and stock', 'Core/Shop/'], ['Starting state (start with items, Pikmin, day)', 'Core/PresetStart/'],
    ['Start Pikmin presets', 'Core/PresetPikmin/'], ['Night expeditions / Dandori Challenge / extra caves', 'Core/Gaya/'], ['Dandori Battle rules', 'Core/VS/'], ['Dandori Battle AI', 'Core/GenseiVSAIData/'],
    ['Treasures, enemies, NPCs, drops, equipment', 'Core/GActor/'], ['Caves (info, themes, Dandori Battle floors)', 'Core/Cave/'], ['Assist mode', 'Core/AssistPlay/'], ['Roulette / capsule machine', 'Core/Roulette/'],
    ['Item functions (spray, nectar ...)', 'Core/ItemFunction/'], ['Camera', 'Core/Camera/'], ['Rumble (HD vibration)', 'Core/HDRumble/'], ['Audio / music', 'Core/Audio/'], ['Menus and HUD data', 'Core/UI/'],
    ['Cave rules (single player)', 'GameScene/DT_CaveSPLevels'], ['Quality / graphics', 'QualityCoordinator/'], ['Materials parameter tables', 'CommonMPA/']];
  const catSel = select('Browse by topic', [{ value: '', label: '—' }].concat(CATS.map(([l, p]) => ({ value: p, label: l + ' (' + all.filter((t) => t.includes(p)).length + ')' }))), '', (v) => {
    if (!v) return;
    const ts = all.filter((t) => t.includes(v));
    out.replaceChildren(h('div', { class: 'section' }, ts.length + ' tables'), ...ts.map((t) => h('div', { class: 'item', onclick: () => openTable(t) }, t.split('/').pop(), h('span', { class: 'sub' }, t.split('/').slice(1, -1).join('/')))));
  });
  root.append(h('div', { class: 'row' }, q, button('Search', doSearch, 'primary')), catSel, sel, out, editor);
  return root;
}

// ---------------------------------------------------------------- Spreadsheet tab (quests, shop, start presets ... any table)
const SHEETS = [['Quests: story progress', 'Carrot4/Core/Quest/DT_QuestStoryProgress'], ['Quests: story', 'Carrot4/Core/Quest/DT_QuestStory'], ['Quests: generator (random)', 'Carrot4/Core/Quest/DT_QuestGenerator'], ['Quests: list', 'Carrot4/Core/Quest/DT_QuestList'],
  ['Quests: night waves (Area500)', 'Carrot4/Core/Quest/DT_QuestArea500Waves'], ['Shop', 'Carrot4/Core/Shop/DT_Shop'], ['Start: preset list', 'Carrot4/Core/PresetStart/DT_PresetStartList'], ['Start: items', 'Carrot4/Core/PresetStart/DT_PresetStartItem'],
  ['Start: Pikmin', 'Carrot4/Core/PresetPikmin/DT_PresetPikmin'], ['Enemy item drops (per enemy type)', 'Carrot4/Core/GActor/DT_DropItemParameter'],['Treasures (value, weight, carry)', 'Carrot4/Core/GActor/DT_OtakaraParameter'], ['Enemies (all stats)', 'Carrot4/Core/GActor/DT_TekiParameter'],
  ['Cutscene triggers (which demo plays when)', 'Carrot4/Core/Quest/DT_QuestDemoTrigger'], ['Cutscenes: story demos', 'Carrot4/Core/Quest/DT_QuestDemo_SP'], ['Cutscenes: battle demos', 'Carrot4/Core/Quest/DT_QuestDemo_VS'], ['Announcements (HUD messages)', 'Carrot4/Core/Quest/DT_QuestAnnounceTrigger'], ['Pikmin walk speeds', 'Carrot4/Core/GActor/DT_PikminProperty'], ['Move speed rates', 'Carrot4/Core/GActor/DT_MoveSpeedRate'], ['Night expeditions', 'Carrot4/Core/Gaya/DT_Gaya_Night'], ['Dandori Challenge', 'Carrot4/Core/Gaya/DT_Gaya_Challenge'],
  ['Item functions (spray, nectar ...)', 'Carrot4/Core/ItemFunction/DT_ItemFunctionParameter'], ['Assist mode lottery', 'Carrot4/Core/AssistPlay/DT_AssistPlayLotteryItem'], ['Caves: info', 'Carrot4/Core/Cave/DT_UICaveInfo'], ['Cave rules (single player)', 'Carrot4/GameScene/DT_CaveSPLevels']];
async function sheetTab() {
  const root = h('div', {});
  const all = await api.dtList();
  const avail = SHEETS.filter(([, a]) => all.includes(a));
  let asset = avail[0] ? avail[0][1] : all[0], data = null, cols = new Set(), filter = '', page = 0;
  const box = h('div', { style: { maxHeight: '340px', overflow: 'auto', border: '1px solid #333', borderRadius: '6px' } });
  const chips = h('div', { class: 'chips' });
  const info = h('div', { class: 'hint' }, '');
  const cell = (row, k, v) => {
    const key = { asset, row, prop: k }; const cur = findEdit(key); const val = cur ? cur.value : v;
    let i;
    if (typeof v === 'boolean') { i = h('input', { type: 'checkbox' }); i.checked = !!val; i.addEventListener('change', () => { setEdit(key, i.checked, v); td.style.background = findEdit(key) ? '#3b4a2a' : ''; }); }
    else if (typeof v === 'number') { i = h('input', { type: 'number', step: 'any', value: num(val), style: { width: '90px' } }); i.addEventListener('change', () => { let x = parseFloat(i.value); if (Number.isInteger(v)) x = Math.round(x); setEdit(key, x, v); td.style.background = findEdit(key) ? '#3b4a2a' : ''; }); }
    else { i = h('input', { type: 'text', value: val ?? '', style: { width: '170px' } }); i.addEventListener('change', () => { setEdit(key, i.value, v); td.style.background = findEdit(key) ? '#3b4a2a' : ''; }); }
    const td = h('td', { style: { padding: '1px 4px', background: cur ? '#3b4a2a' : '' }, title: 'vanilla: ' + v }, i);
    return td;
  };
  const draw = () => {
    const names = Object.keys(data.rows).filter((n) => !filter || n.toLowerCase().includes(filter));
    const shown = names.slice(page * 60, page * 60 + 60); const fl = data.fields.filter((f) => cols.has(f));
    box.replaceChildren(h('table', { style: { borderCollapse: 'collapse', fontSize: '12px' } }, h('tr', {}, h('th', { style: { textAlign: 'left', padding: '2px 6px', position: 'sticky', top: 0, background: '#222' } }, 'row'), ...fl.map((f) => h('th', { style: { padding: '2px 6px', position: 'sticky', top: 0, background: '#222', fontWeight: 'normal' } }, f))),
      ...shown.map((n) => h('tr', {}, h('td', { style: { padding: '1px 6px', whiteSpace: 'nowrap' } }, n), ...fl.map((f) => (f in data.rows[n] ? cell(n, f, data.rows[n][f]) : h('td', {}, '')))))));
    info.textContent = names.length + ' rows' + (names.length > 60 ? ' (rows ' + (page * 60 + 1) + '-' + Math.min(names.length, page * 60 + 60) + ')' : '') + ', ' + fl.length + ' of ' + data.fields.length + ' columns shown';
  };
  const load = async () => {
    data = await api.dtGrid(asset); page = 0;
    const pref = ['bEnable', 'Type', 'DayType', 'PlaceType', 'ParentName', 'MaxLife', 'Poko', 'CarryWeightMin', 'CarryWeightMax', 'Price', 'Num', 'Count', 'LeafSpeed', 'FlowerSpeed'];
    cols = new Set(data.fields.filter((f) => pref.includes(f)).slice(0, 6)); if (cols.size < 3) data.fields.slice(0, 6).forEach((f) => cols.add(f));
    chips.replaceChildren(...data.fields.map((f) => h('span', { class: 'chip' + (cols.has(f) ? ' active' : ''), onclick: (ev) => { cols.has(f) ? cols.delete(f) : cols.add(f); ev.currentTarget.classList.toggle('active'); draw(); } }, f)));
    draw();
  };
  const flt = h('input', { type: 'text', placeholder: 'filter rows…', style: { width: '180px' }, oninput: (e) => { filter = e.target.value.toLowerCase(); page = 0; draw(); } });
  const sel = select('Table', avail.map(([l, a]) => ({ value: a, label: l })).concat([{ value: '__other', label: '— any other table —' }]), asset, async (v) => {
    if (v === '__other') { const pick = select('', all, all[0], async (t) => { asset = t; await load(); }); sel.after(pick); return; }
    asset = v; await load();
  });
  root.append(h('div', { class: 'hint' }, 'A spreadsheet view of the game\'s data tables: tick the columns you want, edit cells directly (changed cells turn green, hover shows the vanilla value). Typical uses: switch quests on/off, shop prices, start items, treasure values, enemy stats for all enemies at once.'),
    sel, h('div', { class: 'row' }, flt, button('◀', () => { if (page > 0) { page--; draw(); } }), button('▶', () => { page++; draw(); })), chips, box, info);
  await load();
  return root;
}

// ---------------------------------------------------------------- Any asset (effects, materials, UI, blueprints ...)
async function assetTab() {
  const root = h('div', {});
  let asset = null, exp = null;
  const results = h('div', { style: { maxHeight: '150px', overflow: 'auto', border: '1px solid #333', borderRadius: '6px', margin: '6px 0' } });
  const expSel = h('div', {}); const box = h('div', { style: { maxHeight: '320px', overflow: 'auto', border: '1px solid #333', borderRadius: '6px', padding: '4px', margin: '6px 0' } });
  const patchPath = (path) => path.reduce((s, seg) => (seg.startsWith('[') ? s + seg : s + (s ? '.' : '') + seg), '');
  const expand = async (path, holder, depth) => {
    const nodes = await api.assetNode(asset, exp, path);
    holder.replaceChildren(...nodes.map((n) => {
      const p = [...path, n.name];
      if (n.children !== undefined) {
        const sub = h('div', {}); let open = false;
        const t = h('span', { style: { cursor: 'pointer' } }, '▸ ' + n.name + ' (' + n.type + ', ' + n.children + ')');
        t.onclick = async () => { open = !open; t.textContent = (open ? '▾ ' : '▸ ') + n.name + ' (' + n.type + ', ' + n.children + ')'; if (open) await expand(p, sub, depth + 1); else sub.replaceChildren(); };
        return h('div', {}, h('div', { class: 'row', style: { paddingLeft: depth * 14 + 'px' } }, t), sub);
      }
      if (n.ref) {
        const key = { asset, export: exp, prop: patchPath(p) }; const cur = findEdit(key);
        const lab = h('span', { class: cur ? '' : 'muted', style: { fontSize: '11px' } }, cur ? '→ ' + cur.ref.package.replace('/Game/', '') : String(n.value));
        return h('div', { class: 'row' + (cur ? ' changed' : ''), style: { paddingLeft: depth * 14 + 'px' } }, h('label', {}, n.name), lab, button('change…', async () => {
          const target = await pickAsset(); if (!target) return;
          const ref = await api.assetRef(target); const ep = (await api.assetExportPath(asset, exp)).path;
          S.project.dataEdits = edits().filter((e) => !same(e, key)); S.project.dataEdits.push({ ...key, exportPath: ep, ref, value: ref.package, was: String(n.value) }); markDirty('json');
          lab.textContent = '→ ' + ref.package.replace('/Game/', ''); lab.className = ''; log('reference set: ' + n.name + ' → ' + ref.package, 'ok');
        }, 'mini'));
      }
      if (!n.editable) return h('div', { class: 'row', style: { paddingLeft: depth * 14 + 'px' } }, h('label', {}, n.name), h('span', { class: 'muted' }, String(n.value)));
      return h('div', { style: { paddingLeft: depth * 14 + 'px' } }, fieldRow(n.name, { type: n.type === 'bool' ? 'Bool' : n.type === 'int' ? 'Int' : n.type === 'float' ? 'Float' : 'Str', value: n.value, source: 'this' }, { asset, export: exp, prop: patchPath(p) }, {}));
    }));
  };
  const openExport = async (name) => { exp = name; box.replaceChildren(); await expand([], box, 0); };
  const clonesBox = h('div', {});
  const regClones = async () => { await api.assetClones(S.project.assetClones || []); clonesBox.replaceChildren(...((S.project.assetClones || []).length ? [h('div', { class: 'section' }, 'Your cloned assets (new assets under /Game/Carrot4/Custom/P4)')] : []),
    ...(S.project.assetClones || []).map((c, i) => h('div', { class: 'item' }, c.name + '  (copy of ' + c.src.split('/').pop() + ')', button('open', () => openAsset('Carrot4/Custom/P4/' + c.name), 'mini'), button('✕', () => { S.project.assetClones.splice(i, 1); markDirty('json'); regClones(); }, 'mini')))); };
  const openAsset = async (a) => {
    asset = a; await regClones(); const ex = await api.assetExports(a);
    expSel.replaceChildren(h('div', { class: 'hint' }, a), a.startsWith('Carrot4/Custom/P4/') ? null : button('Clone this asset as a NEW asset…', async () => {
      const nm = await promptBox('Clone asset', 'Name of the new asset', a.split('/').pop() + '_P4'); if (!nm) return;
      (S.project.assetClones ||= []).push({ src: a, name: nm.replace(/[^A-Za-z0-9_]/g, '') }); markDirty('json'); await regClones(); await openAsset('Carrot4/Custom/P4/' + nm.replace(/[^A-Za-z0-9_]/g, ''));
    }), select('Export', ex.map((e) => ({ value: e.name, label: e.name + '  (' + e.class + (e.rows ? ', ' + e.rows + ' rows' : '') + ', ' + e.props + ' properties)' })), ex.find((e) => e.props)?.name || ex[0].name, openExport));
    await openExport(ex.find((e) => e.props)?.name || ex[0].name);
  };
  const q = h('input', { type: 'text', placeholder: 'asset name, e.g. ER_Pikmin_HitRock, MI_stg_Soil, WBP_ , GPikminRed …', style: { width: '100%' } });
  const doSearch = async () => { const r = await api.assetSearch(q.value); results.replaceChildren(...r.map((a) => h('div', { class: 'item', onclick: () => openAsset(a) }, a.split('/').pop(), h('span', { class: 'sub' }, a.split('/').slice(1, -1).join('/')))), !r.length ? h('div', { class: 'hint' }, 'nothing found') : null); };
  q.addEventListener('keydown', (e) => { if (e.key === 'Enter') doSearch(); });
  root.append(h('div', { class: 'hint' }, 'Open ANY of the game\'s 65,000 assets: particle effect settings, material instances (colours, numbers), UI widgets, blueprints, levels. Change the numbers / switches / texts that already exist in the file; each change becomes an entry in Changes and is written into the mod on build. Object references cannot be edited here.'),
    h('div', { class: 'row' }, q, button('Search', doSearch, 'primary')), results, clonesBox, expSel, box);
  regClones();
  return root;
}

// asset picker for object references: search the game's assets or choose one of your clones
async function pickAsset() {
  const q = h('input', { type: 'text', placeholder: 'search an asset…', style: { width: '100%' } });
  const list = h('div', { style: { maxHeight: '220px', overflow: 'auto' } });
  let chosen = null;
  const show = (names) => list.replaceChildren(...names.map((a) => h('div', { class: 'item', onclick: (ev) => { chosen = a; list.querySelectorAll('.item').forEach((i) => i.classList.remove('sel')); ev.currentTarget.classList.add('sel'); } }, a.split('/').pop(), h('span', { class: 'sub' }, a.split('/').slice(1, -1).join('/')))));
  show((S.project.assetClones || []).map((c) => 'Carrot4/Custom/P4/' + c.name));
  q.addEventListener('keydown', async (e) => { if (e.key === 'Enter') show((S.project.assetClones || []).map((c) => 'Carrot4/Custom/P4/' + c.name).concat(await api.assetSearch(q.value))); });
  const r = await dialog('Point the reference at …', h('div', {}, h('div', { class: 'hint' }, 'Press Enter to search. Your clones are listed first.'), q, list), [{ label: 'Cancel', value: null }, { label: 'Use this asset', primary: true, onClick: () => (chosen ? chosen : false) }]);
  return r;
}

// ---------------------------------------------------------------- Save game tab
async function saveTab() {
  const root = h('div', {});
  // the save of the emulator the mods go to (2026-12-02: Eden-type emulators too - one save per emulator user; Ryujinx: copies 0 and 1, both written)
  const all = (await api.saves()).filter((s) => s.files.length), where = await api.savesWhere().catch(() => ({ emulator: 'Ryujinx', copies: ['0', '1'] }));
  const ryu = where.emulator === 'Ryujinx', users = [...new Set(all.map((s) => s.copy))];
  if (!all.length) return h('div', { class: 'hint' }, 'No Pikmin 4 save found in ' + where.emulator + '. Play the game there once (a save slot), then open this again.');
  let copy = users[0], file = 'single.sav'; const pending = new Map();
  const slotsOf = () => all.filter((s) => s.copy === copy).map((s) => s.slot);
  let slot = slotsOf()[0];
  const box = h('div', { style: { maxHeight: '300px', overflow: 'auto', border: '1px solid #333', borderRadius: '6px', padding: '4px', margin: '6px 0' } });
  const info = h('div', { class: 'hint' }, '');
  const valueInput = (n, path) => {
    const key = path.join('/');
    if (n.type === 'BoolProperty') { const c = h('input', { type: 'checkbox' }); c.checked = !!n.value; c.addEventListener('change', () => { pending.set(key, { path, value: c.checked }); upd(); }); return c; }
    const i = h('input', { type: ['FloatProperty', 'DoubleProperty'].includes(n.type) || typeof n.value === 'number' ? 'number' : 'text', step: 'any', value: n.value ?? '', style: { width: '150px' } });
    i.addEventListener('change', () => { pending.set(key, { path, value: i.type === 'number' ? parseFloat(i.value) : i.value }); upd(); }); return i;
  };
  const upd = () => { info.textContent = pending.size + ' pending change(s) — nothing is written until you press "Write changes".'; };
  const expand = async (path, holder, depth) => {
    const nodes = await api.saveTree(copy, slot, file, path);
    holder.replaceChildren(...nodes.slice(0, 400).map((n) => {
      const p = [...path, n.name];
      const row = h('div', { class: 'row', style: { paddingLeft: depth * 14 + 'px' } });
      if (n.children !== undefined) {
        const sub = h('div', {}); let open = false;
        const t = h('span', { style: { cursor: 'pointer' } }, '▸ ' + n.name + '  (' + n.type + ', ' + n.children + ')');
        t.onclick = async () => { open = !open; t.textContent = (open ? '▾ ' : '▸ ') + n.name + '  (' + n.type + ', ' + n.children + ')'; if (open) await expand(p, sub, depth + 1); else sub.replaceChildren(); };
        return h('div', {}, h('div', { class: 'row', style: { paddingLeft: depth * 14 + 'px' } }, t), sub);
      }
      row.append(h('label', { title: n.type }, n.name), n.editable ? valueInput(n, p) : h('span', { class: 'muted' }, String(n.value ?? '')));
      return row;
    }));
  };
  const load = () => { pending.clear(); upd(); expand([], box, 0); };
  const q = h('input', { type: 'text', placeholder: 'search a field name (e.g. MaxPikmins, Money, Day, Glow) …', style: { width: '260px' } });
  const doSearch = async () => {
    const hits = await api.saveSearch(copy, slot, file, q.value);
    box.replaceChildren(...hits.map((x) => h('div', { class: 'row' }, h('label', { title: x.path.join(' / ') }, x.path.slice(-2).join(' / ')), valueInput(x, x.path))), !hits.length ? h('div', { class: 'hint' }, 'nothing found') : null);
  };
  q.addEventListener('keydown', (e) => { if (e.key === 'Enter') doSearch(); });
  const write = async () => {
    if (!pending.size) return;
    const r = await api.saveSet(slot, file, [...pending.values()], ryu ? undefined : copy);
    log('save edited (' + pending.size + ' values, copies ' + r.copies.join('+') + '), backup: ' + r.backup, 'ok'); pending.clear(); upd();
  };
  root.append(h('div', { class: 'hint' }, 'Edit your ' + where.emulator + ' save' + (ryu ? ' (both copies)' : '') + '. Close ' + where.emulator + ' first. A backup of every file is stored in the folder p4-save-backups in your home folder before anything is written. Maps and other unmodelled blocks are read-only.'),
    !ryu && users.length > 1 ? h('div', { class: 'row' }, select('Emulator user', users.map((u) => ({ value: u, label: 'user ' + u.slice(0, 8) })), copy, (v) => { copy = v; slot = slotsOf()[0]; load(); })) : null,
    h('div', { class: 'row' }, select('Slot', slotsOf(), slot, (v) => { slot = v; load(); }), select('File', ['single.sav', 'quest.sav', 'player.sav', 'prepo.sav'], file, (v) => { file = v; load(); })),
    h('div', { class: 'row' }, q, button('Search', doSearch), button('Browse all', load)), box, info, h('div', { class: 'row' }, button('Write changes', write, 'primary')));
  load();
  return root;
}

// ---------------------------------------------------------------- Changes tab
function changesTab() {
  const root = h('div', {});
  const out = h('pre', { style: { maxHeight: '150px', overflow: 'auto', background: '#14161a', padding: '6px', fontSize: '11px', whiteSpace: 'pre-wrap' } }, '');
  const draw = () => {
    root.replaceChildren(
      h('div', { class: 'section' }, 'All game-data changes in this project (' + edits().length + ')'),
      h('div', { class: 'row' }, button('Export as balance pack…', () => download(S.name + '-balance.json', JSON.stringify({ format: 'p4-balance', edits: edits() }, null, 1), 'application/json')),
        button('Import balance pack…', async () => { const f = await pickFile('.json'); if (!f) return; const d = JSON.parse(await f.text()); if (d.format !== 'p4-balance') { log('not a balance pack', 'error'); return; } for (const e of d.edits) { S.project.dataEdits = edits().filter((x) => !same(x, e)); S.project.dataEdits.push(e); } markDirty('json'); draw(); log('imported ' + d.edits.length + ' changes', 'ok'); }),
        button('Revert everything', () => { S.project.dataEdits = []; markDirty('json'); draw(); }, 'danger')),
      h('div', { class: 'section' }, 'Profiles (named sets of changes)'),
      h('div', { class: 'hint' }, 'Save the current changes as a profile (e.g. "easy", "hard"), load or ADD one later (adding merges: same field = the profile wins), compare two profiles.'),
      h('div', { class: 'row' }, h('input', { type: 'text', placeholder: 'profile name', style: { width: '160px' }, id: 'gd-prof' }), button('Save current as profile', () => { const n = document.getElementById('gd-prof').value.trim(); if (!n) return; (S.project.profiles ||= {})[n] = JSON.parse(JSON.stringify(edits())); markDirty('json'); draw(); })),
      ...Object.entries(S.project.profiles || {}).map(([n, list]) => h('div', { class: 'item' }, n + ' (' + list.length + ' changes)',
        button('load', () => { S.project.dataEdits = JSON.parse(JSON.stringify(list)); markDirty('json'); draw(); }, 'mini'),
        button('add', () => { for (const e of list) { S.project.dataEdits = edits().filter((x) => !same(x, e)); S.project.dataEdits.push(JSON.parse(JSON.stringify(e))); } markDirty('json'); draw(); }, 'mini'),
        button('differs from current', () => { const cur = edits(); const diff = []; for (const e of list) { const c = cur.find((x) => same(x, e)); if (!c) diff.push('only in profile: ' + e.prop + ' = ' + e.value); else if (c.value !== e.value) diff.push(e.prop + ': current ' + c.value + ' / profile ' + e.value); } for (const c of cur) if (!list.find((x) => same(x, c))) diff.push('only current: ' + c.prop + ' = ' + c.value); out.textContent = diff.join('\n') || 'identical'; }, 'mini'),
        button('✕', () => { delete S.project.profiles[n]; markDirty('json'); draw(); }, 'mini'))),
      h('div', { class: 'section' }, 'Something crashed? Explain an emulator log'),
      h('div', { class: 'row' }, button('Analyse a log file…', async () => {
        const f = await pickFile('.log,.txt'); if (!f) return; const r = await api.analyzeLog((await f.text()).slice(-4000000));
        out.textContent = r.tip ? r.tip : (r.findings.length ? r.findings.map((x) => 'line ' + x.line + ': ' + x.text + '\n   → ' + x.explanation).join('\n\n') : 'nothing known found in ' + r.lines + ' lines. Last lines:\n' + r.tail.join('\n'));
      }), (() => { const s = h('span', { class: 'hint' }, 'logs: the emulator\'s Logs folder (File > Open Logs Folder; turn on "Enable Logging to File" in its settings)');
        api.savesWhere().then((w) => { if (w && w.emulator !== 'Ryujinx' && w.logs) s.textContent = w.logs.replace('The log is empty. ', 'logs: '); }).catch(() => {}); return s; })()),
      h('div', { class: 'section' }, 'Build a mod from these changes only (no map, takes a second)'),
      h('div', { class: 'row' }, h('label', {}, 'Mod name'), h('input', { type: 'text', value: S.project.dataModName || (S.name + '-data'), style: { width: '200px' }, onchange: (e) => { S.project.dataModName = e.target.value; markDirty('json'); } }),
        button('Build data mod', async () => {
          await saveProject();
          const o = { ...(S.project.build || {}), skipGeometry: true, includeEntities: false, modName: (S.project.dataModName || S.name + '-data').trim().replace(/ /g, '-'), install: true, release: true };
          out.textContent = '';
          try {
            const { job } = await api.exportStart({ project: S.name, options: o }); let since = 0;
            for (;;) { const j = await api.job(job, since); since = j.next; if (j.log.length) out.textContent += j.log.join('\n') + '\n'; if (j.done) { log(j.ok ? 'data mod built' : 'data mod FAILED', j.ok ? 'ok' : 'error'); break; } await new Promise((r) => setTimeout(r, 400)); }
          } catch (e) { out.textContent += 'error: ' + e.message; }
        }, 'primary'), button('Check conflicts with installed mods', async () => {
          try { const r = await api.modConflicts((S.project.dataModName || S.name + '-data').trim().replace(/ /g, '-')); out.textContent = r.conflicts.length ? r.conflicts.map((c) => c.mod + ':\n' + c.issues.map((i) => '  [' + i.severity + '] ' + i.kind + ' (' + i.detail + ') - ' + i.hint).join('\n')).join('\n') : 'no conflicts with the ' + r.checkedAgainst + ' other installed mods'; } catch (e) { out.textContent = 'build and install the mod first (' + e.message + ')'; }
        })), out,
      ...edits().map((e, i) => h('div', { class: 'item' }, e.asset.split('/').pop() + (e.row ? ' / ' + e.row : '') + ' / ' + e.prop + ':  ' + (e.was === null || e.was === undefined ? 'default' : e.was) + ' → ' + e.value, button('✕', () => { S.project.dataEdits.splice(i, 1); markDirty('json'); draw(); }, 'mini'))),
      !edits().length ? h('div', { class: 'hint' }, 'Nothing changed yet. Edits are written into the mod when you build; the game files are never touched.') : null);
  };
  draw();
  return root;
}

export async function gameDataDialog() {
  if (!S.project) { log('open a project first', 'warn'); return; }
  const tabs = { 'Pikmin': pikminTab, 'Enemies': tekiTab, 'Spreadsheet': sheetTab, 'Tables & search': searchTab, 'Any asset': assetTab, 'Save game': saveTab, 'Changes': changesTab };
  const tabsEl = h('div', { class: 'tabs' }); const box = h('div', { style: { minHeight: '420px' } });
  let cur = 'Pikmin';
  const show = async (n) => {
    cur = n; tabsEl.replaceChildren(...Object.keys(tabs).map((t) => h('span', { class: 'tab' + (t === cur ? ' active' : ''), onclick: () => show(t) }, t)));
    box.replaceChildren(h('div', { class: 'muted' }, 'loading…'));
    try { box.replaceChildren(await tabs[n]()); } catch (e) { box.replaceChildren(h('div', { class: 'hint' }, 'Error: ' + e.message)); log('game data: ' + e.message, 'error'); }
  };
  const p = dialog('Game data (Pikmin, enemies, tables)', h('div', { style: { width: 'min(1000px, 86vw)' } }, h('div', { class: 'hint' }, 'Change how the game itself behaves. Everything here is stored in your project and written into the mod on build. Changed values are highlighted; ↺ goes back to vanilla.'), tabsEl, box));
  document.querySelectorAll('#dialogs .dialog').forEach((d) => { d.style.maxWidth = '94vw'; });
  show(cur);
  return p;
}
