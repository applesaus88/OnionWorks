// Game rules window: game-wide tables (start presets, shop, items, Pikmin speeds, Dandori Battle, camera ...), every row editable.
import { S } from './state.js';
import { h, log, section } from './util.js';
import { openWorkspace } from './workspace.js';
import { tableField, settingRow } from './enemies_ui.js';

const get = (u) => fetch(u).then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
let cur = null, q = '';
export async function rulesWindow() {
  if (!S.project) { log('open a project first', 'warn'); return; }
  const G = await get('/api/rules');
  openWorkspace('Game rules', { sub: 'game-wide tables', list: (listEl, body) => {
    const draw = () => listEl.replaceChildren(...[...new Set(G.map((x) => x.group))].map((g) => h('div', {}, h('div', { class: 'subsec' }, g), h('div', { class: 'ws-items' },
      G.filter((x) => x.group === g).map((x) => h('div', { class: 'item' + (cur === x.table ? ' sel' : '') + ((S.project.dataEdits || []).some((e) => e.asset === x.table) ? ' edited' : ''), onclick: () => { cur = x.table; draw(); show(body, x); } },
        x.label, h('span', { class: 'sub' }, x.rows + ' rows')))))));
    draw();
  } });
}
async function show(body, info) {
  body.replaceChildren(h('div', { class: 'muted' }, 'loading…'));
  const rows = await get('/api/rules/table?t=' + encodeURIComponent(info.table));
  const ent = { cls: 'rules:' + info.table };
  const list = h('div', {});
  const render = () => {
    const f = q.toLowerCase();
    list.replaceChildren(...rows.filter((r) => !f || r.row.toLowerCase().includes(f) || (r.title || '').toLowerCase().includes(f) || r.fields.some((x) => String(x.value).toLowerCase().includes(f))).slice(0, 300).map((r) => {
      const d = h('details', { class: 'qsec' }, h('summary', {}, r.title ? r.title + '  ' : r.row, r.title ? h('span', { class: 'muted small' }, '(' + r.row + ')') : null, h('span', { class: 'muted small' }, '  ' + (r.fields.length + (r.deep || []).length) + ' values')));
      d.addEventListener('toggle', () => { if (!d.open || d.dataset.l) return; d.dataset.l = 1;
        d.append(...r.fields.map((x) => tableField(r, x, ent)), ...(r.deep || []).map((x) => settingRow(ent, { asset: r.table, row: r.row }, x, () => true)), r.other.length ? h('div', { class: 'hint' }, 'Lists in this row (Build ▸ Game data ▸ Spreadsheet): ' + r.other.join(', ')) : ''); });
      return d;
    }));
  };
  body.replaceChildren(h('div', { class: 'qhead' }, h('div', {}, h('div', { class: 'insname' }, info.label), h('div', { class: 'muted' }, info.table + ' · ' + rows.length + ' rows')), h('span', { class: 'grow' }),
    h('input', { type: 'search', placeholder: 'search rows / values…', value: q, oninput: (e) => { q = e.target.value; render(); } })), list);
  render();
}
