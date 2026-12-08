// Connections: how objects work together (button -> gate, tunnel <-> tunnel, path opener <- obstacle, cave entrance -> cave), as coloured lines in
// the 3D view and as plain words in the inspector, with "Connect to…" / "Put it over…" / "Leads to" so nobody has to type ids.
import * as THREE from 'three';
import { S, on, emit, entityById, setSelection, markDirty, pushUndo } from './state.js';
import { h, log, button, section, picPicker, checkbox } from './util.js';
import { U2V, V2U } from './viewport.js';

export const CONN_COLOR = { bounce: '#ff8fd0', blow: '#7fd4ff', valve: '#4fc3f7', switch: '#ffd23f', warp: '#c08bff', opens: '#5fd16f', moves: '#ff9a3c' };
const ICON = { switch: '●', warp: '◎', opens: '', leads: '→', moves: '▸', event: '!', warn: '!', info: 'i' };
let data = { links: [], info: {}, fields: {} };
let group = null, boxes = null, timer = null, pick = null;
export let showLines = true;
const C = () => window.P4.C;

export function connectionsData() { return data; }
// the Pikmin floor (navmesh) update (user 2026-10-22: "Add a button that manual updates the navmesh ... the editor pauses when there is a navmap update and
// now I can easy place a lot of object and then it updates in one go. Also add a loading bar"): edits only count up; the button (top bar) or a build runs it
S.navPending = 0;
S.navAuto = /[?&]test=1/.test(location.search);          // the editor tests were written for the old way (a test of the button sets it off)
let navBusy = null;
const tick = () => new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));
function navBar() {
  let el = document.getElementById('navprogress');
  if (!el) { el = h('div', { id: 'navprogress' }, h('div', { class: 'np-label' }, ''), h('div', { class: 'progress' }, h('div', {}))); document.body.append(el); }
  return { set: (pct, txt) => { el.style.display = 'block'; el.querySelector('.np-label').textContent = 'Updating the Pikmin floor: ' + txt; el.querySelector('.progress > div').style.width = Math.round(pct) + '%'; },
    done: () => { el.style.display = 'none'; } };
}
export function updateNavmesh() {
  if (navBusy) return navBusy;
  navBusy = (async () => { try { await refreshConnections(navBar()); S.navPending = 0; emit('nav-pending'); } finally { navBusy = null; } })();
  return navBusy;
}
let connSeq = 0;
// the paths the selected objects follow: their 'Path name to follow' -> the path objects with that name (entities.buildRoutes lights them up)
// relight right after any edit / undo of the selection (not only when the next connections answer arrives)
let relightT = 0;
const relight = () => { clearTimeout(relightT); relightT = setTimeout(() => { if (S.selection && S.selection.length && S.paths && Object.keys(S.paths).length && C() && C().ents && C().ents.buildRoutes) C().ents.buildRoutes(); }, 50); };
on('entity-edited', relight); on('undo-changed', relight);
export function litPaths() {
  const out = new Set();
  if (!data || !S.selection || !S.selection.length) return out;
  const tags = data.pathTags || {};
  for (const id of S.selection) {
    // the path it walks NOW: an edit (Walk a path…, undo) wins over the last connections answer (user 2026-12-06: the old path stayed lit)
    const f = (data.fields || {})[id], e = entityById(id), ed = f && f.path && e && ((e.props && e.props.blobEdits) || []).find((x) => x.sec === f.path.sec && x.part === f.path.part && +x.off === f.path.off);
    const cur = ed ? ed.value : f && f.path && f.path.value;
    if (empty(cur)) continue;
    for (const [pid, t] of Object.entries(tags)) if (t === cur) out.add(pid);
  }
  return out;
}
export async function refreshConnections(bar) {
  if (C() && C().ents && !C().ents.litPaths) C().ents.litPaths = litPaths;
  if (!S.project || !S.name) return;
  let creep = null;
  if (bar) { bar.set(3, 'reading your objects'); await tick(); let p = 5; creep = setInterval(() => { p = Math.min(60, p + (60 - p) * 0.12); bar.set(p, 'working out paths, bags, bridges and object floors'); }, 120); }
  const mySeq = ++connSeq, myMap = S.name;
  try {
    const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/connections', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ proj: S.project }) }).then((x) => x.json());
    // an older question answered after a newer one (2026-12-03: the slow first answer after opening a map came back last and wiped a landing
    // spot's new box): only the newest answer for this map is used
    if (mySeq !== connSeq || myMap !== S.name) { if (creep) clearInterval(creep); if (bar) bar.done(); return; }
    if (r && !r.error) { data = r; if (S.selection && S.selection.length && S.paths && Object.keys(S.paths).length) C().ents.buildRoutes(); }     // lit paths of the selection
  } catch (e) { /* keep the last result */ }
  if (creep) clearInterval(creep);
  if (bar) { bar.set(65, 'bridges'); await tick(); }
  stretchToSections();                                           // a bridge stretched before its data was there (a fresh copy)
  for (const id of Object.keys(data.bridges || {})) {           // every clay bridge, selected or not: no sideways lean (its slope stays as set)
    const e = entityById(id);
    if (e && e.tilt && Math.abs(+e.tilt[0] || 0) >= 0.01) { e.tilt = [0, +e.tilt[1] || 0]; const g = C().ents.proxies.get(id); if (g) C().ents.applyTransform(e, g); markDirty('json'); log(e.name + ': a clay bridge never leans sideways - set back to level', 'info'); }
  }
  for (const [id, br] of Object.entries(data.bridges || {})) {   // the bridge's model shows its length: the far end at sections x 40 cm
    const e = entityById(id), g = C().ents.proxies.get(id);
    if (!e || !g || !br.n) continue;
    if (!(e.props ||= {})._bridgeN) e.props._bridgeN = br.n;        // S89: only filled in - the editor's length is the truth (an answer still on its way is older)
    if (g.userData.bridgeN === e.props._bridgeN) continue;
    C().ents.remove(id); C().ents.add(e);
    if (S.selection.includes(id)) setSelection([...S.selection]);
  }
  for (const [id, w] of Object.entries(data.walls || {})) {     // S88: a climbing wall's model shows its height (sections x 40 cm)
    const e = entityById(id), g = C().ents.proxies.get(id);
    if (!e || !g || !w.n) continue;
    if (!(e.props ||= {})._wallN) e.props._wallN = w.n;             // only filled in (like the bridges' length)
    if (g.userData.wallN === e.props._wallN) continue;
    C().ents.remove(id); C().ents.add(e);
    if (S.selection.includes(id)) setSelection([...S.selection]);
  }
  refreshUnder();                                                // a moved / sloped bridge: the too-low part under it again
  if (bar) { bar.set(75, 'drawing connections and fallen bags'); await tick(); }
  syncPupPaths();
  syncDrainPlugs();
  newBounceSpots();
  drawLines(); fillPanels();
  if (bar) { bar.set(88, 'drawing the floor'); await tick(); }
  emit('connections-updated');
  if (bar) { bar.set(100, 'done'); await tick(); bar.done(); log('Pikmin floor updated', 'ok'); }
}
// an edit: the floor waits for the button (S.navAuto: the old way, right after each edit - the tests and anyone who wants it)
function later() { if (S.navAuto) { clearTimeout(timer); timer = setTimeout(refreshConnections, 1200); return; } S.navPending++; emit('nav-pending'); }
on('project-opened', () => { data = { links: [], info: {}, fields: {} }; S.navPending = 0; emit('nav-pending'); setTimeout(refreshConnections, 500); });
on('entity-edited', () => { stretchToSections(); later(); if (data && (['moves', 'blows', 'bounces', 'geysers'].some((k) => data[k] && Object.keys(data[k]).length) || Object.values(data.fields || {}).some((f) => f.ice))) requestAnimationFrame(() => drawLines()); });   // bags: their fallen copy follows a move at once
// stretching a clay bridge sets its length (user 2026-10-20: "the bridge can't be stretched since the orange doesn't like that, add a way to dynamically
// set the length"): the game builds whole 40 cm sections and ignores the object's size, so a stretch along the bridge becomes sections and the
// object goes back to its normal size (scale handle, or the size fields)
// a box turned to run along d (its Y) and stay level across (its X horizontal): no sideways twist (user 2026-10-21 screenshot - setFromUnitVectors twisted it)
function alongQuat(d) {
  const y = d.clone().normalize(), x = new THREE.Vector3().crossVectors(y, new THREE.Vector3(0, 0, 1));
  if (x.lengthSq() < 1e-6) x.set(1, 0, 0); x.normalize();
  const z = new THREE.Vector3().crossVectors(x, y).normalize();
  return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, z));
}
// the low part under a clay bridge (user 2026-10-20: "set part of the underside of the sloped bridge as not walkable so Pikmin don't get stuck there if it
// is too close to the ground"): along the deck every 20 cm, the gap between its underside (25 cm under the walkway) and the floor below; under 45 cm = too
// low. The build puts a path blocker there that nothing opens (placements._expand_bridge_under). Stored in the bridge's own frame: y0..y1 along it, gz = floor
function underSpan(e) {
  const br = (data.bridges || {})[e.id]; if (!br) return null;
  const g = C().ents.proxies.get(e.id), ax = U2V(0, 1, 0).sub(U2V(0, 0, 0)).normalize(); if (g) ax.applyQuaternion(g.quaternion);
  const home = U2V(e.pos[0], e.pos[1], e.pos[2]), L = Math.hypot(br.end[0] - e.pos[0], br.end[1] - e.pos[1]);
  let y0 = null, y1 = null, gz = null;
  for (let t = 0; t <= L; t += 20) {
    const [x, y, z] = V2U(home.clone().add(ax.clone().multiplyScalar(t))), under = z + 10, f = C().ents.groundZ(x, y, under - 1);   // the columns' underside: column parent +15, SM_stg_Bridge_Line bottom -5 (game code S27)
    if (f === null || f === undefined || !isFinite(f)) continue;
    const gap = under - f;
    if (gap > -10 && gap < 45) { if (y0 === null) y0 = t; y1 = t; gz = gz === null ? f : Math.min(gz, f); }
  }
  return y0 === null ? null : { y0, y1, gz: +gz.toFixed(1) };
}
function refreshUnder() {
  for (const id of S.selection) {
    const e = entityById(id);
    if (!e || !e.props || !e.props.underBlock || !/BridgeFlexible/.test(e.cls || '') || !(data.bridges || {})[id]) continue;
    const sp = underSpan(e), want = sp || { y0: 0, y1: 0, gz: e.pos[2], none: true };
    if (JSON.stringify(want) !== JSON.stringify(e.props.underBlock)) { e.props.underBlock = want; markDirty('json'); }
  }
}
function levelBridges() {                                        // a clay bridge never leans sideways (game: none does); its slope along it stays
  if (C().ents.gizmo && C().ents.gizmo.dragging) return;
  for (const id of S.selection) {
    const e = entityById(id);
    if (!e || !/BridgeFlexible/.test(e.cls || '') || !e.tilt) continue;
    if (Math.abs(+e.tilt[0] || 0) < 0.01) continue;           // its slope is up to you (user 2026-10-21: "just remove the arbitrary limit")
    C().ents.setPose([e], (x) => { x.tilt = [0, +x.tilt[1] || 0]; }, 'bridge level');
    log(e.name + ': a clay bridge never leans sideways - set back to level (its slope stays)', 'info');
  }
}
function stretchToSections() {
  levelBridges();
  if (C().ents.gizmo && C().ents.gizmo.dragging) return;          // only once the handle is let go
  for (const id of S.selection) {
    const e = entityById(id), f = (data && data.fields || {})[id];
    if (!e || !/BridgeFlexible/.test(e.cls || '') || !f || !f.secs) continue;
    const sc = e.scale || [1, 1, 1];
    if (sc.every((v) => Math.abs(v - 1) < 0.01)) continue;
    const n0 = (e.props && e.props._bridgeN) || +f.secs.value || 0;
    let n = Math.max(2, Math.min(500, Math.round(((40 * n0 + 160) * sc[1] - 160) / 40)));
    if (n !== n0) { setField(e, f.secs, n, 'bridge length'); if (f.bey) setField(e, f.bey, 40 * n + 160, 'bridge length'); f.secs.value = n; if (f.bey) f.bey.value = 40 * n + 160; }
    C().ents.setPose([e], (x) => { x.scale = [1, 1, 1]; }, 'bridge length');
    log(e.name + ': ' + n + ' sections (' + ((40 * n + 160) / 100).toFixed(1) + ' m)' + (n !== n0 ? ' - stretched from ' + n0 : ''), 'ok');
  }
}
on('entities-changed', later);
on('hide-changed', () => { if (group) drawLines(); });         // the top bar's Hide triggers: the warp arrows / opener boxes go with them
// a fan or geyser just added has no landing line until the connections are worked out again: do that now (quietly, a moment later)
let lineTimer = null;
on('entities-changed', () => {
  if (!S.project || !data || !data.blows) return;               // the first answer after opening a map is still on its way
  const tried = data.lineTried || new Set();
  const missing = S.project.entities.some((e) => !tried.has(e.id) && ((/Circulator/.test(e.cls || '') && !(data.blows || {})[e.id]) || (/\/GGeyser/.test(e.cls || '') && !(e.props && e.props.linkB) && !(data.geysers || {})[e.id])));
  if (!missing) return;
  clearTimeout(lineTimer); lineTimer = setTimeout(async () => {
    const now = new Set(S.project.entities.filter((e) => /Circulator|\/GGeyser/.test(e.cls || '')).map((e) => e.id));
    await refreshConnections(); data.lineTried = now;        // asked once per object: one without a landing in its data is not asked for again
  }, 800);
});
on('selection', () => { stretchToSections(); if (data && data.links && data.links.length) drawLines(); });

// how the bag lies after the fall (user 2026-10-19): its model file IS the fallen bag (the game stands it up with a quarter turn), so the see-through
// copy at the landing ring is the model as stored, turned with the bag, lying on the landing height
const ghostMat = new THREE.MeshBasicMaterial({ color: '#ffb060', transparent: true, opacity: 0.5, depthWrite: false, depthTest: false, side: THREE.DoubleSide });
// (user 2026-10-27 screenshot: "the bag doesnt always gets placed in front of it when I move the bag") the moves are worked out for the pose the bag
// had then (mv.ref) and the floor update waits for its button, so a bag moved or turned since drew its fallen copy at the old spot. Every point is
// re-anchored in the bag's own frame to its pose NOW (the fall is the bag's animation: it moves and turns with the bag)
function reanchor(mv, e) {
  if (!mv || !mv.ref || !e) return mv;
  const [rx, ry, rz, ryaw] = mv.ref, yaw = e.yaw || 0;
  if (rx === e.pos[0] && ry === e.pos[1] && rz === e.pos[2] && ryaw === yaw) return mv;
  const a0 = THREE.MathUtils.degToRad(ryaw), a1 = THREE.MathUtils.degToRad(yaw), dz = e.pos[2] - rz;
  const P = (p) => {
    if (!p) return p;
    const dx = p[0] - rx, dy = p[1] - ry, lx = dx * Math.cos(a0) + dy * Math.sin(a0), ly = -dx * Math.sin(a0) + dy * Math.cos(a0);
    return [e.pos[0] + lx * Math.cos(a1) - ly * Math.sin(a1), e.pos[1] + lx * Math.sin(a1) + ly * Math.cos(a1), p[2] + dz, ...p.slice(3).map((v) => v + dz)];
  };
  return { ...mv, to: P(mv.to), land: P(mv.land), lie: mv.lie && mv.lie.map(P), path: mv.path && mv.path.map(P), lieAt: P(mv.lieAt),
    zones: mv.zones && mv.zones.map((z) => ({ ...z, center: P(z.center), yaw: (z.yaw || 0) + yaw - ryaw })),
    lieFloor: mv.lieFloor != null ? mv.lieFloor + dz : mv.lieFloor, ref: [e.pos[0], e.pos[1], e.pos[2], yaw], moved: true };
}
// (user 2026-10-27: "placing where it lands doesnt work") a paper bag's fall is its animation - the game lets no bag choose where it lands - so
// "Pick where it lands" moves the BAG (same turn): the clicked spot becomes the middle of where it lies, the bag keeps its height above the floor
function pickBagLanding(e, mv) {
  const el = C().vp.renderer.domElement;
  log('click the spot where the bag should land (Esc = cancel): the bag moves so it lands there', 'info'); el.style.cursor = 'crosshair';
  const done = () => { removeEventListener('pointerdown', onDown, true); removeEventListener('keydown', onKey, true); el.style.cursor = ''; };
  const onKey = (ev) => { if (ev.key === 'Escape') { done(); log('bag not moved'); } };
  const onDown = (ev) => {
    if (ev.button !== 0 || ev.target !== el) return;
    const p = window.P4.V1.surfacePick(ev); if (!p) return;
    ev.stopImmediatePropagation(); ev.preventDefault(); done();
    const m = reanchor(mv, e), at = m.lieAt || (m.lie && m.lie[1]) || m.land || m.to;
    if (!at) { log('this bag has no landing spot yet - update the Pikmin floor first', 'warn'); return; }
    const dx = p[0] - at[0], dy = p[1] - at[1];
    const g0 = C().ents.groundZ(e.pos[0], e.pos[1], e.pos[2] + 30), above = g0 != null && isFinite(g0) ? e.pos[2] - g0 : 0;
    const nx = e.pos[0] + dx, ny = e.pos[1] + dy, g1 = C().ents.groundZ(nx, ny, e.pos[2] + 400);
    C().ents.setPose([e], (q) => { q.pos = [+nx.toFixed(1), +ny.toFixed(1), +((g1 != null && isFinite(g1) ? g1 : e.pos[2]) + above).toFixed(1)]; }, 'bag lands here');
    log(e.name + ': moved ' + (Math.hypot(dx, dy) / 100).toFixed(1) + ' m so it lands where you clicked - check that it still stands at a ledge (below)', 'ok'); later();
  };
  addEventListener('pointerdown', onDown, true); addEventListener('keydown', onKey, true);
}
// (user 2026-12-06 "clicking on things in the primordial thicket freezes" - 2.7 s per click there): where the fallen copy goes takes up to a few
// hundred floor look-ups (the cube bags' gap walk), and every selection redraws the lines. Kept per bag until it, its move or the ground changes
const FALL_CACHE = new Map();
on('terrain-changed', () => FALL_CACHE.clear());       // (not on every object change: a move redraws, and the bag's own pose is in the key) on('project-opened', () => FALL_CACHE.clear());
// an object's reach: half the size of its drawn model (kept with the model, worked out again when its size changes)
function reachOf(x) {
  const g = C().ents.proxies.get(x.id); if (!g) return 50;
  // (2026-12-07 user: "the paper bag (cube) gets recalculated every time" I place an object: the key had the editor-wide model counter, which
  // goes up whenever ANY model arrives - now only this object's own model counts)
  const k = JSON.stringify(x.scale || 1) + ':' + (g.userData.hasModel ? 1 : 0) + ':' + g.children.length;
  if (g.userData._reachKey !== k) {
    const b = new THREE.Box3(); g.updateMatrixWorld(true); g.traverseVisible((o) => { if (o.isMesh) b.expandByObject(o); });
    const sz = b.isEmpty() ? null : b.getSize(new THREE.Vector3());
    g.userData._reach = sz ? Math.max(sz.x, sz.y) / 2 : 50; g.userData._reachKey = k;
  }
  return g.userData._reach;
}
// has this object's model arrived (its floor and size count once it has)
function modelState(x) { const g = C().ents.proxies.get(x.id); return g && g.userData.hasModel ? 1 : 0; }
// the objects (id + pose) that reach into the bag's push strip (from the bag to past where it lies) or its orange boxes
function bagStrip(e, mv) {
  const dx = mv.to[0] - e.pos[0], dy = mv.to[1] - e.pos[1], L0 = Math.hypot(dx, dy) || 1, ux = dx / L0, uy = dy / L0;
  const loc = (p) => { const qx = p[0] - e.pos[0], qy = p[1] - e.pos[1]; return [qx * ux + qy * uy, Math.abs(-qx * uy + qy * ux)]; };
  const half = reachOf(e) + 100;
  let far = L0, wide = half;
  for (const p of [mv.land, mv.lieAt, mv.lie && mv.lie[1], mv.lie && mv.lie[0]]) if (p) { const [a, b] = loc(p); far = Math.max(far, a); wide = Math.max(wide, b + half); }
  for (const z of mv.zones || []) { const ext = Math.max(...(z.extent || [100, 100]).slice(0, 2)) * 1.42, [a, b] = loc(z.center); far = Math.max(far, a + ext); wide = Math.max(wide, b + ext); }
  far += half + 200;
  const out = [];
  for (const x of S.project.entities) {
    if (x === e || !x.pos) continue;
    const r = reachOf(x), [a, b] = loc(x.pos);
    if (a > -half - r && a < far + r && b < wide + r) out.push(x.id + ':' + x.pos.join(',') + ':' + (x.yaw || 0) + ':' + JSON.stringify(x.scale || 1) + ':' + JSON.stringify(x.tilt || 0) + ':' + modelState(x));
  }
  return out;
}
function fallenGhost(e, mv, grp) {
  // a paper bag lies on its side (the game's own placement is right, user 2026-10-22); the Pikmin push it, it slides forward and drops off the edge:
  // the see-through copy is the bag exactly as drawn, only moved
  const g = C().ents.proxies.get(e.id); if (!g || !mv.to) return;
  const c = g.clone(true); const extra = [];
  c.traverse((o) => { if (o.isSprite || o.isLine || o.isPoints) extra.push(o); else if (o.isMesh) { o.material = ghostMat; o.renderOrder = 32; o.raycast = () => {}; } });
  extra.forEach((o) => o.parent && o.parent.remove(o));
  // every bag type the same way (user 2026-10-22 screenshot of a cube bag: "you haven't fixed the bag bug for other bag types"): straight ahead along
  // its push arrow; the far point = the end of its Pikmin path down (or where it lands / is pushed to when the type has no path boxes)
  const end = mv.lie ? mv.lie[1] : (mv.land || mv.to);
  const a = U2V(...e.pos), b = U2V(...end), t0 = U2V(...mv.to), flat = new THREE.Vector3(t0.x - a.x, t0.y - a.y, 0);
  if (flat.lengthSq() < 1) return;
  // (user 2026-12-06 "check it only if something changes in the path of the bag or on the orange bag box"): only objects that reach into the strip
  // the bag is pushed along (to the end of its fall) or into its orange boxes are in the key, and the game map's own pieces you moved
  const near = bagStrip(e, mv).join(';') + '|' + JSON.stringify(S.project.levelEdits || []);
  const ckey = JSON.stringify([modelState(e), near, e.pos, e.yaw || 0, e.scale || null, e.tilt || null, mv.to, mv.lieAt || null, mv.lie || null, mv.land || null, mv.lieFloor, mv.goal]);
  const hit = FALL_CACHE.get(e.id);
  if (hit && hit.key === ckey) { c.position.add(hit.off); const pv = new THREE.Group(); pv.add(c); pv.userData = { fallen: e.id }; c.visible = true; grp.add(pv); return; }
  const p0 = c.position.clone(); _fallStats.measured++;
  const fwd = flat.normalize();
  // it lies FLAT on the floor below (user 2026-10-22: "the whole underside of the bag should be flat on the ground"; the user placed a second bag where
  // the fallen one lies on Sun-Speckled Terrace: same turn, no tilt, 2.06 m straight ahead = just past the ledge edge, 50 cm above the lower floor like the
  // bag above it): the copy is NOT turned - it slides straight ahead until it is over the lower floor and keeps its height above the floor
  const gz = (vp, from) => { const [x, y] = V2U(vp); const z = C().ents.groundZ(x, y, from); return z != null && isFinite(z) ? z : null; };
  const box = new THREE.Box3();                      // only the drawn bag (the proxy also holds hidden pick / zone boxes that reach far below it)
  c.updateMatrixWorld(true); c.traverseVisible((o) => { if (o.isMesh) box.expandByObject(o); });
  if (box.isEmpty()) box.setFromObject(c);
  // (user 2026-12-05 screenshot: "paper bag (cube) still isnt in the hole itself"; earlier: "show where it get pushed to the max. And if there is a gap
  // in between where it could fall let it fall in the gap"): walk the copy along the push line up to where it would end; the first spot where its whole
  // footprint is over a drop (a hole, a trench) it falls in and rests on the bottom. A rise in front (a wall) stops the walk
  const gap = !/\/GYBoxCube/.test(e.cls || '') ? null : (() => {          // the cube bags (the others keep the game's measured fall)
    const o = U2V(...e.pos), under = box.min.z, sz = box.getSize(new THREE.Vector3()), cen0 = box.getCenter(new THREE.Vector3());
    const side = new THREE.Vector3(-fwd.y, fwd.x, 0), rf = Math.abs(sz.x * fwd.x) + Math.abs(sz.y * fwd.y), rs = Math.abs(sz.x * side.x) + Math.abs(sz.y * side.y);
    const endP = mv.lieAt ? U2V(mv.lieAt[0], mv.lieAt[1], 0) : b, maxT = Math.max(mv.goal || 115, endP.clone().sub(o).setZ(0).dot(fwd));
    // the whole box over the hole (its edges too: inside it, not on the rim); a hole a little smaller than the box: most of it (it tips in)
    const fits = (cen, k) => { const zs = []; for (const i of [-k, 0, k]) for (const j of [-k, 0, k]) zs.push(gz(cen.clone().add(fwd.clone().multiplyScalar(i * rf)).add(side.clone().multiplyScalar(j * rs)), e.pos[2] + 50));
      return zs.every((z) => z != null && z < under - 20) ? Math.max(...zs) : null; };
    let part = null;
    for (let t = 10; t <= maxT + rf; t += 5) {
      const cen = cen0.clone().add(fwd.clone().multiplyScalar(t));
      const whole = t <= maxT + rf / 2 ? fits(cen, 0.5) : null;
      if (whole != null) return { t, floor: whole };
      if (!part && t <= maxT) { const f = fits(cen, 0.4); if (f != null) part = { t, floor: f }; }
      const front = gz(cen.clone().add(fwd.clone().multiplyScalar(rf / 2 + 5)), e.pos[2] + 50);
      if (front != null && front > under + 25) break;              // a wall ahead: it stops there
    }
    return part;
  })();
  if (gap) {
    c.position.add(fwd.clone().multiplyScalar(gap.t)); c.position.z += gap.floor - box.min.z;
  } else if (mv.lieAt) {
    // (user 2026-10-22 screenshot: "just place the orange bag in the part that is marked in red ... remember that offset") it lies in the bag's own lower red
    // zone, a fixed offset from the bag: the copy's middle over the zone's middle, its underside on the floor there (or the zone's bottom)
    const [x, y, zb, zt] = mv.lieAt, cen = box.getCenter(new THREE.Vector3()), tv = U2V(x, y, 0);
    const f = gz(tv, zt + 20);
    // the fall is the bag's animation (the same drop for every bag of its kind): it ends there even with no ground under it - shown where the game puts it
    const floor = mv.lieFloor != null ? mv.lieFloor : f != null && f >= zb - 40 && f <= zt + 20 ? f : zb;
    c.position.add(new THREE.Vector3(tv.x - cen.x, tv.y - cen.y, floor - box.min.z));
  } else {
    const o = U2V(...e.pos), at = (t) => o.clone().add(fwd.clone().multiplyScalar(t));
    // (user 2026-10-22 "you didn't finish the bag glitch for all bags": a bag on a board / box the floor test does not see, and a bag over bumpy sand, came out
    // floating or half buried) the drop is measured from the bag's own UNDERSIDE, and the copy's underside is set on the floor below its whole footprint
    const under = box.min.z, sz = box.getSize(new THREE.Vector3());
    const top = under, endT = b.clone().sub(o).dot(fwd);
    let t = 80 + (mv.goal || 115);                     // no edge found: the middle of its 'closed until fallen' boxes (O24)
    for (let d = 0; d <= Math.max(endT, 300); d += 5) { const low3 = [0, 10, 20].map((k) => gz(at(d + k), e.pos[2] + 50)); if (low3.every((z) => z != null && z < top - 20)) { t = Math.max(d, mv.goal || 115); break; } }   // a lasting drop, not a crack
    c.position.add(fwd.clone().multiplyScalar(t));
    // the floor under the copy: sampled over its footprint; points still on the ledge it slid off are left out, the middle value of the rest decides
    const cen = box.getCenter(new THREE.Vector3()).add(fwd.clone().multiplyScalar(t)), side = new THREE.Vector3(-fwd.y, fwd.x, 0), r = Math.max(sz.x, sz.y) / 2 * 0.7;
    const all = [];
    for (const i of [-1, 0, 1]) for (const j of [-1, 0, 1]) { const z = gz(cen.clone().add(fwd.clone().multiplyScalar(i * r)).add(side.clone().multiplyScalar(j * r)), e.pos[2] + 50); if (z != null) all.push(z); }
    const fl = all.filter((z) => z < top - 20).length ? all.filter((z) => z < top - 20) : all;     // no drop at all: it rests on the floor ahead
    fl.sort((p, q) => p - q);                         // the middle value: a stray rock / the ledge rim under one corner does not lift it
    if (fl.length) c.position.z += fl[fl.length >> 1] - under;
  }
  FALL_CACHE.set(e.id, { key: ckey, off: c.position.clone().sub(p0) });
  const pivot = new THREE.Group(); pivot.add(c);
  pivot.userData = { fallen: e.id }; c.visible = true; grp.add(pivot);
}

