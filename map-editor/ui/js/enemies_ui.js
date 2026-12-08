// Enemies window: every enemy type with its picture; all of its settings (behaviour, movement, health & hits, Pikmin interaction, collision,
// class defaults), every data-table row, Piklopedia texts and where it is placed. Changes are project dataEdits / texts (one mod).
import { S, markDirty } from './state.js';
import { h, log, button, select, section, dialog, textfield, niceNumber } from './util.js';
import { openWorkspace, frow, changesButton } from './workspace.js';
import * as V1 from './v1.js';
import { api } from './api.js';

const get = (u) => fetch(u).then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
const TABS = ['Overview', 'Stats & tables', 'Behaviour', 'Movement', 'Health & hits', 'Pikmin interaction', 'Collision', 'Model', 'Other parts', 'General', 'Texts', 'Where it is'];
const NICE = { Poko: 'Value (Pokos)', Kira: 'Sparklium', MaxLife: 'Max life', CarryWeightMin: 'Pikmin needed to carry', CarryWeightMax: 'Max carriers', CarryWeightMinVs: 'Carriers needed (Dandori Battle)', CarryWeightMaxVs: 'Max carriers (Dandori Battle)', PlayerDamage: 'Damage to the Captain', OtherDamage: 'Damage to others', CarryIncPikmins: 'Extra carriers', VsScore: 'Dandori Battle score' };
let lastShown = null;
let LIST = [], q = '', cur = null, tab = 'Overview', showDefaults = false, fq = '', kind = 'Enemy';
const P = () => S.project;
const DE = () => (P().dataEdits ||= []);
const same = (a, b) => a.asset === b.asset && (a.export || '') === (b.export || '') && (a.row || '') === (b.row || '') && a.prop === b.prop;
const findEdit = (k) => DE().find((e) => same(e, k));
function setEdit(key, value, was, extra) {
  const D = DE(); const i = D.findIndex((e) => same(e, key)); if (i >= 0) D.splice(i, 1);
  if (value !== was && !(value === '' || value === null)) D.push({ ...key, ...extra, value, was: was ?? null });
  markDirty('json');
}

export async function enemiesWindow(focusCls) {
  if (!S.project) { log('open a project first (the enemy changes are saved in it)', 'warn'); return; }
  LIST = await get('/api/enemies');
  for (const e of (S.project.enemies || []).filter((x) => x.base && !x.apex)) {           // your own copies (Enemy designer / Copy as a new enemy)
    const n = 'GTekP4' + String(e.id).replace(/[^A-Za-z0-9]/g, '').slice(0, 10);
    const base = LIST.find((x) => x.cls === e.base) || {};
    LIST.unshift({ cls: e.base.split('.')[0].replace(/[^/]+$/, '') + n + '.' + n + '_C', name: e.name, short: n, icon: base.icon, mesh: base.mesh, glyph: base.glyph, custom: 'project', base: e.base, clone: e.id, kind: 'Enemy' });
  }
  openWorkspace('Enemies, Pikmin & treasures', { sub: LIST.length + ' types · changes are part of this project\'s mod and apply to every map', list: (listEl, body) => {
    const draw = () => {
      const f = q.toLowerCase();
      const kindOf = (x) => (x.custom ? 'Custom' : x.kind || 'Enemy');
      const shown = LIST.filter((x) => (f ? (x.name + ' ' + x.short).toLowerCase().includes(f) : kindOf(x) === kind));
      listEl.replaceChildren(h('input', { type: 'search', placeholder: 'Search all creatures…', value: q, oninput: (e) => { q = e.target.value; draw(); } }),
        h('div', { class: 'chips groupchips' }, [['Enemy', 'Enemies'], ['Pikmin', 'Pikmin'], ['Treasure', 'Treasures'], ['Custom', 'Custom']].map(([k, l]) => h('span', { class: 'chip' + (k === kind && !q ? ' active' : ''), onclick: () => { kind = k; q = ''; draw(); } }, l, h('b', {}, String(LIST.filter((x) => kindOf(x) === k).length))))),
        h('div', { class: 'egrid' }, shown.map((x) => h('div', { class: 'tile' + (cur && cur.cls === x.cls ? ' sel' : '') + (DE().some((e) => e.enemy === x.cls) ? ' edited' : ''), title: x.short,
          onclick: () => { cur = x; draw(); showEnemy(body, x); } }, V1.picture(x, 52), h('div', { class: 'tname' }, x.name), x.custom ? h('div', { class: 'tbadge' }, 'custom') : null))));
    };
    draw();
    const head = document.querySelector('.ws-head');
    const b = changesButton(() => DE().filter((e) => e.enemy || /DT_TekiParameter|Placeables\/(Teki|Pikmin)/.test(e.asset)),
      (e) => (LIST.find((x) => x.cls === e.enemy) || {}).name + ' · ' + (e.row ? e.row + ' · ' : '') + e.prop + ' = ' + e.value + (e.was != null ? ' (was ' + e.was + ')' : ''),
      (e) => { const D = DE(); D.splice(D.indexOf(e), 1); markDirty('json'); }, () => enemiesWindow(cur && cur.cls));
    head.insertBefore(b, head.lastChild);
    const start = focusCls && LIST.find((x) => x.cls === focusCls);
    if (start) { cur = start; kind = start.custom ? 'Custom' : start.kind || 'Enemy'; draw(); showEnemy(body, start); }
  } });
}

