// Resizable panels: drag the edge of the left / right panel, the log and the list of the big windows (Quests, Enemies …), or use
// View ▸ Panel sizes… (sliders). Sizes are remembered per computer; double-click an edge to reset it.
import { h, dialog } from './util.js';

export const SIZES = {
  leftW: { label: 'Left panel (objects)', def: 300, min: 160, max: 760, css: '--left-w' },
  rightW: { label: 'Right panel (inspector)', def: 360, min: 220, max: 900, css: '--right-w' },
  logH: { label: 'Log at the bottom', def: 120, min: 28, max: 520, css: '--log-h' },
  wsListW: { label: 'List in the big windows', def: 340, min: 180, max: 800, css: '--ws-list-w' },
};
const KEY = 'p4me.layout';
let cur = {};

function load() { try { cur = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { cur = {}; } }
function store() { try { localStorage.setItem(KEY, JSON.stringify(cur)); } catch (e) { /* private window: not remembered */ } }
export function sizeOf(k) { const s = SIZES[k]; return Math.min(s.max, Math.max(s.min, +cur[k] || s.def)); }
export function setSize(k, v, keep = true) {
  const s = SIZES[k]; cur[k] = Math.round(Math.min(s.max, Math.max(s.min, v)));
  if (k === 'logH' && keep && !cur.logOpen && document.getElementById('console')) { cur.logOpen = true; document.getElementById('console').classList.remove('closed'); }      // dragging the edge opens it
  if (k !== 'logH' || cur.logOpen || !document.getElementById('console')) document.documentElement.style.setProperty(s.css, cur[k] + 'px');
  if (keep) store();
}
export function resetSizes() { cur = {}; store(); for (const k of Object.keys(SIZES)) setSize(k, SIZES[k].def, false); }

// a thin grab bar; dir 'x' (width) or 'y' (height); sign +1 when dragging right / down grows the size
function handle(k, dir, sign, cls) {
  const el = h('div', { class: 'resizer ' + cls, title: 'Drag to resize · double-click to reset' });
  el.addEventListener('pointerdown', (ev) => {
    ev.preventDefault(); el.setPointerCapture(ev.pointerId); el.classList.add('active');
    const start = dir === 'x' ? ev.clientX : ev.clientY, s0 = sizeOf(k);
    const move = (e) => setSize(k, s0 + sign * ((dir === 'x' ? e.clientX : e.clientY) - start), false);
    const up = () => { el.classList.remove('active'); store(); el.removeEventListener('pointermove', move); el.removeEventListener('pointerup', up); };
    el.addEventListener('pointermove', move); el.addEventListener('pointerup', up);
  });
  el.addEventListener('dblclick', () => setSize(k, SIZES[k].def));
  return el;
}

export function initLayout() {
  load();
  for (const k of Object.keys(SIZES)) setSize(k, sizeOf(k), false);
  document.getElementById('left').append(handle('leftW', 'x', +1, 'rz-right'));
  document.getElementById('right').append(handle('rightW', 'x', -1, 'rz-left'));
  document.getElementById('console').append(handle('logH', 'y', -1, 'rz-top'));
  // (2026-12-08 user: "player friendly ... less strange": the log is one line - the newest message - until you click Log; it remembers open/closed;
  // a warning or error marks the Log tab)
  const con = document.getElementById('console'), tab = con.querySelector('.tabs .tab');
  const last = h('span', { class: 'lastline' }); tab.after(last);
  const apply = () => {
    con.classList.toggle('closed', !cur.logOpen);
    document.documentElement.style.setProperty('--log-h', (cur.logOpen ? sizeOf('logH') : 30) + 'px');
    tab.title = cur.logOpen ? 'Click to fold the log to one line' : 'Click to open the log';
    if (cur.logOpen) tab.classList.remove('alert');
  };
  tab.style.cursor = 'pointer';
  tab.addEventListener('click', () => { cur.logOpen = !cur.logOpen; store(); apply(); const b = document.getElementById('logbody'); if (b) b.scrollTop = b.scrollHeight; });
  last.addEventListener('click', () => tab.click());
  apply();
  // the big windows are built on demand: give each new list its edge
  new MutationObserver(() => {
    for (const l of document.querySelectorAll('.ws-list')) if (!l.querySelector(':scope > .resizer')) l.append(handle('wsListW', 'x', +1, 'rz-right'));
  }).observe(document.body, { childList: true, subtree: true });
}

export function panelSizesDialog() {
  const rows = Object.entries(SIZES).map(([k, s]) => {
    const val = h('span', { class: 'muted' }, sizeOf(k) + ' px');
    const r = h('input', { type: 'range', min: s.min, max: s.max, value: sizeOf(k), style: { width: '100%' }, oninput: (e) => { setSize(k, +e.target.value); val.textContent = e.target.value + ' px'; } });
    r.dataset.size = k;
    return h('div', { class: 'row' }, h('label', {}, s.label), r, val);
  });
  return dialog('Panel sizes', h('div', { style: { minWidth: '420px' } }, ...rows,
    h('div', { class: 'hint' }, 'You can also drag the edge of a panel. Double-click an edge to reset it.')), [{ label: 'Reset all', value: 'reset' }, { label: 'Close', primary: true, value: null }])
    .then((v) => { if (v === 'reset') resetSizes(); });
}
