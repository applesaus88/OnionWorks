// S148 a colour legend in the view while a ground overlay is on (slope, walk, height, collision, nav, lod, tags): what each colour of the
// ground means, the same colours terrainview._color draws; 'Normal colours' goes back to the painted ground. Own maps only (a game map has
// no ground of ours to colour).
import { S, on, emit } from './state.js';
import { h } from './util.js';
import { WALK_COLORS, TAG_COLORS, TAG_NAMES } from './terrainview.js';

const TITLE = { slope: 'How steep', walk: 'Where Pikmin can walk', height: 'How high', collision: 'What the game walks on', nav: 'Pikmin floor', lod: 'Detail by distance', tags: 'Ground type' };
const WALK_NAMES = ['Walkable', 'Too steep', 'A step (too high to walk up)', 'Too narrow', 'Water', 'Hole', 'Cannot be reached from the start'];
const rgb = (r, g, b) => 'rgb(' + [r, g, b].map((v) => Math.round(Math.max(0, Math.min(1, v)) * 255)).join(',') + ')';
const slopeCol = (deg) => { const t = Math.min(deg / 60, 1); return rgb(t < 0.5 ? t * 2 : 1, t < 0.5 ? 1 : 1 - (t - 0.5) * 2, 0.15); };
const heightCol = (t) => rgb(t * 2, (1 - Math.abs(t - 0.5) * 2) * 0.9, 1 - t * 2);

let isEdit = () => false;
export function initOverlayLegend(opts = {}) {
  if (opts.isEditMap) isEdit = opts.isEditMap;
  on('overlay', overlayLegend); on('analysis', overlayLegend); on('project-opened', overlayLegend);
}
// the rows: [css colour, name]
export function legendRows(mode) {
  const T = S.terrain;
  if (mode === 'slope') return [0, 15, 30, 45, 60].map((d) => [slopeCol(d), d === 60 ? '60° and steeper' : d + '°' + (d === 0 ? ' (flat)' : '')]);
  if (mode === 'walk') {
    if (!(S.analysis && T && S.analysis.cls.length === T.n * T.n)) return [['transparent', 'Not checked yet: Check tab > Check the ground']];
    const have = new Set(S.analysis.cls);
    return WALK_COLORS.map((c, k) => [c, WALK_NAMES[k]]).filter((r, k) => have.has(k));
  }
  if (mode === 'height') {
    const z0 = (S.project.terrain || {}).zmin ?? -2000, z1 = (S.project.terrain || {}).zmax ?? 6000, m = (t) => ((z0 + (z1 - z0) * t) / 100).toFixed(0) + ' m';
    return [[heightCol(1), m(1) + ' and higher'], [heightCol(0.75), m(0.75)], [heightCol(0.5), m(0.5)], [heightCol(0.25), m(0.25)], [heightCol(0), m(0) + ' and lower']];
  }
  if (mode === 'collision') return [[rgb(0.25, 0.75, 0.35), 'Floor (walk on it)'], [rgb(0.9, 0.25, 0.2), 'Wall (55° and steeper)'], [rgb(0.05, 0.05, 0.05), 'Hole (nothing to stand on)']];
  if (mode === 'nav') return [[rgb(0.2, 0.47, 0.85), 'Pikmin can go here'], [rgb(0.12, 0.12, 0.12), 'Pikmin cannot go here'], [rgb(0.88, 0.22, 0.22), 'No Pikmin floor (painted: Terrain > Ground > No Pikmin floor)']];
  if (mode === 'lod') return [['#3fbf4a', 'Near the Captain start: most detail'], ['#b7d93a', 'A bit further'], ['#e0a02d', 'Far'], ['#d9503f', 'Farthest: least detail'], ['#ffffff', 'Lines: map blocks']];
  if (mode === 'tags') {
    if (!T || !T.tags) return [];
    const have = new Set(T.tags);
    return TAG_NAMES.map((n, k) => [TAG_COLORS[k], k ? n : 'None']).filter((r, k) => have.has(k));
  }
  return [];
}
export function overlayLegend() {
  let box = document.getElementById('ovlegend');
  const mode = S.overlay || 'material';
  if (!S.project || !S.terrain || isEdit() || mode === 'material' || !TITLE[mode]) { if (box) box.remove(); return; }
  if (!box) { box = h('div', { id: 'ovlegend' }); (document.getElementById('center') || document.body).append(box); }
  box.replaceChildren(h('div', { class: 'ol-head' }, TITLE[mode], h('span', { class: 'ol-x', title: 'Back to the painted ground (View > Overlay: material)', onclick: () => { S.overlay = 'material'; emit('overlay'); } }, 'Normal colours ✕')),
    ...legendRows(mode).map(([c, name]) => h('div', { class: 'ol-row' }, h('span', { class: 'ol-sw', style: { background: c } }), h('span', {}, name))));
}