async function showEnemy(body, it) {
  body.replaceChildren(h('div', { class: 'muted' }, 'loading ' + it.name + '…'));
  let d;
  try { d = await get('/api/enemy?cls=' + encodeURIComponent(it.cls) + (it.clone ? '&base=' + encodeURIComponent(it.base) + '&clone=' + encodeURIComponent(it.clone) : '')); } catch (e) { body.replaceChildren(h('div', { class: 'lvl-error' }, e.message)); return; }
  const redraw = () => showEnemy(body, it);
  const apex = d.custom === 'apex' && d.apexId;
  const tabsOn = (apex ? ['Apex settings'] : []).concat(TABS.filter((t) => ['Overview', 'Stats & tables', 'Texts', 'Where it is'].includes(t) || d.components.some((c) => c.tab === t)));
  if (apex && lastShown !== it.cls) tab = 'Apex settings';
  lastShown = it.cls;
  if (!tabsOn.includes(tab)) tab = 'Overview';
  const head = h('div', { class: 'qhead' }, V1.picture(it, 64), h('div', {}, h('div', { class: 'insname' }, it.name || d.name), h('div', { class: 'muted' }, (d.cid ? 'CID ' + d.cid + ' · ' : '') + d.asset.split('/').pop() + (d.source !== d.cls ? ' · built on ' + d.source.split('.').pop().replace('_C', '') : ''))),
    h('span', { class: 'grow' }), d.requires ? h('span', { class: 'tag warn' }, 'needs mod ' + d.requires) : null);      // no 'copy as a new enemy / treasure' (user 2026-10-21: edit what is there, no making new things)
  const SIMPLE_TABS = ['Apex settings', 'Overview', 'Texts', 'Where it is'];           // the raw component / table tabs are Expert-only
  if (document.body.classList.contains('simple') && !SIMPLE_TABS.includes(tab)) tab = apex ? 'Apex settings' : 'Overview';
  const tabs = h('div', { class: 'tabs2' }, tabsOn.map((t) => h('span', { class: 'tab' + (t === tab ? ' active' : '') + (SIMPLE_TABS.includes(t) ? '' : ' adv'), onclick: () => { tab = t; redraw(); } }, t)));
  const filter = h('div', { class: 'row' }, h('input', { type: 'search', placeholder: 'filter settings…', value: fq, oninput: (e) => { fq = e.target.value; pane.replaceChildren(...content()); } }),
    h('label', { class: 'muted' }, h('input', { type: 'checkbox', checked: showDefaults, onchange: (e) => { showDefaults = e.target.checked; pane.replaceChildren(...content()); } }), ' also show settings that use the built-in default'));
  const pane = h('div', {});
  const content = () => {
    if (tab === 'Apex settings') return [apexView(d, redraw)];
    if (tab === 'Overview') return overview(d, it);
    if (tab === 'Stats & tables') return tablesView(d);
    if (tab === 'Texts') return textsView(d);
    if (tab === 'Where it is') return placedView(d);
    return d.components.filter((c) => c.tab === tab).map((c) => componentView(d, c));
  };
  pane.replaceChildren(...content());
  if (d.readonly && tab !== 'Apex settings') pane.querySelectorAll('input,select,textarea').forEach((x) => (x.disabled = true));
  body.replaceChildren(...[head, d.readonly && tab !== 'Apex settings' ? h('div', { class: 'lvl-warn' }, d.readonly) : null, tabs, ['Overview', 'Texts', 'Where it is', 'Apex settings'].includes(tab) ? null : filter, pane].filter(Boolean));
}

