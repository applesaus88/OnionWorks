// DOM helpers, dialogs, logging
export function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === 'class') e.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(e.style, v);
    else if (k.startsWith('on') && typeof v === 'function') e.addEventListener(k.slice(2), v);
    else if (k === 'value' && tag === 'input' && attrs.type === 'number') { if (v !== false) e.setAttribute(k, niceNumber(v)); }
    else if (v !== false && v != null) e.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}
// a number box shows a game float as typed, not its float32 noise (2026-10-30: 'Climbing speed 0.600000023', a sun flare '0.004999999888'):
// a value with a fraction keeps 7 significant digits (all a float32 holds); whole numbers and empty values stay as they are
export function niceNumber(v) {
  if (v === '' || v == null) return '';
  const n = typeof v === 'number' ? v : (/^\s*-?\d*\.\d+(e-?\d+)?\s*$/i.test(String(v)) ? +v : NaN);
  return Number.isFinite(n) && !Number.isInteger(n) ? String(+n.toPrecision(7)) : v;
}
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const lerp = (a, b, t) => a + (b - a) * t;

export function log(msg, level = 'info') {
  const el = document.getElementById('logbody');
  if (!el) return;
  const t = new Date().toLocaleTimeString();
  el.textContent += `${t}  ${level === 'error' ? '✕ ' : level === 'warn' ? '' : ''}${msg}\n`;
  el.scrollTop = el.scrollHeight;
  const con = document.getElementById('console'), last = con && con.querySelector('.lastline');      // the folded log's one line (layout.js)
  if (last) { last.textContent = String(msg).split('\n')[0]; last.className = 'lastline ' + level; }
  if (con && con.classList.contains('closed') && (level === 'error' || level === 'warn')) { const tb = con.querySelector('.tabs .tab'); if (tb) tb.classList.add('alert'); }
}

// form builders --------------------------------------------------------------------------------
export function slider(label, value, min, max, step, onInput, fmt = (v) => v) {
  const out = h('span', { class: 'val' }, fmt(value));
  const inp = h('input', { type: 'range', min, max, step, value });
  inp.addEventListener('input', () => { const v = parseFloat(inp.value); out.textContent = fmt(v); onInput(v); });
  const row = h('div', { class: 'row' }, h('label', {}, label), inp, out);
  row.set = (v) => { inp.value = v; out.textContent = fmt(v); };
  return row;
}
export function numfield(label, value, onChange, opts = {}) {
  const inp = h('input', { type: 'number', value, step: opts.step ?? 'any', min: opts.min, max: opts.max });
  inp.addEventListener('change', () => onChange(parseFloat(inp.value)));
  const row = h('div', { class: 'row' }, h('label', {}, label), inp);
  row.set = (v) => { inp.value = v; };
  return row;
}
export function textfield(label, value, onChange, opts = {}) {
  const inp = h('input', { type: 'text', value: value ?? '', placeholder: opts.placeholder });
  inp.addEventListener('change', () => onChange(inp.value));
  return h('div', { class: 'row' }, h('label', {}, label), inp);
}
export function checkbox(label, value, onChange) {
  const inp = h('input', { type: 'checkbox' });
  inp.checked = !!value;
  inp.addEventListener('change', () => onChange(inp.checked));
  // the box first and the words after it over the whole width, clickable too (2026-10-30: long labels were squeezed into the 96 px label column)
  return h('div', { class: 'row chkrow' }, h('label', { onclick: () => inp.click() }, label), inp);
}
export function select(label, options, value, onChange) {
  if (options.some((o) => o && typeof o === 'object' && (o.img || o.glyph))) return picPicker(label, options, value, onChange);
  const sel = h('select', {}, options.map((o) => h('option', { value: o.value ?? o, selected: (o.value ?? o) === value }, o.label ?? o)));
  sel.addEventListener('change', () => onChange(sel.value));
  return h('div', { class: 'row' }, h('label', {}, label), sel);
}
export function colorfield(label, value, onChange) {
  const inp = h('input', { type: 'color', value });
  inp.addEventListener('input', () => onChange(inp.value));
  return h('div', { class: 'row' }, h('label', {}, label), inp);
}
export function section(t) { return h('div', { class: 'section' }, t); }
// S149 a section that folds: a click on its title shows / hides what is under it (remembered per title); 'what' = a short list shown while folded
export function foldSection(title, kids, opts = {}) {
  const key = 'p4me.fold.' + title;
  let open = !!opts.open; try { const v = localStorage.getItem(key); if (v) open = v === '1'; } catch (e) { /* default */ }
  // (2026-12-08 "don't put text everywhere": the 'what' list is the title's hover text, not a line next to every folded title)
  const body = h('div', { class: 'foldbody' }, kids), what = h('span', { class: 'foldwhat' });
  const head = h('div', { class: 'section foldhead', title: 'Click to ' + (open ? 'fold' : 'open') + ' ' + title, onclick: () => { open = !open; draw(); try { localStorage.setItem(key, open ? '1' : '0'); } catch (e) { /* not kept */ } } }, h('span', { class: 'foldcaret' }), title, what);
  const draw = () => { body.style.display = open ? '' : 'none'; head.classList.toggle('open', open); what.style.display = open ? 'none' : ''; head.title = (opts.what ? title + ': ' + opts.what + '. ' : '') + 'Click to ' + (open ? 'fold' : 'open') + '.'; };
  draw();
  return [head, body];
}
export function button(label, onClick, cls = '') { return h('button', { class: cls, onclick: onClick }, label); }

