// Nintendo ground made moldable (user 2026-12-06: "Why cant we reshape nintendo ground? ... only the terrain itself and not all the objects",
// then "Okay just try to push the points. When you do this on an original nintendo level make a popup ...").
// An overworld's ground is no height map: it is the game's ground models (Terrain/Area/AreaNNN/Grounds/Bases = ground + its edge overlays,
// Grounds/Hills = the hill models) and one walking collision (MergeCollisions/..._MC_Terrain_MRG). The brush paints ONE height change field
// (P.groundSculpt.d: 'i,j' -> cm, cells of P.groundSculpt.cell cm in game coordinates); every ground model's points are pushed up / down by the
// field where they stand, so overlays stay on the ground and the collision matches what you see. Objects are not moved.
// The build writes the same field into the game's models (backend/groundsculpt.py). All game-untested.
import * as THREE from 'three';
import { S, pushUndo, markDirty, emit, on } from './state.js';
import { h, log, dialog, slider } from './util.js';
import { V2U, U2V } from './viewport.js';

let C = null;
export function init(ctx) { C = ctx; }

export const GROUND_RE = /\/Terrain\/Area\/Area\d+\/(Rooms\/)?Grounds?\/(?!stg_Area\d+_(Ceiling|Wall))|\/MergeCollisions\/[^/]*MC_Terrain_MRG/;     // every Grounds folder (= groundsculpt.GROUND_RE)
export const isGroundPkg = (pkg) => !!pkg && GROUND_RE.test(pkg) && !/_Air$/i.test(pkg);
const G = () => (S.project && S.project.groundSculpt) || null;
export const active = () => !!G();
const T = (S.gsBrush ||= { op: 'raise', width: 6, strength: 60 });          // width in m, strength in cm per second at the middle

// ---- the field
function key(i, j) { return i + ',' + j; }
function cellV(i, j) { const g = G(); return (g && g.d[key(i, j)]) || 0; }
export function dzAt(x, y) {
  const g = G(); if (!g) return 0;
  const c = g.cell, fx = x / c, fy = y / c, i = Math.floor(fx), j = Math.floor(fy), tx = fx - i, ty = fy - j;
  return cellV(i, j) * (1 - tx) * (1 - ty) + cellV(i + 1, j) * tx * (1 - ty) + cellV(i, j + 1) * (1 - tx) * ty + cellV(i + 1, j + 1) * tx * ty;
}
function setCell(i, j, v) { const g = G(); const k = key(i, j); if (Math.abs(v) < 0.05) delete g.d[k]; else g.d[k] = Math.round(v * 10) / 10; }

// ---- the ground models in the view
function groundMeshes() { const out = []; if (C && C.ents) C.ents.ghost.traverse((o) => { if (o.isMesh && o.userData.ghostGeo && isGroundPkg(o.userData.meshPkg)) out.push(o); }); return out; }
// first touch: own copy of the geometry (the cache shares it) + the points where the game put them, in view space
function prep(m) {
  if (m.userData.gs) return m.userData.gs;
  m.geometry = m.geometry.clone();
  const pos = m.geometry.attributes.position, n = pos.count, W = new Float32Array(n * 3), v = new THREE.Vector3();
  const box = new THREE.Box3();
  for (let i = 0; i < n; i++) { v.fromBufferAttribute(pos, i).applyMatrix4(m.matrix); W[i * 3] = v.x; W[i * 3 + 1] = v.y; W[i * 3 + 2] = v.z; box.expandByPoint(v); }
  return (m.userData.gs = { W, inv: m.matrix.clone().invert(), box });
}
// the field applied to the points of one model (only those in rect = [x0, y0, x1, y1] in game cm, or all)
function applyMesh(m, rect) {
  const gs = prep(m), pos = m.geometry.attributes.position, W = gs.W, off = S.ghostOffset || [0, 0], v = new THREE.Vector3();
  if (rect) {      // the model's box in game coordinates
    const ux0 = gs.box.min.x - off[0], ux1 = gs.box.max.x - off[0], uy0 = -(gs.box.max.y + off[1]), uy1 = -(gs.box.min.y + off[1]);
    if (ux1 < rect[0] || ux0 > rect[2] || uy1 < rect[1] || uy0 > rect[3]) return false;
  }
  let moved = 0;
  for (let i = 0, n = pos.count; i < n; i++) {
    const ux = W[i * 3] - off[0], uy = -(W[i * 3 + 1] + off[1]);
    if (rect && (ux < rect[0] || ux > rect[2] || uy < rect[1] || uy > rect[3])) continue;
    v.set(W[i * 3], W[i * 3 + 1], W[i * 3 + 2] + dzAt(ux, uy)).applyMatrix4(gs.inv);
    pos.setXYZ(i, v.x, v.y, v.z); moved++;
  }
  if (!moved) return false;
  pos.needsUpdate = true;
  if (m.userData.geoKind === 'visual') m.geometry.computeVertexNormals();
  m.geometry.computeBoundingSphere(); m.geometry.computeBoundingBox();
  return true;
}
function applyRect(rect) { for (const m of groundMeshes()) applyMesh(m, rect); }
// a ground model that arrives while the map loads (panels_left addPiece): the saved field on it
export function onPiece(m) {
  const own = S.project && S.project.groundOwn;
  if (own && (own.hide || []).includes(m.userData.meshPkg)) { m.visible = false; m.userData.gsHidden = true; return; }      // converted: Nintendo's ground is not there any more
  const g = G(); if (!g || !isGroundPkg(m.userData.meshPkg) || !Object.keys(g.d).length) return;
  applyMesh(m, null);
}
export function applyAll() { for (const m of groundMeshes()) applyMesh(m, null); }