// a box (GXBox): a see-through copy of the box where its push line ends (it slides along the ground, it does not fall)
function boxGhost(e, mv, grp, drop = false) {     // drop: the tall bag falls off the ledge standing up - the copy stands on the floor below the push end
  const g = C().ents.proxies.get(e.id); if (!g) return;
  const c = g.clone(true); const extra = [];
  c.traverse((o) => { if (o.isSprite || o.isLine || o.isPoints) extra.push(o); else if (o.isMesh) { o.material = ghostMat; o.renderOrder = 32; o.raycast = () => {}; } });
  extra.forEach((o) => o.parent && o.parent.remove(o));
  let z = mv.to[2];
  if (drop) { const gz = C().ents.groundZ(mv.to[0], mv.to[1], mv.to[2] + 30); if (isFinite(gz)) z = gz + (e.pos[2] - C().ents.groundZ(e.pos[0], e.pos[1], e.pos[2] + 30) || 0); }
  c.position.add(U2V(mv.to[0], mv.to[1], z).sub(U2V(e.pos[0], e.pos[1], e.pos[2])));
  c.userData = { pushedTo: e.id }; c.visible = true; grp.add(c);
}

// how many Pikmin it takes to push (user 2026-10-19). The game keeps it on the object TYPE (blueprint PushAffordance.WorkNum, 10): the change applies to
// every bag (or box) of that family in every map of the hack - said right next to the number
const tweakInfo = new Map();
export function typeSettingRow(e, key) { return pushNumRow(e, key); }   // a value kept on the object TYPE (backend classtweaks): squash weight, pulling, push count ...
function pushNumRow(e, key = 'pushNum') {         // also 'pushDist': how far a paper bag goes before it drops (GoalDist, on the type too)
  const box = h('div', { class: 'pushnum' }), K = (c) => key + '|' + c, dist = key === 'pushDist';
  const draw = (inf) => {
    if (!inf) { box.replaceChildren(); return; }
    const same = (t) => t.key === key && tweakInfo.get(K(t.cls)) && tweakInfo.get(K(t.cls)).owner === inf.owner;
    const cur = (S.project.classTweaks || []).find(same);
    const isF = typeof inf.value === 'number' && !Number.isInteger(inf.value) || key === 'pullEnergy';
    const inp = h('input', { type: 'number', min: inf.min, max: inf.max, step: dist ? 5 : isF ? 0.5 : 1, value: cur ? cur.value : inf.value, style: { width: '70px' }, onchange: (ev) => {
      const raw = +ev.target.value || inf.value, n = Math.max(inf.min, Math.min(inf.max, isF ? raw : Math.round(raw)));
      const before = JSON.stringify(S.project.classTweaks || []);
      S.project.classTweaks = (S.project.classTweaks || []).filter((t) => !same(t));
      if (n !== inf.value) S.project.classTweaks.push({ cls: e.cls, key, value: n });
      const after = JSON.stringify(S.project.classTweaks);
      pushUndo({ label: inf.label, undo: () => { S.project.classTweaks = JSON.parse(before); markDirty('json'); draw(inf); later(); }, redo: () => { S.project.classTweaks = JSON.parse(after); markDirty('json'); draw(inf); later(); } });
      markDirty('json'); log(inf.shared.join(', ') + ': ' + inf.label.toLowerCase() + ' ' + n + ' (game: ' + inf.value + ')', 'ok'); draw(inf); later();
    } });
    box.replaceChildren(h('div', { class: 'row' }, h('label', {}, inf.label), inp, h('span', { class: 'muted' }, ' game: ' + inf.value)),
      h('div', { class: 'hint keep' }, 'The game keeps this number on the object type: it changes every ' + inf.shared.join(', ') + ' in your mod.'));
  };
  if (tweakInfo.has(K(e.cls))) draw(tweakInfo.get(K(e.cls)));
  else fetch('/api/class-tweak?key=' + key + '&cls=' + encodeURIComponent(e.cls)).then((r) => r.json()).then((inf) => { inf = inf && !inf.error ? inf : null; tweakInfo.set(K(e.cls), inf); draw(inf); }).catch(() => {});
  return box;
}

// when a sleeping / resting enemy wakes up (user 2026-10-21): the game keeps it on the enemy TYPE (TekiAIParameter.SearchAreaRest, Bulborb 60 cm);
// 'only when attacked' = 0. Changes every enemy of that kind in the hack - said next to it.
export function wakeRow(e) {
  const key = 'wakeRadius', box = h('div', { class: 'wakerow' }), K = (c) => key + '|' + c;
  const draw = (inf) => {
    if (!inf || !inf.sleeps) { box.replaceChildren(); return; }      // only enemies that sleep until woken (Bulborb family)
    const same = (t) => t.key === key && tweakInfo.get(K(t.cls)) && tweakInfo.get(K(t.cls)).owner === inf.owner;
    const cur = (S.project.classTweaks || []).find(same), val = cur ? +cur.value : +inf.value;
    const set = (n) => {
      const before = JSON.stringify(S.project.classTweaks || []);
      S.project.classTweaks = (S.project.classTweaks || []).filter((t) => !same(t));
      if (n !== +inf.value) S.project.classTweaks.push({ cls: e.cls, key, value: n });
      const after = JSON.stringify(S.project.classTweaks);
      pushUndo({ label: 'wakes up', undo: () => { S.project.classTweaks = JSON.parse(before); markDirty('json'); draw(inf); }, redo: () => { S.project.classTweaks = JSON.parse(after); markDirty('json'); draw(inf); } });
      markDirty('json'); log(inf.shared.join(', ') + ': ' + (n ? 'wakes up when Pikmin are within ' + (n / 100).toFixed(1) + ' m' : 'wakes up only when attacked') + ' (game: ' + (inf.value / 100).toFixed(1) + ' m)', 'ok'); draw(inf);
    };
    const mode = h('select', { onchange: (ev) => set(ev.target.value === 'hit' ? 0 : Math.max(+inf.value || 100, 100)) },
      h('option', { value: 'near', selected: val > 0 }, 'when Pikmin come near'), h('option', { value: 'hit', selected: val === 0 }, 'only when it is attacked'));
    const dist = val > 0 ? h('input', { type: 'number', min: 0.1, max: 30, step: 0.1, value: (val / 100).toFixed(1), style: { width: '70px' }, onchange: (ev) => set(Math.round(Math.max(0.1, Math.min(30, +ev.target.value || 0.6)) * 100)) }) : null;
    box.replaceChildren(h('div', { class: 'row' }, h('label', {}, 'Wakes up'), mode), dist ? h('div', { class: 'row' }, h('label', {}, 'How close (m)'), dist, h('span', { class: 'muted' }, ' game: ' + (inf.value / 100).toFixed(1))) : null,
      h('div', { class: 'hint keep' }, 'For a sleeping or resting enemy. The game keeps this on the enemy type: it changes every ' + inf.shared.join(', ') + ' in your mod.'));
  };
  if (tweakInfo.has(K(e.cls))) draw(tweakInfo.get(K(e.cls)));
  else fetch('/api/class-tweak?key=' + key + '&cls=' + encodeURIComponent(e.cls)).then((r) => r.json()).then((inf) => { inf = inf && !inf.error ? inf : null; tweakInfo.set(K(e.cls), inf); draw(inf); }).catch(() => {});
  return box;
}

