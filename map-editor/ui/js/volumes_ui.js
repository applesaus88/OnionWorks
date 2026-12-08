// S147 boxes (volumes: water, hazards, sound, invisible walls ...) picked with a click in the view (a drag still draws a selection box),
// then moved / turned / sized with the same Move / Turn / Size handles as objects; Delete removes the box; one Undo step each.
// The picked box is S.volSel (its id); the Inspector shows it (volumePanel).
import * as THREE from 'three';
import { TransformControls } from 'three/addons/controls/TransformControls.js';
import { S, on, emit, markDirty, pushUndo, setSelection } from './state.js';
import { h, log, button, section, numfield, textfield, add } from './util.js';

// what each box is, in words a 12-year-old gets (what the build makes of it: placements.py VOLUME_CLASS / VENT_CLASS, geometry.py drone / camera)
export const VOL_INFO = {
  water: ['Water', 'Only Blue Pikmin are safe in it.'], lava: ['Fire vents', 'Fire vents inside this box: only Red Pikmin are safe.'],
  fire: ['Burning floor', 'Burning floor tiles inside this box: only Red Pikmin are safe.'], poison: ['Poison vents', 'Poison vents inside this box: only White Pikmin are safe.'],
  electric: ['Electric vents', 'Electric vents inside this box: only Yellow Pikmin are safe.'], gas: ['Bubble vents', 'Bubble vents inside this box.'],
  airwall: ['Invisible wall', 'Nobody can walk through it - for the edge of the map.'], killplane: ['Deep water (out of the map)', 'Whoever falls in is out of the map and put back.'],
  camera: ['Camera zone', 'The game camera moves closer in this narrow space.'], navmodifier: ['Path blocker', 'The Pikmin do not walk here until it opens (with a trigger).'],
  drone: ['Drone wall', 'A wall only for the drone (the flying camera of the game).'], sound: ['Background sound', 'Wind, water, birds ... are heard around here.'],
};
export const volName = (v) => (VOL_INFO[v.type] || [v.type])[0] + (v.name ? ' "' + v.name + '"' : '');

let C = null, vg = null, drag = null;
export function initVolumes(ctx) {
  C = ctx;
  on('selection', (ids) => { if (ids && ids.length && S.volSel) clearVolume(); });      // picking objects ends the box
  on('project-opened', () => clearVolume(true));
  C.ents.onVolumes = () => refreshVolume();
}
const vol = () => (S.volSel && S.project ? S.project.volumes.find((v) => v.id === S.volSel) : null);
const groupOf = (id) => C.ents.volGroup.children.find((g) => g.userData.volumeId === id) || null;

function gizmo() {
  if (vg) return vg;
  vg = new TransformControls(C.vp.camera, C.vp.renderer.domElement); vg.setSize(0.9); C.vp.scene.add(vg); vg.visible = false;
  vg.addEventListener('dragging-changed', (ev) => { C.vp.controls.enabled = !ev.value && C.vp.mode === 'orbit'; vg.dragging = ev.value; if (ev.value) dragStart(); else dragEnd(); });
  vg.addEventListener('objectChange', dragMove);
  return vg;
}
export function volGizmoMode(m) { if (!vg) return; vg.setMode(m); vg.showX = m !== 'rotate'; vg.showY = m !== 'rotate'; vg.showZ = true; }      // turning is around the up axis only
export const volGizmo = () => vg;             // for the tests
export const volGizmoBusy = () => !!(vg && vg.visible && (vg.axis || vg.dragging));