function overview(d, it) {
  const tp = d.tables.find((t) => /DT_(TekiParameter|OtakaraParameter)$/.test(t.table) && t.row === d.cid);
  const key = ['MaxLife', 'PlayerDamage', 'OtherDamage', 'CarryWeightMin', 'CarryWeightMax', 'Poko', 'Kira'];   // Kira = Sparklium value
  const vals = tp ? Object.fromEntries(tp.fields.map((f) => [f.name, f])) : {};
  const nEd = DE().filter((e) => e.enemy === d.cls).length;
  if (d.tables.length && !tp) { /* no main stat row */ }
  return [h('div', { class: 'qgrid' },
    h('div', { class: 'qsec' }, section('Main numbers'), ...(tp ? key.filter((k) => vals[k]).map((k) => tableField(tp, vals[k], d)) : [h('div', { class: 'hint' }, 'No stat row.')]),
      h('div', { class: 'hint' }, 'Everything else is in the tabs above. Changes affect every ' + d.name + ' in the game while the mod is on.')),
    h('div', { class: 'qsec' }, section('This ' + (it.kind || 'enemy').toLowerCase()), h('div', {}, (d.texts.find((t) => t.table === 'GenseiDesc') || {}).text || ''),
      h('div', { class: 'hint' }, d.placed.reduce((a, b) => a + b.count, 0) + ' placed in ' + d.placed.length + ' maps · ' + d.components.length + ' parts with ' + d.components.reduce((a, c) => a + c.rows.length, 0) + ' settings · ' + nEd + ' changed in this project')))];
}

export function tableField(t, f, d) {
  const key = { asset: t.table, row: t.row, prop: f.name };
  const ed = findEdit(key); const cur = ed ? ed.value : f.value;
  let inp;
  if (f.type === 'Bool') { inp = h('input', { type: 'checkbox' }); inp.checked = !!cur; inp.onchange = () => { setEdit(key, inp.checked, f.value, { enemy: d.cls }); row.classList.toggle('changed', inp.checked !== f.value); }; }
  else if (f.type === 'Str') inp = h('input', { type: 'text', value: cur, onchange: (e) => { setEdit(key, e.target.value, f.value, { enemy: d.cls }); row.classList.toggle('changed', e.target.value !== f.value); } });
  else inp = h('input', { type: 'number', step: f.type === 'Int' ? '1' : 'any', value: cur, onchange: (e) => { const v = f.type === 'Int' ? Math.round(+e.target.value) : +e.target.value; setEdit(key, v, f.value, { enemy: d.cls }); row.classList.toggle('changed', v !== f.value); } });
  const row = frow(NICE[f.name] || f.name.replace(/([a-z])([A-Z])/g, '$1 $2'), h('span', { class: 'fwrap' }, inp, h('span', { class: 'muted small' }, 'game: ' + niceNumber(f.value))), { changed: !!ed, hint: t.table.split('/').pop() + ' · ' + t.row });
  return row;
}