// the game's own height under a cell (the ground models now, minus the change): for Flatten and Smooth
const baseCache = new Map();
const ray = new THREE.Raycaster();
function baseAt(i, j, vis) {
  const k = key(i, j); if (baseCache.has(k)) return baseCache.get(k);
  const g = G(), x = (i + 0.5) * g.cell, y = (j + 0.5) * g.cell, o = U2V(x, y, 200000);
  ray.set(o, new THREE.Vector3(0, 0, -1)); ray.far = 400000;
  const hit = ray.intersectObjects(vis, false)[0];
  const b = hit ? V2U(hit.point)[2] - dzAt(x, y) : null;
  baseCache.set(k, b); return b;
}
on('project-opened', () => baseCache.clear());

// ---- the brush
let stroke = null;
export function begin(p) {
  if (!G()) return;
  stroke = { before: new Map(), target: p[2], vis: groundMeshes().filter((m) => m.userData.geoKind === 'visual' && m.visible) };
  apply(p, 0.03);
}
export function apply(p, dt) {
  const g = G(); if (!stroke || !g || !p) return;
  const c = g.cell, R = T.width * 100 / 2, i0 = Math.floor((p[0] - R) / c), i1 = Math.ceil((p[0] + R) / c), j0 = Math.floor((p[1] - R) / c), j1 = Math.ceil((p[1] + R) / c);
  const rate = T.strength * dt;
  for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
    const d = Math.hypot(i * c - p[0], j * c - p[1]); if (d > R) continue;
    const s = 1 - d / R, w = s * s * (3 - 2 * s);
    const k = key(i, j), cur = cellV(i, j); if (!stroke.before.has(k)) stroke.before.set(k, cur);
    let nv = cur;
    if (T.op === 'raise') nv = cur + rate * w;
    else if (T.op === 'lower') nv = cur - rate * w;
    else if (T.op === 'erase') nv = cur * Math.max(0, 1 - 2.5 * dt * w);
    else if (T.op === 'smooth') { const avg = (cellV(i - 1, j) + cellV(i + 1, j) + cellV(i, j - 1) + cellV(i, j + 1)) / 4; nv = cur + (avg - cur) * Math.min(1, 6 * dt * w); }
    else if (T.op === 'flatten') { const b = baseAt(i, j, stroke.vis); if (b == null) continue; nv = cur + (stroke.target - (b + cur)) * Math.min(1, 4 * dt * w); }
    setCell(i, j, nv);
  }
  applyRect([i0 * c - c, j0 * c - c, i1 * c + c, j1 * c + c]);
}
export function end() {
  if (!stroke) return; const st = stroke; stroke = null;
  const after = new Map(); for (const k of st.before.keys()) after.set(k, cellV(...k.split(',').map(Number)));
  const changed = [...st.before].some(([k, v]) => Math.abs(v - after.get(k)) > 0.05);
  if (!changed) return;
  const rectOf = () => { const g = G(), ks = [...st.before.keys()].map((k) => k.split(',').map(Number)); const is = ks.map((x) => x[0]), js = ks.map((x) => x[1]);
    return [Math.min(...is) * g.cell - g.cell, Math.min(...js) * g.cell - g.cell, Math.max(...is) * g.cell + g.cell, Math.max(...js) * g.cell + g.cell]; };
  const put = (vals) => { if (!G()) return; for (const [k, v] of vals) setCell(...k.split(',').map(Number), v); applyRect(rectOf()); markDirty('json'); emit('ground-sculpted'); refreshPanel(); };
  pushUndo({ label: 'shape the ground (' + ({ raise: 'raise', lower: 'lower', smooth: 'smooth', flatten: 'flatten', erase: 'back to Nintendo\'s' })[T.op] + ')', undo: () => put(st.before), redo: () => put(after) });
  markDirty('json'); emit('ground-sculpted'); refreshPanel();
}
export const busy = () => !!stroke;

