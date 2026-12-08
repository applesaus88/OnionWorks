// Terrain tool (S81, user 2026-10-23: 'more options to blend things and be more precise and smoother. Also add the props to the terrain editor').
// One panel, three modes that share one brush: Shape (sculpt), Ground (paint the ground layers), Props (paint the game's rocks, plants, shells ...).
import * as THREE from 'three';
import { S, on, emit, markDirty, pushUndo, entityById, setSelection } from './state.js';
import { h, log, button, select, checkbox, numfield, slider, section, add, pickMaterial, confirmBox } from './util.js';
import { STAMPS, CURVES, cliffSmoothStep } from './brushes.js';
import * as QS from './quickshapes.js';
import * as DM from './decorate_math.js';
import * as SM from './scenery_math.js';          // W4 scenery sets, Along a line
import { setPiecesBlock } from './setpieces.js';
import { showPickPoly } from './panels_right.js';
import { seamlessUV } from './terrainview.js';
import * as NPUI from './naturalpaint.js';        // Paint like Nintendo (2026-12-06)

let C;
export function initTerrainUI(ctx) { C = ctx; }
export const SIZE_MIN = 0.2, SIZE_MAX = 60;
export const brushWidth = () => S.brush.radius * 2 * S.terrain.cell / 100;            // metres

export const terra = () => (S.terra ||= { width: 1, mode: 'shape', cat: 'Rocks', q: '', picks: [], density: 3, spacing: 1.5, sizeMin: 80, sizeMax: 120, randTurn: true, erase: false, eraseOnlyPicked: false });

const SHAPE_OPS = [['raise', 'Raise', 'Pull the ground up'], ['lower', 'Lower', 'Push the ground down'], ['smooth', 'Smooth', 'Round off bumps and sharp edges'],
  ['flatten', 'Flatten', 'Flatten to the height where you start'], ['level', 'Set height', 'Make the ground exactly the height you type (Alt+click picks it from the ground)'],
  ['walkable', 'Make walkable', 'Ease every slope that is too steep for Pikmin'], ['noise', 'Bumpy', 'Add small bumps'], ['terrace', 'Steps', 'Cut the ground into steps of one height'],
  ['cliff', 'Cliff', 'Make slopes steeper and edges sharper'], ['edge', 'Make an edge', 'Make a slope Pikmin can not walk: a flat top, a flat foot and one sharp step between (drag along the slope)'], ['wall', 'Straight wall', 'Drag along a cliff: it becomes one straight steep wall along the way you drag, with a flat top and a flat foot'], ['cliffline', 'Straighten cliff line', 'Drag along an existing cliff: its rim and foot slide sideways onto the line you drag (no staircase, no stripes, no teeth); heights stay'], ['cliffsmooth', 'Smooth cliff line', 'Brush over a jagged cliff: its rim and foot slide sideways into a smooth curve; heights stay'], ['stamp', 'Stamp', 'Press a shape into the ground (one click)']];
const GROUND_OPS = [['layer', 'Paint'], ['erase-layer', 'Erase'], ['soften', 'Soften edges'], ['water', 'Water'], ['unwater', 'Dry'], ['fixtex', 'Fix stretched texture'], ['unfixtex', 'Unfix texture'], ['nonav', 'No Pikmin floor'], ['yesnav', 'Pikmin floor back'], ['paintedge', 'Level paint edge'], ['unpaintedge', 'Paint edge back']];
const CAT_LABEL = (c) => (c === 'Other' ? 'Things' : c);

// S98 (user 2026-10-24 screenshot: 'if i press on these button it doesnt change menus'): also when the Terrain tab is open without the
// Terrain tool (opened from the tab bar) - before, Shape / Ground / Props and every option in them did nothing then
// user 2026-10-28: 'When i click on a plant the whole list and the side panel scrolls' - a rebuild keeps the panel's scroll position
const rerender = () => {
  const b = document.getElementById('rightbody'); if (!b || !(S.tool === 'terrain' || b.querySelector(':scope > .terrapanel'))) return;
  const top = b.scrollTop; b.replaceChildren(buildTerrainPanel()); b.scrollTop = top;
};
export function refreshTerrainPanel() { rerender(); }
// a click on a mode / brush / layer / prop in the Terrain tab also picks the Terrain tool (so the map paints, not selects); setTool redraws
const choose = () => { if (S.tool !== 'terrain' && C.setTool) C.setTool('terrain'); rerender(); };      // rerender keeps the scroll position

// the brush every mode uses: size in metres, strength, edge softness and shape, mirror
function brushBlock() {
  const B = S.brush, cell = S.terrain.cell;
  // size = the brush's width, 0.2 - 60 m on a slider that is fine at the small end (a Dwarf Bulborb is ~0.3 m long)
  const toW = (v) => SIZE_MIN * Math.pow(SIZE_MAX / SIZE_MIN, v / 100), toV = (w) => 100 * Math.log(w / SIZE_MIN) / Math.log(SIZE_MAX / SIZE_MIN);
  const fmtW = (w) => (w < 1 ? w.toFixed(2) : w < 10 ? w.toFixed(1) : w.toFixed(0)) + ' m';
  const sz = slider('Size', +toV(Math.max(SIZE_MIN, brushWidth())).toFixed(2), 0, 100, 0.01, (v) => { B.radius = toW(v) * 100 / 2 / cell; C.updateRing && C.updateRing(); }, (v) => fmtW(toW(v)));
  return [section('Brush'), sz,
    h('div', { class: 'hint keep' }, 'A Dwarf Bulborb is about 0.3 m long. The ground has a height point every ' + (cell / 100).toFixed(2) + ' m: a smaller brush changes one point. [ and ] make it smaller / bigger.'),
    slider('Strength', Math.round(B.strength * 100), 2, 100, 1, (v) => (B.strength = v / 100), (v) => v + ' %'),
    slider('Soft edge', Math.round(B.falloff * 100), 0, 100, 1, (v) => (B.falloff = v / 100), (v) => v + ' %'),
    select('Edge shape', Object.keys(CURVES).map((k) => ({ value: k, label: { smooth: 'smooth', linear: 'straight', round: 'round (dome)', sharp: 'sharp (point)', flat: 'flat (no fade)' }[k] })), B.curve || 'smooth', (v) => (B.curve = v)),
    select('Mirror', [{ value: 'none', label: 'off' }, { value: 'x', label: 'left / right' }, { value: 'y', label: 'front / back' }, { value: 'xy', label: 'both' }, { value: 'rad4', label: 'around x4' }, { value: 'rad8', label: 'around x8' }], B.sym, (v) => (B.sym = v)),
    h('div', { class: 'hint keep', id: 'terra-read' }, 'Point at the ground: its height and slope show here.')];
}