// the next click on the map is the warp target (the floor under the mouse); stored as typed edits of the trigger's own data (undo works)
// a landing spot (a fan's blown Pikmin, a paper bag's fall): click the ground; stored like the game does, as an offset in the object's own frame
function pickLanding(e, roles, what, zAdd = 15, frameYaw = 0) {         // roles: x, y, z (more triples get the same offset: a box's end + point 1's tangents); frameYaw: the part's own turn (a box's push line)
  const F = (data.fields || {})[e.id] || {}; const fs = roles.map((r) => F[r]); if (fs.some((f) => !f)) { log('this object has no landing spot to change', 'warn'); return; }
  const el = C().vp.renderer.domElement;
  const slide = zAdd === 0;
  log('click the spot where ' + what + (slide ? ' should end up' : ' should land') + ' (Esc = cancel)', 'info'); el.style.cursor = 'crosshair';
  const done = () => { removeEventListener('pointerdown', onDown, true); removeEventListener('keydown', onKey, true); el.style.cursor = ''; };
  const onKey = (ev) => { if (ev.key === 'Escape') { done(); log('landing spot unchanged'); } };
  const onDown = (ev) => {
    if (ev.button !== 0 || ev.target !== el) return;
    const p = window.P4.V1.surfacePick(ev); if (!p) return;
    ev.stopImmediatePropagation(); ev.preventDefault(); done();
    const a = THREE.MathUtils.degToRad((e.yaw || 0) + frameYaw), dx = p[0] - e.pos[0], dy = p[1] - e.pos[1];
    const off = [dx * Math.cos(a) + dy * Math.sin(a), -dx * Math.sin(a) + dy * Math.cos(a), p[2] - e.pos[2] + zAdd];
    const before = JSON.stringify((e.props && e.props.blobEdits) || []);
    const list = ((e.props && e.props.blobEdits) || []).filter((x) => !fs.some((f) => x.sec === f.sec && x.part === f.part && +x.off === f.off));
    fs.forEach((f, k) => list.push({ sec: f.sec, part: f.part, off: f.off, type: f.type, old: f.old, value: +off[k % 3].toFixed(1) }));
    const after = JSON.stringify(list);
    const set = (v) => { (e.props ||= {}).blobEdits = JSON.parse(v); markDirty('json'); later(); emit('entity-edited'); };
    pushUndo({ label: 'landing spot', undo: () => set(before), redo: () => set(after) });
    set(after); log(e.name + ': ' + what + (slide ? ' now ends up ' : ' now land ') + (Math.hypot(off[0], off[1]) / 100).toFixed(1) + ' m away', 'ok');
  };
  addEventListener('pointerdown', onDown, true); addEventListener('keydown', onKey, true);
}
// ---- water / mud: the Ice Pikmin it takes to freeze (WaterTrigger static 'Max Ice Pikmin'; game values 5..30 by size, tide water 999)
export function iceCount(e) {
  const f = ((data.fields || {})[e.id] || {}).ice; if (!f) return null;
  const x = ((e.props && e.props.blobEdits) || []).find((q) => q.sec === f.sec && q.part === f.part && +q.off === f.off);
  return +((x ? x.value : f.value) ?? 0);
}
export function setIceCount(e, n) {
  const f = ((data.fields || {})[e.id] || {}).ice; if (!f) return false;
  n = Math.max(1, Math.min(999, Math.round(+n || 0)));
  const before = JSON.stringify((e.props && e.props.blobEdits) || []);
  const list = ((e.props && e.props.blobEdits) || []).filter((x) => !(x.sec === f.sec && x.part === f.part && +x.off === f.off));
  const game = /^[0-9a-f]{8}$/i.test(f.old || '') ? new DataView(Uint8Array.from(f.old.match(/../g).map((x) => parseInt(x, 16))).buffer).getInt32(0, true) : NaN;   // 'old' = the game bytes (hex)
  if (n !== game) list.push({ sec: f.sec, part: f.part, off: f.off, type: f.type, old: f.old, value: n });
  const after = JSON.stringify(list);
  const set = (v) => { (e.props ||= {}).blobEdits = JSON.parse(v); markDirty('json'); drawLines(); emit('entity-edited'); if (S.selection.includes(e.id)) setSelection([...S.selection]); };
  pushUndo({ label: 'Ice Pikmin to freeze', undo: () => set(before), redo: () => set(after) });
  set(after); log(e.name + ': ' + (n >= 999 ? 'never freezes' : n + ' Ice Pikmin freeze it'), 'ok'); return true;
}
// bonfire altars (GTanebiStation*; user 2026-12-05 "a way to see if a bonfire altar is lit in the editor. Also make a button to make it spawned lit or not"):
// game AI Dynamic i32 at 16 = 1 starts unlit (= the level's bInitOff), 0 starts lit
// raw material a clay bridge / climbing wall / clay mound needs (user 2026-12-05 "show in a big number how much material it need to be build" + clay mounds).
// The game's own sums (1.1.1 code): BuildObjectAIComponent total = sections x pieces per section x PiecePerPanel, where pieces per section is a constant
// of the class - bridge 6 (0x191c7d0), climbing wall 8 (0x191cd40, total + 1 - PiecePerPanel), clay mound = its DefaultColumnPieceNum (0x196d0f0; 25,
// 46 in the 0.8 m side-cut blueprint) and no sections. Still needed = total - PiecePutNum (AI Dynamic i32 @12).
const BUILD_OBJ = /\/G(BridgeFlexible|WallFlexible|SlopeBoth)\w*\./;
const num = (f) => (f ? +f.value || 0 : 0);
export function materialOf(e) {
  const cls = (e && e.cls) || ''; if (!BUILD_OBJ.test(cls)) return null;
  const F = (data.fields || {})[e.id] || {}, ed = (f) => { if (!f) return null; const x = ((e.props && e.props.blobEdits) || []).find((y) => y.sec === f.sec && y.part === f.part && +y.off === f.off); return x ? +x.value : num(f); };
  const ppp = Math.max(1, ed(F.ppp) || 1), put = Math.max(0, ed(F.pput) || 0);
  let total, how;
  if (/BridgeFlexible/.test(cls)) { const n = +(e.props && e.props._bridgeN) || ed(F.secs) || 0; if (!n) return null; total = n * 6 * ppp; how = n + ' sections x 6' + (ppp > 1 ? ' x ' + ppp : ''); }
  else if (/WallFlexible/.test(cls)) { const n = +(e.props && e.props._wallN) || ed(F.secs) || 0; if (!n) return null; total = n * 8 * ppp + 1 - ppp; how = n + ' sections x 8' + (ppp > 1 ? ' x ' + ppp + ' + 1 - ' + ppp : ''); }
  else { const per = /Sidecut80/.test(cls) ? 46 : 25; total = per * ppp; how = per + ' pieces (the mound\'s own number)'; }
  return { total, put: Math.min(put, total), need: Math.max(0, total - put), how };
}
function materialLabel(m) {
  const c = document.createElement('canvas'); c.width = 256; c.height = 128; const g = c.getContext('2d');
  g.fillStyle = 'rgba(70,40,18,0.9)'; g.beginPath(); g.roundRect(4, 4, 248, 120, 22); g.fill(); g.strokeStyle = '#ffb35c'; g.lineWidth = 4; g.stroke();
  for (const [x, y, r] of [[44, 50, 16], [62, 72, 14], [34, 78, 12]]) { g.fillStyle = '#c98a4b'; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); g.fillStyle = '#e8b27a'; g.beginPath(); g.arc(x - r / 3, y - r / 3, r / 3, 0, 7); g.fill(); }  // raw material pellets
  g.fillStyle = '#ffffff'; g.font = 'bold 72px sans-serif'; g.textBaseline = 'middle'; g.textAlign = 'center'; g.fillText(String(m.need), 160, m.put ? 54 : 66);
  if (m.put) { g.font = 'bold 22px sans-serif'; g.fillStyle = '#ffd9a8'; g.fillText(m.put + ' of ' + m.total + ' already in', 160, 104); }
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false, transparent: true }));
  sp.scale.set(150, 75, 1); sp.center.set(0.5, 0); sp.renderOrder = 40; return sp;
}
export function altarLit(e) {
  const f = ((data.fields || {})[e.id] || {}).unlit; if (!f) return null;
  const ed = ((e.props && e.props.blobEdits) || []).find((x) => x.sec === f.sec && x.part === f.part && +x.off === f.off);
  return !+(ed ? ed.value : f.value);
}
export function setAltarLit(e, lit) {
  const f = ((data.fields || {})[e.id] || {}).unlit; if (!f) return false;
  const before = JSON.stringify((e.props && e.props.blobEdits) || []);
  const list = ((e.props && e.props.blobEdits) || []).filter((x) => !(x.sec === f.sec && x.part === f.part && +x.off === f.off));
  const game = /^[0-9a-f]{8}$/i.test(f.old || '') ? new DataView(Uint8Array.from(f.old.match(/../g).map((x) => parseInt(x, 16))).buffer).getInt32(0, true) : NaN;
  const v = lit ? 0 : 1;
  if (v !== game) list.push({ sec: f.sec, part: f.part, off: f.off, type: f.type, old: f.old, value: v });
  const after = JSON.stringify(list);
  const set = (x) => { (e.props ||= {}).blobEdits = JSON.parse(x); markDirty('json'); drawLines(); emit('entity-edited'); if (S.selection.includes(e.id)) setSelection([...S.selection]); };
  pushUndo({ label: lit ? 'altar starts lit' : 'altar starts unlit', undo: () => set(before), redo: () => set(after) });
  set(after); log(e.name + (lit ? ' starts lit' : ' starts unlit (the Pikmin light it)'), 'ok'); return true;
}
function altarLabel(lit) {
  const c = document.createElement('canvas'); c.width = 200; c.height = 64; const g = c.getContext('2d');
  g.fillStyle = lit ? 'rgba(120,40,0,0.85)' : 'rgba(40,40,48,0.85)'; g.beginPath(); g.roundRect(2, 2, 196, 60, 14); g.fill();
  // a small flame (lit: orange, unlit: grey outline)
  g.beginPath(); g.moveTo(34, 54); g.bezierCurveTo(10, 44, 16, 22, 34, 8); g.bezierCurveTo(36, 22, 54, 30, 50, 44); g.bezierCurveTo(48, 52, 40, 55, 34, 54); g.closePath();
  if (lit) { g.fillStyle = '#ff8a1e'; g.fill(); g.fillStyle = '#ffd23f'; g.beginPath(); g.arc(34, 42, 8, 0, 7); g.fill(); } else { g.strokeStyle = '#9aa0a8'; g.lineWidth = 4; g.stroke(); }
  g.fillStyle = lit ? '#ffe2b0' : '#c8ccd2'; g.font = 'bold 30px sans-serif'; g.textBaseline = 'middle'; g.fillText(lit ? 'lit' : 'unlit', 66, 33);
  const t = new THREE.CanvasTexture(c); const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, depthTest: false, transparent: true }));
  sp.scale.set(150, 48, 1); sp.renderOrder = 40; return sp;
}
let icePic = null;
function iceLabel(t, mud) {
  const c = document.createElement('canvas'); c.width = 256; c.height = 72; const g = c.getContext('2d');
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ depthTest: false, transparent: true }));      // a size in the world like the bonfire labels (user 2026-12-05)
  const paint = () => {
    g.clearRect(0, 0, 256, 72); g.font = 'bold 40px sans-serif'; const w = Math.min(256, 76 + g.measureText(t).width + 18);
    g.fillStyle = mud ? 'rgba(70,52,30,0.88)' : 'rgba(18,48,78,0.88)'; g.beginPath(); g.roundRect((256 - w) / 2, 4, w, 64, 32); g.fill();
    g.strokeStyle = '#bfe9ff'; g.lineWidth = 3; g.stroke();
    const x0 = (256 - w) / 2;
    if (icePic && icePic.complete && icePic.naturalWidth) g.drawImage(icePic, x0 + 8, 8, 56, 56); else { g.fillStyle = '#bfe9ff'; g.fillText('Ice', x0 + 10, 50); }
    g.fillStyle = '#ffffff'; g.textBaseline = 'middle'; g.fillText(t, x0 + 72, 38);
    sprite.material.map = new THREE.CanvasTexture(c); sprite.material.needsUpdate = true;
  };
  if (!icePic) { const u = window.P4 && window.P4.V1 && window.P4.V1.pikminPic('Ice'); if (u) { icePic = new Image(); icePic.src = u; } }
  paint(); if (icePic && !icePic.complete) icePic.addEventListener('load', paint, { once: true });
  sprite.scale.set(171, 48, 1); sprite.center.set(0.5, 0); sprite.renderOrder = 33; return sprite;     // 48 cm tall, as tall as a bonfire label
}
// ---- bouncy mushroom / trampolines: two landing spots kept as WORLD points in the object's own data (t1x..t2z; one way = both the same spot)
const BOUNCE_ROLES = ['t1x', 't1y', 't1z', 't2x', 't2y', 't2z'];
function bounceSpots(e) {
  const F = (data.fields || {})[e.id] || {}; if (BOUNCE_ROLES.some((r) => !F[r])) return null;
  const ed = (e.props && e.props.blobEdits) || [];
  const v = BOUNCE_ROLES.map((r) => { const f = F[r], x = ed.find((q) => q.sec === f.sec && q.part === f.part && +q.off === f.off); return +((x ? x.value : f.value) || 0); });
  return [v.slice(0, 3), v.slice(3)];
}
function writeBounce(e, sp, label) {
  const F = (data.fields || {})[e.id] || {}, fs = BOUNCE_ROLES.map((r) => F[r]); if (fs.some((f) => !f)) return false;
  const before = JSON.stringify((e.props && e.props.blobEdits) || []);
  const list = ((e.props && e.props.blobEdits) || []).filter((x) => !fs.some((f) => x.sec === f.sec && x.part === f.part && +x.off === f.off));
  fs.forEach((f, k) => list.push({ sec: f.sec, part: f.part, off: f.off, type: f.type, old: f.old, value: +sp[k < 3 ? 0 : 1][k % 3].toFixed(1) }));
  const after = JSON.stringify(list);
  const set = (v) => { (e.props ||= {}).blobEdits = JSON.parse(v); markDirty('json'); drawLines(); emit('entity-edited'); };
  if (label) pushUndo({ label, undo: () => set(before), redo: () => set(after) });
  set(after); return true;
}
export function setBounceSpot(e, which, p) {          // which: 0 = both (one spot), 1 / 2 = that spot; p = a world point (also the tests)
  const cur = bounceSpots(e); if (!cur) { log('this object has no landing spot to change', 'warn'); return; }
  const q = [Math.round(p[0]), Math.round(p[1]), Math.round(p[2])];
  const sp = which === 0 ? [q, q.slice()] : which === 1 ? [q, cur[1]] : [cur[0], q];
  writeBounce(e, sp, 'bounce landing spot');
  log(e.name + ': ' + (which ? 'landing spot ' + which : 'it bounces you') + ' now ' + (Math.hypot(q[0] - e.pos[0], q[1] - e.pos[1]) / 100).toFixed(1) + ' m away', 'ok');
}
function pickBounce(e, which) {
  const el = C().vp.renderer.domElement;
  log('click the spot where ' + (which ? 'landing spot ' + which + ' should be' : 'it should bounce you') + ' (Esc = cancel)', 'info'); el.style.cursor = 'crosshair';
  const done = () => { removeEventListener('pointerdown', onDown, true); removeEventListener('keydown', onKey, true); el.style.cursor = ''; };
  const onKey = (ev) => { if (ev.key === 'Escape') { done(); log('landing spot unchanged'); } };
  const onDown = (ev) => {
    if (ev.button !== 0 || ev.target !== el) return;
    const p = window.P4.V1.surfacePick(ev); if (!p) return;
    ev.stopImmediatePropagation(); ev.preventDefault(); done();
    setBounceSpot(e, which, p);
  };
  addEventListener('pointerdown', onDown, true); addEventListener('keydown', onKey, true);
}
// a NEW one (placed from the list): its data is a game copy whose world spots belong to another map; once, spots 2.5 m to its sides (one way: one spot)
function newBounceSpots() {
  for (const id of Object.keys(data.bounces || {})) {
    const e = entityById(id); if (!e || (e.props && (e.props._source || e.props._bounceSet))) continue;
    const sp = bounceSpots(e); if (!sp) continue;
    (e.props ||= {})._bounceSet = 1;
    if (sp.every((q) => Math.hypot(q[0] - e.pos[0], q[1] - e.pos[1]) < 1200)) continue;
    const a = THREE.MathUtils.degToRad(e.yaw || 0), at = (ly) => { const x = e.pos[0] - ly * Math.sin(a), y = e.pos[1] + ly * Math.cos(a), z = C().ents.groundZ ? C().ents.groundZ(x, y, e.pos[2] + 200) : null; return [Math.round(x), Math.round(y), Math.round(z != null && isFinite(z) ? z : e.pos[2])]; };
    const one = /TrampolineOneway/.test(e.cls);
    writeBounce(e, one ? [at(-250), at(-250)] : [at(-250), at(250)]);
    log(e.name + ': landing spots set next to it (its game copy pointed to another map) - Pick ... moves them', 'info');
  }
}
function spotLabel(t) {
  const c = document.createElement('canvas'); c.width = 64; c.height = 64; const g = c.getContext('2d');
  g.fillStyle = CONN_COLOR.bounce; g.beginPath(); g.arc(32, 32, 28, 0, Math.PI * 2); g.fill();
  g.fillStyle = '#222'; g.font = 'bold 40px sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(t, 32, 34);
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false, sizeAttenuation: false }));
  sp.scale.set(0.035, 0.035, 1); sp.center.set(0.5, -0.6); sp.renderOrder = 32; return sp;
}
// S93: a landing the game keeps in the level only (a geyser's: every game geyser's spot is placed by hand): stored as props.linkB, an offset in its frame
function pickLinkEnd(e, what = 'the geyser sends the Captain and Pikmin') {
  const el = C().vp.renderer.domElement;
  log('click the spot where ' + what + ' (Esc = cancel)', 'info'); el.style.cursor = 'crosshair';
  const done = () => { removeEventListener('pointerdown', onDown, true); removeEventListener('keydown', onKey, true); el.style.cursor = ''; };
  const onKey = (ev) => { if (ev.key === 'Escape') { done(); log('landing spot unchanged'); } };
  const onDown = (ev) => {
    if (ev.button !== 0 || ev.target !== el) return;
    const p = window.P4.V1.surfacePick(ev); if (!p) return;
    ev.stopImmediatePropagation(); ev.preventDefault(); done();
    setLinkEnd(e, p);
  };
  addEventListener('pointerdown', onDown, true); addEventListener('keydown', onKey, true);
}
export function setLinkEnd(e, p) {                 // p: a world point (also used by the tests)
  const a = THREE.MathUtils.degToRad(e.yaw || 0), dx = p[0] - e.pos[0], dy = p[1] - e.pos[1];
  const off = [dx * Math.cos(a) + dy * Math.sin(a), -dx * Math.sin(a) + dy * Math.cos(a), p[2] - e.pos[2]].map((v) => +v.toFixed(1));
  const before = JSON.stringify((e.props && e.props.linkB) || null), after = JSON.stringify(off);
  const set = (v) => { const x = JSON.parse(v); if (x) (e.props ||= {}).linkB = x; else delete e.props.linkB; markDirty('json'); later(); emit('entity-edited'); drawLines(); };      // the geyser's arc at once
  pushUndo({ label: 'landing spot', undo: () => set(before), redo: () => set(after) });
  set(after); log(e.name + ': sends them ' + (Math.hypot(off[0], off[1]) / 100).toFixed(1) + ' m away, ' + (off[2] >= 0 ? 'up ' : 'down ') + (Math.abs(off[2]) / 100).toFixed(1) + ' m', 'ok');
}
// the arrival cutscene lands the Onion where the game's own Onion stands next to the game's ship (DPP_*_CourseIn binds GPod and GOnyon); our Onion
// somewhere else jumped there right after the cutscene (user 2026-10-28). Moves the Onion and its landing spot (the GOnyonCamp on the same spot) to
// the game's offset from OUR ship, turned with it; one Undo step
// the footprint of a gate's model on the terrain: the grid points under it (+margin cm) and how far the highest one reaches above its base
// (its point minus the lift the game stands it above the floor)
function gateCells(e, margin) {
  const ents = C().ents, g = ents.proxies.get(e.id), T = S.terrain; if (!g || !T) return null;
  g.updateMatrixWorld(true);
  const inv = g.matrixWorld.clone().invert(), box = new THREE.Box3(), v = new THREE.Vector3();
  g.traverse((o) => { if (!o.isMesh || !o.geometry || (o.userData && (o.userData.invisibleWall || o.userData.water))) return; o.geometry.computeBoundingBox(); const b = o.geometry.boundingBox;
    for (const x of [b.min.x, b.max.x]) for (const y of [b.min.y, b.max.y]) for (const z of [b.min.z, b.max.z]) box.expandByPoint(v.set(x, y, z).applyMatrix4(o.matrixWorld).applyMatrix4(inv)); });
  if (box.isEmpty()) return null;
  const base = e.pos[2] - (ents._lift.get(e.cls) || 0), n = T.n, cell = T.cell;
  const R = Math.hypot(box.max.x - box.min.x, box.max.y - box.min.y) / 2 + margin + cell;
  const ci = Math.round((e.pos[1] - T.origin[1]) / cell), cj = Math.round((e.pos[0] - T.origin[0]) / cell), r = Math.ceil(R / cell);
  const cells = [];
  for (let i = Math.max(0, ci - r); i <= Math.min(n - 1, ci + r); i++) for (let j = Math.max(0, cj - r); j <= Math.min(n - 1, cj + r); j++) {
    const x = T.origin[0] + j * cell, y = T.origin[1] + i * cell;
    v.set(x, -y, base).applyMatrix4(inv);
    if (v.x >= box.min.x - margin && v.x <= box.max.x + margin && v.y >= box.min.y - margin && v.y <= box.max.y + margin) cells.push(i * n + j);
  }
  return { cells, base };
}
function groundUnderGate(e) {
  const c = gateCells(e, 0); if (!c || !c.cells.length) return null;
  let over = -1e9; for (const id of c.cells) over = Math.max(over, S.terrain.h[id] - c.base);
  return { over, base: c.base };
}
function flattenUnderGate(e) {
  const c = gateCells(e, 30), T = S.terrain; if (!c || !c.cells.length) { log('its model is not loaded yet: try again in a moment', 'warn'); return; }
  const before = c.cells.map((id) => T.h[id]), n = T.n;
  let i0 = n, i1 = 0, j0 = n, j1 = 0; for (const id of c.cells) { const i = Math.floor(id / n), j = id % n; i0 = Math.min(i0, i); i1 = Math.max(i1, i); j0 = Math.min(j0, j); j1 = Math.max(j1, j); }
  const put = (vals) => { c.cells.forEach((id, k) => { T.h[id] = vals[k]; }); C().tv.updateRect(Math.max(0, i0 - 1), Math.min(n - 1, i1 + 1), Math.max(0, j0 - 1), Math.min(n - 1, j1 + 1)); markDirty('height'); emit('entity-edited'); };
  const after = c.cells.map(() => +c.base.toFixed(1));
  put(after);
  pushUndo({ label: 'flatten the ground under ' + e.name, undo: () => put(before), redo: () => put(after) });
  log(e.name + ': the ground under it is flat at its base (' + c.cells.length + ' grid points); it no longer gets pushed up when it appears', 'ok');
}
async function onionToCutscene(e) {
  const P = S.project, slot = (P.slot && (P.slot.map || P.baseMap)) || P.baseMap;
  if (!slot) { log('choose which game map this replaces first (Build)', 'warn'); return; }
  const base = await fetch('/api/slot-base?slot=' + encodeURIComponent(slot)).then((x) => x.json()).catch(() => null);
  if (!base || !base.pod || !base.onion) { log('this map has no arrival base of the game to copy', 'warn'); return; }
  const pod = P.entities.find((x) => /\/GPod\.GPod_C$/.test(x.cls || '')) || P.entities.find((x) => /\/GPodCamp\d*\.GPodCamp\d*_C$/.test(x.cls || ''));
  if (!pod) { log('place the ship (Pod) first: the Onion is put next to it', 'warn'); return; }
  const r = (d) => THREE.MathUtils.degToRad(d || 0);
  const dx = base.onion.pos[0] - base.pod.pos[0], dy = base.onion.pos[1] - base.pod.pos[1], dz = base.onion.pos[2] - base.pod.pos[2];
  const a = -r(base.pod.yaw), lx = dx * Math.cos(a) - dy * Math.sin(a), ly = dx * Math.sin(a) + dy * Math.cos(a);
  const b = r(pod.yaw), tx = pod.pos[0] + lx * Math.cos(b) - ly * Math.sin(b), ty = pod.pos[1] + lx * Math.sin(b) + ly * Math.cos(b);
  const yaw = +((pod.yaw || 0) + (base.onion.yaw - base.pod.yaw)).toFixed(1);
  const old = e.pos.slice();
  const list = P.entities.filter((x) => x === e || (/\/GOnyon(Camp\d*)?\.GOnyon(Camp\d*)?_C$/.test(x.cls || '') && Math.hypot(x.pos[0] - old[0], x.pos[1] - old[1]) < 30));
  C().ents.setPose(list, (q) => { q.pos = [+tx.toFixed(1), +ty.toFixed(1), +(pod.pos[2] + dz).toFixed(1)]; q.yaw = yaw; }, 'Onion where the arrival cutscene lands it');
  log('Onion' + (list.length > 1 ? ' and its landing spot' : '') + ' moved ' + (Math.hypot(tx - old[0], ty - old[1]) / 100).toFixed(1) + ' m: where the arrival cutscene lands it (the game\'s distance from your ship)', 'ok');
  later();
}
function pickWarpTarget(e, t) {
  const el = C().vp.renderer.domElement;
  log('click the spot on the map where this warp should take the Captain (Esc = cancel)', 'info');
  el.style.cursor = 'crosshair';
  const done = () => { removeEventListener('pointerdown', onDown, true); removeEventListener('keydown', onKey, true); el.style.cursor = ''; };
  const onKey = (ev) => { if (ev.key === 'Escape') { done(); log('warp target unchanged'); } };
  const onDown = (ev) => {
    if (ev.button !== 0 || ev.target !== el) return;
    const p = window.P4.V1.surfacePick(ev); if (!p) return;
    ev.stopImmediatePropagation(); ev.preventDefault(); done();
    const before = JSON.stringify((e.props && e.props.blobEdits) || []);
    const list = ((e.props && e.props.blobEdits) || []).filter((x) => !t.fields.some((f) => x.sec === f.sec && x.part === f.part && +x.off === f.off));
    t.fields.forEach((f, k) => list.push({ sec: f.sec, part: f.part, off: f.off, type: f.type, old: f.old, value: +(+p[k] + (k === 2 ? 5 : 0)).toFixed(1) }));
    const after = JSON.stringify(list);
    const set = (v) => { (e.props ||= {}).blobEdits = JSON.parse(v); markDirty('json'); emit('entity-edited'); };
    pushUndo({ label: 'warp target', undo: () => set(before), redo: () => set(after) });
    set(after); log(e.name + ' now takes the Captain to ' + p.map((v) => Math.round(v)).join(', '), 'ok');
  };
  addEventListener('pointerdown', onDown, true); addEventListener('keydown', onKey, true);
}