// dialogs -------------------------------------------------------------------------------------
export function dialog(title, body, buttons = [{ label: 'Close' }], opts = {}) {
  return new Promise((resolve) => {
    const back = h('div', { class: 'dialog-back' });
    const close = (v) => { back.remove(); resolve(v); };
    const btns = h('div', { class: 'btns' }, buttons.map((b) => h('button', { class: b.primary ? 'primary' : b.danger ? 'danger' : '', title: b.title || '', onclick: async () => {
      // a button with its own value gives exactly that, also null (2026-12-06: Cancel {value: null} gave the word 'Cancel' - the taken-name dialog
      // and every promptBox then used "Cancel" as the new name)
      const own = Object.prototype.hasOwnProperty.call(b, 'value');
      if (b.onClick) { const r = await b.onClick(); if (r === false) return; close(r ?? (own ? b.value : b.label)); } else close(own ? b.value : b.label);
    } }, b.label)));
    const dlg = h('div', { class: 'dialog' + (opts.cls ? ' ' + opts.cls : '') }, h('h2', {}, title), body, btns);
    back.append(dlg);
    if (opts.locked) back.classList.add('locked');                 // must be answered (start screen with nothing open)
    else back.addEventListener('mousedown', (e) => { if (e.target === back) close(null); });
    document.getElementById('dialogs').append(back);
    const first = dlg.querySelector('input,select'); if (first) first.focus();
  });
}
export async function confirmBox(title, text, okLabel = 'OK') {
  const r = await dialog(title, h('div', {}, text), [{ label: 'Cancel', value: false }, { label: okLabel, primary: true, value: true }]);
  return r === true;
}
export async function promptBox(title, label, value = '') {
  const inp = h('input', { type: 'text', value });
  const r = await dialog(title, h('div', { class: 'row' }, h('label', {}, label), inp), [{ label: 'Cancel', value: null }, { label: 'OK', primary: true, onClick: () => inp.value }]);
  return r;
}
export function pickFile(accept) {
  return new Promise((resolve) => {
    const inp = h('input', { type: 'file', accept });
    inp.onchange = () => resolve(inp.files[0] || null);
    inp.click();
  });
}
export function download(name, data, mime = 'application/octet-stream') {
  const a = h('a', { href: URL.createObjectURL(new Blob([data], { type: mime })), download: name });
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
export function colorOf(i) {
  const pal = ['#6fbf5a', '#4aa3df', '#e0b341', '#e5604f', '#b074d8', '#4fd0c0', '#e88fb0', '#9aa6b2'];
  return pal[i % pal.length];
}

// append that skips null/false and flattens arrays (so optional parts can be written inline)
export function add(root, ...kids) { root.append(...kids.flat(Infinity).filter((x) => x != null && x !== false)); return root; }

// game material picker: search the game's material instances, returns the chosen material path (or null)
import { api as _api } from './api.js';
export async function pickMaterial(current = '') {
  const list = h('div', { style: { maxHeight: '320px', overflow: 'auto', border: '1px solid #444', marginTop: '6px' } });
  let chosen = current, timer = 0;
  const cur = h('div', { class: 'hint' }, current ? 'Current: ' + current.split('/').pop() : 'No material chosen (automatic)');
  const search = h('input', { type: 'text', placeholder: 'search e.g. grass, stone, sand', style: { width: '100%' } });
  const grp = h('select', { style: { width: '100%', marginTop: '4px' } }, h('option', { value: '' }, 'all groups'));
  const load = async () => {
    let r = await _api.materials(search.value, grp.value);
    const customs = (window.P4?.S?.project?.materials || []).filter((c) => !search.value || c.name.toLowerCase().includes(search.value.toLowerCase())).map((c) => ({ name: '' + c.name, path: 'custom:' + c.id, group: 'custom' }));
    r = [...customs, ...r];
    list.replaceChildren(...r.map((m) => h('div', { class: 'listrow', style: { padding: '2px 6px', cursor: 'pointer', background: m.path === chosen ? '#355' : '' }, title: m.group, onclick: () => { chosen = m.path; cur.textContent = 'Chosen: ' + m.name; [...list.children].forEach((c) => (c.style.background = '')); list.children[r.indexOf(m)].style.background = '#355'; } }, m.name)));
  };
  search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, 200); });
  grp.addEventListener('change', load);
  _api.materialGroups().then((g) => g.forEach((x) => grp.append(h('option', { value: x.group }, x.group + ' (' + x.count + ')')))).catch(() => {});
  load();
  const r = await dialog('Game material', h('div', {}, cur, search, grp, list), [{ label: 'Cancel', value: null }, { label: 'Automatic', value: '' }, { label: 'Use', primary: true, value: 'use' }]);
  return r === 'use' ? chosen : r === '' ? '' : null;
}

