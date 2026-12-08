// Landing spots that open when enemies are defeated (user 2026-12-03: "Make for the landing spots have a trigger of when it can be activated if
// certain enemies are defeated. And then let me click the enemies"). The game's own way (backend/campguard.py): the landing spot keeps a list of
// creature kinds and a search box centred on it; while one of those stands inside the box, the spot cannot be used. Here you click the enemies:
// their kinds become the list and the box grows around them.
import * as THREE from 'three';
import { S, entityById } from './state.js';
import { h, log, button, section } from './util.js';
import * as V1 from './v1.js';
import { refreshConnections, onionCutsceneRow } from './connections.js';

export const isCamp = (e) => /\/Camp\/G(Onyon|Pod)Camp/.test((e && e.cls) || '');
let CIDS = null;                                     // class -> creature id (the same list the numbered gates use)
async function cidOf() {
  if (!CIDS) CIDS = new Map((await fetch('/api/numgate/countables').then((r) => r.json()).catch(() => [])).map((c) => [c.cls, c.cid]));
  return CIDS;
}
const toLocal = (e, p) => { const a = THREE.MathUtils.degToRad(e.yaw || 0), dx = p[0] - e.pos[0], dy = p[1] - e.pos[1]; return [dx * Math.cos(a) + dy * Math.sin(a), -dx * Math.sin(a) + dy * Math.cos(a), p[2] - e.pos[2]]; };
const nameOf = (cid) => { for (const [cls, c] of CIDS || []) if (c.toUpperCase() === cid.toUpperCase()) { const it = V1.findItem(cls); if (it) return it.name; } return cid; };

// click enemies in the view to add them (click one already in the list to take it out); Done / Enter keeps the list, Esc cancels
async function pickEnemies(e, edit, start, done0) {
  const byCls = await cidOf();
  const C = window.P4.C, el = C.vp.renderer.domElement;
  const picked = new Set(start);
  const bar = h('div', { class: 'pickbar' });
  const draw = () => {
    bar.replaceChildren(h('b', {}, 'Click the enemies that unlock "' + e.name + '"'), h('span', {}, picked.size ? picked.size + ' in the list: ' + [...picked].map((id) => (entityById(id) || {}).name).join(', ') : '(click an enemy; click it again to take it out)'),
      button('Done', finish, 'mini primary'), button('Cancel', cancel, 'mini'));
    window.P4.setSelection([e.id, ...picked]);
  };
  const end = () => { removeEventListener('pointerdown', onDown, true); removeEventListener('keydown', onKey, true); el.style.cursor = ''; bar.remove(); };
  function cancel() { end(); window.P4.setSelection([e.id]); log('list unchanged'); }
  function finish() {
    end();
    const ids = [...picked].filter((id) => entityById(id));
    edit({ campGuard: { ids } }, 'base unlocks when enemies are defeated');      // an empty list is written too: the game's own guards go
    window.P4.setSelection([e.id]); refreshConnections();
    log(ids.length ? e.name + ' unlocks when these are defeated: ' + ids.map((id) => entityById(id).name).join(', ') : e.name + ': no enemies in the list, always unlocked', 'ok');
    if (done0) done0();
  }
  const onKey = (ev) => { if (ev.key === 'Escape') { ev.preventDefault(); cancel(); } else if (ev.key === 'Enter') { ev.preventDefault(); finish(); } };
  const onDown = (ev) => {
    if (ev.button !== 0 || ev.target !== el) return;
    const hit = C.vp.pick(ev); let id = null;
    for (let o = hit && hit.object; o; o = o.parent) if (o.userData && o.userData.entityId) { id = o.userData.entityId; break; }
    ev.stopImmediatePropagation(); ev.preventDefault();
    const x = id && entityById(id);
    if (!x || x === e) return;
    if (!byCls.get(x.cls) || x.category !== 'Enemy') { log((x.name || 'that') + ' is not an enemy the game can count', 'warn'); return; }
    if (picked.has(id)) picked.delete(id); else picked.add(id);
    draw();
  };
  addEventListener('pointerdown', onDown, true); addEventListener('keydown', onKey, true); el.style.cursor = 'crosshair';
  document.body.append(bar); draw();
  log('click the enemies that unlock this base, then Done (Enter). Esc cancels.', 'info');
}

export function campGuardEditor(e, edit) {
  const T = 'Connections';      // user 2026-12-05 "For the base do the same fix as for the number ports": the list in place of the connection rows
  const root = h('div', { class: 'insblock campguard' }, section(T), h('div', { class: 'hint keep' }, 'loading…'));
  (async () => {
    await cidOf();
    const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/campguard', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e, proj: S.project }) }).then((x) => x.json()).catch((err) => ({ error: err.message }));
    if (!r || r.error) { root.replaceChildren(section(T), h('div', { class: 'muted small' }, (r && r.error) || 'no answer')); return; }
    // the list: the enemies you picked, or (the game's own landing spots) the creatures its list counts
    const ids = r.picked != null ? r.picked : (r.settings.cids.length ? r.counted.map((c) => c.id) : []);
    const rer = () => root.replaceWith(campGuardEditor(e, edit));
    const setIds = (list, label) => { edit({ campGuard: { ids: list } }, label); refreshConnections(); rer(); };
    const rows = ids.map((id) => { const x = entityById(id); return h('div', { class: 'conn-row opens' }, h('span', { class: 'conn-ic' }, '•'),
      h('a', { href: '#', title: 'Select it', onclick: (ev) => { ev.preventDefault(); window.P4.setSelection([id]); } }, (x && x.name) || id),
      Object.assign(button('✕', () => setIds(ids.filter((y) => y !== id), 'take an enemy out of the list'), 'mini'), { title: 'The base no longer waits for this one' })); });
    root.replaceChildren(...[section(T),
      h('div', { class: 'muted small' }, 'Unlocks when these are defeated (' + ids.length + ')'),
      ids.length ? h('div', { class: 'numgate-list' }, ...rows) : h('div', { class: 'muted' }, 'None: the base is unlocked from the start.'),
      h('div', { class: 'row' }, button('Include… (click enemies)', () => pickEnemies(e, edit, ids, rer), 'mini primary'),
        ids.length ? button('Clear the list', () => setIds([], 'base always unlocked'), 'mini') : null),
      r.extra && r.extra.length ? h('div', { class: 'lvl-warn' }, 'The game also counts these (same kind, close to the base): ' + r.extra.map((x) => x.name).join(', ') + '. Move them away or add them to the list.') : null,
      h('div', { class: 'hint keep' }, 'The base cannot be used until every enemy in the list is defeated. Not tested in the game yet.'),
      onionCutsceneRow(e)].filter(Boolean));
  })();
  return root;
}