export function setShowLines(v) { showLines = v; if (group) group.visible = v; if (boxes) boxes.visible = v; }
function drawLines() {
  const vp = C().vp;
  if (!group) { group = new THREE.Group(); boxes = new THREE.Group(); vp.helpers.add(group, boxes); }
  group.clear(); boxes.clear();
  group.visible = boxes.visible = showLines;
  for (const l of data.links) {
    const a = entityById(l.a), b = entityById(l.b);
    if (!a || !b) continue;
    const pa = U2V(a.pos[0], a.pos[1], a.pos[2] + 45), pb = U2V(b.pos[0], b.pos[1], b.pos[2] + 45);
    const mid = pa.clone().add(pb).multiplyScalar(0.5); mid.z += Math.min(400, pa.distanceTo(pb) * 0.25);      // a small arc, easier to follow than a straight line
    const pts = new THREE.QuadraticBezierCurve3(pa, mid, pb).getPoints(24);
    // the selected object's connections stand out, the others step back (user 2026-10-19: "highlight the path the object uses that I have selected")
    const mine = S.selection.length && (S.selection.includes(l.a) || S.selection.includes(l.b));
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineDashedMaterial({ color: CONN_COLOR[l.kind] || '#ffffff', dashSize: mine ? 45 : 30, gapSize: 15, depthTest: false, transparent: true, opacity: !S.selection.length || mine ? 1 : 0.2 }));
    line.computeLineDistances(); line.renderOrder = 30; line.userData.conn = l;
    group.add(line);
  }
  // geysers: a tall arc to where they send the Captain and Pikmin (user 2026-10-28: 'Make the geyser create a path to the place where it sends you')
  for (const e of S.project.entities) {
    if (!/\/GGeyser/.test(e.cls || '')) continue;
    const lb = (e.props && e.props.linkB) || ((data.geysers || {})[e.id] || {}).off;      // picked by hand, else the game's own landing (user 2026-12-03)
    if (!lb) continue;
    const a = THREE.MathUtils.degToRad(e.yaw || 0), c = Math.cos(a), s = Math.sin(a);
    const end = [e.pos[0] + lb[0] * c - lb[1] * s, e.pos[1] + lb[0] * s + lb[1] * c, e.pos[2] + lb[2]];
    const pa = U2V(e.pos[0], e.pos[1], e.pos[2] + 60), pb = U2V(end[0], end[1], end[2] + 20);
    const mid = pa.clone().add(pb).multiplyScalar(0.5); mid.z = Math.max(pa.z, pb.z) + Math.max(400, pa.distanceTo(pb) * 0.6);      // shot high up, then down
    const mine = S.selection.includes(e.id);
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(new THREE.QuadraticBezierCurve3(pa, mid, pb).getPoints(32)),
      new THREE.LineDashedMaterial({ color: '#4cc9f0', dashSize: mine ? 60 : 40, gapSize: 15, depthTest: false, transparent: true, opacity: !S.selection.length || mine ? 1 : 0.35 }));
    line.computeLineDistances(); line.renderOrder = 30; line.userData.geyser = e.id; group.add(line);
    const ring = new THREE.Mesh(new THREE.RingGeometry(70, 100, 32), new THREE.MeshBasicMaterial({ color: '#4cc9f0', depthTest: false, transparent: true, opacity: mine ? 0.9 : 0.5, side: THREE.DoubleSide }));
    ring.position.copy(U2V(end[0], end[1], end[2] + 8)); ring.renderOrder = 30; group.add(ring);
  }
  // S94: numbered gates: their counting box (dashed, teal) and a line to each creature they count
  for (const [id, gi] of Object.entries(data.gates || {})) {
    const e = entityById(id); if (!e || !gi.box) continue;
    const { centre: c, half: hh, yaw } = gi.box, a = THREE.MathUtils.degToRad(yaw), ca = Math.cos(a), sa = Math.sin(a);
    const P = (x, y, z) => U2V(c[0] + x * ca - y * sa, c[1] + x * sa + y * ca, c[2] + z);
    const z0 = 5, z1 = Math.min(hh[2], 300), pts = [];
    const sq = [[-1, -1], [1, -1], [1, 1], [-1, 1]];
    for (let k = 0; k < 4; k++) { const [x0, y0] = sq[k], [x1, y1] = sq[(k + 1) % 4];
      for (const z of [z0, z1]) pts.push(P(x0 * hh[0], y0 * hh[1], z), P(x1 * hh[0], y1 * hh[1], z));
      pts.push(P(x0 * hh[0], y0 * hh[1], z0), P(x0 * hh[0], y0 * hh[1], z1)); }
    const mine = S.selection.includes(id);
    const box = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineDashedMaterial({ color: '#2ec4b6', dashSize: mine ? 50 : 30, gapSize: 20, depthTest: false, transparent: true, opacity: mine ? 1 : 0.55 }));
    box.computeLineDistances(); box.renderOrder = 30; box.userData.numGate = id; boxes.add(box);
    for (const r of gi.counted || []) {
      const t = entityById(r.id); if (!t || !mine) continue;
      const ln = new THREE.Line(new THREE.BufferGeometry().setFromPoints([U2V(e.pos[0], e.pos[1], e.pos[2] + 120), U2V(t.pos[0], t.pos[1], t.pos[2] + 40)]), new THREE.LineDashedMaterial({ color: '#2ec4b6', dashSize: 25, gapSize: 15, depthTest: false }));
      ln.computeLineDistances(); ln.renderOrder = 30; boxes.add(ln);
    }
  }
  // bases that unlock when enemies are defeated (campguard): when the base is selected, a gold line to each enemy in its list (2026-12-03: no box shown)
  for (const [id, ci] of Object.entries(data.camps || {})) {
    const e = entityById(id); if (!e || !S.selection.includes(id)) continue;
    for (const tid of (ci.picked != null ? ci.picked : (ci.counted || []).map((c) => c.id))) {
      const t = entityById(tid); if (!t) continue;
      const ln = new THREE.Line(new THREE.BufferGeometry().setFromPoints([U2V(e.pos[0], e.pos[1], e.pos[2] + 120), U2V(t.pos[0], t.pos[1], t.pos[2] + 40)]), new THREE.LineDashedMaterial({ color: '#f4c542', dashSize: 30, gapSize: 12, depthTest: false, transparent: true }));
      ln.computeLineDistances(); ln.renderOrder = 30; ln.userData.campGuard = id; boxes.add(ln);
    }
  }
  // paper bags / boxes: push arrow (solid) and the fall to where they land (dashed)
  for (const [id, mv0] of Object.entries(data.moves || {})) {
    const e = entityById(id); if (!e) continue;
    const mv = reanchor(mv0, e);
    // the push arrow is drawn ABOVE the bag / box (user 2026-10-20: "I don't see the bag fix" - it was hidden inside the red zones): a flat orange band + a big head
    const up = mv.zones || mv.box ? 140 : 20;
    const p0 = U2V(e.pos[0], e.pos[1], e.pos[2] + up), p1 = U2V(mv.to[0], mv.to[1], mv.to[2] + up);
    const dir = p1.clone().sub(p0), len = dir.length();
    if (len > 1) {
      const band = new THREE.Mesh(new THREE.BoxGeometry(18, Math.max(1, len - 50), 4), new THREE.MeshBasicMaterial({ color: CONN_COLOR.moves, depthTest: false }));
      band.position.copy(p0.clone().add(dir.clone().multiplyScalar((len - 50) / 2 / len))); band.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize()); band.renderOrder = 33; band.raycast = () => {}; group.add(band);
    }
    const head = new THREE.Mesh(new THREE.ConeGeometry(30, 60, 12), new THREE.MeshBasicMaterial({ color: CONN_COLOR.moves, depthTest: false }));
    head.position.copy(p1.clone().sub(dir.clone().normalize().multiplyScalar(25))); head.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize()); head.renderOrder = 33; head.raycast = () => {}; group.add(head);
    if (mv.lie || mv.zones) fallenGhost(e, mv, group);      // a paper bag (every type): slides straight ahead off the ledge and lies on the floor below
    else if (mv.land) {
      const p2 = U2V(mv.land[0], mv.land[1], mv.land[2] + 20);
      const mid = p1.clone().add(p2).multiplyScalar(0.5); mid.z = Math.max(p1.z, p2.z) + 40;
      const fall = new THREE.Line(new THREE.BufferGeometry().setFromPoints(new THREE.QuadraticBezierCurve3(p1, mid, p2).getPoints(16)), new THREE.LineDashedMaterial({ color: CONN_COLOR.moves, dashSize: 20, gapSize: 12, depthTest: false }));
      fall.computeLineDistances(); fall.renderOrder = 31; group.add(fall);
      const ring = new THREE.Mesh(new THREE.RingGeometry(30, 40, 24), new THREE.MeshBasicMaterial({ color: CONN_COLOR.moves, side: THREE.DoubleSide, depthTest: false }));
      ring.position.copy(p2); ring.renderOrder = 31; group.add(ring);
      if (!mv.upright) fallenGhost(e, mv, group);
    }
    if (mv.box) boxGhost(e, mv, group);
    if (mv.upright && !mv.zones) boxGhost(e, mv, group, true);
    const sel = S.selection.includes(id);
    for (const z of (mv.zones || [])) {        // the bag's own blocking zone (red, see-through): closed for the Pikmin until it has fallen
      const geo = new THREE.BoxGeometry(z.extent[0] * 2, z.extent[1] * 2, z.extent[2] * 2);
      const box = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: '#ef5350', transparent: true, opacity: sel ? 0.08 : 0.04, depthWrite: false }));     // faint: the bag, its arrow and ghost stay visible
      const edge = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: '#ef5350', transparent: true, opacity: sel ? 0.7 : 0.2, depthTest: false }));
      for (const o of [box, edge]) { o.position.copy(U2V(z.center[0], z.center[1], z.center[2])); o.rotation.z = -THREE.MathUtils.degToRad(z.yaw); o.renderOrder = 30; o.raycast = () => {}; group.add(o); }
    }
    if (mv.path) {                             // the path the Pikmin walk once it has fallen (green)
      const pl = new THREE.Line(new THREE.BufferGeometry().setFromPoints(mv.path.map((q) => U2V(q[0], q[1], q[2] + 25))), new THREE.LineBasicMaterial({ color: '#5fd16f', depthTest: false, transparent: true, opacity: sel ? 1 : 0.4 }));
      pl.renderOrder = 31; group.add(pl);
    }
  }
  // clay bridges: a see-through outline of the finished bridge (the game builds N sections, the stretch of the object does nothing)
  for (const [id, br] of Object.entries(data.bridges || {})) {
    const e = entityById(id); if (!e) continue;
    const sel = S.selection.includes(id);
    // along the bridge's own axis, turned like the object (a slope = its roll): start / end from the data, height from the turn
    const g = C().ents.proxies.get(id), ax = U2V(0, 1, 0).sub(U2V(0, 0, 0)).normalize();
    if (g) ax.applyQuaternion(g.quaternion);
    const home = U2V(e.pos[0], e.pos[1], e.pos[2] + 8), y0 = Math.hypot(br.start[0] - e.pos[0], br.start[1] - e.pos[1]) * -1, y1 = Math.hypot(br.end[0] - e.pos[0], br.end[1] - e.pos[1]);
    const p0 = home.clone().add(ax.clone().multiplyScalar(y0)), p1 = home.clone().add(ax.clone().multiplyScalar(y1));
    const len = p0.distanceTo(p1), geo = new THREE.BoxGeometry(150, len, 10);
    const m = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: '#c9874a', transparent: true, opacity: sel ? 0.35 : 0.15, depthWrite: false }));
    const ed = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: '#ffb060', transparent: true, opacity: sel ? 1 : 0.4, depthTest: false }));
    for (const o of [m, ed]) {
      o.position.copy(p0.clone().add(p1).multiplyScalar(0.5)); o.quaternion.copy(alongQuat(p1.clone().sub(p0)));
      o.renderOrder = 30; o.raycast = () => {}; o.userData.bridgeOutline = id; group.add(o);
    }
    const ub = e.props && e.props.underBlock;
    if (ub && !ub.none) {                         // the closed floor under the low part (red)
      const len = ub.y1 - ub.y0 + 40, geo2 = new THREE.BoxGeometry(220, len, 60), dir = ax.clone().setZ(0).normalize();
      const c = home.clone().add(dir.clone().multiplyScalar((ub.y0 + ub.y1) / 2)); c.z = ub.gz + 30;
      for (const o of [new THREE.Mesh(geo2, new THREE.MeshBasicMaterial({ color: '#ef5350', transparent: true, opacity: sel ? 0.3 : 0.12, depthWrite: false })),
        new THREE.LineSegments(new THREE.EdgesGeometry(geo2), new THREE.LineBasicMaterial({ color: '#ef5350', transparent: true, opacity: sel ? 0.9 : 0.4, depthTest: false }))]) {
        o.position.copy(c); o.quaternion.copy(alongQuat(dir)); o.renderOrder = 31; o.raycast = () => {}; o.userData.underBlock = id; group.add(o);
      }
    }
  }
  // fans: a blue arc to where the blown Pikmin land (a big ring when the fan is selected)
  for (const [id, bl] of Object.entries(data.blows || {})) {
    const e = entityById(id); if (!e) continue;
    const sel = S.selection.includes(id);
    let land = bl.land;
    if (bl.off) { const a = THREE.MathUtils.degToRad(e.yaw || 0), c = Math.cos(a), s = Math.sin(a); land = [e.pos[0] + bl.off[0] * c - bl.off[1] * s, e.pos[1] + bl.off[0] * s + bl.off[1] * c, e.pos[2] + bl.off[2]]; }   // moves and turns with the fan
    const p0 = U2V(e.pos[0], e.pos[1], e.pos[2] + 40), p2 = U2V(land[0], land[1], land[2] + 15);
    const mid = p0.clone().add(p2).multiplyScalar(0.5); mid.z = Math.max(p0.z, p2.z) + Math.max(150, p0.distanceTo(p2) * 0.35);
    const arc = new THREE.Line(new THREE.BufferGeometry().setFromPoints(new THREE.QuadraticBezierCurve3(p0, mid, p2).getPoints(24)), new THREE.LineDashedMaterial({ color: CONN_COLOR.blow, dashSize: 30, gapSize: 12, depthTest: false, transparent: true, opacity: !S.selection.length || sel ? 1 : 0.25 }));
    arc.computeLineDistances(); arc.renderOrder = 31; group.add(arc);
    const ring = new THREE.Mesh(new THREE.RingGeometry(sel ? 45 : 30, sel ? 60 : 40, 32), new THREE.MeshBasicMaterial({ color: CONN_COLOR.blow, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: !S.selection.length || sel ? 1 : 0.3 }));
    ring.position.copy(p2); ring.renderOrder = 31; group.add(ring);
  }
  // water / mud: how many Ice Pikmin freeze it, a counter over each box (user 2026-12-05 "Show for every water or mud a counter on how much ice
  // pikmin it needs to freeze. Also let me edit that counter"); 999 (tide water) = never freezes. Edited in Main settings / by clicking the counter
  for (const [id, f] of Object.entries(data.fields || {})) {
    if (!f.ice) continue;
    if (C().ents.hideWater) break;                     // water hidden: its counters too (user 2026-12-05)
    const e = entityById(id); if (!e || !/\/G(WaterBox|SwampBox)/.test(e.cls || '')) continue;
    const n = iceCount(e); if (n == null) continue;
    const lab = iceLabel(n >= 999 ? 'never freezes' : String(n), /SwampBox/.test(e.cls));
    lab.position.copy(U2V(e.pos[0], e.pos[1], e.pos[2] + 60)); lab.userData.iceFor = id; group.add(lab);
  }
  // raw material each clay bridge / climbing wall / clay mound still needs: a big number over it
  for (const id of Object.keys(data.fields || {})) {
    const e = entityById(id); if (!e) continue;
    const m = materialOf(e); if (!m) continue;
    const lab = materialLabel(m); lab.position.copy(U2V(e.pos[0], e.pos[1], e.pos[2] + 160)); lab.userData.materialFor = id; group.add(lab);
  }
  // treasures stuck in a wall: a dashed orange fall to the ring where Oatchi's rush drops them; pinned pairs joined by a short line
  for (const [id, f] of Object.entries(data.fields || {})) {
    if (!f.stuck) continue;
    const e = entityById(id), st = e && stuckOf(e); if (!st || !st.stuck || !st.land) continue;
    const sel = S.selection.includes(id), p1 = U2V(e.pos[0], e.pos[1], e.pos[2]), p2 = U2V(st.land[0], st.land[1], st.land[2] + 5);
    const mid = p1.clone().add(p2).multiplyScalar(0.5); mid.z = Math.max(p1.z, p2.z) + 30;
    const fall = new THREE.Line(new THREE.BufferGeometry().setFromPoints(new THREE.QuadraticBezierCurve3(p1, mid, p2).getPoints(16)), new THREE.LineDashedMaterial({ color: CONN_COLOR.moves, dashSize: 12, gapSize: 8, depthTest: false, transparent: true, opacity: sel ? 1 : 0.6 }));
    fall.computeLineDistances(); fall.renderOrder = 31; fall.userData.stuckFor = id; group.add(fall);
    const ring = new THREE.Mesh(new THREE.RingGeometry(sel ? 22 : 16, sel ? 30 : 22, 24), new THREE.MeshBasicMaterial({ color: CONN_COLOR.moves, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: sel ? 1 : 0.6 }));
    ring.position.copy(p2); ring.renderOrder = 31; ring.userData.stuckFor = id; group.add(ring);
    if (st.send) for (const x of pinsOf(e)) { const ln = new THREE.Line(new THREE.BufferGeometry().setFromPoints([p1, U2V(x.pos[0], x.pos[1], x.pos[2])]), new THREE.LineBasicMaterial({ color: '#f4c542', depthTest: false })); ln.renderOrder = 31; group.add(ln); }
  }
  // ways back up (portal type 3): a green label, so they are not taken for a second hole down
  syncUpPortalNames();
  for (const id of Object.keys(data.fields || {})) {
    const e = entityById(id), u = e && upPortalOf(e); if (!u) continue;
    const lab = upLabel(u); lab.position.copy(U2V(e.pos[0], e.pos[1], e.pos[2] + 260)); lab.userData.upFor = id; group.add(lab);
  }
  // Waterwraiths: when they drop in, over each one
  for (const id of Object.keys(data.fields || {})) {
    const e = entityById(id), w = e && wraithOf(e); if (!w) continue;
    const lab = wraithLabel(w); lab.position.copy(U2V(e.pos[0], e.pos[1], e.pos[2] + 330)); lab.userData.wraithFor = id; group.add(lab);
  }
  // bonfire altars: lit / unlit over each one (switched in its Connections panel)
  for (const [id, f] of Object.entries(data.fields || {})) {
    if (!f.unlit) continue;
    const e = entityById(id); if (!e) continue;
    const lit = altarLit(e); if (lit == null) continue;
    const lab = altarLabel(lit); lab.position.copy(U2V(e.pos[0], e.pos[1], e.pos[2] + 230)); lab.userData.altarFor = id; group.add(lab);
  }
  // sprinklers: the ground their water covers (user 2026-12-05 "the sprinkler should show the area they cover with water"): a blue circle of the
  // sprinkler's own 'Water range' (game 225 - 365 cm; its wet-ground stain is 325 cm each way) on the floor below it
  for (const [id, f] of Object.entries(data.fields || {})) {
    if (!f.wrange) continue;
    const e = entityById(id); if (!e || !/\/GSprinkler\./.test(e.cls || '')) continue;
    const R = +f.wrange.value; if (!(R > 0)) continue;
    const g = C().ents.groundZ(e.pos[0], e.pos[1], e.pos[2] + 50), z = (g != null && isFinite(g) ? g : e.pos[2]) + 4, sel = S.selection.includes(id);
    const disc = new THREE.Mesh(new THREE.CircleGeometry(R, 48), new THREE.MeshBasicMaterial({ color: 0x3fa9ff, transparent: true, opacity: sel ? 0.3 : 0.16, side: THREE.DoubleSide, depthWrite: false }));
    const edge = new THREE.Mesh(new THREE.RingGeometry(R - (sel ? 8 : 5), R, 64), new THREE.MeshBasicMaterial({ color: 0x3fa9ff, transparent: true, opacity: sel ? 0.95 : 0.6, side: THREE.DoubleSide, depthWrite: false }));
    for (const m of [disc, edge]) { m.position.copy(U2V(e.pos[0], e.pos[1], z)); m.renderOrder = 30; m.userData.sprinklerFor = id; group.add(m); }
  }
  // bouncy mushroom / trampolines: pink arcs to their landing spots (world points; user 2026-12-05 "make them visible just like the fan ones")
  for (const id of Object.keys(data.bounces || {})) {
    const e = entityById(id); if (!e) continue;
    const sp = bounceSpots(e); if (!sp) continue;
    const sel = S.selection.includes(id), one = /TrampolineOneway/.test(e.cls) || Math.hypot(sp[0][0] - sp[1][0], sp[0][1] - sp[1][1], sp[0][2] - sp[1][2]) < 5;   // one way: one spot only (user 2026-12-05)
    (one ? [sp[0]] : sp).forEach((land, k) => {
      const p0 = U2V(e.pos[0], e.pos[1], e.pos[2] + 40), p2 = U2V(land[0], land[1], land[2] + 15);
      const mid = p0.clone().add(p2).multiplyScalar(0.5); mid.z = Math.max(p0.z, p2.z) + Math.max(150, p0.distanceTo(p2) * 0.35);
      const arc = new THREE.Line(new THREE.BufferGeometry().setFromPoints(new THREE.QuadraticBezierCurve3(p0, mid, p2).getPoints(24)), new THREE.LineDashedMaterial({ color: CONN_COLOR.bounce, dashSize: 30, gapSize: 12, depthTest: false, transparent: true, opacity: !S.selection.length || sel ? 1 : 0.25 }));
      arc.computeLineDistances(); arc.renderOrder = 31; group.add(arc);
      const ring = new THREE.Mesh(new THREE.RingGeometry(sel ? 45 : 30, sel ? 60 : 40, 32), new THREE.MeshBasicMaterial({ color: CONN_COLOR.bounce, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: !S.selection.length || sel ? 1 : 0.3 }));
      ring.position.copy(p2); ring.renderOrder = 31; group.add(ring);
      if (sel && !one) { const lab = spotLabel(String(k + 1)); lab.position.copy(p2); group.add(lab); }
    });
  }
  // warp triggers: a purple arrow to where they take the Captain (part of the trigger: hidden with the top bar's Hide triggers, user 2026-12-03)
  const hideTrig = !!C().ents.hideTriggers;
  for (const [id, tg] of Object.entries(hideTrig ? {} : data.warps || {})) {
    const e = entityById(id); if (!e) continue;
    for (const t of tg) {
      const p0 = U2V(e.pos[0], e.pos[1], e.pos[2] + 30), p1 = U2V(t.pos[0], t.pos[1], t.pos[2] + 30);
      const mid = p0.clone().add(p1).multiplyScalar(0.5); mid.z += Math.max(60, p0.distanceTo(p1) * 0.3);
      const mine = !S.selection.length || S.selection.includes(id);
      const arc = new THREE.Line(new THREE.BufferGeometry().setFromPoints(new THREE.QuadraticBezierCurve3(p0, mid, p1).getPoints(20)), new THREE.LineDashedMaterial({ color: '#b07cff', dashSize: 25, gapSize: 12, depthTest: false, transparent: true, opacity: mine ? 1 : 0.2 }));
      arc.computeLineDistances(); arc.renderOrder = 31; arc.userData.warpOf = id; group.add(arc);
      const ring = new THREE.Mesh(new THREE.RingGeometry(28, 38, 24), new THREE.MeshBasicMaterial({ color: '#b07cff', side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: mine ? 1 : 0.3 }));
      ring.position.copy(U2V(t.pos[0], t.pos[1], t.pos[2] + 3)); ring.renderOrder = 31; ring.userData.warpOf = id; group.add(ring);
    }
  }
  // path openers: their box, so it is clear what has to stand inside (a trigger's box: hidden with Hide triggers)
  for (const [id, f] of Object.entries(data.fields || {})) {
    const e = entityById(id);
    if (!e || hideTrig || !/NavMeshTriggerClear/.test(e.cls) || !f.bx) continue;
    const sc = e.scale || [1, 1, 1];
    const g = new THREE.BoxGeometry(2 * Math.abs(f.bx.value) * sc[0], 2 * Math.abs(f.by.value) * sc[1], 2 * Math.abs(f.bz.value) * sc[2]);
    const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: CONN_COLOR.opens, transparent: true, opacity: 0.12, depthWrite: false }));
    m.add(new THREE.LineSegments(new THREE.EdgesGeometry(g), new THREE.LineBasicMaterial({ color: CONN_COLOR.opens })));
    m.position.copy(U2V(e.pos[0], e.pos[1], e.pos[2])); m.rotation.z = -THREE.MathUtils.degToRad(e.yaw || 0);
    boxes.add(m);
  }
}

// paths that jump ACROSS a path blocker's box (gate, bag, rock: closed until cleared) let the Pikmin skip it; ends inside the box are fine (they open with it)
export function pathsSkippingBlockers() {
  const P = S.project; if (!P) return [];
  const boxes = [];
  for (const [id, f] of Object.entries(data.fields || {})) {
    const e = entityById(id);
    if (!e || !/NavMeshTriggerClear/.test(e.cls) || !f.bx) continue;
    const sc = e.scale || [1, 1, 1], a = THREE.MathUtils.degToRad(e.yaw || 0);
    boxes.push({ e, hx: Math.abs(f.bx.value) * sc[0], hy: Math.abs(f.by.value) * sc[1], hz: Math.abs(f.bz.value) * sc[2], c: Math.cos(a), s: Math.sin(a) });
  }
  const local = (b, p) => { const dx = p[0] - b.e.pos[0], dy = p[1] - b.e.pos[1]; return [dx * b.c + dy * b.s, -dx * b.s + dy * b.c, p[2] - b.e.pos[2]]; };
  const inside = (b, q) => Math.abs(q[0]) <= b.hx && Math.abs(q[1]) <= b.hy && Math.abs(q[2]) <= b.hz + 100;
  const crosses = (b, A, B) => {                      // the segment passes through the box, but neither end is in it
    const a = local(b, A), c = local(b, B); if (inside(b, a) || inside(b, c)) return false;
    for (let i = 1; i < 20; i++) { const t = i / 20; if (inside(b, [a[0] + (c[0] - a[0]) * t, a[1] + (c[1] - a[1]) * t, a[2] + (c[2] - a[2]) * t])) return true; }
    return false;
  };
  const segs = [...(P.navlinks || []).map((l) => ({ a: l.a, b: l.b, mine: true, l })), ...(P.gameLinkEdits || []).filter((g) => !g.off).map((g) => ({ a: g.a, b: g.b, game: true, l: g }))];
  const out = [];
  for (const sg of segs) for (const b of boxes) if (crosses(b, sg.a, sg.b)) out.push({ ...sg, blocker: b.e });
  return out;
}

// ---- changing a link field the way the parameter editor does (props.blobEdits)
function setField(e, f, value, label) {
  const before = JSON.stringify(e.props.blobEdits || []);
  const list = (e.props.blobEdits || []).filter((x) => !(x.sec === f.sec && x.part === f.part && +x.off === f.off));
  list.push({ sec: f.sec, part: f.part, off: f.off, type: f.type, old: f.old, value });
  e.props.blobEdits = list;
  const after = JSON.stringify(list);
  const bn = /BridgeFlexible/.test(e.cls || '') && /^Sections to build/.test(f.label || ''), nb = e.props._bridgeN;     // S89: a bridge's length = its _bridgeN too
  const len = (v) => { if (!bn) return; if (v) e.props._bridgeN = v; else delete e.props._bridgeN; };                   // (the editor's own, ahead of the saved value)
  len(value);
  // the panel draws from the last connections answer (refreshed only by 'Update Pikmin floor'): keep its value in step with the edit, else a
  // changed 'Leads to' jumped back to the old cave and 'You come out at' listed the old cave's points (user 2026-12-02)
  const v0 = f.value, show = (v) => { f.value = v; f.edited = v; fillPanels(); };
  pushUndo({ label, undo: () => { e.props.blobEdits = JSON.parse(before); len(nb); show(v0); markDirty('json'); later(); }, redo: () => { e.props.blobEdits = JSON.parse(after); len(value); show(value); markDirty('json'); later(); } });
  show(value);
  markDirty('json');
}
function nameOf(level) { const m = (S.maps || []).find((x) => x.id.split('/').pop() === level); return m ? window.P4.V1.mapName(m.id) : level; }
const handedOut = new Set();                         // S93: ids given in this session before the next refresh shows them (several objects placed at once got the same id)
function freshId(role, prefix) {
  const used = new Set(Object.values(data.fields || {}).map((f) => f[role] && String(f[role].value)));
  for (let i = 0; i < 1000; i++) { const id = prefix + String(i).padStart(2, '0'); if (!used.has(id) && !handedOut.has(role + ':' + id)) { handedOut.add(role + ':' + id); return id; } }
  return prefix + Date.now();
}
const empty = (v) => v == null || v === '' || v === 'None' || v === 'null';

// pick mode: the next object clicked is the target; the selection goes back to the object being edited
on('selection', (sel) => {
  if (!pick || !sel || sel.length !== 1 || sel[0] === pick.from) return;
  const p = pick; pick = null; document.body.classList.remove('picking');
  const t = entityById(sel[0]);
  setTimeout(() => { setSelection([p.from]); if (t) p.run(t); }, 0);
});
function startPick(from, hint, run) {
  pick = { from, run }; document.body.classList.add('picking');
  log(hint + ' (Esc: cancel)');
  const st = document.getElementById('st-tool'); if (st) st.textContent = hint;
}
addEventListener('keydown', (e) => { if (e.key === 'Escape' && pick) { pick = null; document.body.classList.remove('picking'); log('connecting cancelled'); } });

function connectSame(e, role, prefix, what, check) {
  startPick(e.id, 'Click the ' + what + ' to connect', async (t) => {
    let fe = (data.fields[e.id] || {})[role], ft = (data.fields[t.id] || {})[role];
    if (!fe || !ft) {                // placed / copied since the last floor update (user 2026-10-28: a new sprinkler 'has no valve id'): read the objects again
      await refreshConnections();
      fe = (data.fields[e.id] || {})[role]; ft = (data.fields[t.id] || {})[role];
    }
    if (!fe) { log(e.name + ' cannot be connected this way (it has no ' + role + ' id)', 'warn'); return; }
    if (!ft) { log(t.kind === 'prop' || t.kind === 'mesh' ? t.name + ' is only a model (scenery), not the game object: connect the game\'s ' + what + ' instead (Objects library)' : t.name + ' cannot be connected this way (it has no ' + role + ' id)', 'warn'); return; }
    if (check && !check(t)) return;
    // keep the id that already connects something, change the object that is alone; tunnels are pairs: a fresh id when either end is taken
    const users = (v) => (empty(v) ? 0 : Object.values(data.fields).filter((f) => f[role] && f[role].value === v).length);
    const ue = users(fe.value), ut = users(ft.value);
    if (role === 'warp') {
      if (fe.value === ft.value && !empty(fe.value) && ue === 2) { log('these two tunnel ends are already connected'); return; }
      const id = freshId(role, prefix); setField(e, fe, id, 'connect'); setField(t, ft, id, 'connect');
    } else if (!empty(ft.value) && ft.value === fe.value) { log('already connected'); return; }
    else if (ut > 1 || (ut === 1 && ue <= 1 && empty(fe.value))) setField(e, fe, ft.value, 'connect');      // join the target's group
    else if (ue > 1 || !empty(fe.value)) setField(t, ft, fe.value, 'connect');                               // the target joins ours
    else { const id = freshId(role, prefix); setField(e, fe, id, 'connect'); setField(t, ft, id, 'connect'); }
    log('connected: ' + e.name + ' ' + t.name, 'ok'); emit('entity-edited');
  });
}

// path openers (user 2026-11-16 "I cant connect the path opener to things myself"): the game's three kinds are three object types -
// GNavMeshTrigger (the leader walks in), GNavMeshTriggerClear (what stands inside its box is gone), GNavMeshTriggerLinkForSplash (an object whose
// 'Nav-mesh trigger id' is this opener's 'Path blocker id' finishes its work)
function connectOpener(e) {
  startPick(e.id, 'Click the object that opens this path when it finishes (bag, gate, bridge, nugget pile …)', async (t) => {
    let fe = (data.fields[e.id] || {}).blocker, ft = (data.fields[t.id] || {}).navlink;
    if (!fe || !ft) { await refreshConnections(); fe = (data.fields[e.id] || {}).blocker; ft = (data.fields[t.id] || {}).navlink; }
    if (!fe) { log(e.name + ' has no path blocker id', 'warn'); return; }
    if (!ft) { log(t.name + ' can not open a path (it has no Nav-mesh trigger id in its settings)', 'warn'); return; }
    let id = fe.value;
    if (empty(id)) { id = freshId('blocker', 'NavMeshTrigger'); setField(e, fe, id, 'connect'); }
    if (ft.value === id) { log('already connected'); return; }
    setField(t, ft, id, 'connect');
    log('connected: the path opens when ' + t.name + ' finishes its work', 'ok'); emit('entity-edited'); later();
  });
}