// a choice with pictures (user 2026-10-19: "more picture in the menues when someone can select something"): a button with the current
// choice's picture; clicking it opens a grid of pictures with a search box. Options: {value, label, img?, glyph?, sub?}
export function picTile(o, big) {
  const sign = () => (Array.isArray(o.glyph) ? h('span', { class: 'pp-glyph', style: { color: o.glyph[1] } }, o.glyph[0]) : h('span', { class: 'pp-glyph' }, o.glyph || '▫'));   // [sign, colour]: never printed as text
  const pic = o.img ? h('img', { src: o.img, loading: 'lazy', alt: '', onerror: (ev) => { ev.target.replaceWith(sign()); } }) : sign();
  return h('span', { class: 'pp-pic' + (big ? ' big' : '') }, pic);
}
export function picPicker(label, options, value, onChange) {
  const opts = options.map((o) => (typeof o === 'object' ? o : { value: o, label: String(o) }));
  let cur = opts.find((o) => String(o.value) === String(value)) || opts[0];
  const btn = h('button', { class: 'pp-btn', type: 'button', title: label ? 'Click to choose: ' + label : 'Click to choose' });     // S146 hover text
  const draw = () => btn.replaceChildren(cur ? picTile(cur) : '', h('span', { class: 'pp-lab' }, cur ? cur.label : '—'), h('span', { class: 'pp-caret' }, '▾'));
  draw();
  btn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    document.querySelectorAll('.pp-pop').forEach((x) => x.remove());
    const pop = h('div', { class: 'pp-pop' });
    const grid = h('div', { class: 'pp-grid' + (opts.some((o) => o.wide) ? ' wide' : '') });
    let q = '';
    const fill = () => {
      const f = q.toLowerCase();
      const L = opts.filter((o) => !f || (o.label + ' ' + (o.sub || '') + ' ' + o.value).toLowerCase().includes(f));
      grid.replaceChildren(...L.slice(0, 400).map((o) => h('button', { type: 'button', class: 'pp-item' + (o === cur ? ' sel' : '') + (o.wide ? ' wide' : ''), title: o.sub || o.label,
        onclick: () => { cur = o; draw(); pop.remove(); onChange(o.value); } }, picTile(o, true), h('span', { class: 'pp-name' }, o.label), o.sub ? h('span', { class: 'pp-sub' }, o.sub) : null)),
        L.length ? null : h('div', { class: 'muted' }, 'nothing matches'));
    };
    const search = opts.length > 8 ? h('input', { type: 'search', placeholder: 'search…', oninput: (e) => { q = e.target.value; fill(); },
      onkeydown: (e) => { if (e.key === 'Enter') grid.querySelector('.pp-item')?.click(); if (e.key === 'Escape') pop.remove(); } }) : null;
    fill();
    pop.append(...[search, grid].filter(Boolean));
    document.body.append(pop);
    const r = btn.getBoundingClientRect(), W = Math.min(opts.some((o) => o.wide) ? 560 : 420, window.innerWidth - 16);
    pop.style.width = W + 'px';
    pop.style.left = Math.max(8, Math.min(r.left, window.innerWidth - W - 8)) + 'px';
    const below = window.innerHeight - r.bottom - 8, above = r.top - 8;
    if (below >= 260 || below >= above) { pop.style.top = r.bottom + 4 + 'px'; pop.style.maxHeight = Math.max(160, below) + 'px'; }
    else { pop.style.bottom = window.innerHeight - r.top + 4 + 'px'; pop.style.maxHeight = above + 'px'; }
    if (search) search.focus();
    const away = (e) => { if (!pop.contains(e.target)) { pop.remove(); document.removeEventListener('mousedown', away, true); } };
    setTimeout(() => document.addEventListener('mousedown', away, true));
    pop.addEventListener('keydown', (e) => { if (e.key === 'Escape') pop.remove(); });
  });
  return label === null ? btn : h('div', { class: 'row' }, label ? h('label', {}, label) : null, btn);
}