function shapeBlock() {
  const B = S.brush;
  const opts = [];
  if (B.op === 'level') opts.push(numfield('Height (m)', +(((B.target ?? 0) / 100).toFixed(2)), (v) => (B.target = v * 100), { step: 0.05 }),
    h('div', { class: 'row' }, button('Pick from the ground', () => { S.terraPick = true; log('click the ground to take its height (or Alt+click any time)'); }, 'mini')));
  if (B.op === 'terrace') opts.push(numfield('Step height (m)', +(((B.terraceStep || 240) / 100).toFixed(2)), (v) => (B.terraceStep = Math.max(5, v * 100)), { step: 0.1 }));
  if (B.op === 'smooth') opts.push(slider('Smooth width', Math.round((B.blur ?? 0.25) * 100), 5, 60, 1, (v) => (B.blur = v / 100), (v) => v + ' % of the brush'));
  if (B.op === 'noise') opts.push(slider('Bump size', B.noiseScale, 2, 40, 1, (v) => (B.noiseScale = v)));
  if (B.op === 'stamp') opts.push(select('Shape', STAMPS, B.stamp, (v) => (B.stamp = v)));
  // the old 'Round cliff edges' slider is gone (2026-10-28): cliff rims and feet are always laid on smooth lines (cliffline.js), in the editor and the game
  opts.push(h('div', { class: 'hint keep' }, 'Cliff rims and feet always follow smooth lines (no zig-zag along the height grid), in the editor and the game. Heights stay the same. Straighten / Smooth cliff line fine-tune a spot.'));
  opts.push(checkbox('Leave objects alone (the ground under objects and models does not change)', !!B.keepObjects, (v) => (B.keepObjects = v)));      // W3
  if (B.op === 'walkable') opts.push(h('div', { class: 'hint keep' }, 'Slopes steeper than ' + (((S.project.settings || {}).agentParams || {}).max_slope_deg || 30) + ' degrees (what Pikmin can walk up) are eased.'));
  return [section('Shape'),
    h('div', { class: 'opgrid' }, SHAPE_OPS.map(([op, label, tip]) => h('button', { class: 'tbtn' + (B.op === op ? ' active' : ''), title: tip, onclick: () => { B.op = op; choose(); C.updateRing && C.updateRing(); } }, label))),
    ...(B.op === 'cliffsmooth' || B.op === 'cliffline' ? [h('div', { class: 'hint keep' }, 'A cliff that does not run along the grid is a staircase seen from above: dark stripes on its face and teeth on its rim. These slide its rim and foot sideways (heights stay), in the editor and in the game. Smooth every cliff does the whole map at once (Ctrl+Z takes it back).'),
      h('div', { class: 'row' }, button('Smooth every cliff', () => smoothAllCliffs(), 'mini primary'))] : []),
    ...opts, ...mapSizeBlock()];
}

function layerPic(l, i) {
  const sw = h('div', { class: 'laypic', style: { background: l.color || '#888' } });
  if (l.gameMaterial) fetch('/api/material-tex?mat=' + encodeURIComponent(l.gameMaterial)).then((x) => x.json()).then((r) => { if (r.tex) sw.style.backgroundImage = 'url(/api/model-tex/' + encodeURIComponent(r.tex) + '.png)'; }).catch(() => {});
  return sw;
}

function groundBlock() {
  const B = S.brush, layers = (S.project.layers || []).map((l, i) => [l, i]).filter(([l]) => !/^unused/.test(l.name || ''));
  return [section('Ground'),
    h('div', { class: 'opgrid' }, GROUND_OPS.filter(([op]) => !(seamlessUV() && (op === 'fixtex' || op === 'unfixtex'))).map(([op, label]) => h('button', { class: 'tbtn' + (B.op === op ? ' active' : ''), onclick: () => { B.op = op; choose(); C.updateRing && C.updateRing(); } }, label))),
    ...(B.op === 'nonav' || B.op === 'yesnav' ? [h('div', { class: 'hint keep' }, 'Paint where the Pikmin floor must not go: the ground stays as it is, the Captain still walks there, but Pikmin and creatures do not path over it (the build puts the game\'s own path blockers there, as under a low bridge). Shown red; the walk test and the floor view leave it out. Pikmin floor back paints it away.')] : []),
    ...(B.op === 'paintedge' || B.op === 'unpaintedge' ? [h('div', { class: 'hint keep' }, 'Drag along a cliff where two paints meet in triangle teeth: there the border becomes one clean line, in the game (the build cuts the triangles along it). Level: at the height where you start (straight along a straight wall, curving with a curved one). Follow the cursor: through the height you point at, so it can rise, fall and curve. Shown cyan in the material view. Paint edge back takes it away.'),
      h('div', { class: 'opgrid' }, [['level', 'Level'], ['follow', 'Follow the cursor']].map(([m, l]) => h('button', { class: 'tbtn' + ((B.edgeMode || 'level') === m ? ' active' : ''), onclick: () => { B.edgeMode = m; rerender(); } }, l)))] : []),
    ...(!seamlessUV() && (B.op === 'fixtex' || B.op === 'unfixtex') ? [h('div', { class: 'hint keep' }, 'Paint over a steep face whose texture looks stretched or zig-zagged (a sculpted cliff): its texture is laid sideways along the face instead, in the editor and in the game. Flat ground does not change. Unfix texture paints it back.'),
      h('div', { class: 'row' }, button('Fix every steep face', () => fixAllSteep(true), 'mini primary'), button('Unfix all', () => fixAllSteep(false), 'mini'))] : []),
    h('div', { class: 'layers' }, layers.map(([l, i]) => h('div', { class: 'layrow' + (B.layer === i ? ' active' : ''), onclick: () => { B.layer = i; if (!['layer', 'erase-layer', 'soften'].includes(B.op)) B.op = 'layer'; choose(); } },
      layerPic(l, i), h('b', {}, l.name || 'layer ' + (i + 1)), h('span', { class: 'grow' }),
      button('Look...', async (ev) => { ev.stopPropagation(); const r = await pickMaterial(l.gameMaterial || ''); if (r !== null) { l.gameMaterial = r || undefined; markDirty('json'); C.tv._layerKey = null; C.tv._loadLayerTextures(); rerender(); } }, 'mini')))),
    section('Texture on slopes'),
    // user 2026-10-30: lines on cliffs that smoothing could not take away = the old top / side switch; the seamless mapping has none (backend/terrainuv.py)
    select('Mapping', [{ value: 'seamless', label: 'Seamless - no lines (new)' }, { value: 'box', label: 'From above, steep faces from the side (old)' }], seamlessUV() ? 'seamless' : 'box', (v) => setUVMode(v)),
    h('div', { class: 'hint keep' }, seamlessUV() ? 'Every slope gets the texture unrolled to its real size and every point one texture position, so no lines appear where the ground turns steep. The view asks the backend for it a moment after you stop sculpting (the same calculation as the build).'
      : 'The old way: the texture from above, and faces steeper than about 45 degrees from the side. Where neighbours fall on different sides, the texture breaks in a line. Fix stretched texture slides it on steep faces.'),
    section('Where layers meet'),
    // Nintendo's blend (backend/groundblend.py, 2026-10-29): two paints mixed by vertex alpha over the blend width instead of cut borders
    checkbox('Blend like Nintendo (two textures mixed, nothing cut)', blendOf().on !== false, (v) => setBlend({ on: v })),
    blendOf().on !== false ? slider('Blend width', +(blendOf().width ?? 0.8).toFixed(2), 0.1, 2.5, 0.05, (v) => setBlend({ width: v }), (v) => (+v).toFixed(2) + ' m') : null,
    blendOf().on !== false ? h('div', { class: 'hint keep' }, 'Like Nintendo\'s ground: where two paints meet, every point mixes their textures by how much of each you painted, spread over the blend width (Nintendo\'s own borders mix over 0.4 - 2.8 m). Narrow painted lines need a small width. The game uses its own ground material for the mix.') : null,
    blendOf().on === false ? slider('Edge blur', +edgeOf().blur.toFixed(2), 0, 3, 0.05, (v) => setEdge({ blur: v }), (v) => (+v).toFixed(2) + ' m') : null,
    blendOf().on === false ? slider('Edge randomness', Math.round(edgeOf().rough * 100), 0, 100, 1, (v) => setEdge({ rough: v / 100 }), (v) => v + ' %') : null,
    blendOf().on === false ? h('div', { class: 'hint keep' }, 'Borders between layers are smooth curves with a little randomness, in the editor and in the game. Edge blur rounds them off, Edge randomness makes them wobble. Soften edges (brush) blends one spot more.') : null,
    ...NPUI.block(rerender, () => { const q = QS.qs(); q.kind = 'area'; q.action = 'natural'; terra().mode = 'quick'; choose(); C.toolHint && C.toolHint(); log('click the corners of the area to paint like Nintendo, then Enter'); }),
    ...autoPaintBlock()];
}