// ---- the ring under the mouse
let ring = null;
export function showRing(p) {
  if (!C || !C.vp) return;
  if (!ring) { ring = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: '#ffd24a', depthTest: false, transparent: true })); ring.renderOrder = 50; ring.raycast = () => {}; C.vp.helpers.add(ring); }
  if (!p || !(S.tool === 'terrain' && G())) { ring.visible = false; return; }
  const R = T.width * 100 / 2, pts = [];
  for (let a = 0; a <= 64; a++) { const t = a / 64 * Math.PI * 2, x = p[0] + Math.cos(t) * R, y = p[1] + Math.sin(t) * R; pts.push(U2V(x, y, p[2] + 15)); }
  ring.geometry.setFromPoints(pts); ring.visible = true;
  ring.material.color.set(T.op === 'lower' ? '#ff7a59' : T.op === 'erase' ? '#bbbbbb' : T.op === 'raise' ? '#ffd24a' : '#7fd0ff');
}

// ---- the toolbar button and its question
// user 2026-12-06: "I want the same terrain editor in every level as in the new levels. So with all the stuff" + "Convert to moldable ground but
// explicitly state this. Also only convert the ground and not all the other things that are placed on the ground" (backend/groundconvert.py)
export const converted = () => !!(S.project && S.project.groundOwn);
export async function openFromToolbar(setTool) {
  const P = S.project; if (!P) return;
  if (P.groundOwn) { setTool('terrain'); if (C.showRight) C.showRight('Terrain'); return; }
  const kept = P.groundSculpt && Object.keys(P.groundSculpt.d || {}).length;
  const body = h('div', {},
    h('p', {}, 'Hey, terrain editing isn\'t really supported in original levels, because they are not made of moldable ground.'),
    h('p', {}, h('b', {}, 'Would you like to try to change this map into moldable terrain?')),
    h('div', { class: 'card' }, h('b', {}, 'What converting does'),
      h('ul', {},
        h('li', {}, h('b', {}, 'Only the ground itself is converted. '), 'Nintendo\'s ground models and the floor you walk on are replaced by moldable ground, measured from them: the same heights where you start.'),
        h('li', {}, h('b', {}, 'Everything placed on the ground stays Nintendo\'s: '), 'rocks, walls, houses, plants, the background and every object.'),
        h('li', {}, 'You get the whole Terrain editor of your own levels: Shape, Quick shapes, Ground paint, Water, No Pikmin floor and Props.'),
        h('li', {}, 'The ground\'s look comes from Nintendo\'s 8 most used ground materials; the rest of the map shows the most used one until you paint it.'),
        h('li', {}, 'Building it needs Unreal Engine, like your own levels. "Back to Nintendo\'s ground" in the Terrain panel undoes it.'))),
    kept ? h('div', { class: 'hint' }, 'Your pushes of the ground so far are kept in the new ground.') : null,
    h('div', { class: 'hint' }, 'New and not tested in the game yet.'));
  if ((await dialog('Terrain', body, [{ label: 'No', value: null }, { label: 'Yes, convert the ground', primary: true, value: 'ok' }])) !== 'ok') return;
  await C.saveProject();
  log('measuring Nintendo\'s ground …');
  const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/ground-convert', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ on: true }) })
    .then((x) => x.json()).catch((e) => ({ error: e.message }));
  if (!r || r.error) { log('could not convert the ground: ' + ((r && r.error) || '?'), 'error'); return; }
  for (const l of r.log || []) log(l.trim());
  await C.openProject(S.name);
  setTool('terrain'); if (C.showRight) C.showRight('Terrain');
  log('the ground is moldable now (' + r.n + ' x ' + r.n + ' points, ' + r.cell + ' cm apart): the whole Terrain editor works here. Everything on the ground stays Nintendo\'s.', 'ok');
}
export async function backToNintendo() {
  if (!S.project || !S.project.groundOwn) return;
  if ((await dialog('Back to Nintendo\'s ground', h('div', {}, h('p', {}, 'Nintendo\'s own ground comes back and your moldable ground is put away (a snapshot keeps it: File > Snapshots).')),
    [{ label: 'Cancel', value: null }, { label: 'Back to Nintendo\'s ground', primary: true, value: 'ok' }])) !== 'ok') return;
  await C.saveProject();
  const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/ground-convert', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ on: false }) })
    .then((x) => x.json()).catch((e) => ({ error: e.message }));
  if (!r || r.error) { log('could not go back: ' + ((r && r.error) || '?'), 'error'); return; }
  await C.openProject(S.name);
  log('Nintendo\'s ground is back', 'ok');
}
// the header of the Terrain panel on a converted game map: says what it is, and the way back
export function convertedNote() {
  return h('div', { class: 'card gsconv' }, h('b', {}, 'Moldable ground (converted from Nintendo\'s)'),
    h('div', { class: 'hint' }, 'Only the ground was converted; everything on it (rocks, walls, houses, plants, objects) stays Nintendo\'s. In the game Nintendo\'s ground is hidden and this one is built in its place.'),
    h('div', { class: 'row' }, h('button', { class: 'mini', onclick: () => backToNintendo() }, 'Back to Nintendo\'s ground')));
}