// the box under the mouse (only the ones that are shown), or null
export function volumeAt(e) {
  if (!S.project || !S.project.volumes.length) return null;
  const hit = C.vp.pick(e, [C.ents.volGroup]);
  let o = hit && hit.object; while (o && !o.userData.volumeId) o = o.parent;
  return o ? o.userData.volumeId : null;
}
// draw the picked box brighter and put the handles on it (again after every rebuild of the boxes)
export function refreshVolume() {
  for (const g of C.ents.volGroup.children) { const on1 = g.userData.volumeId === S.volSel; g.children[0].material.opacity = on1 ? 0.45 : g.userData.volType === 'airwall' ? 0.12 : 0.28; g.children[1].material.color.set(on1 ? '#ffffff' : g.userData.col); }
  const g = S.volSel && groupOf(S.volSel);
  if (!g || !g.visible) { if (vg) { vg.detach(); vg.visible = false; } return; }
  const t = gizmo(); t.attach(g); t.visible = true; volGizmoMode(C.ents.gizmo.mode || 'translate');
}
export function selectVolume(id) {
  S.volSel = id;
  if (S.selection.length) setSelection([]); else emit('selection', S.selection);      // the Inspector shows the box
  refreshVolume();
  const v = vol(); if (v) log('box picked: ' + volName(v) + ' - drag the handles (Move / Turn / Size), Delete removes it');
}
export function clearVolume(quiet) {
  if (!S.volSel) return;
  S.volSel = null; if (C) refreshVolume();
  if (!quiet) emit('selection', S.selection);
}
// the box from its drawn group: the group sits in the middle of the box and is scaled to its size (entities.buildVolumes)
function fromGroup(v, g) {
  g.rotation.x = 0; g.rotation.y = 0;
  g.scale.set(Math.max(g.scale.x, 20), Math.max(g.scale.y, 20), Math.max(g.scale.z, 20));
  v.size = [g.scale.x, g.scale.y, g.scale.z].map((q) => Math.round(q));
  v.center = [Math.round(g.position.x), Math.round(-g.position.y), Math.round(g.position.z - g.scale.z / 2)];
  v.yaw = +(-THREE.MathUtils.radToDeg(g.rotation.z)).toFixed(1);
}
const snap = (v) => ({ center: v.center.slice(), size: v.size.slice(), yaw: v.yaw || 0 });
function setBox(id, st) {
  const v = S.project.volumes.find((x) => x.id === id); if (!v) return;
  Object.assign(v, { center: st.center.slice(), size: st.size.slice(), yaw: st.yaw });
  C.ents.buildVolumes(); markDirty('json'); emit('entities-changed'); if (S.volSel === id) { refreshVolume(); emit('selection', S.selection); }
}
function dragStart() { const v = vol(); drag = v ? { id: v.id, before: snap(v) } : null; }
function dragMove() { const v = vol(), g = v && groupOf(v.id); if (drag && g) fromGroup(v, g); }
function dragEnd() {
  if (!drag) return;
  const v = vol(), { id, before } = drag; drag = null; if (!v) return;
  const after = snap(v);
  if (JSON.stringify(after) === JSON.stringify(before)) return;
  pushUndo({ label: 'change box ' + volName(v), undo: () => setBox(id, before), redo: () => setBox(id, after) });
  setBox(id, after);
}
// a change typed into the Inspector (one Undo step)
function changeBox(v, patch) { const before = snap(v); Object.assign(v, patch); const after = snap(v), id = v.id; pushUndo({ label: 'change box ' + volName(v), undo: () => setBox(id, before), redo: () => setBox(id, after) }); setBox(id, after); }
export function deleteVolume(id = S.volSel) {
  const L = S.project.volumes, i = L.findIndex((v) => v.id === id); if (i < 0) return false;
  const v = L[i];
  const put = (inMap) => { const k = L.indexOf(v); if (inMap && k < 0) L.splice(Math.min(i, L.length), 0, v); if (!inMap && k >= 0) L.splice(k, 1); if (!inMap && S.volSel === v.id) clearVolume(); C.ents.buildVolumes(); refreshVolume(); markDirty('json'); emit('entities-changed'); };
  pushUndo({ label: 'delete box ' + volName(v), undo: () => put(true), redo: () => put(false) });
  put(false); log('box removed: ' + volName(v) + ' (Undo brings it back)');
  return true;
}
// S150 a copy of the box next to it (one box width further), picked; and the box put on the ground (its bottom where the ground is under its middle)
export function duplicateVolume(id = S.volSel) {
  const v = S.project.volumes.find((x) => x.id === id); if (!v) return false;
  const a = THREE.MathUtils.degToRad(v.yaw || 0), d = v.size[0] + 100;
  const c = { ...JSON.parse(JSON.stringify(v)), id: Math.random().toString(36).slice(2, 10), center: [Math.round(v.center[0] + Math.cos(a) * d), Math.round(v.center[1] + Math.sin(a) * d), v.center[2]] };
  C.ents.addVolume(c); selectVolume(c.id); log('box copied: ' + volName(c) + ' (next to the first one)');
  return true;
}
export function groundVolume(id = S.volSel) {
  const v = S.project.volumes.find((x) => x.id === id); if (!v) return false;
  const z = Math.round(C.ents.groundZ(v.center[0], v.center[1], v.center[2] + v.size[2]));
  if (!Number.isFinite(z)) { log('no ground under the box', 'warn'); return false; }
  if (Math.abs(z - v.center[2]) < 1) { log('the box already stands on the ground'); return true; }
  const dz = z - v.center[2]; changeBox(v, { center: [v.center[0], v.center[1], z] }); log('box put on the ground (' + (dz > 0 ? 'up ' : 'down ') + (Math.abs(dz) / 100).toFixed(2) + ' m)');
  return true;
}
// the Inspector of the picked box
export function volumePanel() {
  const v = vol(); if (!v) return null;
  const root = h('div', {}), [name, what] = VOL_INFO[v.type] || [v.type, ''];
  const num = (label, val, fn) => numfield(label, val, (q) => { if (Number.isFinite(q)) fn(q); });
  add(root, section('Box: ' + name),
    h('div', { class: 'hint keep' }, what),          // the how-to is in the log line when a box is picked (the old dark look hides long hints)
    num('Width (m)', v.size[0] / 100, (q) => changeBox(v, { size: [Math.max(0.2, q) * 100, v.size[1], v.size[2]] })),
    num('Length (m)', v.size[1] / 100, (q) => changeBox(v, { size: [v.size[0], Math.max(0.2, q) * 100, v.size[2]] })),
    num('Height (m)', v.size[2] / 100, (q) => changeBox(v, { size: [v.size[0], v.size[1], Math.max(0.2, q) * 100] })),
    num('Turn (degrees)', v.yaw || 0, (q) => changeBox(v, { yaw: q })),
    num('Bottom height (m)', +(v.center[2] / 100).toFixed(2), (q) => changeBox(v, { center: [v.center[0], v.center[1], q * 100] })),
    textfield('Name (only for you)', v.name || '', (q) => { v.name = q; markDirty('json'); }),
    h('div', { class: 'row' }, button('Copy it', () => duplicateVolume(v.id)), button('Put on the ground', () => groundVolume(v.id))),
    h('div', { class: 'row' }, button('Delete box', () => deleteVolume(v.id)), Object.assign(button('Done', () => clearVolume()), { title: 'Let go of this box.' })));
  return root;
}
