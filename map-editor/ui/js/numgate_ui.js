// Numbered gates (S94, user 2026-10-23: "the gates that you have to defeat x enemies - do I have to link the enemies?" / "give all the options"):
// the gate counts the enemies / treasures of its list inside its counting box (dashed teal box) and opens at 0 - nothing to link. Every setting the
// game keeps for it is here (backend/numgate.py: list, box position / size / turn / scale, open wait time, the three values nobody knows yet).
import * as THREE from 'three';
import { S, entityById } from './state.js';
import { h, log, button, section } from './util.js';
import * as V1 from './v1.js';
import { refreshConnections } from './connections.js';

let COUNTABLES = null;
async function countables() {
  if (!COUNTABLES) COUNTABLES = await fetch('/api/numgate/countables').then((r) => r.json()).catch(() => []);
  return COUNTABLES;
}
export const isNumGate = (e) => /\/GTriggerDoor\.GTriggerDoor_C$/.test((e && e.cls) || '');
// the name of a creature id: the plain type's (GKochappy 'Dwarf Bulborb', not GNightKochappy)
const nameOf = (cid, list) => { const c = list.filter((x) => x.cid.toUpperCase() === cid.toUpperCase()).sort((a, b) => a.cls.split('/').pop().length - b.cls.split('/').pop().length)[0]; const it = c && V1.findItem(c.cls); return (it && it.name) || cid; };
const yawOf = (q) => THREE.MathUtils.radToDeg(Math.atan2(2 * (q[3] * q[2] + q[0] * q[1]), 1 - 2 * (q[1] * q[1] + q[2] * q[2])));
const quatOf = (deg) => { const a = THREE.MathUtils.degToRad(deg) / 2; return [0, 0, +Math.sin(a).toFixed(6), +Math.cos(a).toFixed(6)]; };
function inBox(p, box) {                                  // the same test as backend numgate.inside
  const a = THREE.MathUtils.degToRad(-box.yaw), dx = p[0] - box.centre[0], dy = p[1] - box.centre[1];
  const x = dx * Math.cos(a) - dy * Math.sin(a), y = dx * Math.sin(a) + dy * Math.cos(a);
  return Math.abs(x) <= box.half[0] && Math.abs(y) <= box.half[1] && Math.abs(p[2] - box.centre[2]) <= Math.max(box.half[2], 300);
}
const toLocal = (e, p) => { const a = THREE.MathUtils.degToRad(e.yaw || 0), dx = p[0] - e.pos[0], dy = p[1] - e.pos[1]; return [dx * Math.cos(a) + dy * Math.sin(a), -dx * Math.sin(a) + dy * Math.cos(a), p[2] - e.pos[2]]; };

// a new numbered gate counts nothing and has a box in front of it (the game's boxes: 1 x 1 m .. 20 x 20 m, in front or behind)
export function defaultNumGate(e) {
  const n = (e.props && e.props.wallNum) || 2;
  return { cids: [], loc: [12.5 * n + 32.5, 500, 0], ext: [400, 400, 150], rot: [0, 0, 0, 1], scale: [1, 1, 1] };
}

