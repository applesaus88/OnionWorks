// The Onion landing spot blends into the ground (user 2026-12-06: "make the onion landing spot blend in with the surroundings").
// A landing spot (GOnyonCamp* / GPodCamp*) lays a flat round ground patch (CampGround 3.4 m, PodGround 1.2 m wide): on bumpy own ground part of
// it was buried or floated, and its colour did not match the paint round it. After a base is placed or moved (and with the Inspector button):
//   1 the ground under it is levelled to the spot's height, with a soft slope out to 1.5 m past the patch
//   2 the Base look is the one whose patch colour is closest to the paint round it (not when you chose the look yourself)
//   3 a soft ring under the patch's edge is painted with the layer closest to the patch's colour, fading outwards
// One Undo step. Only on maps with their own ground (a game map's ground stays Nintendo's).
import { S, on, emit, markDirty, pushUndo } from './state.js';
import { h, log, button } from './util.js';

let C;
const SPOT = /\/G(OnyonCamp|PodCamp)(\w*)\./;
const R_ONION = 170, R_POD = 60;           // cm: half the ground patch (SM_stg_CampGround0x 339 cm, SM_stg_PodGround0x 120 cm)
const sstep = (t) => { t = Math.max(0, Math.min(1, t)); return t * t * (3 - 2 * t); };
const hex = (c) => [parseInt(c.slice(1, 3), 16), parseInt(c.slice(3, 5), 16), parseInt(c.slice(5, 7), 16)];
const d3 = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

export function initBasePad(ctx) {
  C = ctx;
  on('bases-moved', (list) => { if (auto() && (list || []).some((e) => SPOT.test(e.cls || ''))) setTimeout(() => blendBase(list, true), 0); });
}
const auto = () => ((S.project && S.project.settings) || {}).basePadAuto !== false;
const ownGround = () => !!(S.terrain && S.project && !(S.project.terrain || {}).hidden && S.terrain.h);

let campLooks = null, matColors = {};
async function looks() {
  if (!campLooks) campLooks = await fetch('/api/natural-paint/camp-looks').then((x) => x.json()).catch(() => ({}));
  return campLooks;
}
async function layerColors() {
  const L = S.project.layers || [], want = L.map((l) => l.gameMaterial).filter((m) => m && !matColors[m]);
  if (want.length) Object.assign(matColors, await fetch('/api/natural-paint/colors', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ mats: want }) }).then((x) => x.json()).catch(() => ({})));
  return L.map((l) => hex((l.gameMaterial && matColors[l.gameMaterial]) || l.color || '#7a5c3b'));
}

// the spots of a base: the ones in the list + the landing spots within 4 m of them (one base = pod spot + Onion spot)
function spotsOf(list) {
  const E = S.project.entities || [], out = new Set(list.filter((e) => SPOT.test(e.cls || '')));
  for (const s of [...out]) for (const e of E) if (SPOT.test(e.cls || '') && Math.hypot(e.pos[0] - s.pos[0], e.pos[1] - s.pos[1]) < 400) out.add(e);
  return [...out];
}
const radius = (e) => (/OnyonCamp/.test(e.cls) ? R_ONION : R_POD);
const isCave = (e) => /Cave\d/.test(e.cls || '');

function avgColor(T, cols, at, r0, r1) {
  const n = T.n, c = T.cell, [x, y] = at, acc = [0, 0, 0]; let w = 0;
  const i0 = Math.max(0, Math.floor((y - r1 - T.origin[1]) / c)), i1 = Math.min(n - 1, Math.ceil((y + r1 - T.origin[1]) / c));
  const j0 = Math.max(0, Math.floor((x - r1 - T.origin[0]) / c)), j1 = Math.min(n - 1, Math.ceil((x + r1 - T.origin[0]) / c));
  for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
    const d = Math.hypot(T.origin[0] + j * c - x, T.origin[1] + i * c - y); if (d < r0 || d > r1) continue;
    const id = i * n + j; if (T.holes && T.holes[id]) continue;
    for (let l = 0; l < 8; l++) { const v = (l < 4 ? T.splat[0] : T.splat[1])[id * 4 + (l & 3)] / 255; if (!v) continue; for (let k = 0; k < 3; k++) acc[k] += v * cols[l][k]; w += v; }
  }
  return w ? acc.map((v) => v / w) : null;
}

