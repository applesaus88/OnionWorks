// W1 work height (user 2026-10-26: "it is kinda a pain to work in different height layers. Maybe a function to set the camera on a specific
// height?"): a height to work at - the camera turns around it, 'hide above' cuts away everything higher (also for clicks), and clicks / new
// objects land on the first floor at or below it (a castle's upper floor, a ledge), not on the roof or the ground far below. PgUp / PgDn: 1 m.
import * as THREE from 'three';
import { S, on, emit, markDirty } from './state.js';
import { h, log, promptBox } from './util.js';
import { V2U } from './viewport.js';

let C = null, box = null;
export function initWorkHeight(ctx) {
  C = ctx;
  S.work = { on: false, z: 0, hide: false, cut: 250 };          // z in cm (Unreal = view z); 'hide above' keeps 2.5 m above the work height
  on('project-opened', () => {
    if (S.work.on || S.work.hide) setWork({ on: false, hide: false }); else draw();
    const ai = S.project && S.project.aiBuilt;                  // W6 a map an AI build script made (backend/aibuild.py)
    if (ai) log('built by ' + (ai.script || 'a build script') + (ai.date ? ' (' + ai.date + ')' : '') + ': ' + (ai.groups || []).length + ' groups (Outliner > By group)' + ((S.project.workHeights || []).length ? ', ' + S.project.workHeights.length + ' work heights (top left)' : ''));
  });
  draw();
  on('tool-changed', () => draw());
}
export const redrawWorkBar = () => draw();
// change the work height (patch: on, z, hide); the camera moves up / down with it
export function setWork(patch) {
  const w = S.work, wasOn = w.on, oldZ = w.z;
  Object.assign(w, patch);
  if (w.on) {
    const dz = wasOn ? w.z - oldZ : w.z - C.vp.controls.target.z;
    if (dz) { C.vp.controls.target.z += dz; C.vp.camera.position.z += dz; C.vp.controls.update && C.vp.controls.update(); }
  }
  clip(); draw(); emit('work-height', w);
}
export function stepWork(dz) { if (!S.work.on) setWork({ on: true, z: Math.round(C.vp.controls.target.z) }); setWork({ z: S.work.z + dz }); log('work height ' + (S.work.z / 100).toFixed(1) + ' m (PgUp / PgDn)'); }
function clip() {
  const r = C.vp.renderer, w = S.work;
  if (w.on && w.hide) { const z = w.z + w.cut; r.clippingPlanes = [new THREE.Plane(new THREE.Vector3(0, 0, -1), z)]; C.vp.clipZ = z; }
  else { r.clippingPlanes = []; C.vp.clipZ = null; }
}
// a click at the work height: where the mouse ray crosses it, on the first floor at or below it (your models' floors count)
export function workHit(e) {
  const ray = C.vp.ray(e), z = S.work.z;
  if (Math.abs(ray.direction.z) < 1e-6) return null;
  const t = (z - ray.origin.z) / ray.direction.z; if (t < 0) return null;
  const v = ray.origin.clone().addScaledVector(ray.direction, t), u = V2U(v);
  const g = C.ents.groundZ(u[0], u[1], z + 50);
  return [u[0], u[1], g != null && isFinite(g) ? g : z];
}
// W6 named heights (project.workHeights: [{name, z}], from the AI build kit or '+ name')
const named = () => (S.project && S.project.workHeights) || [];
async function nameHeight() {
  const nm = await promptBox('Name this height', 'Name (e.g. castle deck, upper ledge)', ''); if (!nm || !nm.trim()) return;
  S.project.workHeights = named().filter((x) => x.name !== nm.trim()).concat([{ name: nm.trim(), z: S.work.z }]); markDirty('json'); draw();
  log('work height "' + nm.trim() + '" ' + (S.work.z / 100).toFixed(1) + ' m kept in the map');
}
function draw() {
  const vpEl = document.getElementById('viewport'); if (!vpEl) return;
  if (!box) { box = h('div', { id: 'workh' }); vpEl.append(box); }
  const w = S.work || { on: false };
  // 2026-11-30 (fewer buttons for beginners): the bar shows while you place things (Place / Scatter / Cave tiles) or while it is switched on
  if (!S.project) { box.style.display = 'none'; return; }
  box.style.display = (w.on || w.hide || named().length || ['place', 'scatter', 'tiles'].includes(S.tool)) ? '' : 'none';
  const num = h('input', { type: 'number', step: 0.5, value: (w.z / 100).toFixed(1), title: 'The work height in m', onchange: (e) => setWork({ on: true, z: Math.round(parseFloat(e.target.value || '0') * 100) }) });
  const chk = (label, v, fn, tip) => h('label', { title: tip }, h('input', { type: 'checkbox', checked: v, onchange: (e) => fn(e.target.checked) }), ' ' + label);
  box.replaceChildren(
    chk('Work height', w.on, (v) => setWork({ on: v, z: v ? Math.round(C.vp.controls.target.z) : w.z }), 'Work at one height: the camera turns around it, clicks and new objects land on the floor at that height (PgUp / PgDn: 1 m)'),
    ...(w.on ? [num, h('span', { class: 'muted' }, 'm'),
      h('button', { class: 'mini', title: '1 m up (PgUp)', onclick: () => stepWork(100) }, '▲'), h('button', { class: 'mini', title: '1 m down (PgDn)', onclick: () => stepWork(-100) }, '▼'),
      h('button', { class: 'mini', title: 'The height of the selected object', onclick: () => { const e = S.project.entities.find((x) => x.id === S.selection[0]); if (e) setWork({ z: Math.round(e.pos[2]) }); else log('select an object first', 'warn'); } }, 'from selection'),
      chk('hide above', w.hide, (v) => setWork({ hide: v }), 'Cut away everything more than 2.5 m above the work height, so lower floors can be seen and clicked'),
      h('button', { class: 'mini', title: 'Give this height a name (it is kept in the map: jump back to it later)', onclick: () => nameHeight() }, '+ name')] : []),
    ...(named().length ? [h('select', { class: 'mini', title: 'Jump to a named height (made by you or by the AI build script)', onchange: (e) => { const k = +e.target.value; if (k >= 0) { setWork({ on: true, z: named()[k].z }); log('work height: ' + named()[k].name + ' ' + (named()[k].z / 100).toFixed(1) + ' m'); } } },
      h('option', { value: -1 }, 'jump to…'), ...named().map((x, k) => h('option', { value: k }, x.name + ' ' + (x.z / 100).toFixed(1) + ' m')))] : []));
}