const blendOf = () => ((S.project.settings ||= {}).groundBlend || {});
function setUVMode(v, undoable = true) {
  const st = S.project.settings ||= {}, old = (st.terrainUV || {}).mode === 'box' ? 'box' : 'seamless';
  st.terrainUV = Object.assign({}, st.terrainUV || {}, { mode: v }); markDirty('json');
  C.tv.remap(); refreshTerrainPanel();
  log(v === 'box' ? 'ground texture: the old mapping (from above, steep faces from the side)' : 'ground texture: seamless on slopes (asking the backend for it ...)', 'ok');
  if (undoable && old !== v) pushUndo({ label: 'texture on slopes', undo: () => setUVMode(old, false), redo: () => setUVMode(v, false) });
}

function setBlend(o, undoable = true) {
  const st = S.project.settings ||= {}, before = Object.assign({}, st.groundBlend || {});
  if (undoable && 'on' in o && (before.on !== false) !== (o.on !== false)) pushUndo({ label: o.on ? 'blend like Nintendo on' : 'blend like Nintendo off', undo: () => setBlend({ on: before.on !== false }, false), redo: () => setBlend({ on: o.on }, false) });
  st.groundBlend = Object.assign({}, st.groundBlend || {}, o); markDirty('json');
  const T = S.terrain; if (T) { T.blendW = null; T.blendShown = null; C.tv._blendFor = null; C.tv._applyLook(); C.tv.reindexAll(); }
  if ('on' in o) refreshTerrainPanel();
}

// Smooth every cliff (user 2026-10-28 screenshot: 'i want the left part to get the same smoothness as the right part'): the Smooth cliff line step
// around every cliff rim point of the map, a few passes, one Undo step
function smoothAllCliffs() {
  const T = S.terrain, n = T.n, h = T.h, lim = 0.9 * T.cell;
  if (!T.offx) { T.offx = new Float32Array(n * n); T.offy = new Float32Array(n * n); }
  const before = [T.offx.slice(), T.offy.slice()];
  const rims = [];
  for (let i = 1; i < n - 1; i++) for (let j = 1; j < n - 1; j++) {
    const id = i * n + j; if (h[id - 1] < h[id] - lim || h[id + 1] < h[id] - lim || h[id - n] < h[id] - lim || h[id + n] < h[id] - lim) rims.push([i, j]);
  }
  if (!rims.length) { log('no cliffs on this map (steps steeper than ~42 degrees)', 'warn'); return; }
  for (let pass = 0; pass < 4; pass++) for (const [i, j] of rims) cliffSmoothStep(T, i, j, 3, 0.35);
  const after = [T.offx.slice(), T.offy.slice()];
  const put = (st) => { T.offx.set(st[0]); T.offy.set(st[1]); C.tv.updateRect(0, n - 1, 0, n - 1); markDirty('height'); };
  put(after);
  pushUndo({ label: 'smooth every cliff', undo: () => put(before), redo: () => put(after) });
  log('every cliff smoothed: ' + rims.length + ' rim points (Ctrl+Z takes it back)', 'ok');
}

// the Fix stretched texture brush on the whole map at once (user 2026-10-27): every face steeper than 25 deg (and a 2-cell soft rim), or all off
function fixAllSteep(on) {
  const T = S.terrain, n = T.n, cell = T.cell, h = T.h;
  if (!T.uvfix) T.uvfix = new Uint8Array(n * n);
  const before = T.uvfix.slice(), after = new Uint8Array(n * n);
  if (on) {
    const st = new Uint8Array(n * n);
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
      const jl = Math.max(j - 1, 0), jr = Math.min(j + 1, n - 1), iu = Math.max(i - 1, 0), id = Math.min(i + 1, n - 1);
      const gx = (h[i * n + jr] - h[i * n + jl]) / (cell * (jr - jl)), gy = (h[id * n + j] - h[iu * n + j]) / (cell * (id - iu));
      if (Math.atan(Math.hypot(gx, gy)) * 57.2958 > 25) st[i * n + j] = 1;
    }
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {          // full on the face, fading out over 2 cells round it
      let best = 3;
      for (let di = -2; di <= 2 && best; di++) for (let dj = -2; dj <= 2; dj++) { const ii = i + di, jj = j + dj; if (ii >= 0 && jj >= 0 && ii < n && jj < n && st[ii * n + jj]) best = Math.min(best, Math.max(Math.abs(di), Math.abs(dj))); }
      after[i * n + j] = best >= 3 ? 0 : Math.round(255 * (1 - best / 3));
    }
  }
  const put = (a) => { T.uvfix.set(a); C.tv.updateRect(0, n - 1, 0, n - 1); markDirty('uvfix'); };
  put(after);
  pushUndo({ label: on ? 'fix every steep face' : 'unfix all textures', undo: () => put(before), redo: () => put(after) });
  log(on ? 'texture fixed on every steep face (' + Math.round(after.reduce((s, v) => s + (v > 0), 0) * cell * cell / 1e4) + ' m2)' : 'texture fix removed everywhere', 'ok');
}

// S102 auto paint: rules -> layers, then one click (whole map) or a drawn area (Quick shapes > Draw an area > Auto paint)
function autoPaintBlock() {
  const R = QS.paintRules(), L = (S.project.layers || []).map((l, i) => ({ value: i, label: l.name || 'layer ' + (i + 1) }));
  const save = () => markDirty('json');
  const rule = (key, label, unit, min, max, step, field) => {
    const r = R[key];
    return h('div', { class: 'aprule' + (r.on ? '' : ' off') },
      checkbox(label, !!r.on, (v) => { r.on = v; save(); rerender(); }),
      r.on ? select('layer', L, r.layer, (v) => { r.layer = +v; save(); }) : null,
      r.on && field ? slider(unit, r[field], min, max, step, (v) => { r[field] = v; save(); }, (v) => (+v).toFixed(step < 1 ? 1 : 0) + (field === 'deg' ? '°' : ' m')) : null);
  };
  return [section('Auto paint'),
    h('div', { class: 'hint keep' }, 'Paints the ground by its shape: pick a layer for each kind of ground, then paint. Later rules win over earlier ones.'),
    select('Flat ground', L, R.flat.layer, (v) => { R.flat.layer = +v; save(); }),
    rule('low', 'Low ground', 'below', -20, 20, 0.5, 'm'),
    rule('high', 'High ground', 'above', -20, 40, 0.5, 'm'),
    rule('shore', 'Shores (near water)', 'within', 0.5, 10, 0.5, 'm'),
    rule('slope', 'Slopes', 'steeper than', 5, 60, 1, 'deg'),
    rule('cliff', 'Cliffs', 'steeper than', 10, 80, 1, 'deg'),
    rule('underwater', 'Under water', '', 0, 0, 1, null),
    slider('Soft borders', R.blend ?? 1, 0.2, 3, 0.1, (v) => { R.blend = v; save(); }, (v) => 'x' + (+v).toFixed(1)),
    checkbox('Repaint the ground after every quick shape (by these rules)', !!R.afterShapes, (v) => { R.afterShapes = v; save(); }),      // S137
    h('div', { class: 'row' }, button('Paint the whole map', () => QS.autoPaintRun(), 'mini primary'),
      button('Paint inside an area…', () => { const q = QS.qs(); q.kind = 'area'; q.action = 'paint'; terra().mode = 'quick'; choose(); C.toolHint && C.toolHint(); log('click the corners of the area to paint, then Enter'); }, 'mini')),
    h('div', { class: 'hint keep' }, 'One Undo step. Quick shapes can also paint their own top and sides as you place them.')];
}