// a "what is inside is gone" path opener: the game opens it when every object inside its box is gone, so the list is the box. Adding or removing
// an object fits the box (turned with the opener) around the ones left, with a margin (2026-12-05)
const NOT_INSIDE = /NavMeshTrigger|AirWall|InvisibleWall|NarrowSpaceBox|QuestAreaBox|DemoAreaBox|LookTrigger|FormationAlignBox|NavModifier|Sound|WaterBoxNav/;   // = backend connections.NOT_INSIDE
// the list you made (props.openerWaits, kept so a removed object really goes, even when the box once grew over a neighbour), else what is in its box now
function openerWaitsFor(e) {
  const own = e.props && e.props.openerWaits;
  if (Array.isArray(own)) return own.filter((id) => entityById(id));
  return (data.links || []).filter((l) => l.kind === 'opens' && l.b === e.id).map((l) => l.a);
}
function insideBox(b, o, ext) {        // = backend connections._inside
  const sc = b.scale || [1, 1, 1], a = (b.yaw || 0) * Math.PI / 180;
  const dx = o.pos[0] - b.pos[0], dy = o.pos[1] - b.pos[1], dz = o.pos[2] - b.pos[2];
  const lx = dx * Math.cos(a) + dy * Math.sin(a), ly = -dx * Math.sin(a) + dy * Math.cos(a);
  return Math.abs(lx) <= ext[0] * Math.abs(sc[0]) + 40 && Math.abs(ly) <= ext[1] * Math.abs(sc[1]) + 40 && Math.abs(dz) <= ext[2] * Math.abs(sc[2]) + 100;
}
async function fitOpener(e, ids, label) {
  if (!(data.fields || {})[e.id]) await refreshConnections();
  const f = (data.fields || {})[e.id] || {};
  if (!f.bx || !f.by || !f.bz) { log(e.name + ': its box size could not be read', 'warn'); return; }
  const objs = ids.map(entityById).filter((o) => o && o.pos);
  if (!objs.length) return;
  const sc = e.scale || [1, 1, 1], a = (e.yaw || 0) * Math.PI / 180, c = Math.cos(a), sn = Math.sin(a);
  const L = objs.map((o) => { const dx = o.pos[0] - e.pos[0], dy = o.pos[1] - e.pos[1]; return [dx * c + dy * sn, -dx * sn + dy * c, o.pos[2]]; });
  const lo = [0, 1, 2].map((k) => Math.min(...L.map((p) => p[k]))), hi = [0, 1, 2].map((k) => Math.max(...L.map((p) => p[k])));
  const cx = (lo[0] + hi[0]) / 2, cy = (lo[1] + hi[1]) / 2, cz = (lo[2] + hi[2]) / 2;
  const half = [(hi[0] - lo[0]) / 2 + 80, (hi[1] - lo[1]) / 2 + 80, (hi[2] - lo[2]) / 2 + 100];
  const pos = [e.pos[0] + cx * c - cy * sn, e.pos[1] + cx * sn + cy * c, cz].map((v) => Math.round(v * 10) / 10);
  const ext = half.map((v, k) => Math.round(v / Math.abs(sc[k] || 1) * 10) / 10);
  const before = { pos: e.pos.slice(), be: JSON.stringify((e.props && e.props.blobEdits) || []), vals: ['bx', 'by', 'bz'].map((k) => f[k].value), waits: e.props && e.props.openerWaits ? e.props.openerWaits.slice() : null };
  const list = ((e.props && e.props.blobEdits) || []).filter((x) => !['bx', 'by', 'bz'].some((k) => x.sec === f[k].sec && x.part === f[k].part && +x.off === f[k].off));
  ['bx', 'by', 'bz'].forEach((k, i) => list.push({ sec: f[k].sec, part: f[k].part, off: f[k].off, type: f[k].type, old: f[k].old, value: ext[i] }));
  const after = { pos, be: JSON.stringify(list), vals: ext, waits: ids.slice() };
  const put = (st) => { e.pos = st.pos.slice(); (e.props ||= {}).blobEdits = JSON.parse(st.be); if (st.waits) e.props.openerWaits = st.waits.slice(); else delete e.props.openerWaits; ['bx', 'by', 'bz'].forEach((k, i) => { f[k].value = st.vals[i]; f[k].edited = st.vals[i]; });
    C().ents.applyTransform(e, C().ents.proxies.get(e.id)); markDirty('json'); later(); emit('entity-edited'); };
  pushUndo({ label, undo: () => put(before), redo: () => put(after) });
  put(after);
  const extra = (S.project.entities || []).filter((o) => o.id !== e.id && o.kind === 'game' && o.pos && o.cls && !NOT_INSIDE.test(o.cls) && !ids.includes(o.id) && insideBox(e, o, ext));
  if (extra.length) log(e.name + ': ' + extra.map((o) => o.name).slice(0, 4).join(', ') + (extra.length > 4 ? ' and ' + (extra.length - 4) + ' more' : '') + ' also stand' + (extra.length === 1 ? 's' : '') + ' inside its box, so the path waits for ' + (extra.length === 1 ? 'it' : 'them') + ' too: move ' + (extra.length === 1 ? 'it' : 'them') + ' away from the others', 'warn');
}
export function openerAdd(e, id) {          // the same as Add… with a click (tests)
  const ids = openerWaitsFor(e); if (ids.includes(id)) return Promise.resolve();
  return fitOpener(e, [...ids, id], 'path opener waits for ' + ((entityById(id) || {}).name || id));
}
function putOver(e) {
  startPick(e.id, 'Click what this path opener waits for (gate, bag, rock, enemy …): the path opens when all of them are gone', (t) => {
    if (NOT_INSIDE.test(t.cls || '') || t.id === e.id) { log(t.name + ' can not be waited for (it never goes away)', 'warn'); return; }
    const ids = openerWaitsFor(e);
    if (ids.includes(t.id)) { log('it already waits for ' + t.name, 'info'); return; }
    fitOpener(e, [...ids, t.id], 'path opener waits for ' + t.name).then(() => log('the path now opens when ' + [...ids, t.id].map((id) => (entityById(id) || {}).name).filter(Boolean).join(', ') + ' ' + (ids.length ? 'are' : 'is') + ' gone', 'ok'));
  });
}
export function openerRemove(e, id) {
  const ids = openerWaitsFor(e).filter((x) => x !== id);
  if (!ids.length) { log('a path opener waits for at least one thing: add another first, or delete the path opener', 'warn'); return; }
  fitOpener(e, ids, 'path opener no longer waits for ' + ((entityById(id) || {}).name || 'it')).then(() => {
    const o = entityById(id), f = (data.fields || {})[e.id] || {};
    if (o && f.bx && insideBox(e, o, [Math.abs(f.bx.value), Math.abs(f.by.value), Math.abs(f.bz.value)]).valueOf()) log(o.name + ' stands between the others, so it is still inside the box: move it out', 'warn');
    else log('the path no longer waits for ' + ((o || {}).name || 'it'), 'ok');
  });
}
// a problem found by the logic check: go to the object and start the fix (Test dialog / Check tab "Fix it" buttons)
export async function fixProblem(m) {
  if (m.fix === 'quest' && m.quest) { window.P4.questsWindow(m.quest); return; }
  if (m.fix === 'drop-dataedit' && m.dataEdit) {                 // a game data change the build can never make (2026-10-30): it goes, one Undo step
    const P = S.project, k = m.dataEdit, before = JSON.stringify(P.dataEdits || []);
    const after = JSON.stringify((P.dataEdits || []).filter((d) => !(d.asset === k.asset && d.row === k.row && d.prop === k.prop)));
    const put = (v) => { P.dataEdits = JSON.parse(v); markDirty('json'); };
    pushUndo({ label: 'remove a data change', undo: () => put(before), redo: () => put(after) }); put(after);
    log('removed the data change ' + String(k.asset || '').split('/').pop() + ' ' + k.row + ' ' + k.prop, 'ok');
    return;
  }
  const e = m.entity && entityById(m.entity); if (!e) return;
  setSelection([e.id]);
  const g = C().ents.proxies.get(e.id); if (g) C().vp.focusOn(new THREE.Box3().setFromObject(g).expandByScalar(500));
  if (!(data.fields || {})[e.id]) await refreshConnections();
  if (['add-tunnel-end', 'add-gate', 'add-button', 'add-valve', 'add-sprinkler'].includes(m.fix)) { const n = await addPartner(e, m.fix); if (n) setSelection([n.id]); return; }
  if (m.fix === 'connect-switch') connectSame(e, 'switch', 'switch', 'gate / walkway / fan / button');
  else if (m.fix === 'connect-warp') connectSame(e, 'warp', 'warp', 'other tunnel end');
  else if (m.fix === 'connect-valve') connectSame(e, 'valve', 'valve', 'valve / sprinkler');
  else if (m.fix === 'put-over') putOver(e);
  else if (m.fix === 'pick-link-end') pickLinkEnd(e);
  else if (m.fix === 'clear-switch') clearSwitch(e);
}
// S185 all of them at once (sandspire-bay had 119 water boxes like that): one Undo step
export async function clearSwitches(ids) {
  if (!data.fields) await refreshConnections();
  const list = ids.map(entityById).filter(Boolean).map((e) => ({ e, before: JSON.stringify(e.props.blobEdits || []), fresh: !!e.props._freshId, f: (data.fields[e.id] || {}).switch })).filter((x) => x.f);
  for (const x of list) x.after = JSON.stringify((x.e.props.blobEdits || []).filter((b) => !(b.sec === x.f.sec && b.part === x.f.part && +b.off === x.f.off)));
  const put = (which) => { for (const x of list) { x.e.props.blobEdits = JSON.parse(x[which]); if (which === 'before' && x.fresh) x.e.props._freshId = true; else delete x.e.props._freshId; } markDirty('json'); later(); };
  pushUndo({ label: 'no switch id (' + list.length + ')', undo: () => put('before'), redo: () => put('after') });
  put('after'); log(list.length + ' object(s) work on their own again (no switch id, as in the game)', 'ok');
  return list.length;
}
// S185 back to no switch id (the game's original had none; the editor gave one by mistake before S185): the switch edit goes, one Undo step
function clearSwitch(e) {
  const before = JSON.stringify(e.props.blobEdits || []), fresh = !!e.props._freshId;
  const f = (data.fields[e.id] || {}).switch; if (!f) return;
  const list = (e.props.blobEdits || []).filter((x) => !(x.sec === f.sec && x.part === f.part && +x.off === f.off)), after = JSON.stringify(list);
  const put = (l, fr) => { e.props.blobEdits = JSON.parse(l); if (fr) e.props._freshId = true; else delete e.props._freshId; markDirty('json'); later(); };
  pushUndo({ label: 'no switch id', undo: () => put(before, fresh), redo: () => put(after, false) });
  put(after, false); log((e.name || 'it') + ': no switch id any more (as in the game) - it works on its own', 'ok');
}
export const FIX_LABEL = { 'drop-dataedit': 'Remove this change', 'clear-switch': 'Make it work on its own', 'connect-switch': 'Connect it…', 'connect-warp': 'Connect the other end…', 'put-over': 'Add what it waits for…', quest: 'Open the quest', select: 'Show me',
  'add-tunnel-end': 'Add the other end', 'add-gate': 'Add a gate for it', 'add-button': 'Add a button for it', 'add-valve': 'Add a valve for it', 'add-sprinkler': 'Add a sprinkler for it', 'connect-valve': 'Connect it…', 'pick-link-end': 'Pick the spot…' };

// ---- partners: add the missing partner next to it, already connected
const PARTNER_SHORT = { 'add-gate': 'GTriggerDoorSwitchOff', 'add-button': 'GSwitchOff', 'add-valve': 'GValveOnce', 'add-sprinkler': 'GSprinkler' };
// S93: the button each button gate has in the game (6 SwitchOff gates: a SwitchOff; the red / blue ones: one SwitchOnOff for both); sprinklers: a ValveOnce (5 of 6)
// fans / walkways (S93, game pairs): a red fan -> red on/off switch, purple fans -> green, other fans and the walkway -> on/off switch
const buttonFor = (e) => { const c = e.cls || '';
  return /\/GCirculatorRed\./.test(c) ? 'GSwitchOnOffRed' : /\/GCirculator(Lean)?Purple\./.test(c) ? 'GSwitchOnOffGreen'
    : /\/G(TriggerDoorSwitch(Red|Blue)|Circulator|Conveyor)/.test(c) ? 'GSwitchOnOff' : 'GSwitchOff'; };
// a button's gate (game pairs): a one-time button opens a TriggerDoorSwitchOff; an on/off switch the red / blue doors (a numbered gate ignores buttons: it counts)
const gateFor = (e) => /\/GSwitchOnOff/.test(e.cls || '') ? 'GTriggerDoorSwitchRed' : 'GTriggerDoorSwitchOff';
export const PARTNER_LABEL = { 'add-tunnel-end': 'Add the other end', 'connect-warp': 'Connect to an end you have…', 'add-gate': 'Add a gate for it', 'add-button': 'Add a button for it',
  'connect-switch': 'Connect to one you have…', 'put-over': 'Add what it waits for…', 'add-valve': 'Add a valve for it', 'add-sprinkler': 'Add a sprinkler for it', 'connect-valve': 'Connect to one you have…', 'pick-link-end': 'Pick the spot…' };
const TUNNEL = /\/G(Tunnel|WarpCarry|HappyDoor)/;
// ---- pup tunnels (GHappyDoor, user 2026-12-05: "When the player places a pup tunnel only place one and let it face the right way so the lid faces
// the player. When you connect puptunnels together automatically make an oatchi paths between them"). The game's own pairs (Cave008, Cave009) have
// two 'Oatchi path (no jump)' links (NavArea_HappyNoJump), one each way, from 55 cm in front of one lid (the tunnel's +Y side) to the other's
const PUP = /\/GHappyDoor\./;
const PUP_FRONT = 55;
function faceCamera(e) {
  const cam = V2U(C().vp.camera.position), dx = cam[0] - e.pos[0], dy = cam[1] - e.pos[1];
  if (Math.hypot(dx, dy) < 1) return;
  e.yaw = Math.round(THREE.MathUtils.radToDeg(Math.atan2(-dx, dy)) * 10) / 10;           // its front (+Y, the lid) toward the camera
  const g = C().ents.proxies.get(e.id); if (g) C().ents.applyTransform(e, g);
  markDirty('json');
}
function pupFront(e) {
  const a = THREE.MathUtils.degToRad(e.yaw || 0), x = e.pos[0] - Math.sin(a) * PUP_FRONT, y = e.pos[1] + Math.cos(a) * PUP_FRONT;
  const z = C().ents.groundZ ? C().ents.groundZ(x, y, e.pos[2] + 60) : null;
  return [Math.round(x), Math.round(y), Math.round(isFinite(z) && z != null ? z : e.pos[2])];
}
const untouchedGame = (e) => { const o = e.props && e.props._source && e.props._orig; return !!o && o.pos && Math.hypot(e.pos[0] - o.pos[0], e.pos[1] - o.pos[1], e.pos[2] - o.pos[2]) < 1 && Math.abs((e.yaw || 0) - (o.yaw || 0)) < 0.5; };
function syncPupPaths() {
  const P = S.project; if (!P) return;
  P.navlinks ||= [];
  const want = new Map();
  const byWarp = new Map();                    // the pairs from the tunnel ids themselves (a 'Connect tunnel end…' shows at once, before the floor update)
  for (const [id, f] of Object.entries(data.fields || {})) {
    const e = entityById(id), v = f.warp && f.warp.value;
    if (!e || !PUP.test(e.cls || '') || empty(v)) continue;
    if (!byWarp.has(String(v))) byWarp.set(String(v), []);
    byWarp.get(String(v)).push(e);
  }
  for (const mem of byWarp.values()) {
    if (mem.length !== 2) continue;
    const [A, B] = mem;
    if (untouchedGame(A) && untouchedGame(B)) continue;                // the game's own pair: its baked links are already there
    const fa = pupFront(A), fb = pupFront(B), key = [A.id, B.id].sort().join('|');
    want.set('pup:' + key + ':ab', { a: fa, b: fb }); want.set('pup:' + key + ':ba', { a: fb, b: fa });
  }
  let changed = 0;
  P.navlinks = P.navlinks.filter((l) => { if (l.auto !== 'pup' || want.has(l.id)) return true; changed++; return false; });
  for (const [id, w] of want) {
    const cur = P.navlinks.find((l) => l.id === id);
    if (!cur) { P.navlinks.push({ id, type: 'oatchi_walk', a: w.a, b: w.b, bidir: false, auto: 'pup' }); changed++; }
    else if (cur.a.some((v, i) => v !== w.a[i]) || cur.b.some((v, i) => v !== w.b[i])) { cur.a = w.a; cur.b = w.b; changed++; }
  }
  if (changed) { markDirty('json'); if (C().ents.buildRoutes) C().ents.buildRoutes(); }
  return changed;
}
let pupT = 0;
on('entity-edited', () => { clearTimeout(pupT); pupT = setTimeout(syncPupPaths, 300); });      // a moved / turned tunnel: its paths follow
on('entities-changed', () => { clearTimeout(pupT); pupT = setTimeout(syncPupPaths, 300); });
// ---- drain plugs (GMizunuki*; user 2026-12-05 "when destroyed all the water that is placed above it get destroyed"). Game: the plug's 'Water box id' =
// the water's 'Water switch id', and the water drops by its 'Water level change distance' (25 - 100 cm in the game). Here: every water / mud box whose
// outline covers a plug gets the plug's id and a drop at least as deep as the box (all of it drains); one that no longer covers it is let go.
// Tide water (Fluctuation) keeps its own; a game plug and its game water, both untouched, keep Nintendo's settings.
const PLUG = /\/GMizunuki\w*\./, DRAIN_WATER = /\/G(WaterBox|SwampBox)(?!Nav|Fluctuation)\w*\./;
function waterCovers(w, p) {                       // is the world point p (Unreal) inside the water's outline (its own model, turned / sized)?
  const g = C().ents.proxies.get(w.id); if (!g) return null;
  g.updateMatrixWorld(true); let hit = false, any = false, depth = 0;
  const q = U2V(p[0], p[1], p[2]);
  g.traverse((o) => { if (!o.isMesh || !o.geometry) return; any = true; if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
    const L = o.worldToLocal(q.clone()), b = o.geometry.boundingBox, sc = new THREE.Vector3(); o.getWorldScale(sc);
    const mx = 30 / Math.max(1e-3, Math.abs(sc.x)), my = 30 / Math.max(1e-3, Math.abs(sc.y));
    if (L.x >= b.min.x - mx && L.x <= b.max.x + mx && L.y >= b.min.y - my && L.y <= b.max.y + my) hit = true;
    depth = Math.max(depth, new THREE.Box3().setFromObject(o).getSize(new THREE.Vector3()).z); });
  return any ? { hit, depth } : null;
}
function setFields(e, pairs) {                      // pairs: [[field, value]], no undo of its own (part of the move / placing)
  const list = ((e.props && e.props.blobEdits) || []).filter((x) => !pairs.some(([f]) => x.sec === f.sec && x.part === f.part && +x.off === f.off));
  for (const [f, v] of pairs) list.push({ sec: f.sec, part: f.part, off: f.off, type: f.type, old: f.old, value: v });
  (e.props ||= {}).blobEdits = list; markDirty('json');
}
function syncDrainPlugs() {
  const P = S.project; if (!P || !data.fields) return 0;
  const plugs = P.entities.filter((e) => PLUG.test(e.cls || '') && (data.fields[e.id] || {}).switch);
  for (const pl of plugs) {                       // a placed / moved plug that shares its id with another plug gets its own (it would drain the other's water)
    if (untouchedGame(pl)) continue;
    const f = data.fields[pl.id].switch, v = String(f.value);
    const shared = Object.entries(data.fields).some(([id, g]) => id !== pl.id && g.switch && String(g.switch.value) === v && !((entityById(id) || {}).props || {})._drainBy);   // any other object (gates / buttons keep 'switch00')
    if (!empty(v) && !shared && /^drain/.test(v)) continue;
    const id = freshId('switch', 'drain'); setFields(pl, [[f, id]]); f.value = id;
  }
  const waters = P.entities.filter((e) => DRAIN_WATER.test(e.cls || '') && (data.fields[e.id] || {}).switch && (data.fields[e.id] || {}).wdist);
  let changed = 0;
  for (const w of waters) {
    const F = data.fields[w.id], mine = w.props && w.props._drainBy;
    const by = plugs.find((pl) => { const c = waterCovers(w, pl.pos); return c && c.hit; });
    if (by && untouchedGame(by) && untouchedGame(w)) continue;                         // Nintendo's own pair
    if (by) {
      const id = String(data.fields[by.id].switch.value), c = waterCovers(w, by.pos), need = Math.ceil(Math.max(+F.wdist.value || 0, (c ? c.depth : 0) + 10));
      if (String(F.switch.value) !== id || +F.wdist.value < need || mine !== by.id) { setFields(w, [[F.switch, id], [F.wdist, need]]); w.props._drainBy = by.id; F.switch.value = id; F.wdist.value = need; changed++; }
    } else if (mine) {                                                                    // let go of a box this plug no longer covers
      setFields(w, [[F.switch, 'null']]); F.switch.value = 'null'; delete w.props._drainBy; changed++;
    }
  }
  if (changed) { log(changed + ' water box(es) now drain with their plug', 'info'); drawLines(); }
  return changed;
}
export { syncDrainPlugs };
// a new pup tunnel gets its own tunnel id (the game copy it came from may share its id with a game tunnel: it would be paired by accident)
const pupNew = [];
async function pupOwnIds() {
  const list = pupNew.splice(0); if (!list.length) return;
  await refreshConnections();
  for (const e of list) {
    const f = (data.fields[e.id] || {}).warp;
    if (!f) continue;
    const shared = !empty(f.value) && Object.entries(data.fields).some(([id, g]) => id !== e.id && g.warp && g.warp.value === f.value);
    if (shared) setField(e, f, freshId('warp', 'warp'), 'own tunnel id');
  }
  refreshConnections();
}
export { syncPupPaths };
export async function addPartner(e, kind) {
  const V1 = window.P4.V1;
  const role = kind === 'add-tunnel-end' ? 'warp' : /valve|sprinkler/.test(kind) ? 'valve' : 'switch';
  const short = kind === 'add-button' ? buttonFor(e) : kind === 'add-gate' ? gateFor(e) : PARTNER_SHORT[kind] || e.cls.split('.').pop().replace(/_C$/, '');
  const it = V1.LIB.items.find((i) => i.short === short) || V1.findItem(e.cls);
  if (!it) { log('no ' + short + ' to add', 'warn'); return null; }
  const a = THREE.MathUtils.degToRad(e.yaw || 0), off = 350;                     // 3.5 m to its right
  const n = V1.makeEntity(it, e.pos[0] - Math.sin(a) * off, e.pos[1] + Math.cos(a) * off);
  n.yaw = e.yaw || 0; n.props._autoPaired = true; n.props._freshId = true; (e.props ||= {})._autoPaired = true;
  C().ents.addEntities([n], 'add ' + it.name);
  await refreshConnections();
  const fe = (data.fields[e.id] || {})[role], fn = (data.fields[n.id] || {})[role];
  if (!fe || !fn) { log(it.name + ' added - connect it with "Connect to…"', 'warn'); return n; }
  const users = (v) => (empty(v) ? 0 : Object.values(data.fields).filter((f) => f[role] && f[role].value === v).length);
  let id = fe.value;
  if (role === 'warp' || empty(id) || users(id) > 2 || !(e.props && e.props._source)) id = freshId(role, role === 'warp' ? 'warp' : role);       // a new object: its own id (not a game copy's)
  if (id !== fe.value) setField(e, fe, id, 'connect');
  setField(n, fn, id, 'connect');
  await refreshConnections();
  log(it.name + ' added next to ' + e.name + ' and connected - move it where you want it', 'ok');
  return n;
}
// a new tunnel always gets its other end straight away (tunnels only work in pairs)
const seenNew = new Set();
let seenProject = null;
on('entities-changed', () => {
  if (!S.project) return;
  // a project that was just opened: everything in it was already there (2026-10-31: opening a scripted map gave every door a second button
  // and every button a new switch id, cutting the script's links - this event came before 'project-opened')
  if (seenProject !== S.project) { seenProject = S.project; seenNew.clear(); S.project.entities.forEach((e) => seenNew.add(e.id)); return; }
  for (const e of S.project.entities) {
    if (seenNew.has(e.id)) continue;
    seenNew.add(e.id);
    if (e.kind !== 'game' || (e.props && (e.props._source || e.props._autoPaired))) continue;
    if (/\/GTriggerDoor\.GTriggerDoor_C$/.test(e.cls || '') && !(e.props && e.props.numGate)) {      // S94: a new numbered gate counts nothing yet, its box in front
      import('./numgate_ui.js').then((m) => { (e.props ||= {}).numGate = m.defaultNumGate(e); markDirty('json'); later(); });
    }
    if (/\/GMadori(Ruins|Poko)\./.test(e.cls || '')) newEntrances.push(e);           // 2026-11-30: a new cave entrance leads to your new level
    if (PUP.test(e.cls || '')) { faceCamera(e); pupNew.push(e); setTimeout(pupOwnIds, 400); continue; }     // 2026-12-05 a pup tunnel: only this one, its lid toward you (connect it to another one yourself)
    if (TUNNEL.test(e.cls || '')) setTimeout(() => addPartner(e, 'add-tunnel-end'), 300);
    else if (/\/GTriggerDoorSwitch/.test(e.cls || '')) setTimeout(() => addPartner(e, 'add-button'), 300);      // S93: a button gate comes with its button
    else if (/\/GSprinkler\./.test(e.cls || '')) setTimeout(() => addPartner(e, 'add-valve'), 300);             // and a sprinkler with its valve
    else if (!/\/GTriggerDoor\.GTriggerDoor_C$/.test(e.cls || '')) freshIds.push(e);      // a numbered gate keeps the game's unused 'switch00'
  }
  if (freshIds.length) setTimeout(giveFreshIds, 400);
  if (newEntrances.length) setTimeout(pointEntrances, 450);
});
// a cave entrance placed by hand (Objects list) leads straight to the newest level of the hack that has its own slot (user 2026-11-30: "make
// stuff like the start or a cave more easy to place"); change it under Connections > Leads to
const newEntrances = [];
async function pointEntrances() {
  const list = newEntrances.splice(0), mine = ownLevels().filter((o) => o.isNew);
  if (!mine.length) return;
  await refreshConnections();
  for (const e of list) {
    const f = (data.fields[e.id] || {}).level;
    if (!f || mine.some((o) => o.base === String(f.value))) continue;
    const to = mine[mine.length - 1];
    setField(e, f, to.base, 'leads to');
    log(e.name + ' leads to your new level ' + to.label + ' (change it under Connections > Leads to)', 'ok');
  }
  emit('entity-edited');
}
// a brand-new button / gate / walkway is copied from a game object and would keep that object's switch id (it could link to something by accident): give it its own
const freshIds = [];
async function giveFreshIds() {
  const list = freshIds.splice(0);
  await refreshConnections();
  let n = 0;
  for (const e of list) {
    const f = (data.fields[e.id] || {}).switch;
    if (!f || empty(f.value) || (e.props && e.props._freshId)) continue;      // S185 no switch in the game's original (plain water, a lone fan ...): it stays without one
    e.props._freshId = true;
    setField(e, f, freshId('switch', 'switch'), 'own switch id'); n++;
  }
  if (n) refreshConnections();
}
on('project-opened', () => { seenNew.clear(); handedOut.clear(); if (S.project) S.project.entities.forEach((e) => seenNew.add(e.id)); });