function tablesView(d) {
  if (!d.tables.length) return [h('div', { class: 'hint' }, 'No data-table rows for this enemy.')];
  const f = fq.toLowerCase();
  return d.tables.map((t) => h('div', { class: 'qsec' }, section(t.table.split('/').pop().replace('DT_', '') + ' · ' + t.row),
    ...t.fields.filter((x) => !f || x.name.toLowerCase().includes(f)).map((x) => tableField(t, x, d)),
    ...(t.deep || []).filter((r) => !f || r.path.toLowerCase().includes(f)).map((r) => settingRow(d, { asset: t.table, export: undefined, row: t.row }, r, () => true)),
    t.other.length ? h('div', { class: 'hint' }, 'Also in this row (lists / positions, edit in Game ▸ data tables): ' + t.other.join(', ')) : null));
}

function componentView(d, c) {
  const f = fq.toLowerCase();
  const locked = c.sharedWith.length > 12 || c.forbidden;
  const rows = c.rows.filter((r) => (showDefaults || r.source !== 'default' || findEdit({ asset: c.asset, export: c.export, prop: r.path })) && (!f || r.path.toLowerCase().includes(f)));
  const groups = {};
  rows.forEach((r) => { (groups[r.group || 'Main'] ||= []).push(r); });
  const unlock = h('input', { type: 'checkbox', disabled: !!c.forbidden });
  return h('div', { class: 'qsec' }, section(c.cls.replace(/Component$/, '') + (c.definedIn && c.definedIn !== 'this enemy' ? '  (from ' + c.definedIn + ')' : '')),
    c.sharedWith.length ? h('div', { class: locked ? 'lvl-warn' : 'hint' }, 'This part belongs to ' + c.definedIn + ': a change also affects ' + c.sharedWith.length + ' enemies (' + c.sharedWith.slice(0, 8).join(', ') + (c.sharedWith.length > 8 ? ' …' : '') + ').',
      c.forbidden ? h('b', {}, ' Locked: changing this shared base crashed the game at start-up before.') : locked ? h('label', {}, ' ', unlock, ' allow changes (risky: editing shared base classes has crashed the game before)') : null) : null,
    !rows.length ? h('div', { class: 'hint' }, 'All settings of this part use the built-in default. Tick "also show settings that use the built-in default" to change them.') : null,
    ...Object.entries(groups).map(([g, rs]) => h('details', { open: Object.keys(groups).length < 6 }, h('summary', {}, g + ' (' + rs.length + ')' + (d.help[g] ? '  · ' + d.help[g] : '')), ...rs.map((r) => settingRow(d, c, r, () => !locked || unlock.checked)))));
}

export function settingRow(d, c, r, allowed) {
  const key = c.row ? { asset: c.asset, row: c.row, prop: r.path } : { asset: c.asset, export: c.export, prop: r.path };
  const ed = findEdit(key);
  const cur = ed ? ed.value : r.value;
  const extra = { type: r.kind, enemy: d.cls, ...(r.enumName ? { enum: r.enumName } : {}), ...(Object.keys(r.parents || {}).length ? { parents: r.parents } : {}) };
  const commit = (v) => { if (!allowed()) { log(c.forbidden ? 'this shared part is locked' : 'tick "allow changes" first', 'warn'); return false; } setEdit(key, v, r.value, extra); row.classList.toggle('changed', v !== r.value); return true; };
  let inp;
  if (r.readonly || c.forbidden) inp = h('span', { class: 'muted' }, String(cur ?? 'default'));
  else if (r.type === 'Bool') { inp = h('input', { type: 'checkbox' }); inp.checked = !!cur; inp.onchange = () => { if (!commit(inp.checked)) inp.checked = !inp.checked; }; }
  else if (r.enum && r.enum.length) {
    const pre = typeof r.value === 'string' && r.value.includes('::') ? r.value.split('::')[0] + '::' : r.enumName + '::';
    inp = select('', [{ value: '', label: cur == null ? '(default)' : '' }, ...r.enum.map((x) => ({ value: pre + x, label: x }))], cur ?? '', (v) => v && commit(v));
  } else if (['Float', 'Double', 'Int', 'Int64', 'UInt32', 'Int16', 'UInt16', 'Int8', 'Byte'].includes(r.type)) {
    inp = h('input', { type: 'number', step: r.type === 'Float' || r.type === 'Double' ? 'any' : '1', value: cur ?? '', placeholder: 'default', style: { width: '110px' },
      onchange: (e) => { if (e.target.value === '') return; commit(r.type === 'Float' || r.type === 'Double' ? +e.target.value : Math.round(+e.target.value)); } });
  } else inp = h('input', { type: 'text', value: cur ?? '', placeholder: 'default', onchange: (e) => commit(e.target.value) });
  const row = frow(r.path.split('.').slice(1).join(' › ') || r.path, h('span', { class: 'fwrap' }, inp, h('span', { class: 'muted small' }, r.source === 'default' ? 'default' : r.source === 'parent' ? 'from base: ' + niceNumber(r.value) : 'game: ' + niceNumber(r.value))),
    { changed: !!ed, hint: c.export + ' · ' + r.path + (r.readonly ? ' · ' + r.readonly : ''), reset: () => { setEdit(key, r.value, r.value, extra); row.classList.remove('changed'); } });
  return row;
}