const edgeOf = () => Object.assign({ blur: 1.0, rough: 0.5, rim: 1.0 }, (S.project.settings || {}).terrainEdge || {});
let edgeTimer = 0;
function setEdge(v) {
  S.project.settings = S.project.settings || {};
  S.project.settings.terrainEdge = Object.assign(edgeOf(), v); markDirty('json');
  clearTimeout(edgeTimer); edgeTimer = setTimeout(() => C.tv.reindexAll(), 120);
}

// ---------------------------------------------------------------- map size (S86, user: 'can I make the map infinitely big' - the game's own areas are
// 60 - 110 m; the editor could not enlarge a map at all)
const MAP_WIDTHS = [32, 48, 64, 96, 128, 160, 192, 256];
function mapSizeBlock() {
  const T = S.terrain, w = (T.n - 1) * T.cell / 100;
  const opts = [...new Set([...MAP_WIDTHS, Math.round(w)])].sort((a, b) => a - b).filter((m) => Math.round(m * 100 / T.cell) + 1 <= 1025).map(      // the map's own width is always there (2026-10-30: a 102 m map showed 32 x 32 m)
    (m) => ({ value: m, label: m + ' x ' + m + ' m' + (m === Math.round(w) ? ' (now)' : '') + (m > 128 ? ' - bigger than the game\'s areas' : '') }));
  let want = Math.round(w);
  return [section('Map size'),
    h('div', { class: 'hint keep mapsize' }, 'Your map: ' + w.toFixed(0) + ' x ' + w.toFixed(0) + ' m, a height point every ' + (T.cell / 100).toFixed(2) + ' m. The game\'s own areas are 60 - 110 m wide.'),
    select('New size', opts, want, (v) => (want = +v)),
    h('div', { class: 'row' }, button('Change the map size', () => resizeMap(want), 'mini')),
    h('div', { class: 'hint keep' }, 'The map stays centred. New ground around the edges continues the edge heights and paint. Above 128 m builds get slow and the game may slow down.')];
}
export async function resizeMap(newW, ask = true) {
  const T0 = S.terrain, P = S.project, cell = T0.cell, n0 = T0.n;
  let n1 = Math.round(newW * 100 / cell) + 1;
  if ((n1 - n0) % 2) n1 += 1;                                          // keep the centre on a height point
  if (n1 === n0) return log('the map already has that size');
  const ox = T0.origin[0] - (n1 - n0) / 2 * cell, oy = T0.origin[1] - (n1 - n0) / 2 * cell, k = (n1 - n0) / 2;
  const w1 = (n1 - 1) * cell;
  const out = P.entities.filter((e) => e.pos && (e.pos[0] < ox || e.pos[1] < oy || e.pos[0] > ox + w1 || e.pos[1] > oy + w1));
  if (ask) {
    const msg = 'The map becomes ' + (w1 / 100).toFixed(0) + ' x ' + (w1 / 100).toFixed(0) + ' m.' + (out.length ? ' ' + out.length + ' object(s) would be outside it - they stay where they are; move or delete them.' : '') + (w1 > 12800 ? ' This is bigger than the game\'s own areas: building takes longer and the game may slow down.' : '');
    if (!(await confirmBox('Change the map size', msg, 'Change it'))) return;
  }
  const nh = new Float32Array(n1 * n1), tags = new Uint8Array(n1 * n1), holes = new Uint8Array(n1 * n1), water = new Uint8Array(n1 * n1), uvfix = new Uint8Array(n1 * n1), edgez = new Float32Array(n1 * n1).fill(NaN), offx = new Float32Array(n1 * n1), offy = new Float32Array(n1 * n1), nonav = new Uint8Array(n1 * n1), s0 = new Uint8Array(n1 * n1 * 4), s1 = new Uint8Array(n1 * n1 * 4);
  for (let i = 0; i < n1; i++) for (let j = 0; j < n1; j++) {
    const i0 = i - k, j0 = j - k, inside = i0 >= 0 && j0 >= 0 && i0 < n0 && j0 < n0;
    const ci = Math.min(n0 - 1, Math.max(0, i0)), cj = Math.min(n0 - 1, Math.max(0, j0)), a = ci * n0 + cj, b = i * n1 + j;
    nh[b] = T0.h[a]; tags[b] = T0.tags[a]; holes[b] = inside ? T0.holes[a] : 0; water[b] = inside && T0.water ? T0.water[a] : 0; uvfix[b] = inside && T0.uvfix ? T0.uvfix[a] : 0; nonav[b] = inside && T0.nonav ? T0.nonav[a] : 0; edgez[b] = inside && T0.edgez ? T0.edgez[a] : NaN; offx[b] = inside && T0.offx ? T0.offx[a] : 0; offy[b] = inside && T0.offy ? T0.offy[a] : 0;
    for (let q = 0; q < 4; q++) { s0[b * 4 + q] = T0.splat[0][a * 4 + q]; s1[b * 4 + q] = T0.splat[1][a * 4 + q]; }
  }
  const T1 = { n: n1, cell, origin: [ox, oy], h: nh, tags, holes, water, uvfix, nonav, edgez, offx, offy, splat: [s0, s1] };
  const before = { T: T0, pt: { n: P.terrain.n, origin: P.terrain.origin.slice() }, de: JSON.parse(JSON.stringify(P.dataEdits || [])) };
  const row = ((P.slot && P.slot.map) || '').split('/').pop();
  const after = { T: T1, pt: { n: n1, origin: [ox, oy] }, de: (P.dataEdits || []).filter((e) => !((e.asset || '').endsWith('DT_UIRadarTextureParameter') && e.row === row)) };   // the map screen / cursor area follow the new size (datatables.radar_edits)
  const use = async (st) => {
    S.terrain = st.T; P.terrain.n = st.pt.n; P.terrain.origin = st.pt.origin.slice(); P.dataEdits = JSON.parse(JSON.stringify(st.de));
    for (const d of ['height', 'tags', 'holes', 'water', 'uvfix', 'nonav', 'edgez', 'splat', 'json']) markDirty(d);
    await C.saveProject(); C.tv.build(); emit('overlay'); emit('entities-changed'); rerender();
  };
  await use(after);
  pushUndo({ label: 'map size', undo: () => use(before), redo: () => use(after) });
  log('map size: ' + (w1 / 100).toFixed(0) + ' x ' + (w1 / 100).toFixed(0) + ' m (' + n1 + ' x ' + n1 + ' height points)' + (out.length ? '; ' + out.length + ' object(s) outside the map' : ''), out.length ? 'warn' : 'ok');
}