// 2026-12-05 (user: "Hide the connections from the numbered gate and move the content of the numbered gate section there. Have a button that lets
// you move the box. Remove the count what is in the box button, the fit the box around them button and the other side button. Have a list of all
// items that count for the box. Add a Use all the enemies in the box button ... the same button for treasures ... an include mode where you can
// click on enemies and items to include them to the list"): the gate counts every object of its kinds (creature ids) inside its box, so the list
// is those objects; including one adds its kind and grows the box to it, taking one out refits the box around the rest
const T = 'Connections';
function fitBox(e, objs, g, exclude = []) {    // the box around these objects; turned and tightened if needed so the others of their kinds stay out
  const P = objs.map((x) => toLocal(e, x.pos)), X = exclude.map((x) => toLocal(e, x.pos));
  let best = null;
  for (const margin of [150, 80, 40]) {
    for (let b = 0; b < 180; b += 15) {
      const r = THREE.MathUtils.degToRad(b), c = Math.cos(r), sn = Math.sin(r);
      const toBox = (p) => [p[0] * c + p[1] * sn, -p[0] * sn + p[1] * c, p[2]];
      const pts = P.map(toBox);
      const lo = [0, 1, 2].map((k) => Math.min(...pts.map((p) => p[k]))), hi = [0, 1, 2].map((k) => Math.max(...pts.map((p) => p[k])));
      const half = [(hi[0] - lo[0]) / 2 + margin, (hi[1] - lo[1]) / 2 + margin, Math.max(150, (hi[2] - lo[2]) / 2 + 100)];
      const mid = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2];
      const bad = X.map(toBox).filter((q) => Math.abs(q[0] - mid[0]) <= half[0] && Math.abs(q[1] - mid[1]) <= half[1] && Math.abs(q[2] - mid[2]) <= Math.max(half[2], 300)).length;
      if (!best || bad < best.bad) best = { bad, b, half, loc: [mid[0] * c - mid[1] * sn, mid[0] * sn + mid[1] * c, mid[2]] };
      if (!bad) break;
    }
    if (best && !best.bad) break;
  }
  return { loc: best.loc.map((v) => +v.toFixed(1)), ext: best.half.map((v) => +v.toFixed(1)), rot: quatOf(best.b), scale: [1, 1, 1] };
}
function boxOfSettings(e, g) {          // the same as backend numgate.box_world: centre, half size, turn
  const a = THREE.MathUtils.degToRad(e.yaw || 0), l = g.loc;
  return { centre: [e.pos[0] + l[0] * Math.cos(a) - l[1] * Math.sin(a), e.pos[1] + l[0] * Math.sin(a) + l[1] * Math.cos(a), e.pos[2] + l[2]],
    half: [0, 1, 2].map((k) => Math.abs(g.ext[k] * (g.scale[k] || 1))), yaw: (e.yaw || 0) + yawOf(g.rot) };
}
// click enemies / treasures to include them (click again to leave one out); Done / Enter keeps them, Esc cancels
function includeMode(e, byCls, list, start, finish0) {
  const C = window.P4.C, el = C.vp.renderer.domElement;
  const picked = new Set();
  const bar = h('div', { class: 'pickbar' });
  const draw = () => {
    bar.replaceChildren(h('b', {}, 'Click enemies and treasures that count for "' + e.name + '"'),
      h('span', {}, picked.size ? picked.size + ' to include: ' + [...picked].map((id) => (entityById(id) || {}).name).join(', ') : '(click one; click it again to leave it out)'),
      button('Done', finish, 'mini primary'), button('Cancel', cancel, 'mini'));
    window.P4.setSelection([e.id, ...start, ...picked]);
  };
  const end = () => { removeEventListener('pointerdown', onDown, true); removeEventListener('keydown', onKey, true); el.style.cursor = ''; bar.remove(); };
  function cancel() { end(); window.P4.setSelection([e.id]); log('list unchanged'); }
  function finish() { end(); window.P4.setSelection([e.id]); if (picked.size) finish0([...picked].filter((id) => entityById(id))); }
  const onKey = (ev) => { if (ev.key === 'Escape') { ev.preventDefault(); cancel(); } else if (ev.key === 'Enter') { ev.preventDefault(); finish(); } };
  const onDown = (ev) => {
    if (ev.button !== 0 || ev.target !== el) return;
    const hit = C.vp.pick(ev); let id = null;
    for (let o = hit && hit.object; o; o = o.parent) if (o.userData && o.userData.entityId) { id = o.userData.entityId; break; }
    ev.stopImmediatePropagation(); ev.preventDefault();
    const x = id && entityById(id);
    if (!x || x === e) return;
    if (!byCls.get(x.cls)) { log((x.name || 'that') + ' is not an enemy or treasure the gate can count', 'warn'); return; }
    if (start.includes(id)) { log(x.name + ' already counts', 'info'); return; }
    if (picked.has(id)) picked.delete(id); else picked.add(id);
    draw();
  };
  addEventListener('pointerdown', onDown, true); addEventListener('keydown', onKey, true); el.style.cursor = 'crosshair';
  document.body.append(bar); draw();
  log('click the enemies and treasures that count, then Done (Enter). Esc cancels.', 'info');
}
// click where the box should be (its size and turn stay)
function moveBoxMode(e, g, set) {
  const C = window.P4.C, el = C.vp.renderer.domElement;
  const bar = h('div', { class: 'pickbar' }, h('b', {}, 'Click where the counting box of "' + e.name + '" should be'), button('Cancel', () => { end(); log('box not moved'); }, 'mini'));
  const end = () => { removeEventListener('pointerdown', onDown, true); removeEventListener('keydown', onKey, true); el.style.cursor = ''; bar.remove(); };
  const onKey = (ev) => { if (ev.key === 'Escape') { ev.preventDefault(); end(); log('box not moved'); } };
  const onDown = (ev) => {
    if (ev.button !== 0 || ev.target !== el) return;
    ev.stopImmediatePropagation(); ev.preventDefault();
    const p = C.terrainHit && C.terrainHit(ev);
    if (!p) { log('click on the ground', 'warn'); return; }
    end();
    const l = toLocal(e, p);
    set({ loc: [+l[0].toFixed(1), +l[1].toFixed(1), +l[2].toFixed(1)] }, 'move the counting box');
    log('counting box moved', 'ok');
  };
  addEventListener('pointerdown', onDown, true); addEventListener('keydown', onKey, true); el.style.cursor = 'crosshair';
  document.body.append(bar);
}