function textsView(d) {
  return [h('div', { class: 'qsec' }, section('Piklopedia texts (English US + UK)'), ...d.texts.map((t) => {
    const ov = (P().texts || []).find((x) => x.table === t.table && x.key === t.key);
    const ta = h('textarea', { rows: t.table.includes('Desc') ? 4 : 1, style: { width: '100%' } }, ov ? ov.text : t.text);
    ta.onchange = () => { P().texts = (P().texts || []).filter((x) => !(x.table === t.table && x.key === t.key)); if (ta.value !== t.text) P().texts.push({ table: t.table, key: t.key, text: ta.value }); markDirty('json'); };
    return frow(t.label, ta, { changed: !!ov, hint: t.table + ' · ' + t.key });
  }))];
}

function placedView(d) {
  if (!d.placed.length) return [h('div', { class: 'hint' }, 'The game does not place this enemy in any map' + (d.custom ? ' (custom creature: place it on a map from the Objects list).' : '.'))];
  return [h('div', { class: 'qsec' }, section('Placed in ' + d.placed.length + ' maps'), ...d.placed.map((p) => h('div', { class: 'item' }, h('b', {}, V1.mapName(p.map)), h('span', { class: 'sub' }, p.count + '× (' + p.entries + ' entries)'),
    button('edit this map', async () => { (await import('./workspace.js')).closeWorkspace(); V1.openGameMapDialog(p.map); }, 'mini'))))];
}