// ---------------------------------------------------------------- props
let propItems = [], propCats = [], propTimer = 0, propKey = null;
async function loadProps(list) {
  const T = terra(), key = T.cat + '\u0000' + T.q + '\u0000' + (T.area || '');
  if (key === propKey && propItems.length) { list.replaceChildren(...propItems.map(propTile)); return; }      // same list: no reload (keeps the scroll)
  try {
    // every prop of the category (user 2026-10-28: 'Im missing a huge amount of them. Like where is the tv?' - only the first 120 came, Serene Shores
    // first; 'Things' alone has 574); the pictures load as they scroll into view
    const r = await fetch('/api/scenery?cat=' + encodeURIComponent(T.cat) + '&q=' + encodeURIComponent(T.q) + '&area=' + encodeURIComponent(T.area || '') + '&limit=6000').then((x) => x.json());
    propItems = r.items || []; propCats = r.cats || propCats; propKey = key; for (const it of propItems) if (it.wm) WM.set(it.pkg, it.wm);
  } catch (e) { propItems = []; }
  list.replaceChildren(...propItems.map(propTile));
  const cnt = list.parentElement && list.parentElement.querySelector('.propcount'); if (cnt) cnt.textContent = propItems.length + ' props';
}
function propTile(it) {
  const T = terra(), on = !T.set && T.picks.some((p) => p.pkg === it.pkg);
  return h('div', { class: 'proptile' + (on ? ' on' : ''), 'data-pkg': it.pkg, title: it.name + (it.solid ? ' - solid in the game' : ' - Pikmin walk through it'),
    onclick: () => {
      if (T.set) { T.set = null; T.picks = []; }
      const pk = { pkg: it.pkg, name: it.label, pose: it.pose || null, wm: it.wm || 0, off: it.off || null };
      if (T.placeOne !== false) T.picks = (T.picks.length === 1 && T.picks[0].pkg === it.pkg) ? [] : [pk];      // Place one: just this one
      else { const k = T.picks.findIndex((p) => p.pkg === it.pkg); if (k >= 0) T.picks.splice(k, 1); else T.picks.push(pk); }
      T.erase = false;
      if (S.tool !== 'terrain' && C.setTool) C.setTool('terrain');
      showPicks();                                       // only the highlight and the hint change: no rebuild, no scrolling
    } },
    propPicture(it.pkg, 64), h('span', {}, it.label), h('span', { class: 'muted' }, it.solid ? 'solid' : 'walk-through'));
}

const areaName = (a) => { try { const nm = window.P4.V1.mapName('Main/Area/Area' + a); return nm && !/Area\d/.test(nm) ? nm : 'Area ' + (+a); } catch (e) { return 'Area ' + (+a); } };
const picksHint = (T) => T.placeOne !== false && !T.set
  ? (T.picks.length ? 'Click the ground to place one ' + T.picks[0].name + ' (click it again to stop)' : 'Click a picture, then click the ground: one of it lands there.')
  : T.set ? 'Painting the set above. Click a picture to paint your own picks instead.'
    : T.picks.length ? 'Painting: ' + T.picks.map((p) => p.name).join(', ') + ' (click a picture again to leave it out)' : 'Click one or more pictures (or a set above), then paint them on the ground.';
// a picture was clicked: mark the picked tiles and update the hint where they are (a rebuild jumped the panel and reloaded the list)
function showPicks() {
  const T = terra(), b = document.getElementById('rightbody'); if (!b) return;
  const picked = new Set(T.set ? [] : T.picks.map((p) => p.pkg));
  for (const el of b.querySelectorAll('.proptile')) el.classList.toggle('on', picked.has(el.dataset.pkg));
  for (const el of b.querySelectorAll('.settile.on')) el.classList.remove('on');
  const hint = b.querySelector('.hint.picks'); if (hint) hint.textContent = picksHint(T);
  C.toolHint && C.toolHint();
}

