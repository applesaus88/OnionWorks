// Caves window: every cave grouped by its overworld area; floors (open one for editing), names, and the cave / floor table rows.
import { S, markDirty } from './state.js';
import { h, log, button, section } from './util.js';
import { openWorkspace, frow } from './workspace.js';
import { tableField, settingRow } from './enemies_ui.js';
import * as V1 from './v1.js';

const get = (u) => fetch(u).then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
let cur = null;
export async function cavesWindow(id) {
  if (!S.project) { log('open a project first', 'warn'); return; }
  const L = await get('/api/caves');
  openWorkspace('Caves', { sub: L.length + ' caves · ' + L.reduce((a, c) => a + c.floors.length, 0) + ' floors', list: (listEl, body) => {
    const draw = () => {
      const areas = [...new Set(L.map((c) => c.areaName))];
      listEl.replaceChildren(...areas.map((a) => h('div', {}, h('div', { class: 'subsec' }, a), h('div', { class: 'ws-items' }, L.filter((c) => c.areaName === a).map((c) => h('div', { class: 'item' + (cur === c.id ? ' sel' : ''), onclick: () => { cur = c.id; draw(); show(body); } },
        c.floors[0] && c.floors[0].map ? V1.mapThumb(c.floors[0].map) : null, c.name, h('span', { class: 'sub' }, c.id + ' · ' + c.floors.length + (c.floors.length > 1 ? ' floors' : ' floor')))))))); };
    draw(); if (id) { cur = id; draw(); show(body); }
  } });
}
async function show(body) {
  body.replaceChildren(h('div', { class: 'muted' }, 'loading…'));
  const d = await get('/api/cave?id=' + encodeURIComponent(cur));
  const ent = { cls: 'cave:' + d.id };
  body.replaceChildren(
    h('div', { class: 'qhead' }, h('div', {}, h('div', { class: 'insname' }, d.name), h('div', { class: 'muted' }, d.id + ' · in ' + d.areaName))),
    h('div', { class: 'qgrid' },
      h('div', {}, ...d.tables.map((t) => h('div', { class: 'qsec' }, section(t.label), ...t.fields.map((f) => tableField(t, f, ent)),
        ...(t.deep || []).map((r) => settingRow(ent, { asset: t.table, row: t.row }, r, () => true)),
        t.other.length ? h('div', { class: 'hint' }, 'Also: ' + t.other.join(', ')) : null))),
      h('div', {}, h('div', { class: 'qsec' }, section('Floors'), ...d.floors.map((f) => h('div', { class: 'item floorrow' }, V1.mapThumb(f.map), h('b', {}, f.name), h('span', { class: 'sub' }, f.floor),
        button('edit this floor', async () => { (await import('./workspace.js')).closeWorkspace(); V1.openGameMapDialog(f.map); }, 'mini')))),
        h('div', { class: 'qsec' }, section('Names'), ...d.texts.map((t) => {
          const ov = (S.project.texts || []).find((x) => x.table === t.table && x.key === t.key);
          const inp = h('input', { type: 'text', value: ov ? ov.text : t.text, style: { width: '100%' }, onchange: (e) => { S.project.texts = (S.project.texts || []).filter((x) => !(x.table === t.table && x.key === t.key)); if (e.target.value !== t.text) S.project.texts.push({ table: t.table, key: t.key, text: e.target.value }); markDirty('json'); } });
          return frow(t.label, inp, { changed: !!ov });
        })),
        h('div', { class: 'qsec hint' }, 'A brand-new cave next to the vanilla ones: open a floor for editing (or make a map from scratch) and use Build ▸ "Add as a NEW cave".'))));
}