// ---- Apex creatures: the values of the creature's own definition file (the user's own mod), saved there and rebuilt as its mod
function apexView(d, redraw) {
  const root = h('div', {}, h('div', { class: 'muted' }, 'loading the definition…'));
  const pend = new Map();
  let texts = null;
  const post = (b) => fetch('/api/apex-form', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(b) }).then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
  const field = (f) => {
    let inp;
    const mark = (v) => { if (JSON.stringify(v) === JSON.stringify(f.value)) pend.delete(f.key); else pend.set(f.key, v); row.classList.toggle('changed', pend.has(f.key)); save1.disabled = save2.disabled = !pend.size && !texts; };
    if (!f.editable) inp = h('span', { class: 'muted' }, String(f.value));
    else if (f.type === 'bool') { inp = h('input', { type: 'checkbox' }); inp.checked = !!f.value; inp.onchange = () => mark(inp.checked); }
    else if (f.type === 'list') inp = h('input', { type: 'text', value: f.value.join(', '), onchange: (e) => mark(e.target.value.split(',').map((x) => +x.trim())) });
    else inp = h('input', { type: 'number', step: f.type === 'int' ? '1' : 'any', value: f.value, onchange: (e) => mark(f.type === 'int' && Number.isInteger(+e.target.value) ? Math.round(+e.target.value) : +e.target.value) });
    const row = frow(f.label, h('span', { class: 'fwrap' }, inp, f.problem ? h('span', { class: 'lvl-error small' }, f.problem) : null),
      { hint: f.key + ' · source: ' + (f.source || 'none') });
    row.dataset.key = f.key;
    return row;
  };
  const log2 = h('pre', { class: 'apex-log', style: { maxHeight: '220px', overflow: 'auto', fontSize: '11px', whiteSpace: 'pre-wrap', display: 'none' } });
  const doSave = async (build) => {
    try {
      const r = await post({ id: d.apexId, edits: [...pend].map(([key, value]) => ({ key, value })), texts });
      log('Apex ' + r.name + ': ' + (r.changed.length ? r.changed.length + ' value(s) saved to its definition' : 'texts saved'), 'ok');
      pend.clear(); texts = null;
      if (!build) { redraw(); return; }
      if (r.status.blocks) { log('Apex build not started: ' + r.status.text, 'warn'); redraw(); return; }
      log2.style.display = ''; log2.textContent = 'building apex-' + d.apexId + ' (a few minutes)…\n';
      const { job } = await api.efwBuild(d.apexId, { install: true });
      let since = 0;
      for (;;) {
        const j = await api.job(job, since); since = j.next;
        if (j.log.length) { log2.textContent += j.log.join('\n') + '\n'; log2.scrollTop = log2.scrollHeight; }
        if (j.done) { log2.textContent += j.ok ? '\nDONE - installed; restart the game in ' + ((window.P4 && window.P4.S.info && window.P4.S.info.install && window.P4.S.info.install.kind === 'emulator') ? window.P4.S.info.install.name : 'the emulator') + ' to see it' : '\nFAILED'; log('Apex build ' + (j.ok ? 'done' : 'failed'), j.ok ? 'ok' : 'error'); break; }
        await new Promise((res) => setTimeout(res, 1500));
      }
    } catch (e) { log('Apex: ' + e.message, 'error'); }
  };
  const save1 = button('Save to the creature', () => doSave(false));
  const save2 = button('Save, rebuild + install its mod', () => doSave(true), 'primary');
  save1.disabled = save2.disabled = true;
  fetch('/api/apex-form?id=' + encodeURIComponent(d.apexId)).then((r) => r.json()).then((F) => {
    if (F.error) { root.replaceChildren(h('div', { class: 'lvl-error' }, F.error)); return; }
    const tx = (k, label, area) => {
      const inp = h(area ? 'textarea' : 'input', { rows: area ? 4 : undefined, type: area ? undefined : 'text', style: { width: '100%' }, onchange: (e) => { texts = { ...(texts || F.texts), [k]: e.target.value }; save1.disabled = save2.disabled = false; } });
      inp.value = F.texts[k] || '';
      return frow(label, inp);
    };
    root.replaceChildren(
      h('div', { class: F.status.blocks ? 'lvl-warn' : 'hint' }, 'Build check: ' + F.status.text + (F.status.open.length ? ' - ' + F.status.open.slice(0, 3).join(' · ') : '')),
      h('div', { class: 'hint' }, 'These values live in ' + F.file + ' (your own mod apex-' + F.id + '). A value you change here is saved as your choice (source: your words "I can edit the mods for the editor"), so it passes the build check. The old file is backed up first.'),
      h('div', { class: 'row' }, save1, save2), log2,
      h('div', { class: 'qgrid' },
        ...F.sections.map((s) => h('div', { class: 'qsec apex-sec' }, section(s.label), s.note ? h('div', { class: 'hint' }, s.note) : null, ...s.fields.map(field))),
        F.hasPiklopedia ? h('div', { class: 'qsec apex-sec' }, section('Piklopedia'), tx('name', 'Name'), tx('scientific', 'Scientific name'), tx('family', 'Family'), tx('description', 'Description', true)) : null));
  }).catch((e) => root.replaceChildren(h('div', { class: 'lvl-error' }, e.message)));
  return root;
}
