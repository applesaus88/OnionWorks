// Full-screen workspaces (Quests, Enemies): a list on the left, a big editor on the right. Esc or ✕ closes.
import { h } from './util.js';

let open = null;
export function openWorkspace(title, { list, sub }) {
  closeWorkspace();
  const listEl = h('div', { class: 'ws-list' });
  const body = h('div', { class: 'ws-body' }, h('div', { class: 'muted ws-empty' }, 'Choose something on the left.'));
  const root = h('div', { class: 'ws' },
    h('div', { class: 'ws-head' }, h('b', {}, title), sub ? h('span', { class: 'muted' }, sub) : null, h('span', { class: 'grow' }), h('button', { class: 'tbtn', onclick: closeWorkspace }, '✕ Close')),
    h('div', { class: 'ws-main' }, listEl, body));
  document.body.append(root);
  open = { root, listEl, body };
  const esc = (e) => { if (e.key === 'Escape' && open && open.root === root && !document.querySelector('#dialogs .dialog-back')) closeWorkspace(); };
  addEventListener('keydown', esc); open.esc = esc;
  if (list) list(listEl, body);
  return open;
}
export function closeWorkspace() {
  if (!open) return;
  removeEventListener('keydown', open.esc); open.root.remove(); open = null;
}
export const wsOpen = () => open;

// a small labelled field row; `changed` highlights it; `reset` adds the ↺ button
export function frow(label, input, { changed = false, reset = null, hint = '' } = {}) {
  return h('div', { class: 'frow' + (changed ? ' changed' : ''), title: hint }, h('label', {}, label), h('div', { class: 'fval' }, input), reset && changed ? h('span', { class: 'freset', title: 'back to the game value', onclick: reset }, '↺') : h('span', { class: 'freset' }));
}

// a 'Changes (n)' button for a workspace header: list of edits with revert
export function changesButton(getList, describe, revert, after) {
  const n = getList().length;
  return h('button', { class: 'tbtn', title: 'everything changed here in this project', onclick: async () => {
    const util = await import('./util.js');
    const list = getList(); let changed = false;
    const body = h('div', { class: 'maplist', style: { maxHeight: '420px', minWidth: '560px' } }, list.length ? list.map((e) => h('div', { class: 'item' }, h('span', {}, describe(e)), util.button('revert', (ev) => { revert(e); ev.target.closest('.item').remove(); changed = true; }, 'mini'))) : h('div', { class: 'muted' }, 'Nothing changed yet.'));
    const r = await util.dialog('Changes (' + list.length + ')', body, [{ label: 'Revert all', danger: true, value: 'all' }, { label: 'Close', value: null }]);
    if (r === 'all' && list.length) { list.slice().forEach(revert); changed = true; }
    if (changed) after();
  } }, 'Changes (' + n + ')');
}