// the picked prop(s), edited right here (user 2026-10-29: "when i edit props and i want to move them the prop sidebar stays"): a click on a placed prop in
// Place one selects it, its handle moves / turns / sizes it, Del removes it; Shift+click still places a new one on top of it
function fillPropSel(el) {
  const sel = (S.selection || []).map(entityById).filter((e) => e && e.kind === 'prop');
  if (!sel.length) { el.replaceChildren(h('div', { class: 'hint keep' }, 'Click a prop you placed to move, turn or size it here (Shift+click places a new one on top of it).')); return; }
  const g = C.ents && C.ents.gizmo, mode = g ? g.mode : 'translate';
  const sz = sel.length === 1 ? Math.round(((sel[0].scale || [1, 1, 1])[0]) * 100) : null;
  el.replaceChildren(section(sel.length === 1 ? 'Picked: ' + (sel[0].name || 'prop') : sel.length + ' props picked'),
    h('div', { class: 'opgrid' }, ...[['translate', 'Move', 1], ['rotate', 'Turn', 2], ['scale', 'Size', 3]].map(([m, l, k]) => h('button', { class: 'tbtn' + (mode === m ? ' active' : ''), title: l + ' with the handle (key ' + k + ')',
      onclick: () => { C.ents.setGizmoMode(m); C.renderToolbar && C.renderToolbar(); fillPropSel(el); } }, l))),
    h('div', { class: 'row' }, button('Turn 45°', () => C.ents.setPose(sel, (q) => { q.yaw = +(((q.yaw || 0) + 45) % 360).toFixed(1); }, 'turn prop'), 'mini'),
      button('Smaller', () => C.ents.setPose(sel, (q) => { q.scale = (q.scale || [1, 1, 1]).map((v) => +(v * 0.9).toFixed(3)); }, 'smaller'), 'mini'),
      button('Bigger', () => C.ents.setPose(sel, (q) => { q.scale = (q.scale || [1, 1, 1]).map((v) => +(v * 1.1).toFixed(3)); }, 'bigger'), 'mini'),
      button('Delete', () => C.ents.deleteSelected(), 'mini'), button('Done', () => setSelection([]), 'mini')),
    h('div', { class: 'hint keep' }, (sz != null ? 'Size ' + sz + ' %. ' : '') + 'Drag the handle; keys 1 / 2 / 3 switch Move / Turn / Size, Del removes it. Click the ground to place the next one.'));
}
on('selection', () => document.querySelectorAll('.propsel').forEach(fillPropSel));
on('entity-edited', () => document.querySelectorAll('.propsel').forEach(fillPropSel));
function propsBlock() {
  const T = terra();
  const list = h('div', { class: 'propgrid' }, h('div', { class: 'muted' }, 'loading...'));
  const search = h('input', { type: 'text', placeholder: 'search (rock, palm, shell ...)', value: T.q, style: { width: '100%' }, oninput: (e) => { T.q = e.target.value; clearTimeout(propTimer); propTimer = setTimeout(() => loadProps(list), 200); } });
  const cats = (propCats.length ? propCats : ['Rocks', 'Plants', 'Flowers', 'Shells & coral', 'Wood', 'Hills & walls', 'Other']).concat(['All']);
  loadProps(list);
  const selRow = h('div', { class: 'propsel' }); fillPropSel(selRow);
  return [selRow, ...setsBlock(),
    section('Props one by one'),
    // user 2026-10-28: "from this menu let me just grab individual plants. Dont make the brush option default"
    h('div', { class: 'opgrid' }, [[true, 'Place one', 'Click a picture, then click the ground: exactly one of it lands there'], [false, 'Paint with brush', 'Paint several picked props at once with the brush']].map(([v, l, tip]) =>
      h('button', { class: 'tbtn' + ((T.placeOne !== false) === v ? ' active' : ''), title: tip, onclick: () => { T.placeOne = v; if (v && T.picks.length > 1) T.picks = T.picks.slice(0, 1); T.erase = false; choose(); rerender(); C.updateRing && C.updateRing(); } }, l))),
    h('div', { class: 'opgrid' }, cats.map((c) => h('button', { class: 'tbtn' + (T.cat === c ? ' active' : ''), onclick: () => { T.cat = c; rerender(); } }, CAT_LABEL(c)))),
    h('div', { class: 'row' }, select('Area', [{ value: '', label: 'All areas' }, ...['001', '002', '003', '004', '005', '006', '010', '500'].map((a) => ({ value: 'Main/Area/Area' + a, label: areaName(a) })), { value: 'none', label: 'Caves and shared' }],
      T.area || '', (v) => { T.area = v; loadProps(list); }), h('span', { class: 'muted propcount' }, '')),
    search,
    h('div', { class: 'hint keep picks' }, picksHint(T)),
    list,
    section('How they land'),
    T.placeOne !== false ? null : slider('How many per dab', T.density, 1, 12, 1, (v) => (T.density = v)),
    T.placeOne !== false ? null : slider('Space between (m)', T.spacing, 0.2, 8, 0.1, (v) => (T.spacing = v), (v) => (+v).toFixed(1) + ' m'),
    slider('Smallest (%)', T.sizeMin, 20, 300, 5, (v) => { T.sizeMin = Math.min(v, T.sizeMax); }, (v) => v + ' %'),
    slider('Biggest (%)', T.sizeMax, 20, 300, 5, (v) => { T.sizeMax = Math.max(v, T.sizeMin); }, (v) => v + ' %'),
    checkbox('Turn each one randomly', T.randTurn, (v) => (T.randTurn = v)),
    h('div', { class: 'row' }, h('button', { class: 'tbtn' + (T.erase ? ' active' : ''), onclick: () => { T.erase = !T.erase; choose(); C.updateRing && C.updateRing(); } }, 'Eraser'),
      checkbox('only the picked ones', T.eraseOnlyPicked, (v) => (T.eraseOnlyPicked = v))),
    h('div', { class: 'hint keep' }, 'Rocks, coral, shells and wood are solid in the game; plants and flowers are walk-through.'),
    // S136: the picked props over the whole map / a drawn area by a rule, spaced and sized as set above; one Undo step
    section('Decorate automatically'),
    select('Where', [{ value: 'flat', label: 'on flat ground' }, { value: 'slope', label: 'on slopes and hillsides' }, { value: 'shore', label: 'along the water (within 3 m)' }, { value: 'all', label: 'everywhere (not in water)' }], T.decoRule || 'flat', (v) => (T.decoRule = v)),
    slider('How many', T.decoPer ?? 2, 0.5, 20, 0.5, (v) => (T.decoPer = v), (v) => (+v) + ' per 100 m²'),
    h('div', { class: 'row' }, button('Over the whole map', () => decorateRun(null), 'mini primary'), button('Inside an area…', () => decorateArea(), 'mini')),
    h('div', { class: 'hint keep' }, 'Uses the props you picked above, their spacing and sizes. Ctrl+Z takes them all away again.'),
    // W4 a boundary / edge made of props (rocks, roots, logs, fence pieces) instead of a plain wall
    section('Along a line'),
    slider('Gap between them (m)', T.lineGap ?? 0.2, 0, 5, 0.1, (v) => (T.lineGap = v), (v) => (+v).toFixed(1) + ' m'),
    slider('Wiggle sideways (m)', T.lineWiggle ?? 0.5, 0, 4, 0.1, (v) => (T.lineWiggle = v), (v) => (+v).toFixed(1) + ' m'),
    h('div', { class: 'row' }, button('Draw a line…', () => lineDraw(), 'mini primary'), checkbox('put them in a group', T.groupIt ?? true, (v) => (T.groupIt = v))),
    h('div', { class: 'hint keep' }, 'Click points on the ground, Enter places the picked props (or set) side by side along it: a shore, a forest edge, a fence - instead of a wall. Big rocks / roots block Pikmin like a wall does.'),
    ...setPiecesBlock(C, () => rerender())];
}
// ---------------------------------------------------------------- W4 scenery sets (user 2026-10-26: "AI isnt using enough props to make things an
// frequently falls back on just using walls"): look-based mixes of real game props (backend/data/scenery_sets.json), each part weighted and sized
let sets = null, setsBusy = false;
export async function loadSets() { if (sets) return sets; try { sets = (await (await fetch('/api/scenery/sets')).json()).sets || []; } catch (e) { sets = []; } for (const st of sets) for (const pt of st.parts) for (const it of pt.items) WM.set(it.pkg, it.w); return sets; }
export function useSet(key) {
  const T = terra(), st = (sets || []).find((x) => x.key === key); if (!st) return false;
  T.set = key; T.picks = SM.setPicks(st); T.spacing = st.spacing ?? T.spacing; T.decoPer = st.per100 ?? T.decoPer; T.erase = false;
  return true;
}
function setsBlock() {
  const T = terra();
  if (!sets) { if (!setsBusy) { setsBusy = true; loadSets().then(() => { setsBusy = false; rerender(); }); } return [section('Scenery sets'), h('div', { class: 'muted' }, 'loading...')]; }
  const tile = (st) => h('div', { class: 'settile' + (T.set === st.key ? ' on' : ''), title: st.about + ' - ' + st.parts.map((p) => p.label + ' (' + p.items.length + ')').join(', '),
    onclick: () => { if (T.set === st.key) { T.set = null; T.picks = []; } else useSet(st.key); choose(); } },
    h('div', { class: 'setpics' }, st.parts.slice(0, 3).map((p) => propPicture(p.items[Math.floor(p.items.length / 2)].pkg, 28))),
    h('span', {}, st.name), h('span', { class: 'muted' }, st.edge ? 'a line' : st.look));
  const cur = T.set && sets.find((x) => x.key === T.set);
  return [section('Scenery sets'),
    h('div', { class: 'setgrid' }, sets.map(tile)),
    h('div', { class: 'hint keep' }, cur ? cur.name + ': ' + cur.parts.map((p) => p.label).join(', ') + ' - ' + T.picks.length + ' game props, big ones rarer than small ones. ' + (cur.edge ? 'Best with Along a line (below).' : 'Paint with the brush, or Decorate automatically / Inside an area (below).')
      : 'A set paints a whole look at once: real game props mixed like the game does (many small plants, some stones, a few big pieces). Click one, then paint.')];
}
// the next prop of the picks: weighted, sized (a set part's own size range, else Smallest / Biggest)
function nextProp(T) { const pk = SM.weightedPick(T.picks); return pk ? { pick: pk, sc: SM.pickScale(pk, Math.random, T.sizeMin, T.sizeMax) } : null; }
// ---- props on props (user 2026-10-28: 'The brush only works on ground and not on other props'): solid props (planters, logs, crates, rocks)
// count as ground for new props; walk-through ones (plants, flowers) do not
const SOLID = new Map();                 // model -> solid (asked from the server once per model)
let solidAsk = null, solidCache = null, solidCacheAt = 0;
function askSolid() {
  const want = [...new Set(S.project.entities.filter((e) => e.kind === 'prop' && e.meshPkg && !SOLID.has(e.meshPkg)).map((e) => e.meshPkg))];
  if (!want.length || solidAsk) return;
  solidAsk = fetch('/api/scenery/solid', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ pkgs: want }) })
    .then((x) => x.json()).then((r) => { for (const [k, v] of Object.entries(r || {})) SOLID.set(k, !!v); solidCacheAt = 0; }).catch(() => {}).finally(() => { solidAsk = null; });
}
// the drawn meshes of the solid props with their boxes (cached for a second: models load later)
function solidProps() {
  const now = performance.now();
  if (solidCache && now - solidCacheAt < 1000) return solidCache;
  askSolid();
  const out = [];
  for (const e of S.project.entities) {
    if (e.kind !== 'prop' || !SOLID.get(e.meshPkg)) continue;
    const g = C.ents.proxies.get(e.id); if (!g) continue;
    g.updateMatrixWorld(true);
    g.traverseVisible((o) => { if (o.isMesh && o.geometry && o.geometry.attributes.position) { if (!o.geometry.boundingBox) o.geometry.computeBoundingBox(); out.push({ o, box: o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld) }); } });
  }
  solidCache = out; solidCacheAt = now;
  return out;
}
export function solidPropMeshes() { return solidProps().map((s) => s.o); }     // the Pikmin paths tool lands points on them too
const downRay = new THREE.Raycaster();
// the top of whatever is under (x, y) below `top` (Unreal cm): the highest solid prop surface facing up, else the ground
export function surfaceZ(x, y, top) {
  const gz = C.ents.groundZ(x, y, top);
  if (top == null || !isFinite(top)) return gz;
  const vy = -y, objs = solidProps().filter((s) => x >= s.box.min.x && x <= s.box.max.x && vy >= s.box.min.y && vy <= s.box.max.y && s.box.min.z < top).map((s) => s.o);
  if (!objs.length) return gz;
  downRay.set(new THREE.Vector3(x, vy, top), new THREE.Vector3(0, 0, -1)); downRay.far = top - (gz ?? -1e5) + 1;
  const hit = downRay.intersectObjects(objs, false).find((h) => h.face && Math.abs(h.face.normal.clone().transformDirection(h.object.matrixWorld).z) > 0.5);
  return hit && (gz == null || hit.point.z > gz) ? hit.point.z : gz;
}
// the point under the mouse for the Props brush: the ground or a solid prop, whichever is nearer
export function propSurfacePick(e) {
  const objs = (C.vp.pickables || []).filter((o) => o.userData && o.userData.kind === 'terrain').concat(solidProps().map((s) => s.o));
  const hit = C.vp.pick(e, objs);
  return hit ? [hit.point.x, -hit.point.y, hit.point.z] : null;
}
function propEntity(T, pk, sc, x, y, yaw, top) {
  const yw = yaw ?? (T.randTurn ? Math.round(Math.random() * 360) : 0), [px, py] = SM.pivotFor(x, y, pk.off, yw, sc);      // W4 a mesh far from its pivot lands where it is put
  const bz = pk.off && pk.off.length > 2 ? pk.off[2] * sc : 0;      // its mesh bottom far above / below the pivot (built in place): the bottom goes on the ground
  const gz = top == null ? C.ents.groundZ(x, y, undefined, true) : surfaceZ(x, y, top);          // with `top`: on solid props too (without: the ground, not other props)
  const en = C.ents.newEntity({ kind: 'prop', meshPkg: pk.pkg, name: pk.name, category: 'Prop', pos: [+px.toFixed(1), +py.toFixed(1), +(gz - bz).toFixed(1)], yaw: yw, scale: [sc, sc, sc], props: {} });
  if (pk.pose) { en.tilt = [pk.pose.pitch, pk.pose.roll]; en.pos[2] -= pk.pose.sink * sc; }      // laid like the game (S83: an open pail lies tipped over, a toy bucket upside down)
  return en;
}
const propsNear = (x, y, r) => S.project.entities.filter((e) => e.kind === 'prop' && Math.hypot(e.pos[0] - x, e.pos[1] - y) <= r).map((e) => ({ x: e.pos[0], y: e.pos[1], r: propR(e) }));
const WM = new Map();                    // model -> width in m (from the sets and the prop list)
const propR = (e) => (WM.get(e.meshPkg) || 0) * 50 * ((e.scale || [1])[0]);
// a name for a new group: 'Beach 3' (the next free number)
function freshGroup(base) { const used = new Set(S.project.entities.map((e) => e.group).filter(Boolean)); let k = 1; while (used.has(base + ' ' + k)) k++; return base + ' ' + k; }
function groupName(T) { const st = T.set && (sets || []).find((x) => x.key === T.set); return st ? st.name : 'props'; }
// W5 one prop at (x, y) at its normal size (the asset browser's Place): turned randomly when 'Turn each one randomly' is ticked; one Undo step
export function placeProp(pick, x, y) {
  const en = propEntity(terra(), pick, 1, x, y);
  C.ents.addEntities([en], 'place ' + pick.name);
  return en;
}
// W4 props along a line (Unreal cm points): side by side by their real sizes, the brush's sizes / turn, one Undo step
export function placeLine(pts) {
  const T = terra();
  if (!T.picks.length) { log('pick props or a scenery set first', 'warn'); return []; }
  const spots = SM.lineSpots(pts.map((p) => [p[0], p[1]]), () => nextProp(T), { gap: (T.lineGap ?? 0.2) * 100, wiggle: (T.lineWiggle ?? 0.5) * 100 });
  const gn = groupName(T), g = (T.groupIt ?? true) ? freshGroup(/ line$/.test(gn) ? gn : gn + ' line') : null;
  const out = spots.map((s) => { const en = propEntity(T, s.pick, s.sc, s.x, s.y, s.pick.turn === 'along' || !T.randTurn ? s.yaw : undefined); if (g) en.group = g; return en; });
  if (!out.length) { log('the line is too short for these props', 'warn'); return []; }
  C.ents.addEntities(out, 'line of ' + out.length + ' props');
  log(out.length + ' props along the line' + (g ? ' (group "' + g + '")' : ''), 'ok');
  return out;
}
function lineDraw() {
  const pts = [];
  const arm = () => {
    S.pickMove = (p) => showPickPoly(pts, p, 'place the props', true);
    S.pickPoint = (p) => { pts.push(p); showPickPoly(pts, null, 'place the props', true); arm(); };
    S.pickEnter = () => { showPickPoly([], null); if (pts.length < 2) { log('a line needs at least 2 points', 'warn'); return; } placeLine(pts); };
  };
  if (!terra().picks.length) { log('pick props or a scenery set first', 'warn'); return; }
  arm(); log('click points along the line, then press Enter (Esc cancels)');
}
// S136: decorate automatically - the picked props by the 'Where' rule, so many per 100 m2, kept 'Space between' from each other and from the props already there
export function decorateRun(poly = null) {
  const T = terra();
  if (!T.picks.length) { log('pick one or more props first (click their pictures above)', 'warn'); return 0; }
  const ex = S.project.entities.filter((e) => e.kind === 'prop'), near = ex.map((e) => e.pos);
  const r = DM.decorate(S.terrain, T.decoRule || 'flat', { perArea: T.decoPer ?? 2, spacing: T.spacing * 100, poly, near, seed: Math.floor(Math.random() * 1e6), max: 3000 });
  if (!r.pos.length) { log('no room for props there (' + (T.decoRule || 'flat') + ' ground: ' + r.area + ' m², already full?)', 'warn'); return 0; }
  const keep = ex.map((e) => ({ x: e.pos[0], y: e.pos[1], r: propR(e) })), out = [];
  const g = poly && (T.groupIt ?? true) ? freshGroup(groupName(T)) : null;
  for (const [x, y] of r.pos) {                  // W4 weighted by the set, and a big rock keeps more room than a shell (a spot it does not fit is left out)
    const c = nextProp(T); if (!c) break;
    const rr = SM.radiusCm(c.pick, c.sc); if (!SM.fits(x, y, rr, keep)) continue;
    keep.push({ x, y, r: rr }); const en = propEntity(T, c.pick, c.sc, x, y); if (g) en.group = g; out.push(en);
  }
  if (!out.length) { log('no room for these props there', 'warn'); return 0; }
  C.ents.addEntities(out, 'decorate: ' + out.length + ' props');
  log(out.length + ' props placed' + (poly ? ' inside the area' : ' over the map') + (g ? ' (group "' + g + '")' : '') + (r.pos.length < r.want ? ' (' + r.want + ' wanted, the rest did not fit ' + T.spacing + ' m apart)' : '') + (r.want >= 3000 ? ' - at most 3000 at once' : ''), 'ok');
  return out.length;
}
function decorateArea() {
  const pts = [];
  const arm = () => {
    S.pickMove = (p) => showPickPoly(pts, p, 'decorate it');
    S.pickPoint = (p) => { pts.push(p); showPickPoly(pts, null, 'decorate it'); arm(); };
    S.pickEnter = () => { showPickPoly([], null); if (pts.length < 3) { log('an area needs at least 3 corners', 'warn'); return; } decorateRun(pts.map((p) => [p[0], p[1]])); };
  };
  arm(); log('click the corners of the area to decorate, then press Enter (Esc cancels)');
}

