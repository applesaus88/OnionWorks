// Map look window: the lighting / sky / fog / camera-effect assets of the current game map (day and night), every value editable.
// Shared assets (Area_Common) change every area that uses them; that is marked.
import { S, markDirty } from './state.js';
import { h, log, section, niceNumber } from './util.js';
import { openWorkspace, frow } from './workspace.js';
import * as V1 from './v1.js';

const same = (a, b) => a.asset === b.asset && (a.export || '') === (b.export || '') && (a.row || '') === (b.row || '') && a.prop === b.prop;
let q = '', allRows = false;
export async function mapLookWindow() {
  const P = S.project; if (!P) return;
  const map = P.baseMap || (P.slot && P.slot.map);
  if (!map) { log('choose a game map first', 'warn'); return; }
  const secs = await fetch('/api/map/' + map + '/look').then((r) => r.json());
  if (secs.error) { log(secs.error, 'error'); return; }
  let cur = secs[0];
  openWorkspace('Map look · ' + V1.mapName(map), { sub: 'lighting, sky, fog and camera effects (day and night)', list: (listEl, body) => {
    const draw = () => {
      listEl.replaceChildren(h('div', { class: 'ws-items' }, secs.map((sc) => h('div', { class: 'item' + (sc === cur ? ' sel' : '') + ((P.dataEdits || []).some((e) => e.asset === sc.asset) ? ' edited' : ''), onclick: () => { cur = sc; draw(); show(); } },
        sc.label, sc.shared ? h('span', { class: 'sub' }, 'shared') : null))));
    };
    const show = () => {
      const D = (P.dataEdits ||= []);
      const f = q.toLowerCase();
      const rows = cur.rows.filter((r) => (allRows || r.source !== 'default' || D.some((e) => same(e, { asset: cur.asset, export: cur.export, prop: r.path }))) && (!f || r.path.toLowerCase().includes(f)));
      body.replaceChildren(h('div', { class: 'qhead' }, h('div', {}, h('div', { class: 'insname' }, cur.label), h('div', { class: 'muted' }, cur.asset)),
        cur.shared ? h('span', { class: 'tag warn' }, 'shared by other maps: a change affects them too') : null),
        h('div', { class: 'row' }, h('input', { type: 'search', placeholder: 'filter…', value: q, oninput: (e) => { q = e.target.value; show(); } }),
          h('label', { class: 'muted' }, h('input', { type: 'checkbox', checked: allRows, onchange: (e) => { allRows = e.target.checked; show(); } }), ' also settings at the built-in default')),
        h('div', { class: 'hint' }, 'Values with "use curve" switched on follow the time of day; switch the curve off to use the fixed value. Changes show up in the game, not in this editor\'s preview.'),
        h('div', { class: 'qsec' }, ...rows.map((r) => {
          const key = { asset: cur.asset, export: cur.export, prop: r.path };
          const ed = D.find((e) => same(e, key)); const val = ed ? ed.value : r.value;
          const extra = { type: r.kind, ...(r.enumName ? { enum: r.enumName } : {}), ...(Object.keys(r.parents || {}).length ? { parents: r.parents } : {}) };
          const commit = (v) => { const i = D.findIndex((e) => same(e, key)); if (i >= 0) D.splice(i, 1); if (v !== r.value) D.push({ ...key, ...extra, value: v, was: r.value ?? null }); markDirty('json'); row.classList.toggle('changed', v !== r.value); draw(); };
          let inp;
          if (r.readonly) inp = h('span', { class: 'muted' }, String(val ?? 'default'));
          else if (r.type === 'Bool') { inp = h('input', { type: 'checkbox' }); inp.checked = !!val; inp.onchange = () => commit(inp.checked); }
          else if (r.enum && r.enum.length) { inp = h('select', { onchange: (e) => commit(e.target.value) }, h('option', { value: '' }, ''), ...r.enum.map((x) => h('option', { value: r.enumName + '::' + x, selected: String(val).endsWith('::' + x) }, x))); }
          else inp = h('input', { type: 'number', step: 'any', value: val ?? '', placeholder: 'default', style: { width: '110px' }, onchange: (e) => e.target.value !== '' && commit(r.type === 'Float' || r.type === 'Double' ? +e.target.value : Math.round(+e.target.value)) });
          const row = frow(r.path.replace(/\./g, ' › ').replace(/bEnableCurve/, 'use curve'), h('span', { class: 'fwrap' }, inp, h('span', { class: 'muted small' }, r.source === 'default' ? 'default' : 'game: ' + niceNumber(r.value))), { changed: !!ed });
          return row;
        })));
    };
    draw(); show();
  } });
}