// levels the ground under the spots and paints the ring; returns the changed rectangle
function shapeGround(T, spots, ringLayer) {
  const n = T.n, c = T.cell; let rect = null;
  for (const e of spots) {
    const R = radius(e), inner = R + 30, outer = R + 180, [x, y, z] = e.pos;
    const i0 = Math.max(0, Math.floor((y - outer - T.origin[1]) / c)), i1 = Math.min(n - 1, Math.ceil((y + outer - T.origin[1]) / c));
    const j0 = Math.max(0, Math.floor((x - outer - T.origin[0]) / c)), j1 = Math.min(n - 1, Math.ceil((x + outer - T.origin[0]) / c));
    rect = rect ? [Math.min(rect[0], i0), Math.max(rect[1], i1), Math.min(rect[2], j0), Math.max(rect[3], j1)] : [i0, i1, j0, j1];
    for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
      const id = i * n + j; if (T.holes && T.holes[id]) continue;
      const d = Math.hypot(T.origin[0] + j * c - x, T.origin[1] + i * c - y); if (d > outer) continue;
      const t = d <= inner ? 0 : sstep((d - inner) / (outer - inner));
      T.h[id] = z + (T.h[id] - z) * t;
      if (d <= inner && T.offx) { T.offx[id] = 0; T.offy[id] = 0; }
      if (ringLayer >= 0 && T.splat) {                                    // the ring under the patch's edge, fading outwards
        const a = d < R - 50 ? 0.0 : d <= R + 20 ? 1 : 1 - sstep((d - R - 20) / 130);
        if (a <= 0) continue;
        const out = new Array(8); let tot = 0;
        for (let l = 0; l < 8; l++) { const old = (l < 4 ? T.splat[0] : T.splat[1])[id * 4 + (l & 3)] / 255; out[l] = old * (1 - a) + (l === ringLayer ? a : 0); tot += out[l]; }
        let sum = 0, big = 0;
        for (let l = 0; l < 8; l++) { out[l] = Math.round(out[l] / (tot || 1) * 255); sum += out[l]; if (out[l] > out[big]) big = l; }
        out[big] += 255 - sum;
        for (let l = 0; l < 8; l++) (l < 4 ? T.splat[0] : T.splat[1])[id * 4 + (l & 3)] = out[l];
      }
    }
  }
  return rect;
}

export async function blendBase(list, automatic = false) {
  if (!ownGround()) { if (!automatic) log('This map uses the game\'s own ground: the landing spot already sits on Nintendo\'s ground (convert the ground in the Terrain tab to shape it).', 'warn'); return false; }
  const spots = spotsOf(list); if (!spots.length) return false;
  const T = S.terrain, n = T.n;
  const cols = await layerColors(), L = await looks();
  const onion = spots.find((e) => /OnyonCamp/.test(e.cls)) || spots[0];
  // 2 the look: the patch colour closest to the paint round the base (only overworld looks; never over a look chosen by hand)
  let look = (SPOT.exec(onion.cls) || [])[2] || '';
  const hand = spots.some((e) => e.props && e.props._lookByHand), cave = spots.some(isCave);
  const around = avgColor(T, cols, onion.pos, radius(onion) + 60, radius(onion) + 320);
  const swaps = [];
  if (!cave && !hand && around && Object.keys(L).length && C && C.swapBaseLook) {
    let best = look, bd = Infinity;
    for (const [suf, col] of Object.entries(L)) { const dd = d3(hex(col), around); if (dd < bd && C.baseLookExists(spots, suf)) { bd = dd; best = suf; } }
    if (best !== look) { swaps.push(...C.swapBaseLook(spots, best)); look = best; }
  }
  // 3 the ring: the layer closest to the patch's colour
  let ring = -1;
  if (!cave && L[look]) { let bd = Infinity; const want = hex(L[look]); cols.forEach((cl, l) => { const dd = d3(cl, want); if (dd < bd) { bd = dd; ring = l; } }); }
  const oldH = T.h.slice(), oldS = T.splat ? [T.splat[0].slice(), T.splat[1].slice()] : null, oldO = T.offx ? [T.offx.slice(), T.offy.slice()] : null;
  const rect = shapeGround(T, spots, ring);
  const newH = T.h.slice(), newS = T.splat ? [T.splat[0].slice(), T.splat[1].slice()] : null, newO = T.offx ? [T.offx.slice(), T.offy.slice()] : null;
  const put = (H, Sp, O) => {
    T.h.set(H); if (Sp) { T.splat[0].set(Sp[0]); T.splat[1].set(Sp[1]); } if (O) { T.offx.set(O[0]); T.offy.set(O[1]); }
    if (rect && C && C.tv) C.tv.updateRect(rect[0], rect[1], rect[2], rect[3], true);
    markDirty('height'); markDirty('splat'); emit('terrain-changed');
  };
  put(newH, newS, newO);
  const undoLook = () => { if (swaps.length && C) C.unswapBaseLook(swaps); }, redoLook = () => { if (swaps.length && C) C.swapBaseLook(spots, look); };
  pushUndo({ label: 'blend the landing spot', undo: () => { put(oldH, oldS, oldO); undoLook(); }, redo: () => { put(newH, newS, newO); redoLook(); } });
  const lname = { '': 'overworld', '01': 'overworld 2', '02': 'overworld 3', '03': 'overworld 4', '04': 'overworld 5', Simple: 'simple' }[look] || look;
  log('Landing spot blended in: ground levelled under it' + (swaps.length ? ', Base look ' + lname + ' (closest to the ground round it)' : '') + (ring >= 0 ? ', soft ring of "' + ((S.project.layers[ring] || {}).name || 'layer ' + (ring + 1)) + '" under its edge' : '') + '. Undo takes it back.', 'ok');
  emit('entity-edited');
  return true;
}

// the Inspector row on a landing spot
export function blendRow(e) {
  if (!SPOT.test(e.cls || '') || !ownGround()) return null;
  return h('div', {}, button('Blend into the ground', () => blendBase([e]), 'mini'),
    h('div', { class: 'hint' }, 'Levels the ground under the landing spot, picks the Base look that matches the ground round it and paints a soft ring under its edge. Happens by itself when you place or move a base.'));
}