// ---- inspector panel
// the maps of the open hack you can go to: your own levels (not the game-map edits), by the game slot they take
function ownLevels() {        // 2026-11-16: edited game maps too (an edited overworld / cave of the hack is a destination under its own name)
  // 2026-11-30: a level in its own slot is reached by its own name (Cave9NN_F00), the game's level it started from stays the game's
  // 2026-12-05: a cave of several sublevels is one destination (its first sublevel), under the cave's name
  const cvn = (S.hack && S.hack.caves) || {}, seen = new Set();
  return ((S.hack && S.hack.members) || []).filter((m) => !m.data && m.slot && m.name !== S.name)
    .slice().sort((a, b) => (a.newFloor || 0) - (b.newFloor || 0))
    .filter((m) => !m.newLevel || (!seen.has(m.newLevel) && seen.add(m.newLevel)))
    .map((m) => {
      // user 2026-12-08 (two 'MAze boi (new level)' rows, "it isnt clear what what does"): a new cave says how many sublevels it has and which
      // of your maps it starts with; two with the same name get their number
      const fl = m.caveId ? (S.hack.members || []).filter((x) => x.caveId === m.caveId) : [];
      const nm = m.newLevel && m.caveId && cvn[m.caveId] && cvn[m.caveId].name ? cvn[m.caveId].name : (m.menuName || m.name);
      // user 2026-12-08 ("the overall cave name should be the one I put in a cave entrance"): caves made in the Caves menu by their name, first;
      // a cave map in no cave yet is offered as a loose sublevel
      const loose = !!m.caveId && !cvn[m.caveId] && fl.length < 2;
      const what = !m.newLevel ? '' : loose ? 'a sublevel of yours' : m.caveId ? 'cave of ' + fl.length + (fl.length === 1 ? ' sublevel' : ' sublevels') + ', starts with "' + (m.menuName || m.name) + '"' : 'new overworld level, your map "' + (m.menuName || m.name) + '"';
      return { base: m.newLevel || (m.into || m.slot).split('/').pop(), label: nm + (loose ? ' (sublevel)' : m.newLevel ? '' : m.edit ? ' (your edit)' : ''), what, name: m.name, isNew: !!m.newLevel, rank: loose ? 1 : m.newLevel ? 3 : 2 };
    })
    .sort((a, b) => b.rank - a.rank)
    .map((o, i, all) => (all.some((x) => x !== o && x.label === o.label) ? Object.assign(o, { label: o.label + ' (' + o.base.replace(/_F00$/, '') + ')' }) : o));
}
const isCopyEnt = (e) => { const src = e.props && e.props._source; return !!src && !new RegExp('^.+_' + (+src.index) + '_[a-z0-9]{0,12}$').test(e.id || ''); };     // placements.is_copy
// S74 (gap found after the user 2026-10-22 needed an entrance in the Rescue Command Post to their own level): one click puts a cave entrance in the
// middle of the view, copied from this map's own entrance (else the library's Dandori Challenge entrance), facing the camera, leading to your
// first own map; the build gives it its own portal number and moves its enter spot with it (S73)
export async function addCaveEntrance() {
  if (!S.project) return null;
  const c = C(), t = c.vp.controls.target, x = t.x, y = -t.y, cam = c.vp.camera.position;
  const yaw = Math.atan2(-cam.y - y, cam.x - x) * 180 / Math.PI;
  const like = S.project.entities.find((e) => /\/GMadoriPoko\./.test(e.cls || '')) || S.project.entities.find((e) => /\/GMadoriRuins\./.test(e.cls || ''));
  let e;
  if (like) {
    e = JSON.parse(JSON.stringify(like)); e.id = Math.random().toString(36).slice(2, 12);
    e.pos = [x, y, c.ents.groundZ(x, y)]; e.yaw = yaw; delete e.props.conds;
  } else {
    const it = window.P4.V1.findItem('/Game/Carrot4/Placeables/Objects/Madori/GMadoriPoko.GMadoriPoko_C');
    if (!it) { log('No cave entrance in the object library', 'warn'); return null; }
    e = window.P4.V1.makeEntity(it, x, y); e.yaw = yaw;
  }
  e.name = (window.P4.V1.findItem(e.cls) || {}).name || 'Cave entrance';
  c.ents.addEntities([e], 'add a cave entrance'); setSelection([e.id]);
  await refreshConnections();
  const f = data.fields[e.id] || {}, mine = ownLevels();
  if (f.level && mine.length) setField(e, f.level, mine[0].base, 'leads to');
  log('Cave entrance added' + (f.level && mine.length ? ': it leads to ' + mine[0].label + ' (your map)' : '') + '. Choose where it goes under Connections ▸ Leads to.', 'ok');
  emit('entity-edited');
  return e;
}
// ---- enemies that walk a path (user 2026-10-29: "how can I connect multiple enemies to the same path"): the enemy's "Path name (to follow)" is the path
// object's name (its tag). Every enemy naming the same tag walks the same path - Giant's Hearth: two Spotty Bulbears both name SplineKumaChappy_A.
// Empty = the kind's own default name (the caves' Spotty Bulbear paths are all called KumaChappyRootPoint).
const IS_PATH = /\/GSpline[A-Za-z_]+\./;
const nameRow = (cls, ic, text, other) => h('div', { class: 'conn-row ' + cls, onclick: other ? () => setSelection([other]) : null }, h('span', { class: 'conn-ic' }, ic), h('span', {}, text), other ? h('span', { class: 'muted' }, ' ›') : null);
function pathRows(e, f, rows, acts, needs) {
  const tags = data.pathTags || {};
  if (IS_PATH.test(e.cls || '')) {                          // the path itself: its name and who walks it
    const tag = tags[e.id]; if (!tag) return;
    const users = Object.entries(data.fields || {}).filter(([id, g]) => g.path && g.path.value === tag).map(([id]) => entityById(id)).filter(Boolean);
    rows.push(nameRow('info', 'i', 'Path name "' + tag + '": ' + (users.length ? users.length + ' enem' + (users.length === 1 ? 'y walks' : 'ies walk') + ' it' : 'no enemy names it yet (one of its kind nearby may still use it when its own name is empty)')));
    for (const u of users) rows.push(nameRow('ok', '›', u.name + ' walks it', u.id));
    const twins = Object.entries(tags).filter(([id, t]) => id !== e.id && t === tag).map(([id]) => entityById(id)).filter(Boolean);
    if (twins.length) needs.push(nameRow('warn', '!', twins.length + ' other path' + (twins.length === 1 ? ' has' : 's have') + ' the same name "' + tag + '" (' + twins.map((x) => x.name).join(', ') + '): an enemy naming it cannot tell them apart.'));
    return;
  }
  if (!f.path) return;
  const cur = f.path.value, mine = Object.entries(tags).filter(([, t]) => !empty(cur) && t === cur).map(([id]) => entityById(id)).filter(Boolean);
  const others = Object.entries(data.fields || {}).filter(([id, g]) => id !== e.id && g.path && !empty(cur) && g.path.value === cur).map(([id]) => entityById(id)).filter(Boolean);
  // Armored / Arctic Cannon Larva (user 2026-12-05 "dont have a walks path. That path is always the boulder path"): its path is only where its boulder rolls
  const rock = LARVA.test(e.cls || ''), what = rock ? 'Boulder path' : 'Walks the path';
  rows.push(empty(cur) ? nameRow('info', 'i', rock ? 'Boulder path: none chosen (it takes the nearest one of its kind)' : 'Walks the path of its kind with the default name (none chosen)')
    : nameRow(mine.length ? 'ok' : 'warn', mine.length ? '›' : '!', what + ' "' + cur + '"' + (mine.length ? '' : ' - no path with that name in this map') + (others.length ? ', together with ' + others.map((x) => x.name).join(', ') : ''), mine[0] && mine[0].id));
  if (LARVA.test(e.cls || '')) {
    const t = mine[0], pr = f.prad;
    if (t && pr) { const d = pathDist(e, t); if (d != null && d > +pr.value) needs.push(nameRow('warn', '!', 'Its boulder path is ' + (d / 100).toFixed(1) + ' m away but it only looks ' + (+pr.value / 100).toFixed(1) + ' m around itself: click "Pick its boulder path…" and the path again to widen it')); }
    acts.push(h('div', { class: 'row' }, button('Add a boulder path', () => addBoulderPath(e), 'mini'), h('span', { class: 'muted small' }, 'a new path in front of it, for its boulder')));
  }
  if (!rock && pathKindOf(e)) acts.push(h('div', { class: 'row' }, button('New path for it', () => addOwnPath(e), 'mini'), h('span', { class: 'muted small' }, 'a new path of its kind from where it stands, linked to it')));
  acts.push(h('div', { class: 'row' }, button(rock ? 'Pick its boulder path… (click the path)' : 'Walk a path… (click the path)', () => startPathLink(e, false), 'mini primary'), (e.props.blobEdits || []).some((x) => x.sec === f.path.sec && x.part === f.path.part && +x.off === f.path.off) ? button('Its own path name back', () => {
    const before = JSON.stringify(e.props.blobEdits || []), after = JSON.stringify((e.props.blobEdits || []).filter((x) => !(x.sec === f.path.sec && x.part === f.path.part && +x.off === f.path.off)));
    const put = (v) => { e.props.blobEdits = JSON.parse(v); markDirty('json'); later(); emit('entity-edited'); };
    put(after); pushUndo({ label: 'own path name', undo: () => put(before), redo: () => put(after) });
  }, 'mini') : null));
}
// click the path to link an enemy to it (user 2026-10-29: "when I place a new one, just let me be able to click the path so the new enemy gets linked"):
// placing a path-walking enemy waits for one click - on the path object, its line or one of its points it links the enemy; anywhere else the click does
// what it always does and nothing is linked; Esc skips. Copies keep the path of the enemy they were copied from.
const WALKER = /\/G(KumaChappy|Patroller|HageDamagumo|DamagumoCannon|Futakuchi\w*|YukiFutakuchi\w*|AmeBozu\w*|DodoroEgg|PanModoki\w*)\./;
export function startPathLink(e, auto) {
  if (!S.project.entities.some((x) => IS_PATH.test(x.cls || ''))) { if (!auto) log('There is no enemy path in this map: place one first (Objects: Enemy paths & points)', 'warn'); return; }
  S.pathLinkFor = e.id; document.body.classList.add('picking');
  const hint = (LARVA.test(e.cls || '') ? 'Click the boulder path of ' + e.name : 'Click the path ' + e.name + ' walks') + ': its line, a point or the path object (Esc: ' + (auto ? 'no path' : 'cancel') + ')';
  log(hint); const st = document.getElementById('st-tool'); if (st) st.textContent = hint;
}
export function relinkPathName(oldTag, newTag) {         // a path renamed in its panel: the enemies walking it get the new name
  let n = 0;
  for (const [id, g] of Object.entries(data.fields || {})) {
    const e = entityById(id);
    if (e && g.path && g.path.value === oldTag && !IS_PATH.test(e.cls || '')) { setField(e, g.path, newTag, 'path name'); g.path.value = newTag; n++; }
  }
  if (n) { later(); emit('entity-edited'); }
  return n;
}
export function offerPathLink(e) { if (e && LARVA.test(e.cls || '')) { autoLarvaPath(e); return; } if (e && WALKER.test(e.cls || '')) startPathLink(e, true); }
function endPathLink() { S.pathLinkFor = null; document.body.classList.remove('picking'); }
function pathAt(ev) {                                       // the enemy path under the pointer: its object, its line or one of its points
  const vp = C().vp, ents = C().ents;
  const id = ents.entityAt(ev);
  if (id && IS_PATH.test((entityById(id) || {}).cls || '')) return id;
  vp.setPointer(ev); vp.raycaster.setFromCamera(vp.pointer, vp.camera);
  const th = vp.raycaster.params.Line.threshold; vp.raycaster.params.Line.threshold = 45;   // 45 cm either side of the line counts
  const hit = vp.raycaster.intersectObjects(ents.pathGroup.children, false).find((x) => x.object.userData.pathId && x.object.visible);
  vp.raycaster.params.Line.threshold = th;
  return hit ? hit.object.userData.pathId : null;
}
export function clickPathLink(ev) {                         // main.js: a click while an enemy waits for its path; true = the click was used
  const e = entityById(S.pathLinkFor), pid = pathAt(ev);
  endPathLink();
  if (!e || !pid) { if (e) log(e.name + ': no path chosen'); return false; }
  linkPath(e, entityById(pid));
  return true;
}
async function linkPath(e, t) {
  let f = (data.fields[e.id] || {}).path, tag = (data.pathTags || {})[t.id];
  if (!f || !tag) { await refreshConnections(); f = (data.fields[e.id] || {}).path; tag = (data.pathTags || {})[t.id]; }      // placed since the last read
  if (!f) { log(e.name + ' does not walk a path by name', 'warn'); return; }
  if (!tag) { log(t.name + ' has no path name', 'warn'); return; }
  setField(e, f, tag, LARVA.test(e.cls || '') ? 'boulder path' : 'walk the path'); f.value = tag;
  // an Armored Cannon Larva looks for its boulder path only within its search radius (game Larvae: 1 - 30 m): widen it to reach this path
  const pr = (data.fields[e.id] || {}).prad, near = pathDist(e, t);
  let far = '';
  if (pr && near != null) {
    const want = Math.ceil((near + 300) / 100) * 100;
    if (want > +pr.value) { setField(e, pr, want, 'path search radius'); pr.value = want; far = ' (it now looks ' + (want / 100).toFixed(0) + ' m around itself to find it)'; }
  }
  later(); emit('entity-edited');
  log(e.name + (LARVA.test(e.cls || '') ? ' rolls its boulder along "' : ' walks the path "') + tag + '"' + far, 'ok');
}
function pathPoints(t) { const own = t.props && t.props.path, game = S.paths && S.paths[t.id] && S.paths[t.id].points; return (own && own.length ? own : game) || [t.pos]; }
function pathDist(e, t) { const pts = pathPoints(t); return pts.length ? Math.min(...pts.map((q) => Math.hypot(q[0] - e.pos[0], q[1] - e.pos[1]))) : null; }
// Armored / Arctic Cannon Larva (user 2026-12-03: "should always be able to connect to a path. and that path is used for the boulder see serene shores.
// But newly placed ... dont get it"): placed, it takes the nearest boulder path at once; with none in the map it gets a new one in front of it
const LARVA = /\/G(Yuki)?Futakuchi\./, ROCK_PATH = /\/GSpline\w*Futakuchi\w*Rock|\/GSplineFutakuchi/;
async function autoLarvaPath(e) {
  const rocks = S.project.entities.filter((x) => ROCK_PATH.test(x.cls || ''));
  if (!rocks.length) { log(e.name + ': no boulder path in this map yet - "Add a boulder path" (Connections) makes one in front of it', 'info'); return; }
  const best = rocks.map((t) => ({ t, d: pathDist(e, t) ?? Infinity })).sort((a, b) => a.d - b.d)[0];
  await linkPath(e, best.t);
}
// the path kind each enemy walks (game survey 2026-12-05, every map: Spotty Bulbear -> GSplineKumaChappy, Waddlequaa -> GSplinePatroller, Bearded Amprat ->
// GSplineHageDamagumo, Waterwraith -> GSplineAmeBozu, Cannon Larvae -> GSplineFutakuchiRock, Cannon Beetles -> GSplineFutakuchiAdultRock; the last three
// by name only: Breadbug -> GSplinePanModoki, Smoky Progg egg -> GSplineDodoro, Cannon spider -> GSplineDamagumoCanStep)
const PATH_KIND = [[/\/GKumaChappy\./, 'GSplineKumaChappy'], [/\/GPatroller\./, 'GSplinePatroller'], [/\/GHageDamagumo\./, 'GSplineHageDamagumo'],
  [/\/GAmeBozu\w*\./, 'GSplineAmeBozu'], [/\/G(Yuki)?Futakuchi\./, 'GSplineFutakuchiRock'], [/\/G(Yuki)?FutakuchiAdult\./, 'GSplineFutakuchiAdultRock'],
  [/\/GPanModoki\w*\./, 'GSplinePanModoki'], [/\/GDodoroEgg\./, 'GSplineDodoro'], [/\/GDamagumoCannon\./, 'GSplineDamagumoCanStep']];
const pathKindOf = (e) => (PATH_KIND.find(([re]) => re.test((e && e.cls) || '')) || [])[1];
// user 2026-12-05 "make it so I can easily generate another path from this enemy. The same for all the other enemies that can use a path":
// a new path of the enemy's own kind, starting at it (a boulder path 3 m in front), 16 m long on the ground, with a name of its own, and linked
export async function addOwnPath(e) {
  const kind = pathKindOf(e), V1 = window.P4.V1, it = kind && V1.LIB.items.find((i) => new RegExp('/' + kind + '\\.').test(i.cls || ''));
  if (!it) { log('no path kind for ' + e.name + ' in the object library', 'warn'); return null; }
  const rock = /Rock$/.test(kind), a = THREE.MathUtils.degToRad(e.yaw || 0), ca = Math.cos(a), sa = Math.sin(a), pts = [];
  for (const d of (rock ? [300, 700, 1100, 1500, 1900] : [0, 400, 800, 1200, 1600])) {
    const x = e.pos[0] + ca * d, y = e.pos[1] + sa * d, g = C().ents.groundZ(x, y, e.pos[2] + 200);
    pts.push([+x.toFixed(1), +y.toFixed(1), +((g != null && isFinite(g) ? g : e.pos[2]) + 5).toFixed(1)]);
  }
  const used = new Set(Object.values(data.pathTags || {})), base = rock ? kind.slice(7) : kind.slice(1) + '_OW';
  let k = 1; while (used.has(base + String(k).padStart(2, '0'))) k++;
  const tag = base + String(k).padStart(2, '0'), n = V1.makeEntity(it, pts[0][0], pts[0][1]);
  n.pos = pts[0].slice(); n.yaw = e.yaw || 0; Object.assign(n.props, { path: pts, pathTag: tag });
  C().ents.addEntities([n], 'new path for ' + e.name);
  await refreshConnections();
  await linkPath(e, n);
  log('new path "' + tag + '" for ' + e.name + ': drag its points to shape it (Select tool, with Hide paths off)', 'ok');
  return n;
}
export async function addBoulderPath(e) { return addOwnPath(e); }
addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && S.pathLinkFor) { const e = entityById(S.pathLinkFor); endPathLink(); log((e ? e.name : 'enemy') + ': no path chosen'); } });

