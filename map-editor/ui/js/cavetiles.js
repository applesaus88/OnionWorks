// Cave tiles (user 2026-11-16: "make those cave tiles so we can easily build new caves with those tiles. Also make it so they always connect when
// placed on a grid"). The game's own cave kit (backend/cavetiles.py) on the game's grid: 275 cm cells (cell middles on multiples of 275, tile
// corners on odd multiples of 137.5), floors in 25 cm steps, turns of 90. A tile being placed turns and slides itself so the most doors meet;
// a door that meets another is green, an open one red. Corridor brush: drag over cells, the right straight / corner / T / crossing / dead end
// pieces are picked. Decorate: moss, dirt, stones, plants, mushrooms and pebbles scattered the way the game's own caves have them.
import * as THREE from 'three';
import { S, on, emit, markDirty, setSelection, pushUndo, mergeUndo, undoList, undo } from './state.js';
import { h, log, button, section, checkbox } from './util.js';
import { U2V } from './viewport.js';
import * as V1 from './v1.js';
import * as FAV from './favorites.js';
import { revealHidden } from './reveal.js';

const CELL = 275, HALF = 137.5;
const DIRV = { 0: [1, 0], 90: [0, 1], 180: [-1, 0], 270: [0, -1] };
let C = null;
const CT = { theme: 'Soil', themes: null, kits: {}, sel: null, decorSel: null, mode: 'tile', yaw: 0, forceYaw: false, level: 0, auto: true, cutGround: true, showDoors: true,
  brush: { r: 150, n: 4, groups: ['Moss', 'Dirt', 'Stones', 'Pebbles'] }, cand: null, path: null, stroke: null };
export const tilesState = CT;
let panelRoot = null, ghost = null, ghostKey = '', marks = null, doorsGroup = null, doorCache = null, gridLines = null, gridAt = '';
let hoverKey = '', reveal = null, building = false;
// every random choice of this file goes through rnd: the random cave generator seeds it, so one seed always gives the same cave
let rnd = Math.random;
function seeded(text) {
  let h = 1779033703 ^ text.length; for (let i = 0; i < text.length; i++) { h = Math.imul(h ^ text.charCodeAt(i), 3432918353); h = (h << 13) | (h >>> 19); }
  let a = h >>> 0;
  return () => { a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
export const roomStats = { tried: {}, why: {}, placed: {} };          // why big rooms were not placed (a test reads it)
const tileByPkg = new Map();      // kit tiles of the loaded themes (their rock 'reach')          // corridor brush: the cell under the mouse; the stroke being laid out piece by piece
const SPOTS = new Map();          // tile package -> floor spots (backend cavetiles.spots), for the automatic decorations
const ST = () => (S.project.settings ||= {});
export const isBuilder = () => !!(S.project && (S.project.settings || {}).caveBuilder);

const ny = (a) => ((Math.round(a / 90) * 90) % 360 + 360) % 360;
const rot = (x, y, deg) => { const a = deg * Math.PI / 180, c = Math.cos(a), s = Math.sin(a); return [x * c - y * s, x * s + y * c]; };
const cellKey = (kx, ky) => kx + ',' + ky;
const themeOf = (e) => (e.props && e.props.tile && e.props.tile.theme) || ((e.modulePkg || '').match(/\/Type\/([^/]+)\//) || [])[1] || CT.theme;
const isTile = (e) => e.kind === 'module' && e.props && e.props.tile && !['DC', 'RX', 'RF', 'BG'].includes(e.props.tile.kind);

export function initCaveTiles(ctx) {
  C = ctx;
  on('entities-changed', () => { doorCache = null; drawDoors(); syncHoles(); refreshCheck(); refreshStartEnd(); });
  on('selection', () => refreshStartEnd());
  on('project-opened', () => {
    doorCache = null; drawDoors(); refreshCheck();
    if (S.project && S.project.entities.some(isTile)) preloadKits().then(() => refreshCheck()).catch(() => {});      // the rock walls of the rooms (kit 'reach')
    if (S.project && ST().tileTheme) CT.theme = ST().tileTheme;
    CT.rooms = false;
    builderView();
    if (isBuilder() && !S.project.entities.length) setTimeout(() => starterCave(), 300);
  });
  C.vp.onFrame.push(() => drawGrid());
}

// ---------------------------------------------------------------- Cave builder: the plane has no edge (a grid that follows the camera), no
// map border, the Cave tiles tab open
function builderView() {
  if (!C) return;
  if (C.tv && C.tv.boundsLine) C.tv.boundsLine.visible = !isBuilder();
  if (!isBuilder()) { if (gridLines) { C.vp.helpers.remove(gridLines); gridLines.geometry.dispose(); gridLines = null; gridAt = ''; } return; }
  if (C.showLeft) C.showLeft('Cave tiles');
}
// (user 2026-12-06 "in cave this is the terrain editor ... it should display the rooms and the grid where we can place the rooms on"): the toolbar's
// Terrain button in any cave level opens the Cave tiles tab (the rooms) and shows the cave grid while that tool is on
export const roomsShown = () => isBuilder() || (!!CT.rooms && caveLevel());
export function openCaveRooms() {
  CT.rooms = true; if (CT.mode !== 'tile' && CT.mode !== 'corridor') CT.mode = 'tile'; gridAt = '';
  if (C.showLeft) C.showLeft('Cave tiles');
  use();
}
function drawGrid() {
  if (!isBuilder() && !(CT.rooms && caveLevel() && S.tool === 'tiles')) { if (gridLines) { C.vp.helpers.remove(gridLines); gridLines.geometry.dispose(); gridLines = null; gridAt = ''; } return; }
  if (isBuilder() && C.vp.scene.background && C.vp.scene.background.getHexString() !== '14171c') C.vp.scene.background.set('#14171c');   // a cave: dark around the tiles (the next project's lighting sets its own sky again)
  const t = C.vp.controls.target, R = 40, kx = Math.round(t.x / CELL), ky = Math.round(-t.y / CELL), key = kx + ',' + ky + ',' + CT.level;
  if (key === gridAt && gridLines) return;
  gridAt = key;
  if (gridLines) { C.vp.helpers.remove(gridLines); gridLines.geometry.dispose(); }
  const pts = [], z = CT.level + 1;
  for (let i = -R; i <= R; i++) {          // lines on the tiles' edges (odd multiples of 137.5)
    const a = (kx + i) * CELL + HALF, b = (ky + i) * CELL + HALF;
    pts.push(a, -((ky - R) * CELL + HALF), z, a, -((ky + R) * CELL + HALF), z, (kx - R) * CELL + HALF, -b, z, (kx + R) * CELL + HALF, -b, z);
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
  gridLines = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: '#9fb4c8', transparent: true, opacity: 0.22, depthWrite: false }));
  gridLines.renderOrder = 2; gridLines.raycast = () => {}; gridLines.name = 'tile-grid';
  C.vp.helpers.add(gridLines);
}
// a new Cave builder level: a first room, the base (pod, cave exit, landing spot) and the Captain start in it
export async function starterCave() {
  if (!S.project || S.project.entities.some((e) => e.kind === 'module')) return;
  const kit = await kitOf(CT.theme);
  const room = kit.tiles.filter((t) => t.kind === 'RM' && t.W === 3 && t.H === 3 && t.conns.length >= 2).sort((a, b) => b.conns.length - a.conns.length)[0] || kit.tiles.find((t) => t.kind === 'RM' && t.conns.length);
  if (!room) return;
  // the base on the room's walkable floor (its game collision, away from walls) nearest the middle; no decorations under it
  const ev = bestFit(room, 0, 0), en = tileEntity(room, ev.pos, ev.yaw, CT.theme);
  await ensureSpots([room.pkg]);
  const [a, b2, c, d] = rectOf(room, ev.yaw), mx = ev.pos[0] + (a + b2) / 2, my = ev.pos[1] + (c + d) / 2;
  const world2 = (sp) => { const [x, y] = rot(sp[0], sp[1], ev.yaw); return [ev.pos[0] + x, ev.pos[1] + y, ev.pos[2] + sp[2]]; };
  const spot = (SPOTS.get(room.pkg) || []).map(world2).sort((p, q) => Math.hypot(p[0] - mx, p[1] - my) - Math.hypot(q[0] - mx, q[1] - my))[0] || [mx, my, ev.pos[2]];
  const deco = await autoDecor(en, room, CT.theme, [[spot[0], spot[1], 260], [spot[0] + 250, spot[1], 120]]);
  C.ents.addEntities([en, ...deco], 'starting room');
  const base = V1.BASE_ITEMS.find((b) => b.kit === 'cave');
  if (base) V1.placeKit(base, spot[0], spot[1], spot[2], 0);
  CT.sel = null; if (panelRoot) renderPanel();
  log('Cave builder: a first room with the base (pod, cave exit, landing spot) and the Captain start. Pick a tile on the left and click next to a door.', 'ok');
}

// ---------------------------------------------------------------- start and end (user 2026-11-17: "let the starting room be any kind of room ...
// a button to place the end vent in a specific room"). Start = the base (pod, landing spot, the cave exit while it is not the end) + the Captain
// start; end = the hole to the next floor (GDownPortal), or on a cave's last floor the way out (GDungeonExit) - the game's own floors do that
const BASE_RE = /\/G(Pod|PodCampCave\d*)\./, END_RE = { hole: /\/GDownPortal\./, exit: /\/GDungeonExit\./ };
const entById = (id) => S.project && S.project.entities.find((e) => e.id === id);
const selRoom = () => (S.selection || []).map(entById).find((e) => e && isTile(e));
const near = (a, b, r) => Math.hypot(a.pos[0] - b.pos[0], a.pos[1] - b.pos[1]) < r;
const roomOf = (e) => { if (!e) return null; const k = cellKey(...cellOf(e.pos)), o = (world().cells.get(k) || []).sort((a, b) => Math.abs(a.z - e.pos[2]) - Math.abs(b.z - e.pos[2]))[0]; return o ? entById(o.id) : null; };
function startParts() {
  const E = S.project ? S.project.entities : [], pod = E.find((e) => /\/GPod\./.test(e.cls || '')) || E.find((e) => BASE_RE.test(e.cls || ''));
  if (!pod) return { pod: null, list: [] };
  const list = E.filter((e) => (BASE_RE.test(e.cls || '') || END_RE.exit.test(e.cls || '')) && near(e, pod, 300));
  const cap = E.find((e) => e.marker === 'player_start'); if (cap) list.push(cap);
  return { pod, list };
}
let caveFloors = null;
async function endKind() {
  if (ST().caveEnd) return ST().caveEnd;
  caveFloors ||= await fetch('/api/caves').then((r) => r.json()).catch(() => []);
  const m = S.project && S.project.slot && S.project.slot.map;
  for (const c of caveFloors || []) { const i = (c.floors || []).findIndex((f) => f.map === m); if (i >= 0) return i < c.floors.length - 1 ? 'hole' : 'exit'; }
  return 'hole';
}
function endEntity(kind) {
  const { pod } = startParts();
  return (S.project ? S.project.entities : []).find((e) => END_RE[kind].test(e.cls || '') && !(kind === 'exit' && pod && near(e, pod, 300)));
}
// the best free spot in a room: its walkable floor (game collision, away from walls) with the most room around, near the middle, away from `avoid`
async function roomSpot(room, need, avoid = []) {
  const t = tileByPkg.get(room.modulePkg) || { W: room.props.tile.W, H: room.props.tile.H };
  await ensureSpots([room.modulePkg]);
  const yaw = room.yaw || 0, [a, b, c, d] = rectOf(t, yaw), mx = room.pos[0] + (a + b) / 2, my = room.pos[1] + (c + d) / 2;
  const L = (SPOTS.get(room.modulePkg) || []).map((sp) => { const [x, y] = rot(sp[0], sp[1], yaw); return [room.pos[0] + x, room.pos[1] + y, room.pos[2] + sp[2], sp[3] || 0]; })
    .filter((p) => avoid.every((q) => Math.hypot(p[0] - q[0], p[1] - q[1]) > 500));
  const fits = L.filter((p) => p[3] >= need), pool = fits.length ? fits : L;
  pool.sort((p, q) => (Math.hypot(p[0] - mx, p[1] - my) - Math.min(p[3], 400) * 2) - (Math.hypot(q[0] - mx, q[1] - my) - Math.min(q[3], 400) * 2));
  return pool[0] ? { p: pool[0].slice(0, 3), roomy: fits.length > 0 } : { p: [mx, my, room.pos[2]], roomy: false };
}
// the room's own decorations around a spot go (one undo step with the move)
function clearDecorAt(room, p, r) {
  const gone = S.project.entities.filter((e) => e.props && e.props.tile && e.props.tile.on === room.id && Math.hypot(e.pos[0] - p[0], e.pos[1] - p[1]) < r);
  if (gone.length) commit([], gone, 'make room'); return gone.length ? 1 : 0;
}
export async function startInRoom(id) {
  const room = entById(id); if (!room || !isTile(room)) { log('click a room first (any size or theme), then Start in this room', 'warn'); return null; }
  await preloadKits();
  const end = endEntity(await endKind()), sp = await roomSpot(room, 150, end && roomOf(end) === room ? [end.pos] : []), p = sp.p;
  let steps = clearDecorAt(room, p, 300);
  const { pod, list } = startParts();
  if (pod) {
    const dx = p[0] - pod.pos[0], dy = p[1] - pod.pos[1], cap = list.find((e) => e.marker === 'player_start');
    const capAt = cap ? (await roomSpot(room, 60, [])) : null;
    // the Captain stands in front of the base, on the room floor: the spot nearest 2.5 m from the base toward the room's middle
    let cp = null;
    if (cap) { await ensureSpots([room.modulePkg]); const yaw = room.yaw || 0; const L = (SPOTS.get(room.modulePkg) || []).map((s2) => { const [x, y] = rot(s2[0], s2[1], yaw); return [room.pos[0] + x, room.pos[1] + y, room.pos[2] + s2[2], s2[3] || 0]; }).filter((q) => q[3] >= 60);
      // (2026-11-24 user: "the start sits slightly under the floor so oatchi spawned under the floor and died" - the Captain stood 1.15 m from a 34 cm
      // raised plate; Oatchi appears beside the Captain): 2 m of clear, level floor around the Captain when the room has it
      const L2 = L.filter((q) => q[3] >= 200); if (L2.length) L.splice(0, L.length, ...L2);
      cp = L.sort((u, v) => Math.abs(Math.hypot(u[0] - p[0], u[1] - p[1]) - 250) - Math.abs(Math.hypot(v[0] - p[0], v[1] - p[1]) - 250))[0] || (capAt && capAt.p); }
    C.ents.setPose(list, (e) => { if (e === cap && cp) e.pos = [+cp[0].toFixed(1), +cp[1].toFixed(1), +cp[2].toFixed(1)]; else e.pos = [+(e.pos[0] + dx).toFixed(1), +(e.pos[1] + dy).toFixed(1), +p[2].toFixed(1)]; }, 'start in ' + room.name);
    steps++;
  } else {
    const base = V1.BASE_ITEMS.find((b) => b.kit === 'cave'); if (base) { V1.placeKit(base, p[0], p[1], p[2], 0); steps++; }
  }
  if (steps > 1) mergeUndo(steps, 'start in ' + room.name);
  setSelection([room.id]);
  log('the start (base and Captain) is now in ' + room.name + (sp.roomy ? '' : ' - this room is tight: check the base is not in a wall'), sp.roomy ? 'ok' : 'warn');
  return p;
}
export async function endInRoom(id, kind) {
  const room = entById(id); if (!room || !isTile(room)) { log('click a room first, then End in this room', 'warn'); return null; }
  await preloadKits();
  kind ||= await endKind();
  const { pod } = startParts(), sp = await roomSpot(room, 100, pod && roomOf(pod) === room ? [pod.pos] : []), p = sp.p;
  let steps = clearDecorAt(room, p, 220);
  let end = endEntity(kind);
  if (!end && kind === 'exit' && pod) end = S.project.entities.find((e) => END_RE.exit.test(e.cls || '') && near(e, pod, 300));      // the base's own exit becomes the end
  const name = kind === 'hole' ? 'the hole to the next floor' : 'the way out of the cave';
  if (end) { C.ents.setPose([end], (e) => { e.pos = p.map((v) => +v.toFixed(1)); }, 'end in ' + room.name); steps++; }
  else {
    const it = V1.LIB.items.find((i) => i.short === (kind === 'hole' ? 'GDownPortal' : 'GDungeonExit'));
    if (!it) { log(name + ' is not in the object list', 'warn'); return null; }
    const en = V1.makeEntity(it, p[0], p[1]); en.pos[2] = +p[2].toFixed(1); C.ents.addEntities([en], 'end in ' + room.name); steps++;
  }
  if (steps > 1) mergeUndo(steps, 'end in ' + room.name);
  setSelection([room.id]);
  log(name + ' is now in ' + room.name + (sp.roomy ? '' : ' - this room is tight: check it is not in a wall'), sp.roomy ? 'ok' : 'warn');
  return p;
}
function refreshStartEnd() { const el = document.getElementById('ct-startend'); if (el) el.replaceChildren(...startEndRows()); }
function startEndRows() {
  if (!S.project) return [];
  const { pod } = startParts(), room = selRoom(), kind = ST().caveEnd || CT.endGuess || 'hole';
  if (!ST().caveEnd && !CT.endGuess) endKind().then((k) => { CT.endGuess = k; refreshStartEnd(); });
  const end = endEntity(kind), sr = roomOf(pod), er = roomOf(end), nm = (e) => (e ? e.name.replace(/ \(\d+ doors?\)$/, '') : '');
  return [h('div', { class: 'small' }, 'Start: ' + (pod ? (sr ? 'in ' + nm(sr) : 'not in a room') : 'none yet')),
    h('div', { class: 'small' }, 'End: ' + (end ? (er ? 'in ' + nm(er) : 'not in a room') : 'none yet')),
    h('div', { class: 'row' }, h('label', {}, 'The end is'), h('select', { onchange: (e) => { ST().caveEnd = e.target.value; markDirty('json'); refreshStartEnd(); } },
      h('option', { value: 'hole', selected: kind === 'hole' }, 'the hole to the next floor'), h('option', { value: 'exit', selected: kind === 'exit' }, 'the way out (last floor)'))),
    h('div', { class: 'row' }, h('button', { disabled: !room, title: room ? 'move the base and the Captain start into ' + room.name : 'click a room in the view first', onclick: () => startInRoom(room.id) }, 'Start in this room'),
      h('button', { disabled: !room, title: room ? 'put the end into ' + room.name : 'click a room in the view first', onclick: () => endInRoom(room.id, kind) }, 'End in this room')),
    h('div', { class: 'hint' }, room ? 'Selected: ' + room.name + '. Any room works, of any size or theme.' : 'Click any room in the view (Select tool), then press a button. Any room works, of any size or theme.')];
}

async function loadThemes() { if (!CT.themes) CT.themes = await fetch('/api/cavetiles/themes').then((r) => r.json()).catch(() => []); return CT.themes; }
async function kitOf(theme) {
  // (user 2026-12-05 "loading decoration for every theme is stuck"): a theme that does not answer within 40 s gives up, and a failed one is not kept,
  // so the next try asks again (a rejected answer stayed in CT.kits for good)
  if (!CT.kits[theme]) {
    const sig = typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? AbortSignal.timeout(40000) : undefined;
    CT.kits[theme] = fetch('/api/cavetiles/kit?theme=' + encodeURIComponent(theme), { signal: sig }).then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then((k) => { if (!k || k.error) throw new Error((k && k.error) || 'no answer'); for (const t of k.tiles || []) tileByPkg.set(t.pkg, t); doorCache = null; return k; })
      .catch((err) => { delete CT.kits[theme]; throw err; });
  }
  return CT.kits[theme];
}

// ---------------------------------------------------------------- geometry of tiles and doors
function rectOf(t, yaw) {             // the turned footprint relative to the tile's origin: [minx, maxx, miny, maxy]
  const pts = [[0, 0], [t.W * CELL, 0], [0, -t.H * CELL], [t.W * CELL, -t.H * CELL]].map(([x, y]) => rot(x, y, yaw));
  return [Math.min(...pts.map((p) => p[0])), Math.max(...pts.map((p) => p[0])), Math.min(...pts.map((p) => p[1])), Math.max(...pts.map((p) => p[1]))];
}
function cellsOf(t, pos, yaw) {
  const [a, b, c, d] = rectOf(t, yaw), out = [];
  for (let kx = Math.ceil((pos[0] + a) / CELL - 0.01); kx * CELL < pos[0] + b - 1; kx++) for (let ky = Math.ceil((pos[1] + c) / CELL - 0.01); ky * CELL < pos[1] + d - 1; ky++) out.push(cellKey(kx, ky));
  return out;
}
// the cells a tile's look reaches over past its own grid (rock walls; backend cavetiles 'reach'): no other tile may lie there, at any height
function reachOf(t, pos, yaw) { return (t && t.reach || []).map(([i, j]) => { const [x, y] = rot((i + 0.5) * CELL, -(j + 0.5) * CELL, yaw); return cellKey(Math.round((pos[0] + x) / CELL), Math.round((pos[1] + y) / CELL)); }); }
function doorsOf(conns, pos, yaw) {
  return (conns || []).map((c) => { const [x, y] = rot(c[0], c[1], yaw); return { x: pos[0] + x, y: pos[1] + y, z: pos[2] + c[2], yaw: ny(c[3] + yaw) }; });
}
const connsOfEntity = (e) => (e.connectors || []).map((c) => [c.loc[0], c.loc[1], c.loc[2] || 0, c.yaw]);
const meets = (a, b) => Math.hypot(a.x - b.x, a.y - b.y) < 30 && Math.abs(a.z - b.z) < 30 && Math.abs(((a.yaw - b.yaw) % 360 + 360) % 360 - 180) < 5;
const outCell = (d) => { const v = DIRV[d.yaw]; return cellKey(Math.round((d.x + v[0] * HALF) / CELL), Math.round((d.y + v[1] * HALF) / CELL)); };

// every placed module's doors (met or open) + which cells the tiles cover
function world() {
  if (doorCache) return doorCache;
  const mods = (S.project ? S.project.entities : []).filter((e) => e.kind === 'module' && e.pos);
  const doors = [], cells = new Map(), reach = new Map();
  for (const e of mods) {
    for (const d of doorsOf(connsOfEntity(e), e.pos, e.yaw || 0)) doors.push(Object.assign(d, { id: e.id, met: false }));
    if (isTile(e)) for (const k of cellsOf(e.props.tile, e.pos, e.yaw || 0)) { if (!cells.has(k)) cells.set(k, []); cells.get(k).push({ id: e.id, z: e.pos[2] }); }
    if (isTile(e)) for (const k of reachOf(tileByPkg.get(e.modulePkg), e.pos, e.yaw || 0)) { if (!reach.has(k)) reach.set(k, []); reach.get(k).push({ id: e.id, z: e.pos[2] }); }
  }
  for (let i = 0; i < doors.length; i++) for (let j = i + 1; j < doors.length; j++) if (doors[i].id !== doors[j].id && meets(doors[i], doors[j])) { doors[i].met = doors[j].met = true; doors[i].to = doors[j].id; doors[j].to = doors[i].id; }
  // a bridge of the random cave joins the two doors at its ends (props.caveLink: the two door points), across the empty cells between them
  for (const b of (S.project ? S.project.entities : []).filter((e) => e.props && e.props.caveLink)) {
    const [pa, pb] = b.props.caveLink, at = (p) => doors.find((d) => !d.met && Math.hypot(d.x - p[0], d.y - p[1]) < 30 && Math.abs(d.z - p[2]) < 30);
    const da = at(pa), db = at(pb); if (!da || !db) continue;
    da.met = db.met = true; da.to = db.id; db.to = da.id; da.bridge = db.bridge = b.id;
  }
  doorCache = { mods, doors, cells, reach, tiles: mods.filter(isTile) };
  return doorCache;
}
// doors of the new tile that face another tile's door on the same spot at another height (they look joined but are not: user screenshot 20)
const doorMismatch = (W, doors, skip) => doors.filter((d) => W.doors.some((o) => o.id !== skip && Math.hypot(o.x - d.x, o.y - d.y) < 30 && Math.abs(o.z - d.z) >= 25 && ny(o.yaw - d.yaw) === 180)).length;
// cells of the new tile under another tile's rock, or its own rock over another tile
const rockClash = (W, t, cells, pos, yaw, skip) => cells.filter((k) => (W.reach.get(k) || []).some((o) => o.id !== skip)).length + reachOf(t, pos, yaw).filter((k) => (W.cells.get(k) || []).some((o) => o.id !== skip)).length;
const occupied = (W, key, z, skip) => (W.cells.get(key) || []).some((o) => o.id !== skip && Math.abs(o.z - z) < 150);

// how well tile t fits at pos / yaw: doors that meet, cells it shares with other tiles, doors that run into a wall
function evaluate(t, yaw, pos, cursor) {
  const W = world(), cells = cellsOf(t, pos, yaw), doors = doorsOf(t.conns, pos, yaw);
  let matches = 0, blocked = 0;
  for (const d of doors) {
    if (W.doors.some((o) => !o.met && meets(d, o))) { d.state = 'meet'; matches++; }
    else if (occupied(W, outCell(d), d.z)) { d.state = 'blocked'; blocked++; }
    else d.state = 'open';
  }
  const overlap = cells.filter((k) => occupied(W, k, pos[2])).length + (t.kind === 'RX' ? 0 : rockClash(W, t, cells, pos, yaw) + doorMismatch(W, doors));
  const [a, b, c, dd] = rectOf(t, yaw), cx = pos[0] + (a + b) / 2, cy = pos[1] + (c + dd) / 2;
  const dist = cursor ? Math.hypot(cx - cursor[0], cy - cursor[1]) / CELL : 0;
  return { t, yaw, pos, cells, doors, matches, blocked, overlap, score: matches * 10 - overlap * 100 - blocked * 2 - dist * 3 };
}
function gridPos(t, yaw, x, y, z) {
  const [a, b, c, d] = rectOf(t, yaw);
  const mx = Math.round((x - (b - a) / 2 - HALF) / CELL) * CELL + HALF, my = Math.round((y - (d - c) / 2 - HALF) / CELL) * CELL + HALF;
  return [mx - a, my - c, z];
}
// a slid tile stays on the grid: its corner on the 137.5 cm lines when it is within 20 cm (a door a little off in the game files - Metal corner
// slopes 130 cm - made every next piece slide further off the grid, user 2026-11-17 "sometimes the pieces don't seem to fit")
function onGrid(t, yaw, pos) {
  const [a, , c] = rectOf(t, yaw), g = (v) => { const s = Math.round((v - HALF) / CELL) * CELL + HALF; return Math.abs(s - v) <= 20 ? s : v; };
  return [g(pos[0] + a) - a, g(pos[1] + c) - c, pos[2]];
}
// the best spot for tile t near the cursor: on the grid, or slid so one of its doors lands exactly on a free door nearby (height too: slopes chain)
function bestFit(t, x, y) {
  const W = world(), yaws = CT.forceYaw ? [ny(CT.yaw)] : [0, 90, 180, 270].map((k) => ny(CT.yaw + k));
  const cands = [];
  for (const yaw of yaws) {
    cands.push(evaluate(t, yaw, gridPos(t, yaw, x, y, CT.level), [x, y]));
    if (!CT.auto) continue;
    for (const f of W.doors) {
      if (f.met || Math.hypot(f.x - x, f.y - y) > 300 + Math.max(t.W, t.H) * CELL / 2) continue;
      for (const c of t.conns) {
        if (ny(c[3] + yaw) !== ny(f.yaw + 180)) continue;
        const [dx, dy] = rot(c[0], c[1], yaw);
        cands.push(evaluate(t, yaw, onGrid(t, yaw, [f.x - dx, f.y - dy, Math.round((f.z - c[2]) / 25) * 25]), [x, y]));
      }
    }
    if (t.kind === 'RX') {                 // a room's add-on goes exactly onto its room
      const base = t.name.replace(/_[A-Za-z][A-Za-z0-9]*$/, '');
      for (const e of W.tiles) if ((e.modulePkg || '').endsWith('/' + base)) { const ev = evaluate(t, ny(e.yaw || 0), e.pos.slice(), [x, y]); ev.score += 1000; cands.push(ev); }
    }
  }
  cands.sort((p, q) => q.score - p.score);
  return cands[0];
}

// ---------------------------------------------------------------- the 3D view: ghost of the tile being placed, door marks
function F() { return new THREE.Matrix4().makeScale(1, -1, 1); }
async function buildGhost(item) {
  const key = item ? item.pkg : '';
  if (key === ghostKey && ghost) return;
  clearGhost(); ghostKey = key; if (!item) return;
  ghost = new THREE.Group(); ghost.userData.tileGhost = true; C.vp.helpers.add(ghost);
  const mat = new THREE.MeshBasicMaterial({ color: '#7fd3ff', transparent: true, opacity: 0.35, depthWrite: false, side: THREE.DoubleSide });
  if (item.mode === 'prop') {
    try { const geo = await C.ents.modelGeo(item.pkg); if (ghostKey === key && ghost) { const m = new THREE.Mesh(geo, mat); m.raycast = () => {}; ghost.add(m); } } catch (e) { /* no preview */ }
    return;
  }
  const seen = (item.parts || []).some((p) => p.kind === 'visual');
  for (const p of (item.parts || [])) {
    if (seen ? p.kind !== 'visual' : !/_G$/.test(p.mesh)) continue;
    try {
      const geo = await C.ents.modelGeo(p.mesh); if (ghostKey !== key || !ghost) return;
      const m = new THREE.Mesh(geo, mat); m.matrixAutoUpdate = false; m.matrix.copy(F().multiply(new THREE.Matrix4().set(...p.m)).multiply(F())); m.raycast = () => {}; m.renderOrder = 20; ghost.add(m);
    } catch (e) { /* not convertible */ }
  }
}
function clearGhost() { if (ghost) { C.vp.helpers.remove(ghost); ghost = null; } ghostKey = ''; clearMarks(); }
// the carry map overlay: green = tiles whose treasures can be carried home, red = tiles cut off from home, red post = the climb that cuts it (no warp),
// cyan line = a carry-warp pair
let carryG = null;
export function showCarry(on = true) {
  if (carryG) { C.vp.helpers.remove(carryG); carryG.traverse((o) => { if (o.geometry) o.geometry.dispose(); }); carryG = null; }
  if (!on) return 0;
  const K = CT.carry; if (!K || !S.project) { log('build the cave first: the carry map is made with the creatures and treasures', 'warn'); return 0; }
  const home = new Set(K.home), W = world(); carryG = new THREE.Group(); carryG.name = 'carry map';
  const mat = (c, o) => new THREE.MeshBasicMaterial({ color: c, transparent: true, opacity: o, depthTest: false, side: THREE.DoubleSide });
  const mH = mat('#4cd964', 0.28), mN = mat('#ff4d4d', 0.34), mC = mat('#ff2020', 0.95);
  let nH = 0, nN = 0;
  for (const e of W.tiles) {
    const t = tileByPkg.get(e.modulePkg); if (!t || e.props.parking) continue;
    const [a, b, c, d] = rectOf(t, e.yaw || 0), w = b - a - 30, hgt = d - c - 30; if (w <= 0 || hgt <= 0) continue;
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, hgt), home.has(e.id) ? mH : mN); m.position.copy(U2V(e.pos[0] + (a + b) / 2, e.pos[1] + (c + d) / 2, e.pos[2] + 14)); carryG.add(m);
    if (home.has(e.id)) nH++; else nN++;
  }
  for (const [, , bid] of K.cut) {
    const b = S.project.entities.find((x) => x.id === bid); if (!b) continue;
    const post = new THREE.Mesh(new THREE.CylinderGeometry(40, 40, 700, 12), mC); post.rotation.x = Math.PI / 2; post.position.copy(U2V(b.pos[0], b.pos[1], b.pos[2] + 350)); carryG.add(post);
  }
  const byId = new Map(); for (const [id, p] of K.warps) { if (!byId.has(id)) byId.set(id, []); byId.get(id).push(p); }
  for (const ps of byId.values()) if (ps.length === 2) carryG.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(ps.map((p) => U2V(p[0], p[1], p[2] + 60))), new THREE.LineBasicMaterial({ color: '#33e0ff', depthTest: false })));
  carryG.traverse((o) => { o.renderOrder = 37; o.raycast = () => {}; });
  C.vp.helpers.add(carryG);
  log('carry map: ' + nH + ' tiles with a way home (green), ' + nN + ' cut off (red), ' + K.cut.length + ' climbs without a carry warp (red posts), ' + byId.size + ' warp pairs (cyan)', nN ? 'warn' : 'ok');
  return nN;
}
export const carryShown = () => !!carryG;
export const carryInfo = () => CT.carry && { home: CT.carry.home.length, cut: CT.carry.cut.length, warps: CT.carry.warps.length / 2, why: CT.carry.why };
function clearMarks() { if (marks) { C.vp.helpers.remove(marks); marks.traverse((o) => { if (o.geometry) o.geometry.dispose(); }); marks = null; } }
const COL = { meet: '#4cd964', open: '#ffcc33', blocked: '#ff4d4d', red: '#ff4d4d' };
function doorMark(d, color, big) {
  const g = new THREE.Mesh(new THREE.BoxGeometry(big ? 90 : 70, 26, big ? 30 : 22), new THREE.MeshBasicMaterial({ color, depthTest: false, transparent: true, opacity: 0.95 }));
  g.position.copy(U2V(d.x, d.y, d.z + 25)); g.rotation.z = -(d.yaw + 90) * Math.PI / 180; g.renderOrder = 40; g.raycast = () => {};
  return g;
}
function cellSquare(key, z, color) {
  const [kx, ky] = key.split(',').map(Number);
  const m = new THREE.Mesh(new THREE.PlaneGeometry(CELL - 16, CELL - 16), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.28, depthTest: false, side: THREE.DoubleSide }));
  m.position.copy(U2V(kx * CELL, ky * CELL, z + 8)); m.renderOrder = 35; m.raycast = () => {};
  return m;
}
function showCand(ev) {
  clearMarks(); if (!ev) return;
  marks = new THREE.Group(); C.vp.helpers.add(marks);
  const W = world();
  for (const k of ev.cells) marks.add(cellSquare(k, ev.pos[2], occupied(W, k, ev.pos[2]) ? COL.red : '#7fd3ff'));
  for (const d of ev.doors) marks.add(doorMark(d, COL[d.state], true));
  if (ghost) { ghost.position.copy(U2V(ev.pos[0], ev.pos[1], ev.pos[2])); ghost.rotation.set(0, 0, -ev.yaw * Math.PI / 180); }
}
export function drawDoors() {
  if (!C) return;
  if (doorsGroup) { C.vp.helpers.remove(doorsGroup); doorsGroup.traverse((o) => { if (o.geometry) o.geometry.dispose(); }); doorsGroup = null; }
  if (!S.project || !CT.showDoors) return;
  const W = world(); if (!W.doors.length) return;
  doorsGroup = new THREE.Group(); doorsGroup.name = 'tile-doors';
  for (const d of W.doors) if (!(reveal && reveal.hidden.has(d.id))) doorsGroup.add(doorMark(d, d.met ? COL.meet : COL.red, false));      // pieces not laid yet: no marks
  C.vp.helpers.add(doorsGroup);
}

// ---------------------------------------------------------------- the tool (main.js sends the pointer and keys here while S.tool === 'tiles')
function planeHit(e, z) {
  const r = C.vp.ray(e); if (Math.abs(r.direction.z) < 1e-6) return null;
  const t = (z - r.origin.z) / r.direction.z; if (t < 0) return null;
  const p = r.origin.clone().addScaledVector(r.direction, t); return [p.x, -p.y, z];
}
function tileMeshes() { const out = []; for (const e of world().mods) { const g = C.ents.proxies.get(e.id); if (g) g.traverse((o) => { if (o.isMesh) out.push(o); }); } return out; }
const downRay = new THREE.Raycaster();
function floorAt(x, y, top) {          // the top of the tiles under (x, y) (decoration lies on the tile floor), else null
  downRay.set(new THREE.Vector3(x, -y, top), new THREE.Vector3(0, 0, -1)); downRay.far = 2000;
  const hit = downRay.intersectObjects(tileMeshes(), false).find((h) => h.face && Math.abs(h.face.normal.clone().transformDirection(h.object.matrixWorld).z) > 0.6);
  return hit ? hit.point.z : null;
}
// user 2026-11-30 "Make it so decoration that gets placed always snap to the ground": a piece put down by a click lands on the ground under that
// spot - cave tiles and building pieces, your own models, the game map's floor or the terrain (not where the terrain is a hole) - never on another
// decoration and never in the air; the highest ground at or below the clicked height (a piece on an upper floor stays on that floor)
function groundMeshes() { const out = []; for (const e of world().mods) { if (e.props && e.props.tile && e.props.tile.kind === 'DC') continue; const g = C.ents.proxies.get(e.id); if (g) g.traverse((o) => { if (o.isMesh) out.push(o); }); } return out; }
function terrainHole(x, y) {
  const T = S.terrain; if (!T || !T.holes || !C.tv || !C.tv.cellAt) return false;
  const [fi, fj] = C.tv.cellAt(x, y), i = Math.round(fi), j = Math.round(fj);
  return i < 0 || j < 0 || i >= T.n || j >= T.n || !!T.holes[i * T.n + j];
}
export function groundUnder(x, y, fromZ) {
  const z0 = fromZ == null || !isFinite(fromZ) ? CT.level : fromZ, top = z0 + 60;
  downRay.set(new THREE.Vector3(x, -y, top), new THREE.Vector3(0, 0, -1)); downRay.far = 5000;
  const hit = downRay.intersectObjects(groundMeshes(), false).find((h) => h.face && Math.abs(h.face.normal.clone().transformDirection(h.object.matrixWorld).z) > 0.6);
  let best = hit ? hit.point.z : null;
  // the floor of the cave tiles (their own floor points, 20 cm apart - a room's floor is not part of its drawn model): the highest one below the click
  for (const e of world().tiles) {
    const [lx, ly] = rot(x - e.pos[0], y - e.pos[1], -(e.yaw || 0)), tt = e.props.tile;
    if (lx < -20 || ly > 20 || lx > tt.W * CELL + 20 || ly < -tt.H * CELL - 20) continue;
    const sp = spotIndex(e.modulePkg).get(Math.round((lx - 5) / 20) + ',' + Math.round((ly - 5) / 20));
    if (sp && e.pos[2] + sp[2] <= top && (best == null || e.pos[2] + sp[2] > best)) best = e.pos[2] + sp[2];
  }
  let g = C.ents.groundZ(x, y, z0);                                   // your own models, the game map's floor, else the terrain
  if (g != null && isFinite(g) && !(S.project && S.project.baseMap) && C.tv && Math.abs(g - C.tv.heightAt(x, y)) < 0.01 && terrainHole(x, y)) g = null;      // terrain only where it is there
  if (g != null && isFinite(g) && g <= top && (best == null || g > best)) best = g;
  return best;
}
function restPiece(p) { if (!p) return p; const s = snapPiece(p), z = groundUnder(s[0], s[1], p[2]); return z == null ? s : [s[0], s[1], +z.toFixed(1)]; }
export function clickPieceAt(x, y, fromZ) { const p = restPiece([x, y, fromZ ?? CT.level]); const en = pieceEntity(CT.decorSel, p); C.ents.addEntities([en], 'place ' + CT.decorSel.label); return en; }     // as a click (tests)
function pointOn(e) {                  // the tile floor under the mouse, else the level's ground (terrain, your meshes), else the floor height plane
  const hit = C.vp.pick(e, tileMeshes());
  if (hit) return [hit.point.x, -hit.point.y, hit.point.z];
  const g = C.vp.pick(e);
  if (g) { const x = g.point.x, y = -g.point.y, z = C.ents.groundZ(x, y, g.point.z + 50); return [x, y, z == null || !isFinite(z) ? g.point.z : z]; }
  return planeHit(e, CT.level);
}
const cellOf = (p) => [Math.round(p[0] / CELL), Math.round(p[1] / CELL)];

export function move(e) {
  if (!S.project) return;
  if (CT.mode === 'tile' && CT.sel) {
    const p = planeHit(e, CT.level); if (!p) return;
    CT.cand = bestFit(CT.sel, p[0], p[1]); showCand(CT.cand); hint();
  } else if (CT.mode === 'piece' && CT.decorSel) {
    const p = restPiece(pointOn(e)); if (!p) return;
    CT.cand = { pos: p, yaw: ny(CT.yaw) }; clearMarks();
    if (ghost) { ghost.position.copy(U2V(p[0], p[1], p[2])); ghost.rotation.set(0, 0, -CT.cand.yaw * Math.PI / 180); }
  } else if (CT.mode === 'corridor' && !CT.path) {
    if (reveal || building) return;               // the last stroke is still being built / laid out piece by piece
    const b = brushCell(e); if (!b) return;
    const k = cellKey(...b.c) + '@' + b.z; if (k === hoverKey) return; hoverKey = k;
    const st = strokeStart(cellKey(...b.c), null, b.z);
    CT.startNote = st.from ? 'starts ' + st.from + ' (' + st.z + ' cm)' : 'a new start here at ' + st.z + ' cm';
    clearMarks(); marks = new THREE.Group(); C.vp.helpers.add(marks); marks.add(cellMark(cellKey(...b.c), st.z, MK.start, null, true));
    if (C.toolHint) C.toolHint();
  } else if (CT.mode === 'corridor' && CT.path) {
    const p = planeHit(e, CT.path.z); if (!p) return;
    const [kx, ky] = cellOf(p), last = CT.path.cells.at(-1);
    if (last[0] === kx && last[1] === ky) return;
    let [cx, cy] = last;
    while (cx !== kx || cy !== ky) {        // steps of one cell (4 neighbours), so a fast drag leaves no gaps
      if (Math.abs(kx - cx) >= Math.abs(ky - cy)) cx += Math.sign(kx - cx); else cy += Math.sign(ky - cy);
      CT.path.cells.push([cx, cy]);
    }
    drawPath();
  } else if (CT.mode === 'decor' && CT.stroke) {
    const p = pointOn(e); if (!p) return;
    if (Math.hypot(p[0] - CT.stroke.last[0], p[1] - CT.stroke.last[1]) > CT.brush.r * 0.8) { CT.stroke.last = p; decorDab(p); }
  }
}
export function down(e) {
  if (!S.project || e.button !== 0) return false;
  if (CT.mode === 'tile') {
    if (!CT.sel) { log('pick a tile in the Cave tiles tab first', 'warn'); return true; }
    const p = planeHit(e, CT.level); if (!p) return true;
    placeTileAt(p[0], p[1], e.shiftKey); return true;
  }
  if (CT.mode === 'piece') {
    if (!CT.decorSel) { log('pick a piece in the Decorations tab first', 'warn'); return true; }
    const p = restPiece(pointOn(e)); if (!p) return true;
    const en = pieceEntity(CT.decorSel, p);
    C.ents.addEntities([en], 'place ' + CT.decorSel.label); setSelection([en.id]); return true;
  }
  if (CT.mode === 'corridor') {
    finishReveal();
    const b = brushCell(e); if (!b) return true;          // the cell you click is the start (on the floor you see under the mouse)
    C.vp.controls.enabled = false; CT.path = { cells: [b.c], z: b.z }; hoverKey = ''; drawPath(); return true;
  }
  if (CT.mode === 'decor') {
    const p = pointOn(e); if (!p) return true;
    C.vp.controls.enabled = false; CT.stroke = { last: p, made: [] }; decorDab(p); return true;
  }
  return false;
}
export function up() {
  if (CT.path) { const path = CT.path; CT.path = null; C.vp.controls.enabled = C.vp.mode === 'orbit'; buildCorridor(path, marks); return true; }      // the marks stay until the pieces are laid on them
  if (CT.stroke) {
    const made = CT.stroke.made; CT.stroke = null; C.vp.controls.enabled = C.vp.mode === 'orbit';
    if (made.length) { for (const en of made) C.ents.remove(en.id); S.project.entities = S.project.entities.filter((x) => !made.includes(x)); C.ents.addEntities(made, 'decorate (' + made.length + ' pieces)'); log(made.length + ' decoration pieces', 'ok'); }
    return true;
  }
  return false;
}
// place the picked tile where the mouse is (the best fit near x, y); also used by the tests
export async function placeTileAt(x, y, anyway = false, label) {
  await preloadKits();
  const t = CT.sel, ev = bestFit(t, x, y);
  if (ev.overlap && !anyway) { log('that spot is taken (' + ev.overlap + ': another tile, the rock wall of a room, or a door at another height) - Shift+click places it anyway', 'warn'); return null; }
  const en = tileEntity(t, ev.pos, ev.yaw, CT.theme);
  const deco = await autoDecor(en, t, CT.theme);
  C.ents.addEntities([en, ...deco], label || 'place tile ' + t.label); setSelection([en.id]);
  if (t.kind !== 'RX') { const r = await materialize(solveCorridors(), 'corridors meet ' + t.label); if (r.redrawn) { mergeUndo(2, 'place tile ' + t.label); log(r.redrawn + ' corridor piece' + (r.redrawn === 1 ? '' : 's') + ' redrawn to meet it'); } }
  log(t.label + ' placed' + (ev.matches ? ' - ' + ev.matches + ' door' + (ev.matches > 1 ? 's' : '') + ' joined' : '') + (deco.length ? ' - ' + deco.length + ' little decorations' : ''), 'ok');
  CT.forceYaw = false;
  return { id: en.id, pos: ev.pos, yaw: ev.yaw, matches: ev.matches, decor: deco.length };
}
export async function pickTile(theme, test) { CT.theme = theme; const k = await kitOf(theme); CT.sel = k.tiles.find(test) || null; CT.mode = 'tile'; use(); if (panelRoot) renderPanel(); if (CT.sel) ensureSpots([CT.sel.pkg]); return CT.sel && CT.sel.label; }
export const corridorAlong = (cells, z = CT.level) => buildCorridor({ cells, z });
// a stroke as if dragged with the mouse (marks shown, then laid out one by one on them): the tests
export async function brushStroke(cells, z = CT.level) { finishReveal(); CT.path = { cells, z }; drawPath(); const path = CT.path, m = marks; CT.path = null; await buildCorridor(path, m); }
export async function choosePiece(theme, test) { CT.theme = theme; const k = await kitOf(theme); CT.decorSel = k.decor.find(test) || null; CT.mode = 'piece'; use(); if (panelRoot) renderPanel(); return CT.decorSel && CT.decorSel.label; }
// one piece by hand: as turned (R), or (Decorations tab: 'random turn and size') turned and sized like the game's own placements of its group
function pieceEntity(d, p) {
  const R = d.rule || { turn: 'grid', xy: [1, 1], z: [1, 1] };
  if (CT.pieceRandom === false || (R.turn === 'grid' && R.xy[0] === R.xy[1])) return decorEntity(d, p, ny(CT.yaw), 1, 1);
  const k = pickRule(R), sz = R.z[0] === R.xy[0] && R.z[1] === R.xy[1] ? k.sxy : R.z[0] + rnd() * (R.z[1] - R.z[0]);
  return decorEntity(d, p, R.turn === 'free' ? k.yaw : ny(CT.yaw), Math.floor(k.sxy * 100) / 100, Math.floor(sz * 100) / 100);
}
export function placePieceAt(x, y, z = CT.level) { const p = snapPiece([x, y, z]); const en = decorEntity(CT.decorSel, p, ny(CT.yaw), 1, 1); C.ents.addEntities([en], 'place ' + CT.decorSel.label); return en; }
export async function decorateAt(p, groups) { if (groups) CT.brush.groups = groups; CT.stroke = { last: p, made: [] }; await decorDab(p); return up() && S.project.entities.filter((e) => e.props && e.props.tile && e.props.tile.kind === 'DC' || e.kind === 'prop').length; }
export function doorsAll() { return world().doors.map((d) => ({ ...d })); }
export function openDoors() { return world().doors.filter((d) => !d.met).map((d) => ({ x: Math.round(d.x), y: Math.round(d.y), z: d.z, yaw: d.yaw })); }

export function key(e) {
  if (e.code === 'KeyR' && !e.metaKey && !e.ctrlKey) { turn(e.shiftKey ? -90 : 90); return true; }
  if (e.code === 'PageUp' || e.code === 'PageDown') { setLevel(CT.level + (e.code === 'PageUp' ? 25 : -25) * (e.shiftKey ? 4 : 1)); return true; }
  return false;
}
function snapPiece(p) {
  if (!p || !CT.decorSel || !CT.decorSel.snap || CT.snapPieces === false || !(isBuilder() || world().tiles.length)) return p;
  return [Math.round(p[0] / HALF) * HALF, Math.round(p[1] / HALF) * HALF, Math.round(p[2] / 25) * 25];
}
function centerOf(ev) { const [a, b, c, d] = rectOf(ev.t, ev.yaw); return [ev.pos[0] + (a + b) / 2, ev.pos[1] + (c + d) / 2]; }
export function leave() { finishReveal(); clearGhost(); hoverKey = ''; CT.path = null; CT.stroke = null; CT.cand = null; }
export function hint() {
  if (CT.mode === 'tile') return CT.sel ? 'Click to place ' + CT.sel.label + ' · R = turn · PageUp / PageDown = floor height (now ' + CT.level + ' cm) · green door = joins, yellow = open, red = runs into a wall' : 'Pick a tile in the Cave tiles tab';
  if (CT.mode === 'corridor') return 'Brush over the area to build on, starting at the start (green): rooms and corridors grow outward from there, one by one · ' + (CT.startNote || 'floor ' + CT.level + ' cm') + ' · orange = replaced';
  if (CT.mode === 'gen') return 'Random cave: type or roll a seed in the Cave tiles tab and press Build cave (the same seed always gives the same cave)';
  if (CT.mode === 'decor') return 'Drag over the tiles to decorate (' + CT.brush.groups.join(', ') + ')';
  if (CT.mode === 'piece') return CT.decorSel ? 'Click to place ' + CT.decorSel.label + (CT.pieceRandom !== false && CT.decorSel.rule && CT.decorSel.rule.turn === 'free' ? ' (turned and sized at random, like the game)' : ' · R = turn 90°') : 'Pick a piece in the Decorations tab';
  return '';
}
function setLevel(z) { CT.level = Math.round(z / 25) * 25; log('floor height ' + CT.level + ' cm'); if (panelRoot) renderPanel(); if (C.toolHint) C.toolHint(); }

// ---------------------------------------------------------------- making entities
function tileEntity(t, pos, yaw, theme) {
  const en = C.ents.newEntity({ kind: 'module', modulePkg: t.pkg, parts: t.parts, connectors: t.connectors, name: t.label, category: 'Module',
    pos: pos.map((v) => +(+v).toFixed(1)), yaw, scale: [1, 1, 1] });
  en.props = { tile: { W: t.W, H: t.H, kind: t.kind, theme } };
  return en;
}
function decorEntity(d, p, yaw, sxy, sz, on) {
  const kind = d.kind || 'DC', theme = themeOfPkg(d.pkg) || CT.theme;
  // a flat piece (moss, dirt, sand: less than 40 cm high) a little above the floor: exactly on it, the floor showed through in the game (user
  // 2026-11-17 screenshot of a sand patch); 1 cm + up to 0.5 cm at random so two flat pieces on top of each other do not flicker either
  const flat = d.foot && (d.foot[5] - d.foot[4]) * sz < 40, lift = flat ? 1 + Math.round(rnd() * 5) / 10 : 0;
  const sc = [+sxy.toFixed(2), +sxy.toFixed(2), +sz.toFixed(2)], pos = [p[0], p[1], p[2] + lift].map((v) => +(+v).toFixed(1));
  if (d.mode === 'prop') { const en = C.ents.newEntity({ kind: 'prop', meshPkg: d.pkg, name: d.label, category: 'Prop', pos, yaw, scale: sc }); en.props = { collision: 'none', tile: { kind: 'DC', theme, group: d.group, on } }; if (flat) en.props.tile.lifted = true; return en; }
  const en = C.ents.newEntity({ kind: 'module', modulePkg: d.pkg, parts: d.parts, connectors: [], name: d.label, category: 'Module', pos, yaw, scale: sc });
  en.props = { tile: { kind, theme, group: d.group, on } };
  if (d.bbox) en.props.tile.bbox = d.bbox;
  if (flat) en.props.tile.lifted = true;
  return en;
}
const pickRule = (R) => ({ yaw: R.turn === 'free' ? Math.round(rnd() * 360) : [0, 90, 180, 270][Math.floor(rnd() * 4)],
  sxy: R.xy[0] + rnd() * (R.xy[1] - R.xy[0]), sz: (z) => z });
// ---------------------------------------------------------------- automatic decorations that fit (user 2026-11-17: "make sure pieces can never clip
// through walls. Big pieces can only generate in specific rooms and look how each piece fits. Remove the edge pieces from generating")
// Each tile has a clearance map from its game collision (backend cavetiles.spots: floor points 20 cm apart + how far the nearest wall, ledge or floor
// edge is). A piece goes only where its whole footprint (turned any way: the circle round its mesh bounds, + 10 cm for the wall meshes) is inside
// that clearance; plants, moss and stones may shrink to their game minimum to fit. Big pieces are only put on the spots the game itself used for
// that room (cavetiles.room_slots); toys and blocks only in rooms, clear of the ways between the doors. Pieces never overlap a big piece.
async function ensureSpots(pkgs) {
  const need = [...new Set(pkgs)].filter((p) => p && !SPOTS.has(p));
  await Promise.all(need.map((p) => fetch('/api/cavetiles/spots?pkg=' + encodeURIComponent(p)).then((r) => r.json()).then((v) => SPOTS.set(p, Array.isArray(v) ? v : [])).catch(() => SPOTS.set(p, []))));
}
const MARGIN = 10;
const ROOM_ONLY = ['Toys and things', 'Building blocks', 'Floors'];
const SOLIDG = ['Big pieces', 'Toys and things', 'Building blocks', 'Mushrooms', 'Stones'];
let SLOTS = null;
const slotsAll = () => (SLOTS ||= fetch('/api/cavetiles/slots').then((r) => r.json()).catch(() => ({})));
const themeOfPkg = (pkg) => ((pkg || '').match(/\/Type\/([^/]+)\//) || [])[1];
const mixOf = (theme) => [...new Set([theme, ...(ST().mixThemes || [])])];
// (user 2026-11-17) pieces switched off for the brush (Corridor brush mode: click a picture), and where a tile's decorations come from:
// its own theme only (default) or every decoration of every theme ('any'); single decorations switched off stay off either way
const brushOk = (t) => !(ST().brushOff || []).includes(t.pkg);
async function decorThemes(theme) { if (ST().decorAny) return (await loadThemes()).map((t) => t.id); return [theme]; }
const footR = (d, s = 1) => { const f = d.foot; if (!f) return 30 * s; return s * Math.max(Math.hypot(f[0], f[2]), Math.hypot(f[0], f[3]), Math.hypot(f[1], f[2]), Math.hypot(f[1], f[3])); };
const shuffle = (a) => { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
function segDist(px, py, ax, ay, bx, by) { const vx = bx - ax, vy = by - ay, L = vx * vx + vy * vy || 1, t = Math.max(0, Math.min(1, ((px - ax) * vx + (py - ay) * vy) / L)); return Math.hypot(px - ax - t * vx, py - ay - t * vy); }
// the ways through a room: from every door to the room's middle stay free of toys and blocks (Pikmin and the captain get through)
const wayClear = (t, x, y, r) => { const mx = t.W * CELL / 2, my = -t.H * CELL / 2; return Math.hypot(x - mx, y - my) > r + 90 && (t.conns || []).every((c) => segDist(x, y, c[0], c[1], mx, my) > r + 80); };
// too close to a piece already there? (local frame of the tile) big / solid pieces keep their whole footprint apart, the rest 30 cm
const crowded = (used, x, y, r, big, solid) => used.some((u) => Math.hypot(u.x - x, u.y - y) < (u.big || big ? (u.r + r) * 0.85 : u.solid && solid ? (u.r + r) * 0.75 : 30));
async function autoDecor(en, t, theme, avoid = []) {
  if (ST().autoDecor === false || t.kind === 'RX' || t.kind === 'WL') return [];
  const kits = await Promise.all((await decorThemes(theme)).map((th) => kitOf(th).catch(() => null)));
  const dens = decorRates(theme, (await density())[theme]);
  await ensureSpots([t.pkg]);
  const spots = shuffle((SPOTS.get(t.pkg) || []).slice()), cells = t.W * t.H, out = [], used = [];
  const avoided = (x, y) => { const [wx, wy] = rot(x, y, en.yaw || 0); return avoid.some(([ax, ay, ar]) => Math.hypot(en.pos[0] + wx - ax, en.pos[1] + wy - ay) < ar); };
  const put = (d, x, y, z, yaw, sxy, sz) => { const [wx, wy] = rot(x, y, en.yaw || 0); out.push(decorEntity(d, [en.pos[0] + wx, en.pos[1] + wy, en.pos[2] + z], yaw, sxy, sz, en.id)); };
  // big pieces: the room's own spots in the game's caves, never two that overlap
  if (t.kind === 'RM' && dens['Big pieces'] > 0) {
    const slots = shuffle(((await slotsAll())[t.pkg] || []).slice());
    let n = Math.floor(dens['Big pieces'] * cells + rnd());
    for (const s of slots) {
      if (n <= 0) break;
      const k = await kitOf(themeOfPkg(s[0]) || theme).catch(() => null), d = k && k.decor.find((x) => x.pkg === s[0]);
      if (!d || !pieceOn(d)) continue;
      const r = footR(d, s[5]);
      if (crowded(used, s[1], s[2], r, true, true) || avoided(s[1], s[2])) continue;
      put(d, s[1], s[2], s[3], Math.round(((s[4] + (en.yaw || 0)) % 360 + 360) % 360), s[5], s[6]);
      used.push({ x: s[1], y: s[2], r, big: true, solid: true }); n--;
    }
  }
  for (const [g, rate] of Object.entries(dens)) {
    if (g === 'Big pieces' || NOT_RANDOM.includes(g) || !(rate > 0)) continue;
    if (ROOM_ONLY.includes(g) && t.kind !== 'RM') continue;
    const pool = kits.filter(Boolean).flatMap((k) => k.decor).filter((d) => d.group === g && (g === 'Pebbles' || d.mode === 'module') && pieceOn(d));
    if (!pool.length) continue;
    const solid = SOLIDG.includes(g), big = ROOM_ONLY.includes(g);
    let n = Math.floor(rate * cells + rnd()), tries = n * 4 + 4;
    while (n > 0 && tries-- > 0 && spots.length) {
      const d = pool[Math.floor(rnd() * pool.length)], R = d.rule, k = pickRule(R), r1 = footR(d, 1);
      let pick = -1, sxy = k.sxy, restAt = null;
      for (let i = spots.length - 1; i >= 0 && i >= spots.length - 80; i--) {
        const sp = spots[i], room = sp[3] - MARGIN; let sc = k.sxy;
        if (r1 * sc > room) { sc = room / r1; if (sc < R.xy[0] || R.turn === 'grid') continue; }     // smaller, down to the game's own minimum
        if (crowded(used, sp[0], sp[1], r1 * sc, big, solid) || avoided(sp[0], sp[1])) continue;
        if (big && !wayClear(t, sp[0], sp[1], r1 * sc)) continue;
        const rz = restZ(floorUnder(t.pkg, d, sp[0], sp[1], k.yaw - (en.yaw || 0), sc), isFlat(d, Math.max(sc, R.z[1]))); if (rz == null) continue;   // not on a slope / step
        pick = i; sxy = sc; restAt = rz; break;
      }
      if (pick < 0) continue;
      sxy = Math.floor(sxy * 100) / 100;
      const sp = spots.splice(pick, 1)[0];
      const sz = R.z[0] === R.xy[0] && R.z[1] === R.xy[1] ? sxy : Math.min(R.z[0] + rnd() * (R.z[1] - R.z[0]), Math.max(sxy, R.z[0]));
      put(d, sp[0], sp[1], restAt, k.yaw, sxy, sz);
      used.push({ x: sp[0], y: sp[1], r: r1 * sxy, big, solid }); n--;
    }
  }
  return out;
}
// the clearance under a world point: the tile under it (its own frame) and its nearest floor point, else null (no floor = no piece)
const SPIDX = new Map();
function spotIndex(pkg) {
  if (SPIDX.has(pkg)) return SPIDX.get(pkg);
  const m = new Map(); for (const s of SPOTS.get(pkg) || []) m.set(Math.round((s[0] - 5) / 20) + ',' + Math.round((s[1] - 5) / 20), s);
  if (SPOTS.has(pkg)) SPIDX.set(pkg, m); return m;
}
// the floor under a piece's whole footprint (its bbox, turned and sized) in a tile's own frame: lowest and highest point of the 20 cm floor raster
// (user 2026-11-17 "are you sure that we dont see any floating things ever?": measured, pieces on a slope or a small step hung up to 21 cm)
function floorUnder(pkg, d, lx, ly, relYaw, sxy) {
  const f = d.foot, idx = spotIndex(pkg); if (!f) return null;
  const su = Math.max(10, (f[1] - f[0]) * sxy / 6), sv = Math.max(10, (f[3] - f[2]) * sxy / 6); let lo = Infinity, hi = -Infinity, miss = 0;
  for (let u = f[0] * sxy; u <= f[1] * sxy + 0.1; u += su) for (let v = f[2] * sxy; v <= f[3] * sxy + 0.1; v += sv) {
    const [a, b] = rot(u, v, relYaw), sp = idx.get(Math.round((lx + a - 5) / 20) + ',' + Math.round((ly + b - 5) / 20));
    if (sp) { lo = Math.min(lo, sp[2]); hi = Math.max(hi, sp[2]); } else miss++;
  }
  // (2026-11-24 user screenshot "floating stuff": a piece at a tile's edge hung over the lower floor next to it) every point of the footprint on this floor
  return isFinite(lo) && !miss ? { lo, hi } : null;
}
// where a piece may lie and at what height: a flat one (moss, dirt, sand) only where the floor under it is level within 2 cm, on its highest
// point (+ the lift in decorEntity); a taller one (plants, stones: their mesh starts in the ground) where it varies 15 cm at most, on its lowest
const isFlat = (d, szMax) => d.foot && (d.foot[5] - d.foot[4]) * szMax < 40;
function restZ(fu, flat) { if (!fu) return null; const sp = fu.hi - fu.lo; if (flat ? sp > 2 : sp > 15) return null; return flat ? fu.hi : fu.lo; }
function clearanceAt(x, y, z) {
  let best = null;
  for (const e of world().tiles) {
    const [lx, ly] = rot(x - e.pos[0], y - e.pos[1], -(e.yaw || 0)), t = e.props.tile;
    if (lx < -20 || ly > 20 || lx > t.W * CELL + 20 || ly < -t.H * CELL - 20) continue;
    const sp = spotIndex(e.modulePkg).get(Math.round((lx - 5) / 20) + ',' + Math.round((ly - 5) / 20));
    if (!sp || Math.abs(e.pos[2] + sp[2] - z) > 120) continue;
    if (!best || sp[3] > best.c) best = { c: sp[3], z: e.pos[2] + sp[2], e, lx, ly };
  }
  return best;
}
let DENS = null;
const BRUSHG = ['Moss', 'Dirt', 'Stones', 'Plants', 'Mushrooms', 'Pebbles'];
const NOT_RANDOM = ['Whole floors', 'Backgrounds', 'Team colours (battles)', 'Edges'];
// per theme: pieces per tile cell for each group (the game's own numbers unless changed) and the single pieces switched off
// GEN_DECOR: the random cave's decoration amount (options: normal / half / a quarter / none - less is lighter for the game on a giant floor)
let GEN_DECOR = 1;
const decorRates = (theme, dens) => { const r = Object.assign({}, dens || {}, ((ST().decorRates || {})[theme]) || {}); if (GEN_DECOR !== 1) for (const k of Object.keys(r)) r[k] *= GEN_DECOR; return r; };
const pieceOn = (d) => !(ST().decorOff || []).includes(d.pkg);
const density = () => (DENS ||= fetch('/api/cavetiles/density').then((r) => r.json()).catch(() => ({})));

// ---------------------------------------------------------------- corridors always connect (user 2026-11-17: "Make sure the corridor brush always
// makes connecting things. Even if there are added later so previous parts have to be redrawn")
// A corridor = the 1x1 corridor / dead-end tiles (WY, CP). Their doors are worked out as one network: a door that points at a corridor cell gives
// that cell the matching door; a room's door that opens onto a corridor gives the corridor a door; a corridor door that would run into a
// room's wall goes. Cells whose doors change get the right piece again (dead end -> straight / corner -> T -> crossing), all in one undo step.
const OPP = (d) => ny(d + 180);
const isCorridor = (e) => isTile(e) && ['WY', 'CP'].includes(e.props.tile.kind) && e.props.tile.W === 1 && e.props.tile.H === 1;
function cellOfTile(e) { const [a, b, c, d] = rectOf(e.props.tile, e.yaw || 0); return [Math.round((e.pos[0] + (a + b) / 2) / CELL), Math.round((e.pos[1] + (c + d) / 2) / CELL)]; }
const keyNb = (k, d) => { const [x, y] = k.split(',').map(Number), v = DIRV[d]; return cellKey(x + v[0], y + v[1]); };
function pickPiece(kit, need, not = null, keep = null) {
  const all = kit.tiles.filter((t) => !t.odd && !(t.reach && t.reach.length) && t.W === 1 && t.H === 1 && (t.kind === 'WY' || t.kind === 'CP') && t.conns.length && t.conns.every((c) => Math.abs(c[2]) < 1));
  // pieces switched off in Corridor brush mode are left out - unless no piece with these doors is left on (the corridor must still connect)
  const exactIn = (L) => { const out = []; for (const t of L) for (const yaw of [0, 90, 180, 270]) { const ds = new Set(t.conns.map((c) => ny(c[3] + yaw))); if (ds.size === need.size && [...need].every((d) => ds.has(d))) { out.push({ t, yaw, exact: true }); break; } } return out; };
  // a corridor that ends gets a dead end that fills its cell, not a cover in front of the door (kit 'plug'; user 2026-11-17 "these are not ending rooms?")
  const full = need.size === 1 ? all.filter((t) => !t.plug) : all, base = full.length ? full : all;
  const on = base.filter(brushOk), pieces = on.length ? on : base;
  let exact = exactIn(on); if (!exact.length) exact = exactIn(base); if (!exact.length) exact = exactIn(all);
  if (exact.length) { const other = exact.filter((x) => x.t.pkg !== not); const L = other.length ? other : exact; return L[Math.floor(rnd() * L.length)]; }
  // no piece with exactly these doors in this theme (Brick and Aquarium have no crossing): the one that keeps most of them and adds none
  let best = null;
  // (keep: doors toward a room or another fixed tile - those stay, a corridor side goes instead; a room's door left open cut a cave in two)
  for (const t of pieces) for (const yaw of [0, 90, 180, 270]) { const ds = t.conns.map((c) => ny(c[3] + yaw)); const hit = ds.filter((d) => need.has(d)).length, extra = ds.length - hit, lost = keep ? [...keep].filter((d) => !ds.includes(d)).length : 0; const sc = hit * 10 - extra * 20 - lost * 1000; if (!best || sc > best.sc) best = { t, yaw, sc }; }
  return best && { t: best.t, yaw: best.yaw, exact: false };
}
// the doors every corridor cell must have. `fresh`: new cells of a brush stroke {key: {dirs:Set, z}}; returns {key: {dirs, z, e (existing tile)|null}}
function solveCorridors(fresh = {}, W = world(), keepDirs = null) {
  const cor = {};
  for (const e of W.tiles) if (isCorridor(e)) { const k = cellKey(...cellOfTile(e)); cor[k] = { e, z: e.pos[2], dirs: new Set(doorsOf(connsOfEntity(e), e.pos, e.yaw || 0).map((d) => d.yaw)) }; }
  for (const [k, f] of Object.entries(fresh)) {
    if (cor[k]) { for (const d of f.dirs) cor[k].dirs.add(d); if (f.force) { cor[k].force = true; cor[k].theme = f.theme; } }
    else cor[k] = { e: null, z: f.z, dirs: new Set(f.dirs), theme: f.theme };
  }
  const corIds = new Set(Object.values(cor).filter((c) => c.e).map((c) => c.e.id));
  // a room's (any other tile's) door that opens onto a corridor cell: the corridor gets the door back to it
  for (const d of W.doors) {
    if (corIds.has(d.id)) continue;
    const c = cor[outCell(d)]; if (c && Math.abs(c.z - d.z) < 30) c.dirs.add(OPP(d.yaw));
  }
  const doorOfOther = (k, d, z) => {            // a door of another (not corridor) tile on this cell's edge, facing into the cell
    const [x, y] = k.split(',').map(Number), v = DIRV[d], ex = x * CELL + v[0] * HALF, ey = y * CELL + v[1] * HALF;
    return W.doors.some((o) => !corIds.has(o.id) && Math.hypot(o.x - ex, o.y - ey) < 30 && Math.abs(o.z - z) < 30 && o.yaw === OPP(d));
  };
  for (let pass = 0; pass < 6; pass++) {
    let changed = false;
    for (const [k, c] of Object.entries(cor)) for (const d of [...c.dirs]) {
      const nk = keyNb(k, d), n = cor[nk];
      if (n && Math.abs(n.z - c.z) < 30) { if (!n.dirs.has(OPP(d))) { n.dirs.add(OPP(d)); changed = true; } }
      else if (occupied(W, nk, c.z) && !doorOfOther(k, d, c.z) && !(keepDirs && keepDirs.has(k + '|' + d)) && !(c.e && W.doors.some((q) => q.id === c.e.id && q.yaw === d && q.bridge))) { c.dirs.delete(d); changed = true; }      // it would open into a wall (not at a climbing wall's joint)
    }
    if (!changed) break;
  }
  linkIslands(cor, W, corIds);
  return cor;
}
// no islands (user 2026-11-17, screenshot of two dead-end pairs right beside the main corridor, not joined): corridor groups that touch but are
// not joined get ONE opening between them (not every touching pair: two lanes side by side would become a grid of crossings)
function linkIslands(cor, W, corIds) {
  const par = new Map(), find = (x) => { while (par.has(x) && par.get(x) !== x) x = par.get(x); return x; }, join = (a, b) => { a = find(a); b = find(b); if (a !== b) par.set(a, b); };
  for (const k of Object.keys(cor)) par.set('c:' + k, 'c:' + k);
  for (const e of W.tiles) if (!corIds.has(e.id)) par.set(e.id, e.id);
  for (const d of W.doors) if (d.met && par.has(d.id) && par.has(d.to)) join(d.id, d.to);
  for (const [k, c] of Object.entries(cor)) for (const d of c.dirs) {
    const nk = keyNb(k, d), n = cor[nk];
    if (n) { if (Math.abs(n.z - c.z) < 30 && n.dirs.has(OPP(d))) join('c:' + k, 'c:' + nk); continue; }
    const [x, y] = k.split(',').map(Number), v = DIRV[d], ex = x * CELL + v[0] * HALF, ey = y * CELL + v[1] * HALF;
    const o = W.doors.find((q) => !corIds.has(q.id) && Math.hypot(q.x - ex, q.y - ey) < 30 && Math.abs(q.z - c.z) < 30 && q.yaw === OPP(d));
    if (o && par.has(o.id)) join('c:' + k, o.id);
  }
  for (const k of Object.keys(cor).sort()) for (const d of [0, 90, 180, 270]) {
    const c = cor[k], nk = keyNb(k, d), n = cor[nk];
    if (!n || Math.abs(n.z - c.z) >= 30 || find('c:' + k) === find('c:' + nk)) continue;
    c.dirs.add(d); n.dirs.add(OPP(d)); join('c:' + k, 'c:' + nk);
  }
}
// turn the solved doors into tiles: new cells get their piece, existing cells whose doors changed get the right piece again (and new decorations)
async function materialize(cor, label, keepTheme = CT.theme, fixCovers = false) {
  const adds = [], removes = [], missing = [], missingThemes = new Set();
  for (let round = 0; round < 3; round++) {
    let again = false;
    for (const [k, c] of Object.entries(cor)) {
      const theme = c.e && !c.force ? themeOf(c.e) : (c.theme || keepTheme), kit = await kitOf(theme);
      const cur = c.e ? new Set(doorsOf(connsOfEntity(c.e), c.e.pos, c.e.yaw || 0).map((d) => d.yaw)) : null;
      if (!c.dirs.size) continue;
      const cover = fixCovers && c.e && c.dirs.size === 1 && (tileByPkg.get(c.e.modulePkg) || {}).plug;     // Connect corridors on an older level: a door cover as a corridor's end
      if (cur && !c.force && !cover && cur.size === c.dirs.size && [...cur].every((d) => c.dirs.has(d))) { c.pick = null; continue; }
      const keep = new Set([...c.dirs].filter((d) => !cor[keyNb(k, d)]));          // doors toward rooms / other fixed tiles (not corridor cells)
      const pick = pickPiece(kit, c.dirs, c.force && c.e ? c.e.modulePkg : null, keep); if (!pick) continue;
      c.pick = { ...pick, theme };
      if (!pick.exact) {                        // the piece has fewer doors: its neighbours lose theirs too, so nothing points at a wall
        const got = new Set(pick.t.conns.map((q) => ny(q[3] + pick.yaw)));
        for (const d of [...c.dirs]) if (!got.has(d)) { c.dirs.delete(d); const n = cor[keyNb(k, d)]; if (n) { n.dirs.delete(OPP(d)); again = true; } }
        missing.push(c.dirs.size + 1 === 4 ? 'crossing' : 'piece'); missingThemes.add(theme);
      }
    }
    if (!again) break;
  }
  for (const [k, c] of Object.entries(cor)) {
    if (!c.pick) continue;
    const [kx, ky] = k.split(',').map(Number), [a, , cc] = rectOf(c.pick.t, c.pick.yaw);
    const en = tileEntity(c.pick.t, [kx * CELL - HALF - a, ky * CELL - HALF - cc, c.z], c.pick.yaw, c.pick.theme);
    adds.push(en, ...await autoDecor(en, c.pick.t, c.pick.theme));
    if (c.e) removes.push(c.e, ...S.project.entities.filter((x) => x.props && x.props.tile && x.props.tile.on === c.e.id));
  }
  if (adds.length || removes.length) commit(adds, removes, label);
  return { placed: adds.filter((e) => isTile(e)).length, redrawn: removes.filter((e) => isTile(e)).length, missing: [...new Set(missing)], missingThemes: [...missingThemes], adds };
}
// add and remove entities as ONE undo step
function commit(adds, removes, label) {
  const P = S.project;
  const rm = (list) => { for (const e of list) { const i = P.entities.indexOf(e); if (i >= 0) P.entities.splice(i, 1); C.ents.remove(e.id); } };
  const ad = (list) => { for (const e of list) { P.entities.push(e); C.ents.add(e); } };
  const done = () => { setSelection(S.selection.filter((id) => P.entities.some((e) => e.id === id))); markDirty('json'); emit('entities-changed'); };
  rm(removes); ad(adds); done();
  pushUndo({ label, undo: () => { rm(adds); ad(removes); done(); }, redo: () => { rm(removes); ad(adds); done(); } });
}
// corridor brush: the cells of the drawn path, linked one to the next; a path that starts or ends next to a corridor (or a room's door) joins it.
// (user 2026-11-17) Tiles the stroke goes over are replaced: a corridor gets a different piece, a room / slope under the middle of the stroke goes
// and the corridor runs through. Along the way, by the sliders: now and then a big room (entered through one of its doors, left through the door
// nearest the rest of the stroke with a short corridor), a slope up or down (hills), and a switch to another of the mixed themes.
const dirTo = (a, b) => { const e = Object.entries(DIRV).find(([, v]) => v[0] === b[0] - a[0] && v[1] === b[1] - a[1]); return e ? +e[0] : null; };
const brushSet = () => ({ rooms: ST().brushRooms ?? 0, hills: ST().brushHills ?? 0, swap: ST().brushSwitch ?? 0.15 });
async function tileThemes() { const th = await loadThemes(); return new Set(th.filter((t) => t.tiles > 0).map((t) => t.id)); }
// themes a corridor can be built in: a straight piece, a corner, a T and a dead end on the grid ("Last floor" has tiles but no corridors - a
// corridor switched to it got no piece and cut the cave in two)
async function corridorThemes(list) {
  const out = [];
  for (const th of list) {
    const k = await kitOf(th).catch(() => null); if (!k) continue;
    const C1 = k.tiles.filter((t) => (t.kind === 'WY' || t.kind === 'CP') && t.W === 1 && t.H === 1 && !t.odd && !(t.reach && t.reach.length) && t.conns.length && t.conns.every((c) => Math.abs(c[2]) < 1));
    const n = (m) => C1.some((t) => t.conns.length === m && !t.plug);
    if (n(1) && n(2) && n(3)) out.push(th);
  }
  return out;
}
const NB4 = (k) => Object.keys(DIRV).map((d) => keyNb(k, +d));
// a slope on stroke cell i (the stroke runs straight through it): up or down by the slope's own height; the next cells at the new height must
// not lie beside a floor of another height
async function trySlope(seq, i, z, theme, G) {
  const kit = await kitOf(theme), prev = seq[i - 1].c, cur = seq[i].c, next = seq[i + 1].c, d = dirTo(prev, cur);
  if (d == null || dirTo(cur, next) !== d) return null;
  const ex = (prev[0] + cur[0]) / 2 * CELL, ey = (prev[1] + cur[1]) / 2 * CELL, up = rnd() < 0.5, kc = cellKey(...cur);
  const sl = shuffle(kit.tiles.filter((t) => !t.odd && brushOk(t) && t.kind === 'SL' && t.W === 1 && t.H === 1 && t.conns.length === 2 && Math.abs(Math.abs(t.conns[0][3] - t.conns[1][3]) - 180) < 1 && Math.abs(t.conns[0][2] - t.conns[1][2]) >= 25));
  sl.sort((a, b) => (Math.abs(Math.abs(a.conns[0][2] - a.conns[1][2]) - 50) - Math.abs(Math.abs(b.conns[0][2] - b.conns[1][2]) - 50)));
  for (const t of sl) {
    const [lo, hi] = t.conns[0][2] < t.conns[1][2] ? t.conns : [t.conns[1], t.conns[0]], inn = up ? lo : hi, out = up ? hi : lo;
    const yaw = ny(OPP(d) - inn[3]), [dx, dy] = rot(inn[0], inn[1], yaw), pos = [ex - dx, ey - dy, z - inn[2]];
    const cs = cellsOf(t, pos, yaw), z2 = pos[2] + out[2];
    if (cs.length !== 1 || cs[0] !== kc || !G.free(kc) || reachOf(t, pos, yaw).length) continue;
    const kp = cellKey(...prev), kn = cellKey(...next), kn2 = seq[i + 2] ? cellKey(...seq[i + 2].c) : null;
    if (G.clash(kc, z, new Set([kp, kn])) || G.clash(kc, z2, new Set([kp, kn]))) continue;
    if (!G.free(kn) || G.clash(kn, z2, new Set([kc, kn2].filter(Boolean)))) continue;
    return { t, yaw, pos, z2 };
  }
  return null;
}
async function buildCorridor(path, pathMarks = null) {
  if (reveal && reveal.marks !== pathMarks) finishReveal();
  building = true;
  try { return await buildStroke(path, pathMarks); } finally { building = false; }
}
async function preloadKits() { const th = await tileThemes(); await Promise.all([...th].map((x) => kitOf(x).catch(() => null))); doorCache = null; }
async function buildStroke(path, pathMarks) {
  await preloadKits();
  let W = world(), steps = 0;
  const cells = []; for (const c of path.cells) if (!cells.some((q) => q[0] === c[0] && q[1] === c[1])) cells.push(c);
  // 1. what the stroke goes over is replaced (not its first and last cell: starting in a room or on a corridor joins it)
  const removes = [], forced = new Set();
  for (const c of cells.slice(1)) {
    const k = cellKey(...c);
    for (const o of W.cells.get(k) || []) {
      if (Math.abs(o.z - path.z) >= 150) continue;
      const e = W.mods.find((m) => m.id === o.id); if (!e) continue;
      if (isCorridor(e)) forced.add(k); else if (!removes.includes(e)) removes.push(e);
    }
  }
  if (removes.length) {
    const ids = new Set(removes.map((e) => e.id)), same = (a, b) => Math.hypot(a.pos[0] - b.pos[0], a.pos[1] - b.pos[1]) < 1;
    const extra = S.project.entities.filter((x) => x.props && x.props.tile && (ids.has(x.props.tile.on) || (x.props.tile.kind === 'RX' && removes.some((r) => same(r, x)))));
    commit([], [...removes, ...extra], 'brush replaces ' + removes.length + ' tile' + (removes.length === 1 ? '' : 's')); steps++; doorCache = null; W = world();
  }
  // 2. grow from the start outward (user 2026-11-17: "dont follow the path of the cursor but try to work from the start outwards. As a spoke
  // system"): the stroke is the AREA you may build on, its first cell the start. Each open end (a door or a corridor's end) takes, by the
  // sliders, a big room that fits wholly on brushed free cells, a slope, or a corridor cell that runs on (mostly straight, sometimes branching);
  // a room's other doors start new spokes. Breadth first, so it spreads out from the start evenly; cells it does not need stay empty (so the
  // rooms find space). Heights are carried along; a floor never goes beside a floor of another height (cliff walls) or under a room's rock
  const sel = new Set(cells.map((c) => cellKey(...c))), k0 = cellKey(...cells[0]);
  // gen (the random cave): every room in gen.must is placed (biggest first), cells it does not need stay rock (no fill), and when a room did not
  // fit the attempt is given up before anything is placed (the generator tries again on a bigger area)
  const gen = path.gen || null;
  const B = gen ? { rooms: 1, hills: gen.hills, swap: gen.swap } : brushSet(), tt = await tileThemes(), mix = await corridorThemes((gen ? gen.themes : mixOf(CT.theme)).filter((t) => tt.has(t)));
  const strict = gen ? true : ST().brushRoomStrict !== false, biggest = gen ? true : !!ST().brushBiggest, genRooms = [];
  const claimed = new Map(), reserved = new Set(), hard = new Set(), rock = new Set(), parts = [], fresh = {}, order = new Map(), gapCells = new Set(), genBridges = [], genWalls = [], climbKeep = new Set();
  const claim = (k, z, n) => { if (!claimed.has(k)) claimed.set(k, []); claimed.get(k).push(z); if (!order.has(k)) order.set(k, n ?? order.size); };
  const floorsAt = (k) => [...(W.cells.get(k) || []).map((o) => o.z), ...(claimed.get(k) || [])];
  const G = { free: (k) => !(W.cells.get(k) || []).length && !claimed.has(k) && !forced.has(k) && !W.reach.has(k) && !rock.has(k),
    clash: (k, zz, allow) => NB4(k).some((nk) => !allow.has(nk) && floorsAt(nk).some((fz) => Math.abs(fz - zz) >= 25)) };
  const open = (k) => sel.has(k) && G.free(k) && !reserved.has(k);
  const kc = (c) => cellKey(...c), add = (c, d) => [c[0] + DIRV[d][0], c[1] + DIRV[d][1]];
  const swapTheme = (th) => (mix.length > 1 && rnd() < B.swap ? (() => { const o = mix.filter((t) => t !== th); return o[Math.floor(rnd() * o.length)]; })() : th);
  const link = (ka, kb, d) => { if (fresh[ka]) fresh[ka].dirs.add(d); if (fresh[kb]) fresh[kb].dirs.add(OPP(d)); };
  const queue = [];
  const push = (it) => { reserved.add(kc(it.c)); if (it.afterRoom || it.urgent) { hard.add(kc(it.c)); queue.unshift(it); } else queue.push(it); };      // a room's door / a slope's top: built on at once (nothing of another height comes beside it first)      // a room's door is built on at once (nothing of another height comes beside it first)      // a room's door: that cell stays a corridor
  // the start: on a tile (its doors and, for a corridor, its sides lead into the area), else the clicked cell itself
  let z = strokeStart(k0, cells[1] ? kc(cells[1]) : null, path.z, W).z;
  const onStart = (W.cells.get(k0) || []).map((o) => W.mods.find((m) => m.id === o.id)).filter(Boolean)[0];
  if (onStart) {
    claim(k0, onStart.pos[2]);
    for (const d of doorsOf(connsOfEntity(onStart), onStart.pos, onStart.yaw || 0)) { const oc = outCell(d).split(',').map(Number); if (open(kc(oc)) && !d.met) push({ c: oc, p: add(oc, OPP(d.yaw)), z: d.z, dir: d.yaw, theme: CT.theme, afterRoom: true, allow: new Set(cellsOf(onStart.props.tile, onStart.pos, onStart.yaw || 0)) }); }
    if (isCorridor(onStart)) for (const d of [0, 90, 180, 270]) { const n = add(cells[0], d); if (open(kc(n)) && !queue.some((q) => kc(q.c) === kc(n))) push({ c: n, p: cells[0], z: onStart.pos[2], dir: d, theme: CT.theme, fromCor: k0, allow: new Set([k0]) }); }
  } else if (G.free(k0) && !W.reach.has(k0)) push({ c: cells[0], p: null, z, dir: null, theme: CT.theme, allow: new Set() });
  let rooms = 0, slopes = 0, blockedCells = 0;
  while (queue.length) {
    const it = queue.shift(), k = kc(it.c);
    if (claimed.has(k) || !G.free(k)) continue;
    const allow = new Set([...it.allow, ...(it.p ? [kc(it.p)] : [])]);
    if (G.clash(k, it.z, allow)) { blockedCells++; continue; }          // beside a floor of another height: this spoke ends before it
    const theme = it.theme;
    // a big room (not right after another room: at least one corridor cell between two rooms)
    const wantRoom = gen ? gen.must.size > 0 && (rnd() < 0.55 || (it.run || 0) >= 3) : B.rooms > 0 && rnd() < B.rooms;
    if (!it.afterRoom && !it.urgent && !hard.has(k) && wantRoom) {      // (a cell in front of a room's door stays a corridor)
      const r = await roomAt(it, theme, allow);
      if (r) {
        const en = tileEntity(r.t, r.pos, r.yaw, r.theme || theme); parts.push(en, ...await autoDecor(en, r.t, r.theme || theme)); rooms++;
        if (gen) { gen.must.delete(r.t.pkg); genRooms.push({ en, n: order.size }); }
        if (r.climb && it.fromCor) climbKeep.add(it.fromCor + '|' + it.dir);
        if (r.climb) { const lift = r.climb >= 225 && gen.left.lifts > 0 && (gen.left.walls <= 0 || rnd() < 0.5); if (lift) gen.left.lifts--; else gen.left.walls--;
          genWalls.push({ a: [r.entry[0], r.entry[1], it.z], b: [r.entry[0], r.entry[1], it.z + r.climb], doorYaw: it.dir, lift }); } roomStats.placed[r.t.W + 'x' + r.t.H] = (roomStats.placed[r.t.W + 'x' + r.t.H] || 0) + 1;
        const n = order.size; for (const c of r.cs) claim(c, r.pos[2], n); for (const c of reachOf(r.t, r.pos, r.yaw)) rock.add(c);
        if (it.fromCor && fresh[it.fromCor]) fresh[it.fromCor].dirs.add(it.dir);
        for (const x of r.spokes) push({ c: x.oc, p: add(x.oc, OPP(x.o.yaw)), z: x.o.z, dir: x.o.yaw, theme: swapTheme(r.theme || theme), afterRoom: true, allow: new Set(r.cs), run: 0 });
        for (const x of r.caps) { const ck = kc(x.oc); fresh[ck] = { dirs: new Set([OPP(x.o.yaw)]), z: x.o.z, theme: r.theme || theme }; claim(ck, x.o.z, n); }
        continue;
      }
    }
    // a slope (the spoke runs straight through it): up or down by the slope's own height
    if (it.dir != null && it.p && !it.afterRoom && B.hills > 0 && rnd() < B.hills) {      // (not right at a room's door: its far end would take a cell beside the room's next door)
      const nx = add(it.c, it.dir), nx2 = add(nx, it.dir);
      if (open(kc(nx))) {
        const r = await trySlope([{ c: it.p }, { c: it.c }, { c: nx }, ...(sel.has(kc(nx2)) && !floorsAt(kc(nx2)).length ? [{ c: nx2 }] : [])], 1, it.z, theme, G);      // (a floor already two cells on: it counts, the cell after the slope would be refused)
        if (r) {
          const en = tileEntity(r.t, r.pos, r.yaw, theme); parts.push(en, ...await autoDecor(en, r.t, theme)); slopes++;
          claim(k, it.z); claimed.get(k).push(r.z2);
          if (it.fromCor && fresh[it.fromCor]) fresh[it.fromCor].dirs.add(it.dir);
          push({ c: nx, p: it.c, z: r.z2, dir: it.dir, theme, allow: new Set([k]), urgent: true, fromSlope: true, run: (it.run || 0) + 1 });
          continue;
        }
      }
    }
    // a corridor cell: joined to where it came from; runs on mostly straight, now and then a side spoke
    fresh[k] = { dirs: new Set(), z: it.z, theme, force: false }; claim(k, it.z);
    if (it.fromBridge) fresh[k].dirs.add(OPP(it.dir));          // the far end of a bridge: its door faces back over the gap
    if (it.p) { const d = dirTo(it.p, it.c); if (it.fromCor) link(it.fromCor, k, d); else if (fresh[kc(it.p)]) link(kc(it.p), k, d); else if (it.fromSlope) fresh[k].dirs.add(OPP(d)); }      // (the cell after a slope: a door back to it, also when it ends here)
    if (gen && (!gen.must.size || (it.run || 0) >= 8)) continue;          // the random cave: every room placed, or a long corridor - it ends here (a dead end)
    // a bridge (user 2026-11-17, the game's own cave bridges measured): the corridor runs into 1 - 2 empty cells and goes on at the far side, at the
    // same height or up / down by at most 75 cm per empty cell (15 degrees, the steepest game bridge: Cave024 floor 4); the gap stays empty
    if (gen && gen.left.bridges > 0 && it.dir != null && it.p && !it.afterRoom && !it.fromBridge && (it.run || 0) >= 1 && gen.must.size && rnd() < 0.25) {
      let made = false;
      for (const g of shuffle([1, 2])) {
        const gaps = []; let c = it.c, ok = true;
        for (let i = 0; i < g; i++) { c = add(c, it.dir); if (!open(kc(c)) || floorsAt(kc(c)).length) { ok = false; break; } gaps.push(kc(c)); }
        const L = add(c, it.dir), kL = kc(L);
        if (!ok || !open(kL)) continue;
        const dzs = []; for (let m = -3 * g; m <= 3 * g; m++) if (m) dzs.push(m * 25);
        const tryZ = rnd() < 0.5 ? [0, ...shuffle(dzs)] : [...shuffle(dzs), 0];
        const z2 = tryZ.map((dz) => it.z + dz).find((zz) => !G.clash(kL, zz, new Set()));
        if (z2 == null) continue;
        for (const q of gaps) { rock.add(q); gapCells.add(q); }
        fresh[k].dirs.add(it.dir);
        push({ c: L, p: null, z: z2, dir: it.dir, theme, allow: new Set(), urgent: true, fromBridge: true, run: 0 });
        const v = DIRV[it.dir];
        genBridges.push({ g, a: [it.c[0] * CELL + v[0] * HALF, it.c[1] * CELL + v[1] * HALF, it.z], b: [L[0] * CELL - v[0] * HALF, L[1] * CELL - v[1] * HALF, z2], yaw: it.dir, theme }); gen.left.bridges--;
        made = true; break;
      }
      if (made) continue;
    }
    const nb = [0, 90, 180, 270].filter((d) => it.dir == null || d !== OPP(it.dir)).map((d) => ({ d, n: add(it.c, d) }))
      .filter((x) => open(kc(x.n)) && !G.clash(kc(x.n), it.z, new Set([k])));
    if (!nb.length) continue;
    const straight = nb.find((x) => x.d === it.dir), first = straight && rnd() < 0.7 ? straight : nb[Math.floor(rnd() * nb.length)];
    // a theme without a crossing: at most three ways out of a cell (else one would be dropped - a room's door left open, the cave in two)
    const kitT = await kitOf(theme), crossing = kitT.tiles.some((t) => t.kind === 'WY' && t.conns.length === 4 && !t.odd && t.W === 1 && t.H === 1 && brushOk(t));
    let ways = fresh[k].dirs.size + (it.p && !fresh[k].dirs.has(dirTo(it.c, it.p)) ? 1 : 0);
    for (const x of nb) {
      if (!crossing && ways >= 3) continue;
      if (x !== first && rnd() > (gen ? gen.branch : 0.3 * (1 - 0.7 * B.rooms))) continue;      // a side spoke now and then (a T); fewer when rooms are wanted
      push({ c: x.n, p: it.c, z: it.z, dir: x.d, theme: x === first ? theme : swapTheme(theme), fromCor: k, allow: new Set([k]), run: (it.run || 0) + 1 }); ways++;
    }
  }
  // loops (user 2026-11-24: "it feels like 1 path and not like a big maze"): the cave grew as a tree - one way between any two rooms. Two corridor
  // cells side by side at one height without a door between them are joined now and then (gen.loops), so ways go round, meet again, and you get lost
  if (gen && gen.loops > 0 && !(gen.must.size && !gen.last)) {
    let nLoops = 0;
    for (const k of Object.keys(fresh)) {
      const f = fresh[k]; if (forced.has(k)) continue;
      for (const d of [0, 90]) {
        const nk = keyNb(k, d), g = fresh[nk]; if (!g || forced.has(nk) || f.dirs.has(d) || Math.abs(f.z - g.z) > 1) continue;
        if (rnd() > gen.loops) continue;
        const cross = async (th) => (await kitOf(th)).tiles.some((t) => t.kind === 'WY' && t.conns.length === 4 && !t.odd && t.W === 1 && t.H === 1 && brushOk(t));
        if ((f.dirs.size >= 3 && !(await cross(f.theme))) || (g.dirs.size >= 3 && !(await cross(g.theme)))) continue;
        link(k, nk, d); nLoops++;
      }
    }
    gen.loopsMade = nLoops;
  }
  if (gen && gen.must.size && !gen.last) return { retry: true, left: gen.must.size };          // a room did not fit: nothing placed yet, try again
  // the start on a free cell beside a corridor (or a corridor's open door): joined to it
  if (fresh[k0] && !onStart) {
    const corKeys = new Set(W.tiles.filter(isCorridor).map((e) => cellKey(...cellOfTile(e))));
    const d = [0, 90, 180, 270].find((dd) => { const nk = keyNb(k0, dd); return corKeys.has(nk) && (W.cells.get(nk) || []).some((o) => Math.abs(o.z - fresh[k0].z) < 25); });
    if (d != null) fresh[k0].dirs.add(d);
  }
  // 3. fill (user 2026-11-17: "it didnt fill in all my section ... check if everything is connected"): every brushed cell still empty is joined
  // to a neighbour - a corridor of this stroke or an older one at the same height, or a door that opens onto it - until none is left that can be
  const newDoors = [...parts.filter(isTile).flatMap((en) => doorsOf(connsOfEntity(en), en.pos, en.yaw || 0).map((d) => ({ ...d, cells: cellsOf(en.props.tile, en.pos, en.yaw || 0) }))),
    ...W.doors.filter((d) => !d.met).map((d) => { const en = W.mods.find((m) => m.id === d.id); return { ...d, cells: en && isTile(en) ? cellsOf(en.props.tile, en.pos, en.yaw || 0) : [] }; })];
  const corOld = new Map(W.tiles.filter(isCorridor).map((e) => [cellKey(...cellOfTile(e)), e.pos[2]]));
  let filled = 0;
  for (let pass = 0, changed = !gen; changed && pass < 60; pass++) {          // (the random cave: no fill, the cells it does not need stay rock)
    changed = false;
    for (const k of sel) {
      if (claimed.has(k) || !G.free(k)) continue;
      const ways = [];
      for (const d of shuffle([0, 90, 180, 270])) {
        const nk = keyNb(k, d);
        if (fresh[nk] && !forced.has(nk)) ways.push({ z: fresh[nk].z, nk, d, allow: new Set([nk]), theme: fresh[nk].theme, kind: 'new' });
        for (const q of newDoors) if (outCell(q) === k && q.yaw === OPP(d)) ways.push({ z: q.z, allow: new Set(q.cells), theme: CT.theme, kind: 'door', nk });
        if (corOld.has(nk) && !forced.has(nk)) ways.push({ z: corOld.get(nk), nk, d, allow: new Set([nk]), theme: CT.theme, kind: 'old' });
      }
      const w = ways.find((x) => !G.clash(k, x.z, x.allow));
      if (!w) { if (await slopeFill(k)) { filled++; changed = true; } continue; }
      fresh[k] = { dirs: new Set(), z: w.z, theme: w.theme, force: false }; claim(k, w.z, order.has(w.nk) ? order.get(w.nk) : undefined);
      if (w.kind === 'new') link(k, w.nk, w.d); else if (w.kind === 'old') fresh[k].dirs.add(w.d);
      filled++; changed = true;
    }
  }
  // an empty cell between two corridors of this stroke whose heights differ by a slope's height: a slope joins them
  async function slopeFill(k) {
    for (const dl of [0, 90, 180, 270]) {
      const kl = keyNb(k, dl), kh = keyNb(k, OPP(dl)), lo = fresh[kl], hi = fresh[kh];
      if (!lo || !hi || forced.has(kl) || forced.has(kh) || hi.z - lo.z < 25) continue;
      const sides = [0, 90, 180, 270].filter((d) => d !== dl && d !== OPP(dl)).map((d) => keyNb(k, d));
      if (sides.some((q) => floorsAt(q).length)) continue;          // nothing beside a slope (its sides are cliff walls)
      const theme = lo.theme || CT.theme, kit = await kitOf(theme);
      for (const t of shuffle(kit.tiles.filter((t) => !t.odd && brushOk(t) && t.kind === 'SL' && t.W === 1 && t.H === 1 && t.conns.length === 2 && Math.abs(Math.abs(t.conns[0][3] - t.conns[1][3]) - 180) < 1))) {
        const [a, b] = t.conns[0][2] < t.conns[1][2] ? t.conns : [t.conns[1], t.conns[0]];
        if (Math.abs((b[2] - a[2]) - (hi.z - lo.z)) > 1) continue;
        const yaw = ny(dl - a[3]), c = k.split(',').map(Number), n = kl.split(',').map(Number), ex = (c[0] + n[0]) / 2 * CELL, ey = (c[1] + n[1]) / 2 * CELL;
        const [dx, dy] = rot(a[0], a[1], yaw), pos = [ex - dx, ey - dy, lo.z - a[2]];
        const cs = cellsOf(t, pos, yaw); if (cs.length !== 1 || cs[0] !== k) continue;
        const en = tileEntity(t, pos, yaw, theme); parts.push(en, ...await autoDecor(en, t, theme)); slopes++;
        claim(k, lo.z, order.get(kl)); claimed.get(k).push(hi.z); lo.dirs.add(OPP(dl)); hi.dirs.add(dl);
        return true;
      }
    }
    return false;
  }
  for (const k of forced) if (!fresh[k]) { const o = (W.cells.get(k) || [])[0]; if (o) { fresh[k] = { dirs: new Set(), z: o.z, theme: CT.theme, force: true }; if (!order.has(k)) order.set(k, order.size); } }
  if (parts.length) { commit(parts, [], 'brush rooms and slopes'); hideNew(parts); steps++; doorCache = null; W = world(); }
  const stopped = !claimed.size ? (W.reach.has(k0) ? 'the rock wall of a room' : 'a tile in the way') : '';
  const cut = [];
  // a big room at an open end: wholly on brushed free cells, entered through the door on the edge it came over (the start: any room over
  // the clicked cell); its other doors lead into the area (new spokes), out of it onto free cells (a dead end there) or - only when the
  // strict toggle is off - against something (left as it is)
  async function roomAt(it, theme, allow) {
    const cur = it.c, d = it.p ? dirTo(it.p, cur) : null;
    const ex = it.p ? (it.p[0] + cur[0]) / 2 * CELL : 0, ey = it.p ? (it.p[1] + cur[1]) / 2 * CELL : 0;
    const list = gen ? shuffle([...gen.must.values()]).sort((a, b) => b.t.W * b.t.H - a.t.W * a.t.H)
      : shuffle((await kitOf(theme)).tiles.filter((t) => !t.odd && brushOk(t) && t.kind === 'RM' && t.conns.length >= 1 && t.W * t.H >= 4 && t.W * t.H <= sel.size)).map((t) => ({ t, theme }));
    let best = null, th = theme, climbNow = 0;
    // a climbing wall (user 2026-11-17, Nintendo's own: Cave018 floor 1, Cave021 floor 3): the room 100 / 150 / 225 / 300 cm higher than the corridor
    // that reaches it, the two doors on the same spot; the wall stands there (only these fit the game's wall: the top floor 0 - 15 cm over its columns)
    const wantLift = gen && gen.left.lifts > 0 && (gen.left.walls <= 0 || rnd() < 0.5);
    const climb = gen && (gen.left.walls > 0 || gen.left.lifts > 0) && it.fromCor && !it.urgent && rnd() < 0.5 ? (wantLift ? [225, 300] : [100, 150, 225, 300])[Math.floor(rnd() * (wantLift ? 2 : 4))] : 0;
    const consider = (t, yaw, pos, entry) => {
      const cs = cellsOf(t, pos, yaw), set = new Set(cs);
      const sz = t.W + 'x' + t.H, no = (w) => { const o = (roomStats.why[sz] ||= {}); o[w] = (o[w] || 0) + 1; };
      roomStats.tried[sz] = (roomStats.tried[sz] || 0) + 1;
      if (!set.has(kc(cur))) return no('entry');
      if (cs.some((q) => !sel.has(q))) return no('outside');
      if (cs.some((q) => !G.free(q) || (hard.has(q) && q !== kc(cur)))) return no('taken');      // a queued corridor cell may be taken
      if (reachOf(t, pos, yaw).some((q) => (W.cells.get(q) || []).length || claimed.has(q) || hard.has(q) || gapCells.has(q))) return no('rock');
      const allowR = new Set([...cs, ...allow]); if (cs.some((q) => G.clash(q, pos[2], allowR))) return no('height');
      if (doorMismatch(W, doorsOf(t.conns, pos, yaw))) return no('door');
      const spokes = [], caps = []; let blocked = 0;
      for (const o of doorsOf(t.conns, pos, yaw)) {
        if (entry && Math.hypot(o.x - entry[0], o.y - entry[1]) < 30) continue;
        const ock = outCell(o), oc = ock.split(',').map(Number);
        if (sel.has(ock) && G.free(ock) && !hard.has(ock) && !set.has(ock) && !G.clash(ock, o.z, new Set(cs))) spokes.push({ o, oc });
        else if (W.doors.some((q) => Math.hypot(q.x - o.x, q.y - o.y) < 30 && Math.abs(q.z - o.z) < 25)) continue;      // onto a door of another tile
        else if (!sel.has(ock) && G.free(ock) && !reserved.has(ock) && !G.clash(ock, o.z, new Set(cs))) caps.push({ o, oc });
        else blocked++;
      }
      if (blocked && strict) return no('blocked door');
      // many rooms rather than one giant one: size counts up to 12 cells, a room over a third of the area loses, doors into the area count most
      // (user 2026-11-17: "when it tries to make a big room that it tries to fit the biggest room possible"): the toggle makes size count first
      const score = biggest ? cs.length * 10 + spokes.length * 2 - caps.length - blocked * 2 + rnd() * 4
        : Math.min(cs.length, 12) + spokes.length * 3 - caps.length - blocked * 3 - (cs.length > sel.size / 3 ? 15 : 0) + rnd() * 8;
      if (!best || score > best.score) best = { t, yaw, pos, cs, spokes, caps, score, theme: th, climb: climbNow, entry };
    };
    for (const dzc of climb ? [climb, 0] : [0]) {
    climbNow = dzc;
    tiles: for (const { t, theme: t2 } of list) for (const yaw of [0, 90, 180, 270]) {
      if (gen && best && t.W * t.H < best.cs.length) break tiles;          // biggest first: a smaller room never beats the one found
      th = t2;
      if (it.p) {
        for (const c of t.conns) { if (ny(c[3] + yaw) !== OPP(d)) continue; const [dx, dy] = rot(c[0], c[1], yaw); consider(t, yaw, [ex - dx, ey - dy, it.z - c[2] + dzc], [ex, ey]); }
      } else {
        const [a, b, c2, d2] = rectOf(t, yaw), w = Math.round((b - a) / CELL), hh = Math.round((d2 - c2) / CELL);
        for (let ox = 0; ox < w; ox++) for (let oy = 0; oy < hh; oy++) consider(t, yaw, [(cur[0] - ox) * CELL - HALF - a, (cur[1] - oy) * CELL - HALF - c2, it.z], null);
      }
    }
    if (best) break;
    }
    return best;
  }
  if (!Object.keys(fresh).length && !parts.length) { if (steps > 1) mergeUndo(steps, 'corridor brush'); startReveal([], order, cut, pathMarks); log('no corridor pieces: drag over empty cells or over corridors', 'warn'); return; }
  const cor = solveCorridors(fresh, W, climbKeep);
  const r = await materialize(cor, 'corridor');
  // 4. a door of the new pieces still open: a dead end in front of it where its cell is free (else it is counted below)
  { doorCache = null; W = world(); const mine = new Set([...parts, ...r.adds].filter(isTile).map((e) => e.id)), more = {};
    for (const d of W.doors) {
      if (d.met || !mine.has(d.id)) continue;
      const oc = outCell(d), en = W.mods.find((m) => m.id === d.id), own = new Set(en ? cellsOf(en.props.tile, en.pos, en.yaw || 0) : []);
      if ((W.cells.get(oc) || []).length || W.reach.has(oc) || more[oc] || gapCells.has(oc)) continue;          // (a door facing a bridge gap stays open: the bridge joins it)
      if (NB4(oc).some((nk) => !own.has(nk) && (W.cells.get(nk) || []).some((o) => Math.abs(o.z - d.z) >= 25))) continue;
      more[oc] = { dirs: new Set([OPP(d.yaw)]), z: d.z, theme: themeOf(en || {}) };
      const idx = Math.min(...[...own].map((q) => (order.has(q) ? order.get(q) : 1e9))); if (!order.has(oc)) order.set(oc, isFinite(idx) && idx < 1e9 ? idx : order.size);
    }
    if (Object.keys(more).length) { const r2 = await materialize(solveCorridors(more, W), 'corridor'); r.adds.push(...r2.adds); r.placed += r2.placed; r.redrawn += r2.redrawn; if (r2.placed || r2.redrawn) steps++; }
    doorCache = null; W = world(); }
  const stillOpen = W.doors.filter((d) => !d.met && [...parts, ...r.adds].some((e) => e.id === d.id && isTile(e))).length;
  const inStroke = r.adds.filter((e) => !isTile(e) || cellsOf(e.props.tile, e.pos, e.yaw || 0).some((k) => order.has(k)));
  const ids = new Set(inStroke.filter(isTile).map((e) => e.id)), laid = [...parts, ...r.adds.filter((e) => isTile(e) ? ids.has(e.id) : ids.has(e.props && e.props.tile && e.props.tile.on))];
  hideNew(laid);          // pieces redrawn beside the stroke (to meet it) stay in view
  startReveal(laid, order, cut, pathMarks);
  if (r.placed || r.redrawn) steps++;
  if (steps > 1) mergeUndo(steps, 'corridor brush');
  if (stopped) log('the brush could not start here: ' + stopped, 'warn');
  const empty = [...sel].filter((k) => !claimed.has(k) && !forced.has(k)).length;
  if (empty) log(empty + ' of the ' + sel.size + ' brushed cells could not be joined (a floor of another height or a rock wall beside them)', 'info');
  if (stillOpen) log(stillOpen + ' door' + (stillOpen === 1 ? '' : 's') + ' of the new pieces still open (facing a wall or a floor of another height): Check > Close open doors', 'warn');
  log((r.placed - r.redrawn) + ' corridor pieces' + (rooms ? ', ' + rooms + ' room' + (rooms === 1 ? '' : 's') : '') + (slopes ? ', ' + slopes + ' slope' + (slopes === 1 ? '' : 's') : '') + (removes.length ? ', ' + removes.length + ' tile' + (removes.length === 1 ? '' : 's') + ' replaced' : '')
    + (r.redrawn ? ', ' + r.redrawn + ' earlier piece' + (r.redrawn === 1 ? '' : 's') + ' redrawn so they connect' : '') + (r.missing.length ? ' - this theme has no crossing; the nearest piece was used' : ''), r.missing.length ? 'warn' : 'ok');
  return { rooms: genRooms, order, cells: order.size, open: stillOpen, empty, missing: r.missing, themesMissing: r.missingThemes, bridges: genBridges, walls: genWalls };
}
// ---------------------------------------------------------------- the random cave (user 2026-11-17: "recreate the colossal caverns mod but
// then for pikmin 4" - one giant floor with every room at least once, from a seed). It grows like the corridor brush, from the start outward,
// on a random cave-shaped area: the rooms not placed yet always win (biggest first), short corridors between them, side branches, slopes by
// the Hills slider; cells it does not need stay rock. A room that did not fit: the whole try is dropped (nothing placed) and grown again on a
// 30 % bigger area. The start goes in the first room, the end in the room grown last (the farthest along the spokes). One undo.
const GEN_DEF = { hills: 0.15, branch: 0.18, swap: 0.25, space: 3.4, start: 'all', foes: 2, bosses: true, treasures: 'all', buried: 0.25,
  // the options window (user 2026-11-24 "build the options screen"): share of the rooms placed, landing places the seed picks from, Pikmin per type and
  // the types in play, creature health, creatures in corridors, copies of each boss, tougher deeper, heaviest treasure, worth more deeper, water pools
  kinds: 0, devTries: 5, devGrow: 1.3,          // kinds: most different creature kinds in one cave (0 = all; memory, 2026-11-24 live test)
   hazards: 0.1, squads: 0, bombs: 0,          // (hazards 'a few' by default - user 2026-11-24: "I dont see ... hazards")
   droneFree: false, decor: 1, roomShare: 1, startRooms: 1, pikPer: 10, types: null, health: 1, corridorFoes: 1, bossCopies: 1, curve: true, maxWeight: null, valueCurve: true, water: 'normal', warps: true,
  // (user 2026-11-17: "instead of percentages have it so it get a min and max value and the game can place the amount given"; gates in electric,
  // normal, crystal, number gate, with button): how many of each, the seed picks a number in between
  n: { bridges: [3, 6], walls: [3, 6], lifts: [1, 3], button: [3, 6], dirt: [3, 6], electric: [1, 3], rock: [1, 3], count: [1, 3], mush: [3, 6], poison: [1, 3], hay: [2, 4], ice: [1, 3], board: [1, 3], pull: [2, 4], bag: [1, 3], burn: [2, 4] } };          // (number gates stay on - user 2026-11-24 "keep all the gates on"; the broken look came from moving them off the parking floor)
const GEN_N = [['bridges', 'Bridges', 'over 1 - 2 empty cells, level or up to 15 degrees; Pikmin build them with raw material (a pile is always where you can get without the bridge)'],
  ['walls', 'Climbing walls', 'a corridor up to a room 1 - 3 m higher; built with raw material like bridges'],
  ['lifts', 'Lifts', 'up to a room 2.25 or 3 m higher; they move when Pikmin ride them'],
  ['button', 'Gates with a button', 'a switch door or a falling fence and its button (the button is always where you can get with that gate shut - maybe behind other gates)'],
  ['dirt', 'Normal gates', 'dirt walls: any Pikmin break them'],
  ['electric', 'Electric gates', 'Yellow Pikmin; a Yellow Candypop bud is always reachable first (and the Yellow Onion with one start type)'],
  ['rock', 'Crystal gates', 'Rock Pikmin or bomb rocks (bombs are put where you can reach them)'],
  ['count', 'Number gates', 'only at the exit of a big room; it counts the enemies in the whole room'],
  ['mush', 'Mushroom walls', 'a row of mushrooms across a doorway: any Pikmin break them'],
  ['hay', 'Haystack walls', 'straw across a doorway: burn it with fire from a lit bonfire 5 - 8 tiles away on a normal path (sometimes lit through an unlit bonfire first)'],
  ['poison', 'Poison mushroom walls', 'poison mushrooms across a doorway: White Pikmin (a White Candypop bud is always reachable first)'],
  ['ice', 'Ice gates', 'Ice Pikmin (their Onion / bud is always reachable first)'],
  ['board', 'Turning boards', 'a board across a doorway: thrown Yellow or Winged Pikmin pull it down (a Candypop bud of that type is always reachable first)'],
  ['pull', 'Pull roots', 'a root plugging a hallway, pulled out from the side you come from'],
  ['bag', 'Paper bags', 'at the way into a big room, crushed by 10 / 25 / 50 / 75 / 100 Pikmin (never more than you can have; 3 at most)'],
  ['burn', 'Fire geyser traps', 'a fire geyser in a hallway: Red Pikmin are always reachable first']];
const genTargets = (G, seed) => { const r = seeded(seed + '#counts'), N = { ...GEN_DEF.n, ...(G.n || {}) }, out = {};
  for (const [k] of GEN_N) { const [a, b] = N[k] || [0, 0], lo = Math.max(0, Math.min(a, b)), hi = Math.max(a, b); out[k] = lo + Math.floor(r() * (hi - lo + 1)); } return out; };          // (user 2026-11-17: "you can make the world a lot larger")
export const genSet = () => { const c = ST().caveGen || {}; return { ...GEN_DEF, ...c, n: { ...GEN_DEF.n, ...(c.n || {}) } }; };
export async function genRooms(themes) {
  const use = [], odd = [];
  for (const th of themes) {
    const kit = await kitOf(th).catch(() => null); if (!kit) continue;
    for (const t of kit.tiles) {
      if (t.kind !== 'RM' || t.W * t.H < 4 || !brushOk(t)) continue;
      if (t.odd || !t.conns.length) odd.push(th + ' ' + t.label + ' ' + t.W + 'x' + t.H); else use.push({ t, theme: th });
    }
  }
  return { use, odd };
}
// a cave-shaped area: round blobs of 3 - 7 cells across, each on a cell of the area so far, until it has n cells; the start in the middle
function genArea(n) {
  const sel = new Map(), disc = (cx, cy, r) => { for (let x = -r; x <= r; x++) for (let y = -r; y <= r; y++) if (x * x + y * y <= r * r + r * 0.6) sel.set(cellKey(cx + x, cy + y), [cx + x, cy + y]); };
  disc(0, 0, 5);
  while (sel.size < n) { const L = [...sel.values()], c = L[Math.floor(rnd() * L.length)]; disc(c[0], c[1], 3 + Math.floor(rnd() * 5)); }
  const cells = [[0, 0], ...[...sel.values()].filter((c) => c[0] || c[1])];
  return cells;
}
// ---------------------------------------------------------------- gates and their openers (user 2026-11-17: "a button should never be in the part of
// the maze were you can only come by opening the gate that the button controlls. It can be behind other gates or obstacles"). The cave is a tree of
// tiles joined at their doors; a gate goes on a seam (where Nintendo puts them: on the door, turned across it, measured from the game's caves) and
// shuts off everything behind it. Its opener is put only where you can get with that gate shut - worked out with every earlier gate (a gate
// counts as open once its button / its Pikmin type / its bombs can be reached), so the cave can always be finished, gate by gate.
// What opens what, from the gates' own data: dirt wall (GVarGateSoftNoPillar) any Pikmin; electric gate (Denki) hurts the player, Yellow Pikmin;
// rock gate (GGateRock) Rock Pikmin hits and bombs only (other attacks fail: bSendBreakWallFailedEvent); door (GTriggerDoor) its button (GSwitchOff,
// same Switch id). Ice gates are left out until it is clear what opens them.
// n: the gate's length in 25 cm sections (AddWallNum) - what Nintendo uses at a tile door (user 2026-11-17: the walls were too wide and off centre:
// a new gate took the length of the game gate it was copied from); side: its pivot is at one end, measured at the game's tile doors with that length
const GATES = {
  door: { cls: 'GTriggerDoorSwitchOff', side: 58, up: 0, n: 2, label: 'switch doors' },          // a one-time button (GSwitchOff) opens it: the game's pair
  fence: { cls: 'GFenceFall', side: 0, up: 0, label: 'falling fences' },                         // the button's own game partner ('FenceFall01')
  count: { cls: 'GTriggerDoor', side: 58, up: 0, n: 2, label: 'number gates' },                  // numbered gate: counts the enemies in its box (only at a big room)
  dirt: { cls: 'GVarGateSoftNoPillar', side: 60, up: 30, n: 2, label: 'dirt walls' },
  electric: { cls: 'GVarGateDenkiNoPillar', side: 75, up: 33, n: 4, label: 'electric gates', type: 'Yellow' },
  rock: { cls: 'GGateRock175uu', side: 0, up: 30, n: 4, label: 'rock gates', type: 'Rock', bombs: true },
  // (user 2026-11-29: "Mushroom you can use to block paths even the poison once") a wall of mushrooms across the doorway: Mush 84 cm wide, Komush
  // 34 cm (measured from the game meshes); any Pikmin break normal ones, poison ones count as needing White Pikmin (their poison)
  mush: { cluster: [['GMushL', -44, 0], ['GMush', 44, 0], ['GKomushL', -100, -10], ['GKomushL', 100, -10], ['GKomush', 0, -55]], label: 'mushroom walls' },
  // (user 2026-11-29: "make haystacks that block the path and you have to burn") GBurning (straw, 80 cm wide, 91 cm tall - measured; Nintendo sets them
  // in threes 55 - 100 cm apart, Cave022 F00); the opener is a lit bonfire 5 - 8 tiles away along a NORMAL path (no climbing wall, rope, lift or carry
  // warp: a fire starter cannot be carried up a wall or down a rail), sometimes through an unlit bonfire (a relay) that has to be lit first
  hay: { cluster: [['GBurning', -70, 0], ['GBurning', 0, 8], ['GBurning', 70, 0]], label: 'haystack walls', fire: true },
  poison: { cluster: [['GPoisonMush', -44, 0], ['GPoisonMush', 44, 0], ['GPoisonKomushL', -100, -10], ['GPoisonKomushL', 100, -10], ['GPoisonKomush', 0, -55]], label: 'poison mushroom walls', type: 'White' },
  // (user 2026-11-29 second list) measured at Nintendo's cave doors (12 ice gates, 10 boards, 13 pull roots, 9 paper bags; samples doormeasure):
  // ice gate (GVarGateIceNoPillar) like the electric one: pivot 75 cm to the side, 30 cm out, 33 up; Ice Pikmin (user: "need ice pikmin before it")
  ice: { cls: 'GVarGateIceNoPillar', side: 75, up: 33, n: 4, label: 'ice gates', type: 'Ice' },
  // turning board (GHandleBoard): on the seam, 32.2 cm up, its +Y (where it falls, Nintendo's nav link -110 -> +340) into the locked side; Pikmin
  // thrown onto its handle (186 cm up) pull it down - Yellow or Winged (user: "always a pink or yellow candypop bud before it"); Nintendo's copy
  // Cave006 F02 entry 15, 'Pikmin needed' 10 (Nintendo's Yellow board: 10)
  board: { cls: 'GHandleBoard', place: 'board', up: 32.2, label: 'turning boards', src: ['Madori/Cave/Cave006/Cave006_F02', 'AP_Cave006_F02_P_Objects', 15] },
  // pull root (GPullNekko): pulled from its -Y side only (PointerAssist TargetableAng 95 round -Y, pull lane -35 .. -280); 40 cm into the locked
  // side (Cave008 F00: 42.7), its -Y (the pull side) to the side you come from; hallways only (user: "block hallways")
  pull: { cls: 'GPullNekko', place: 'pull', out: 40, label: 'pull roots', src: ['Madori/Cave/Cave003/Cave003_F00', 'AP_Cave003_F00_P_Objects', 15] },
  // paper bag (GDownWall): on the seam, 35 cm up, across it; crushed by its weight in Pikmin (Affordance Static +74, Nintendo 10 - 100); only at the
  // way into a big room, 3 at most (user: "weights of 10, 25, 50, 75, 100 to block entrances to big rooms place at most 3")
  bag: { cls: 'GDownWall', place: 'bag', up: 35, label: 'paper bags' },
  // burning ground (user: "traps of ... burning ground ... make sure the player has access to reds before"): a fire geyser (GHiba) in the hallway
  // just past the seam - counts as a lock that needs Red Pikmin, so Reds are always reachable first
  burn: { cls: 'GHiba', place: 'vent', out: 110, label: 'fire geyser traps', type: 'Red' },
};
// paper bags: Nintendo's copy with the nearest weight (its sound table goes with it: DT_AudioData_DownWall100 on the 100 one), the weight set exactly
const BAG_SRC = { 100: ['Madori/Cave/Cave014/Cave014_F04', 'AP_Cave014_F04_P_Objects', 14], 50: ['Madori/Cave/Cave031/Cave031_F00', 'AP_Cave031_F00_P_Objects', 8], 30: ['Madori/Cave/Cave026/Cave026_F00', 'AP_Cave026_F00_P_Objects', 13] };
const BAG_W = [10, 25, 50, 75, 100];
// (user 2026-11-29: "always make sure that there is a yellow candypop bug available somewhere in the cave before needing it for the electric gate")
// every gate that needs a Pikmin type gets a Candypop bud of that type where you can get with the gate shut (also when you start with that type)
const BUD_FOR = new Set(['Yellow', 'White', 'Winged']);
// what a number gate counts until the cave gets all its enemies (a few of one common kind in its room); creature id = the game's CID
// SQUADS (user 2026-11-24: "cluster some enemies or have attacking plus supporting enemies together"): a supporter that sets the Pikmin up
// (scatters, wilts, freezes, shocks, grabs) next to the attackers that punish it - each member [kind, min, max]; vent = a hazard of the same theme
const SQUADS = [
  { name: 'blown into the jaws', m: [['GMar', 1, 1], ['GChappy', 1, 1], ['GKochappy', 2, 4]] },
  { name: 'wilted ambush', m: [['GHanachirashi', 1, 1], ['GKumaChappy', 1, 1], ['GKumaKochappy', 2, 3]] },
  { name: 'fire nest', m: [['GFireTank', 1, 2], ['GFireChappy', 1, 1], ['GFireOtakara', 2, 3]], vent: 'GHiba' },
  { name: 'frost trap', m: [['GIceTank', 1, 1], ['GIceMar', 0, 1], ['GIceChappy', 1, 1], ['GIceKochappy', 2, 4]], vent: 'GHibaIce' },
  { name: 'shock floor', m: [['GElecMushi', 2, 3], ['GElecOtakara', 1, 2], ['GElecSenbei', 1, 1]], vent: 'GHibaDenki' },
  { name: 'snatch and drop', m: [['GSarai', 1, 1], ['GChappy', 1, 1], ['GTenKochappy', 1, 3]] },
  { name: 'startle trap', m: [['GBikkuriKinoko', 1, 1], ['GBikkuriGiku', 1, 1], ['GTentenChappy', 1, 1]] },
  { name: 'sheargrub swarm', m: [['GUjinkoA', 2, 3], ['GUjinkoB', 2, 3], ['GTobinko', 1, 2], ['GNomi', 2, 4]] },
  { name: 'jelly field', m: [['GKurage', 1, 2], ['GKochappy', 2, 3], ['GKinoKochappy', 1, 2]] },
  { name: 'cannon alley', m: [['GFutakuchi', 2, 3], ['GHambo', 1, 2]] },
  { name: 'hop stomp', m: [['GMaroFrog', 1, 1], ['GFrog', 2, 3]] },
];
const COUNT_FOES = [['GKochappy', 'KOCHAPPY'], ['GUjinkoA', 'UJINKOA'], ['GUjinkoB', 'UJINKOB'], ['GTobinko', 'TOBINKO'], ['GHambo', 'HAMBO'], ['GKumaKochappy', 'KUMAKOCHAPPY'], ['GChappy', 'CHAPPY']];
export const PIKMIN_TYPES = ['Red', 'Yellow', 'Blue', 'Purple', 'White', 'Rock', 'Winged', 'Ice'];
const PIK_CODE = { Red: 0, Blue: 1, Yellow: 2, Rock: 3, Winged: 4, Purple: 5, White: 6, Ice: 7 };          // the game's EPikminColor (ddtlayout PIKMIN)
// Red: the game places no carry Red Onion anywhere; its first-landing Red Onion (GOnyonBootUpRed, Area500) is the same carry Onion underneath
// (GOnyonCarryBase, Red, 3 - 6 carriers) - the only one the editor can place
const ONION = { Red: 'GOnyonBootUpRed', Yellow: 'GOnyonCarryYellow', Blue: 'GOnyonCarryBlue', Purple: 'GOnyonCarryPurple', White: 'GOnyonCarryWhite', Ice: 'GOnyonCarryIce', Rock: 'GOnyonCarryStone', Winged: 'GOnyonCarryPink' };
let LOCKS = null;          // the last cave's gates, bridges and Onions for the playthrough check
const libItem = (short) => V1.LIB.items.find((i) => i.short === short);
function gameEntity(short, pos, yaw, tag, lift = false) {
  if (/ColdBox|TriggerCold/.test(short)) return null;          // never a cold box (user 2026-11-24: "cold boxes should never be able to spawn")
  const it = libItem(short); if (!it) return null;
  const en = V1.makeEntity(it, pos[0], pos[1]); en.pos = pos.map((v) => +v.toFixed(1)); en.yaw = ny(yaw); if (!lift) delete en.props._needLift; en.props.caveGen = tag;
  en.props._freshId = true;          // its switch id is set here (a button and its door share one): the editor must not hand it a fresh one
  en.props._autoPaired = true;       // and must not add a second button next to a switch door (it did: 'Switch added next to Gate (switch off)' - the
                                     // door then belonged to the new button, the generated one stood alone)
  return en;
}
// the start (user 2026-11-17): "10 of each pikmin type", or "a random type and they have to gain the other types by finding and collecting onions"
const allowedTypes = (G) => { const L = (G.types || []).filter((t) => PIKMIN_TYPES.includes(t)); return L.length ? L : PIKMIN_TYPES.slice(); };
function startPlan(G, seed) {
  const A = allowedTypes(G);
  // (user 2026-11-29: "Make a mode where you spawn with the onion at the base and can collect other onions. Or make it so that you spawn with 100
  // pikmin and have to convert them by finding candypop buds in the cave") one start type: 'random'/'onion' = its Onion at the base, the other
  // Onions are the openers; 'candypop' = 100 Pikmin of it, Candypop buds are the openers; 'multi' = all three starts in one cave (every opener tile
  // gets an Onion AND buds, objects tagged props.caveMode 'all' / 'allonion' / 'onion' / 'bud'; the code mod keeps the set the player picks)
  if (ONE_TYPE.has(G.start)) { const t = A[Math.floor(seeded(seed + '#type')() * A.length)]; return { mode: G.start === 'random' ? 'onion' : G.start, types: [t], allowed: A }; }
  return { mode: 'all', types: A.slice(), allowed: A };
}
const ONE_TYPE = new Set(['random', 'onion', 'candypop', 'multi']);
// a bridge over the empty cells (the game's cave bridge: GBridgeFlexibleCave + its pads GBridgeCave_From at the bridge, GBridgeCave_To 40 cm per
// section along it; 6 sections over one empty cell, 12 over two, like Nintendo's; standing at the near floor, turned along +Y, tilted up / down)
function placeBridges(list, seed) {
  const adds = [];
  for (const b of list) {
    const dx = b.b[0] - b.a[0], dy = b.b[1] - b.a[1], flat = Math.hypot(dx, dy), ux = dx / flat, uy = dy / flat, dz = b.b[2] - b.a[2];
    const slope = Math.atan2(dz, flat) * 180 / Math.PI, n = 6 * b.g, yaw = Math.atan2(-ux, uy) * 180 / Math.PI, L = 40 * n;
    const br = gameEntity('GBridgeFlexibleCave', b.a, yaw, seed); if (!br) { log('the cave bridge is not in the object list', 'warn'); return; }
    br.tilt = [0, +(-slope).toFixed(2)]; br.props._bridgeN = n; br.props.caveLink = [b.a, b.b]; br.props.caveBridge = { n, g: b.g, dz };
    const fr = gameEntity('GBridgeCave_From', b.a, yaw, seed), to = gameEntity('GBridgeCave_To', [b.a[0] + ux * L * Math.cos(slope * Math.PI / 180), b.a[1] + uy * L * Math.cos(slope * Math.PI / 180), b.a[2] + L * Math.sin(slope * Math.PI / 180)], yaw, seed);
    for (const e of [fr, to]) if (e) { e.tilt = br.tilt.slice(); }
    adds.push(br, ...[fr, to].filter(Boolean));
  }
  if (adds.length) { commit(adds, [], 'cave bridges'); doorCache = null; }
}
// a climbing wall at a joint where a corridor meets a room's door 100 - 300 cm higher (GWallFlexibleCave + GWallCave_From at the wall, GWallCave_To
// at (0, 20, 40 n + 37.5); the wall at the door spot, 11 cm under the lower floor, its back (+Y) to the room; n = ceil((rise + 11 - 50) / 40) sections)
// A high joint (2.25 / 3 m) may get a lift instead (GMoveFloorHappy: moves when Pikmin ride it; Nintendo's cave lift in Cave016 floor 6 rises 2.75 m
// between two ledges, standing 25 cm under the low floor): in the low corridor cell beside the cliff, its travel ('Point 2 position Z') = the rise.
// A lift needs no parts: it is not a lock.
// the climbing walls' back (user 2026-11-24 screenshot "make the climbing walls have a back": the higher room's floor ends at its door with nothing below
// it - the wall stood in front of the void): under the room's door cell a 1x1 floor piece (CF) of the room's theme whose top just reaches the room's
// floor (3 cm under it, no flicker); its front face is the cliff behind the wall, its top is hidden under the room's floor
async function wallBacks(list, seed) {
  doorCache = null; const W = world(), adds = [];
  for (const w of list) {
    if (w.lift) continue;
    const d = W.doors.find((q) => Math.hypot(q.x - w.b[0], q.y - w.b[1]) < 30 && Math.abs(q.z - w.b[2]) < 30); if (!d) continue;
    const room = W.tiles.find((e) => e.id === d.id); if (!room) continue;
    const theme = themeOf(room), kit = await kitOf(theme).catch(() => null); if (!kit) continue;
    const rise = w.b[2] - w.a[2], cf = kit.tiles.filter((t) => t.kind === 'CF' && t.W === 1 && t.H === 1 && t.top > 0).sort((u, v) => u.top - v.top);
    const t = cf.find((x) => x.top >= rise - 3) || cf[cf.length - 1]; if (!t) continue;
    const v = DIRV[ny(d.yaw)], cx = d.x - v[0] * HALF, cy = d.y - v[1] * HALF;
    const en = tileEntity(t, [cx - HALF, cy + HALF, +(w.b[2] - 3 - t.top).toFixed(1)], 0, theme);
    en.props.tile = { ...en.props.tile, kind: 'RX' }; en.props.caveGen = seed; en.props.wallBack = true; adds.push(en);
  }
  if (adds.length) commit(adds, [], 'climbing wall backs');
  return adds.length;
}
function placeWalls(list, seed) {
  const adds = [], fields = []; let lifts = 0;
  for (const w of list) {
    const rise = w.b[2] - w.a[2], n = Math.max(1, Math.ceil((rise + 11 - 50) / 40)), z0 = w.a[2] - 11, a = w.doorYaw * Math.PI / 180;
    if (w.lift) {
      // (2026-11-24 user: "platform in the ground" - Nintendo's lift stands 25 cm down in a pit of its own floor; ours have none: on the floor)
      const lf = gameEntity('GMoveFloorHappy', [w.a[0] - 95 * Math.cos(a), w.a[1] - 95 * Math.sin(a), w.a[2]], w.doorYaw, seed);
      if (lf) {
        lf.props.caveLink = [w.a, w.b]; lf.props.caveLift = { rise }; adds.push(lf); lifts++;
        fields.push({ en: lf, values: { 'Point 1 position X': 0, 'Point 1 position Y': 0, 'Point 1 position Z': 0, 'Point 2 position X': 0, 'Point 2 position Y': 0, 'Point 2 position Z': rise, 'Point 1 arrive tangent Z': rise, 'Point 1 leave tangent Z': rise } });
        continue;
      }
    }
    const wl = gameEntity('GWallFlexibleCave', [w.a[0], w.a[1], z0], w.doorYaw - 90, seed); if (!wl) { log('the cave climbing wall is not in the object list', 'warn'); return; }
    wl.props._wallN = n; wl.props.caveLink = [w.a, w.b]; wl.props.caveBridge = { n, rise };
    adds.push(wl, ...[gameEntity('GWallCave_From', [w.a[0], w.a[1], z0], w.doorYaw - 90, seed), gameEntity('GWallCave_To', [w.a[0] + 20 * Math.cos(a), w.a[1] + 20 * Math.sin(a), z0 + 40 * n + 37.5], w.doorYaw - 90, seed)].filter(Boolean));
  }
  if (adds.length) { commit(adds, [], 'cave climbing walls and lifts'); doorCache = null; }
  return { fields, lifts };
}
// gates, bridges and Onions are all locks with an opener (user 2026-11-17: "a button should never be in the part of the maze were you can only
// come by opening the gate that the button controlls. It can be behind other gates or obstacles"). The cave is a tree of tiles joined at their
// doors (and bridges); a lock shuts off everything behind it and its opener is put only where you can get with that lock shut - worked out with
// every earlier lock (open once its button / bridge parts / Pikmin type / bombs can be reached). A Pikmin type you do not start with is reached
// with its Onion, so an Onion is the opener of every gate of its type. Gates sit on the seam (where Nintendo puts them: on the door, turned across
// it, measured from the game's caves). What opens what, from the gates' own data: dirt wall any Pikmin; electric gate Yellow; rock gate Rock Pikmin
// or bombs only (other attacks fail: bSendBreakWallFailedEvent); door (GTriggerDoor) its button (GSwitchOff, same Switch id). Ice gates left out.
async function placeLocks(seed, first, G, start, targets) {
  const lt0 = performance.now(), lph = {}, lmark = (k) => { lph[k] = Math.round(performance.now() - lt0); };
  // CLIMBING WALLS ONLY GO UP (user 2026-11-24 screenshot: "the path from a climbing wall should always come first, so you cant have a climbing wall
  // down"): seen from the landing tile, a wall's LOW side must come first. A wall whose high side is nearer the start is removed when its low side is
  // reachable another way (a loop); if it is the only way it stays and is counted (G._wallsDown)
  { doorCache = null; const W0 = world(), byId0 = new Map(W0.tiles.map((e) => [e.id, e]));
    const bfs = (skip) => { const dist = new Map([[first.id, 0]]), q = [first.id];
      for (let i = 0; i < q.length; i++) for (const d of W0.doors) if (d.id === q[i] && d.met && byId0.has(d.to) && d.bridge !== skip && !dist.has(d.to)) { dist.set(d.to, dist.get(q[i]) + 1); q.push(d.to); }
      return dist; };
    const rem = [], ropes = []; let down = 0, gone = 0; const all = bfs(null);
    for (const wl of S.project.entities.filter((e) => e.props && e.props.caveLink && /GWallFlexibleCave/.test(e.cls || ''))) {
      const ds = W0.doors.filter((d) => d.bridge === wl.id); if (ds.length < 2) continue;
      const lo = ds[0].z <= ds[1].z ? ds[0] : ds[1], hi = lo === ds[0] ? ds[1] : ds[0];
      if (!(all.has(hi.id) && all.has(lo.id) && all.get(hi.id) < all.get(lo.id))) continue;
      // (user 2026-11-24 "climbing ropes"): the wall becomes a ROPE on the high ledge (GString, Nintendo's Hero's Hideaway copy: pushed down from the TOP by
      // five Pikmin, then climbed both ways) - the right piece for a way you meet from above; it keeps the link, so the cave stays in one piece
      rem.push(wl, ...S.project.entities.filter((e) => /GWallCave_(From|To)/.test(e.cls || '') && Math.hypot(e.pos[0] - wl.pos[0], e.pos[1] - wl.pos[1]) < 400 && Math.abs(e.pos[2] - wl.pos[2]) < 500));
      const v = DIRV[ny(hi.yaw)] || [0, 0], rp = gameEntity('GString', [hi.x - v[0] * 60, hi.y - v[1] * 60, hi.z], ny(hi.yaw + 90), seed);
      if (rp) { rp.props._source = { map: 'Main/Area/Area010', file: 'AP_Area010_P_Objects', index: 44 }; rp.props.caveLink = [[lo.x, lo.y, lo.z], [hi.x, hi.y, hi.z]]; rp.props.caveRope = true; ropes.push(rp); }
      if (bfs(wl.id).has(lo.id)) gone++; else down++;
    }
    if (rem.length) { commit(ropes, rem, (gone + down) + ' climbing walls that went down from the start became ropes'); doorCache = null; }
    G._wallsDown = { ropes: ropes.length, wereLoops: gone, wereOnlyWay: down };
  }
  doorCache = null; const W = world(), T = W.tiles;
  await ensureSpots([...new Set(T.filter((e) => ['RM', 'CP'].includes(e.props.tile.kind)).map((e) => e.modulePkg))]);
  const byId = new Map(T.map((e) => [e.id, e])), adj = new Map(T.map((e) => [e.id, []]));
  for (const d of W.doors) if (d.met && byId.has(d.id) && byId.has(d.to)) adj.get(d.id).push(d);
  const par = new Map([[first.id, null]]), depth = new Map([[first.id, 0]]), orderT = [first.id];
  for (let i = 0; i < orderT.length; i++) for (const d of adj.get(orderT[i])) if (!par.has(d.to)) { par.set(d.to, d); depth.set(d.to, depth.get(orderT[i]) + 1); orderT.push(d.to); }
  const kids = new Map(orderT.map((id) => [id, []])); for (const id of orderT) { const d = par.get(id); if (d) kids.get(d.id).push(id); }
  const sub = (id) => { const out = [id]; for (let i = 0; i < out.length; i++) out.push(...kids.get(out[i])); return out; };
  const kindOf = (id) => (byId.get(id).props.tile || {}).kind;
  const types = new Set(start.types), onions = {}, gates = [], used = new Set([first.id]), adds = [], counts = {}, fields = [];
  const countRooms = new Set();          // rooms whose number gate counts their creatures (the creature step leaves them as they are)
  const R0 = (extra) => reachTiles(first.id, adj, [...gates, ...(extra ? [extra] : [])], types, onions);
  const put = (en) => { if (en) { adds.push(en); avoid.push(en.pos); } return en; };
  // (user 2026-11-17: a button stood on the end hole) the base, the Captain, the end and everything placed here keep 2 m apart
  const { list: startList } = startParts(), endE = endEntity(await endKind()), avoid = [...startList.map((e) => e.pos), ...(endE ? [endE.pos] : [])];
  OPENER_AVOID = avoid;
  const count = (k) => { counts[k] = (counts[k] || 0) + 1; };
  // an Onion for type t (random start): where you can get with `shut` shut; 10 wild Pikmin of its type beside it
  // HAYSTACK FIRE: tiles by walking steps from a tile, only through seams a fire starter can be carried over (not a climbing wall, rope or lift;
  // carry warps are not seams here) and only on tiles you can get to (R)
  const fireWalk = (from, R) => { const dist = new Map([[from, 0]]), q = [from];
    for (let i = 0; i < q.length; i++) for (const d of adj.get(q[i]) || []) {
      if (dist.has(d.to) || !R.has(d.to)) continue;
      if (d.bridge) { const b = S.project.entities.find((e) => e.id === d.bridge); if (b && /WallFlexible|MoveFloor|GString|Zipline|WarpCarry/.test(b.cls || '')) continue; }
      dist.set(d.to, dist.get(q[i]) + 1); q.push(d.to); }
    return dist; };
  const TS = ['Madori/Cave/Cave022/Cave022_F03', 'AP_Cave022_F03_P_Objects'];          // Nintendo's lit station (entry 5) and unlit relay stand (entry 6)
  const fireSpot = (dist, lo, hi, need) => { const L = shuffle([...dist.entries()].filter(([id, k]) => k >= lo && k <= hi && id !== first.id && ['RM', 'CP'].includes(kindOf(id)))).sort((u, v) => v[1] - u[1]);
    for (const [id] of L) { const sp = spotsOf(byId.get(id), need); if (sp.length) return { tile: id, p: sp[Math.floor(rnd() * sp.length)].slice(0, 3) }; } return null; };
  const fireOpener = (lock, c, R) => {
    const near = R.has(c.d.id) ? c.d.id : c.id, dHay = fireWalk(near, R);
    let relay = null, st = null;
    if (rnd() < 0.5) {          // an unlit bonfire 5 - 8 tiles from the haystacks, the lit one 5 - 8 tiles past it (and farther from the haystacks)
      relay = fireSpot(dHay, 5, 8, 80);
      if (relay) { const dR = fireWalk(relay.tile, R); const L = new Map([...dR].filter(([id, k]) => (dHay.get(id) ?? 0) > 8)); st = fireSpot(L, 5, 8, 100); if (!st) relay = null; }
    }
    if (!st) st = fireSpot(dHay, 5, 8, 100) || fireSpot(dHay, 3, 4, 100);
    if (!st) return false;
    const se = put(gameEntity('GTanebiStation', st.p, 0, seed, true)); if (!se) return false;
    se.props._source = { map: TS[0], file: TS[1], index: 5 }; se.props.caveFire = 'lit';
    if (relay) { const re = put(gameEntity('GTanebiStationRelay', relay.p, 0, seed, true)); if (re) { re.props._source = { map: TS[0], file: TS[1], index: 6 }; re.props.caveFire = 'relay'; count('unlit bonfires'); used.add(relay.tile); } }
    lock.opener = st.tile; used.add(st.tile); count('lit bonfires (haystacks)'); return true;
  };
  const buds = {};          // type -> tiles with a Candypop bud of it
  const budAt = (t, tile, p, tag) => {          // a Candypop bud of type t (GNoraSpawnerPongashiLock + its colour), 2 when it is the type's opener
    const en = put(gameEntity('GNoraSpawnerPongashiLock', p.slice(0, 3), 0, seed, true)); if (!en) return null;
    fields.push({ en, values: { 'Pikmin colour': PIK_CODE[t] } }); if (tag) en.props.caveMode = tag; en.props.caveBud = t;
    (buds[t] ||= []).push(tile); count('Candypop buds'); return en;
  };
  const budsNear = (t, tile, p, n, tag) => {
    const L = spotsOf(byId.get(tile), 70).map((q) => ({ q, d: Math.hypot(q[0] - p[0], q[1] - p[1]) })).filter((x) => x.d > 110).sort((u, v) => u.d - v.d);
    let made = 0; const took = [];
    for (const x of L) { if (made >= n) break; if (took.some((q) => Math.hypot(q[0] - x.q[0], q[1] - x.q[1]) < 90)) continue; if (budAt(t, tile, x.q, tag)) { made++; took.push(x.q); } }
    return made;
  };
  // a bud of type t where you can get with the gate shut (one already there counts)
  const ensureBud = (t, R) => {
    if ((buds[t] || []).some((x) => R.has(x))) return true;
    const spot = openerSpot(R, depth, byId, used, first, 90); if (!spot) return false;
    if (!budAt(t, spot.tile, spot.p, null)) return false; used.add(spot.tile); return true;
  };
  const placeOnion = (t, R) => {
    const spot = openerSpot(R, depth, byId, used, first, 130); if (!spot) return false;
    if (start.mode === 'candypop') { if (!budAt(t, spot.tile, spot.p, null)) return false; budsNear(t, spot.tile, spot.p, 1, null); onions[t] = spot.tile; used.add(spot.tile); return true; }
    const on = put(gameEntity(ONION[t], spot.p, spot.yaw, seed, true)); if (!on) return false;
    if (start.mode === 'multi') on.props.caveMode = 'onion';
    const near = spotsOf(byId.get(spot.tile), 100).map((q) => ({ q, d: Math.hypot(q[0] - spot.p[0], q[1] - spot.p[1]) })).filter((x) => x.d > 170).sort((u, v) => u.d - v.d)[0];
    const sq = near ? put(gameEntity('GNoraSpawnerPikminLock', near.q.slice(0, 3), 0, seed, true)) : null;          // its 10 wild Pikmin on clear floor next to it
    if (sq) { fields.push({ en: sq, values: { 'Wild Pikmin: how many': G.pikPer ?? 10, 'Pikmin colour': PIK_CODE[t] } }); if (start.mode === 'multi') sq.props.caveMode = 'onion'; }
    if (start.mode === 'multi') budsNear(t, spot.tile, spot.p, 2, 'bud');          // the Candypop start: 2 buds of the type on the same tile
    onions[t] = spot.tile; used.add(spot.tile); return true;
  };
  // 1. bridges: Pikmin 4 builds them with raw material from the ship (a pile's parts are carried to the ship, the bridge is built with parts fetched
  // from there - the editor's connections rule, user 2026-10-20). Each bridge gets a pile with its sections + 2 spare (a side bridge built first
  // must not use up the parts the way on needs), where you can get with that bridge not built (deepest bridges last)
  const bridgeDoors = W.doors.filter((d) => d.bridge && byId.has(d.id) && byId.has(d.to)), piles = [];
  const seen = new Set();
  for (const d of bridgeDoors.sort((x, y) => Math.min(depth.get(x.id) ?? 1e9, depth.get(x.to) ?? 1e9) - Math.min(depth.get(y.id) ?? 1e9, depth.get(y.to) ?? 1e9))) {
    if (seen.has(d.bridge)) continue; seen.add(d.bridge);
    const near = (depth.get(d.id) ?? 1e9) <= (depth.get(d.to) ?? 1e9) ? d.id : d.to, far = near === d.id ? d.to : d.id;
    const br = S.project.entities.find((e) => e.id === d.bridge), n = (br && br.props.caveBridge && br.props.caveBridge.n) || 6;
    if (br && br.props.caveLift) continue;          // a lift: open from the start
    const lock = { a: near, b: far, kind: 'bridge', opener: null, need: null, bridge: d.bridge };
    const spot = openerSpot(R0({ ...lock, shut: true }), depth, byId, used, first, 100);
    if (!spot) continue;
    const pile = put(gameEntity('GBridgeStation', spot.p, spot.yaw, seed, true)); if (!pile) continue;
    fields.push({ en: pile, values: { 'Pieces in the pile': n + 2 } }); piles.push({ tile: spot.tile, n: n + 2, lock, en: pile }); lock.cost = n;
    lock.opener = spot.tile; used.add(spot.tile); used.add(near); used.add(far); gates.push(lock); count(br && /Wall/.test(br.cls || '') ? 'climbing walls' : 'bridges');
  }
  lmark('bridges');
  // 2. gates on seams worth one: into a room, or a corridor seam with a room behind it; not on slopes or bridges; ends at one height
  const cands = orderT.filter((id) => par.get(id)).map((id) => ({ id, d: par.get(id) })).filter(({ id, d }) => {
    if (d.bridge || kindOf(id) === 'SL' || kindOf(d.id) === 'SL') return false;
    const back = W.doors.find((q) => q.id === id && q.to === d.id); if (!back || Math.abs(back.z - d.z) > 1) return false;
    return kindOf(id) === 'RM' || sub(id).some((x) => kindOf(x) === 'RM');
  });
  shuffle(cands); cands.sort((a, b) => (kindOf(b.id) === 'RM') - (kindOf(a.id) === 'RM'));          // room entrances first, like Nintendo's caves
  lmark('cands');
  const nearIds = (id) => [id, par.get(id) && par.get(id).id, ...kids.get(id)].filter(Boolean);
  // the buttons' partners that really take a Switch id (else a button would stand alone: user 2026-11-17 "a button again without partner")
  const swOk = new Set(); {
    const probe = ['GSwitchOff', 'GSwitchOnOff', 'GTriggerDoorSwitchOff', 'GFenceFall'].map((x) => gameEntity(x, [0, 0, 0], 0, seed)).filter(Boolean);
    const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/connections', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ proj: { ...S.project, entities: probe } }) }).then((x) => x.json()).catch(() => null);
    for (const e of probe) if (r && r.fields && (r.fields[e.id] || {}).switch) swOk.add(e.cls.split('.').pop().replace(/_C$/, ''));
  }
  const btnKinds = swOk.has('GSwitchOff') ? ['door', 'fence'].filter((k) => swOk.has(GATES[k].cls)) : [];
  const pool = shuffle(Object.entries({ button: btnKinds.length ? targets.button : 0, dirt: targets.dirt, electric: targets.electric, rock: targets.rock, count: targets.count, mush: targets.mush || 0, poison: targets.poison || 0, hay: targets.hay || 0, ice: targets.ice || 0, board: targets.board || 0, pull: targets.pull || 0, bag: Math.min(3, targets.bag || 0), burn: targets.burn || 0 }).flatMap(([k, n]) => Array(n).fill(k)));
  const placedN = { button: 0, dirt: 0, electric: 0, rock: 0, count: 0, mush: 0, poison: 0, hay: 0, ice: 0, board: 0, pull: 0, bag: 0, burn: 0 }; lmark('probe');
  // big rooms for the paper bags: 9+ cells, else the biggest quarter of the rooms; the most Pikmin a player can have (bags never weigh more):
  // every type at the start (also 'multi', whose every-type set is the smallest) = 10 a type, one type + Onions / 100 Pikmin = 100
  const cellsOf = (id) => { const t = byId.get(id).props.tile; return (t.W || 1) * (t.H || 1); };
  const roomIds = T.filter((e) => e.props.tile.kind === 'RM' && e.id !== first.id).map((e) => e.id);
  let bigIds = new Set(roomIds.filter((id) => cellsOf(id) >= 9)); if (bigIds.size < 3) bigIds = new Set(roomIds.sort((a, b) => cellsOf(b) - cellsOf(a)).slice(0, Math.max(3, Math.ceil(roomIds.length / 4))));
  const pikCap = start.mode === 'all' || start.mode === 'multi' ? (G.pikPer ?? 10) * start.allowed.length : 100;
  const fits = (k, c) => k === 'count' ? kindOf(c.d.id) === 'RM' && c.d.id !== first.id
    : k === 'pull' ? (kindOf(c.id) === 'WY' || kindOf(c.d.id) === 'WY') && kindOf(c.d.id) !== 'SL' && kindOf(c.id) !== 'SL'
    : k === 'burn' ? kindOf(c.id) === 'WY'
    : k === 'bag' ? bigIds.has(c.id) && placedN.bag < 3 && BAG_W.some((w) => w <= pikCap)
    : true;
  for (const c of cands) {
    if (!pool.length) break;
    if (nearIds(c.id).some((x) => used.has(x) && x !== first.id) || used.has(c.d.id) && c.d.id !== first.id) continue;          // no two gates side by side
    // the first kind in the pool that fits this seam: a number gate only at the exit of a big room (user 2026-11-17), not the start room
    const pb = pool.indexOf('bag'), pi = pb >= 0 && fits('bag', c) ? pb : pool.findIndex((k) => fits(k, c)); if (pi < 0) continue;          // (a big room's way in goes to a paper bag first: the only seams it may take)
    const want = pool[pi];
    const kind = want === 'button' ? btnKinds[Math.floor(rnd() * btnKinds.length)] : want;
    const g = GATES[kind], btn = kind === 'door' || kind === 'fence';
    const lock = { a: c.d.id, b: c.id, kind: btn ? 'door' : kind, opener: kind === 'count' ? c.d.id : null, need: g.type || null };
    let Rc = null; const Rget = () => (Rc ||= R0({ ...lock, shut: true }));          // where you get with it shut: only worked out when an opener needs a place
    if (kind === 'rock' && !types.has('Rock') && (start.mode !== 'random' || rnd() < 0.5 || !start.allowed.includes('Rock'))) lock.need = 'bombs';
    if (kind === 'board') { const L = shuffle(['Yellow', 'Winged'].filter((t) => start.allowed.includes(t))); if (!L.length) continue; lock.need = L.find((t) => types.has(t)) || L[0]; }
    if (kind === 'bag') { const L = BAG_W.filter((w) => w <= pikCap); lock.weight = L[Math.floor(rnd() * L.length)]; }
    if (lock.need && lock.need !== 'bombs' && !start.allowed.includes(lock.need)) continue;          // its type is not in play (options: Pikmin types)
    if (BUD_FOR.has(lock.need) && !ensureBud(lock.need, Rget())) continue;          // a Candypop bud of its type, reachable with the gate shut
    if (g.fire && !fireOpener(lock, c, Rget())) continue;          // haystacks: their lit bonfire (and maybe an unlit one between)
    if (lock.need && lock.need !== 'bombs' && !types.has(lock.need)) {
      if (!ONE_TYPE.has(start.mode)) continue;                                     // (never: every type at the start)
      if (onions[lock.need] ? !Rget().has(onions[lock.need]) : !placeOnion(lock.need, Rget())) continue;          // its Onion: reachable with this gate shut
    }
    if (btn || lock.need === 'bombs') {
      const spot = openerSpot(Rget(), depth, byId, used, first, btn ? 80 : 100); if (!spot) continue;
      lock.opener = spot.tile; used.add(spot.tile);
      // metal switch doors: a TOGGLE button (GSwitchOnOff, Nintendo's on/off button), a second one behind the gate below (user 2026-11-24: "for the metal
      // gates I want double buttons so you can switch them from on to off and back"); other button gates keep the one-time GSwitchOff
      const toggle = kind === 'door' && swOk.has('GSwitchOnOff');
      if (btn) { const b = put(gameEntity(toggle ? 'GSwitchOnOff' : 'GSwitchOff', [spot.p[0], spot.p[1], spot.p[2] + 32], spot.yaw, seed)); if (!b) continue; lock.button = b; lock.toggle = toggle; }
      else for (let k = 0; k < 3; k++) put(gameEntity('GBomb', [spot.p[0] + (k - 1) * 35, spot.p[1] + (k % 2) * 30, spot.p[2] + 5], 0, seed));
    }
    const a = (c.d.yaw + 90) * Math.PI / 180;
    let en = null;
    if (g.cluster) {          // mushrooms across the doorway: u along the door, v along the way in (towards the tile behind)
      const w = c.d.yaw * Math.PI / 180, made = [];
      for (const [cls, u, v] of g.cluster) { const m = gameEntity(cls, [c.d.x + u * Math.cos(a) + v * Math.cos(w), c.d.y + u * Math.sin(a) + v * Math.sin(w), c.d.z], Math.floor(rnd() * 360), seed, true); if (m) { m.props.caveGate = kind; made.push(put(m)); } }
      if (made.length < 3) { for (const m of made) adds.splice(adds.indexOf(m), 1); continue; }
      en = made[0];
    } else if (g.place) {          // the second list's objects, set like Nintendo's at its doors (measured, see GATES); w = the way in
      const w = c.d.yaw * Math.PI / 180, out = g.out || 0, at = [c.d.x + out * Math.cos(w), c.d.y + out * Math.sin(w), c.d.z + (g.up || 0)];
      const yaw = g.place === 'bag' ? c.d.yaw + (rnd() < 0.5 ? 90 : -90) : g.place === 'vent' ? Math.floor(rnd() * 360) : c.d.yaw - 90;
      en = gameEntity(g.cls, at, yaw, seed, true);
      if (en) {
        const src = g.place === 'bag' ? BAG_SRC[lock.weight >= 75 ? 100 : lock.weight >= 40 ? 50 : 30] : g.src;
        if (src) en.props._source = { map: src[0], file: src[1], index: src[2] };
        if (g.place === 'board') fields.push({ en, values: { 'Pikmin needed': 10 } });
        if (g.place === 'bag') { fields.push({ en, values: { '@Affordance/Static/74': lock.weight } }); en.props.caveBagWeight = lock.weight; }
        if (g.place === 'board') en.props.caveBoard = lock.need;
        en.props.caveGate = kind; put(en);
      }
    } else en = put(gameEntity(g.cls, [c.d.x - g.side * Math.cos(a), c.d.y - g.side * Math.sin(a), c.d.z + g.up], c.d.yaw + 90, seed));
    if (!en) continue;
    if (g.n) en.props.wallNum = g.n;
    en.props.caveDoor = [c.d.x, c.d.y, c.d.z];
    if (lock.toggle) {          // the second toggle button: on the far side of the gate, 1 - 3 m from it
      const R = Rget(), far = byId.get([c.d.id, c.d.to].find((id) => id && !R.has(id)) || c.d.to);
      const L = far ? worldSpots(far).filter((q) => { const dd = Math.hypot(q[0] - c.d.x, q[1] - c.d.y); return dd > 100 && dd < 320 && q[3] >= 60; }) : [];
      const q = L.length ? L[Math.floor(rnd() * L.length)] : null;
      const b2 = q && put(gameEntity('GSwitchOnOff', [q[0], q[1], q[2] + 32], ny(c.d.yaw + 180), seed)); if (b2) lock.button2 = b2;
    }
    if (kind === 'count') {          // its counting box over the whole room (user 2026-11-17), a few enemies of one kind in the room to count
      const room = byId.get(c.d.id), t = tileByPkg.get(room.modulePkg), [x0, x1, y0, y1] = rectOf(t, room.yaw || 0);
      const cx = room.pos[0] + (x0 + x1) / 2, cy = room.pos[1] + (y0 + y1) / 2, hx = (x1 - x0) / 2, hy = (y1 - y0) / 2, gy = ny(c.d.yaw + 90), ga = gy * Math.PI / 180;
      const dx = cx - en.pos[0], dy = cy - en.pos[1];
      const [foeCls, cid] = COUNT_FOES[Math.floor(rnd() * COUNT_FOES.length)];
      en.props.numGate = { cids: [cid], loc: [+(dx * Math.cos(ga) + dy * Math.sin(ga)).toFixed(1), +(-dx * Math.sin(ga) + dy * Math.cos(ga)).toFixed(1), +(room.pos[2] - en.pos[2] + 100).toFixed(1)],
        ext: gy % 180 === 0 ? [hx, hy, 300] : [hy, hx, 300], rot: [0, 0, 0, 1], scale: [1, 1, 1] };
      const spots = spotsOf(room, 100);
      const nFoes = 3 + Math.floor(rnd() * 3), placedFoes = [];
      for (let k = 0; k < nFoes && spots.length; k++) {
        const q = spots.splice(Math.floor(rnd() * spots.length), 1)[0];
        if (placedFoes.some((p) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 150)) { k--; continue; }
        const foe = put(gameEntity(foeCls, [q[0], q[1], q[2]], Math.floor(rnd() * 360), seed, true)); if (foe) placedFoes.push(q);
      }
      if (placedFoes.length < 2) { adds.splice(adds.indexOf(en), 1); continue; }          // (a number gate with at least two to count; the foes placed stay as enemies)
      used.add(c.d.id); en.props.caveCount = placedFoes.length; countRooms.add(c.d.id);
    }
    lock.gate = en; gates.push(lock); used.add(c.id); used.add(c.d.id); pool.splice(pi, 1); placedN[want]++; lock.want = want;
    count(g.label + (lock.need === 'bombs' ? ' (bombs)' : '') + (kind === 'bag' ? ' (' + lock.weight + ')' : kind === 'board' ? ' (' + lock.need + ')' : ''));
  }
  lmark('gates');
  // 3. the Onions no gate needed yet (random start): anywhere you can get to
  if (ONE_TYPE.has(start.mode)) for (const t of start.allowed) if (!types.has(t) && !onions[t]) placeOnion(t, R0());
  // 4. RAW MATERIAL (user 2026-11-29: "make sure that the player has enough material for all the things to do. Make sure ... the player cant softlock
  // themselves with material"): the parts are shared (carried to the ship), so a player could spend one bridge's parts on another. Rule that makes
  // that harmless: every bridge / climbing wall has ITS OWN pile (its sections + 2) on its own near side with no lock at all between the pile and
  // the bridge - whenever you can stand at a bridge you have had its pile and the piles of every bridge you built before, so the parts never run
  // short, whatever you build first. A bridge whose pile ended up behind a gate (gates come after the piles) gets a second pile next to it. Plus a few
  // loose piles about the cave (user: "Place material piles in the level")
  const mat = { piles: piles.length, extra: 0, loose: 0, pieces: 0, needed: 0 };
  { const lockAt = new Set(gates.flatMap((l) => [l.a + '|' + l.b, l.b + '|' + l.a]));
    const free = (from) => { const got = new Set([from]), q = [from]; for (let i = 0; i < q.length; i++) for (const d of adj.get(q[i]) || []) if (!got.has(d.to) && !lockAt.has(q[i] + '|' + d.to)) { got.add(d.to); q.push(d.to); } return got; };
    const pileIn = (C, need, near) => { const L = [near, ...[...C].filter((id) => id !== near)].filter((id) => byId.has(id) && id !== first.id);
      L.sort((a, b) => (['RM', 'CP'].includes(kindOf(b)) - ['RM', 'CP'].includes(kindOf(a))));
      for (const id of L) { const sp = spotsOf(byId.get(id), need); if (sp.length) return { tile: id, p: sp[Math.floor(rnd() * sp.length)].slice(0, 3) }; } return null; };
    for (const l of gates.filter((x) => x.kind === 'bridge')) {
      mat.needed += l.cost || 0;
      // (both sides when the far one is reachable round a loop: whichever side you stand on, its pile is there)
      for (const side of [l.a, l.b]) {
        if (side === l.b && !R0({ ...l, shut: true }).has(l.b)) continue;
        const C = free(side);
        if (piles.some((q) => q.lock === l && C.has(q.tile))) continue;
        const sp = pileIn(C, 100, side) || pileIn(C, 80, side) || pileIn(C, 55, side); if (!sp) { count('bridges whose own pile is not beside them'); continue; }
        const pe = put(gameEntity('GBridgeStation', sp.p, Math.floor(rnd() * 4) * 90, seed, true)); if (!pe) continue;
        fields.push({ en: pe, values: { 'Pieces in the pile': (l.cost || 6) + 2 } }); piles.push({ tile: sp.tile, n: (l.cost || 6) + 2, lock: l, en: pe }); mat.extra++;
      }
    }
    const R = R0(), nLoose = Math.max(2, Math.round(T.length / 70));
    for (let k = 0; k < nLoose; k++) { const spot = openerSpot(R, depth, byId, used, first, 100); if (!spot) break;
      const pe = put(gameEntity('GBridgeStation', spot.p, spot.yaw, seed, true)); if (!pe) continue; const n = 3 + Math.floor(rnd() * 4);
      fields.push({ en: pe, values: { 'Pieces in the pile': n } }); piles.push({ tile: spot.tile, n, lock: null, en: pe }); used.add(spot.tile); mat.loose++; }
    mat.pieces = piles.reduce((a, q) => a + q.n, 0);
  }
  // each button and its door: one Switch id (the field the game reads, found by the editor's connections reader)
  const pairs = gates.filter((l) => l.button);
  if (pairs.length) {
    const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/connections', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ proj: { ...S.project, entities: pairs.flatMap((l) => [l.button, l.gate, ...(l.button2 ? [l.button2] : [])]) } }) }).then((x) => x.json()).catch(() => null);
    let n = 0;
    for (const l of pairs) {
      const id = 'cave' + String(++n).padStart(3, '0'), fb = r && r.fields && (r.fields[l.button.id] || {}).switch, fg = r && r.fields && (r.fields[l.gate.id] || {}).switch;
      if (!fb || !fg) {          // never a button on its own: the pair goes, its seam stays open
        log('a button and its gate could not be linked (no Switch id field): both left out', 'warn');
        for (const e of [l.button, l.gate]) { const ix = adds.indexOf(e); if (ix >= 0) adds.splice(ix, 1); }
        gates.splice(gates.indexOf(l), 1); placedN[l.want]--; continue;
      }
      for (const [e, f] of [[l.button, fb], [l.gate, fg]]) e.props.blobEdits = [{ sec: f.sec, part: f.part, off: f.off, type: f.type, old: f.old, value: id }];
      if (l.button2) { const f2 = r && r.fields && (r.fields[l.button2.id] || {}).switch;
        if (f2) l.button2.props.blobEdits = [{ sec: f2.sec, part: f2.part, off: f2.off, type: f2.type, old: f2.old, value: id }];
        else { const ix = adds.indexOf(l.button2); if (ix >= 0) adds.splice(ix, 1); l.button2 = null; } }
      l.switchId = id;
    }
  }
  // the Onions: carried home by a small squad (the game's 3 - 100 carriers would make most of them impossible with 10 Pikmin)
  if (start.mode === 'onion' || start.mode === 'multi') {
    const tw = (S.project.classTweaks ||= []);
    for (const t of PIKMIN_TYPES) { const it = libItem(ONION[t]); if (!it) continue;
      for (const [key, value] of [['carryMin', 5], ['carryMax', 10]]) { const o = tw.find((x) => x.cls === it.cls && x.key === key); if (o) o.value = value; else tw.push({ cls: it.cls, key, value }); } }
  }
  lmark('pairs');
  if (adds.length) commit(adds, [], 'cave gates, bridges and Onions'); lmark('commit');
  LOCKS = { start: first.id, adj, gates: gates.map((l) => ({ a: l.a, b: l.b, kind: l.kind, need: l.need, opener: l.opener, gate: l.gate && l.gate.id, button: l.button && l.button.id, switchId: l.switchId })), types: [...types], onions: { ...onions }, tiles: T.length };
  const behind = gates.filter((l) => l.opener && gates.some((o) => o !== l && sub(o.b).includes(l.opener))).length;
  const onionDepth = {}; for (const [t, tile] of Object.entries(onions)) onionDepth[t] = gates.filter((o) => sub(o.b).includes(tile)).length;
  OPENER_AVOID = []; WSPOTS.clear(); lmark('end');
  return { lph, counts, behind, n: gates.length, onions: onionDepth, fields, placedN: { ...placedN }, countRooms, material: mat };
}
// fields of new objects (how many Pikmin, their colour, the pieces in a pile): the editor's own reading of the object's data
const FIELD_LAYOUT = new Map();          // a class's field layout (the same for every new object of it): read once per session, all classes at once
async function setGenFields(list) {
  const lk = (en) => en.cls + (en.props && en.props._source ? '@' + JSON.stringify(en.props._source) : '');          // a copied game entry has its own layout
  const need = [...new Map(list.filter((x) => !FIELD_LAYOUT.has(lk(x.en))).map((x) => [lk(x.en), x.en])).values()];
  await Promise.all(need.map((en) => fetch('/api/project/' + encodeURIComponent(S.name) + '/params', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: { ...en, props: { ...en.props, blobEdits: [] } } }) })
    .then((x) => x.json()).catch(() => null).then((d) => { if (d && d.blocks) FIELD_LAYOUT.set(lk(en), d); })));
  for (const { en, values } of list) {
    const d = FIELD_LAYOUT.get(lk(en));
    const F = []; for (const b of (d && d.blocks) || []) for (const f of b.fields || []) F.push({ ...f, sec: f.sec ?? b.sec, part: f.part ?? b.part });
    const edits = [];
    for (const [label, value] of Object.entries(values)) {
      const at = label[0] === '@' ? label.slice(1).split('/') : null;          // '@sec/part/off': a field the editor has no name for (paper bag weight)
      const f = at ? F.find((x) => x.sec === at[0] && x.part === at[1] && +x.off === +at[2]) : F.find((x) => x.label === label);
      if (!f) { log(en.name + ': no field "' + label + '" to set', 'warn'); continue; }
      edits.push({ sec: f.sec, part: f.part, off: f.off, type: f.type, old: f.old ?? f.value, value: typeof value === 'function' ? value(f.value) : value });          // a function: from the game's value (creature health x)
    }
    en.props.blobEdits = [...(en.props.blobEdits || []).filter((x) => !edits.some((y) => y.sec === x.sec && y.part === x.part && +y.off === +x.off)), ...edits];
  }
  if (list.length) markDirty('json');
}
// decorations under a placed object go (user 2026-11-17: "make sure they dont clip into things"): the tile's own moss, stones, plants ... within
// reach of a gate, button, pile, bombs, Onion, wild Pikmin, enemy, lift or bridge pad; one step with the cave
function clearDecorUnder(seed) {
  const objs = S.project.entities.filter((e) => e.props && e.props.caveGen && e.kind !== 'module');
  const r = (e) => /Gate|Door|Fence|MoveFloor|Bridge|Wall/.test(e.cls || '') ? 160 : /Onyon/.test(e.cls || '') ? 150 : 110;
  const gone = S.project.entities.filter((d) => d.props && d.props.tile && d.props.tile.kind === 'DC' && objs.some((o) => Math.hypot(o.pos[0] - d.pos[0], o.pos[1] - d.pos[1]) < r(o) && Math.abs(o.pos[2] - d.pos[2]) < 150));
  if (gone.length) commit([], gone, 'room for the cave objects (' + gone.length + ' decorations)');
  return gone.length;
}
// the rooms' own add-ons and water, as Nintendo uses them (user 2026-11-17: "Room 4x4 5 is missing the underfloor ... also fill things with water so
// there are some water hazards in a cave. Only do it if it can and it makes sense"): a room the game never places without its add-on gets one (Concrete
// 4x4 5: its sink, with or without water, or the dirt fill); a room the game sometimes fills with water gets one of the game's own water boxes (same
// spot, size and turn in the room) a bit more often than the game does; other add-ons (sand, blocks, tiles) now and then. Water is no lock: pools
// lie inside rooms, the way round stays dry - nothing is put on a pool's floor.
function placeRoomExtras(seed, G = genSet()) {
  const adds = []; let addons = 0, pools = 0; const wmul = G.water === 'off' ? 0 : G.water === 'more' ? 3 : 1.6;
  for (const room of S.project.entities.filter((e) => e.props && e.props.tile && e.props.tile.kind === 'RM' && e.kind === 'module')) {
    const t = tileByPkg.get(room.modulePkg), ex = t && t.extras; if (!ex || !ex.sets.length) continue;
    const needs = ex.sets.length === ex.n && ex.sets.every((x) => x.addon);
    const chance = needs ? 1 : Math.min(G.water === 'more' ? 0.9 : 0.6, wmul * ex.sets.length / ex.n);
    if (rnd() >= chance) continue;
    // (user 2026-11-29: "Dont place deep water in cave only normal water") a set with a deep box is never used (none of Nintendo's room sets has one today)
    const sets = (G.water === 'off' ? ex.sets.filter((x) => !x.water.length) : ex.sets).filter((x) => !x.water.some((w) => /Deep/.test(w.cls || ''))); if (!sets.length) continue;          // (options: no water pools)
    const set = sets[Math.floor(rnd() * sets.length)], theme = room.props.tile.theme || themeOf(room);
    if (set.addon) { const at = tileByPkg.get(set.addon); if (at) { const en = tileEntity(at, room.pos.slice(), room.yaw || 0, theme); en.props.caveGen = seed; adds.push(en); addons++; } }
    for (const w of set.water) {
      const [x, y] = rot(w.rel[0], w.rel[1], room.yaw || 0), it = V1.LIB.items.find((i) => i.cls === w.cls) || V1.findItem(w.cls); if (!it) continue;
      const en = V1.makeEntity(it, room.pos[0] + x, room.pos[1] + y); delete en.props._needLift;
      en.pos = [+(room.pos[0] + x).toFixed(1), +(room.pos[1] + y).toFixed(1), +(room.pos[2] + w.rel[2]).toFixed(1)]; en.yaw = ny((room.yaw || 0) + w.yaw); en.scale = w.scale.slice();
      en.props._source = { ...w.src }; en.props.caveGen = seed; en.props._freshId = true; en.props.caveWaterOf = room.id; adds.push(en);
    }
    if (set.water.length) { room.props.caveWater = true; pools++; }
  }
  if (adds.length) commit(adds, [], 'room add-ons and water');
  return { addons, pools };
}
// the start Pikmin: wild Pikmin groups (10 each) in the start room, around the base
async function placeStartPikmin(first, start, seed, G = genSet()) {
  const { pod } = startParts(), c = pod ? pod.pos : first.pos;
  await ensureSpots([first.modulePkg]);
  const L = spotsOf(first, 90).map((q) => ({ q, d: Math.hypot(q[0] - c[0], q[1] - c[1]) })).filter((x) => x.d > 280).sort((a, b) => a.d - b.d);
  const adds = [], fields = [], taken = [];
  // the groups: every type (all), the one start type (onion: 10 + its Onion at the base; candypop: 100), multi: every type, the start type's group
  // tagged 'base' (the code mod makes it 100 for the Candypop start) and the others 'all'
  const groups = start.mode === 'multi' ? [start.types[0], ...start.allowed.filter((t) => t !== start.types[0])] : start.types;
  for (const t of groups) {
    const s2 = L.find((x) => taken.every((p) => Math.hypot(p[0] - x.q[0], p[1] - x.q[1]) > 170)); const p = s2 ? s2.q : [c[0] + 300, c[1], c[2]];
    taken.push(p);
    const en = gameEntity('GNoraSpawnerPikminLock', [p[0], p[1], p[2]], 0, seed, true); if (!en) { log('wild Pikmin are not in the object list', 'warn'); break; }
    adds.push(en); fields.push({ en, values: { 'Wild Pikmin: how many': start.mode === 'candypop' ? 100 : (G.pikPer ?? 10), 'Pikmin colour': PIK_CODE[t] } });
    if (start.mode === 'multi') en.props.caveMode = t === start.types[0] ? 'allonion' : 'all';
  }
  // multi: the Candypop start's own 100 of the start type (a second group, tagged 'bud')
  if (start.mode === 'multi') {
    const t = start.types[0], s4 = L.find((x) => taken.every((p) => Math.hypot(p[0] - x.q[0], p[1] - x.q[1]) > 170)), p = s4 ? s4.q : [c[0] - 300, c[1], c[2]];
    taken.push(p); const en = gameEntity('GNoraSpawnerPikminLock', [p[0], p[1], p[2]], 0, seed, true);
    if (en) { adds.push(en); fields.push({ en, values: { 'Wild Pikmin: how many': 100, 'Pikmin colour': PIK_CODE[t] } }); en.props.caveMode = 'bud'; }
  }
  // (user 2026-11-29 "spawn with the onion at the base") the start type's Onion beside the base
  if (start.mode === 'onion' || start.mode === 'multi') {
    const t = start.types[0], s3 = L.filter((x) => x.d > 380 && taken.every((p) => Math.hypot(p[0] - x.q[0], p[1] - x.q[1]) > 260))[0];
    const on = s3 && gameEntity(ONION[t], [s3.q[0], s3.q[1], s3.q[2]], 0, seed, true);
    if (on) { adds.push(on); if (start.mode === 'multi') on.props.caveMode = 'onion'; on.props.caveHomeOnion = true; } else log('no room for the home Onion beside the base', 'warn');
  }
  await setGenFields(fields);
  if (adds.length) commit(adds, [], 'start Pikmin');
  return adds.length;
}
// the tiles you can get to from the start: through every seam, a lock only once it can be opened (its opener reached, its Pikmin type at hand -
// from the start or from its Onion once reached)
function reachTiles(start, adj, gates, types, onions = {}) {
  // one walk: a seam whose lock cannot be opened yet waits; whenever the walk runs dry the waiting seams are tried again (an opener or an Onion
  // reached since) - each tile and seam is looked at a few times, not once per gate (it was the slow part: 10 - 46 s a cave)
  const key = (a, b) => a + '|' + b, at = new Map();
  for (const l of gates) { at.set(key(l.a, l.b), l); at.set(key(l.b, l.a), l); }
  const got = new Set([start]), q = [start], wait = [], have = new Set(types);
  const onionAt = new Map(Object.entries(onions).map(([t, tile]) => [tile, t]));
  const can = (l) => !l.shut && (l.need === 'bombs' || l.kind === 'door' || l.kind === 'bridge' || l.kind === 'count' ? got.has(l.opener) : !l.need || have.has(l.need));
  const take = (id) => { got.add(id); q.push(id); if (onionAt.has(id)) have.add(onionAt.get(id)); };
  for (;;) {
    while (q.length) {
      const id = q.pop();
      for (const d of adj.get(id) || []) {
        if (got.has(d.to)) continue; const l = at.get(key(id, d.to));
        if (l && !can(l)) { wait.push([d.to, l]); continue; }
        take(d.to);
      }
    }
    let more = false;
    for (let k = wait.length - 1; k >= 0; k--) { const [to, l] = wait[k]; if (got.has(to)) { wait.splice(k, 1); continue; } if (can(l)) { wait.splice(k, 1); take(to); more = true; } }
    if (!more) break;
  }
  return got;
}
// a spot for an opener in the part you can reach, on the tile's measured floor with room for it (need = clear radius, cm; user 2026-11-17: a parts
// pile stood in a dead end's wall - "make sure they dont clip into things"): a dead end (where Nintendo puts most buttons, the spot nearest its
// middle, turned like its door) or a room (any roomy spot); deeper in the cave rather than at the start, at random among the deeper half
let OPENER_AVOID = [];
const WSPOTS = new Map();          // a tile's floor spots in the world (computed once per tile and pose)
const worldSpots = (e) => { const k = e.id + '@' + e.pos.join(',') + '@' + (e.yaw || 0); let L = WSPOTS.get(k);
  if (!L) { L = (SPOTS.get(e.modulePkg) || []).map((sp) => { const [x, y] = rot(sp[0], sp[1], e.yaw || 0); return [e.pos[0] + x, e.pos[1] + y, e.pos[2] + sp[2], sp[3] || 0]; }); WSPOTS.set(k, L); } return L; };
const spotFree = (e, q, need) => q[3] >= need && !(e.props.caveWater && q[2] < e.pos[2] - 20) && OPENER_AVOID.every((a) => Math.hypot(a[0] - q[0], a[1] - q[1]) > 200 || Math.abs(a[2] - q[2]) > 150);
const spotsOf = (e, need) => worldSpots(e).filter((q) => spotFree(e, q, need));
const MAXC = new Map(); const maxClear = (e) => { let v = MAXC.get(e.modulePkg); if (v == null) { v = Math.max(0, ...(SPOTS.get(e.modulePkg) || []).map((sp) => sp[3] || 0)); MAXC.set(e.modulePkg, v); } return v; };
function openerSpot(R, depth, byId, used, first, need = 90) {
  // quick: the tile's widest floor clearance first (kept), the tile's own spots only for the tile picked (scanning every tile against every placed
  // object was the slow part)
  const ok = (id) => { const e = byId.get(id); return !!e && ['CP', 'RM'].includes(e.props.tile.kind) && !(tileByPkg.get(e.modulePkg) || {}).plug && maxClear(e) >= need; };
  let L = [...R].filter((id) => !used.has(id) && ok(id));
  if (!L.length) L = [...R].filter((id) => id !== first.id && ok(id));          // a tile with an opener already
  if (!L.length) return null;
  L.sort((a, b) => depth.get(b) - depth.get(a));
  const pool = L.slice(0, Math.max(1, Math.ceil(L.length / 2))), order = [...pool.map((x) => [x, rnd()]).sort((a, b) => a[1] - b[1]).map((x) => x[0]), ...L.slice(pool.length)];
  let id = null, S2 = null;
  for (const c of order) { const sp = spotsOf(byId.get(c), need); if (sp.length) { id = c; S2 = sp; break; } }
  if (!id) return null;
  const e = byId.get(id), t = tileByPkg.get(e.modulePkg), [a0, b0, c0, d0] = rectOf(t, e.yaw || 0), mx = e.pos[0] + (a0 + b0) / 2, my = e.pos[1] + (c0 + d0) / 2;
  if (e.props.tile.kind === 'CP') {
    const d = doorsOf(connsOfEntity(e), e.pos, e.yaw || 0)[0], q = S2.sort((u, v) => Math.hypot(u[0] - mx, u[1] - my) - Math.hypot(v[0] - mx, v[1] - my))[0];
    return { tile: id, p: q.slice(0, 3), yaw: d ? d.yaw : 0 };
  }
  const q = S2[Math.floor(rnd() * S2.length)];
  return { tile: id, p: q.slice(0, 3), yaw: [0, 90, 180, 270][Math.floor(rnd() * 4)] };
}
// the playthrough check: from the start, open every lock as soon as you can; everything must be reached
export function cavePlaythrough() {
  if (!LOCKS) return null;
  const types = new Set(LOCKS.types), gates = LOCKS.gates.map((g) => ({ ...g })), on = LOCKS.onions;
  const got = reachTiles(LOCKS.start, LOCKS.adj, gates, types, on);
  let steps = 0; const open = new Set();
  let reach = reachTiles(LOCKS.start, LOCKS.adj, gates.map((g) => ({ ...g, shut: true })), types, on);
  for (let k = 0; k < gates.length + 1; k++) {
    const have = new Set([...types, ...Object.entries(on).filter(([, tile]) => reach.has(tile)).map(([t]) => t)]);
    const now = gates.filter((g) => !open.has(g) && (g.need === 'bombs' || g.kind === 'door' || g.kind === 'bridge' || g.kind === 'count' ? reach.has(g.opener) : !g.need || have.has(g.need)) && (reach.has(g.a) || reach.has(g.b)));
    if (!now.length) break; for (const g of now) open.add(g); steps += now.length;
    reach = reachTiles(LOCKS.start, LOCKS.adj, gates.map((g) => ({ ...g, shut: !open.has(g) })), types, on);
  }
  const ownSide = gates.filter((g) => g.opener && !reachTiles(LOCKS.start, LOCKS.adj, gates.map((x) => ({ ...x, shut: x === g })), types, on).has(g.opener)).length;
  const onionOwn = gates.filter((g) => g.need && on[g.need] && !reachTiles(LOCKS.start, LOCKS.adj, gates.map((x) => ({ ...x, shut: x === g })), types, on).has(on[g.need])).length;
  return { solvable: got.size === LOCKS.tiles, reached: got.size, tiles: LOCKS.tiles, missing: LOCKS.tiles - got.size, steps, gates: gates.length, openerBehindOwnGate: ownSide, onionBehindOwnGate: onionOwn, onions: Object.keys(on).length };
}
// ---------------------------------------------------------------- creatures and treasures (Colossal Caverns, user 2026-11-17 / 2026-11-24: "one giant
// floor with every enemy and treasure"). From the game's own data (backend cavetiles.colossal_pool): every creature Nintendo places in caves at least
// once; the bosses (MaxLife 2500 and over, a few big ones under it) one per big room, the biggest rooms first; water creatures only on a pool's floor;
// the rest spread over the rooms (Settings: creatures per room) - the commoner a creature is in the game's caves, the more often. Never in the start
// room or near the base, a gate, a button, a pile or an Onion; the rooms of number gates keep only what their gate counts.
// Treasures: every cave treasure the Pikmin can carry (its carry weight at most 10 per type you can have), only on tiles from where the way to the
// base never goes DOWN a climbing wall or a lift (carriers walk; Nintendo never puts a treasure up there either), deeper = worth more, some buried.
let POOL = null;
const lifePool = async () => { const sl = ((S.project && S.project.slot) || {}).map || ''; if (!POOL || POOL._slot !== sl) { POOL = await fetch('/api/cavetiles/colossal?slot=' + encodeURIComponent(sl)).then((r) => r.json()); POOL._slot = sl; } return POOL; };
const TREASURE_FOOT = (w) => (w <= 3 ? 50 : w <= 10 ? 70 : w <= 20 ? 90 : w <= 40 ? 120 : 150);
const FOE_FOOT = { boss: 260, big: 140, small: 85 };
const NODROP = /^(GTobinko|GBaby|GKurage|GSarai|GHanachirashi|GHambo|GKareHambo|GShako|GBikkuri|GNiseZako|GSuitori|GFutakuchi)/;          // fliers, floaters and hiders: no falling traps
// GRIND RAILS (user 2026-11-24: "... grind rails"): ziplines (GZiplineSplineMesh) from a high room down to a lower one, planned by the editor's own
// zipline planner (backend zipline.plan: the wire over the ground, landing checks) on the saved cave; only kept when every check passes
async function placeZiplines(seed, G) {
  // (2026-11-25: the editor's planner reads floors from the saved project and does not see the cave tiles' own floors - "no ground" every time; and
  // Nintendo's tiles are closed rock boxes, so a wire between two rooms always hits rock) INSIDE ONE ROOM with its own height difference: from a high
  // ledge down to the room's lower floor, the planner's own wire shape (zipline.wire_points), checked against the room's floor spots (never through
  // the ground), the end 10 cm under the landing floor like Nintendo's
  const want = Math.max(0, Math.round(G.ziplines ?? 3)); if (!want) return 0;
  doorCache = null;
  const W = world(), rooms = shuffle(W.tiles.filter((e) => e.props.tile.kind === 'RM' && !e.props.caveWater)), adds = [], fails = {};
  const wire = (D, zEnd) => { D = Math.max(D, 120); const m = Math.max(2, Math.min(12, Math.round((D - 44) / 250))), sag = Math.min(0.08 * D, 0.45 * Math.max(-zEnd, 0) + 20);
    const pts = [[0, 0, 0], [44, 0, 0]]; for (let i = 1; i <= m; i++) { const u = i / m; pts.push([44 + u * (D - 44), 0, zEnd * u - sag * 4 * u * (1 - u)]); } return pts; };
  let made = 0, tried = 0;
  for (const room of rooms) {
    if (made >= want) break;
    const S2 = worldSpots(room); if (S2.length < 20) continue;
    const zs = S2.map((q) => q[2]), zmin = Math.min(...zs), zmax = Math.max(...zs); if (zmax - zmin < 150) { fails.flat = (fails.flat || 0) + 1; continue; }
    tried++;
    const highs = shuffle(S2.filter((q) => q[2] >= zmin + 150 && q[3] >= 80)).slice(0, 12); let ok = null;
    for (const a of highs) {
      const lows = S2.filter((q) => a[2] - q[2] >= 150 && a[2] - q[2] <= 600 && q[3] >= 100 && Math.hypot(q[0] - a[0], q[1] - a[1]) >= 500 && Math.hypot(q[0] - a[0], q[1] - a[1]) <= 1500);
      for (const b of shuffle(lows).slice(0, 8)) {
        const dx = b[0] - a[0], dy = b[1] - a[1], D = Math.hypot(dx, dy), yaw = Math.atan2(dy, dx) * 180 / Math.PI, c = dx / D, s = dy / D;
        const pos = [a[0], a[1], a[2] - 3], rel = wire(D, b[2] - 10 - pos[2]);
        const path = rel.map(([x, y, z]) => [+(pos[0] + x * c - y * s).toFixed(1), +(pos[1] + x * s + y * c).toFixed(1), +(pos[2] + z).toFixed(1)]);
        // under the wire (every 40 cm, past the block and before the landing): no floor spot higher than the wire
        let clear = true;
        for (let i = 1; i < path.length - 1 && clear; i++) { const p0 = path[i], p1 = path[i + 1];
          for (let t = 0; t < 1 && clear; t += 40 / Math.max(40, Math.hypot(p1[0] - p0[0], p1[1] - p0[1]))) {
            const x = p0[0] + (p1[0] - p0[0]) * t, y = p0[1] + (p1[1] - p0[1]) * t, z = p0[2] + (p1[2] - p0[2]) * t;
            if (Math.hypot(x - b[0], y - b[1]) < 120) continue;
            if (S2.some((q) => Math.abs(q[0] - x) < 35 && Math.abs(q[1] - y) < 35 && q[2] > z + 5)) clear = false; } }
        if (!clear) { fails.ground = (fails.ground || 0) + 1; continue; }
        ok = { pos, yaw, path }; break;
      }
      if (ok) break;
    }
    if (!ok) continue;
    const it = libItem('GZiplineSplineMesh'); if (!it) { fails.noClass = 1; break; }
    const en = V1.makeEntity(it, ok.pos[0], ok.pos[1]); en.pos = ok.pos.map((v) => +v.toFixed(1)); en.yaw = +ok.yaw.toFixed(1); delete en.props._needLift;
    en.props.path = ok.path; en.props.caveGen = seed; en.props.caveLife = 'zipline'; adds.push(en); made++;
  }
  // (2026-11-25: the cave rooms are flat - 47 of 47 under 1.5 m inside) SHORT DROPS from the top of a climbing wall: the block at the ledge edge, the
  // wire out over the wall and down into the tile below (2.5 - 6 m, at least 1.5 m lower, within 30 degrees of straight out) - climb up, zip back down
  for (const wl of shuffle(S.project.entities.filter((e) => e.props && e.props.caveLink && /GWallFlexibleCave/.test(e.cls || '')))) {
    if (made >= want) break;
    const ds = W.doors.filter((d) => d.bridge === wl.id); if (ds.length < 2) continue;
    const lo = ds[0].z <= ds[1].z ? ds[0] : ds[1], hi = lo === ds[0] ? ds[1] : ds[0], loT = W.tiles.find((e) => e.id === lo.id); if (!loT) continue;
    const ox = lo.x - hi.x, oy = lo.y - hi.y, ol = Math.hypot(ox, oy) || 1, v = DIRV[ny(hi.yaw)] || [ox / ol, oy / ol];
    // the tile below and the tiles joined to it (open doorways - no roof in a cave): the landing may be 1 - 2 tiles further along
    const nb = new Set([loT.id]); for (const d of W.doors) if (d.met && nb.has(d.id) && d.to && d.to !== hi.id) nb.add(d.to);
    for (const d of W.doors) if (d.met && nb.has(d.id) && d.to && d.to !== hi.id) nb.add(d.to);
    const a = [hi.x - v[0] * 25, hi.y - v[1] * 25, hi.z], lowS = W.tiles.filter((e) => nb.has(e.id) && Math.abs(e.pos[2] - loT.pos[2]) < 120).flatMap((e) => worldSpots(e));
    const L = lowS.filter((q) => { const dx = q[0] - a[0], dy = q[1] - a[1], D = Math.hypot(dx, dy); if (D < 250 || D > 600 || a[2] - q[2] < 150 || q[3] < 80) return false;
      return (dx * v[0] + dy * v[1]) / D > Math.cos(Math.PI / 6); });
    tried++;
    let ok = null;
    for (const b of shuffle(L).slice(0, 10)) {
      const dx = b[0] - a[0], dy = b[1] - a[1], D = Math.hypot(dx, dy), c = dx / D, s2 = dy / D, pos = [a[0], a[1], a[2] - 3], rel = wire(D, b[2] - 10 - pos[2]);
      const path = rel.map(([x, y, z]) => [+(pos[0] + x * c - y * s2).toFixed(1), +(pos[1] + x * s2 + y * c).toFixed(1), +(pos[2] + z).toFixed(1)]);
      const bad = path.slice(2, -1).some((p) => lowS.some((q) => Math.abs(q[0] - p[0]) < 35 && Math.abs(q[1] - p[1]) < 35 && q[2] > p[2] + 5));
      if (bad) { fails.wallGround = (fails.wallGround || 0) + 1; continue; }
      ok = { pos, yaw: Math.atan2(dy, dx) * 180 / Math.PI, path }; break;
    }
    if (!ok) { fails.wallNoLanding = (fails.wallNoLanding || 0) + (L.length ? 0 : 1); continue; }
    const it = libItem('GZiplineSplineMesh'); if (!it) break;
    const en = V1.makeEntity(it, ok.pos[0], ok.pos[1]); en.pos = ok.pos.map((x) => +x.toFixed(1)); en.yaw = +ok.yaw.toFixed(1); delete en.props._needLift;
    en.props.path = ok.path; en.props.caveGen = seed; en.props.caveLife = 'zipline'; en.props.caveZipFromWall = wl.id; adds.push(en); made++;
  }
  if (adds.length) commit(adds, [], made + ' ziplines');
  return { made, tried, fails };
}
async function placeLife(seed, first, G, start, locks) {
  const P = await lifePool().catch(() => null); if (!P || !P.foes) { log('the creature and treasure list could not be read', 'warn'); return null; }
  doorCache = null; const W = world(), T = W.tiles, byId = new Map(T.map((e) => [e.id, e]));
  await ensureSpots([...new Set(T.filter((e) => ['RM', 'CP', 'WY'].includes(e.props.tile.kind)).map((e) => e.modulePkg))]);
  const adj = new Map(T.map((e) => [e.id, []]));
  for (const d of W.doors) if (d.met && byId.has(d.id) && byId.has(d.to)) adj.get(d.id).push(d);
  const depth = new Map([[first.id, 0]]), q = [first.id];
  for (let i = 0; i < q.length; i++) for (const d of adj.get(q[i])) if (!depth.has(d.to)) { depth.set(d.to, depth.get(q[i]) + 1); q.push(d.to); }
  // what is in the way: the base, the end, every gate, button, pile, Onion, wild Pikmin, bridge and lift (2 m), and each other
  const { list: startList } = startParts(), endE = endEntity(await endKind());
  const busy = [...startList.map((e) => e.pos), ...(endE ? [endE.pos] : []), ...S.project.entities.filter((e) => e.props && e.props.caveGen && e.kind !== 'module' && e.kind !== 'prop' && !(e.props.tile && e.props.tile.kind === 'DC') && !/WaterBox|SwampBox/.test(e.cls || '')).map((e) => e.pos)];          // (2026-11-24: the 1,500 pebbles counted as busy - treasures (39 of 120) and carry-warp pads (2 of 6) found no floor)
  const pod = (startList.find((e) => /GPod/.test(e.cls || '')) || {}).pos || first.pos;
  const placed = [], adds = [];
  // carry warps (Nintendo's GWarpCarryFloorCave pair next to its climbing wall in Cave018 floor 1, with its GInvisibleWallForWarpCarry under each pad):
  // at every climbing wall and lift one pad in the high room by its door and one in the low corridor, sharing a Warp id - what carriers bring onto
  // one comes out of the other, so treasures from up there can go home. Pad 28 cm over the floor, the invisible wall on the floor (the game's).
  const WSRC = ['Madori/Cave/Cave018/Cave018_F00', 'AP_Cave018_F00_P_Objects'], warped = new Set(), warpAdds = [], warpFields = [], warpWhy = []; let nWarps = 0;
  if (G.warps !== false) {
    const near = (tile, at, need, avoid) => worldSpots(tile).filter((sp) => sp[3] >= need && avoid.every((a) => Math.hypot(a[0] - sp[0], a[1] - sp[1]) > 150)
      && !(tile.props.caveWater && sp[2] < tile.pos[2] - 20)).sort((u, v) => Math.hypot(u[0] - at[0], u[1] - at[1]) - Math.hypot(v[0] - at[0], v[1] - at[1]))[0];
    for (const b of S.project.entities.filter((e) => e.props && e.props.caveLink && /WallFlexible|MoveFloor|GString/.test(e.cls || ''))) {
      const ds = W.doors.filter((d) => d.bridge === b.id && byId.has(d.id)); if (ds.length < 2) { warpWhy.push(b.cls.split('.').pop() + ': ' + W.doors.filter((d) => d.bridge === b.id).length + ' doors (' + ds.length + ' on tiles)'); continue; }
      const lo = ds[0].z <= ds[1].z ? ds[0] : ds[1], hi = lo === ds[0] ? ds[1] : ds[0], loT = byId.get(lo.id), hiT = byId.get(hi.id);
      const vi = DIRV[ny(hi.yaw)], vo = DIRV[ny(lo.yaw)];          // a door's yaw points out of its own tile
      const avoid = [b.pos, ...placed.map((x) => x.p), ...busy];
      const avoid2 = [b.pos];          // second try: only clear of the wall itself (a warp must exist, or the cave behind the wall has no way home)
      const top = near(hiT, [hi.x - vi[0] * 170, hi.y - vi[1] * 170], 80, avoid) || near(hiT, [hi.x - vi[0] * 170, hi.y - vi[1] * 170], 50, avoid2), bot = near(loT, [lo.x - vo[0] * 137.5, lo.y - vo[1] * 137.5], 75, avoid) || near(loT, [lo.x - vo[0] * 137.5, lo.y - vo[1] * 137.5], 50, avoid2)
        // a lift fills its whole low corridor cell (2026-11-24: 'no floor for the bottom pad' at all 3 lifts - home cut to 17 of 591 tiles): the tile beyond it
        || (() => { for (const d of W.doors.filter((q) => q.id === lo.id && q.met && q.to !== hi.id && !q.bridge)) { const t2 = byId.get(d.to); const sp = t2 && near(t2, [d.x, d.y], 50, avoid2); if (sp) return sp; } return null; })();
      if (!top || !bot) { warpWhy.push(b.cls.split('.').pop() + ': no floor for the ' + (!top ? 'top' : '') + (!top && !bot ? ' and ' : '') + (!bot ? 'bottom' : '') + ' pad (' + worldSpots(hiT).length + ' / ' + worldSpots(loT).length + ' spots)'); continue; }
      const id = 'WarpCarryID_C' + String(++nWarps).padStart(2, '0'), pair = [];
      for (const [sp, yaw] of [[top, ny(hi.yaw + 180)], [bot, ny(lo.yaw + 180)]]) {
        const pad = gameEntity('GWarpCarryFloorCave', [sp[0], sp[1], sp[2] + 28], yaw, seed), wall = gameEntity('GInvisibleWallForWarpCarry', [sp[0], sp[1], sp[2]], yaw, seed);
        if (!pad || !wall) { pair.length = 0; break; }
        pad.props._source = { map: WSRC[0], file: WSRC[1], index: 27 }; wall.props._source = { map: WSRC[0], file: WSRC[1], index: 56 };
        pad.props.caveWarp = id; pair.push(pad, wall);
      }
      if (pair.length !== 4) { nWarps--; warpWhy.push('pad classes missing'); continue; }
      warpAdds.push(...pair); for (const x of pair) placed.push({ p: x.pos, r: 90 });
      warpFields.push({ en: pair[0], values: { 'Warp id (both ends share it)': id } }, { en: pair[2], values: { 'Warp id (both ends share it)': id } });
      warped.add(lo.id + '|' + hi.id); warped.add(hi.id + '|' + lo.id);
    }
    if (warpFields.length) await setGenFields(warpFields);
  }
  // the way home for carriers: from a tile to the start without going DOWN a climbing wall / lift (walk back from the start: up a wall is fine then)
  const oneWay = (d) => { if (!d.bridge || warped.has(d.id + '|' + d.to)) return false; const b = S.project.entities.find((e) => e.id === d.bridge); return !!b && /WallFlexible|MoveFloor|GString/.test(b.cls || ''); };
  const home = new Set([first.id]), hq = [first.id], cut = [];
  for (let i = 0; i < hq.length; i++) for (const d of adj.get(hq[i])) {
    if (home.has(d.to)) continue;
    if (oneWay(d)) { const zTo = byId.get(d.to).pos[2], zHere = byId.get(hq[i]).pos[2]; if (zTo > zHere + 50) { cut.push([hq[i], d.to, d.bridge]); continue; } }          // carried back it would go down: no
    home.add(d.to); hq.push(d.to);
  }
  const free = (p, r) => Math.hypot(p[0] - pod[0], p[1] - pod[1]) > 700 && busy.every((a) => Math.hypot(a[0] - p[0], a[1] - p[1]) > 200 || Math.abs(a[2] - p[2]) > 150)
    && placed.every((a) => Math.hypot(a.p[0] - p[0], a.p[1] - p[1]) > Math.max(r, a.r) + 40 || Math.abs(a.p[2] - p[2]) > 150);
  const allSpots = (e, need, pool) => worldSpots(e).filter((s) => s[3] >= need && (pool ? s[2] < e.pos[2] - 20 : !(e.props.caveWater && s[2] < e.pos[2] - 20)));
  // a spot in the water of a pool room (the game's water box: about 25 cm x its scale each way from its origin - measured from where Nintendo puts its
  // swimmers; they float about 30 cm over the box origin)
  const waterSpot = (e, need) => {
    const boxes = S.project.entities.filter((w) => w.props && w.props.caveWaterOf === e.id && /GWaterBox(Deep)?\./.test(w.cls || ''));
    for (let k = 0; k < 24 && boxes.length; k++) {
      const w = boxes[Math.floor(rnd() * boxes.length)], hx = 25 * (w.scale ? w.scale[0] : 1) * 0.7 - need * 0.3, hy = 25 * (w.scale ? w.scale[1] : 1) * 0.7 - need * 0.3; if (hx < 20 || hy < 20) continue;
      const [dx, dy] = rot((rnd() * 2 - 1) * hx, (rnd() * 2 - 1) * hy, w.yaw || 0), p = [w.pos[0] + dx, w.pos[1] + dy, w.pos[2] + 30];
      if (free(p, need)) return p;
    }
    return null;
  };
  const spotIn = (e, need, pool = false, middle = false) => {
    let L = allSpots(e, need, pool).filter((s) => free(s, need)); if (!L.length) return null;
    if (middle) { const t = tileByPkg.get(e.modulePkg), [a0, b0, c0, d0] = rectOf(t, e.yaw || 0), mx = e.pos[0] + (a0 + b0) / 2, my = e.pos[1] + (c0 + d0) / 2;
      L = L.sort((u, v) => (v[3] - u[3]) * 0.4 + Math.hypot(u[0] - mx, u[1] - my) - Math.hypot(v[0] - mx, v[1] - my)); return L[0]; }
    return L[Math.floor(rnd() * L.length)];
  };
  const add = (short, p, r, yaw, tag) => { const en = gameEntity(short, [p[0], p[1], p[2]], yaw ?? Math.floor(rnd() * 360), seed, true); if (!en) return null; en.props.caveLife = tag; adds.push(en); placed.push({ p, r, tag }); return en; };
  // floors and mushrooms may go under creatures (they are placed after them; 2026-11-29 first build: 0 fire floors, 0 clusters - the rooms were full)
  const SOFT = new Set(['foe', 'boss', 'partner', 'spare']);
  const freeSoft = (p, r) => Math.hypot(p[0] - pod[0], p[1] - pod[1]) > 700 && busy.every((a) => Math.hypot(a[0] - p[0], a[1] - p[1]) > 200 || Math.abs(a[2] - p[2]) > 150)
    && placed.every((a) => SOFT.has(a.tag) || Math.hypot(a.p[0] - p[0], a.p[1] - p[1]) > Math.max(r, a.r) + 40 || Math.abs(a.p[2] - p[2]) > 150);
  const skip = new Set([first.id, ...((locks && locks.countRooms) || [])]);
  const rooms = T.filter((e) => e.props.tile.kind === 'RM' && !skip.has(e.id));
  const cellsN = (e) => e.props.tile.W * e.props.tile.H;
  // the path walkers without their path and the final boss free in a room (user 2026-11-24; options 'roamers' / 'finalBoss')
  const roam = (P.roamers || []).filter((r) => (r.option === 'finalBoss' ? G.finalBoss === true : G.roamers !== false));
  let foes = [...P.foes, ...roam].filter((f) => !(G.off || []).includes(f.short)); const got = {}, missed = [];
  // (2026-11-24 live test: every creature kind + every treasure alive at once ran the game out of memory) at most G.kinds different kinds,
  // picked by the seed: about a quarter of them bosses
  if (+G.kinds > 0 && foes.length > +G.kinds) {
    const R = seeded(seed + '#kinds'), sh = (a) => { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(R() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
    const B = sh(foes.filter((f) => f.boss)), nb = Math.min(B.length, Math.max(1, Math.round(+G.kinds / 4)));
    let N = sh(foes.filter((f) => !f.boss));
    if (+G.chaos > 0) {          // (chaos: whole squads' kinds first, so the squads can be built under the cap)
      const want = []; for (const q of sh(SQUADS.slice())) for (const [k] of q.m) if (!want.includes(k)) want.push(k);
      N = [...want.map((k) => N.find((f) => f.short === k)).filter(Boolean), ...N.filter((f) => !want.includes(f.short))];
    }
    foes = [...B.slice(0, nb), ...N.slice(0, +G.kinds - nb)];
  }
  const put = (f, e, pool, need) => { const r = need || FOE_FOOT[f.size] || 90, s = pool ? (waterSpot(e, r) || spotIn(e, r, true)) : spotIn(e, r, false, f.boss); if (!s) return false;
    const en = add(f.short, s, r, null, f.boss ? 'boss' : 'foe'); if (!en) return false; en.props._room = e.id; got[f.short] = (got[f.short] || 0) + 1;
    if (f.src) { en.props._source = { ...f.src }; en.props.blobEdits = f.edits.map((x) => ({ ...x })); en.props.caveRoamer = true; }
    if (f.partner) { const s2 = spotIn(e, 60, false); if (s2 && !(f.partner === 'GPanModokiHideArea' && adds.some((x) => /PanModokiHideArea/.test(x.cls) && x.props.caveRoom === e.id))) { const pe = add(f.partner, s2, 60, null, 'partner'); if (pe) pe.props.caveRoom = e.id; } }
    return true; };
  // 1. bosses: one per big room, biggest rooms first (seeded order among rooms of one size)
  const bossRooms = new Set();
  if (G.bosses !== false) {
    // (user 2026-11-24: "can bosses only spawn in big room or everywhere", then "have the option to have bosses spawn anywhere"): big rooms (9+ cells,
    // biggest first) / any room / anywhere - corridors and dead ends too (3 tiles or more from the start; there a boss only needs 1 m of clear floor)
    const W2 = G.bossRooms === 'anywhere', minCells = G.bossRooms === 'big' || !G.bossRooms ? 9 : 4;
    const cand = shuffle([...rooms.filter((e) => cellsN(e) >= minCells && !e.props.caveWater),
      ...(W2 ? T.filter((e) => ['WY', 'CP'].includes(e.props.tile.kind) && (depth.get(e.id) || 0) > 3) : [])]);
    const big = G.bossRooms === 'any' || W2 ? cand : cand.sort((a, b) => cellsN(b) - cellsN(a));
    const needOf = (e) => (e.props.tile.kind === 'RM' ? undefined : 100);
    const bossList = foes.filter((f) => f.boss).flatMap((f) => Array(Math.max(1, Math.min(5, Math.round(G.bossCopies || 1)))).fill(f));          // (options: copies of each boss)
    // (user 2026-11-29: "not every enemy can be in the water. Some bosses can like the man-at-legs") the long-legged bosses wade: a pool room first (6 in 10)
    const WADE = new Set(['GDamagumoCannon', 'GDamagumo', 'GDiscoDamagumo', 'GOoKurage']);          // + the big Jellyfloat: it floats over the water
    for (const f of shuffle(bossList)) {
      let e = null;
      if (WADE.has(f.short) && rnd() < 0.6) e = shuffle(rooms.filter((x) => x.props.caveWater && cellsN(x) >= 4 && !bossRooms.has(x.id))).find((x) => put(f, x, true)) || null;
      if (!e) e = big.find((x) => !bossRooms.has(x.id) && put(f, x, false, needOf(x)));
      if (e) bossRooms.add(e.id); else missed.push(f.short); }
  }
  // 2. every other creature once: water ones in pools, the others in a room (no boss rooms), deeper rooms get the tougher ones
  const normal = foes.filter((f) => !f.boss), pools = rooms.filter((e) => e.props.caveWater && !bossRooms.has(e.id)), plain = rooms.filter((e) => !bossRooms.has(e.id));
  const byDepth = plain.slice().sort((a, b) => (depth.get(a.id) || 0) - (depth.get(b.id) || 0));
  for (const f of shuffle(normal.slice()).sort((a, b) => a.life - b.life)) {
    const L = f.water ? shuffle(pools.slice()) : G.curve === false ? shuffle(plain.slice()) : (() => { const k = Math.floor((normal.filter((x) => x.life < f.life).length / Math.max(1, normal.length)) * byDepth.length), lo = Math.max(0, k - 12);
      return [...shuffle(byDepth.slice(lo, k + 12)), ...shuffle(byDepth.slice())]; })();
    if (!L.some((e) => put(f, e, !!f.water))) missed.push(f.short);
  }
  // EVERY KIND, ROOM OR NOT (user 2026-11-24: "you dont need a check if they found room just place them. It is fun to see a boss too big for the
  // corridor it got placed in"): a kind that found no spot with its clearance goes on any floor spot of any tile past the landing area - corridors
  // and dead ends too, size ignored (a water kind tries a pool first)
  { const forced = [], anyT = shuffle(T.filter((x) => ['RM', 'WY', 'CP'].includes(x.props.tile.kind) && x.id !== first.id && (depth.get(x.id) || 0) > 2));
    const want2 = [...foes.filter((f) => !got[f.short]), ...missed.map((m) => foes.find((f) => f.short === m)).filter(Boolean)];          // every kind + every missed copy
    for (const f of want2) {
      if (got[f.short] && !missed.includes(f.short)) continue;
      const L = f.water ? [...shuffle(pools.slice()), ...anyT] : anyT;
      for (const e of L) {
        const sp = worldSpots(e).filter((q) => Math.hypot(q[0] - pod[0], q[1] - pod[1]) > 700); if (!sp.length) continue;
        const q = sp[Math.floor(rnd() * sp.length)], en = add(f.short, [q[0], q[1], q[2]], 40, null, f.boss ? 'boss' : 'foe'); if (!en) continue;
        en.props._room = e.id; en.props.caveSquashed = true; got[f.short] = 1; forced.push(f.short);
        const mi = missed.indexOf(f.short); if (mi >= 0) missed.splice(mi, 1);
        break;
      }
    }
    G._forcedKinds = forced; }
  // ONE SMOKY PROGG EGG (user 2026-11-24: "make 1 smokey progg egg hatches after 5 minute and also doesnt abide the rules. Also it pathfind slowly to the
  // players location", "make his range infinite and focus in on the active captain"): Nintendo's egg (Cave016 F09, route tag cleared) in one of the deepest
  // rooms; the code mod sets its hatch timer to 300 s, no entrance cutscene, and the hatched Progg's chase: search sphere the whole cave, target the player
  if (P.dodoro && G.dodoro !== false) {
    const deep = rooms.filter((e) => !bossRooms.has(e.id)).sort((a, b) => (depth.get(b.id) || 0) - (depth.get(a.id) || 0)).slice(0, 5);
    G._dodoro = libItem('GDodoroEgg') ? 'no floor spot' : 'GDodoroEgg not in the editor library';
    if (libItem('GDodoroEgg')) for (const e of [...shuffle(deep), ...shuffle(rooms.slice())]) {          // a free spot first, else any floor spot (squeezed in)
      const sp = spotIn(e, 120) || (() => { const L = worldSpots(e).filter((q) => Math.hypot(q[0] - pod[0], q[1] - pod[1]) > 700); return L.length ? L[Math.floor(rnd() * L.length)] : null; })(); if (!sp) continue;
      const en = add('GDodoroEgg', [sp[0], sp[1], sp[2]], 120, null, 'dodoroEgg'); if (!en) { G._dodoro = 'add failed'; break; }
      en.props._source = { ...P.dodoro.src }; en.props.blobEdits = P.dodoro.edits.map((x) => ({ ...x })); en.props._room = e.id; G._dodoro = 1; break; }
  }
  // SNOWFAKE FLUTTERTAIL FIRE (user 2026-11-24: "make sure there is a path to a lit bonfire for firestarters in between 6-12 tiles from it"): Nintendo's
  // own floor (Cave022 F03) puts its fire station (GTanebiStation, entry 5) 10 m from the boss and two relay stands (GTanebiStationRelay, entries
  // 6 / 7) 6 m either side of it - the flame is fetched at the station and carried to the relays. Each Fluttertail here: the station on a tile 6 - 12
  // tiles away along the tile graph (a path always exists), a room first; the two relays 4.5 - 7 m from the boss. Copies of Nintendo's entries.
  { const TS = ['Madori/Cave/Cave022/Cave022_F03', 'AP_Cave022_F03_P_Objects']; let nSt = 0, nRel = 0;
    const bossHomeTile = (id) => T.find((e) => e.id === id && ['RM', 'WY', 'CP'].includes(e.props.tile.kind));          // last resort: its own tile
    for (const b of adds.filter((x) => /GYukimushi\./.test(x.cls || ''))) {
      const home0 = b.props._room; if (!home0 || !adj.has(home0)) continue;
      const dist = new Map([[home0, 0]]), q = [home0];
      for (let i = 0; i < q.length; i++) for (const d of adj.get(q[i]) || []) if (!dist.has(d.to) && adj.has(d.to)) { dist.set(d.to, dist.get(q[i]) + 1); q.push(d.to); }
      // (user 2026-11-26: "place a lit bonfire altar at least in a 8 blocks walking distance from every frostmoth") 2 - 8 tiles along the tile graph, a room
      // first; 1 tile (the next tile) only if nothing else fits
      const ringOf = (lo, hi) => shuffle(T.filter((e) => { const k = dist.get(e.id); return k >= lo && k <= hi && ['RM', 'WY', 'CP'].includes(e.props.tile.kind) && e.id !== first.id; })).sort((u, v) => (v.props.tile.kind === 'RM') - (u.props.tile.kind === 'RM'));
      const ring = [...ringOf(2, 8), ...ringOf(1, 1), ...(bossHomeTile(home0) ? [bossHomeTile(home0)] : [])];
      for (const e of ring) { const sp = spotIn(e, 100); if (!sp) continue; const st = add('GTanebiStation', sp, 100, null, 'fire'); if (!st) break; st.props._source = { map: TS[0], file: TS[1], index: 5 }; nSt++; break; }
      const bt = T.find((e) => e.id === home0);
      for (const idx of [6, 7]) {
        const L = bt ? allSpots(bt, 70).filter((p) => free(p, 70) && Math.hypot(p[0] - b.pos[0], p[1] - b.pos[1]) > 450 && Math.hypot(p[0] - b.pos[0], p[1] - b.pos[1]) < 700) : [];
        const sp = L.length ? L[Math.floor(rnd() * L.length)] : (bt ? spotIn(bt, 70) : null); if (!sp) continue;
        const r = add('GTanebiStationRelay', sp, 70, null, 'fire'); if (r) { r.props._source = { map: TS[0], file: TS[1], index: idx }; nRel++; }
      }
    }
    G._fire = { stations: nSt, relays: nRel, frostmoths: adds.filter((x) => /GYukimushi\./.test(x.cls || '')).length }; }
  // 3. the rest: about G.foes creatures per room (bigger rooms more), picked by how common they are in the game's caves
  const weights = normal.filter((f) => !f.water).map((f) => [f, Math.sqrt(f.inCaves || 1)]), wsum = weights.reduce((a, x) => a + x[1], 0);
  const pick = () => { let r = rnd() * wsum; for (const [f, w] of weights) if ((r -= w) <= 0) return f; return weights[0][0]; };
  for (const e of plain) {
    const n = Math.round((G.foes ?? 2) * Math.sqrt(cellsN(e) / 6) * (0.6 + rnd() * 0.8)) - adds.filter((x) => x.props.caveLife === 'foe' && x.props._room === e.id).length;
    for (let k = 0; k < n; k++) { const f = pick(); put(f, e, false); }
  }
  const extraN = {};
  for (const [short, n] of Object.entries(G.devExtra || {})) {          // (dev: extra copies of chosen creatures, in random rooms)
    const f = foes.find((x) => x.short === short) || [...P.foes, ...(P.roamers || [])].find((x) => x.short === short); if (!f) { extraN[short] = 'unknown'; continue; }
    extraN[short] = 0;
    for (let k = 0; k < Math.min(50, +n || 0); k++) { const L = shuffle((f.water ? rooms.filter((e) => e.props.caveWater) : rooms).slice()).sort((u, v) => cellsN(v) - cellsN(u) + (rnd() - 0.5) * 8);          /* bigger rooms first, boss rooms too */ if (L.find((e) => put(f, e, !!f.water, f.boss ? 150 : undefined))) extraN[short]++; }          // the first room it fits in
  }
  // (user 2026-11-29: "put water enemies like the skeeter skate on the water") every pool 1 - 3 of the water kinds (POOL_WATER), more in bigger rooms
  // (user 2026-11-29: "Maybe other enemies can also be in water but some of them die" / "The jellyfloats can also be above water since they float")
  // also the kinds Nintendo itself puts in normal water boxes (all maps, box = 50 cm x its scale each way - every Skeeter Skate and Otama fall
  // inside): frogs, Awadako, Shako, Kemekuji, Futakuchi, Hambo; the Jellyfloats float over it. Never the 4 kinds whose LifeComponent has
  // bEnableWaterDamage on (GNomi, GTobinko, GUjinkoA, GUjinkoB - water hurts them)
  const WADERS = new Set(['GFrog', 'GMaroFrog', 'GAwadako', 'GShako', 'GKemekuji', 'GFutakuchi', 'GHambo', 'GKurage']), WATER_DIE = new Set(['GNomi', 'GTobinko', 'GUjinkoA', 'GUjinkoB']);
  { const w = foes.filter((f) => (f.water || WADERS.has(f.short)) && !WATER_DIE.has(f.short) && !f.boss); if (w.length) for (const e of pools) { const n = Math.max(1, Math.min(3, Math.round(Math.sqrt(cellsN(e) / 4) + rnd() - 0.3))); for (let k = 0; k < n; k++) put(w[Math.floor(rnd() * w.length)], e, true); } }
  // a few small ones in corridors and dead ends (not on the way out of the start room)
  const small = normal.filter((f) => f.size === 'small' && !f.water);
  for (const e of shuffle(T.filter((x) => ['WY', 'CP'].includes(x.props.tile.kind) && (depth.get(x.id) || 0) > 3)).slice(0, Math.round(T.length * 0.04 * (G.foes ?? 2) / 2 * (G.corridorFoes ?? 1))))
    if (small.length) put(small[Math.floor(rnd() * small.length)], e, false);
  let nFoes = adds.filter((x) => x.props.caveLife === 'foe' || x.props.caveLife === 'boss').length;
  // extras (options > Gimmicks > Extras, user 2026-11-24 "all kind of options"): hazards (the game's cave vents: fire, electrode, water geyser,
  // ice, poison; Cave006 / Cave014 / Cave007 / Cave012 have them), more wild Pikmin groups deeper in, bomb rocks lying about; never in the start room
  const HAZ = [['GHiba', 'Red'], ['GHibaDenki', 'Yellow'], ['GHibaWater', 'Blue'], ['GHibaIce', 'Ice'], ['GHibaPoison', 'White']],          /* ice vents stay (user 2026-11-24 "the ice vents are good"); cold boxes (GColdBox) never */ extraFields = [], nEx = { hazards: 0, squads: 0, bombs: 0 };
  const byDepthAll = rooms.slice().sort((a, b) => (depth.get(a.id) || 0) - (depth.get(b.id) || 0)), deepHalf = byDepthAll.slice(Math.floor(byDepthAll.length / 2));
  const exPut = (short, L, need, tag) => { for (const e of shuffle(L.slice())) { const sp = spotIn(e, need); if (!sp) continue; const en = add(short, sp, need, null, tag); if (en) return en; } return null; };
  for (let k = 0, n = Math.round(rooms.length * (+G.hazards || 0)); k < n; k++) { const [hz] = HAZ[Math.floor(rnd() * HAZ.length)]; if (exPut(hz, rooms, 90, 'hazard')) nEx.hazards++; }
  for (let k = 0, n = Math.round(+G.squads || 0); k < n; k++) {
    const A = start.allowed || PIKMIN_TYPES, t = A[Math.floor(rnd() * A.length)], en = exPut('GNoraSpawnerPikminLock', deepHalf.length ? deepHalf : rooms, 100, 'squad');
    if (en) { extraFields.push({ en, values: { 'Wild Pikmin: how many': G.pikPer ?? 10, 'Pikmin colour': PIK_CODE[t] } }); nEx.squads++; }
  }
  for (let k = 0, n = Math.round(+G.bombs || 0); k < n; k++) if (exPut('GBomb', rooms, 60, 'bomb')) nEx.bombs++;
  // 4. treasures: what the Pikmin can carry (10 of each type you can have), on tiles with a walk home; deeper = worth more; some buried
  const cap = G.devHeavy ? 1e9 : Math.min((G.pikPer ?? 10) * (start.allowed || PIKMIN_TYPES).length, G.maxWeight > 0 ? G.maxWeight : 1e9);          // what the Pikmin in play can carry (options: heaviest treasure)
  let tre = P.treasures.filter((t) => t.weight <= cap && !(G.offTreasures || []).includes(t.short));
  const tooHeavy = P.treasures.filter((t) => t.weight > cap).map((t) => t.short);
  if (G.treasures !== 'all') tre = shuffle(tre.slice()).slice(0, Math.max(0, +G.treasures || 0));
  // every treasure exactly once in the whole cave, one inside each boss (user 2026-11-24): each creature's drop list is written here - the game's
  // other drops kept, its own treasures out (16 creatures drop one in the game, some a Shipwreck Tale ship part), and each boss gets one of the most
  // valuable treasures (a boss's own treasure slot keeps Nintendo's settings, only the treasure changes); those are not placed on the floor
  const byShort = new Map([...P.foes, ...(P.roamers || [])].map((f) => [f.short, f])), isT = (d) => /\/Otakara\//.test(d.cls || '');
  const rich = shuffle(tre.slice().sort((a, b) => b.value - a.value).slice(0, Math.max(8, Math.round(tre.length / 3))));
  const inBoss = new Set(); let bossT = 0; const noList = [];
  for (const en of adds.filter((x) => x.props.caveLife === 'foe' || x.props.caveLife === 'boss')) {
    const f = byShort.get((en.cls || '').split('.').pop().replace(/_C$/, '')), D = f && f.drops;
    if (!D) { if (en.props.caveLife === 'boss') noList.push(f ? f.short : en.cls); continue; }
    const spec = D.filter((d) => !isT(d)).map((d) => ({ ...d }));
    if (en.props.caveLife === 'boss' && G.bossTreasure !== false) {
      const t = rich.find((x) => !inBoss.has(x.short)), it = t && libItem(t.short);
      if (it) { const own = D.find(isT); spec.push(own ? { ...own, cls: it.cls, min: 1, max: 1, chance: 1 } : { cls: it.cls, min: 1, max: 1, chance: 1, flags: 0 }); inBoss.add(t.short); bossT++; en.props.caveTreasure = t.short; }
    }
    if (spec.length !== D.length || D.some(isT)) en.props.drops = spec;
  }
  tre = tre.filter((t) => !inBoss.has(t.short));
  // (user 2026-11-24 "make the carry path visible in the debug") what the drone view / Dev menu draws: tiles with a carry way home, the climbs
  // that cut it (no carry warp), the warp pairs
  CT.carry = { why: warpWhy, home: [...home], cut: cut.filter((c, i) => cut.findIndex((x) => x[2] === c[2]) === i), warps: warpAdds.filter((x) => x.props.caveWarp && /GWarpCarryFloorCave/.test(x.cls || '')).map((x) => [x.props.caveWarp, x.pos]), at: Date.now() };
  const spotsT = T.filter((e) => home.has(e.id) && e.id !== first.id && ['RM', 'CP'].includes(e.props.tile.kind) && !(tileByPkg.get(e.modulePkg) || {}).plug)
    .sort((a, b) => (depth.get(a.id) || 0) - (depth.get(b.id) || 0));
  const order = shuffle(tre.slice()).sort((a, b) => a.value - b.value + (rnd() - 0.5) * 6);
  let nT = 0, nBur = 0; const lostT = [];
  for (let i = 0; i < order.length; i++) {
    const t = order[i], r = TREASURE_FOOT(t.weight), k = Math.floor(i / Math.max(1, order.length) * spotsT.length), lo = Math.max(0, k - 15);
    const L = G.valueCurve === false ? shuffle(spotsT.slice()) : [...shuffle(spotsT.slice(lo, k + 15)), ...shuffle(spotsT.slice())];
    let ok = false;
    for (const e of L) {
      if (e.props.tile.kind === 'CP' && adds.filter((x) => x.props.caveLife === 'treasure' && x.props._tile === e.id).length >= 2) continue;          // two at most in a dead end
      const s = spotIn(e, r, false, e.props.tile.kind === 'CP'); if (!s) continue;
      const en = add(t.short, s, r, null, 'treasure'); if (!en) break; en.props._tile = e.id;
      if (t.weight <= 20 && rnd() < (G.buried ?? 0.25)) { const dig = t.weight <= 3 ? 'S' : 'Under'; en.props.buried = true; en.props.digSize = dig; if (dig === 'Under') en.props.digHidden = true; delete en.props._needLift; nBur++; }
      ok = true; nT++; break;
    }
    if (!ok) lostT.push(t.short);
  }
  // CHAOS - after the treasures, so they keep their spots (first build: 29 treasures of 120) (user 2026-11-24: "figure out what players liked and implement it to give a chaotic and interesting experience"). What PikHacker's Pikmin 2
  // Colossal Caverns does (pikminfanon): ~290 enemies + hazards + 201 treasures on ONE floor of mostly small units, 9 fire geysers + 9 gas pipes + 9
  // wires + 8 boulders + 8 bomb rocks + 8 nectar eggs + Candypop Buds, roaming Groinks / Cannon Larvae / Waterwraith - something round every corner.
  // Ours (2026-11-24 screenshots): big plain rooms with nothing in them. So: packs of one small kind (the P2 Bulborb families), the game's vents in
  // corridors too, eggs / buds / nectar / bomb rocks about, and NO EMPTY TILE - every room, corridor and dead end past the start holds something.
  const nChaos = { packs: 0, fillers: 0, eggs: 0, buds: 0, nectar: 0 }, chaos = +G.chaos || 0;
  if (chaos > 0) {
    const smallK = normal.filter((f) => f.size === 'small' && !f.water), plainNoBoss = plain.filter((e) => cellsN(e) >= 4);
    // squads: in about 60 % of the rooms (x chaos) one squad, its members within 4.5 m of one spot; its vent beside it
    const byK = new Map(normal.map((f) => [f.short, f])), okSq = SQUADS.filter((q) => q.m.every(([k, lo]) => !lo || byK.has(k)));
    const near = (e, c, r, R) => { const L = allSpots(e, r).filter((sp) => free(sp, r) && Math.hypot(sp[0] - c[0], sp[1] - c[1]) < R && Math.abs(sp[2] - c[2]) < 80); return L.length ? L[Math.floor(rnd() * L.length)] : null; };
    const useCombos = !!(P.combos && P.combos.length && G.combos !== false);
    if (!useCombos) for (const e of shuffle(plainNoBoss.slice()).slice(0, Math.round(plainNoBoss.length * Math.min(1, 0.6 * chaos)))) {
      if (!okSq.length) break;
      const q = okSq[Math.floor(rnd() * okSq.length)], c = spotIn(e, 80); if (!c) continue;
      let n = 0;
      for (const [k, lo, hi] of q.m) { const f = byK.get(k); if (!f) continue; const cnt = lo + Math.floor(rnd() * (hi - lo + 1));
        for (let i = 0; i < cnt; i++) { const r = FOE_FOOT[f.size] || 90, sp = near(e, c, Math.min(r, 70), 600); if (!sp) break; const en = add(f.short, sp, Math.min(r, 80), null, 'foe'); if (!en) break; en.props._room = e.id; en.props.caveSquad = q.name; got[f.short] = (got[f.short] || 0) + 1; n++; } }
      if (q.vent) { const sp = near(e, c, 90, 550); if (sp && add(q.vent, sp, 90, null, 'hazard')) nEx.hazards++; }
      if (n) { nChaos.squads = (nChaos.squads || 0) + 1; (nChaos.squadNames ||= {})[q.name] = (nChaos.squadNames[q.name] || 0) + 1; }
    }
    for (const e of shuffle(plainNoBoss.slice()).slice(0, Math.round(plainNoBoss.length * 0.4 * chaos))) {
      if (!smallK.length) break; const f = smallK[Math.floor(rnd() * smallK.length)], n = 3 + Math.floor(rnd() * 3);
      let k = 0; for (; k < n; k++) if (!put(f, e, false, 70)) break; if (k) nChaos.packs++;
    }
    const halls = T.filter((x) => ['WY', 'CP'].includes(x.props.tile.kind) && (depth.get(x.id) || 0) > 2 && !(tileByPkg.get(x.modulePkg) || {}).plug);
    const byKall2 = new Map(foes.map((f) => [f.short, f]));
    // THE 500 COMBOS (user 2026-11-24: "Give me 500 fun and unique combos" -> "Just insert them all"): every combo once, each on a tile of its place
    // type (the tile with the fewest combos so far - spread over the cave), members round one spot, squeezed in where there is no room (user rule),
    // the boss of a "boss next door" in a neighbouring tile, vent / Candypop Bud / egg beside it
    nChaos.combos = 0; nChaos.comboCreatures = 0;
    if (useCombos) {
      const byIdT = new Map(T.map((e) => [e.id, e])), nConns = (e) => ((tileByPkg.get(e.modulePkg) || {}).conns || []).length, used = new Map();
      const nearSlope = new Set(); for (const e of T) if (['SL'].includes(e.props.tile.kind)) for (const d of adj.get(e.id) || []) nearSlope.add(d.to);
      for (const b of S.project.entities.filter((x) => x.props && x.props.caveLink && /WallFlexible|MoveFloor/.test(x.cls || ''))) { const W2 = world(); for (const d of W2.doors.filter((q) => q.bridge === b.id)) nearSlope.add(d.id); }
      const ok = (e) => e.id !== first.id && (depth.get(e.id) || 0) > 2;
      const CAND = {
        room: rooms.filter((e) => !e.props.caveWater && ok(e)), corridor: halls.filter((e) => e.props.tile.kind === 'WY' && nConns(e) <= 2), deadend: halls.filter((e) => e.props.tile.kind === 'CP'),
        crossroads: halls.filter((e) => e.props.tile.kind === 'WY' && nConns(e) >= 3), pool: rooms.filter((e) => e.props.caveWater && ok(e)), slope: T.filter((e) => nearSlope.has(e.id) && ok(e) && ['RM', 'WY', 'CP'].includes(e.props.tile.kind)),
      };
      const anyIn = (e, c) => { const L = worldSpots(e).filter((q) => Math.hypot(q[0] - pod[0], q[1] - pod[1]) > 700); if (!L.length) return null;
        if (!c) return L[Math.floor(rnd() * L.length)]; const L2 = L.filter((q) => Math.hypot(q[0] - c[0], q[1] - c[1]) < 600); const M = L2.length ? L2 : L; return M[Math.floor(rnd() * M.length)]; };
      const byKall = new Map(foes.map((f) => [f.short, f])), A2 = start.allowed || PIKMIN_TYPES;
      // (user 2026-11-24 after the 500-combo run: "some things are spawned way too much. 1 of each boss" -> "save this as random bullshit mode"):
      // normally a random share of the combos (G.comboRate per tile, default 0.4) and no boss that is already in the cave; G.combosAll = every combo
      let comboList = shuffle(P.combos.slice());
      if (!G.combosAll) comboList = comboList.slice(0, Math.round(Math.min(P.combos.length, (CAND.room.length + halls.length) * (+G.comboRate || 0.4))));
      for (const cb of comboList) {
        let L = CAND[cb.place] && CAND[cb.place].length ? CAND[cb.place] : CAND.room; if (!L.length) L = rooms;
        let best = null, bv = Infinity; for (const e of L) { const v = (used.get(e.id) || 0) + rnd() * 0.5; if (v < bv) { bv = v; best = e; } }
        if (!best) continue; used.set(best.id, (used.get(best.id) || 0) + 1);
        const c = spotIn(best, 60) || anyIn(best); if (!c) continue;
        let placedAny = 0;
        for (const m of cb.members) {
          const f = byKall.get(m.kind); if (!f) continue;
          if (f.boss && !G.combosAll && got[f.short]) continue;          // 1 of each boss (user)
          let home = best;
          if (m.role === 'boss next door') { const nb = (adj.get(best.id) || []).map((d) => byIdT.get(d.to)).filter((x) => x && ok(x)); if (nb.length) home = nb[Math.floor(rnd() * nb.length)]; }
          for (let i = 0; i < (m.n || 1); i++) {
            const r = Math.min(FOE_FOOT[f.size] || 90, 70);
            const sp = (f.water ? (waterSpot(home, r)) : null) || (home === best ? near(home, c, r, 600) : spotIn(home, r)) || anyIn(home, home === best ? c : null); if (!sp) break;
            const en = add(f.short, [sp[0], sp[1], sp[2]], r, null, f.boss ? 'boss' : 'foe'); if (!en) break;
            en.props._room = home.id; en.props.caveCombo = cb.id; got[f.short] = (got[f.short] || 0) + 1; placedAny++; nChaos.comboCreatures++;
          }
        }
        for (const x of (cb.extra || []).filter((q) => !/ColdBox/.test(q.object || ''))) { const sp = near(best, c, 90, 700) || anyIn(best, c); if (sp && add(x.object, [sp[0], sp[1], sp[2]], 90, null, 'hazard')) nEx.hazards++; }
        if (/Candypop/.test(cb.twist || '')) { const sp = near(best, c, 80, 700) || anyIn(best, c); const en = sp && add('GNoraSpawnerPongashiLock', [sp[0], sp[1], sp[2]], 80, null, 'bud'); if (en) { extraFields.push({ en, values: { 'Pikmin colour': PIK_CODE[A2[Math.floor(rnd() * A2.length)]] } }); nChaos.buds++; } }
        if (/^egg$/.test(cb.twist || '')) { const sp = near(best, c, 60, 700) || anyIn(best, c); if (sp && add('GEgg', [sp[0], sp[1], sp[2]], 60, null, 'egg')) nChaos.eggs++; }
        if (placedAny) nChaos.combos++;
      }
    }
    // (user 2026-11-24: "it is still empty", "I want to feel scared, claustrophobic"): every room at least 4 - 6 creatures (x chaos), not 1 - 2
    const foesIn = (e) => adds.filter((x) => (x.props.caveLife === 'foe' || x.props.caveLife === 'boss') && x.props._room === e.id).length;
    if (!(+G.density > 0)) for (const e of plain) { const want = Math.round((4 + Math.floor(rnd() * 3)) * chaos * Math.min(2, Math.sqrt(cellsN(e) / 4))); for (let k = foesIn(e), t = 0; k < want && t < want * 2; t++) if (put(pick(), e, false)) k++; }
    // ambushes: every dead end a creature, half the corridor pieces one (small kinds: they fit)
    // (chaos 2 = every corridor piece)
    if (!(+G.density > 0)) for (const e of halls) if (e.props.tile.kind === 'CP' || rnd() < 0.5 * chaos) { if (smallK.length) put(smallK[Math.floor(rnd() * smallK.length)], e, false, 70); }
    const allT = [...rooms, ...halls], A = start.allowed || PIKMIN_TYPES;
    const thing = (e, kind) => {
      if (kind === 'foe') { if (!smallK.length) return false; return put(smallK[Math.floor(rnd() * smallK.length)], e, false, 70); }
      const sp = spotIn(e, kind === 'hazard' ? 90 : 60); if (!sp) return false;
      if (kind === 'hazard') { const [hz] = HAZ[Math.floor(rnd() * HAZ.length)]; return !!add(hz, sp, 90, null, 'hazard') && ++nEx.hazards; }
      if (kind === 'bomb') return !!add('GBomb', sp, 60, null, 'bomb') && ++nEx.bombs;
      if (kind === 'egg') return !!add('GEgg', sp, 60, null, 'egg') && ++nChaos.eggs;
      if (kind === 'nectar') return !!add('GHoneyLevelPlacement', sp, 60, null, 'nectar') && ++nChaos.nectar;
      if (kind === 'bud') { const en = add('GNoraSpawnerPongashiLock', sp, 80, null, 'bud'); if (!en) return false; extraFields.push({ en, values: { 'Pikmin colour': PIK_CODE[A[Math.floor(rnd() * A.length)]] } }); return ++nChaos.buds; }
      return false;
    };
    // GIMMICKS (user 2026-11-24: "I dont see any climbing ropes, geysers, fans, pots, hydrojellies, underground treasures, ambushes, grind rails"):
    // Nintendo's own objects with their own settings and contents - pots (GCrackPot*), hydro jellies (GCrushJelly_*), geysers (GGeyser), a fan at the
    // foot of every third climbing wall (GCirculatorLean, Nintendo's fan lifts up to 3.2 m), AMBUSHES = Pikmin 4's hiding creatures (Creeping
    // Chrysanthemum, Skitter Leaf, Gildemandwee, Waddlequaff, Hermit Crawmad, Startle Spore) by dead-end treasures and in quiet corridors
    nChaos.gimmicks = { pots: 0, jellies: 0, geysers: 0, fans: 0, ambushes: 0 }; const convs = [], convSwitch = [], fanPairs = [];
    { const R2 = (L) => L[Math.floor(rnd() * L.length)];
      const putG = (cls, tiles, need, tag) => { for (const e of shuffle(tiles.slice()).slice(0, 40)) { const sp = spotIn(e, need); if (!sp) continue; const en = add(cls, sp, need, null, tag); if (en) { en.props._room = e.id; return en; } } return null; };
      const nT = allT.length;
      // (user 2026-11-29: "pots and sizzling floors are absolute blocks so make them only [in] small [dead-end] parts or place them in big rooms with like a
      // treasure in them") pots and fire floors only in dead ends (CP) or big rooms (9+ cells, else the biggest), never near a doorway
      const doorClear = (e, p, r) => doorsOf(connsOfEntity(e), e.pos, e.yaw || 0).every((d) => Math.hypot(d.x - p[0], d.y - p[1]) > r + 140);
      const deadEnds = T.filter((e) => e.props.tile.kind === 'CP' && !(tileByPkg.get(e.modulePkg) || {}).plug && (depth.get(e.id) || 0) > 1 && !skip.has(e.id) && !e.props.caveWater);
      let bigRooms = rooms.filter((e) => cellsN(e) >= 9 && !e.props.caveWater); if (bigRooms.length < 3) bigRooms = rooms.filter((e) => !e.props.caveWater).sort((a, b) => cellsN(b) - cellsN(a)).slice(0, Math.max(3, Math.ceil(rooms.length / 4)));
      // a spot: walkable floor with `need` clearance, away from objects (creatures do not count) and, in a room, from the doorways; middle = nearest the
      // middle. A dead end (CP: 15 - 75 cm clearance) takes its widest spot - the thing there closes only that dead end
      const softSpot = (e, need, middle, door) => {
        const cap = e.props.tile.kind === 'CP', nd = cap ? 0 : need;
        let L = allSpots(e, nd, false).filter((s) => freeSoft(s, cap ? 60 : need) && (cap || door == null || doorClear(e, s, door))); if (!L.length) return null;
        if (cap) return L.sort((u, v) => v[3] - u[3])[0];
        if (middle) { const t = tileByPkg.get(e.modulePkg), [a0, b0, c0, d0] = rectOf(t, e.yaw || 0), mx = e.pos[0] + (a0 + b0) / 2, my = e.pos[1] + (c0 + d0) / 2;
          return L.sort((u, v) => Math.hypot(u[0] - mx, u[1] - my) - Math.hypot(v[0] - mx, v[1] - my))[0]; }
        return L[Math.floor(rnd() * L.length)]; };
      const putBlock = (cls, tiles, need, tag, middle) => { for (const e of shuffle(tiles.slice()).slice(0, 60)) {
        const sp = softSpot(e, need, middle, need); if (!sp) continue;
        const en = add(cls, sp, e.props.tile.kind === 'CP' ? 60 : need, middle ? 0 : null, tag); if (en) { en.props._room = e.id; en.props._big = bigRooms.includes(e); return en; } } return null; };
      // FIRE FLOORS + CHARCOAL (user 2026-11-29 "the sizzling floor with charcoal"): Nintendo's pairing (Cave008 / Cave010): the charcoal on the floor's
      // middle (0 - 4 cm) on a 175, three lumps 75 - 85 cm round the middle on a 350; break the charcoal and the floor goes out. Dead ends get the 175
      // (it fills the cap), big rooms a 350 or 525 in the middle; a treasure from nearby lies on the floor
      { const FF = { 175: [110, [[0, 0]], 55], 350: [195, [[80, 0], [-40, 69], [-40, -69]], 0], 525: [280, [[115, 0], [-58, 100], [-58, -100], [0, 0]], 160] };
        const loose = () => adds.filter((x) => x.props.caveLife === 'treasure' && !x.props.buried && !x.props.caveOnFloor);
        let nF = 0, nC = 0, nOn = 0;
        for (let k = 0, n = Math.max(2, Math.round(rooms.length * 0.05 * chaos)), tries = 0; nF < n && tries < n * 4; tries++) {
          const dead = rnd() < 0.5 && deadEnds.length, size = dead ? 175 : (rnd() < 0.7 ? 350 : 525), [need, lumps, tOff] = FF[size];
          const fl = putBlock('GFireFloor' + size + 'uu', dead ? deadEnds : bigRooms, need, 'fire', true); if (!fl) continue; nF++;
          for (const [dx, dy] of lumps) { const ch = gameEntity('GCharcoal', [fl.pos[0] + dx, fl.pos[1] + dy, fl.pos[2] + 3], Math.floor(rnd() * 360), seed, true); if (ch) { ch.props.caveLife = 'fire'; adds.push(ch); nC++; } }
          const L = loose().sort((u, v) => Math.hypot(u.pos[0] - fl.pos[0], u.pos[1] - fl.pos[1]) - Math.hypot(v.pos[0] - fl.pos[0], v.pos[1] - fl.pos[1]));
          if (L.length && Math.hypot(L[0].pos[0] - fl.pos[0], L[0].pos[1] - fl.pos[1]) < 3000) { const t = L[0]; t.pos = [fl.pos[0] + tOff, fl.pos[1] + (tOff ? 0 : 0), fl.pos[2] + 6]; if (!tOff) t.pos[0] += 0; t.props.caveOnFloor = 'fire'; nOn++; }
        }
        nChaos.gimmicks.fireFloors = nF; nChaos.gimmicks.charcoal = nC; nChaos.gimmicks.treasuresOnFire = nOn; }
      for (let k = 0; k < Math.round(nT * 0.10 * chaos); k++) { const pt = putBlock(R2(['GCrackPotS', 'GCrackPotL', 'GCrackPotSAnother', 'GCrackPotLAnother']), rnd() < 0.5 ? deadEnds : bigRooms, 70, 'pot', false); if (pt) { nChaos.gimmicks.pots++; if (pt.props._big) pt.props.caveMustFill = true; } }
      for (let k = 0; k < Math.round(nT * 0.05 * chaos); k++) if (putG(R2(['GCrushJelly_S', 'GCrushJelly_M', 'GCrushJelly_L']), allT, 70, 'jelly')) nChaos.gimmicks.jellies++;
      for (let k = 0; k < Math.max(3, Math.round(rooms.length * 0.08 * chaos)); k++) if (putG('GGeyser', allT.filter((e) => !e.props.caveWater), 80, 'geyser')) nChaos.gimmicks.geysers++;
      // CONTENTS (user 2026-11-24: "hydrojellies and pots can contain items"): every jelly and ~40 % of the pots get a light treasure from the floor nearby
      // inside (each treasure still once in the cave); the rest keep Nintendo's own contents (nectar, sprays ...)
      { const tw = new Map(P.treasures.map((t) => [libItem(t.short) && libItem(t.short).cls, t.weight]));
        const free = adds.filter((x) => x.props.caveLife === 'treasure' && !x.props.buried && (tw.get(x.cls) || 99) <= 15);
        const boxes = adds.filter((x) => x.props.caveLife === 'jelly' || (x.props.caveLife === 'pot' && (x.props.caveMustFill || rnd() < 0.4)));
        boxes.sort((a, b) => !!b.props.caveMustFill - !!a.props.caveMustFill);          // the big-room pots first (they must hold a treasure)
        nChaos.gimmicks.filled = 0;
        for (const bx of boxes) {
          if (!free.length) break;
          free.sort((u, v) => Math.hypot(u.pos[0] - bx.pos[0], u.pos[1] - bx.pos[1]) - Math.hypot(v.pos[0] - bx.pos[0], v.pos[1] - bx.pos[1]));
          const t = free.shift(); bx.props.drops = [{ cls: t.cls, min: 1, max: 1, chance: 1, flags: 0 }]; bx.props.caveTreasure = (t.cls || '').split('.').pop();
          const ix = adds.indexOf(t); if (ix >= 0) adds.splice(ix, 1); nChaos.gimmicks.filled++;
        }
      }
      // STICKY MOLD (user 2026-11-29 "the sticky mold with mushrooms"): it only slows (DT_MoveSpeedRate StickyFloor 0.5), so rooms AND corridors; its
      // mushrooms placed round it like Nintendo's (Cave016 F03: 8 GStickyMush 168 - 204 cm from a 400 floor; Cave019: 3 at 55 - 80 cm round a 175);
      // 1 in 3 is the poison kind (GStickyFloorPoison + GStickyMushPoison, Cave016 F12 / Cave017). Some loose treasures get Nintendo's mold patch over
      // them (GStickyFloorPartsOtaS / OtaB at the treasure, Cave014 F03 / Cave017) with 2 - 3 mushrooms round it
      { const SF = { 175: ['GStickyFloor175uu', 105, 3, [55, 80]], 400: ['GStickyFloor', 230, 7, [165, 205]], 525: ['GStickyFloor525uu', 280, 8, [215, 255]] };
        const halls2 = T.filter((e) => ['WY'].includes(e.props.tile.kind) && (depth.get(e.id) || 0) > 1 && !e.props.caveWater);
        let nS = 0, nM = 0, nP = 0;
        const ring = (c, n, [r0, r1], cls) => { for (let j = 0; j < n; j++) { const a = (j / n) * Math.PI * 2 + rnd() * 0.5, r = r0 + rnd() * (r1 - r0);
          const m = gameEntity(R2(cls), [c[0] + r * Math.cos(a), c[1] + r * Math.sin(a), c[2] + 4], Math.floor(rnd() * 360), seed, true); if (m) { m.props.caveLife = 'mold'; adds.push(m); nM++; } } };
        for (let k = 0, n = Math.max(3, Math.round(nT * 0.05 * chaos)); k < n; k++) {
          const inHall = rnd() < 0.35 && halls2.length, poison = !inHall && rnd() < 0.33, size = inHall ? 175 : poison ? 400 : R2([175, 400, 400, 525]);
          const [cls, need, nMush, rr] = SF[size];
          let fl = null; for (const e of shuffle((inHall ? halls2 : rooms.filter((x) => !x.props.caveWater)).slice()).slice(0, 60)) { const sp = softSpot(e, inHall ? Math.min(need, 90) : need, false, null); if (!sp) continue; fl = add(poison ? 'GStickyFloorPoison' : cls, sp, need, 0, 'mold'); if (fl) { fl.props._room = e.id; break; } }
          if (!fl) continue; nS++;
          ring(fl.pos, nMush, rr, poison ? ['GStickyMushPoison'] : ['GStickyMush', 'GStickyMush', 'GStickyMushB', 'GStickyMushC']);
        }
        const tre = adds.filter((x) => x.props.caveLife === 'treasure' && !x.props.buried && !x.props.caveOnFloor);
        for (const t of shuffle(tre.slice()).slice(0, Math.round(tre.length * 0.10))) {
          const w = (P.treasures.find((x) => libItem(x.short) && libItem(x.short).cls === t.cls) || {}).weight || 5;
          const pa = gameEntity(w > 10 ? 'GStickyFloorPartsOtaB' : 'GStickyFloorPartsOtaS', [t.pos[0], t.pos[1], t.pos[2]], 0, seed, true); if (!pa) continue;
          pa.props.caveLife = 'mold'; adds.push(pa); t.props.caveOnFloor = 'mold'; nP++; ring(t.pos, 2 + Math.floor(rnd() * 2), [60, 75], ['GStickyMush', 'GStickyMushB']);
        }
        nChaos.gimmicks.stickyFloors = nS; nChaos.gimmicks.stickyMush = nM; nChaos.gimmicks.moldOnTreasures = nP; }
      // MUSHROOM CLUSTERS (user 2026-11-29 "just normal clusters of mushrooms"): 2 - 5 of Nintendo's mushrooms together in rooms, away from the doors;
      // 1 in 5 clusters poison. Sizes from the game meshes: Mush 84 cm, Komush 34 cm
      { const NM = ['GMush', 'GMushL', 'GMushS', 'GKomush', 'GKomushL', 'GKomushS', 'GKomush'], PM = ['GPoisonMush', 'GPoisonMushS', 'GPoisonKomush', 'GPoisonKomushL', 'GPoisonKomushS'];
        let nCl = 0, nMu = 0;
        for (let k = 0, n = Math.round(rooms.length * 0.2 * chaos), tries = 0; nCl < n && tries < n * 5; tries++) {
          const e = R2(rooms.filter((x) => !x.props.caveWater)); if (!e) break;
          const c = softSpot(e, 100, false, 60); if (!c) continue;
          const kinds = rnd() < 0.2 ? PM : NM, m = 2 + Math.floor(rnd() * 4); nCl++;
          for (let j = 0; j < m; j++) { const a = rnd() * Math.PI * 2, r = j ? 50 + rnd() * 70 : 0;
            const en = add(R2(kinds), [c[0] + r * Math.cos(a), c[1] + r * Math.sin(a), c[2]], 45, null, 'mushroom'); if (en) nMu++; }
        }
        nChaos.gimmicks.mushClusters = nCl; nChaos.gimmicks.mushrooms = nMu; }
      // WATER (user 2026-11-29): treasures on the bottom of some pools ("you can place treasures in the water") and how many Ice Pikmin freeze each
      // pool: 5 - 25, mostly by its size ("random but slightly base it on how big the water is"). The game keeps that number on the water's
      // WaterCarrotTriggerComponent (MaxIcePikmins, a class default): the code mod sets it per pool from props.caveIceNum
      { let nWt = 0; const boxesOf = (e) => S.project.entities.filter((w) => w.props && w.props.caveWaterOf === e.id && /GWaterBox/.test(w.cls || '') && !/Nav|Surface/.test(w.cls || ''));
        for (const e of rooms.filter((x) => x.props.caveWater)) {
          if (rnd() >= 0.6) continue;
          const W = allSpots(e, 40, true).filter((q) => freeSoft(q, 50)); const sp = W.length ? W[Math.floor(rnd() * W.length)] : null; if (!sp) continue;
          const L = adds.filter((x) => x.props.caveLife === 'treasure' && !x.props.buried && !x.props.caveOnFloor).sort((u, v) => Math.hypot(u.pos[0] - sp[0], u.pos[1] - sp[1]) - Math.hypot(v.pos[0] - sp[0], v.pos[1] - sp[1]));
          if (!L.length) break; const t = L[0]; t.pos = [sp[0], sp[1], sp[2] + 4]; t.props.caveOnFloor = 'water'; t.props._room = e.id; nWt++;
        }
        const all = S.project.entities.filter((w) => w.props && w.props.caveWaterOf && /GWaterBox/.test(w.cls || '') && !/Nav|Surface|Fluctuation/.test(w.cls || ''));
        const area = (w) => Math.max(0.1, 0.25 * (w.scale ? Math.abs(w.scale[0] * w.scale[1]) : 1));          // m2: about 25 cm x scale each way (waterSpot)
        const A = all.map(area), lo = Math.min(...A, 1e9), hi = Math.max(...A, 0); const ice = [];
        for (const w of all) { const f = hi > lo ? (Math.log(area(w)) - Math.log(lo)) / (Math.log(hi) - Math.log(lo) || 1) : 0.5;
          w.props.caveIceNum = Math.max(5, Math.min(25, Math.round(5 + 20 * f + (rnd() * 6 - 3)))); ice.push(w.props.caveIceNum); }
        nChaos.gimmicks.waterTreasures = nWt; nChaos.gimmicks.iceNums = ice; }
      const hiOf = (wl) => (wl.props.caveLink[0][2] > wl.props.caveLink[1][2] ? wl.props.caveLink[0] : wl.props.caveLink[1]);
      // CONVEYORS (user 2026-11-24: "add conveyors and all connect them to one conveyor switch somewhere in the level that changes direction"): Nintendo's
      // Cave005 F00 - one GSwitchOnOff ('switch00') works four GConveyor265uu, each with a GConveyorNav at the same spot; here on straight corridor cells
      { const straight = halls.filter((e) => e.props.tile.kind === 'WY' && (((tileByPkg.get(e.modulePkg) || {}).conns) || []).length === 2 && e.props.tile.W === 1 && e.props.tile.H === 1);
        const n = Math.max(6, Math.round(straight.length * 0.10 * chaos)); let made = 0;
        for (const e of shuffle(straight.slice()).slice(0, n)) {
          const t = tileByPkg.get(e.modulePkg), [x0, x1, y0, y1] = rectOf(t, e.yaw || 0), cx = e.pos[0] + (x0 + x1) / 2, cy = e.pos[1] + (y0 + y1) / 2;
          const sp = worldSpots(e).sort((u, v) => Math.hypot(u[0] - cx, u[1] - cy) - Math.hypot(v[0] - cx, v[1] - cy))[0]; if (!sp) continue;
          const c0 = (t.conns || [])[0], along = c0 ? ny((c0[3] || 0) + (e.yaw || 0)) : 0, yaw = ny(along + 90 + (rnd() < 0.5 ? 0 : 180));
          const cv = add('GConveyor265uu', [cx, cy, sp[2]], 120, yaw, 'conveyor'), nv = cv && gameEntity('GConveyorNav', [cx, cy, sp[2]], yaw, seed);
          if (cv) { convs.push(cv); made++; if (nv) { nv.props.caveLife = 'conveyor'; adds.push(nv); } }
        }
        if (convs.length) { const mid = rooms.filter((e) => !e.props.caveWater).sort((a, b) => Math.abs((depth.get(a.id) || 0) - 6) - Math.abs((depth.get(b.id) || 0) - 6))[0];
          // (first build: no free spot in the middle room -> 0 switches, conveyors unlinked) any floor spot of it, else of any room (squeezed in)
          let sp = mid && spotIn(mid, 70); if (!sp && mid) { const L = worldSpots(mid).filter((q) => Math.hypot(q[0] - pod[0], q[1] - pod[1]) > 700); sp = L.length ? L[Math.floor(rnd() * L.length)] : null; }
          for (const e of sp ? [] : shuffle(rooms.slice())) { const L = worldSpots(e).filter((q) => Math.hypot(q[0] - pod[0], q[1] - pod[1]) > 700); if (L.length) { sp = L[0]; break; } }
          const sw = sp && add('GSwitchOnOff', [sp[0], sp[1], sp[2] + 32], 70, null, 'conveyorSwitch'); if (sw) convSwitch.push(sw); }
        nChaos.gimmicks.conveyors = made; nChaos.gimmicks.conveyorSwitch = convSwitch.length; G._convs = [convs, convSwitch];
      }
      // fans: at the low end of every third climbing wall (not instead of it)
      for (const [i, wl] of S.project.entities.filter((e) => e.props && e.props.caveLink && /GWallFlexibleCave/.test(e.cls || '')).entries()) {
        if (i % 3) continue; const lo = wl.props.caveLink[0][2] <= wl.props.caveLink[1][2] ? wl.props.caveLink[0] : wl.props.caveLink[1];
        const fan = gameEntity('GCirculatorLean', [lo[0] + 120 * Math.cos((wl.yaw || 0) * Math.PI / 180), lo[1] + 120 * Math.sin((wl.yaw || 0) * Math.PI / 180), lo[2]], (wl.yaw || 0) + 90, seed);
        if (fan) { fan.props.caveLife = 'fan'; fan.props.caveFanTo = [hiOf(wl)[0] - fan.pos[0], hiOf(wl)[1] - fan.pos[1], hiOf(wl)[2] - fan.pos[2] + 30]; adds.push(fan); placed.push({ p: fan.pos, r: 100 }); nChaos.gimmicks.fans++;
          // (user 2026-11-24: "fans have to be turned on to let you go to another part"): off at the start, its own toggle button 1.5 - 4 m away on the low side
          extraFields.push({ en: fan, values: { 'Turned on at start': 0 } });
          const bt = T.find((x) => Math.hypot(x.pos[0] - lo[0], x.pos[1] - lo[1]) < 900 && Math.abs(x.pos[2] - lo[2]) < 60 && ['RM', 'WY', 'CP'].includes(x.props.tile.kind));
          const L = bt ? worldSpots(bt).filter((q) => { const dd = Math.hypot(q[0] - fan.pos[0], q[1] - fan.pos[1]); return dd > 150 && dd < 400 && Math.abs(q[2] - lo[2]) < 60; }) : [];
          const q = L.length ? L[Math.floor(rnd() * L.length)] : null, b = q && add('GSwitchOnOff', [q[0], q[1], q[2] + 32], 60, null, 'fanSwitch');
          if (b) { fanPairs.push([b, fan]); G._fanPairs = fanPairs; } }
      }
      // ambushes: hiders next to dead-end treasures, and in corridors with nothing in sight
      const HID = ['GBikkuriGiku', 'GHambo', 'GKareHambo', 'GNiseZako', 'GSuitori', 'GShako', 'GBikkuriKinoko'].map((k) => byKall2.get(k)).filter(Boolean);
      if (HID.length) {
        const deadT = new Set(adds.filter((x) => x.props.caveLife === 'treasure').map((x) => x.props._tile));
        const spotsA = [...halls.filter((e) => e.props.tile.kind === 'CP' && deadT.has(e.id)), ...shuffle(halls.filter((e) => e.props.tile.kind === 'WY')).slice(0, Math.round(halls.length * 0.08 * chaos))];
        for (const e of spotsA) { const f = R2(HID); let n = 0; for (let i = 0; i < (f.size === 'small' ? 2 + Math.floor(rnd() * 3) : 1); i++) if (put(f, e, false, 60)) n++; if (n) nChaos.gimmicks.ambushes++; }
      }
      // DIG SPOTS WITH CREATURES (user 2026-11-29: "digging spots with treasures in it, or digging spots with enemies, even bosses can be in digging spots
      // (except the water wraith and the smokey progg)"): Nintendo's dig spot (GExcavationM; GExcavationL for a boss) with the creature in its own drop
      // list (props.drops - the list Nintendo's eggs and planters hold creatures in: GEgg -> GBabyCrow, GCrackPlanter -> GNiseZako, flags 0; a dig spot's
      // list is empty in the game). The dig spots with treasures are the buried treasures (G.buried, the game's own way: the treasure under the mound)
      { const NODIG = /^(GAmeBozu|GDodoro)/;
        const land = normal.filter((f) => !f.water && f.size !== 'boss' && !f.src && !NODIG.test(f.short) && !NODROP.test(f.short) && !WADERS.has(f.short)), bossD = foes.filter((f) => f.boss && !f.water && !f.src && !NODIG.test(f.short));
        let nD = 0, nDB = 0; const nDig = Math.max(3, Math.round(rooms.length * 0.12 * chaos)), nBossDig = Math.min(3, bossD.length), what = {};
        for (let tries = 0; nD < nDig && tries < nDig * 5; tries++) {
          const boss = nDB < nBossDig && rnd() < 0.35, f = boss ? R2(bossD) : R2(land); if (!f) continue;
          const it = libItem(f.short); if (!it) continue;
          let e = null, sp = null; const need = boss ? 140 : 110;          // (a boss: the first big room with room for its dig spot - first build: 0 of 3 fitted)
          for (const x of boss ? shuffle([...bigRooms, ...rooms.filter((y) => !y.props.caveWater && cellsN(y) >= 4)]).slice(0, 30) : [R2(rooms.filter((y) => !y.props.caveWater))]) { if (!x) continue; sp = softSpot(x, need, false, 80); if (sp) { e = x; break; } }
          if (!sp) continue;
          const dg = add(boss ? 'GExcavationL' : 'GExcavationM', sp, need, 0, 'dig'); if (!dg) continue;
          const n = boss ? 1 : f.size === 'small' ? 2 + Math.floor(rnd() * 3) : 1;
          dg.props.drops = [{ cls: it.cls, min: n, max: n, chance: 1, flags: 0 }]; dg.props.caveDigFoe = f.short; dg.props._room = e.id; nD++; if (boss) nDB++;
          what[f.short] = (what[f.short] || 0) + n;
        }
        nChaos.gimmicks.digFoes = nD; nChaos.gimmicks.digBosses = nDB; nChaos.gimmicks.digWhat = what; }
      // FALLING TRAPS (user 2026-11-29: "traps of falling enemies ... sticky ground"): 2 - 4 small creatures fall from 5 m when the Captain comes within
      // 3 m (props.ambush: the game's actor spawner in FallStart mode, the way Nintendo drops its fleas) - in quiet corridors and rooms, and on about half
      // the sticky floors in corridors (you are at half speed while they land)
      { const fallK = smallK.filter((f) => !f.src && !NODROP.test(f.short)); let nTr = 0, nOnMold = 0, nFall = 0;
        const drop = (e, c, spread) => { const f = R2(fallK); if (!f) return 0; let n = 0;
          for (let i = 0, m = 2 + Math.floor(rnd() * 3); i < m; i++) { const a = rnd() * Math.PI * 2, r = i ? 40 + rnd() * spread : 0;
            const en = add(f.short, [c[0] + r * Math.cos(a), c[1] + r * Math.sin(a), c[2]], 60, null, 'foe'); if (!en) continue;
            en.props._room = e.id; en.props.ambush = { r: 300, h: 500 }; en.props.caveFallTrap = true; n++; got[f.short] = (got[f.short] || 0) + 1; }
          nFall += n; return n; };
        if (fallK.length) {
          for (const fl of adds.filter((x) => x.props.caveLife === 'mold' && /GStickyFloor175uu/.test(x.cls || ''))) if (rnd() < 0.5 && drop({ id: fl.props._room }, fl.pos, 50)) nOnMold++;
          const quiet = shuffle([...halls.filter((e) => e.props.tile.kind === 'WY'), ...rooms.filter((e) => !e.props.caveWater)]);
          for (let k = 0, n = Math.max(4, Math.round(allT.length * 0.04 * chaos)); k < n && quiet.length; k++) { const e = quiet.pop(); const sp = softSpot(e, 90, false, 60); if (sp && drop(e, sp, 90)) nTr++; }
        }
        nChaos.gimmicks.fallTraps = nTr; nChaos.gimmicks.fallOnSticky = nOnMold; nChaos.gimmicks.fallCreatures = nFall; }
    }
    // the fixed scatter (P2's counts, scaled to the cave): vents in rooms AND corridors, eggs, buds, nectar, bomb rocks
    const per = Math.min(1.5, Math.max(0.5, allT.length / 300)) * chaos;          // (first build: allT/60 gave 195 vents and ~100 each of eggs, buds, nectar, bombs)
    for (const [kind, n] of [['hazard', 24], ['egg', 8], ['bud', 6]])          /* (no loose nectar or bomb rocks - user 2026-11-24 "dont have just nectar or bombs on the ground remove them") */ for (let k = 0; k < Math.round(n * per); k++) for (const e of shuffle(allT.slice()).slice(0, 6)) if (thing(e, kind)) break;
    // no empty tile: what lies in each tile's footprint (any height within 1.5 m of its floor)
    const inTile = (e) => { const t = tileByPkg.get(e.modulePkg); if (!t) return 1; const [a0, b0, c0, d0] = rectOf(t, e.yaw || 0);
      return adds.filter((x) => x.pos[0] > e.pos[0] + a0 && x.pos[0] < e.pos[0] + b0 && x.pos[1] > e.pos[1] + c0 && x.pos[1] < e.pos[1] + d0 && Math.abs(x.pos[2] - e.pos[2]) < 150).length; };
    const FILL = [['foe', 60], ['hazard', 22], ['egg', 10], ['bud', 8]], fsum = FILL.reduce((a, x) => a + x[1], 0);
    for (const e of shuffle(allT.slice())) {
      if (e.props.tile.kind === 'WY' && rnd() > 0.35) continue;          // corridor pieces: a third of them (first build: 407 fillers, 494 creatures)
      if (inTile(e)) continue;
      for (let tries = 0; tries < 3; tries++) { let r = rnd() * fsum, kind = 'foe'; for (const [k, w] of FILL) if ((r -= w) <= 0) { kind = k; break; } if (thing(e, kind)) { nChaos.fillers++; break; } }
    }
  }
  nFoes = adds.filter((x) => x.props.caveLife === 'foe' || x.props.caveLife === 'boss').length;
  // DENSITY (user 2026-11-24: "you shouldnt have a specific count but ... at least x amount of enemies per grid cell average"): the cave is topped up
  // to G.density creatures per walkable 2.75 m cell on AVERAGE (random and lumpy since 2026-11-24, see below); with it on, the even room / corridor top-ups of chaos are skipped
  const nDens = { want: 0, had: 0, added: 0, cells: 0 };
  const byShortAll = new Map([...P.foes, ...(P.roamers || [])].map((f) => [f.short, f]));
  if (+G.density > 0) {
    const live = T.filter((x) => ['RM', 'WY', 'CP'].includes(x.props.tile.kind) && x.id !== first.id && (depth.get(x.id) || 0) > 2 && !x.props.caveWater && !(tileByPkg.get(x.modulePkg) || {}).plug);
    const cn = (e) => e.props.tile.W * e.props.tile.H, cnt = new Map(live.map((e) => [e.id, 0]));
    for (const x of adds) if ((x.props.caveLife === 'foe' || x.props.caveLife === 'boss') && cnt.has(x.props._room)) cnt.set(x.props._room, cnt.get(x.props._room) + 1);
    nDens.cells = live.reduce((a, e) => a + cn(e), 0); nDens.want = Math.round(+G.density * nDens.cells); nDens.had = [...cnt.values()].reduce((a, b) => a + b, 0);
    // RANDOM, LUMPY, SIZE-AWARE (user 2026-11-24: "make it top random, with a distribution of big and small enemies, maybe a tile can have like 15
    // sheargrubs but not 15 bulborbs due to size"): the average stays G.density per cell, but tiles are drawn at random (weight = cells x (1 + 0.6 x
    // creatures already there): crowds grow, some tiles stay empty) and each tile has a size budget of 16 per cell - small 1, big 4, boss 12
    // (15 Sheargrubs fit a corridor cell, 4 Bulborbs do); a small kind comes as a swarm of 3 - 8 of one kind, a big one alone or in a pair
    const COST = { small: 1, big: 4, boss: 12 }, bud = new Map(live.map((e) => [e.id, 0])), cap = (e) => 16 * cn(e);
    for (const x of adds) if ((x.props.caveLife === 'foe' || x.props.caveLife === 'boss') && bud.has(x.props._room)) { const f = byShortAll.get((x.cls || '').split('.').pop().replace(/_C$/, '')); bud.set(x.props._room, bud.get(x.props._room) + (COST[f ? f.size : 'small'] || 1)); }
    const smallD = normal.filter((f) => f.size === 'small' && !f.water), bigD = normal.filter((f) => f.size !== 'small' && !f.water), full = new Set();
    for (let tries = 0, have = nDens.had; have < nDens.want && tries < (nDens.want - nDens.had) * 4 + 100; tries++) {
      const open = live.filter((e) => !full.has(e.id)); if (!open.length) break;
      const w = open.map((e) => cn(e) * (1 + 0.6 * cnt.get(e.id))), tot = w.reduce((x, y) => x + y, 0); let r = rnd() * tot, e = open[open.length - 1];
      for (let i = 0; i < open.length; i++) if ((r -= w[i]) <= 0) { e = open[i]; break; }
      const big = bigD.length && e.props.tile.kind === 'RM' && rnd() < 0.3, kind = big ? bigD[Math.floor(rnd() * bigD.length)] : (smallD.length ? smallD[Math.floor(rnd() * smallD.length)] : null);
      if (!kind) break;
      const c1 = COST[kind.size] || 1, room = cap(e) - bud.get(e.id); if (room < c1) { full.add(e.id); continue; }
      const n = Math.min(Math.floor(room / c1), nDens.want - have, big ? 1 + Math.floor(rnd() * 2) : 3 + Math.floor(rnd() * 6));
      let k = 0; for (; k < n; k++) if (!put(kind, e, false, big ? 90 : 40)) break;
      if (!k) { full.add(e.id); continue; }
      cnt.set(e.id, cnt.get(e.id) + k); bud.set(e.id, bud.get(e.id) + k * c1); have += k; nDens.added += k;
    }
    nDens.empty = live.filter((e) => !cnt.get(e.id)).length; nDens.maxInTile = Math.max(...cnt.values());
  }
  for (const en of adds) { delete en.props._room; delete en.props._tile; delete en.props.caveRoom; }
  adds.push(...warpAdds);
  if (got.GAmeBozu) {          // the Waterwraith can only be hurt in the levels of its CanAttackLevelNames: this level is added (class tweak)
    const it = libItem('GAmeBozu'), lvl = ((S.project.slot || {}).map || '').split('/').pop() + '_P', tw = (S.project.classTweaks ||= []);
    if (it && lvl !== '_P' && !tw.some((x) => x.cls === it.cls && x.key === 'attackLevel' && x.value === lvl)) tw.push({ cls: it.cls, key: 'attackLevel', value: lvl });
  }
  // switch ids: every conveyor + the one conveyor switch share one id; each fan + its button share one (connections reader finds the field)
  if (G._convs || G._fanPairs) {
    const groups = []; if (G._convs && G._convs[0].length && G._convs[1].length) groups.push(['caveconv', [...G._convs[1], ...G._convs[0]]]);
    (G._fanPairs || []).forEach((pr, i) => groups.push(['cavefan' + String(i + 1).padStart(2, '0'), pr]));
    const ents = groups.flatMap((g) => g[1]);
    if (ents.length) {
      const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/connections', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ proj: { ...S.project, entities: ents } }) }).then((x) => x.json()).catch(() => null);
      let linked = 0, bad = 0;
      for (const [id, list] of groups) for (const e of list) { const f = r && r.fields && (r.fields[e.id] || {}).switch;
        if (f) { e.props.blobEdits = [...(e.props.blobEdits || []), { sec: f.sec, part: f.part, off: f.off, type: f.type, old: f.old, value: id }]; linked++; } else bad++; }
      G._switchLinks = { linked, missingField: bad };
      // fan targets: towards the top of its wall (fx/fy/fz, fan-local - Nintendo's own fan: 0, -415, 320)
      for (const [, fan] of G._fanPairs || []) { const f = r && r.fields && r.fields[fan.id], to = fan.props.caveFanTo; if (!f || !to) continue;
        const a = -(fan.yaw || 0) * Math.PI / 180, lx = to[0] * Math.cos(a) - to[1] * Math.sin(a), ly = to[0] * Math.sin(a) + to[1] * Math.cos(a);
        for (const [k, v] of [['fx', lx], ['fy', ly], ['fz', to[2]]]) if (f[k] && f[k].off !== undefined) fan.props.blobEdits = [...(fan.props.blobEdits || []), { sec: f[k].sec, part: f[k].part, off: f[k].off, type: f[k].type, old: f[k].old, value: +v.toFixed(1) }]; }
    }
  }
  if (adds.length) commit(adds, [], 'cave creatures and treasures');
  if (extraFields.length) await setGenFields(extraFields);
  // creature health x (options; the game keeps it on each placed creature: only this cave changes)
  const hx = +G.health || 1;
  if (Math.abs(hx - 1) > 0.001) await setGenFields(adds.filter((x) => x.props.caveLife === 'foe' || x.props.caveLife === 'boss')
    .map((en) => ({ en, values: { 'Maximum health (this object)': (v) => +(v * hx).toFixed(1), 'Health (this object)': (v) => +(v * hx).toFixed(1) } })));
  const kinds = Object.keys(got).length;
  return { switchLinks: G._switchLinks, wallsDown: G._wallsDown, dodoroEgg: G._dodoro || 0, fire: G._fire, forcedKinds: (G._forcedKinds || []).length, extras: nEx, chaos: nChaos, density: nDens, devExtra: extraN, bossTreasures: bossT, bossesWithoutDropList: noList, health: hx, foes: nFoes, kinds, ofKinds: foes.length, bosses: adds.filter((x) => x.props.caveLife === 'boss').length, missed, treasures: nT, ofTreasures: tre.length + bossT, buried: nBur, lostTreasures: lostT, tooHeavy,
    homeTiles: home.size, tiles: T.length, warps: nWarps, left: Object.keys(P.left || {}) };
}
// ---------------------------------------------------------------- the options window (user 2026-11-24: "do we have a robust option menu? like where you can
// set your seed, and all kind of option like extra enemy health, multiple landing places, can bosses only spawn in big room or everywhere. Do you want all
// room or corridors to spawn ... and a lot more stuff", "for the layout i will pick them beforehand and the player can choose between some options",
// "build the options screen"). Every value lives in the project (settings.caveGen, caveGenThemes, brushOff, colossalLayouts, caveGenSaved), so the same
// seed with the same options always gives the same cave.
const OPT_TABS = ['Layout', 'Start', 'Creatures', 'Treasures', 'Gimmicks', 'Presets'];
const PRESETS = {
  'Classic Colossal': { note: 'every room, every creature and treasure, bosses in the big rooms (the defaults)', g: {} },
  'Small': { note: 'a third of the rooms, fewer gimmicks, 50 treasures', g: { roomShare: 0.33, space: 2.6, foes: 1.5, treasures: 50,
    n: { bridges: [1, 2], walls: [1, 2], lifts: [0, 1], button: [1, 2], dirt: [1, 3], electric: [0, 1], rock: [0, 1], count: [0, 1] } } },
  'Brutal': { note: 'one random Pikmin type, more and tougher creatures, two of each boss anywhere, the final boss loose', g: { start: 'random', foes: 3.5, corridorFoes: 2, health: 2,
    bossCopies: 2, bossRooms: 'anywhere', finalBoss: true, buried: 0.4 } },
  'Random Bullshit': { note: 'everything at once (user 2026-11-24): all 500 combos with their bosses, every boss twice, every creature kind, every treasure - about 3,000 creatures; heavy (12 fps in the first test)',
    g: { chaos: 1.5, combosAll: true, density: 0, kinds: 0, treasures: 'all', roomShare: 0.6, bigRooms: 1, loops: 0.45, branch: 0.4, space: 1.25, swap: 0.5, foes: 2, corridorFoes: 2, hazards: 0.5, bossRooms: 'any', bossCopies: 2, finalBoss: true, roamers: true, health: 1.5, decor: 1.5 } },
  'Kaizo chaos': { note: 'the Chaos cave turned up: rooms nearly touching, 6 - 9 creatures a small room, ambushes in every corridor, vents in half the rooms, creatures x1.5 health, two of each boss anywhere, the final boss loose',
    g: { chaos: 1.5, density: 1, roomShare: 0.6, bigRooms: 1, loops: 0.45, branch: 0.4, space: 1.25, swap: 0.5, foes: 2, corridorFoes: 2, hazards: 0.5, bossRooms: 'any', bossCopies: 2, finalBoss: true, roamers: true, health: 1.5, decor: 1.5 } },
  'Chaos (P2 Colossal)': { note: 'like PikHacker\'s Pikmin 2 Colossal Caverns: small rooms packed tight, creature packs, vents in the corridors, eggs, Candypop Buds, nectar and bomb rocks everywhere, no empty corner, path walkers free',
    g: { chaos: 1, bigRooms: 1, loops: 0.45, branch: 0.4, space: 1.6, swap: 0.5, foes: 2, corridorFoes: 1.5, hazards: 0.3, bossRooms: 'any', decor: 1.5, roamers: true } },
  'Treasure hunt': { note: 'few creatures, half the treasures buried, worth more deeper', g: { foes: 0.8, corridorFoes: 0.5, buried: 0.5, bossRooms: 'big' } },
};
let optTab = 'Layout';
export async function optionsWindow(tab) {
  if (!S.project) { log('open a project first', 'warn'); return; }
  if (tab) optTab = tab;
  const { openWorkspace } = await import('./workspace.js');
  const ws = openWorkspace('Colossal Caverns options', { sub: 'random cave', list: (listEl, body) => {
    const draw = async () => {
      if (optTab === 'Dev' && !devOn()) optTab = 'Layout';
      listEl.replaceChildren(...[...OPT_TABS, ...(devOn() ? ['Dev'] : [])].map((t) => h('div', { class: 'item' + (t === optTab ? ' sel' : ''), onclick: () => { optTab = t; draw(); } }, t)));
      body.replaceChildren(h('div', { class: 'muted' }, 'loading…'));
      body.replaceChildren(h('div', { class: 'ct-panel ct-opts' }, ...await optBody(optTab, draw)));
    };
    draw();
  } });
  return ws;
}
async function optBody(tab, redraw) {
  const G = genSet(), set = (k, v, again = false) => { ST().caveGen = { ...(ST().caveGen || {}), [k]: v }; markDirty('json'); if (again) redraw(); if (panelRoot) renderPanel(); };
  const slider = (label, key, min, max, step, fmt, tip) => { const val = h('b', { class: 'small', style: { minWidth: '64px', textAlign: 'right' } }, fmt(G[key]));
    return h('div', { class: 'row ct-raterow', title: tip }, h('label', {}, label), h('input', { type: 'range', min, max, step, value: G[key], oninput: (e) => { val.textContent = fmt(+e.target.value); }, onchange: (e) => set(key, +e.target.value) }), val); };
  const select = (label, key, opts, tip) => h('div', { class: 'row', title: tip }, h('label', {}, label), h('select', { onchange: (e) => { const o = opts.find((x) => String(x[0]) === e.target.value); set(key, o ? o[0] : e.target.value, true); } },
    ...opts.map(([v, l]) => h('option', { value: String(v), selected: String(G[key]) === String(v) }, l))));
  const check = (label, key, tip, def = true) => h('label', { class: 'row', title: tip }, h('input', { type: 'checkbox', checked: G[key] === undefined || G[key] === null ? def : G[key] !== false && G[key] !== 0, onchange: (e) => set(key, e.target.checked) }), ' ' + label);
  const pct = (v) => Math.round(v * 100) + ' %', x = (v) => '× ' + (+v).toFixed(2).replace(/\.?0+$/, '');
  const nameOf = (short) => { const it = libItem(short); return (it && (it.gameName || it.name)) || short; };
  const head = h('div', { class: 'row' }, h('label', {}, 'Seed'), h('input', { type: 'text', value: ST().caveSeed || '', style: { width: '120px' }, onchange: (e) => { ST().caveSeed = e.target.value.trim(); markDirty('json'); redraw(); } }),
    h('button', { onclick: () => { ST().caveSeed = newSeed(); markDirty('json'); redraw(); } }, 'New seed'),
    h('button', { class: 'primary', onclick: async () => { if (ST().caveSeedAuto) ST().caveSeed = newSeed(); await randomCave(ST().caveSeed); redraw(); } }, 'Build cave'),
    h('label', { class: 'small', title: 'a fresh seed each time you press Build cave' }, h('input', { type: 'checkbox', checked: !!ST().caveSeedAuto, onchange: (e) => { ST().caveSeedAuto = e.target.checked; markDirty('json'); } }), ' new seed every build'),
    h('span', { class: 'muted small' }, ' same seed + same options = the same cave'));
  const out = [head];
  const themes = (await loadThemes()).filter((t) => t.tiles > 0), tt = await tileThemes();
  if (tab === 'Layout') {
    const on = new Set(ST().caveGenThemes || [...tt]), off = new Set(ST().brushOff || []);
    const setOff = (pkgs, v) => { const L = new Set(ST().brushOff || []); for (const q of pkgs) { if (v) L.add(q); else L.delete(q); } ST().brushOff = [...L]; markDirty('json'); redraw(); };
    out.push(section('Themes and shape'),
      h('div', { class: 'ct-chips' }, ...themes.map((t) => h('label', { class: 'chip' + (on.has(t.id) ? ' on' : '') }, h('input', { type: 'checkbox', checked: on.has(t.id),
        onchange: (e) => { const S2 = new Set(on); if (e.target.checked) S2.add(t.id); else S2.delete(t.id); ST().caveGenThemes = [...S2]; markDirty('json'); redraw(); } }), ' ' + t.name.split(' (')[0]))),
      slider('Rooms placed', 'roomShare', 0.1, 1, 0.01, (v) => (v >= 1 ? 'every room' : pct(v)), 'every room of the ticked themes at least once, or a share of them picked by the seed'),
      select('Big rooms', 'bigRooms', [['', 'all of them'], [6, 'six'], [4, 'four'], [2, 'just a couple (much smaller map)'], [0, 'none']], 'rooms of more than 12 cells: keep only a few of them, picked by the seed - the rest of the cave is small and middle rooms, close together (like Pikmin 2\'s Colossal Caverns)'),
      slider('Space', 'space', 1.6, 6, 0.1, (v) => (+v).toFixed(1) + 'x', 'room around the rooms: more = longer corridors, a bigger cave'),
      slider('Hills', 'hills', 0, 0.5, 0.01, pct, 'how often a corridor goes up or down a slope'),
      slider('Side branches', 'branch', 0, 0.6, 0.01, pct, 'how often a corridor splits: more loops and dead ends'),
      slider('Switch theme', 'swap', 0, 1, 0.01, pct, 'the chance a corridor leaving a room switches to another ticked theme'),
      section('Look and sound'),
      await (async () => { CT.levelThemes ||= await fetch('/api/cavetiles/levelthemes').then((r) => r.json()).catch(() => []); const lt = ST().levelTheme || '';
        return h('div', { class: 'row', title: 'the light, sky and fog of the cave: one of the scenes of the game\'s own caves (built into the level)' }, h('label', {}, 'Cave lighting'),
          h('select', { onchange: (e) => { if (e.target.value) ST().levelTheme = e.target.value; else delete ST().levelTheme; markDirty('json'); if (panelRoot) renderPanel(); } },
            h('option', { value: '', selected: !lt }, 'the replaced cave\'s own'), ...CT.levelThemes.map((x) => h('option', { value: x.id, selected: x.id === lt, title: 'used in ' + x.caves.join(', ') }, x.label)))); })(),
      select('Decorations', 'decor', [[1.5, 'more'], [1, 'normal (like the game)'], [0.5, 'half'], [0.25, 'a quarter'], [0, 'none (lightest for the game)']], 'moss, stones, plants and big pieces on the tiles: a giant floor runs smoother with fewer'),
      await (async () => { CT.music ||= await fetch('/api/music-names').then((r) => r.json()).catch(() => []); const L = (S.project.lighting ||= {}), cur = L.bgm || '';          // (the music of the game's caves and areas; built into the cave's sound table)
        return h('div', { class: 'row', title: 'the cave\'s background music: any music the game\'s caves and areas use' }, h('label', {}, 'Music'),
          h('select', { onchange: (e) => { L.bgm = e.target.value; markDirty('json'); emit('lighting'); } }, h('option', { value: '', selected: !cur }, 'the replaced cave\'s own'),
            ...CT.music.map((n) => h('option', { value: n, selected: n === cur }, n)))); })());
    // layout sets: the author picks the pieces beforehand; the sets marked for players are the choices a player gets
    const sets = ST().colossalLayouts || [], cur = ST().colossalLayout;
    const nameIn = h('input', { type: 'text', placeholder: 'name of the set', style: { width: '160px' } });
    out.push(section('Layout sets'), h('div', { class: 'hint' }, 'A layout set = the ticked themes + the rooms and corridors left out below. Make a few, then pick one here. Tick "for players" on the sets a player may choose between (kept with the project for the in-game menu).'),
      h('div', { class: 'row' }, nameIn, h('button', { onclick: () => { const n = nameIn.value.trim(); if (!n) return; const L = (ST().colossalLayouts || []).filter((s2) => s2.name !== n);
        L.push({ name: n, themes: [...on], off: [...off], offer: true }); ST().colossalLayouts = L; ST().colossalLayout = n; markDirty('json'); redraw(); } }, 'Save the current layout as a set')),
      ...sets.map((s2) => h('div', { class: 'row' + (s2.name === cur ? ' sel' : '') }, h('b', {}, s2.name), h('span', { class: 'muted small' }, ' ' + s2.themes.length + ' themes, ' + s2.off.length + ' pieces left out '),
        h('button', { onclick: () => { ST().caveGenThemes = s2.themes.slice(); ST().brushOff = s2.off.slice(); ST().colossalLayout = s2.name; markDirty('json'); redraw(); } }, s2.name === cur ? 'in use' : 'Use'),
        h('label', { class: 'small' }, h('input', { type: 'checkbox', checked: s2.offer !== false, onchange: (e) => { s2.offer = e.target.checked; markDirty('json'); } }), ' for players'),
        h('button', { class: 'ct-mini', onclick: () => { ST().colossalLayouts = sets.filter((y) => y !== s2); if (ST().colossalLayout === s2.name) delete ST().colossalLayout; markDirty('json'); redraw(); } }, 'delete'))));
    out.push(section('Rooms and corridors that may appear'), h('div', { class: 'hint' }, 'Click a picture to leave that piece out (grey), click again to use it. A corridor shape with every piece left out is still used where nothing else joins.'));
    for (const th of themes.filter((t) => on.has(t.id))) {
      const kit = await kitOf(th.id).catch(() => null); if (!kit) continue;
      const name = th.name.split(' (')[0], L = kit.tiles.filter(brushUsable);
      for (const [g, kinds] of [['rooms', ['RM']], ['corridors', ['WY']], ['dead ends', ['CP']], ['slopes', ['SL']]]) {
        const G2 = L.filter((t) => kinds.includes(t.kind)); if (!G2.length) continue;
        out.push(groupBlock(name + ' ' + g + ' - ' + G2.filter((t) => !off.has(t.pkg)).length + ' used of', G2, (t) => h('div', { class: 'ct-tile' + (off.has(t.pkg) ? ' off' : ''), title: (off.has(t.pkg) ? 'click: use it again' : 'click: leave it out') + ' · ' + t.name, onclick: () => setOff([t.pkg], !off.has(t.pkg)) },
          pic(t, 48), h('span', { class: 'small' }, t.label)), [h('button', { class: 'ct-mini', onclick: (e) => { e.stopPropagation(); setOff(G2.map((t) => t.pkg), false); } }, 'all'), h('button', { class: 'ct-mini', onclick: (e) => { e.stopPropagation(); setOff(G2.map((t) => t.pkg), true); } }, 'none')], redraw));
      }
    }
  } else if (tab === 'Start') {
    const A = new Set(allowedTypes(G));
    out.push(section('Start'), select('Start with', 'start', [['all', 'some of every Pikmin type in play'], ['onion', 'one type and its Onion at the base; find the other Onions'], ['candypop', '100 Pikmin of one type; convert them at Candypop buds'], ['multi', 'all three starts in one cave (the player picks in the game menu)']]),
      slider('Pikmin per type', 'pikPer', 1, 30, 1, (v) => v + ' Pikmin', 'how many wild Pikmin of each type wait at the start (and beside each Onion)'),
      h('div', { class: 'small' }, 'Pikmin types in play (gates that need a type that is not in play are left out; crystal walls then get bomb rocks):'),
      h('div', { class: 'ct-chips' }, ...PIKMIN_TYPES.map((t) => h('label', { class: 'chip' + (A.has(t) ? ' on' : '') }, h('input', { type: 'checkbox', checked: A.has(t), onchange: (e) => {
        const S2 = new Set(A); if (e.target.checked) S2.add(t); else S2.delete(t); if (!S2.size) return redraw(); set('types', PIKMIN_TYPES.filter((y) => S2.has(y)), true); } }), ' ' + t))),
      slider('Landing places', 'startRooms', 1, 8, 1, (v) => (+v === 1 ? 'the first room' : v + ' rooms'), 'the seed picks where you land among this many rooms spread over the cave'),
      h('div', { class: 'hint' }, 'The end (the way out) is always in the room built last.'));
  } else if (tab === 'Creatures') {
    const P = await lifePool().catch(() => ({ foes: [], roamers: [] })), offS = new Set(G.off || []);
    const all = [...P.foes, ...(P.roamers || [])].sort((a, b) => nameOf(a.short).localeCompare(nameOf(b.short)));
    const setOffK = (L, v) => { const S2 = new Set(G.off || []); for (const k of L) { if (v) S2.add(k); else S2.delete(k); } set('off', [...S2], true); };
    out.push(section('How many and how tough'),
      slider('Creatures', 'foes', 0, 5, 0.1, (v) => (+v).toFixed(1) + ' a room', 'about how many creatures in a room of 6 cells (bigger rooms more); every kind comes at least once'),
      slider('In corridors', 'corridorFoes', 0, 3, 0.1, x, 'small creatures in corridors and dead ends'),
      slider('Health', 'health', 0.5, 5, 0.1, x, 'every creature\'s health (set on each creature placed: only this cave changes)'),
      check('Tougher creatures deeper in the cave', 'curve', 'off: any creature anywhere'),
      section('Bosses'), check('Bosses', 'bosses', 'off: no bosses at all'),
      select('Bosses in', 'bossRooms', [['big', 'big rooms only (9+ cells, biggest first)'], ['any', 'any room'], ['anywhere', 'anywhere (corridors and dead ends too)']]),
      slider('Copies of each boss', 'bossCopies', 1, 3, 1, (v) => '× ' + v),
      slider('Creature kinds', 'kinds', 0, 105, 1, (v) => (+v ? 'at most ' + v + ' kinds' : 'every kind'), 'how many different creature kinds one cave holds (the seed picks them). Every kind at once is a lot for the game\'s memory'),
      check('Path walkers roam freely (Waterwraith, Baldy Long Legs, Bloomcap Bloyster, Toxstool)', 'roamers', 'their paths are taken away; the Waterwraith chases you like in Pikmin 2 and can be fought here - not tried in the game yet'),
      check('Final boss roams freely (no arena, no scene)', 'finalBoss', 'not tried in the game yet', false),
      section('Which creatures (' + all.filter((f) => !offS.has(f.short)).length + ' of ' + all.length + ')'),
      h('div', { class: 'row' }, h('button', { class: 'ct-mini', onclick: () => setOffK(all.map((f) => f.short), false) }, 'all'), h('button', { class: 'ct-mini', onclick: () => setOffK(all.map((f) => f.short), true) }, 'none'),
        h('button', { class: 'ct-mini', onclick: () => setOffK(all.filter((f) => f.boss).map((f) => f.short), true) }, 'no bosses'), h('button', { class: 'ct-mini', onclick: () => setOffK(all.filter((f) => f.water).map((f) => f.short), true) }, 'no water creatures')),
      h('div', { class: 'ct-chips' }, ...all.map((f) => h('label', { class: 'chip' + (offS.has(f.short) ? '' : ' on'), title: f.short + (f.boss ? ' · boss' : '') + (f.water ? ' · lives in water' : '') + (f.option ? ' · without its path' : '') },
        h('input', { type: 'checkbox', checked: !offS.has(f.short), onchange: (e) => setOffK([f.short], !e.target.checked) }), ' ' + nameOf(f.short) + (f.boss ? ' (boss)' : '')))));
  } else if (tab === 'Treasures') {
    const P = await lifePool().catch(() => ({ treasures: [] })), offT = new Set(G.offTreasures || []);
    const setOffT = (L, v) => { const S2 = new Set(G.offTreasures || []); for (const k of L) { if (v) S2.add(k); else S2.delete(k); } set('offTreasures', [...S2], true); };
    const L = P.treasures.slice().sort((a, b) => nameOf(a.short).localeCompare(nameOf(b.short)));
    out.push(section('Treasures'), select('Treasures', 'treasures', [['all', 'all of them'], [150, '150'], [100, '100'], [50, '50'], [25, '25'], [0, 'none']]),
      slider('Buried', 'buried', 0, 0.8, 0.01, pct, 'the share of the treasures (up to 20 carriers) that Pikmin dig up'),
      select('Heaviest treasure', 'maxWeight', [[null, 'what the Pikmin in play can carry'], [10, '10 carriers'], [20, '20 carriers'], [30, '30 carriers'], [50, '50 carriers']]),
      check('Worth more deeper in the cave', 'valueCurve', 'off: any treasure anywhere'),
      check('One treasure inside every boss (one of the most valuable; it drops when the boss is beaten)', 'bossTreasure', 'every treasure is in the cave exactly once: on the floor, buried or in a boss'),
      section('Which treasures (' + L.filter((t) => !offT.has(t.short)).length + ' of ' + L.length + ')'),
      h('div', { class: 'row' }, h('button', { class: 'ct-mini', onclick: () => setOffT(L.map((t) => t.short), false) }, 'all'), h('button', { class: 'ct-mini', onclick: () => setOffT(L.map((t) => t.short), true) }, 'none')),
      h('div', { class: 'ct-chips' }, ...L.map((t) => h('label', { class: 'chip' + (offT.has(t.short) ? '' : ' on'), title: t.short + ' · ' + t.weight + ' carriers · ' + t.value + ' Pokos' },
        h('input', { type: 'checkbox', checked: !offT.has(t.short), onchange: (e) => setOffT([t.short], !e.target.checked) }), ' ' + nameOf(t.short) + ' (' + t.weight + ')'))));
  } else if (tab === 'Gimmicks') {
    out.push(section('How many of each'), h('div', { class: 'hint' }, 'The seed picks a number between min and max; what does not fit is reported after building.'),
      ...GEN_N.map(([k, label, tip]) => { const v = (G.n || {})[k] || GEN_DEF.n[k] || [0, 0];
        const inp = (ix) => h('input', { type: 'number', min: 0, max: 200, step: 1, value: v[ix], style: { width: '56px' }, onchange: (e) => { const nv = v.slice(); nv[ix] = Math.max(0, Math.round(+e.target.value || 0)); set('n', { ...(G.n || {}), [k]: nv }); } });
        return h('div', { class: 'row', title: tip }, h('label', {}, label), inp(0), h('span', { class: 'muted small' }, 'to'), inp(1)); }),
      section('More'), check('Carry warps at climbing walls and lifts (treasures from up there can be carried home)', 'warps'),
      select('Water pools', 'water', [['normal', 'like the game (a bit more often)'], ['more', 'more'], ['off', 'none']]),
      section('Extras'),
      select('Creatures per grid cell', 'density', [[0, 'off (rooms decide)'], [0.5, '0.5 on average'], [1, '1 on average (kaizo)'], [1.5, '1.5 on average'], [2, '2 on average']], 'the cave is topped up until there are this many creatures per walkable 2.75 m grid cell on average; each one goes into the emptiest tile first - works for any map size'),
      select('Chaos', 'chaos', [[0, 'off'], [1, 'on (like Pikmin 2 Colossal Caverns)'], [1.5, 'kaizo'], [2, 'double']], 'creature packs, vents in the corridors too, eggs, Candypop Buds, nectar and bomb rocks all over, and no empty room, corridor or dead end'),
      select('Hazards', 'hazards', [[0, 'none'], [0.1, 'a few (1 in 10 rooms)'], [0.25, 'some (1 in 4 rooms)'], [0.5, 'many (1 in 2 rooms)']], 'the game\'s cave vents: fire, electrode, water geyser, ice and poison - each hurts the Pikmin that do not resist it'),
      slider('Extra wild Pikmin groups', 'squads', 0, 20, 1, (v) => (+v ? v + ' groups' : 'none'), 'groups of wild Pikmin (Pikmin per type each, a type in play) waiting in the deeper half of the cave'),
      slider('Bomb rocks', 'bombs', 0, 40, 1, (v) => (+v ? v + ' bomb rocks' : 'none'), 'bomb rocks lying about in the rooms'));
  } else if (tab === 'Dev' && devOn()) {
    // the dev menu (seed PIKHACKER): wider ranges, extra creatures, no locks, heavy treasures, the generator's own knobs and what the last build did
    const P = await lifePool().catch(() => ({ foes: [], roamers: [] })), all = [...P.foes, ...(P.roamers || [])].sort((a, b) => nameOf(a.short).localeCompare(nameOf(b.short)));
    const ex = { ...(G.devExtra || {}) }, pickS = h('select', {}, ...all.map((f) => h('option', { value: f.short }, nameOf(f.short) + (f.boss ? ' (boss)' : ''))));
    const nIn = h('input', { type: 'number', min: 1, max: 50, value: 5, style: { width: '56px' } });
    const L = CT.genLast, play = cavePlaythrough();
    const hideDec = h('input', { type: 'checkbox', checked: true });
    out.push(h('div', { class: 'hint' }, 'Dev menu: unlocked by the seed ' + DEV_SEED + '. The cave of this seed is built like any other.'),
      section('Look at the cave'), h('div', { class: 'row' }, h('button', { class: 'primary', title: 'the editor\'s drone view over the generated cave: every creature and treasure marked; the level is not started',
        onclick: async () => { if (!S.project.entities.some((e) => e.props && e.props.caveLife)) await randomCave(ST().caveSeed); const { closeWorkspace } = await import('./workspace.js'); closeWorkspace(); droneView({ hideDecor: hideDec.checked }); } }, 'Fly over the cave (drone view)'),
        h('label', { class: 'small' }, hideDec, ' hide decorations while flying')),
      h('div', { class: 'row' }, h('button', { title: 'green tiles: treasures there can be carried home; red: cut off; red posts: climbing walls / lifts without a carry warp; cyan lines: warp pairs', onclick: () => showCarry(!carryShown()) }, 'Show / hide carry paths')),
      h('div', { class: 'hint' }, 'Markers: bosses red, creatures orange, treasures yellow (buried darker), the base green, the way out blue. WASD fly, arrows turn and tilt, Q/E height, Tab or Esc to leave. Builds the cave of this seed first if there is none yet.'),
      section('Wider ranges'),
      slider('Health', 'health', 0.1, 20, 0.1, x, 'every creature\'s health'),
      slider('Creatures', 'foes', 0, 15, 0.1, (v) => (+v).toFixed(1) + ' a room'),
      slider('In corridors', 'corridorFoes', 0, 10, 0.1, x),
      slider('Pikmin per type', 'pikPer', 1, 100, 1, (v) => v + ' Pikmin'),
      slider('Copies of each boss', 'bossCopies', 1, 5, 1, (v) => '× ' + v),
      slider('Landing places', 'startRooms', 1, 30, 1, (v) => v + ' rooms'),
      section('Extra creatures'), h('div', { class: 'row' }, pickS, nIn, h('button', { onclick: () => { ex[pickS.value] = Math.max(1, Math.min(50, Math.round(+nIn.value || 1))); set('devExtra', ex, true); } }, 'Add')),
      ...Object.entries(ex).map(([k, n]) => h('div', { class: 'row' }, h('span', {}, n + ' × ' + nameOf(k)), h('button', { class: 'ct-mini', onclick: () => { delete ex[k]; set('devExtra', ex, true); } }, 'remove'))),
      // (the 'Free drone in the game' box is gone - user 2026-11-24: "dont let colossal caves touch the drone in any way"; the drone-freecam mod is used on its own)
      section('Rules'),
      check('No gates, bridges, climbing walls or lifts', 'devNoLocks', 'an open cave (Onions of a random start still come)', false),
      check('Treasures too heavy for your Pikmin too (Gold Bar, Watermelon ...)', 'devHeavy', '', false),
      section('Generator'),
      slider('Tries', 'devTries', 1, 10, 1, (v) => v + ' tries', 'how often a cave is grown again (each time on a bigger area) when a room did not fit'),
      slider('Growth per try', 'devGrow', 1.05, 2, 0.05, x, 'how much bigger the area gets each try'),
      section('Last build'), L ? h('pre', { class: 'small', style: { whiteSpace: 'pre-wrap' } }, JSON.stringify({ seed: L.seed, rooms: L.rooms + '/' + L.of, area: L.area, tries: L.tries, secs: L.secs, timings_ms: L.ph, targets: L.targets, got: L.got,
        locks: L.locks, playthrough: play, landing: L.landing, creatures: L.life && { n: L.life.foes, kinds: L.life.kinds, bosses: L.life.bosses, missed: L.life.missed, health: L.life.health }, treasures: L.life && { floor: L.life.treasures, inBosses: L.life.bossTreasures, buried: L.life.buried, warps: L.life.warps, tooHeavy: L.life.tooHeavy } }, null, 1)) : h('div', { class: 'muted' }, 'No cave built in this session yet.'));
  } else if (tab === 'Presets') {
    const own = ST().caveGenSaved || {}, nameIn = h('input', { type: 'text', placeholder: 'name', style: { width: '160px' } });
    const use = (g) => { ST().caveGen = JSON.parse(JSON.stringify(g)); markDirty('json'); redraw(); if (panelRoot) renderPanel(); };
    out.push(section('Presets'), ...Object.entries(PRESETS).map(([n, p]) => h('div', { class: 'row' }, h('button', { onclick: () => use(p.g) }, n), h('span', { class: 'muted small' }, ' ' + p.note))),
      section('Your own option sets'), h('div', { class: 'row' }, nameIn, h('button', { onclick: () => { const n = nameIn.value.trim(); if (!n) return; ST().caveGenSaved = { ...own, [n]: JSON.parse(JSON.stringify(ST().caveGen || {})) }; markDirty('json'); redraw(); } }, 'Save the current options')),
      ...Object.keys(own).map((n) => h('div', { class: 'row' }, h('b', {}, n), h('button', { onclick: () => use(own[n]) }, 'Use'), h('button', { class: 'ct-mini', onclick: () => { const o = { ...own }; delete o[n]; ST().caveGenSaved = o; markDirty('json'); redraw(); } }, 'delete'))));
    const L = CT.genLast;
    out.push(section('Last cave'), L ? h('div', { class: 'small' }, 'seed ' + L.seed + ' · ' + L.rooms + ' of ' + L.of + ' rooms · ' + L.secs + ' s · ' + (L.solvable ? 'can be finished' : 'NOT finishable')
      + (L.landing ? ' · landing place ' + L.landing.picked + ' of ' + L.landing.of : '') + (L.life ? ' · ' + L.life.foes + ' creatures (' + L.life.kinds + ' kinds, ' + L.life.bosses + ' bosses, health × ' + L.life.health + '), ' + L.life.treasures + ' treasures (' + L.life.buried + ' buried)' : '')
      + (L.got ? ' · ' + GEN_N.map(([k, label]) => label.toLowerCase() + ' ' + (L.got[k] || 0)).join(', ') : '')) : h('div', { class: 'muted' }, 'No cave built in this session yet.'));
  }
  return out;
}
// ---------------------------------------------------------------- dev: fly over the generated cave (user 2026-11-24: "a button in dev mode that show the
// generated map with all the enemies and treasure but doesnt start the level but sets you in the drone mode"): the editor's drone view over the cave,
// following the tile floors (a tile cave has no terrain), a marker over every creature (bosses red), treasure (yellow; inside a boss: the boss's
// marker), the base (green) and the way out (blue); decorations hidden while flying if asked. Tab / Esc leaves it and everything is put back.
let DRONE = null, droneHooked = false;
export function droneView({ hideDecor = true } = {}) {
  if (!C || !S.project) return null;
  if (DRONE) endDrone();
  const W = world(), cellZ = new Map();
  for (const [k, L] of W.cells) cellZ.set(k, Math.max(...L.map((o) => o.z)));
  const old = C.vp.terrainHeightAt, oldDecor = C.ents.hideDecor;
  let lastZ = 0;
  C.vp.terrainHeightAt = (x, y) => { const z = cellZ.get(Math.floor(x / CELL) + ',' + Math.floor(y / CELL)); if (z != null) lastZ = z; return lastZ; };
  const g = new THREE.Group(); g.name = 'colossal-drone-markers';
  const mk = (p, color, h0) => { const m = new THREE.Mesh(new THREE.ConeGeometry(h0 * 0.35, h0, 10), new THREE.MeshBasicMaterial({ color, depthTest: false, transparent: true, opacity: 0.85 }));
    m.rotation.x = -Math.PI / 2; m.position.copy(U2V(p[0], p[1], p[2] + 220 + h0 / 2)); m.renderOrder = 999; g.add(m); };
  const E = S.project.entities; let n = { boss: 0, foe: 0, treasure: 0 };
  for (const e of E) { const l = e.props && e.props.caveLife; if (!l || !e.pos) continue;
    if (l === 'boss') { mk(e.pos, '#ff3b30', 160); n.boss++; } else if (l === 'foe') { mk(e.pos, '#ff9f0a', 70); n.foe++; } else if (l === 'treasure') { mk(e.pos, e.props.buried ? '#c7a000' : '#ffd60a', 90); n.treasure++; } }
  const { pod } = startParts(), endE = E.find((e) => END_RE.exit.test(e.cls || '') || END_RE.hole.test(e.cls || ''));
  if (pod) mk(pod.pos, '#34c759', 220); if (endE) mk(endE.pos, '#0a84ff', 220);
  C.vp.helpers.add(g);
  if (hideDecor && C.ents.setHideDecor) C.ents.setHideDecor(true);
  const at = pod ? pod.pos : (W.tiles[0] || {}).pos || [0, 0, 0];
  C.vp.setMode('orbit'); C.vp.camera.position.copy(U2V(at[0], at[1], at[2] + 900)); C.vp.droneH = 900; C.vp.setMode('drone');
  DRONE = { g, old, oldDecor };
  if (!droneHooked) { droneHooked = true; on('camera-mode', (m) => { if (m !== 'drone') endDrone(); }); }          // (the event bus has no unsubscribe: one listener for good)
  log('drone view over the cave: ' + n.boss + ' bosses (red), ' + n.foe + ' creatures (orange), ' + n.treasure + ' treasures on the floor (yellow; buried darker), the base green, the way out blue · WASD fly, arrows turn / tilt, Q/E height, Tab or Esc to leave', 'ok');
  return n;
}
function endDrone() {
  if (!DRONE) return; const d = DRONE; DRONE = null;
  C.vp.helpers.remove(d.g); d.g.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });
  C.vp.terrainHeightAt = d.old; if (C.ents.setHideDecor) C.ents.setHideDecor(d.oldDecor);
  const hud = document.getElementById('hud'); if (hud) hud.textContent = '';
}
export const droneActive = () => !!DRONE;
let generating = false;
export async function randomCave(seed) {
  if (generating || building) { log('the random cave is still being built', 'warn'); return null; }
  seed = String(seed ?? ST().caveSeed ?? '').trim() || newSeed(); ST().caveSeed = seed; markDirty('json');
  generating = true; finishReveal(); const u0 = undoList().past.length, t0 = performance.now();
  try {
    await preloadKits();
    const G = genSet(), tt = await tileThemes(), themes = (ST().caveGenThemes || [...tt]).filter((t) => tt.has(t));
    if (!themes.length) { log('tick at least one theme with rooms', 'warn'); return null; }
    const corT = await corridorThemes(themes); if (!corT.length) { log('none of these themes has corridor pieces', 'warn'); return null; }
    if (!corT.includes(CT.theme)) CT.theme = corT[0];
    const { use, odd } = await genRooms(themes);
    if (!use.length) { log('no rooms to place: every room of these themes is left out (Corridor brush > pieces)', 'warn'); return null; }
    // every cave tile and what belongs to it goes (the base, the Captain and the end stay and are moved into rooms)
    // (2026-11-24 fix: the pebbles are props, not modules - they were left behind by every rebuild)
    const old = S.project.entities.filter((e) => e.props && (e.props.caveGen || e.props.tile));
    if (old.length) { commit([], old, 'remove ' + old.length + ' cave tiles'); doorCache = null; }
    if ((G.roomShare ?? 1) < 1 && use.length > 1) {          // (options: not every room - a seeded share of them)
      rnd = seeded(seed + '#rooms'); shuffle(use); use.splice(Math.max(1, Math.round(use.length * G.roomShare)));
    }
    // (chaos, P2 Colossal Caverns: "almost every cave unit, though only a handful of the larger units") small and middle rooms, a few big ones for bosses
    if (+G.bigRooms >= 0 && G.bigRooms !== null && G.bigRooms !== undefined && G.bigRooms !== '') {
      rnd = seeded(seed + '#big'); const big = shuffle(use.filter((x) => x.t.W * x.t.H > 12)), keep = new Set(big.slice(0, Math.round(+G.bigRooms)));
      for (let i = use.length - 1; i >= 0; i--) if (use[i].t.W * use[i].t.H > 12 && !keep.has(use[i])) use.splice(i, 1);
    }
    const need = use.reduce((a, x) => a + x.t.W * x.t.H, 0), targets = genTargets(G, seed);
    let res = null, area = 0, tries = 0;
    const TRY = Math.max(1, Math.min(10, Math.round(G.devTries || 5))), GROW = Math.max(1.05, Math.min(2, +G.devGrow || 1.3));          // (dev: tries, growth per try)
    if (G.devNoLocks) for (const k of Object.keys(targets)) targets[k] = 0;          // (dev: no gates, bridges, walls or lifts)
    GEN_DECOR = G.decor ?? 1;
    for (let k = 0; k < TRY; k++) {
      tries = k + 1; rnd = seeded(seed + '#' + k);
      const cells = genArea(Math.round(need * G.space * Math.pow(GROW, k))); area = cells.length;
      const u1 = undoList().past.length;
      res = await buildCorridor({ cells, z: 0, gen: { must: new Map(use.map((x) => [x.t.pkg, x])), themes, hills: G.hills, branch: G.branch, swap: G.swap, loops: +G.loops || 0, left: { ...targets }, last: k === TRY - 1 } }, null);
      if (res && !res.retry && res.bridges && res.bridges.length) placeBridges(res.bridges, seed);
      if (res && !res.retry && res.walls && res.walls.length) { const pw = placeWalls(res.walls, seed); res.liftFields = pw.fields; res.lifts = pw.lifts; }          // (wallBacks removed: user 2026-11-24 "remove the climbing wall background" - it stood beside the wall)
      if (res && !res.retry && k < TRY - 1) {
        finishReveal(); const parts = check().parts;
        if (parts > 1) {          // a piece that does not exist in a theme cut a corridor: never keep a cave in two - undo this try, grow the next one
          log('seed ' + seed + ': the cave came out in ' + parts + ' parts (' + (res.missing || []).join(', ') + ' missing in ' + (res.themesMissing || []).join(', ') + ') - again', 'info');
          for (let n = undoList().past.length - u1; n > 0; n--) undo();
          doorCache = null; res = { retry: true, left: 0 }; continue;
        }
      }
      if (!res || !res.retry) break;
      log('seed ' + seed + ': ' + res.left + ' room' + (res.left === 1 ? '' : 's') + ' did not fit - again on a bigger area', 'info');
    }
    if (!res || res.retry) { log('the random cave could not be built', 'warn'); return null; }
    rnd = seeded(seed + '#ends');
    const R = res.rooms.slice().sort((a, b) => a.n - b.n);
    // landing places (options): the seed picks the start among N rooms spread over the cave (in growth order); the end stays in the room grown last
    const nLand = Math.max(1, Math.min(Math.round(G.startRooms || 1), R.length - 1)), land = [...new Set(Array.from({ length: nLand }, (_, i) => Math.round(i * (R.length - 2) / Math.max(1, nLand))))];
    const pick = land[Math.floor(seeded(seed + '#land')() * land.length)] || 0;
    const first = R[pick] && R[pick].en, last = R.length > 1 ? R[R.length - 1].en : null;
    const ph = {}, tp = () => Math.round(performance.now() - t0); ph.build = tp();
    rnd = seeded(seed + '#extras');
    const extras = placeRoomExtras(seed, G); ph.extras = tp();
    if (first) await startInRoom(first.id);
    if (last) await endInRoom(last.id, await endKind()); ph.startEnd = tp();
    rnd = seeded(seed + '#locks');
    const start = startPlan(G, seed);
    const locks = first ? await placeLocks(seed, first, G, start, targets) : null; ph.locks = tp();
    rnd = seeded(seed + '#pikmin');
    const squads = first ? await placeStartPikmin(first, start, seed, G) : 0; ph.pikmin = tp();
    if (locks) await setGenFields([...locks.fields, ...(res.liftFields || [])]); ph.fields = tp();
    rnd = seeded(seed + '#life');
    const life = first ? await placeLife(seed, first, G, start, locks) : null; ph.life = tp();
    if (life && G.ziplines !== 0) { life.ziplines = await placeZiplines(seed, G).catch((e) => 'error: ' + e.message); ph.ziplines = tp(); }
    clearDecorUnder(seed); ph.decor = tp();
    const steps = undoList().past.length - u0; if (steps > 1) mergeUndo(steps, 'random cave ' + seed);
    const play = first ? cavePlaythrough() : null;
    doorCache = null; const finalCheck = check();
    const placed = R.length, out = { seed, rooms: placed, of: use.length, odd, area, tries, open: finalCheck.open, secs: +((performance.now() - t0) / 1000).toFixed(1), first: first && first.id, last: last && last.id,
      locks: locks && locks.counts, buttonsBehindGates: locks && locks.behind, solvable: play && play.solvable, steps: play && play.steps,
      bridges: (res.bridges || []).length, walls: (res.walls || []).length - (res.lifts || 0), lifts: res.lifts || 0, targets, extras, ph: { ...ph, ...((locks && locks.lph) || {}) }, placedN: locks && locks.placedN, material: locks && locks.material, start: start.mode === 'all' ? 'all' : start.types[0], onions: locks && locks.onions, squads, life, landing: { of: land.length, picked: land.indexOf(pick) + 1 } };
    CT.genLast = out;
    log('random cave ' + seed + ': ' + placed + ' of ' + use.length + ' rooms placed (' + themes.join(', ') + '), ' + area + ' cells of space, ' + tries + ' tr' + (tries === 1 ? 'y' : 'ies') + ', ' + out.secs + ' s'
      + (odd.length ? ' - left out (doors off the grid, they cannot join): ' + odd.join(', ') : ''), placed === use.length ? 'ok' : 'warn');
    log('start: ' + (start.mode === 'all' ? '10 of every type (' + start.types.join(', ') + ')' : '10 ' + start.types[0] + ' Pikmin; the other types come from their Onions: ' + Object.entries((locks && locks.onions) || {}).map(([t, d]) => t + (d ? ' (behind ' + d + ' gate' + (d === 1 ? '' : 's') + ')' : '')).join(', ')) + ' | ' + extras.addons + ' room add-ons, ' + extras.pools + ' rooms with water, ' + (res.bridges || []).length + ' bridges, ' + ((res.walls || []).length - (res.lifts || 0)) + ' climbing walls, ' + (res.lifts || 0) + ' lifts', 'ok');
    { const got = { bridges: (res.bridges || []).length, walls: (res.walls || []).length - (res.lifts || 0), lifts: res.lifts || 0, ...((locks && locks.placedN) || {}) };
      const short = GEN_N.filter(([k]) => (got[k] || 0) < targets[k]).map(([k, label]) => label.toLowerCase() + ' ' + (got[k] || 0) + ' of ' + targets[k]);
      if (short.length) log('not every one fitted in this cave (no fitting spot left): ' + short.join(', '), 'info'); out.got = got; }
    if (locks) log('gates: ' + Object.entries(locks.counts).map(([k, v]) => v + ' ' + k).join(', ') + (locks.behind ? ' - ' + locks.behind + ' button' + (locks.behind === 1 ? '' : 's') + ' behind other gates' : '') + ' | playthrough: ' + (play.solvable ? 'everything reachable, ' + play.steps + ' gates opened on the way' : play.missing + ' tiles NOT reachable'), play && play.solvable ? 'ok' : 'warn');
    if (life) log('creatures: ' + life.foes + ' (' + life.kinds + ' of ' + life.ofKinds + ' kinds, ' + life.bosses + ' bosses' + (life.missed.length ? '; no room for ' + life.missed.join(', ') : '') + ') | treasures: ' + (life.treasures + life.bossTreasures) + ' of ' + life.ofTreasures + ' (' + life.bossTreasures + ' inside bosses, ' + life.buried + ' buried, ' + life.warps + ' carry warps' + (life.lostTreasures.length ? '; no spot for ' + life.lostTreasures.length : '') + (life.tooHeavy.length ? '; too heavy for 80 Pikmin: ' + life.tooHeavy.join(', ') : '') + ')', life.missed.length || life.lostTreasures.length ? 'warn' : 'ok');
    if (first) C.vp.focusOn && focusCave();
    renderPanel();
    return out;
  } finally { rnd = Math.random; generating = false; GEN_DECOR = 1; }
}
export const DEV_SEED = 'APPLESAUS';          // (user 2026-11-24: "make the dev menu type applesaus"; was PIKHACKER)          // typing this seed shows the Dev tab of the options (user 2026-11-24: "a dev menu ... after you put in a special seed it unlocks")
export const devOn = () => [DEV_SEED, 'APPLESAUCE'].includes(String(ST().caveSeed || '').trim().toUpperCase());          // the spelled-out word works too
export const newSeed = () => Math.random().toString(36).slice(2, 8).toUpperCase();
function focusCave() {
  const b = new THREE.Box3(); for (const e of S.project.entities) { if (!isTile(e)) continue; const g = C.ents.proxies.get(e.id); if (g) b.expandByObject(g); }
  if (!b.isEmpty()) C.vp.focusOn(b);
}
// decorations placed before 2026-11-17 lie exactly on the floor: flat ones (moss, dirt, sand) go up 1 - 1.5 cm, once (props.tile.lifted)
async function oldFlat() {
  const out = [];
  for (const e of S.project.entities) {
    const tl = e.props && e.props.tile; if (!tl || tl.kind !== 'DC' || tl.lifted || !tl.on) continue;
    const pkg = e.modulePkg || e.meshPkg, k = await kitOf(themeOfPkg(pkg) || tl.theme).catch(() => null), d = k && k.decor.find((x) => x.pkg === pkg);
    if (d && d.foot && (d.foot[5] - d.foot[4]) * (e.scale ? e.scale[2] : 1) < 40) out.push(e);
  }
  return out;
}
export async function liftFlatDecor() {
  const L = await oldFlat(); if (!L.length) { log('no flat decorations left to lift', 'info'); return 0; }
  C.ents.setPose(L, (e) => { e.pos = [e.pos[0], e.pos[1], +(e.pos[2] + 1 + Math.round(rnd() * 5) / 10).toFixed(1)]; e.props.tile.lifted = true; }, 'lift ' + L.length + ' flat decorations');
  log(L.length + ' flat decorations lifted 1 - 1.5 cm (they flickered through the floor in the game)', 'ok'); refreshCheck(); return L.length;
}
// the whole map: every corridor gets the doors its neighbours need (also for levels built before this, Check > Connect corridors)
export async function connectCorridors(label = 'connect corridors') {
  await preloadKits();
  const r = await materialize(solveCorridors(), label, CT.theme, true);
  log(r.redrawn ? r.redrawn + ' corridor piece' + (r.redrawn === 1 ? '' : 's') + ' redrawn so everything that touches connects' : 'the corridors already connect', r.redrawn ? 'ok' : 'info');
  return r;
}
// the brush marks (user 2026-11-17: "I want to see which tiles I have selected to build on ... show that the tiles get placed one by one from
// the start"): the start green, the cells after it blue with an arrow to the next one, cells whose tile is replaced orange, cells not built red
const MK = { start: '#4cd964', cell: '#59c3ff', over: '#ffb347', stop: '#ff4d4d' };
function cellMark(key, z, color, next, start) {
  const [kx, ky] = key.split(',').map(Number), cx = kx * CELL, cy = ky * CELL, g = new THREE.Group(), r = HALF - 10, zz = z + 10;
  const mat = (o) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity: o, depthTest: false, side: THREE.DoubleSide });
  const fill = new THREE.Mesh(new THREE.PlaneGeometry(2 * r, 2 * r), mat(start ? 0.5 : 0.36)); fill.position.copy(U2V(cx, cy, zz)); g.add(fill);
  const line = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([[-r, -r], [r, -r], [r, r], [-r, r]].map(([dx, dy]) => U2V(cx + dx, cy + dy, zz))),
    new THREE.LineBasicMaterial({ color, transparent: true, opacity: 1, depthTest: false })); g.add(line);
  if (start) { const s = 46, dot = new THREE.Mesh(new THREE.CircleGeometry(s, 24), mat(0.95)); dot.position.copy(U2V(cx, cy, zz + 1)); g.add(dot); }
  if (next) {                      // an arrow toward the next cell of the stroke
    const v = [next[0] - kx, next[1] - ky], pp = [-v[1], v[0]], P = (a, b) => U2V(cx + v[0] * a + pp[0] * b, cy + v[1] * a + pp[1] * b, zz + 1);
    const geo = new THREE.BufferGeometry().setFromPoints([P(95, 0), P(35, 38), P(35, -38)]);
    g.add(new THREE.Mesh(geo, mat(0.95)));
  }
  g.traverse((o) => { o.renderOrder = 36; o.raycast = () => {}; });
  return g;
}
function drawPath() {
  clearMarks(); if (!CT.path) return;
  marks = new THREE.Group(); C.vp.helpers.add(marks); marks.userData.byKey = new Map();
  const W = world(), cs = [...new Map(CT.path.cells.map((c) => [cellKey(...c), c])).values()];
  cs.forEach((c, i) => {
    const k = cellKey(...c);
    const fl = (W.cells.get(k) || []).filter((o) => Math.abs(o.z - CT.path.z) < 150), z = fl.length ? Math.max(...fl.map((o) => o.z)) : CT.path.z;
    const col = i === 0 ? MK.start : fl.length ? MK.over : MK.cell;
    const m = cellMark(k, z, col, null, i === 0); marks.add(m); marks.userData.byKey.set(k, m);
  });
}
// the cell under the mouse: on a tile's floor where the mouse is over one (a raised room is hit where you see it), else on the floor-height plane
function brushCell(e) {
  const meshes = []; for (const t of world().tiles) { const g = C.ents.proxies.get(t.id); if (g) g.traverse((o) => { if (o.isMesh) meshes.push(o); }); }
  const hit = meshes.length ? C.vp.pick(e, meshes) : null;
  if (hit && hit.face && hit.face.normal.clone().transformDirection(hit.object.matrixWorld).z > 0.6) {
    const c = cellOf([hit.point.x, -hit.point.y]), fl = world().cells.get(cellKey(...c)) || [];
    if (fl.length) { const o = fl.reduce((a, b) => (Math.abs(b.z - hit.point.z) < Math.abs(a.z - hit.point.z) ? b : a)); return { c, z: o.z }; }
  }
  const p = planeHit(e, CT.level); return p ? { c: cellOf(p), z: CT.level } : null;
}
// where a stroke from cell k0 (toward k1) starts: on the tile there (a room: its door toward the stroke), at a door that opens onto it, beside a
// corridor - else the clicked cell is a new start at the floor height
function strokeStart(k0, k1, z0, W = world()) {
  const nameOf = (id) => ((W.mods.find((m) => m.id === id) || {}).name || 'a tile').replace(/ \d+$/, '');
  const on = (W.cells.get(k0) || []).map((o) => W.mods.find((m) => m.id === o.id)).filter(Boolean)[0];
  if (on) { const dd = k1 ? doorsOf(connsOfEntity(on), on.pos, on.yaw || 0).find((q) => outCell(q) === k1) : null; return { z: dd ? dd.z : on.pos[2], from: 'on ' + nameOf(on.id) }; }
  const dr = W.doors.find((q) => outCell(q) === k0 && !q.met); if (dr) return { z: dr.z, from: 'at a door of ' + nameOf(dr.id) };
  const nb = NB4(k0).flatMap((nk) => W.cells.get(nk) || []); if (nb.length) return { z: nb[0].z, from: 'beside ' + nameOf(nb[0].id) };
  return { z: z0, from: null };
}
function hideNew(list) { for (const e of list) { const g = C.ents.proxies.get(e.id); if (g) g.visible = false; } }
function showProxy(id) { const g = C.ents.proxies.get(id); if (!g) return; const e = S.project && S.project.entities.find((x) => x.id === id); g.visible = !!e && !C.ents.hidden.has(id) && !C.ents.autoHidden(e); }
// lay the new pieces out one by one in walk order; each one takes away the mark under it; cells not built turn red and fade
function startReveal(laid, order, cut, pathMarks) {
  const byKey = pathMarks && pathMarks.userData.byKey;
  if (byKey) for (const k of cut) { const m = byKey.get(k); if (m) m.traverse((o) => { if (o.material) o.material.color.set(MK.stop); }); }
  const steps = new Map(), stepOf = new Map();
  for (const e of laid) {
    if (!isTile(e)) continue;
    const ks = cellsOf(e.props.tile, e.pos, e.yaw || 0), idx = Math.min(...ks.map((k) => (order.has(k) ? order.get(k) : 1e9)));
    stepOf.set(e.id, idx); if (!steps.has(idx)) steps.set(idx, { ids: [], keys: [] }); steps.get(idx).ids.push(e.id); steps.get(idx).keys.push(...ks);
  }
  for (const e of laid) if (!isTile(e)) { const on = e.props && e.props.tile && e.props.tile.on, st = steps.get(stepOf.get(on)); if (st) st.ids.push(e.id); else showProxy(e.id); }
  const list = [...steps.keys()].sort((a, b) => a - b).map((k) => steps.get(k));
  const R = reveal = { marks: pathMarks, ids: laid.map((e) => e.id), hidden: new Set(laid.map((e) => e.id)), list, n: 0, timer: null, wait: Math.max(35, Math.min(140, 2600 / Math.max(1, list.length))), per: Math.max(1, Math.ceil(list.length / 160)) };
  const tick = () => {
    if (reveal !== R) return;
    const many = R.list.slice(R.n, R.n + R.per); R.n += R.per;
    if (many.length) { for (const st of many) { for (const id of st.ids) { showProxy(id); R.hidden.delete(id); } if (byKey) for (const k of st.keys) { const m = byKey.get(k); if (m) { pathMarks.remove(m); byKey.delete(k); } } } drawDoors(); R.timer = setTimeout(tick, R.wait); return; }
    R.timer = setTimeout(() => { if (reveal === R) finishReveal(); }, cut.length ? 1500 : 200);
  };
  tick();
}
export function finishReveal() {
  const R = reveal; if (!R) return; reveal = null; hoverKey = ''; clearTimeout(R.timer);
  for (const id of R.ids) showProxy(id);
  drawDoors();
  if (R.marks && marks === R.marks) clearMarks(); else if (R.marks) { C.vp.helpers.remove(R.marks); R.marks.traverse((o) => { if (o.geometry) o.geometry.dispose(); }); }
}
export const revealing = () => !!reveal;

// decoration brush: CT.brush.n pieces per dab inside the circle, on the tile floor; turn and size by the game's own numbers (backend rules)
async function decorDab(p) {
  const W0 = world(), here = new Set(W0.tiles.map(themeOf));
  const ths = ST().decorAny ? (await loadThemes()).map((t) => t.id) : [...new Set([CT.theme, ...here])];
  const kits = await Promise.all(ths.map((th) => kitOf(th).catch(() => null)));
  const all = kits.filter(Boolean).flatMap((k) => k.decor).filter((d) => CT.brush.groups.includes(d.group) && pieceOn(d));
  if (!all.length || !CT.stroke) return;
  const tileTheme = (x, y) => { const o = (W0.cells.get(cellKey(...cellOf([x, y]))) || [])[0], e = o && W0.mods.find((m) => m.id === o.id); return e ? themeOf(e) : CT.theme; };
  await ensureSpots(world().tiles.map((e) => e.modulePkg));
  const made = CT.stroke.made;
  for (let k = 0; k < CT.brush.n; k++) {
    const a = rnd() * Math.PI * 2, r = Math.sqrt(rnd()) * CT.brush.r, x = p[0] + Math.cos(a) * r, y = p[1] + Math.sin(a) * r;
    const pool = ST().decorAny ? all : all.filter((q) => themeOfPkg(q.pkg) === tileTheme(x, y)); if (!pool.length) continue;      // the tile's own theme
    const d = pool[Math.floor(rnd() * pool.length)], R = d.rule, r1 = footR(d, 1);
    const cl = clearanceAt(x, y, p[2]); if (!cl) continue;                // no floor there, or right at a wall
    let sxy = R.xy[0] + rnd() * (R.xy[1] - R.xy[0]);
    if (r1 * sxy > cl.c - MARGIN) { sxy = (cl.c - MARGIN) / r1; if (sxy < R.xy[0] || R.turn === 'grid') continue; }
    sxy = Math.floor(sxy * 100) / 100;
    if (made.some((m) => Math.hypot(m.pos[0] - x, m.pos[1] - y) < Math.max(30, SOLIDG.includes(d.group) ? (r1 * sxy + (m._r || 0)) * 0.75 : 0))) continue;
    const yaw = R.turn === 'free' ? Math.round(rnd() * 360) : [0, 90, 180, 270][Math.floor(rnd() * 4)];
    const sz = R.z[0] === R.xy[0] && R.z[1] === R.xy[1] ? sxy : Math.min(R.z[0] + rnd() * (R.z[1] - R.z[0]), Math.max(sxy, R.z[0]));
    const rz = restZ(floorUnder(cl.e.modulePkg, d, cl.lx, cl.ly, yaw - (cl.e.yaw || 0), sxy), isFlat(d, sz)); if (rz == null) continue;      // not on a slope / step
    const en = decorEntity(d, [x, y, cl.e.pos[2] + rz], yaw, sxy, sz);
    Object.defineProperty(en, '_r', { value: r1 * sxy, enumerable: false });
    S.project.entities.push(en); C.ents.add(en); made.push(en);       // shown at once; one undo step when the stroke ends (up)
  }
}

// ---------------------------------------------------------------- open doors, check, ground under the tiles
export async function closeOpenDoors() {
  const W = world(), made = [], taken = new Set(); let blocked = 0, none = 0;
  for (const d of W.doors) {
    if (d.met) continue;
    const owner = W.mods.find((e) => e.id === d.id); if (!owner || !isTile(owner)) continue;
    const oc = outCell(d);
    if (occupied(W, oc, d.z) || taken.has(oc + '@' + Math.round(d.z))) { blocked++; continue; }
    const kit = await kitOf(themeOf(owner));
    const caps = kit.tiles.filter((t) => !t.odd && t.kind === 'CP' && t.conns.length === 1 && t.W === 1 && t.H === 1), fullCaps = caps.filter((t) => !t.plug);
    const L = fullCaps.length ? fullCaps : caps, cap = L[Math.floor(rnd() * L.length)];
    if (!cap) { none++; continue; }
    const c = cap.conns[0], yaw = ny(d.yaw + 180 - c[3]), [dx, dy] = rot(c[0], c[1], yaw);
    made.push(tileEntity(cap, [d.x - dx, d.y - dy, d.z - c[2]], yaw, themeOf(owner))); taken.add(oc + '@' + Math.round(d.z));
  }
  const deco = [];
  for (const en of made) { const k = await kitOf(themeOf(en)), t = k.tiles.find((x) => x.pkg === en.modulePkg); if (t) deco.push(...await autoDecor(en, t, themeOf(en))); }
  if (made.length) C.ents.addEntities([...made, ...deco], 'close ' + made.length + ' open doors');
  log(made.length + ' open door' + (made.length === 1 ? '' : 's') + ' closed with a dead end' + (blocked ? ' · ' + blocked + ' run into another tile (move or turn one of them)' : '') + (none ? ' · ' + none + ' in a theme without a dead end piece' : ''), made.length ? 'ok' : 'warn');
}
// every automatic decoration measured against its tile: inside the floor clearance (footprint circle), big pieces on one of the room's game spots
export async function fitCheck() {
  const E = S.project.entities, slots = await slotsAll(), r = { pieces: 0, fit: 0, through: [], big: 0, bigOnSpot: 0, edges: 0, bigOutsideRooms: 0 };
  await ensureSpots(E.filter(isTile).map((e) => e.modulePkg));
  for (const e of E) {
    const tl = e.props && e.props.tile; if (!tl || tl.kind !== 'DC' || !tl.on) continue;
    const owner = E.find((x) => x.id === tl.on); if (!owner) continue;
    const pkg = e.modulePkg || e.meshPkg, k = await kitOf(themeOfPkg(pkg) || tl.theme).catch(() => null), d = k && k.decor.find((x) => x.pkg === pkg); if (!d) continue;
    r.pieces++; if (d.group === 'Edges') r.edges++;
    const [lx, ly] = rot(e.pos[0] - owner.pos[0], e.pos[1] - owner.pos[1], -(owner.yaw || 0));
    if (d.group === 'Big pieces') {
      r.big++; if (owner.props.tile.kind !== 'RM') r.bigOutsideRooms++;
      if ((slots[owner.modulePkg] || []).some((s) => s[0] === pkg && Math.hypot(s[1] - lx, s[2] - ly) < 2)) r.bigOnSpot++;
      continue;
    }
    const sp = spotIndex(owner.modulePkg).get(Math.round((lx - 5) / 20) + ',' + Math.round((ly - 5) / 20)), need = footR(d, e.scale[0]);
    if (sp && sp[3] - MARGIN >= need - 0.5) r.fit++; else r.through.push(d.label + ' r ' + Math.round(need) + ' clearance ' + (sp ? sp[3] : 'none'));
  }
  r.through = r.through.slice(0, 8);
  return r;
}
// floating: for every automatic decoration the floor under its whole footprint (the tile's 20 cm floor raster) against the piece's underside;
// gap = how far its lowest point hangs above the floor at the lowest place under it
export async function floatCheck() {
  const E = S.project.entities, out = { flat: [], tall: [] };
  await ensureSpots(E.filter(isTile).map((e) => e.modulePkg));
  for (const e of E) {
    const tl = e.props && e.props.tile; if (!tl || tl.kind !== 'DC' || !tl.on || tl.group === 'Big pieces') continue;
    const owner = E.find((x) => x.id === tl.on); if (!owner) continue;
    const pkg = e.modulePkg || e.meshPkg, k = await kitOf(themeOfPkg(pkg) || tl.theme).catch(() => null), d = k && k.decor.find((x) => x.pkg === pkg); if (!d || !d.foot) continue;
    const f = d.foot, sx = e.scale[0], sz = e.scale[2], idx = spotIndex(owner.modulePkg), floors = [];
    for (let u = f[0] * sx; u <= f[1] * sx; u += 10) for (let v = f[2] * sx; v <= f[3] * sx; v += 10) {
      const [wx, wy] = rot(u, v, e.yaw || 0), [lx, ly] = rot(e.pos[0] + wx - owner.pos[0], e.pos[1] + wy - owner.pos[1], -(owner.yaw || 0));
      const sp = idx.get(Math.round((lx - 5) / 20) + ',' + Math.round((ly - 5) / 20)); if (sp) floors.push(owner.pos[2] + sp[2]);
    }
    if (!floors.length) continue;
    const bottom = e.pos[2] + f[4] * sz, gap = bottom - Math.min(...floors), spread = Math.max(...floors) - Math.min(...floors);
    ((f[5] - f[4]) * sz < 40 ? out.flat : out.tall).push({ gap, spread, name: d.label, group: d.group, bottomBelowOrigin: f[4] * sz });
  }
  const sum = (L) => { const g = L.map((x) => x.gap).sort((a, b) => a - b), q = (p) => (g.length ? +g[Math.min(g.length - 1, Math.floor(p * g.length))].toFixed(1) : null);
    return { n: L.length, median: q(0.5), p90: q(0.9), max: q(1), over3: g.filter((x) => x > 3).length, over10: g.filter((x) => x > 10).length,
      worst: L.sort((a, b) => b.gap - a.gap).slice(0, 4).map((x) => x.name + ' (' + x.group + ') ' + x.gap.toFixed(1) + ' cm, floor spread ' + x.spread.toFixed(0) + ', mesh starts ' + x.bottomBelowOrigin.toFixed(0)) }; };
  return { flat: sum(out.flat), tall: sum(out.tall) };
}
export function check() {
  const W = world(), tiles = W.tiles;
  let overlap = 0; for (const [, occ] of W.cells) for (let i = 0; i < occ.length; i++) for (let j = i + 1; j < occ.length; j++) if (Math.abs(occ[i].z - occ[j].z) < 150) overlap++;
  let rock = 0; for (const [k, rs] of W.reach) if ((W.cells.get(k) || []).some((o) => rs.some((r) => r.id !== o.id))) rock++;
  let mismatch = 0; for (let i = 0; i < W.doors.length; i++) for (let j = i + 1; j < W.doors.length; j++) { const a = W.doors[i], b = W.doors[j]; if (a.id !== b.id && Math.hypot(a.x - b.x, a.y - b.y) < 30 && Math.abs(a.z - b.z) >= 25 && ny(a.yaw - b.yaw) === 180 && !(a.bridge && a.bridge === b.bridge)) mismatch++; }
  const open = W.doors.filter((d) => !d.met && tiles.some((t) => t.id === d.id)).length;
  const par = new Map(tiles.map((t) => [t.id, t.id])), find = (x) => (par.get(x) === x ? x : find(par.get(x)));
  for (const d of W.doors) if (d.met && par.has(d.id) && par.has(d.to)) par.set(find(d.id), find(d.to));
  const parts = new Set(tiles.map((t) => find(t.id))).size;
  return { tiles: tiles.length, open, overlap, parts, rock, mismatch };
}
function refreshCheck() { const el = document.getElementById('ct-check'); if (el) el.replaceChildren(...checkRows()); }
function checkRows() {
  const r = check();
  if (!r.tiles) return [h('div', { class: 'muted small' }, 'No tiles yet.')];
  const row = (ok, text) => h('div', { class: 'small', style: { color: ok ? 'var(--ok, #4cd964)' : 'var(--warn, #ffb340)' } }, (ok ? 'OK  ' : '!  ') + text);
  return [row(true, r.tiles + ' tile' + (r.tiles === 1 ? '' : 's')),
    row(!r.overlap, r.overlap ? r.overlap + ' cell' + (r.overlap === 1 ? '' : 's') + ' with two tiles on top of each other' : 'no tiles on top of each other'),
    ...(r.rock ? [row(false, r.rock + ' cell' + (r.rock === 1 ? '' : 's') + ' under the rock wall of a room (it sticks through that tile)')] : []),
    ...(r.mismatch ? [row(false, r.mismatch + ' door' + (r.mismatch === 1 ? '' : 's') + ' facing a door at another height (they do not join)')] : []),
    row(r.parts <= 1, r.parts <= 1 ? 'every tile is reachable' : r.parts + ' separate parts: not every room can be walked to'),
    row(!r.open, r.open ? r.open + ' open door' + (r.open === 1 ? '' : 's') + ' (red): the Pikmin can walk out there' : 'no open doors')];
}
// the project's own ground is cut away under the tiles (they bring their own floor); cells cut by this are remembered so they come back
export function syncHoles() {
  const T = S.terrain; if (!T || !T.holes || !S.project) return;
  const st = (S.project.settings ||= {});
  if (st.tileOnly) return;                 // tiles only: all the ground is gone already (setTileOnly)
  const prev = new Set(st.tileHoles || []), want = new Set();
  if (st.tileCutGround !== false) {
    for (const e of world().tiles) {
      const [a, b, c, d] = rectOf(e.props.tile, e.yaw || 0), x0 = e.pos[0] + a + 10, x1 = e.pos[0] + b - 10, y0 = e.pos[1] + c + 10, y1 = e.pos[1] + d - 10;
      const j0 = Math.max(0, Math.floor((x0 - T.origin[0]) / T.cell)), j1 = Math.min(T.n - 2, Math.floor((x1 - T.origin[0]) / T.cell));
      const i0 = Math.max(0, Math.floor((y0 - T.origin[1]) / T.cell)), i1 = Math.min(T.n - 2, Math.floor((y1 - T.origin[1]) / T.cell));
      for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
        const cx = T.origin[0] + (j + 0.5) * T.cell, cy = T.origin[1] + (i + 0.5) * T.cell;
        if (cx > x0 && cx < x1 && cy > y0 && cy < y1) want.add(i * T.n + j);
      }
    }
  }
  const on = [...want].filter((k) => !prev.has(k) && !T.holes[k]), off = [...prev].filter((k) => !want.has(k)), onS = new Set(on);
  if (!on.length && !off.length) return;
  for (const k of on) T.holes[k] = 1;
  for (const k of off) T.holes[k] = 0;
  st.tileHoles = [...want].filter((k) => prev.has(k) || onS.has(k));
  const all = [...on, ...off], ii = all.map((k) => Math.floor(k / T.n)), jj = all.map((k) => k % T.n);
  markDirty('holes'); markDirty('json');
  C.tv.updateRect(Math.min(...ii), Math.max(...ii), Math.min(...jj), Math.max(...jj), true);
}

// tiles only (like the game's caves: nothing outside the tiles): every ground cell becomes a hole; the cells that were holes before are kept
// so switching it off gives the ground back as it was
export function setTileOnly(v) {
  const T = S.terrain; if (!T || !T.holes || !S.project) return;
  const st = (S.project.settings ||= {});
  if (!!st.tileOnly === !!v) return;
  if (v) { const before = []; for (let k = 0; k < T.holes.length; k++) if (T.holes[k]) before.push(k); st.tileOnlyKeep = before; T.holes.fill(1); st.tileOnly = true; }
  else { T.holes.fill(0); for (const k of (st.tileOnlyKeep || [])) T.holes[k] = 1; st.tileOnly = false; delete st.tileOnlyKeep; st.tileHoles = []; syncHoles(); }
  markDirty('holes'); markDirty('json');
  C.tv.updateRect(0, T.n - 1, 0, T.n - 1, true);
  log(v ? 'tiles only: the project ground is gone, the tiles are the whole cave' : 'the project ground is back', 'ok');
}

// ---------------------------------------------------------------- the Cave tiles tab (left side)
export function buildPanel() {
  panelRoot = h('div', { class: 'ct-panel' });
  if (!S.project) { panelRoot.append(h('div', { class: 'muted' }, 'Open or create a project (File menu).')); return panelRoot; }
  renderPanel();
  return panelRoot;
}
function doorsSvg(t, s) {
  return t.conns.map((c) => '<circle cx="' + (c[0] / CELL * s).toFixed(1) + '" cy="' + ((c[1] + t.H * CELL) / CELL * s).toFixed(1) + '" r="' + Math.max(3, s / 9).toFixed(1) + '" fill="#4cd964" stroke="#0a3" stroke-width="1"/>').join('');
}
// the tile seen from above, rendered once from its own models (saved as an icon), the doors as green dots; it turns with the tile (Turn)
function pic(t, size = 64) {
  const s = size / Math.max(t.W, t.H, 1), w = t.W * s, hh = t.H * s;
  const fill = { RM: '#b9a88a', WY: '#a9b6c4', CP: '#c4a9a9', SL: '#b6c4a9', ST: '#b6c4a9', CF: '#cfcfcf', WL: '#8a8a8a', RX: '#d8cfae' }[t.kind] || '#bbb';
  const box = h('span', { class: 'ct-pic', style: { width: size + 'px', height: size + 'px', transform: 'rotate(' + ny(CT.yaw) + 'deg)' } });
  const key = 'tile_' + t.name, img = h('img', { src: '/api/icon/' + key + '.png', width: w, height: hh, style: { width: w + 'px', height: hh + 'px' } });
  const svg = h('span', { class: 'ct-doors' }); svg.innerHTML = '<svg width="' + w + '" height="' + hh + '" viewBox="0 0 ' + w + ' ' + hh + '"><rect x="0.5" y="0.5" width="' + (w - 1) + '" height="' + (hh - 1) + '" fill="none" stroke="#0006"/>' + doorsSvg(t, s) + '</svg>';
  img.onerror = () => { img.onerror = null; img.style.background = fill; img.src = BLANK; queuePic(t, key, img); };
  box.append(h('span', { class: 'ct-frame', style: { width: w + 'px', height: hh + 'px' } }, img, svg));
  return box;
}
function piecePic(d, size = 64, off = false) {
  const key = 'piece_' + d.name.replace(/[^A-Za-z0-9_]/g, '_');
  const img = h('img', { src: '/api/icon/' + key + '.png', width: size, height: size, class: 'ct-piecepic' + (off ? ' off' : ''), style: { width: size + 'px', height: size + 'px' } });
  img.onerror = () => { img.onerror = null; img.style.background = '#3a3f46'; img.src = BLANK; queuePic(d, key, img); };
  return img;
}
const picQ = [], picWait = new Map(), BLANK = 'data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw=='; let picBusy = false, picR = null, picC = null;
// load bar for the pictures (user 2026-12-10 "Make a load bar when first time loading decorations"): the first time, every decoration picture
// is drawn from its model, one after the other (half a second each, more while the models export) - the bar counts them; later opens read the saved pictures
let picTotal = 0;
function picProgress(working) {
  const b = DP.picBar; if (!b || !document.body.contains(b)) return;
  const left = picQ.length + (working ? 1 : 0);
  if (!picTotal || !left) { b.style.display = 'none'; return; }
  const done = picTotal - left;
  b.style.display = '';
  b.firstChild.textContent = 'Drawing the decoration pictures (only the first time): ' + done + ' of ' + picTotal;
  b.lastChild.firstChild.style.width = Math.round(100 * done / picTotal) + '%';
}
function queuePic(t, key, img) { if (!picWait.has(key)) { picWait.set(key, []); picQ.push([t, key]); picTotal++; picProgress(picBusy); } picWait.get(key).push(img); runPics(); }
async function runPics() {
  if (picBusy) return; picBusy = true;
  picR ||= new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  const scene = new THREE.Scene(); scene.add(new THREE.HemisphereLight(0xffffff, 0x556070, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 1.2); sun.position.set(-1, 1.5, 4); scene.add(sun);
  while (picQ.length) {
    const [t, key] = picQ.shift();
    picProgress(true);
    try {
      const piece = !t.W;                       // a decoration / piece: seen at an angle, framed on its size
      picR.setSize(piece ? 128 : t.W * 48, piece ? 128 : t.H * 48); picR.setClearColor(0x000000, 0);
      const holder = new THREE.Group();
      if (piece && t.mode === 'prop') { try { await C.ents._loadMeshInto({ id: '__ctpic', kind: 'prop', meshPkg: t.pkg }, holder); } catch (e) { /* none */ } }
      const seenP = (t.parts || []).some((p) => p.kind === 'visual');
      for (const p of (t.mode === 'prop' ? [] : t.parts || [])) {
        if (seenP ? (p.kind !== 'visual' || /_Soft(_Pt\d+)?$/.test(p.mesh)) : !/_G$/.test(p.mesh)) continue;
        try { const geo = await C.ents.modelGeo(p.mesh); const m = new THREE.Mesh(geo, C.ents.texturedMats(p.mesh, geo) || new THREE.MeshStandardMaterial({ color: '#b9a88a' }));
          m.matrixAutoUpdate = false; m.matrix.copy(F().multiply(new THREE.Matrix4().set(...p.m)).multiply(F())); holder.add(m); } catch (e) { /* not convertible */ }
      }
      await new Promise((r) => setTimeout(r, 500));            // the textures arrive a moment later
      scene.add(holder); holder.updateMatrixWorld(true);
      // straight from above, exactly the footprint: x 0..W*275 across, UE y 0..-H*275 = view y 0..H*275 down the picture
      let cam;
      if (piece) {
        const sp = new THREE.Box3().setFromObject(holder).getBoundingSphere(new THREE.Sphere()), c = sp.center, rr = Math.max(sp.radius, 1), d = rr / Math.sin(THREE.MathUtils.degToRad(15)) * 1.02;
        cam = new THREE.PerspectiveCamera(30, 1, d / 50, d * 4); cam.up.set(0, 0, 1); cam.position.set(c.x + d * 0.62, c.y - d * 0.62, c.z + d * 0.55); cam.lookAt(c); cam.updateProjectionMatrix();
      } else { cam = new THREE.OrthographicCamera(0, t.W * CELL, t.H * CELL, 0, 1, 20000); cam.position.set(0, 0, 8000); cam.up.set(0, 1, 0); cam.lookAt(0, 0, -1); cam.updateProjectionMatrix(); }
      picR.render(scene, cam); scene.remove(holder);
      // an empty picture (its models did not load) is not kept: the coloured box with the doors stays, the next opening tries again
      picC ||= document.createElement('canvas'); picC.width = 32; picC.height = 32; const g2 = picC.getContext('2d', { willReadFrequently: true }); g2.clearRect(0, 0, 32, 32); g2.drawImage(picR.domElement, 0, 0, 32, 32);
      const px = g2.getImageData(0, 0, 32, 32).data; let solid = 0; for (let i = 3; i < px.length; i += 4) if (px[i] > 40) solid++;
      if (!holder.children.length || solid < (piece ? 0.02 : 0.15) * 1024) { picWait.delete(key); continue; }
      const blob = await new Promise((r) => picR.domElement.toBlob(r, 'image/png'));
      await fetch('/api/icon/' + encodeURIComponent(key), { method: 'PUT', body: blob });
      for (const im of picWait.get(key) || []) { im.style.background = ''; im.src = '/api/icon/' + encodeURIComponent(key) + '.png?v=' + Date.now(); }
    } catch (e) { /* the coloured box stays */ }
    picWait.delete(key);
  }
  picBusy = false;
  picTotal = 0; picProgress(false);
}
function turn(by) {
  CT.yaw = ny(CT.yaw + by); CT.forceYaw = true;
  document.querySelectorAll('.ct-panel .ct-pic').forEach((el) => { el.style.transform = 'rotate(' + CT.yaw + 'deg)'; });
  const lab = document.getElementById('ct-turn'); if (lab) lab.textContent = CT.yaw + '°';
  if (CT.cand && CT.mode === 'tile' && CT.sel) { CT.cand = bestFit(CT.sel, ...centerOf(CT.cand)); showCand(CT.cand); }
  if (C.toolHint) C.toolHint();
}
const FOLD = {};
export async function renderPanel() {
  const root = panelRoot; if (!root) return;
  const themes = await loadThemes(); const kit = await kitOf(CT.theme).catch(() => null);
  CT.levelThemes ||= await fetch('/api/cavetiles/levelthemes').then((r) => r.json()).catch(() => []);
  if (root !== panelRoot) return;
  const lt = ST().levelTheme || '';
  const levelSel = h('select', { title: 'the cave\'s light, sky and fog: the scenes of the game\'s own caves', onchange: (e) => {
    const v = e.target.value; if (v) ST().levelTheme = v; else delete ST().levelTheme; markDirty('json');
    const th = CT.levelThemes.find((x) => x.id === v);
    if (th && th.tiles && th.tiles !== CT.theme) { CT.theme = th.tiles; ST().tileTheme = th.tiles; CT.sel = null; clearGhost(); }
    log(th ? 'level theme: ' + th.label + ' (like ' + th.caves.slice(0, 2).join(', ') + ') - built into the level' : 'level theme: the cave\'s own', 'ok'); renderPanel(); } },
    h('option', { value: '', selected: !lt }, 'the replaced cave\'s own'), ...CT.levelThemes.map((x) => h('option', { value: x.id, selected: x.id === lt, title: 'used in ' + x.caves.join(', ') }, x.label)));
  const curTheme = CT.levelThemes.find((x) => x.id === lt);
  const selCard = CT.mode === 'tile' && CT.sel ? h('div', { class: 'ct-selcard' }, pic(CT.sel, 96), h('div', { class: 'ct-selinfo' }, h('b', {}, CT.sel.label),
      h('div', { class: 'muted small' }, CT.sel.W + ' x ' + CT.sel.H + ' cells · ' + CT.sel.conns.length + ' door' + (CT.sel.conns.length === 1 ? '' : 's')),
      h('div', { class: 'row' }, h('button', { title: 'turn it a quarter to the left (Shift+R)', onclick: () => turn(-90) }, 'Turn left'), h('b', { id: 'ct-turn', style: { minWidth: '36px', textAlign: 'center' } }, ny(CT.yaw) + '°'), h('button', { title: 'turn it a quarter to the right (R)', onclick: () => turn(90) }, 'Turn right')),
      h('div', { class: 'muted small' }, CT.auto ? 'It still turns by itself to meet a door; Turn fixes the turn until you place it.' : 'Placed exactly as turned.'))) : null;
  const modeBtn = (m, label, tip) => h('button', { class: 'tbtn' + (CT.mode === m ? ' active' : ''), title: tip, onclick: () => { CT.mode = m; if (m === 'tile' || m === 'corridor' || m === 'decor') { CT.decorSel = m === 'decor' ? null : CT.decorSel; } use(); renderPanel(); } }, label);
  const body = [
    isBuilder() ? h('div', { class: 'hint' }, 'Cave builder: the plane has no edge - build in any direction. The overview (top right) shows your tiles, the base and the exits.') : null,
    h('div', { class: 'row' }, h('label', {}, 'Level theme'), levelSel),
    curTheme ? h('div', { class: 'muted small', style: { marginTop: '-4px' } }, 'Light, sky and fog of ' + curTheme.caves.slice(0, 3).join(', ') + (curTheme.count > 3 ? ' …' : '')) : null,
    // (user 2026-12-06 "for Tiles, have an all and a favorite selection"): every theme's tiles at once, or only your starred ones
    h('div', { class: 'row' }, h('label', {}, 'Tiles'), h('select', { onchange: (e) => { const v = e.target.value; if (v === '*fav' || v === '*all') CT.tileView = v.slice(1); else { CT.tileView = 'theme'; CT.theme = v; ST().tileTheme = CT.theme; markDirty('json'); CT.sel = null; CT.decorSel = null; clearGhost(); } renderPanel(); } },
      h('option', { value: '*fav', selected: CT.tileView === 'fav' }, '★ Favourites'), h('option', { value: '*all', selected: CT.tileView === 'all' }, 'All themes'),
      ...themes.map((t) => h('option', { value: t.id, selected: (CT.tileView || 'theme') === 'theme' && t.id === CT.theme }, t.name + ' (' + t.tiles + ')')))),
    h('div', { class: 'row ct-modes' }, modeBtn('tile', 'Place tiles', 'Click to place the picked tile; it turns and slides itself so its doors meet'), modeBtn('corridor', 'Corridor brush', 'Drag over the grid: corridors with the right corners, T-pieces and dead ends'), modeBtn('decor', 'Decorate', 'Brush moss, dirt, stones, plants and pebbles onto the tiles'), revealHidden() ? modeBtn('gen', 'Random cave', 'One giant floor from a seed with every room at least once (like Colossal Caverns)') : null),      // hidden (user 2026-12-06), back with Help > Debug: show hidden options
    h('div', { class: 'row' }, h('label', {}, 'Floor height'), h('button', { onclick: () => setLevel(CT.level - 25) }, '-25'), h('b', { style: { minWidth: '56px', textAlign: 'center' } }, CT.level + ' cm'), h('button', { onclick: () => setLevel(CT.level + 25) }, '+25')),
    selCard,
    checkbox('turn and slide by itself so the doors meet', CT.auto, (v) => { CT.auto = v; }),
    checkbox('show the doors (green = joined, red = open)', CT.showDoors, (v) => { CT.showDoors = v; drawDoors(); }),
    checkbox('cut the project ground away under the tiles', (S.project.settings || {}).tileCutGround !== false, (v) => { (S.project.settings ||= {}).tileCutGround = v; markDirty('json'); syncHoles(); }),
    checkbox('tiles only: no project ground at all (like the game\'s caves)', !!(S.project.settings || {}).tileOnly, (v) => setTileOnly(v)),
  ];
  if (!kit) body.push(h('div', { class: 'muted' }, 'loading the tiles…'));
  else if (CT.mode === 'gen') body.push(...await genPanel(themes));
  else if (CT.mode === 'decor') {
    const groups = [...new Set(kit.decor.map((d) => d.group))].filter((g) => !NOT_RANDOM.includes(g));
    body.push(section('Decorate'), h('div', { class: 'hint' }, 'Drag over the tiles. Each piece is turned and sized like in the game\'s own caves (moss smaller here and there, plants and pebbles turned any way).'),
      h('div', { class: 'ct-chips' }, ...groups.map((g) => h('label', { class: 'chip' + (CT.brush.groups.includes(g) ? ' on' : '') }, h('input', { type: 'checkbox', checked: CT.brush.groups.includes(g), onchange: (e) => { CT.brush.groups = e.target.checked ? [...new Set([...CT.brush.groups, g])] : CT.brush.groups.filter((x) => x !== g); renderPanel(); } }), ' ' + g + ' (' + kit.decor.filter((d) => d.group === g).length + ')'))),
      h('div', { class: 'row' }, h('label', {}, 'Brush'), h('input', { type: 'range', min: 50, max: 500, step: 10, value: CT.brush.r, oninput: (e) => { CT.brush.r = +e.target.value; } }), h('span', { class: 'muted small' }, 'size')),
      h('div', { class: 'row' }, h('label', {}, 'Amount'), h('input', { type: 'range', min: 1, max: 12, step: 1, value: CT.brush.n, oninput: (e) => { CT.brush.n = +e.target.value; } }), h('span', { class: 'muted small' }, 'per dab')));
    body.push(...await randomChoice(kit));
  } else {
    if (CT.mode === 'piece' && CT.decorSel) body.push(h('div', { class: 'hint' }, 'Placing ' + CT.decorSel.label + ' (click, R = turn 90°' + (CT.decorSel.snap ? ', on the grid' : '') + '). Pick a tile to go back to tiles.'));
    if (CT.mode === 'corridor') body.push(h('div', { class: 'hint' }, 'Brush over the area you want built, starting where the cave should start (on a room, a door, a corridor or anywhere). It grows outward from the start like spokes: big rooms where they fit wholly in the brushed area, corridors between them, now and then a side branch. Cells it does not need stay empty. Brushing over tiles replaces them.'),
      ...brushSliders(themes));
    if (CT.mode === 'corridor') { body.push(...await brushPieces(themes), ...await randomChoice(kit)); }
    else {
    const byG = {}; for (const t of kit.tiles) (byG[t.group] ||= []).push(t);
    if (!kit.tiles.length) body.push(h('div', { class: 'hint' }, 'This theme has no tiles: its caves are whole floors and pieces. Start with a whole floor below, then add pieces.'));
    // a tile picture with its star (user 2026-12-06: "let me click on a tile for favourite ... they also go under the favourite thing in their
    // specific theme in a section above rooms. So the favourites appear two times in their theme")
    const tileEl = (t, th) => h('div', { class: 'ct-tile' + (CT.sel === t && CT.mode === 'tile' ? ' sel' : ''), style: { position: 'relative' }, title: t.name + (th ? ' · ' + th.name.split(' (')[0] : ''),
      onclick: () => { if (th && th.id !== CT.theme) CT.theme = th.id; CT.sel = t; CT.mode = 'tile'; CT.forceYaw = false; ensureSpots([t.pkg]); use(); renderPanel(); } },
      pic(t), h('span', { class: 'small' }, t.label), th && CT.tileView !== 'theme' ? h('span', { class: 'dc-theme' }, th.name.split(' (')[0]) : null, FAV.starButton(h, tileFavId(t), t.label, { small: true }));
    const view = CT.tileView || 'theme';
    if (view !== 'theme') {
      const kits = await Promise.all(themes.map((th) => kitOf(th.id).then((k) => [th, k]).catch(() => [th, null])));
      if (root !== panelRoot) return;
      const F = FAV.allIds(); let n = 0;
      for (const [th, k] of kits) {
        const L = ((k && k.tiles) || []).filter((t) => view === 'all' || F.has(tileFavId(t))); n += L.length;
        if (L.length) body.push(groupBlock((view === 'fav' ? '★ ' : '') + th.name.split(' (')[0], L, (t) => tileEl(t, th)));
      }
      if (!n) body.push(h('div', { class: 'hint' }, view === 'fav' ? 'No favourite tiles yet: press the star on a tile (in its theme or under All themes).' : 'no tiles'));
    } else {
    const favs = kit.tiles.filter((t) => FAV.isFav(tileFavId(t)));
    if (favs.length) body.push(groupBlock('★ Favourites', favs, (t) => tileEl(t)));
    for (const [g, list] of Object.entries(byG)) body.push(groupBlock(g, list, (t) => tileEl(t)));
    }
    // every other piece, one at a time (whole floors, blocks, floor tiles, walls, edges, toys, backgrounds ...)
    const order = ['Whole floors', 'Building blocks', 'Floors', 'Big pieces', 'Edges', 'Toys and things', 'Backgrounds', 'Team colours (battles)', 'Other'];
    const singles = kit.decor.filter((d) => d.group === 'Whole floors');
    const byP = {}; for (const d of singles) (byP[d.group] ||= []).push(d);
    body.push(section('Pieces'), h('div', { class: 'hint' }, 'Big pieces, plants, mushrooms, moss, dirt, stones, toys, blocks and the rest of every theme: the Decorations tab (next to this one).'),
      h('div', { class: 'row' }, button('Open Decorations', () => C.showLeft && C.showLeft('Decorations'))));
    for (const g of Object.keys(byP).sort((a, b) => (order.indexOf(a) + 99) % 99 - (order.indexOf(b) + 99) % 99)) {
      body.push(groupBlock(g, byP[g], (d) => h('div', { class: 'ct-tile' + (CT.decorSel === d && CT.mode === 'piece' ? ' sel' : ''), title: d.name + (d.size ? ' · ' + d.size.join(' x ') + ' m' : ''), onclick: () => { CT.decorSel = d; CT.mode = 'piece'; CT.forceYaw = false; use(); renderPanel(); } },
        piecePic(d), h('span', { class: 'small' }, d.label))));
    }
    body.push(...await randomChoice(kit));
    }
  }
  // Start and end + Check: only in a Cave builder level (user 2026-12-06 "hide these"; Help > Debug: show hidden options brings them back)
  if (isBuilder() || revealHidden()) body.push(section('Start and end'), h('div', { id: 'ct-startend' }, ...startEndRows()));
  if (isBuilder() || revealHidden()) body.push(section('Check'), h('div', { id: 'ct-check' }, ...checkRows()),
    h('div', { class: 'row' }, button('Connect corridors', () => connectCorridors(), 'primary'), button('Close open doors', () => closeOpenDoors()), button('Show the doors', () => { CT.showDoors = true; drawDoors(); renderPanel(); })),
    h('div', { class: 'row' }, h('button', { title: 'moss, dirt and sand placed before 2026-11-17 lie exactly on the floor and flicker in the game: up 1 - 1.5 cm, once', onclick: () => liftFlatDecor() }, 'Lift flat decorations')),
    h('div', { class: 'hint' }, 'Connect corridors: every corridor that touches another (or a room\'s door) gets the piece that joins them. Open doors get the theme\'s dead end, the piece the game itself puts there most often. Everything here is still untested in the game.'));
  root.replaceChildren(...body.filter(Boolean));
}
// the Random cave mode: seed, themes, sliders, Build
async function genPanel(themes) {
  // (2026-11-24) the panel keeps the seed, Build cave and a summary; every option lives in the options window (Options…), one tab per subject
  const G = genSet(), tt = themes.filter((t) => t.tiles > 0), on = new Set(ST().caveGenThemes || tt.map((t) => t.id));
  const { use, odd } = await genRooms([...on]);
  const seedIn = h('input', { type: 'text', value: ST().caveSeed || '', placeholder: 'any word or number', style: { width: '110px' }, onchange: (e) => { ST().caveSeed = e.target.value.trim(); markDirty('json'); renderPanel(); } });
  const need = use.reduce((a, x) => a + x.t.W * x.t.H, 0), L = CT.genLast, share = G.roomShare ?? 1;
  const tab = (t, label) => h('button', { class: 'ct-mini', onclick: () => optionsWindow(t) }, label || t);
  const sum = [
    [...on].join(', ') + (share < 1 ? ' · ' + Math.round(share * 100) + ' % of the rooms' : ' · every room') + (ST().colossalLayout ? ' · layout set "' + ST().colossalLayout + '"' : ''),
    'start: ' + ({ random: 'one type + Onions', onion: 'one type + Onions', candypop: '100 of one type + Candypops', multi: 'all / Onions / Candypops (picked in game)' }[G.start] || G.pikPer + ' of every type') + (G.types && G.types.length ? ' (' + G.types.join(', ') + ')' : '') + (G.startRooms > 1 ? ' · ' + G.startRooms + ' landing places' : ''),
    'creatures: ' + G.foes + ' a room, health × ' + G.health + ', bosses ' + (G.bosses === false ? 'off' : (G.bossRooms === 'any' ? 'in any room' : G.bossRooms === 'anywhere' ? 'anywhere' : 'in big rooms') + (G.bossCopies > 1 ? ' × ' + G.bossCopies : '')) + (G.roamers !== false ? ' · path walkers free' : '') + (G.finalBoss ? ' · final boss free' : ''),
    'treasures: ' + (G.treasures === 'all' ? 'all' : G.treasures) + ', ' + Math.round((G.buried ?? 0.25) * 100) + ' % buried' + (G.bossTreasure !== false ? ', one in each boss' : '') + ' · decorations ' + ({ 1: 'normal', 0.5: 'half', 0.25: 'a quarter', 0: 'none' }[G.decor ?? 1] || G.decor)];
  return [section('Random cave'),
    h('div', { class: 'hint' }, 'Colossal Caverns: one giant floor with every room, every creature and every treasure, from a seed. The same seed with the same options always gives the same cave. Building replaces every cave tile in the level (one undo brings them back).'),
    h('div', { class: 'row' }, h('label', {}, 'Seed'), seedIn, h('button', { title: 'a new random seed', onclick: () => { ST().caveSeed = newSeed(); markDirty('json'); renderPanel(); } }, 'New seed')),
    h('div', { class: 'row' }, h('button', { class: 'primary', title: 'build the cave of this seed', onclick: () => { if (ST().caveSeedAuto) { ST().caveSeed = newSeed(); seedIn.value = ST().caveSeed; } randomCave(seedIn.value); } }, 'Build cave'),
      h('button', { title: 'every option of the random cave, in a window', onclick: () => optionsWindow() }, 'Options…')),
    h('div', { class: 'small' }, use.length + ' rooms to place (' + need + ' cells)' + (odd.length ? ', ' + odd.length + ' left out: their doors are off the grid' : '')),
    ...sum.map((t) => h('div', { class: 'muted small' }, t)),
    h('div', { class: 'row', style: { flexWrap: 'wrap', gap: '4px' } }, ...[...OPT_TABS, ...(devOn() ? ['Dev'] : [])].map((t) => tab(t))),
    L ? h('div', { class: 'small' }, 'Last: seed ' + L.seed + ' · ' + L.rooms + ' of ' + L.of + ' rooms · ' + L.tries + ' tr' + (L.tries === 1 ? 'y' : 'ies') + ' · ' + L.secs + ' s' + (L.open ? ' · ' + L.open + ' doors open' : '')
      + (L.got ? ' · ' + GEN_N.map(([k, label]) => label.toLowerCase() + ' ' + (L.got[k] || 0) + (L.targets && (L.got[k] || 0) < L.targets[k] ? ' of ' + L.targets[k] : '')).join(', ') : '')
      + (L.locks ? ' · ' + (L.solvable ? 'can be finished' : 'NOT finishable') : '')
      + (L.start ? ' · start: ' + (L.start === 'all' ? 'every type' : L.start + ' only') : '')
      + (L.life ? ' · ' + L.life.foes + ' creatures (' + L.life.kinds + ' kinds, ' + L.life.bosses + ' bosses), ' + (L.life.treasures + (L.life.bossTreasures || 0)) + ' treasures' : '')) : null];
}
// Random decorations: what new tiles get (and what the Decorate brush may use) - per group how many per tile cell (the game's own number to
// start with), and each piece can be switched off (click its picture)
// Corridor brush mode (user 2026-11-17: "make brush mode a seperate mode with all the items there and that I deselect specific rooms/corridors
// ... so they dont show up in the brush"): every theme with tiles; ticked themes are the ones the brush mixes (Switch theme slider), and in each
// every room, corridor, dead end and slope the brush can use - click a picture to leave it out (settings.brushOff), all / none per theme or group
const brushUsable = (t) => !t.odd && ((t.kind === 'RM' && t.W * t.H >= 4) || ((t.kind === 'WY' || t.kind === 'CP') && t.W === 1 && t.H === 1 && !(t.reach && t.reach.length) && t.conns.every((c) => Math.abs(c[2]) < 1))
  || (t.kind === 'SL' && t.W === 1 && t.H === 1 && t.conns.length === 2));
async function brushPieces(themes) {
  const off = new Set(ST().brushOff || []), mix = new Set(mixOf(CT.theme));
  const setOff = (pkgs, v) => { const L = new Set(ST().brushOff || []); for (const q of pkgs) { if (v) L.add(q); else L.delete(q); } ST().brushOff = [...L]; markDirty('json'); renderPanel(); };
  const setTheme = (id, v) => { const L = new Set(ST().mixThemes || []); if (v) L.add(id); else L.delete(id); ST().mixThemes = [...L]; markDirty('json'); renderPanel(); };
  const allNone = (L) => [h('button', { class: 'ct-mini', title: 'use all of them', onclick: (e) => { e.stopPropagation(); setOff(L.map((t) => t.pkg), false); } }, 'all'),
    h('button', { class: 'ct-mini', title: 'leave all of them out', onclick: (e) => { e.stopPropagation(); setOff(L.map((t) => t.pkg), true); } }, 'none')];
  const out = [section('Pieces the brush may use'), h('div', { class: 'hint' }, 'Tick the themes the brush may build with (it switches between them by the Switch theme slider). Click a picture to leave that room, corridor, dead end or slope out; click it again to use it. A corridor shape with every piece left out is still used where nothing else would join.')];
  for (const th of themes.filter((t) => t.tiles > 0)) {
    const kit = await kitOf(th.id).catch(() => null); if (!kit) continue;
    const L = kit.tiles.filter(brushUsable), on = mix.has(th.id), n = L.filter((t) => !off.has(t.pkg)).length, name = th.name.split(' (')[0];
    out.push(h('div', { class: 'row ct-themehead' }, h('label', { class: 'chip' + (on ? ' on' : ''), title: th.id === CT.theme ? 'the main theme (Tiles, above)' : on ? 'click: the brush no longer uses ' + name : 'click: the brush may use ' + name },
      h('input', { type: 'checkbox', checked: on, disabled: th.id === CT.theme, onchange: (e) => setTheme(th.id, e.target.checked) }), ' ' + name), h('span', { class: 'muted small' }, on ? n + ' of ' + L.length + ' pieces on' : 'not used'), ...(on ? allNone(L) : [])));
    if (!on) continue;
    for (const [g, kinds] of [['big rooms', ['RM']], ['corridors', ['WY']], ['dead ends', ['CP']], ['slopes', ['SL']]]) {
      const G2 = L.filter((t) => kinds.includes(t.kind)); if (!G2.length) continue;
      out.push(groupBlock(name + ' ' + g, G2, (t) => h('div', { class: 'ct-tile' + (off.has(t.pkg) ? ' off' : ''), title: (off.has(t.pkg) ? 'click: use it again' : 'click: leave it out') + ' · ' + t.name, onclick: () => setOff([t.pkg], !off.has(t.pkg)) },
        pic(t, 48), h('span', { class: 'small' }, t.label)), allNone(G2)));
    }
  }
  return out;
}
function brushSliders(themes) {
  const B = brushSet(), tt = new Set(themes.filter((t) => t.tiles > 0).map((t) => t.id)), mixN = mixOf(CT.theme).filter((t) => tt.has(t)).length;
  const row = (label, key, v, max, tip, fmt) => { const val = h('b', { class: 'small', style: { minWidth: '40px', textAlign: 'right' } }, fmt(v));
    return h('div', { class: 'row ct-raterow', title: tip }, h('label', {}, label), h('input', { type: 'range', min: 0, max, step: 0.01, value: v, oninput: (e) => { val.textContent = fmt(+e.target.value); }, onchange: (e) => { ST()[key] = +e.target.value; markDirty('json'); } }), val); };
  const pct = (v) => Math.round(v * 100) + ' %';
  return [section('Corridor brush'),
    row('Big rooms', 'brushRooms', B.rooms, 1, 'how often an open end (a door or a corridor end) gets a big room when one fits wholly in the brushed area: 100 % = wherever one fits; its other doors start new spokes', pct),
    checkbox('biggest room that fits: when the brush makes a big room it takes the largest one that fits in the brushed area (off: a mix of sizes, so more rooms)', !!ST().brushBiggest, (v) => { ST().brushBiggest = v; markDirty('json'); }),
    checkbox('big rooms only when every door of the room leads somewhere (off: a door may face a wall or a floor of another height)', ST().brushRoomStrict !== false, (v) => { ST().brushRoomStrict = v; markDirty('json'); }),
    row('Hills', 'brushHills', B.hills, 0.5, 'how often the brush puts a slope up or down (per straight cell): 0 = flat, higher = a hilly level', pct),
    mixN > 1 ? row('Switch theme', 'brushSwitch', B.swap, 1, 'the chance that a new branch (a corridor leaving a room, or a side branch) switches to another of the mixed themes: 0 % = never switch, 100 % = every branch switches. A corridor running on, and the room or slope at its end, keep their theme', pct)
      : h('div', { class: 'muted small' }, 'Tick more themes below to mix them; a slider then sets how often the brush switches.')];
}
async function randomChoice(kit) {
  const th = CT.theme, game = (await density())[th] || {}, rates = decorRates(th, game);
  const any = !!ST().decorAny, ths = any ? (await loadThemes()).map((t) => t.id) : mixOf(th);
  const kits = (await Promise.all(ths.map((x) => kitOf(x).catch(() => null)))).filter(Boolean);
  kit = { decor: kits.flatMap((k) => k.decor) };
  const setAll = (list, v) => { const L = new Set(ST().decorOff || []); for (const d of list) { if (v) L.delete(d.pkg); else L.add(d.pkg); } ST().decorOff = [...L]; markDirty('json'); renderPanel(); };
  const groups = [...new Set(kit.decor.map((d) => d.group))].filter((g) => !NOT_RANDOM.includes(g));
  const setRate = (g, v) => { const R = (ST().decorRates ||= {}); (R[th] ||= {})[g] = v; markDirty('json'); };
  const toggle = (d) => { const L = (ST().decorOff ||= []); const i = L.indexOf(d.pkg); if (i >= 0) L.splice(i, 1); else L.push(d.pkg); markDirty('json'); renderPanel(); };
  const out = [section('Random decorations'), h('div', { class: 'hint' }, 'What every new tile gets by itself (and what the Decorate brush may use). Move a slider to choose how many per tile cell (0 - 25); 0 = none. Click a picture to leave that piece out. Every piece is fitted on the tile\'s floor: never through a wall, over a ledge or off the edge (too big = smaller or left out). Big pieces only go in rooms, on the spots the game itself uses in that room; toys and blocks only in rooms, clear of the ways between the doors. Edge pieces are never placed at random.'),
    checkbox('little decorations on every new tile', ST().autoDecor !== false, (v) => { ST().autoDecor = v; markDirty('json'); }),
    h('div', { class: 'row ct-modes', title: 'which decorations a tile may get' }, h('button', { class: 'tbtn' + (any ? '' : ' active'), onclick: () => { ST().decorAny = false; markDirty('json'); renderPanel(); } }, 'Same theme as the tile'),
      h('button', { class: 'tbtn' + (any ? ' active' : ''), onclick: () => { ST().decorAny = true; markDirty('json'); renderPanel(); } }, 'Every theme')),
    h('div', { class: 'muted small' }, any ? 'Every tile may get any decoration of any theme (the ones not left out below).' : 'A Soil tile gets Soil decorations, a Metal tile Metal ones, and so on.')];
  for (const g of groups) {
    const list = kit.decor.filter((d) => d.group === g), r = rates[g] || 0, n = list.filter(pieceOn).length;
    const val = h('b', { class: 'small', style: { minWidth: '34px', textAlign: 'right' } }, r.toFixed(2));
    const head = h('div', { class: 'row ct-raterow' }, h('label', { title: game[g] ? 'the game\'s ' + th + ' caves: ' + game[g] + ' per cell' : 'the game\'s ' + th + ' caves have none at random' }, g + ' (' + n + '/' + list.length + ')'),
      h('input', { type: 'range', min: 0, max: 25, step: 0.05, value: r, oninput: (e) => { val.textContent = (+e.target.value).toFixed(2); }, onchange: (e) => setRate(g, +e.target.value) }), val,
      h('button', { class: 'ct-mini', title: 'use every piece of ' + g, onclick: () => setAll(list, true) }, 'all'), h('button', { class: 'ct-mini', title: 'leave every piece of ' + g + ' out', onclick: () => setAll(list, false) }, 'none'),
      game[g] && Math.abs(r - game[g]) > 1e-6 ? h('span', { class: 'freset', title: 'back to the game\'s number (' + game[g] + ')', onclick: () => { delete ((ST().decorRates || {})[th] || {})[g]; markDirty('json'); renderPanel(); } }, 'game') : null);
    out.push(h('div', { class: 'ct-rgroup' + (r > 0 ? '' : ' none') }, head, groupBlock('pieces of ' + g, list, (d) => h('div', { class: 'ct-tile' + (pieceOn(d) ? '' : ' off'), title: (pieceOn(d) ? 'click: leave it out' : 'click: use it again') + ' · ' + d.name, onclick: () => toggle(d) },
      piecePic(d, 48, !pieceOn(d)), h('span', { class: 'small' }, d.label)))));
  }
  return out;
}
const tileFavId = (t) => 'tile:' + t.pkg;
on('favs-changed', (id) => { if (panelRoot && document.body.contains(panelRoot) && (!id || String(id).startsWith('tile:'))) renderPanel(); });
function groupBlock(title, list, row, tools = [], onFold = null) {
  const open = FOLD[title] ?? (title.startsWith('pieces of ') ? false : list.length <= 12);
  const box = h('div', { class: 'ct-group' + (open ? '' : ' folded') });
  box.append(h('div', { class: 'subsec', style: { cursor: 'pointer' }, onclick: () => { FOLD[title] = !open; (onFold || renderPanel)(); } }, (open ? '▾ ' : '▸ ') + title + ' (' + list.length + ')', ...tools));
  if (open) box.append(h('div', { class: 'ct-items' }, ...list.map(row)));
  return box;
}
function use() {
  if (S.tool !== 'tiles' && C.setTool) C.setTool('tiles');
  buildGhost(CT.mode === 'tile' ? CT.sel : CT.mode === 'piece' ? CT.decorSel : null);
  if (CT.mode !== 'tile' && CT.mode !== 'piece') clearGhost();
  if (C.toolHint) C.toolHint();
}

// ---------------------------------------------------------------- the Decorations tab (user 2026-11-17: "Make a special decoration section in between
// cave tiles and outliner and make a menu where they all are so they are easy to place inside a level"): every decoration piece of every cave
// theme (big pieces, plants, mushrooms, moss, dirt, stones, pebbles, toys, blocks, floor tiles, edges, backgrounds, whole floors) with its picture;
// search, theme and group filters; click one, then click in the level (on the tiles, the terrain or your own meshes; any level)
const DP = { q: '', theme: '', group: 'most', root: null, list: null };
// user 2026-11-30 "Dont show the modular cave pieces, only when the level is a cave generation part": the cave's building parts (blocks, floor
// pieces, edges, whole floors, far backgrounds) only in a Cave builder / random cave level; plants, moss, stones ... everywhere
const MODULAR = ['Building blocks', 'Floors', 'Edges', 'Whole floors', 'Backgrounds'];
const DORDER = ['Big pieces', 'Plants', 'Mushrooms', 'Moss', 'Dirt', 'Stones', 'Pebbles', 'Toys and things', 'Building blocks', 'Floors', 'Edges', 'Backgrounds', 'Whole floors', 'Other'];
const DFOLD = {};
// a cave level (not an overworld area): the big cave chunks (building blocks, floors, edges, backgrounds) can be placed there too (user 2026-12-05)
const caveLevel = () => isBuilder() || !!(S.project && S.project.slot && S.project.slot.kind === 'cave');
async function allDecor(progress) {
  if (!CT.themes || !CT.themes.length) CT.themes = null;
  const themes = await loadThemes();
  let done = 0; const failed = [];
  const kits = await Promise.all(themes.map((t) => kitOf(t.id).then((k) => [t, k]).catch(() => { failed.push(t.name.split(' (')[0]); return [t, null]; })
    .finally(() => { done++; if (progress) progress(done, themes.length, t.name.split(' (')[0]); })));
  const out = [];
  const gen = caveLevel();
  for (const [t, k] of kits) for (const d of (k && k.decor) || []) if (d.group !== 'Team colours (battles)' && (gen || !MODULAR.includes(d.group))) out.push({ d, th: t.id, thName: t.name.split(' (')[0], chunk: MODULAR.includes(d.group) || d.group === 'Big pieces' });
  out.failed = failed; out.noThemes = !themes.length;
  return out;
}
// the id a decoration is starred by: its model (the same id the Decorations of a game map and the Objects tab's Favourites use)
const favIdOf = (d) => ((d.parts || []).find((p) => p.kind === 'visual' && p.mesh) || {}).mesh || d.pkg;
// the Decorations tab's first lists (user 2026-12-05 "Replace everything with Most things ... make a button with favorites"): the pieces Nintendo
// placed most in its caves, your starred ones, and in a cave the big chunks
const MOST_N = 120;
export function openCaveChunks() { DP.group = 'chunks'; DP.q = ''; if (C && C.showLeft) C.showLeft('Decorations'); }
export function buildDecorPanel() {
  DP.root = h('div', { class: 'ct-panel dc-panel' });
  if (!S.project) { DP.root.append(h('div', { class: 'muted' }, 'Open or create a project (File menu).')); return DP.root; }
  renderDecorPanel();
  return DP.root;
}
async function renderDecorPanel() {
  const root = DP.root; if (!root) return;
  const fill = h('div', { style: { height: '100%', width: '0%', background: 'var(--accent, #4aa3ff)', transition: 'width 0.2s' } });
  const what = h('div', { class: 'muted small' }, 'loading the decorations of every theme…');
  root.replaceChildren(h('div', { class: 'dc-loading' }, what, h('div', { style: { height: '8px', borderRadius: '4px', background: '#ffffff18', overflow: 'hidden', margin: '6px 0' } }, fill)));
  const all = await allDecor((n, of, name) => { if (root !== DP.root) return; fill.style.width = Math.round(100 * n / Math.max(1, of)) + '%'; what.textContent = 'loading the decorations: ' + n + ' of ' + of + ' themes (' + name + ')'; });
  const themes = await loadThemes();
  if (root !== DP.root) return;
  if (all.noThemes || (all.failed.length && !all.length)) {
    root.replaceChildren(h('div', { class: 'lvl-warn' }, all.noThemes ? 'The list of cave themes did not load.' : 'The decorations did not load (' + all.failed.join(', ') + ').'), button('Try again', () => { CT.themes = null; renderDecorPanel(); }, 'primary'));
    return;
  }
  if (!['most', 'fav', 'chunks', ''].includes(DP.group) && !all.some((x) => x.d.group === DP.group)) DP.group = 'most';
  if (DP.group === 'chunks' && !caveLevel()) DP.group = 'most';
  const groups = DORDER.filter((g) => !MODULAR.includes(g) && all.some((x) => x.d.group === g)).concat([...new Set(all.map((x) => x.d.group))].filter((g) => !DORDER.includes(g) && !MODULAR.includes(g)));
  const favN = () => { const F = FAV.allIds(); return all.filter((x) => F.has(favIdOf(x.d))).length; };
  const SPECIAL = [['most', () => 'Most used (' + Math.min(MOST_N, all.filter((x) => !x.chunk || !MODULAR.includes(x.d.group)).length) + ')'], ['fav', () => '★ Favourites (' + favN() + ')'], ...(caveLevel() ? [['chunks', () => 'Cave chunks (' + all.filter((x) => x.chunk).length + ')']] : [])];
  const search = h('input', { type: 'search', placeholder: 'search (pillar, clover, can, mushroom …)', value: DP.q, style: { width: '100%' }, oninput: (e) => { DP.q = e.target.value; renderDecorList(all); } });
  const thSel = h('select', { onchange: (e) => { DP.theme = e.target.value; renderDecorList(all); } }, h('option', { value: '' }, 'all themes'),
    ...themes.map((t) => h('option', { value: t.id, selected: t.id === DP.theme }, t.name.split(' (')[0])));
  const chip = (g, label) => h('span', { class: 'chip' + (DP.group === g ? ' on' : ''), 'data-g': g, onclick: (e) => { DP.group = g; chips.querySelectorAll('.chip').forEach((c) => c.classList.toggle('on', c === e.currentTarget)); renderDecorList(all); } }, label);
  const chips = h('div', { class: 'ct-chips' }, ...SPECIAL.map(([g, l]) => chip(g, l())), ...groups.map((g) => chip(g, g + ' (' + all.filter((x) => x.d.group === g).length + ')')));
  DP.favChip = () => { const c = chips.querySelector('.chip[data-g="fav"]'); if (c) c.textContent = SPECIAL[1][1](); };
  DP.list = h('div', { class: 'dc-list' });
  DP.picBar = h('div', { class: 'dc-picbar', style: { display: 'none', margin: '4px 0 6px' } }, h('div', { class: 'muted small' }, ''),
    h('div', { style: { height: '8px', borderRadius: '4px', background: '#ffffff18', overflow: 'hidden', marginTop: '4px' } },
      h('div', { style: { height: '100%', width: '0%', background: 'var(--accent, #4aa3ff)', transition: 'width 0.2s' } })));
  root.replaceChildren(DP.picBar,
    h('div', { class: 'hint' }, 'Every decoration piece of the game\'s caves. Click one, then click in your level: it lands on the ground under that spot - the tiles, the terrain, the map\'s floor or your own models (R = turn). Works in any level.'
      + (isBuilder() ? '' : ' The cave\'s building parts (blocks, floors, edges, backgrounds) show only in a Cave builder level.')),
    search, h('div', { class: 'row' }, h('label', {}, 'Theme'), thSel), chips,
    checkbox('random turn and size, like the game places them (plants, moss, mushrooms, stones, pebbles)', CT.pieceRandom !== false, (v) => { CT.pieceRandom = v; if (C.toolHint) C.toolHint(); }),
    isBuilder() || world().tiles.length ? checkbox('blocks, floor tiles, walls and big pieces snap to the cave grid (137.5 cm; they sit on the ground under them)', CT.snapPieces !== false, (v) => { CT.snapPieces = v; }) : null,
    DP.list);
  renderDecorList(all);
  picProgress(picBusy);
}
let DALL = null;
on('favs-changed', () => { if (DP.list && DALL && document.body.contains(DP.list)) { if (DP.group === 'fav') renderDecorList(DALL); if (DP.favChip) DP.favChip(); } });
function renderDecorList(all) {
  if (!DP.list) return;
  DALL = all;
  const q = DP.q.trim().toLowerCase(), F = FAV.allIds();
  const special = { most: (x) => !x.chunk || !MODULAR.includes(x.d.group), fav: (x) => F.has(favIdOf(x.d)), chunks: (x) => x.chunk }[DP.group];
  // a search looks through everything (also from Most used / Favourites); the chunks only in a cave level
  let L = all.filter((x) => (!DP.theme || x.th === DP.theme) && (q ? (!MODULAR.includes(x.d.group) || DP.group === 'chunks') && (x.d.label + ' ' + x.d.name + ' ' + x.d.group + ' ' + x.thName).toLowerCase().includes(q)
    : special ? special(x) : (!DP.group || x.d.group === DP.group)));
  const flat = !q && DP.group === 'most';
  if (flat) L = L.filter((x) => x.d.uses).sort((a, b) => b.d.uses - a.d.uses).slice(0, MOST_N);
  const byG = {}; for (const x of L) (byG[flat ? 'Most used in the game\'s caves' : x.d.group] ||= []).push(x);
  const out = [];
  if (!L.length) out.push(h('div', { class: 'muted' }, DP.group === 'fav' && !q ? 'No favourites yet: press the star on a decoration.' : 'nothing found'));
  for (const g of Object.keys(byG).sort((a, b) => (DORDER.indexOf(a) + 99) % 99 - (DORDER.indexOf(b) + 99) % 99)) {
    const list = byG[g], open = DFOLD[g] ?? (q || DP.group ? true : list.length <= 30);
    const box = h('div', { class: 'ct-group' + (open ? '' : ' folded') });
    box.append(h('div', { class: 'subsec', style: { cursor: 'pointer' }, onclick: () => { DFOLD[g] = !open; renderDecorList(all); } }, (open ? '▾ ' : '▸ ') + g + ' (' + list.length + ')'));
    if (open) box.append(h('div', { class: 'ct-items' }, ...list.slice(0, 400).map((x) => h('div', { class: 'ct-tile' + (CT.decorSel === x.d && CT.mode === 'piece' ? ' sel' : ''), style: { position: 'relative' }, title: x.d.name + ' · ' + x.thName + (x.d.size ? ' · ' + x.d.size.join(' x ') + ' m' : '') + (x.d.uses ? ' · placed ' + x.d.uses + '× in the game\'s caves' : ''),
      onclick: (e) => { CT.decorSel = x.d; CT.mode = 'piece'; CT.forceYaw = false; use(); ensureSpots(world().tiles.map((q) => q.modulePkg)); DP.list.querySelectorAll('.ct-tile.sel').forEach((el) => el.classList.remove('sel')); e.currentTarget.classList.add('sel'); log('placing ' + x.d.label + ' - click in the level', 'ok'); } },
      piecePic(x.d, 56), h('span', { class: 'small' }, x.d.label), DP.theme ? null : h('span', { class: 'dc-theme' }, x.thName),
      FAV.starButton(h, favIdOf(x.d), x.d.label, { small: true })))));
    out.push(box);
  }
  DP.list.replaceChildren(...out);
}
export function pickDecor(test) { return allDecor().then(async (all) => { const x = all.find((y) => test(y.d, y.th)); if (x) { CT.decorSel = x.d; CT.mode = 'piece'; use(); await ensureSpots(world().tiles.map((q) => q.modulePkg)); } return x ? x.d.label : null; }); }