export function numGateEditor(e, edit) {
  const root = h('div', { class: 'insblock numgate' }, section(T), h('div', { class: 'hint keep' }, 'loading…'));
  (async () => {
    const list = await countables();
    const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/numgate', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e, proj: S.project }) }).then((x) => x.json()).catch((err) => ({ error: err.message }));
    if (!r || r.error) { root.replaceChildren(section(T), h('div', { class: 'lvl-warn' }, (r && r.error) || 'no answer')); return; }
    const g = r.settings;
    const rer = () => { if (root.isConnected) root.replaceWith(numGateEditor(e, edit)); };
    const set = (patch, label) => { const n = JSON.parse(JSON.stringify(Object.assign({}, g, patch))); edit({ numGate: n }, label || 'numbered gate'); refreshConnections(); rer(); };
    const byCls = new Map(list.map((c) => [c.cls, c.cid]));
    const catOf = new Map(list.map((c) => [c.cid.toUpperCase(), c.category]));
    const cidOf = (x) => byCls.get(x.cls);
    const kinds = (objs) => [...new Set(objs.map(cidOf).filter(Boolean))];
    const num = (label, v, onv, step = 0.1, title = '') => h('div', { class: 'row' }, h('label', { title }, label),
      h('input', { type: 'number', step, value: +(+v).toFixed(2), style: { width: '80px' }, onchange: (ev) => onv(+ev.target.value) }));
    const counted = r.counted.map((c) => entityById(c.id)).filter(Boolean);
    const others = (keep, cids) => { const K = new Set(cids.map((c) => c.toUpperCase())), ids = new Set(keep.map((x) => x.id)); return S.project.entities.filter((x) => x !== e && x.pos && !ids.has(x.id) && K.has((cidOf(x) || '').toUpperCase())); };
    const inTheBox = (cat) => S.project.entities.filter((x) => x !== e && x.pos && cidOf(x) && catOf.get(cidOf(x).toUpperCase()) === cat && inBox(x.pos, r.box));
    const useAll = (cat, word) => {
      const objs = inTheBox(cat);
      if (!objs.length) { log('no ' + word + ' stand inside its box', 'warn'); return; }
      set({ cids: kinds(objs) }, 'count the ' + word + ' in the box'); log(e.name + ' now counts the ' + objs.length + ' ' + word + ' in its box: ' + kinds(objs).map((c) => nameOf(c, list)).join(', '), 'ok');
    };
    const include = (ids) => {
      const add = ids.map(entityById).filter(Boolean), all = [...counted, ...add];
      const patch = { cids: kinds(all) };
      if (add.some((x) => !inBox(x.pos, r.box))) Object.assign(patch, fitBox(e, all, g, others(all, patch.cids)));       // one stands outside: the box grows around them all
      set(patch, 'include in the count'); log(e.name + ' now also counts ' + add.map((x) => x.name).join(', '), 'ok');
    };
    const takeOut = (id) => {
      const rest = counted.filter((x) => x.id !== id), gone = entityById(id);
      const patch = { cids: kinds(rest) };
      if (rest.length) Object.assign(patch, fitBox(e, rest, g, others(rest, patch.cids)));
      set(patch, 'take out of the count');
      const nb = boxOfSettings(e, Object.assign({}, g, patch));
      if (gone && patch.cids.includes(cidOf(gone)) && inBox(gone.pos, nb)) log(gone.name + ' stands right between the others of its kind, so the box can not leave it out: it still counts. Move it a little away from them', 'warn');
      else log(rest.length ? (gone ? gone.name : 'it') + ' no longer counts' : e.name + ' counts nothing now: it shows 00', 'ok');
    };
    const rows = counted.map((x) => h('div', { class: 'conn-row opens' }, h('span', { class: 'conn-ic' }, '•'),
      h('a', { href: '#', title: 'Select it', onclick: (ev) => { ev.preventDefault(); window.P4.setSelection([x.id]); } }, x.name),
      Object.assign(button('✕', () => takeOut(x.id), 'mini'), { title: 'It no longer counts for this gate' })));
    const W = (k) => 2 * g.ext[k] * Math.abs(g.scale[k]) / 100;
    const size = (k) => (v) => { const ext = g.ext.slice(), sc = g.scale.slice(); ext[k] = Math.max(10, v * 100 / 2); sc[k] = 1; set({ ext, scale: sc }, 'box size'); };
    const at = (k, div = 100) => (v) => { const loc = g.loc.slice(); loc[k] = v * div; set({ loc }, 'box position'); };
    const adv = h('details', {}, h('summary', { class: 'muted small' }, 'All the game\'s values (advanced)'),
      num('Box in front (m)', g.loc[1] / 100, at(1)), num('Box sideways (m)', g.loc[0] / 100, at(0)), num('Box up / down (m)', g.loc[2] / 100, at(2)),
      num('Value A (13 in most game gates)', g.head[0], (v) => set({ head: [Math.round(v), g.head[1], g.head[2], g.head[3]] }), 1),
      num('Value C (1 in every game gate)', g.head[2], (v) => set({ head: [g.head[0], g.head[1], Math.round(v), g.head[3]] }), 1),
      num('Value D (0 in every game gate)', g.head[3], (v) => set({ head: [g.head[0], g.head[1], g.head[2], Math.round(v)] }), 1),
      ...[0, 1, 2].map((k) => num('Box scale ' + 'XYZ'[k], g.scale[k], (v) => { const sc = g.scale.slice(); sc[k] = v; set({ scale: sc }, 'box scale'); }, 0.05)),
      ...[0, 1, 2].map((k) => num('Box half size ' + 'XYZ'[k] + ' (cm)', g.ext[k], (v) => { const ext = g.ext.slice(); ext[k] = v; set({ ext }, 'box size'); }, 10)),
      h('div', { class: 'hint keep' }, 'Creature ids it counts: ' + (g.cids.join(', ') || 'none')));
    root.replaceChildren(section(T),
      h('div', { class: 'numgate-show' }, h('span', { class: 'muted' }, 'The gate shows '), h('b', { style: { fontSize: '20px' } }, String(r.number).padStart(2, '0'))),
      h('div', { class: 'hint keep' }, 'It counts down every time one of these is defeated (enemies) or collected (treasures) inside the dashed box, and sinks into the ground at 0. Nothing has to be linked.'),
      h('div', { class: 'muted small' }, 'What counts (' + counted.length + ')'),
      counted.length ? h('div', { class: 'numgate-list' }, ...rows) : h('div', { class: 'lvl-warn' }, 'nothing yet: the gate shows 00'),
      r.outside.length ? h('div', { class: 'lvl-warn' }, r.outside.length + ' more of these kinds stand outside the box (they do not count): ' + r.outside.slice(0, 4).map((x) => x.name).join(', ')) : null,
      h('div', { class: 'row' }, button('Use all the enemies in the box', () => useAll('Enemy', 'enemies'), 'mini'), button('Use all the treasures in the box', () => useAll('Treasure', 'treasures'), 'mini')),
      h('div', { class: 'row' }, button('Include… (click enemies and treasures)', () => includeMode(e, byCls, counted.map((x) => x.id), [], include), 'mini primary'),
        button('Move the box…', () => moveBoxMode(e, g, set), 'mini')),
      h('div', { class: 'muted small' }, 'Counting box'),
      num('Width (m)', W(0), size(0)), num('Depth (m)', W(1), size(1)), num('Height (m)', W(2), size(2)),
      num('Turn (°)', yawOf(g.rot), (v) => set({ rot: quatOf(v) }, 'box turn'), 5),
      num('Opens after (s)', g.head[1], (v) => set({ head: [g.head[0], Math.max(0, v), g.head[2], g.head[3]] }, 'open wait'), 0.5, '0 = the game\'s normal wait (2 s); some game gates wait 4, 5 or 9.8 s'),
      adv);
  })();
  return root;
}