// Place one (the default, user 2026-10-28): the picked prop exactly where you click, at its normal size (turned randomly when ticked); one Undo step
export function propPlaceOne(p) {
  const T = terra();
  if (!T.picks.length) { log('click a picture first (Props, on the right)', 'warn'); return null; }
  const pk = T.set ? (nextProp(T) || {}).pick : T.picks[0];
  if (!pk) return null;
  const en = propEntity(T, pk, 1, p[0], p[1], undefined, p[2] + 30);                // on what was clicked: the ground or the top of a solid prop
  C.ents.addEntities([en], 'place ' + pk.name);
  return en;
}
// one brush dab of props at p (Unreal cm): new props spread over the brush, spaced from every prop already there; or the eraser
export function propDab(p) {
  const T = terra(), B = S.brush, r = B.radius * S.terrain.cell;
  if (T.erase) {
    const picked = new Set(T.picks.map((x) => x.pkg));
    const gone = S.project.entities.filter((e) => e.kind === 'prop' && Math.hypot(e.pos[0] - p[0], e.pos[1] - p[1]) <= r && (!T.eraseOnlyPicked || picked.has(e.meshPkg)));
    if (gone.length) C.ents.deleteEntities ? C.ents.deleteEntities(gone.map((e) => e.id), 'erase props') : C.ents.removeEntities(gone.map((e) => e.id));
    return gone.length;
  }
  if (!T.picks.length) { log('pick one or more props first (Props, on the right)', 'warn'); return 0; }
  const near = propsNear(p[0], p[1], r + Math.max(T.spacing * 100, 800)), out = [];
  for (let k = 0; k < T.density * 3 && out.length < T.density; k++) {
    const a = Math.random() * Math.PI * 2, d = Math.sqrt(Math.random()) * r, x = p[0] + Math.cos(a) * d, y = p[1] + Math.sin(a) * d;
    const Tr = S.terrain; if (x < Tr.origin[0] || y < Tr.origin[1] || x > Tr.origin[0] + (Tr.n - 1) * Tr.cell || y > Tr.origin[1] + (Tr.n - 1) * Tr.cell) continue;
    const c = nextProp(T); if (!c) break;
    const rr = SM.radiusCm(c.pick, c.sc); if (!SM.fits(x, y, rr, near, T.spacing * 100)) continue;      // W4 by the props' real sizes, 'Space between' as a minimum
    near.push({ x, y, r: rr }); out.push(propEntity(T, c.pick, c.sc, x, y, undefined, p[2] + 200));      // lands on solid props up to 2 m above the brush point
  }
  if (out.length) C.ents.addEntities(out, 'paint ' + out.length + ' props');
  return out.length;
}

