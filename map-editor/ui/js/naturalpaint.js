// Paint like Nintendo - the panel and the run (maths: naturalpaint_math.js, palettes of Nintendo's own ground materials: backend/naturalpaint.py).
// One click sets the 8 ground layers to one area's ground materials (soil x3, grass, damp, path, pebbles, cliff) and paints the whole map, or
// the inside of a drawn area, by its shape + a seeded pattern. One Undo step (layers + paint).
import { S, emit, markDirty, pushUndo } from './state.js';
import { h, log, button, select, slider, numfield, section } from './util.js';
import * as NP from './naturalpaint_math.js';
import * as Q from './quickshapes_math.js';

let C;
export function initNaturalPaint(ctx) { C = ctx; }

export const STYLES = [['Area001', 'Sun-Speckled Terrace (garden soil)'], ['Area002', 'Blossoming Arcadia (park)'], ['Area003', 'Serene Shores (beach sand)'],
  ['Area004', "Hero's Hideaway (snow)"], ['Area006', "Giant's Hearth (autumn)"], ['Area500', 'Rescue Command Post']];
function guessStyle() {
  const m = /Area\d{3}/.exec((S.project && (S.project.baseMap || (S.project.slot || {}).map)) || '');
  return m && STYLES.some(([a]) => a === m[0]) ? m[0] : 'Area001';
}
export const settings = () => ((S.project.settings ||= {}).naturalPaint ||= { area: guessStyle(), seed: 1, patch: 6, grass: 0.5, paths: 0.6, damp: 0.6 });

const START = /\/G(PodCamp\w*|OnyonCamp\w*|Pod|DungeonExit)\./;
const TARGET = /\/G(DownPortal|ExtraCavePortal|MadoriRuins|DungeonExit)\.|Gate|Otakara/;
function keyPoints() {
  const E = S.project.entities || [];
  const starts = E.filter((e) => START.test(e.cls || '') || e.marker === 'player_start').map((e) => [e.pos[0], e.pos[1]]);
  const targets = E.filter((e) => e.category === 'Treasure' || TARGET.test(e.cls || '')).map((e) => [e.pos[0], e.pos[1]]).slice(0, 40);
  return { starts, targets };
}

const cache = {};
async function palette(area) {
  if (cache[area]) return cache[area];
  const r = await fetch('/api/natural-paint/palette?area=' + encodeURIComponent(area)).then((x) => x.json());
  if (r.error) throw new Error(r.error);
  return (cache[area] = r);
}

// the whole map (poly = null) or the inside of an outline [[x, y] ...]
export async function run(poly = null) {
  const T = S.terrain; if (!T || !T.splat) { log('this map has no ground of its own to paint', 'warn'); return 0; }
  const st = settings();
  let pal;
  try { pal = await palette(st.area); } catch (e) { log('Paint like Nintendo: ' + e.message, 'err'); return 0; }
  const n = T.n;
  let rect = null, mask = null;
  if (poly) {
    const xs = poly.map((p) => p[0]), ys = poly.map((p) => p[1]), m = 300;
    rect = [Math.max(0, Math.floor((Math.min(...ys) - m - T.origin[1]) / T.cell)), Math.min(n - 1, Math.ceil((Math.max(...ys) + m - T.origin[1]) / T.cell)),
      Math.max(0, Math.floor((Math.min(...xs) - m - T.origin[0]) / T.cell)), Math.min(n - 1, Math.ceil((Math.max(...xs) + m - T.origin[0]) / T.cell))];
    mask = new Float32Array(n * n);
    for (let i = rect[0]; i <= rect[1]; i++) for (let j = rect[2]; j <= rect[3]; j++) {
      const s = Q.shapeDistance({ kind: 'area', poly }, T.origin[0] + j * T.cell, T.origin[1] + i * T.cell);
      mask[i * n + j] = s <= 0 ? 1 : s < 150 ? 1 - s / 150 : 0;
    }
  }
  const oldLayers = JSON.parse(JSON.stringify(S.project.layers || []));
  const newLayers = pal.layers.map((l, i) => Object.assign({}, oldLayers[i] || {}, { name: l.name, material: l.material, tag: l.tag, color: l.color, gameMaterial: l.gameMaterial }));
  const oldSplat = [T.splat[0].slice(), T.splat[1].slice()];
  const kp = keyPoints();
  const r = NP.naturalPaint(T, Object.assign({}, st, kp, { mask, rect }));
  const newSplat = [T.splat[0].slice(), T.splat[1].slice()];
  const use = (layers, sp) => {
    S.project.layers = JSON.parse(JSON.stringify(layers));
    T.splat[0].set(sp[0]); T.splat[1].set(sp[1]);
    if (C && C.tv) { C.tv._layerKey = null; C.tv._loadLayerTextures(); C.tv.updateRect(0, n - 1, 0, n - 1, true); }
    markDirty('json'); markDirty('splat'); emit('terrain-changed'); emit('layers-changed');
  };
  use(newLayers, newSplat);
  pushUndo({ label: 'paint like Nintendo', undo: () => use(oldLayers, oldSplat), redo: () => use(newLayers, newSplat) });
  log('Painted like ' + pal.label + ': ' + r.changed + ' paint values' + (r.targets ? ', ' + r.paths + ' of ' + r.targets + ' worn paths from the base' : kp.starts.length ? '' : ' (no base placed: no worn paths)') + '. Undo takes it all back.', 'ok');
  return r.changed;
}

export function block(rerender, startArea) {
  const st = settings(), save = () => markDirty('json');
  return [section('Paint like Nintendo'),
    h('div', { class: 'hint keep' }, 'Uses one area\'s own ground materials: three soil tones in big soft patches, grass on open flat ground, damp soil in hollows and near water, pebbles at the foot of cliffs, worn paths from the base to the treasures, gates and exits, and the cliff material on steep faces. It sets your 8 ground layers to them.'),
    select('Style', STYLES.map(([v, l]) => ({ value: v, label: l })), st.area, (v) => { st.area = v; save(); }),
    numfield('Pattern number', st.seed, (v) => { st.seed = Math.max(1, Math.round(v) || 1); save(); }, { step: 1, min: 1 }),
    slider('Patch size', st.patch, 2, 15, 0.5, (v) => { st.patch = v; save(); }, (v) => (+v).toFixed(1) + ' m'),
    slider('Grass', Math.round(st.grass * 100), 0, 100, 1, (v) => { st.grass = v / 100; save(); }, (v) => v + ' %'),
    slider('Worn paths', Math.round(st.paths * 100), 0, 100, 1, (v) => { st.paths = v / 100; save(); }, (v) => v + ' %'),
    slider('Damp hollows', Math.round(st.damp * 100), 0, 100, 1, (v) => { st.damp = v / 100; save(); }, (v) => v + ' %'),
    h('div', { class: 'row' },
      button('Paint the whole map', () => run(), 'mini primary'),
      button('New pattern', () => { st.seed = 1 + Math.floor(Math.random() * 99999); save(); if (rerender) rerender(); run(); }, 'mini'),
      button('Inside an area…', () => { if (startArea) startArea(); }, 'mini')),
    h('div', { class: 'hint keep' }, 'One Undo step. New pattern paints again with another pattern number.')];
}