// ---- Spotty Bulbear and its Dwarf Bulbears (user 2026-10-29: "how can it let dwarf bulbears follow a spotty bulbear"): a Dwarf Bulbear has no link field
// at all. The Spotty Bulbear takes the Dwarf Bulbears near it as its pack: GKumaChappy KumaChappyAIParameter ChildSearchRangeXY = 250 cm, ChildCIDs =
// the Dwarf Bulbear; the Dwarf Bulbear looks for its leader within FollowKochappyBaseAIParameter.ChildParam.LeaderSearchRangeXY = 200 cm. Nintendo puts 2 - 3 of them 1 - 2 m from it (Giant's Hearth, Cave010, Cave023, Cave035). GAME-untested here.
const KUMA = /\/GKumaChappy\./, KOKUMA = /\/GKumaKochappy\./, PACK_R = 200;   // the dwarf's own LeaderSearchRangeXY (200) is the tighter of the two
function packRows(e, rows, acts, needs) {
  const cls = e.cls || ''; if (!KUMA.test(cls) && !KOKUMA.test(cls)) return;
  const all = S.project.entities, d2 = (a, b) => Math.hypot(a.pos[0] - b.pos[0], a.pos[1] - b.pos[1]);
  if (KOKUMA.test(cls)) {
    const big = all.filter((x) => KUMA.test(x.cls || '')).sort((a, b) => d2(a, e) - d2(b, e))[0];
    if (big && d2(big, e) <= PACK_R) { rows.push(nameRow('ok', '›', 'Follows ' + big.name + ' (' + (d2(big, e) / 100).toFixed(1) + ' m away: in its pack)', big.id)); return; }
    needs.push(h('div', { class: 'conn-row warn' }, h('span', { class: 'conn-ic' }, '!'), h('div', {},
      h('div', {}, big ? 'Not in a pack: the nearest Spotty Bulbear is ' + (d2(big, e) / 100).toFixed(1) + ' m away; it takes Dwarf Bulbears within 2 m.' : 'No Spotty Bulbear in this map: a Dwarf Bulbear only follows one that is within 2 m of it.'),
      big ? h('div', { class: 'row' }, button('Put it next to ' + big.name, () => {
        const k = all.filter((x) => KOKUMA.test(x.cls || '') && d2(x, big) <= PACK_R).length, a = THREE.MathUtils.degToRad((big.yaw || 0) + 150 + 60 * k);
        C().ents.setPose([e], (q) => { const x = big.pos[0] + Math.cos(a) * 140, y = big.pos[1] + Math.sin(a) * 140, g = C().ents.groundZ(x, y, big.pos[2] + 100); q.pos = [x, y, g != null && isFinite(g) ? g : big.pos[2]]; }, 'into the pack');
        later(); emit('entity-edited');
      }, 'mini primary')) : null)));
    return;
  }
  // the list of Dwarf Bulbears that follow it (user 2026-12-05 "make a list of enemies that follow it. Make it easily editable"). The game keeps no list:
  // the Spotty Bulbear takes the Dwarf Bulbears within 2 m (ChildSearchRangeXY 250, the dwarf's LeaderSearchRangeXY 200) - so the list is who stands there:
  // x moves one out (3.5 m away), Include… moves the clicked ones in, Add places a new one in the pack
  const pack = all.filter((x) => KOKUMA.test(x.cls || '') && d2(x, e) <= PACK_R).sort((a, b) => d2(a, e) - d2(b, e));
  const spot = (k) => { const a = THREE.MathUtils.degToRad((e.yaw || 0) + 150 + 60 * k), x = e.pos[0] + Math.cos(a) * 140, y = e.pos[1] + Math.sin(a) * 140, g = C().ents.groundZ(x, y, e.pos[2] + 100); return [x, y, g != null && isFinite(g) ? g : e.pos[2]]; };
  const freeK = () => { let k = 0; const taken = (p) => pack.some((x) => Math.hypot(x.pos[0] - p[0], x.pos[1] - p[1]) < 60); while (k < 12 && taken(spot(k))) k++; return k; };
  const out = (x) => C().ents.setPose([x], (q) => { let dx = x.pos[0] - e.pos[0], dy = x.pos[1] - e.pos[1]; const L = Math.hypot(dx, dy) || 1; if (L < 1) { dx = 1; dy = 0; }
    const px = e.pos[0] + dx / L * 350, py = e.pos[1] + dy / L * 350, g = C().ents.groundZ(px, py, e.pos[2] + 100); q.pos = [px, py, g != null && isFinite(g) ? g : x.pos[2]]; }, 'out of the pack');
  const list = pack.map((x) => h('div', { class: 'conn-row ok' }, h('span', { class: 'conn-ic' }, '•'),
    h('a', { href: '#', title: 'Select it', onclick: (ev) => { ev.preventDefault(); window.P4.setSelection([x.id]); } }, x.name + ' (' + (d2(x, e) / 100).toFixed(1) + ' m)'),
    Object.assign(button('✕', () => { out(x); later(); emit('entity-edited'); }, 'mini'), { title: 'Out of the pack: moved 3.5 m away (it then wanders on its own)' })));
  acts.push(h('div', { class: 'muted small' }, 'Its pack: Dwarf Bulbears that follow it (' + pack.length + ')'),
    pack.length ? h('div', { class: 'numgate-list' }, ...list) : h('div', { class: 'muted' }, 'None.'),
    h('div', { class: 'row' }, button('Add a Dwarf Bulbear', () => {
      const V1 = window.P4.V1, it = V1.LIB.items.find((i) => i.short === 'GKumaKochappy');
      if (!it) { log('no Dwarf Bulbear in the object library', 'warn'); return; }
      const p = spot(freeK()), n = V1.makeEntity(it, p[0], p[1]); n.pos = p; n.yaw = e.yaw || 0;
      C().ents.addEntities([n], 'add a Dwarf Bulbear'); later(); emit('entity-edited');
    }, 'mini primary'), button('Include… (click Dwarf Bulbears)', () => pickPack(e), 'mini'),
      pack.length ? button('Empty the pack', () => { for (const x of pack) out(x); later(); emit('entity-edited'); }, 'mini') : null),
    h('div', { class: 'hint keep' }, 'The game has no list: a Spotty Bulbear leads every Dwarf Bulbear within 2 m of it. Nintendo uses 2 - 3, standing 1 - 2 m behind it.'));
}
// click Dwarf Bulbears in the view: each one clicked is put into the pack (next to the Spotty Bulbear); Esc / Done ends
function pickPack(e) {
  const C0 = C(), el = C0.vp.renderer.domElement, bar = h('div', { class: 'pickbar' }); let n = 0;
  const draw = () => bar.replaceChildren(h('b', {}, 'Click the Dwarf Bulbears that follow "' + e.name + '"'), h('span', {}, n ? n + ' moved into the pack' : '(each one you click moves next to it)'), button('Done', end, 'mini primary'));
  function end() { removeEventListener('pointerdown', onDown, true); removeEventListener('keydown', onKey, true); el.style.cursor = ''; bar.remove(); window.P4.setSelection([e.id]); later(); emit('entity-edited'); }
  const onKey = (ev) => { if (ev.key === 'Escape' || ev.key === 'Enter') { ev.preventDefault(); end(); } };
  const onDown = (ev) => {
    if (ev.button !== 0 || ev.target !== el) return;
    const hit = C0.vp.pick(ev); let id = null;
    for (let o = hit && hit.object; o; o = o.parent) if (o.userData && o.userData.entityId) { id = o.userData.entityId; break; }
    ev.stopImmediatePropagation(); ev.preventDefault();
    const x = id && entityById(id); if (!x || x === e) return;
    if (!KOKUMA.test(x.cls || '')) { log((x.name || 'that') + ' is not a Dwarf Bulbear: only those follow a Spotty Bulbear', 'warn'); return; }
    if (packOf(e).includes(x)) { log(x.name + ' is already in the pack'); return; }
    const k = packOf(e).length, a = THREE.MathUtils.degToRad((e.yaw || 0) + 150 + 60 * k);
    C0.ents.setPose([x], (q) => { const px = e.pos[0] + Math.cos(a) * 140, py = e.pos[1] + Math.sin(a) * 140, g = C0.ents.groundZ(px, py, e.pos[2] + 100); q.pos = [px, py, g != null && isFinite(g) ? g : e.pos[2]]; }, 'into the pack');
    n++; draw();
  };
  addEventListener('pointerdown', onDown, true); addEventListener('keydown', onKey, true); el.style.cursor = 'crosshair';
  document.body.append(bar); draw(); log('click Dwarf Bulbears to put them in the pack, then Done (Enter)', 'info');
}
// ---- treasures stuck in a wall (user 2026-12-05: "in the hero hideaway the relentless spear should be stuck against a wall where you need oatchi
// rush to free it ... the wisdom emblem should be pinned to the wall by the relentless spear"). Game data (every treasure read): 'Stuck in a wall' +
// a landing spot (world) and turn (its own yaw, lying flat) in AI Dynamic; the pinner 'frees the treasure it pins', the pinned one 'falls with the
// treasure pinning it' (AI Static). There is no id between them: Nintendo's two pairs sit 65 and 18 cm apart, so the editor pairs by distance
const PIN_R = 120;
const fval = (e, f) => { if (!f) return null; const x = ((e.props && e.props.blobEdits) || []).find((q) => q.sec === f.sec && q.part === f.part && +q.off === f.off); return +((x ? x.value : f.value) ?? 0); };
export function stuckOf(e) {
  const f = ((data && data.fields) || {})[e && e.id] || {}; if (!f.stuck) return null;
  const land = f.fpx ? [fval(e, f.fpx), fval(e, f.fpy), fval(e, f.fpz)] : null;
  return { stuck: !!fval(e, f.stuck), land: land && land.some((v) => v) ? land : null, send: !!fval(e, f.csend), recv: !!fval(e, f.crecv) };
}
const pinnedBy = (e) => S.project.entities.filter((x) => x !== e && (stuckOf(x) || {}).send && Math.hypot(x.pos[0] - e.pos[0], x.pos[1] - e.pos[1], x.pos[2] - e.pos[2]) <= PIN_R);
const pinsOf = (e) => S.project.entities.filter((x) => x !== e && (stuckOf(x) || {}).recv && Math.hypot(x.pos[0] - e.pos[0], x.pos[1] - e.pos[1], x.pos[2] - e.pos[2]) <= PIN_R);
// the values that make one treasure stuck (or loose): landing spot = the one given, else its old one, else the floor straight under it
function stuckPairs(e, on, land, extra = []) {
  const f = data.fields[e.id], cur = stuckOf(e) || {}, a = THREE.MathUtils.degToRad(e.yaw || 0);
  let L = land || cur.land;
  if (!L) { const g = C().ents.groundZ(e.pos[0], e.pos[1], e.pos[2] - 20); L = [e.pos[0], e.pos[1], g != null && isFinite(g) ? g : e.pos[2] - 100]; }
  const out = [[f.stuck, on ? 1 : 0], [f.fallmove, on ? 1 : 0], ...extra];
  if (on) out.push([f.fqx, 0], [f.fqy, 0], [f.fqz, +Math.sin(a / 2).toFixed(6)], [f.fqw, +Math.cos(a / 2).toFixed(6)], [f.fpx, +L[0].toFixed(1)], [f.fpy, +L[1].toFixed(1)], [f.fpz, +L[2].toFixed(1)]);
  return out.filter(([x]) => x);
}
function stuckEdit(changes, label) {          // changes: [[entity, pairs]] as one undo step
  const before = changes.map(([e]) => JSON.stringify((e.props && e.props.blobEdits) || []));
  for (const [e, pairs] of changes) setFields(e, pairs);
  const after = changes.map(([e]) => JSON.stringify(e.props.blobEdits));
  const put = (L) => { changes.forEach(([e], k) => { (e.props ||= {}).blobEdits = JSON.parse(L[k]); }); markDirty('json'); drawLines(); emit('entity-edited'); };
  pushUndo({ label, undo: () => put(before), redo: () => put(after) });
  put(after);
}
function setStuck(e, on) {
  const extra = on ? [] : [[data.fields[e.id].csend, 0], [data.fields[e.id].crecv, 0]];
  stuckEdit([[e, stuckPairs(e, on, null, extra)]], on ? 'stuck in a wall' : 'loose');
  log(e.name + (on ? ': stuck in a wall - Oatchi rush knocks it out, it falls to the orange ring (Pick where it lands… to move the ring)' : ': loose (not stuck any more)'), 'ok');
}
function pickStuckLanding(e) {
  const el = C().vp.renderer.domElement;
  log('click where ' + e.name + ' lands when Oatchi knocks it out (Esc = cancel)', 'info'); el.style.cursor = 'crosshair';
  const done = () => { removeEventListener('pointerdown', onDown, true); removeEventListener('keydown', onKey, true); el.style.cursor = ''; };
  const onKey = (ev) => { if (ev.key === 'Escape') { done(); log('landing spot unchanged'); } };
  const onDown = (ev) => {
    if (ev.button !== 0 || ev.target !== el) return;
    const p = window.P4.V1.surfacePick(ev); if (!p) return;
    ev.stopImmediatePropagation(); ev.preventDefault(); done();
    stuckEdit([[e, stuckPairs(e, true, p)]], 'landing spot');
    log(e.name + ' lands ' + (Math.hypot(p[0] - e.pos[0], p[1] - e.pos[1]) / 100).toFixed(1) + ' m away, ' + ((e.pos[2] - p[2]) / 100).toFixed(1) + ' m lower', 'ok');
  };
  addEventListener('pointerdown', onDown, true); addEventListener('keydown', onKey, true);
}
function pickPinned(e) {
  const C0 = C(), el = C0.vp.renderer.domElement;
  log('click the treasure that ' + e.name + ' pins to the wall (Esc = cancel)', 'info'); el.style.cursor = 'crosshair';
  const done = () => { removeEventListener('pointerdown', onDown, true); removeEventListener('keydown', onKey, true); el.style.cursor = ''; };
  const onKey = (ev) => { if (ev.key === 'Escape') { done(); log('nothing pinned'); } };
  const onDown = (ev) => {
    if (ev.button !== 0 || ev.target !== el) return;
    const hit = C0.vp.pick(ev); let id = null;
    for (let o = hit && hit.object; o; o = o.parent) if (o.userData && o.userData.entityId) { id = o.userData.entityId; break; }
    ev.stopImmediatePropagation(); ev.preventDefault();
    const x = id && entityById(id); if (!x || x === e) return;
    if (!stuckOf(x)) { log((x.name || 'that') + ' is not a treasure that can be stuck', 'warn'); return; }
    done();
    const d = Math.hypot(x.pos[0] - e.pos[0], x.pos[1] - e.pos[1], x.pos[2] - e.pos[2]);
    stuckEdit([[e, stuckPairs(e, true, null, [[data.fields[e.id].csend, 1]])], [x, stuckPairs(x, true, null, [[data.fields[x.id].crecv, 1]])]], 'pins a treasure');
    log(e.name + ' pins ' + x.name + ': when Oatchi knocks ' + e.name + ' out, ' + x.name + ' falls too' + (d > PIN_R ? ' - but they are ' + (d / 100).toFixed(1) + ' m apart: put them together (the game\'s pairs touch: 18 and 65 cm)' : ''), d > PIN_R ? 'warn' : 'ok');
  };
  addEventListener('pointerdown', onDown, true); addEventListener('keydown', onKey, true);
}
// ---- the Waterwraith (user 2026-12-06: "add the waterwraith timer to itself. And add the chase option and the option to assign it to a path").
// Game data (all 8 game Waterwraiths): hidden 'Hide time min..max' seconds after the level starts (Cave014: 300 s on every floor, 275-325 on the
// last; Cave016 F15 3 s, Cave035 F09 10 s), then it drops in; Walk type 1 = along its path (all of Nintendo's), 4 = ChasePlayer (in the game's
// list, never used by Nintendo); it can only be hurt in the levels of its type's CanAttackLevelNames (class tweak 'attackLevel')
const WRAITH = /\/GAmeBozu\w*\./;
export function wraithOf(e) {
  const f = ((data && data.fields) || {})[e && e.id] || {}; if (!WRAITH.test((e && e.cls) || '') || !f.hmin) return null;
  return { min: fval(e, f.hmin), max: fval(e, f.hmax), walk: f.walk ? fval(e, f.walk) : 1 };
}
const mmss = (t) => { t = Math.max(0, Math.round(t)); return Math.floor(t / 60) + ':' + String(t % 60).padStart(2, '0'); };
function levelNameP() {                 // this map's level name in the game (its own new-level name, else the game map it replaces)
  const P = S.project || {}, b = P.build || {};
  if (P.newEntry && (P.slot || {}).kind === 'cave') return (b.newCaveId || 'Cave900') + '_F' + String(+b.newFloor || 0).padStart(2, '0') + '_P';
  if (P.newEntry && (P.slot || {}).kind === 'area') return (b.newAreaId || 'Area900') + '_P';
  const m = ((P.slot || {}).map || P.baseMap || '').split('/').pop();
  return m ? m + '_P' : null;
}
const fightTweak = (e) => { const lv = levelNameP(); return lv && (S.project.classTweaks || []).find((t) => t.key === 'attackLevel' && t.cls === e.cls && t.value === lv); };
const GAME_FIGHT = ['Cave014_F04_P', 'Cave016_F15_P'];
function setFight(e, on) {
  const lv = levelNameP(); if (!lv) { log('this map has no game level yet (Build tab: Which game map)', 'warn'); return; }
  const before = JSON.stringify(S.project.classTweaks || []);
  S.project.classTweaks = (S.project.classTweaks || []).filter((t) => !(t.key === 'attackLevel' && t.cls === e.cls && t.value === lv));
  if (on) S.project.classTweaks.push({ cls: e.cls, key: 'attackLevel', value: lv });
  const after = JSON.stringify(S.project.classTweaks);
  const put = (v) => { S.project.classTweaks = JSON.parse(v); markDirty('json'); emit('entity-edited'); };
  pushUndo({ label: on ? 'can be fought here' : 'cannot be fought here', undo: () => put(before), redo: () => put(after) }); put(after);
  log(on ? 'the Waterwraith can be hurt in this level (' + lv + ')' : 'the Waterwraith cannot be hurt here (like everywhere but its two game floors)', 'ok');
}
function wraithRows(e, rows, acts) {
  const w = wraithOf(e); if (!w) return;
  const f = data.fields[e.id];
  rows.push(nameRow('info', 'i', 'Hidden at the start: it drops in after ' + (Math.abs(w.max - w.min) < 0.5 ? mmss(w.min) : 'between ' + mmss(w.min) + ' and ' + mmss(w.max)) + ' (minutes:seconds) in this level'));
  const inp = h('input', { type: 'number', min: 0, max: 60, step: 0.25, value: +(w.min / 60).toFixed(2), style: { width: '70px' }, onchange: (ev) => {
    const sec = Math.max(0, Math.min(3600, Math.round((+ev.target.value || 0) * 60)));
    stuckEdit([[e, [[f.hmin, sec], [f.hmax, sec]]]], 'Waterwraith timer'); log(e.name + ' drops in after ' + mmss(sec), 'ok'); } });
  acts.push(h('div', { class: 'row' }, h('label', {}, 'Appears after (minutes)'), inp, h('span', { class: 'muted small' }, ' game: 5 (0.05 - 5.4)')));
  const chase = w.walk === 4;
  const set = (v) => { if (!f.walk) return; stuckEdit([[e, [[f.walk, v]]]], v === 4 ? 'chases you' : 'follows its path'); log(e.name + (v === 4 ? ' chases the Captain (no path needed)' : ' walks along its path'), 'ok'); };
  acts.push(h('div', { class: 'row' }, h('label', {}, 'When it is out'),
    h('span', { class: 'chips' }, h('span', { class: 'chip' + (!chase ? ' active' : ''), title: 'Walks its path, like all of Nintendo\'s', onclick: () => set(1) }, 'Follows its path'),
      h('span', { class: 'chip' + (chase ? ' active' : ''), title: 'Goes after the Captain wherever you are (the game\'s ChasePlayer walk; Nintendo never uses it)', onclick: () => set(4) }, 'Chases you'))));
  if (chase) acts.push(h('div', { class: 'hint keep' }, 'It chases the Captain and does not need a path. (The game has this walk but never uses it: not tried in the game yet.)'));
  const lv = levelNameP(), fight = !!fightTweak(e) || (lv && GAME_FIGHT.includes(lv));
  acts.push(h('div', { class: 'row' }, checkbox('Can be fought in this level', fight, (v) => setFight(e, v)),
    h('span', { class: 'muted small' }, ' (the game: only on its last floors; elsewhere it cannot be hurt. Applies to every Waterwraith in this level)')));
}
// ---- the way back up (user 2026-12-06: "in engulfed castle floor 4 there is a hole to the next floor on the spawn and also under the sticky mold"):
// a GDownPortal is also the floor's way back UP - Portal type 3 'Up portal', at the landing spot under the pod, going to the floor above (Cave014 F01-F03
// each have one); type 4 is the real hole down. The editor called both 'Hole to the next floor'.
const UPPORTAL = /\/GDownPortal\./;
export function upPortalOf(e) {
  const f = ((data && data.fields) || {})[e && e.id] || {}; if (!UPPORTAL.test((e && e.cls) || '') || !f.portaltype || +fval(e, f.portaltype) !== 3) return null;
  const lv = f.level ? String(f.level.value || '') : '', m = lv.match(/_F(\d+)$/);
  return { level: lv, floor: m ? +m[1] + 1 : null };
}
function syncUpPortalNames() {
  for (const e of (S.project && S.project.entities) || []) {
    const u = upPortalOf(e); if (!u || e.name !== 'Hole to the next floor') continue;
    e.name = 'Way back up' + (u.floor ? ' (to floor ' + u.floor + ')' : ''); markDirty('json'); emit('entities-changed');
  }
}
function upLabel(u) {
  const c = document.createElement('canvas'); c.width = 300; c.height = 64; const g = c.getContext('2d');
  g.fillStyle = 'rgba(30,60,40,0.85)'; g.beginPath(); g.roundRect(2, 2, 296, 60, 14); g.fill();
  g.fillStyle = '#b8f0c8'; g.beginPath(); g.moveTo(32, 10); g.lineTo(50, 34); g.lineTo(39, 34); g.lineTo(39, 54); g.lineTo(25, 54); g.lineTo(25, 34); g.lineTo(14, 34); g.closePath(); g.fill();
  g.fillStyle = '#e6fff0'; g.font = 'bold 26px sans-serif'; g.textBaseline = 'middle'; g.fillText('way back up' + (u.floor ? ' (floor ' + u.floor + ')' : ''), 62, 33);
  const t = new THREE.CanvasTexture(c); const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, depthTest: false, transparent: true }));
  sp.scale.set(225, 48, 1); sp.renderOrder = 40; return sp;
}
function wraithLabel(w) {
  const c = document.createElement('canvas'); c.width = 260; c.height = 64; const g = c.getContext('2d');
  g.fillStyle = 'rgba(20,40,70,0.85)'; g.beginPath(); g.roundRect(2, 2, 256, 60, 14); g.fill();
  g.strokeStyle = '#9fd3ff'; g.lineWidth = 4; g.beginPath(); g.arc(32, 32, 18, 0, 7); g.stroke(); g.beginPath(); g.moveTo(32, 32); g.lineTo(32, 20); g.moveTo(32, 32); g.lineTo(42, 36); g.stroke();
  g.fillStyle = '#e0f0ff'; g.font = 'bold 28px sans-serif'; g.textBaseline = 'middle';
  g.fillText(mmss(w.min) + (Math.abs(w.max - w.min) >= 0.5 ? '-' + mmss(w.max) : '') + (w.walk === 4 ? ' chase' : ''), 62, 33);
  const t = new THREE.CanvasTexture(c); const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, depthTest: false, transparent: true }));
  sp.scale.set(195, 48, 1); sp.renderOrder = 40; return sp;
}
function stuckRows(e, rows, acts, needs) {
  const st = stuckOf(e); if (!st) return;
  if (!st.stuck) {
    acts.push(h('div', { class: 'row' }, button('Stuck in a wall (Oatchi rush knocks it out)', () => setStuck(e, true), 'mini'), h('span', { class: 'muted small' }, ' push it into the wall first')));
    return;
  }
  const L = st.land, d = L ? Math.hypot(L[0] - e.pos[0], L[1] - e.pos[1]) : 0;
  rows.push(nameRow('ok', '›', 'Stuck in a wall: Oatchi rush knocks it out and it falls to the orange ring' + (L ? ' (' + (d / 100).toFixed(1) + ' m away, ' + ((e.pos[2] - L[2]) / 100).toFixed(1) + ' m lower)' : '')));
  if (st.send) { const P = pinsOf(e); rows.push(P.length ? nameRow('ok', '›', 'Pins ' + P.map((x) => x.name).join(', ') + ': it falls too when this one is knocked out', P[0].id) : nameRow('warn', '!', 'Set to pin a treasure, but none that can be pinned is right next to it')); }
  if (st.recv) { const B = pinnedBy(e); (B.length ? rows : needs).push(B.length ? nameRow('ok', '›', 'Pinned by ' + B[0].name + ': it falls when ' + B[0].name + ' is knocked out', B[0].id) : nameRow('warn', '!', 'Pinned, but no stuck treasure that pins is right next to it (the game\'s pairs touch: 18 and 65 cm apart)')); }
  acts.push(h('div', { class: 'row' }, button('Pick where it lands…', () => pickStuckLanding(e), 'mini primary'), button('Pin a treasure…', () => pickPinned(e), 'mini'),
    st.send ? button('Stop pinning', () => stuckEdit([[e, [[data.fields[e.id].csend, 0]]], ...pinsOf(e).map((x) => [x, [[data.fields[x.id].crecv, 0]]])], 'stop pinning'), 'mini') : null,
    button('Not stuck', () => setStuck(e, false), 'mini')));
}
const packOf = (e) => S.project.entities.filter((x) => KOKUMA.test(x.cls || '') && Math.hypot(x.pos[0] - e.pos[0], x.pos[1] - e.pos[1]) <= PACK_R);
export const _packTest = { pickPack, packOf };
export const _fallCacheClear = () => FALL_CACHE.clear();
export const _fallStats = { measured: 0 };
export const _wraithTest = { wraithRows, setFight, levelNameP };
export const _stuckTest = { setStuck, stuckPairs, stuckEdit, pinsOf, pinnedBy };
export function onionCutsceneRow(e) {          // also in a base's own panel (campguard_ui, user 2026-12-05)
  if (!/\/GOnyon(Camp\d*)?\.GOnyon(Camp\d*)?_C$/.test(e.cls || '')) return null;
  return h('div', { class: 'row' }, button('Put it where the arrival cutscene lands it', () => onionToCutscene(e), 'mini'),
    h('span', { class: 'muted small' }, ' the cutscene lands the Onion at the game\'s distance from the ship; elsewhere it jumps there after the cutscene'));
}
export function connectionsPanel(e) {
  const root = h('div', { class: 'conn-panel', 'data-conn': e.id });
  fill(root, e);
  return root;
}
function fillPanels() { document.querySelectorAll('.conn-panel').forEach((el) => { const e = entityById(el.dataset.conn); if (e) { try { fill(el, e); } catch (err) { console.error('conn-fill ' + e.id + ': ' + (err && err.stack || err)); } } }); }
function fill(root, e) {
  const info = (data.info || {})[e.id] || [], f = (data.fields || {})[e.id] || {};
  const rows = info.map((x) => h('div', { class: 'conn-row ' + x.kind, onclick: x.other ? () => { setSelection([x.other]); const g = C().ents.proxies.get(x.other); if (g) C().vp.focusOn(new THREE.Box3().setFromObject(g).expandByScalar(200)); } : null, title: x.other ? 'click: go to it' : '' },
    h('span', { class: 'conn-ic' }, ICON[x.kind] || '•'), h('span', {}, x.text), x.other ? h('span', { class: 'muted' }, ' ›') : null,
    x.other && x.kind === 'opens' && /NavMeshTriggerClear/.test(e.cls || '') ? Object.assign(button('✕', (ev) => { ev.stopPropagation(); openerRemove(e, x.other); }, 'mini'), { title: 'The path no longer waits for this' }) : null));
  const needs = ((data.needs || {})[e.id] || []).map((n) => h('div', { class: 'conn-row ' + (n.ok ? 'ok' : n.game ? 'info' : 'warn') },
    h('span', { class: 'conn-ic' }, n.ok ? '✓' : n.game ? 'i' : '!'),
    h('div', {}, h('div', {}, n.text + (n.game ? ' - the game has it like this (it works its own way there)' : '')),
      !n.ok && !n.game && n.fix.length ? h('div', { class: 'row' }, ...n.fix.filter((k) => PARTNER_LABEL[k]).map((k) => button(PARTNER_LABEL[k], () => fixProblem({ entity: e.id, fix: k }), 'mini' + (k.startsWith('add') ? ' primary' : '')))) : null)));
  const mv = (data.moves || {})[e.id];
  if (mv && mv.land) {                    // a paper bag: the path it makes, and does it land on the ground?
    const gz = C().ents.groundZ(mv.land[0], mv.land[1], Math.max(e.pos[2], mv.to ? mv.to[2] : e.pos[2])), dz = mv.land[2] - gz;   // the floor below the bag, not a ceiling / upper floor above it (Hero's Hideaway: '16 m inside the ground')
    rows.push(h('div', { class: 'conn-row moves' }, h('span', { class: 'conn-ic' }, '▸'), h('span', {}, mv.upright
      ? 'Makes a path: once it has dropped into the gap (standing up), Pikmin walk over its top to the other side (the path is closed until then and moves with the bag).'
      : 'Makes a path: once it has fallen, Pikmin walk over it from where it stood down to where it landed (the path is closed until then and moves with the bag).')));
    const L = mv.ledge;
    const warn = (t, ...more) => needs.push(h('div', { class: 'conn-row warn' }, h('span', { class: 'conn-ic' }, '!'), h('div', {}, h('div', {}, t), ...more)));
    const fit = () => L && L.fit ? h('div', { class: 'row' }, button('Fit it to the ledge', () => {
      const before = e.pos.slice(); C().ents.setPose([e], (q) => { q.pos = L.fit.slice(); }, 'fit the bag to the ledge');
      log(e.name + ': moved ' + Math.round(Math.hypot(L.fit[0] - before[0], L.fit[1] - before[1])) + ' cm so its front is at the edge like the game\'s bags', 'ok'); later();
    }, 'mini primary')) : null;
    if (L) {                              // the fall is the bag's animation: it needs a ledge like the game's (user 2026-10-22: it stopped in the air, not next to the wall)
      if (L.edge == null) warn('There is no ledge in front of it: a paper bag only falls off an edge (about ' + (L.heightWant / 100).toFixed(1) + ' m high). Turn it toward an edge or move it next to one.');
      else {
        const off = L.edge - L.edgeWant;
        if (Math.abs(off) > 45) warn('Its front is ' + (Math.abs(off) / 100).toFixed(1) + ' m ' + (off > 0 ? 'too far from' : 'too close to') + ' the edge: it ' + (off > 0 ? 'stops before the edge or lands away from the wall' : 'lands too far out') + '. The game\'s bags stand ' + (L.edgeWant / 100).toFixed(1) + ' m from the edge.', fit());
        const fall = () => L.fall ? h('div', { class: 'row' }, button('Make it fall to the ground here', () => {
          C().ents.setPose([e], (q) => { q.scale = [(q.scale || [1, 1, 1])[0], (q.scale || [1, 1, 1])[1], L.fall.scale]; q.pos = [q.pos[0], q.pos[1], L.fall.z]; }, 'bag falls to this ledge');
          log(e.name + ': height x' + L.fall.scale.toFixed(2) + ' - its fall now reaches the ground ' + L.height + ' cm below (the bag looks taller)', 'ok'); later();
        }, 'mini primary'), h('span', { class: 'muted small' }, ' makes the bag ' + L.fall.scale.toFixed(2) + 'x as tall (its fall grows with it)')) : null;
        if (L.height != null && Math.abs(L.height - L.heightWant) > 20) warn('The ledge is ' + L.height + ' cm high, but this bag falls ' + L.heightWant + ' cm (its fall is an animation, the same for every bag of this kind): it will ' + (L.height > L.heightWant ? 'stop ' + (L.height - L.heightWant) + ' cm above the ground' : 'end ' + (L.heightWant - L.height) + ' cm inside the ground') + '. Put it on a ledge of about ' + L.heightWant + ' cm' + (/Small/.test(e.cls) ? '' : ' (or use a small paper bag for a ' + 45 + ' cm ledge)') + ', or make it fall the whole way:', fall());
      }
      if (L.edge != null && Math.abs(L.edge - L.edgeWant) <= 45 && (L.height == null || Math.abs(L.height - L.heightWant) <= 20)) rows.push(h('div', { class: 'conn-row ok' }, h('span', { class: 'conn-ic' }, '✓'), h('span', {}, 'It stands at a ledge like the game\'s bags: it falls right down next to the wall.')));
    } else if (isFinite(dz) && Math.abs(dz) > 80 && !mv.upright) warn(dz > 0 ? 'It would land ' + (dz / 100).toFixed(1) + ' m above the ground: move or turn the bag so it falls off an edge onto the floor below.' : 'It would land ' + (-dz / 100).toFixed(1) + ' m inside the ground: move or turn the bag so it falls onto the floor, not into it.');
  }
  const acts = [];
  // a gate / breakable wall whose base cuts into the ground: the game pushes it up when it appears, and its rubble stays up there after it breaks
  // (user 2026-10-28: 'the wall bump doesnt want to spawn partially in ground so it gets pushed up ... then it goes to normal to broken wall')
  if (/Gate|Wall/.test((e.cls || '').split('/').pop()) && !/WallFlexible|AirWall/.test(e.cls || '') && S.terrain) {
    const g = groundUnderGate(e);
    if (g && g.over > 8) needs.push(h('div', { class: 'conn-row warn' }, h('span', { class: 'conn-ic' }, '!'), h('div', {},
      h('div', {}, 'The ground reaches ' + Math.round(g.over) + ' cm into its base: the game pushes it up when it appears, and its rubble stays that high after it breaks.'),
      h('div', { class: 'row' }, button('Flatten the ground under it', () => flattenUnderGate(e), 'mini primary'), h('span', { class: 'muted small' }, ' its footprint (+30 cm) at its base height')))));
  }
  const wt = (data.warps || {})[e.id];
  if (wt) acts.push(h('div', { class: 'row' }, button('Pick where it takes you…', () => pickWarpTarget(e, wt[0]), 'primary'),
    h('span', { class: 'muted small' }, ' now ' + wt[0].pos.map((v) => Math.round(v)).join(', '))));
  const numGate = /\/GTriggerDoor\.GTriggerDoor_C$/.test(e.cls || '');      // S94: a numbered gate counts, no switch opens it (every game one keeps 'switch00')
  if (f.switch && !numGate) acts.push(button('Connect to… (gate, walkway, fan, button)', () => connectSame(e, 'switch', 'switch', 'gate / walkway / fan / button')));
  if ((data.blows || {})[e.id]) acts.push(button('Pick where the Pikmin land…', () => pickLanding(e, ['fx', 'fy', 'fz'], 'the blown Pikmin'), 'primary'));
  if ((data.bounces || {})[e.id]) {
    const sp = bounceSpots(e), one = !sp || Math.hypot(sp[0][0] - sp[1][0], sp[0][1] - sp[1][1], sp[0][2] - sp[1][2]) < 5;
    if (one || /TrampolineOneway/.test(e.cls)) acts.push(button('Pick where it bounces you…', () => pickBounce(e, 0), 'primary'));
    else acts.push(h('div', { class: 'row' }, button('Pick landing spot 1…', () => pickBounce(e, 1), 'primary'), button('Pick landing spot 2…', () => pickBounce(e, 2), 'primary')));
  }
  if (/\/GGeyser/.test(e.cls || '')) acts.push(button('Pick where it sends them…', () => pickLinkEnd(e), 'primary'));     // S93
  { const r = onionCutsceneRow(e); if (r) acts.push(r); }
  if (/\/G(Circulator|Conveyor)/.test(e.cls || '') && f.switch) {          // S93: fans / walkways run by themselves or on a button (both in the game): offer one
    const v = f.switch.value, on = !empty(v) && Object.entries(data.fields || {}).some(([id, g]) => id !== e.id && g.switch && g.switch.value === v && /\/G(Switch|PressFloor)/.test((entityById(id) || {}).cls || ''));
    acts.push(on ? h('div', { class: 'hint keep' }, 'A button turns it on and off (the dashed line).')
      : h('div', { class: 'row' }, button('Add a button to turn it on / off', async () => { const n = await addPartner(e, 'add-button'); if (n) setSelection([n.id]); }, 'mini'), h('span', { class: 'muted small' }, ' (or leave it: then it always runs)')));
  }
  if (mv && /\/GYBox/.test(e.cls || '') && (mv.lieAt || mv.lie || mv.land)) acts.push(h('div', { class: 'row' }, button('Pick where it lands…', () => pickBagLanding(e, mv), 'primary'),
    h('span', { class: 'muted small' }, ' moves the bag: its fall is always the same')));
  if ((data.moves || {})[e.id] && (data.moves[e.id] || {}).land) acts.push(button(mv && mv.lie ? 'Pick where the Pikmin path down ends…' : 'Pick where it lands…', () => pickLanding(e, ['lx', 'ly', 'lz'], mv && mv.lie ? 'the Pikmin path down' : 'the bag'), mv && mv.lie ? 'mini' : 'primary'));
  if (mv && mv.box) acts.push(button('Pick where it is pushed to…', () => pickLanding(e, ['px', 'py', 'pz', 'tax', 'tay', 'taz', 'tlx', 'tly', 'tlz'], 'the box', 0, mv.frameYaw || 0), 'primary'));
  if (f.valve) acts.push(button(/GValve/.test(e.cls || '') ? 'Connect to… (sprinkler)' : 'Connect to… (valve)', () => connectSame(e, 'valve', 'valve', /GValve/.test(e.cls || '') ? 'sprinkler' : 'valve',
    (t) => { const ok = /GValve/.test(e.cls || '') !== /GValve/.test(t.cls || ''); if (!ok) log('connect a valve with a sprinkler', 'warn'); return ok; })));
  // a gate of an on / off switch: open when the switch is ON (red gate) or OFF (blue gate, starts open) - the game does it with these two gate types
  if (/GTriggerDoorSwitch(Red|Blue)_C$/.test(e.cls || '')) {
    const pkg = e.cls.split('.')[0].replace(/GTriggerDoorSwitch(Red|Blue)$/, ''), on = pkg + 'GTriggerDoorSwitchRed.GTriggerDoorSwitchRed_C', off = pkg + 'GTriggerDoorSwitchBlue.GTriggerDoorSwitchBlue_C';
    const cur = /Red_C$/.test(e.cls) ? 'on' : 'off';
    acts.push(picPicker('Opens when the switch is', [{ value: 'on', label: 'ON', glyph: '' }, { value: 'off', label: 'OFF (starts open)', glyph: '' }], cur, (v) => {
      if (v === cur) return;
      const before = e.cls, after = v === 'on' ? on : off;
      const apply = (c) => { e.cls = c; (e.props ||= {})._clsSwapped = true; const it = window.P4.V1.findItem(c); if (it) e.name = it.name; C().ents.remove(e.id); C().ents.add(e); markDirty('json'); emit('entity-edited'); setSelection([e.id]); };
      pushUndo({ label: 'gate opens on ' + v, undo: () => apply(before), redo: () => apply(after) });
      apply(after); log(e.name + ': opens when the switch is ' + v.toUpperCase(), 'ok');
    }));
  }
  if (f.warp) acts.push(button('Connect tunnel end…', () => connectSame(e, 'warp', 'warp', 'other tunnel end')));
  // 2026-12-05 (user: "add in the connection that I can manually add and remove every connection. Remove the opens when setting ... Also remove
  // the Put it over button"): what the opener waits for is listed above with a remove button each; Add… picks another one
  if (/NavMeshTriggerClear/.test(e.cls)) acts.push(h('div', { class: 'row' }, button('Add… (click what it waits for)', () => putOver(e), 'mini primary')));
  if (/NavMeshTriggerLinkForSplash/.test(e.cls)) acts.push(button('Connect to… (the object that opens it)', () => connectOpener(e)));
  if (f.px) {                // paper bag: how far the Pikmin push it (keeps the direction; turn the bag for another direction)
    const len = Math.hypot(+f.px.value || 0, +f.py.value || 0);
    const inp = h('input', { type: 'number', step: '10', min: '0', value: Math.round(len), style: { width: '80px' }, onchange: (ev) => {
      const nl = Math.max(0, +ev.target.value || 0), k = len > 0 ? nl / len : 0;
      if (len === 0) { log('this bag has no push direction to scale', 'warn'); return; }
      setField(e, f.px, +(f.px.value * k).toFixed(2), 'push distance'); setField(e, f.py, +(f.py.value * k).toFixed(2), 'push distance');
      for (const r of ['tax', 'tay', 'tlx', 'tly']) if (f[r]) setField(e, f[r], +(f[r === 'tax' || r === 'tlx' ? 'px' : 'py'].value * k).toFixed(2), 'push distance');   // a box: its line stays straight
      emit('entity-edited'); log(e.name + ': pushed ' + (nl / 100).toFixed(1) + ' m', 'ok');
    } });
    acts.push(h('div', { class: 'row' }, h('label', {}, 'Push distance (cm)'), inp));
    acts.push(pushNumRow(e));
  } else if (mv && mv.goal) {      // a paper bag: straight ahead by its type's distance, then over the ledge
    acts.push(pushNumRow(e, 'pushDist'), pushNumRow(e));
  }
  if (f.secs && (data.walls || {})[e.id]) {        // S88: climbing wall: its height is the number of sections the Pikmin build (game: 1 to 7)
    const w = data.walls[e.id], n0 = (e.props && e.props._wallN) || w.n || +f.secs.value || 1;
    const inp = h('input', { type: 'number', step: '1', min: '1', max: '200', value: n0, style: { width: '70px' }, onchange: (ev) => {
      const n = Math.max(1, Math.min(200, Math.round(+ev.target.value || n0)));
      const snap = () => JSON.stringify({ b: e.props.blobEdits || [], n: e.props._wallN || 0 });
      const put = (v) => { const x = JSON.parse(v); e.props.blobEdits = x.b; if (x.n) e.props._wallN = x.n; else delete e.props._wallN; C().ents.remove(e.id); C().ents.add(e); markDirty('json'); later(); };
      (e.props ||= {}); const before = snap();
      e.props.blobEdits = (e.props.blobEdits || []).filter((x) => !(x.sec === f.secs.sec && x.part === f.secs.part && +x.off === f.secs.off)).concat([{ sec: f.secs.sec, part: f.secs.part, off: f.secs.off, type: f.secs.type, old: f.secs.old, value: n }]);
      e.props._wallN = n; const after = snap();
      pushUndo({ label: 'wall height', undo: () => put(before), redo: () => put(after) }); put(after);
      emit('entity-edited'); log(e.name + ': ' + n + ' section' + (n === 1 ? '' : 's') + ' high (' + ((40 * n + 37.5) / 100).toFixed(1) + ' m)', 'ok');
    } });
    const fit = w.topFloor != null ? Math.max(1, Math.ceil((w.topFloor - e.pos[2] - 50) / 40)) : null;
    acts.push(h('div', { class: 'row' }, h('label', {}, 'Shown as'), h('select', { onchange: (ev) => { S.builtBridges = ev.target.value === 'built'; C().ents.rebuildAll(); } },
      h('option', { value: 'built', selected: S.builtBridges !== false }, 'built (as the Pikmin make it)'), h('option', { value: 'unbuilt', selected: S.builtBridges === false }, 'not built yet (the clay pads)'))));
    acts.push(h('div', { class: 'row' }, h('label', {}, 'Height (sections)'), inp, h('span', { class: 'muted' }, ' = ' + ((40 * n0 + 37.5) / 100).toFixed(1) + ' m'),
      fit && fit !== n0 ? button('Fit to the cliff (' + fit + ')', () => { inp.value = fit; inp.onchange({ target: inp }); }, 'mini primary') : null),
      h('div', { class: 'hint' }, 'The Pikmin build this many sections (40 cm each) with raw material from the ship, then climb it. The build gives it the game\'s two paths (up and down) and its closed floor at the foot and on the top, as high as this.' +
        (w.topFloor != null ? (fit === n0 ? ' Its top meets the floor up there.' : ' The floor up there needs ' + fit + '.') : '')));
  }
  if (f.secs && (data.bridges || {})[e.id]) {      // clay bridge: its length is the number of sections the Pikmin build (game: 5 to 20)
    const n0 = (e.props && e.props._bridgeN) || data.bridges[e.id].n || +f.secs.value || 0;
    const inp = h('input', { type: 'number', step: '1', min: '2', max: '500', value: n0, style: { width: '70px' }, onchange: (ev) => {
      const n = Math.max(2, Math.min(500, Math.round(+ev.target.value || n0)));
      setField(e, f.secs, n, 'bridge length'); if (f.bey) setField(e, f.bey, 40 * n + 160, 'bridge length');
      if ((e.scale || [1, 1, 1]).some((v) => Math.abs(v - 1) > 0.01)) C().ents.setPose([e], (x) => { x.scale = [1, 1, 1]; }, 'bridge length');
      emit('entity-edited'); log(e.name + ': ' + n + ' sections (' + ((40 * n + 160) / 100).toFixed(1) + ' m)', 'ok');
    } });
    acts.push(h('div', { class: 'row' }, h('label', {}, 'Shown as'), h('select', { onchange: (ev) => { S.builtBridges = ev.target.value === 'built'; C().ents.rebuildAll(); } },
      h('option', { value: 'built', selected: S.builtBridges !== false }, 'built (as the Pikmin make it)'), h('option', { value: 'unbuilt', selected: S.builtBridges === false }, 'not built yet (the clay pads)'))));
    acts.push(h('div', { class: 'row' }, h('label', {}, 'Length (sections)'), inp, h('span', { class: 'muted' }, ' = ' + ((40 * n0 + 160) / 100).toFixed(1) + ' m')),
      h('div', { class: 'hint' }, 'The Pikmin build this many sections (40 cm each) with raw material from the ship. Or stretch the bridge with the size handle: it snaps to whole sections.'));
    // no snap / reach / height helpers here (user 2026-10-21: "remove this"): the bridge stays where you put it
    // slope (user 2026-10-20: "give me the slope bridge and make sure it works"): the game's own sloped bridges use roll (2.4 / 3.0 degrees) and its code
    // treats a bridge as nearly flat, so only that range: 3 degrees = 25 cm over 8 sections
    const L = 40 * n0 + 160, roll = -((e.tilt || [0, 0])[1] || 0),      // shown as + = far end higher (the editor's sideways tilt of a bridge runs the other way: Area003's game bridge, tilt -2.4 = rises)
     rise = (d) => Math.round(Math.sin(THREE.MathUtils.degToRad(d)) * L);
    const riseNow = () => { const g = C().ents.proxies.get(e.id), ax = U2V(0, 1, 0).sub(U2V(0, 0, 0)).normalize(); if (g) ax.applyQuaternion(g.quaternion); return Math.round(ax.z * L); };      // as drawn
    const sinp = h('span', { class: 'muted' }, '');
    const sl = h('input', { type: 'number', step: '0.5', value: roll, style: { width: '70px' }, onchange: (ev) => {
      const d = +ev.target.value || 0;
      C().ents.setPose([e], (x) => { x.tilt = [0, -d]; }, 'bridge slope'); emit('entity-edited');
      const r = riseNow(); log(e.name + ': slope ' + d + '° - the far end is ' + Math.abs(r) + ' cm ' + (r >= 0 ? 'higher' : 'lower') + ' than the start', 'ok');
    } });
    const r0 = riseNow(); sinp.textContent = Math.abs(roll) < 0.01 ? ' level' : ' far end ' + Math.abs(r0) + ' cm ' + (r0 >= 0 ? 'higher' : 'lower');
    acts.push(h('div', { class: 'row' }, h('label', {}, 'Slope (°)'), sl, sinp),
      h('div', { class: 'hint' }, '+ = the far end goes up. For comparison: the game\'s own sloped bridges use up to 3° (' + Math.abs(rise(3)) + ' cm over this length).'));
    const ub = e.props && e.props.underBlock;
    const cb = h('input', { type: 'checkbox', checked: !!ub, onchange: (ev) => {
      const before = JSON.stringify(e.props.underBlock || null);
      if (ev.target.checked) { const sp = underSpan(e); e.props.underBlock = sp || { y0: 0, y1: 0, gz: e.pos[2], none: true }; }
      else delete e.props.underBlock;
      const after = JSON.stringify(e.props.underBlock || null);
      const set = (v) => { const x = JSON.parse(v); if (x) e.props.underBlock = x; else delete e.props.underBlock; markDirty('json'); drawLines(); fillPanels(); };
      pushUndo({ label: 'under the bridge', undo: () => set(before), redo: () => set(after) });
      markDirty('json'); drawLines(); fillPanels();
      const u = e.props.underBlock; log(e.name + ': ' + (!u ? 'Pikmin may walk under it again' : u.none ? 'nowhere is it too low under it right now (checked again when it moves)' : 'the floor under it is closed for ' + ((u.y1 - u.y0) / 100).toFixed(1) + ' m (red)'), 'ok');
    } });
    acts.push(h('div', { class: 'row' }, h('label', {}, 'Keep Pikmin out from under it where it is low'), cb),
      h('div', { class: 'hint keep' }, ub ? (ub.none ? 'Nowhere is the gap under it less than 45 cm now - it is checked again when the bridge moves.' : 'Closed under it for ' + ((ub.y1 - ub.y0) / 100).toFixed(1) + ' m (red box): the gap there is less than 45 cm. The build adds a path blocker that nothing opens. Not tried in the game yet.')
        : 'Where the gap under the bridge is less than 45 cm, Pikmin could get stuck: tick to close that floor (a path blocker the build adds).'));
    // the Pikmin fetch the parts from the ship: can they walk from the base to the bridge's start? (the walk test, from the nearest landing spot)
    const out = h('div', { class: 'hint walkres' });
    acts.push(button('Can Pikmin walk here from the base?', async () => {
      const br = data.bridges[e.id], camps = S.project.entities.filter((x) => /\/G(Onyon|Pod)Camp\w*\./.test(x.cls || ''));
      if (!camps.length) { out.textContent = 'No base (Onion / pod landing spot) on this map'; return; }
      const near = camps.slice().sort((x, y) => Math.hypot(x.pos[0] - br.start[0], x.pos[1] - br.start[1]) - Math.hypot(y.pos[0] - br.start[0], y.pos[1] - br.start[1]))[0];
      out.textContent = 'reading the floor…';
      const r = await window.P4.V1.walkBetween(near.pos.slice(), br.start.slice());
      out.textContent = 'From ' + near.name + ': ' + r.text; log('bridge: from ' + near.name + ': ' + r.text, r.res.ok ? 'ok' : 'info');
    }), out);
  }
  if (f.level) {
    const maps = (S.maps || []).filter((m) => m.kind === 'cave' || m.kind === 'area');
    const cur = String(f.level.value);
    const V1 = window.P4.V1;              // a picture grid of the destinations (the game's photo of each area / cave floor)
    const mine = ownLevels();             // S74: the maps of your hack come first, under their own names
    const opts = [...new Set([...mine.map((o) => o.base), cur, ...maps.map((m) => m.id.split('/').pop())])].map((b) => { const m = maps.find((x) => x.id.split('/').pop() === b), o = mine.find((x) => x.base === b);
      return { value: b, label: o ? o.label + (o.isNew ? '' : ' (your map)') : m ? V1.mapName(m.id) : b, sub: o ? (o.isNew ? o.what + ' · ' + b : 'in place of ' + (m ? V1.mapName(m.id) : b) + ': ' + b) : b, img: o && o.isNew ? null : V1.mapPic(b), glyph: o && o.isNew ? '◆' : '', wide: true }; });
    acts.push(picPicker('Leads to', opts, cur, (v) => {
      if (v === cur) return;
      setField(e, f.level, v, 'leads to');
      if (f.arrive && +f.arrive.value !== 0) setField(e, f.arrive, 0, 'arrive at');     // another level: its points differ - the start of that level until one is picked
      log(e.name + ' now leads to ' + (opts.find((o) => o.value === v) || {}).label, 'ok'); emit('entity-edited'); }));
    if (mine.some((o) => o.isNew)) acts.push(h('div', { class: 'hint' }, 'Your new levels are at the top. A warp you change here wins over the game\'s: in the game it leads where you set it.'));
    if (f.arrive) {                       // which portal of the destination you come out of ("Arrives at portal id" = its "Portal number")
      const arr = h('select', { onchange: (ev) => { setField(e, f.arrive, +ev.target.value, 'arrive at'); log(e.name + ': you come out at ' + ev.target.selectedOptions[0].textContent, 'ok'); emit('entity-edited'); } },
        h('option', { value: f.arrive.value }, 'portal ' + f.arrive.value + ' (loading…)'));
      fetch('/api/portals?level=' + encodeURIComponent(cur) + '&project=' + encodeURIComponent(S.name || '')).then((r) => r.json()).then((L) => {
        if (!Array.isArray(L) || !L.length) { arr.replaceChildren(h('option', { value: f.arrive.value }, mine.some((o) => o.base === cur) ? 'the start of your level' : 'the start of that level')); return; }
        // 0 = the start of the level (the game's own entrances mostly use it: Serene Shores' caves); it is no portal of that map, so it was shown as
        // 'portal 0 (not in that map)' (user 2026-12-02: "it cant find the right point")
        const opts = [h('option', { value: 0, selected: +f.arrive.value === 0 }, 'the start of the level (where the ship lands)'),
          ...L.filter((p) => +p.number !== 0).map((p) => h('option', { value: p.number, selected: +p.number === +f.arrive.value }, '#' + p.number + ' ' + (p.type || p.name) + (p.leadsTo ? ' - goes to ' + nameOf(p.leadsTo) : '')))];
        if (+f.arrive.value !== 0 && !L.some((p) => +p.number === +f.arrive.value)) opts.push(h('option', { value: f.arrive.value, selected: true }, 'portal ' + f.arrive.value + ' (not in that map)'));
        arr.replaceChildren(...opts);
      }).catch(() => {});
      acts.push(h('div', { class: 'row' }, h('label', {}, 'You come out at'), arr));
    }
    if (f.portalno) {                     // S73/S74: its own portal number; a new one that shares a number gets a free one in the build (and its 'enter?' spot moves with it)
      const n = +f.portalno.value, fresh = !(e.props && e.props._source) || isCopyEnt(e);
      const twin = fresh && S.project.entities.find((x) => x !== e && data.fields[x.id] && data.fields[x.id].portalno && +data.fields[x.id].portalno.value === n);
      if (twin) acts.push(h('div', { class: 'hint keep portalno' }, 'Portal number ' + n + ' is also used by ' + twin.name + ': the build gives this one its own number.'));
    }
  }
  { const m = materialOf(e); if (m) rows.push(nameRow('info', 'i', 'Needs ' + m.need + ' raw material' + (m.put ? ' (' + m.put + ' of ' + m.total + ' already put in)' : '') + ': ' + m.how)); }
  if (f.unlit) {                                     // bonfire altar: starts lit or not
    const lit = altarLit(e);
    rows.push(nameRow(lit ? 'ok' : 'info', lit ? '›' : 'i', lit ? 'Starts lit: its fire burns from the start' : 'Starts unlit: the Pikmin light it (bring fire to it)'));
    acts.push(h('div', { class: 'row' }, button(lit ? 'Make it start unlit' : 'Make it start lit', () => setAltarLit(e, !lit), 'mini primary')));
  }
  stuckRows(e, rows, acts, needs);
  wraithRows(e, rows, acts);
  { const u = upPortalOf(e); if (u) rows.push(nameRow('info', 'i', 'This is the way back UP to ' + (u.floor ? 'floor ' + u.floor + ' (' + u.level + ')' : u.level || 'the floor above') + ', at the landing spot under the pod (the game\'s portal type 3). The hole down to the next floor is the other one (type 4).')); }
  if (!(wraithOf(e) || {}).walk || wraithOf(e).walk !== 4) pathRows(e, f, rows, acts, needs);       // a chasing Waterwraith has no path to show
  packRows(e, rows, acts, needs);
  if (!rows.length && !acts.length && !needs.length) { root.replaceChildren(); return; }
  root.replaceChildren(section('Connections'), ...(needs.length ? [h('div', { class: 'muted small' }, 'Partners'), ...needs] : []), ...rows, ...acts.filter(Boolean),
    rows.length || acts.length ? h('div', { class: 'hint' }, 'Lines in the view: yellow = switch, purple = tunnel, green = path opens, orange = where a bag is pushed. View ▸ Show connections.') : null);
}