// pictures of props: rendered once from the model with its game textures, stored like the other object pictures
const pending = [], waiting = new Map();
let rendering = false, thumbR = null;
export function propPicture(pkg, size) {
  const key = 'prop_' + pkg.split('/').pop();
  const img = h('img', { class: 'proppic', width: size, height: size, loading: 'lazy', src: '/api/icon/' + encodeURIComponent(key) + '.png', alt: '' });
  img.onerror = () => { img.onerror = null; img.style.visibility = 'hidden'; if (!waiting.has(key)) { waiting.set(key, []); pending.push([pkg, key]); renderQueue(); } waiting.get(key).push(img); };
  return img;
}
async function renderQueue() {
  if (rendering) return; rendering = true;
  thumbR ||= new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  const W = 128; thumbR.setSize(W, W); thumbR.setClearColor(0x000000, 0);
  const scene = new THREE.Scene(); scene.add(new THREE.HemisphereLight(0xffffff, 0x445566, 1.7));
  const sun = new THREE.DirectionalLight(0xffffff, 1.5); sun.position.set(-1, -2, 3); scene.add(sun);
  const cam = new THREE.PerspectiveCamera(30, 1, 1, 1e6); cam.up.set(0, 0, 1);
  while (pending.length) {
    const [pkg, key] = pending.shift();
    try {
      const holder = new THREE.Group(); await C.ents._loadMeshInto({ id: '__thumb', kind: 'prop', meshPkg: pkg }, holder);
      await new Promise((r) => setTimeout(r, 400));                      // the textures arrive a moment later
      scene.add(holder); holder.updateMatrixWorld(true);
      const s = new THREE.Box3().setFromObject(holder).getBoundingSphere(new THREE.Sphere()); const c = s.center, rr = Math.max(s.radius, 1);
      const d = rr / Math.sin(THREE.MathUtils.degToRad(15)) * 1.02;
      cam.position.set(c.x + d * 0.62, c.y - d * 0.62, c.z + d * 0.48); cam.lookAt(c); cam.near = d / 50; cam.far = d * 4; cam.updateProjectionMatrix();
      thumbR.render(scene, cam); scene.remove(holder);
      const blob = await new Promise((r) => thumbR.domElement.toBlob(r, 'image/png'));
      await fetch('/api/icon/' + encodeURIComponent(key), { method: 'PUT', body: blob });
      for (const im of waiting.get(key) || []) { im.src = '/api/icon/' + encodeURIComponent(key) + '.png?v=' + Date.now(); im.style.visibility = ''; }
    } catch (e) { /* no picture: the name stays */ }
    waiting.delete(key);
  }
  rendering = false;
}

export function buildTerrainPanel() {
  const root = h('div', { class: 'terrapanel' });
  if (!S.terrain || !S.project) return h('div', { class: 'muted' }, 'Open one of your own maps first.');
  const T = terra(), B = S.brush;
  const setMode = (m) => {
    T.mode = m;
    if (m === 'shape' && !['raise', 'lower', 'smooth', 'flatten', 'level', 'walkable', 'noise', 'terrace', 'cliff', 'edge', 'wall', 'cliffline', 'cliffsmooth', 'stamp'].includes(B.op)) B.op = 'raise';
    if (m === 'ground' && !GROUND_OPS.some(([o]) => o === B.op)) B.op = 'layer';
    if (m !== 'quick') QS.clear();
    choose(); QS.drawPreview(); C.toolHint && C.toolHint(); C.updateRing && C.updateRing();
  };
  add(root, h('div', { class: 'modetabs' }, [['shape', 'Shape'], ['quick', 'Quick shapes'], ['ground', 'Ground'], ['props', 'Props']].map(([m, l]) => h('button', { class: 'tbtn' + (T.mode === m ? ' active' : ''), onclick: () => setMode(m) }, l))));
  if (T.mode === 'shape') add(root, ...shapeBlock());
  if (T.mode === 'ground') add(root, ...groundBlock());
  if (T.mode === 'props') add(root, ...propsBlock());
  if (T.mode === 'quick') add(root, ...QS.panel(choose));       // S99: shapes have their own size settings, no brush
  else add(root, ...brushBlock());
  return root;
}

// the line under the brush settings: height and slope of the ground under the cursor
export function terrainReadout(p) {
  const el = document.getElementById('terra-read'); if (!el || !p || !S.terrain) return;
  const tv = C.tv, d = 50, z = tv.heightAt(p[0], p[1]);
  const gx = (tv.heightAt(p[0] + d, p[1]) - tv.heightAt(p[0] - d, p[1])) / (2 * d), gy = (tv.heightAt(p[0], p[1] + d) - tv.heightAt(p[0], p[1] - d)) / (2 * d);
  const slope = Math.atan(Math.hypot(gx, gy)) * 180 / Math.PI, max = ((S.project.settings || {}).agentParams || {}).max_slope_deg || 30;
  el.textContent = 'Ground here: ' + (z / 100).toFixed(2) + ' m high, slope ' + slope.toFixed(0) + ' degrees' + (slope > max ? ' (too steep for Pikmin)' : '');
}