// ---- the panel (right side, Terrain tab)
let panelEl = null;
function refreshPanel() { if (panelEl && panelEl.isConnected) panelEl.replaceWith(panel()); }
export function panel() {
  const g = G();
  if (!g) return h('div', { class: 'muted' }, 'Click Terrain on the toolbar to make this map\'s ground moldable.');
  const n = Object.keys(g.d).length, maxUp = Math.max(0, ...Object.values(g.d)), maxDown = Math.min(0, ...Object.values(g.d));
  const opBtn = (op, label, tip) => h('button', { class: 'chip' + (T.op === op ? ' on' : ''), title: tip, onclick: () => { T.op = op; refreshPanel(); } }, label);
  const el = h('div', { class: 'terrapanel gsculpt' },
    h('h3', {}, 'Nintendo ground'),
    h('div', { class: 'hint' }, 'Paint with the left mouse button. The ground models, their painted edges and the floor you walk on move together; objects stay where they are.'),
    h('div', { class: 'chips' },
      opBtn('raise', 'Raise', 'Push the ground up'), opBtn('lower', 'Lower', 'Push the ground down'),
      opBtn('smooth', 'Smooth', 'Even out your changes'), opBtn('flatten', 'Flatten', 'Bring the ground to the height where the stroke started'),
      opBtn('erase', 'Back to Nintendo\'s', 'Undo your changes under the brush')),
    slider('Brush width (m)', T.width, 1, 30, 0.5, (v) => { T.width = v; }),
    slider('Strength (cm per second)', T.strength, 5, 300, 5, (v) => { T.strength = v; }),
    h('div', { class: 'hint', id: 'gs-stats' }, n ? n + ' spots changed, highest +' + (maxUp / 100).toFixed(2) + ' m, lowest ' + (maxDown / 100).toFixed(2) + ' m' : 'No changes yet.'),
    n ? h('button', { class: 'btn', onclick: async () => {
      if ((await dialog('Back to Nintendo\'s ground', h('p', {}, 'Put the whole ground back the way Nintendo made it?'), [{ label: 'Cancel', value: null }, { label: 'Put it back', primary: true, value: 'ok' }])) !== 'ok') return;
      const before = { ...g.d }; g.d = {}; applyAll(); markDirty('json'); refreshPanel();
      pushUndo({ label: 'ground back to Nintendo\'s', undo: () => { const gg = G(); if (gg) { gg.d = { ...before }; applyAll(); refreshPanel(); } }, redo: () => { const gg = G(); if (gg) { gg.d = {}; applyAll(); refreshPanel(); } } });
    } }, 'Put all the ground back') : null,
    h('div', { class: 'hint' }, 'The build changes Nintendo\'s ground models, the floor you walk on and the Pikmin walking map in place (no Unreal needed). Not tested in the game yet.'));
  panelEl = el; return el;
}
