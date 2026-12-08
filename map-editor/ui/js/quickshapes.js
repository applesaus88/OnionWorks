// Quick shapes + smooth maker (S99, user 2026-10-24: "for the terrain can you let me place some basic shapes and stuff to quick and easy build
// things or maybe a smooth maker? Now only the AI can do this fast but not humans"). Terrain tab > Quick shapes:
//   - one click (or click and drag to size): hill, plateau, pit, crater, flat pad, terraced hill, pond, dunes
//   - click the start, then the end (or drag): ramp, path, ridge / wall, trench / river bed, stairs; Line: curvy (S109) = click as many points as
//     you like, Enter finishes - a smooth curve through them (winding paths, rivers, walls, ramps)
//   - draw an area (click its corners): plateau, pit, flat ground, pond, water, smooth, walkable - what the map generators do with outlines
//   - smooth maker: smooth the whole map, soften steep edges, make every slope walkable, remove spikes
//   - copy and paste (S105): Draw an area > Copy, then Paste follows the mouse - turned (R), mirrored (M), sized ([ ]), raised
// A live outline shows where the shape lands; every shape is one undo step. The maths is in quickshapes_math.js.
import * as THREE from 'three';
import { S, on, emit, markDirty, pushUndo, undo, undoTop, mergeUndo } from './state.js';
import { h, log, button, select, checkbox, slider, section, promptBox, confirmBox } from './util.js';
import * as NPUI from './naturalpaint.js';
import { U2V } from './viewport.js';
import { replaceHeight } from './brushes.js';
import * as Q from './quickshapes_math.js';
import * as AP from './autopaint_math.js';

let C = null;
export function initQuickShapes(ctx) { C = ctx; }

export const qs = () => (S.qs ||= { kind: 'hill', action: 'plateau', width: 800, length: 0, height: 300, turn: 0, outline: 'round', sides: 'walkable', soft: 300, steps: 4, water: false, blur: 150, exact: false, top: 300 });
let pts = [], drag = null, hover = null, onRedraw = null;
// the shape just placed stays 'live': changing a setting in the panel changes it (undo + place again with the new setting) until something else happens
let last = null, adjTimer = 0;
const live = () => !!last && undoTop() === last.cmd && qs().kind === last.kind && (last.kind !== 'area' || qs().action === last.action);
export function setRedraw(fn) { onRedraw = fn; }
const redraw = () => onRedraw && onRedraw();
const hintOnly = () => { const el = document.querySelector('#rightbody .qs-next'); if (el) el.textContent = nextStep(qs()); if (C && C.toolHint) C.toolHint(); };

const POINT = [['hill', 'Hill', 'A round hill'], ['plateau', 'Plateau', 'A flat top at one height with sides around it'], ['pit', 'Pit', 'A flat-bottomed hole'],
  ['crater', 'Crater', 'A bowl with a raised rim'], ['pad', 'Flat pad', 'Flattens a spot to the height where you click'], ['terraced', 'Terraced hill', 'A hill made of flat steps'],
  ['pond', 'Pond', 'A hole filled with water'], ['dunes', 'Dunes', 'Rolling sand dunes'], ['spiral', 'Spiral ramp', 'A tower with a ramp winding up round it'], ['mesa', 'Plateau + ramp', 'A plateau with a ramp up to it (Pikmin can walk it)']];
const LINE = [['ramp', 'Ramp', 'A straight slope from where you start to where you end'], ['path', 'Path', 'A smooth road that follows the ground'],
  ['ridge', 'Ridge / wall', 'A raised line'], ['trench', 'Trench / river', 'A lowered line (tick Fill with water for a river)'], ['stairs', 'Stairs', 'Flat steps from where you start to where you end'],
  ['ledge', 'Bag ledge', 'A straight steep cut: the line is the edge, the ground on one side is cut to a flat floor the right height below it (for a paper bag to fall off)']];
const AREA = [['plateau', 'Plateau'], ['pit', 'Pit'], ['flat', 'Flat'], ['pond', 'Pond'], ['water', 'Water'], ['smooth', 'Smooth'], ['walkable', 'Walkable'], ['paint', 'Auto paint'], ['copy', 'Copy'], ['raise', 'Raise'], ['lower', 'Lower'], ['rough', 'Roughen'], ['layer', 'Paint'], ['restore', 'Restore'], ['wall', 'Wall around']];
// little side-view pictures on the buttons (sand = the shape, blue = water)
const ICON = {
  hill: 'M2 17 C12 17 13 4 20 4 C27 4 28 17 38 17Z', plateau: 'M2 17 L10 17 L15 6 L25 6 L30 17 L38 17Z', pit: 'M2 8 L10 8 L15 16 L25 16 L30 8 L38 8 L38 18 L2 18Z',
  crater: 'M2 14 C7 14 8 5 11 5 C14 5 14 15 20 15 C26 15 26 5 29 5 C32 5 33 14 38 14 L38 18 L2 18Z', pad: 'M2 14 L8 9 L32 9 L38 5 L38 18 L2 18Z',
  terraced: 'M2 17 L8 17 L8 13 L13 13 L13 9 L17 9 L17 5 L23 5 L23 9 L27 9 L27 13 L32 13 L32 17 L38 17Z', pond: 'M2 8 L10 8 L15 16 L25 16 L30 8 L38 8 L38 18 L2 18Z',
  dunes: 'M2 15 C6 9 9 9 12 15 C16 7 20 7 24 15 C27 10 31 10 34 15 L38 15 L38 18 L2 18Z', ramp: 'M2 17 L32 5 L38 5 L38 18 L2 18Z',
  path: 'M2 12 C10 6 14 16 20 12 C26 8 30 14 38 10 L38 18 L2 18Z', ridge: 'M2 17 L14 17 L17 5 L23 5 L26 17 L38 17Z', trench: 'M2 7 L14 7 L17 16 L23 16 L26 7 L38 7 L38 18 L2 18Z',
  area: 'M3 15 L9 5 L20 8 L31 3 L37 12 L26 16 L13 13Z',
};
const WATER = { pond: 'M15 11 L25 11 L25 16 L15 16Z', trench: 'M17 11 L23 11 L23 16 L17 16Z' };
ICON.mesa = 'M2 17 L22 17 L22 6 L34 6 L38 17Z M2 17 L22 6 L22 17Z';
ICON.ledge = 'M2 6 L19 6 L21 15 L38 15 L38 18 L2 18Z';
ICON.stairs = 'M2 17 L2 15 L9 15 L9 12 L16 12 L16 9 L23 9 L23 6 L30 6 L30 3 L38 3 L38 18 L2 18Z';
ICON.spiral = 'M8 17 L8 4 L32 4 L32 17Z M3 17 L8 13 L8 17Z M32 9 L37 6 L37 17 L32 17Z';
ICON.paint = 'M2 17 C8 15 12 9 20 8 C28 7 32 13 38 15 L38 18 L2 18Z';
ICON.copy = 'M4 17 C8 17 9 9 13 9 C17 9 18 17 21 17Z M19 17 C23 17 24 6 28 6 C32 6 33 17 37 17Z';
ICON.stamp = 'M2 17 C8 17 10 6 15 6 C20 6 21 13 24 13 C27 13 29 9 32 9 C35 9 36 17 38 17Z';
function icon(kind) {
  const sp = document.createElement('span'); sp.className = 'qs-ico';
  sp.innerHTML = '<svg viewBox="0 0 40 20" width="40" height="20"><path d="' + (ICON[kind] || ICON.area) + '" fill="#d8b878" stroke="#8a6a3a" stroke-width="1"/>' +
    (WATER[kind] ? '<path d="' + WATER[kind] + '" fill="#4a90d9"/>' : '') + '</svg>';
  return sp;
}
const NAME = Object.fromEntries([...POINT, ...LINE, ['stamp', 'Paste']].map(([k, l]) => [k, l]));
const maxSlope = () => ((S.project.settings || {}).agentParams || {}).max_slope_deg || 30;
const m = (cm) => (Math.round(cm) / 100).toFixed(cm % 100 ? 1 : 0) + ' m';

// the settings a shape uses
const usesHeight = (q) => (q.kind === 'area' ? ['plateau', 'pit', 'pond', 'raise', 'lower', 'wall'].includes(q.action) : !['pad', 'ramp', 'path', 'stairs', 'ledge'].includes(q.kind));
// S102: paint the top / the sides of a shape with one of the map's ground layers
const usesPaint = (q) => q.kind !== 'stamp' && !(q.kind === 'area' && ['water', 'smooth', 'walkable', 'paint', 'natural', 'copy', 'rough', 'restore'].includes(q.action));
const usesSides = (q) => (q.kind === 'area' ? ['plateau', 'pit', 'flat', 'pond', 'wall'].includes(q.action) : ['plateau', 'pit', 'pad', 'pond', 'ramp', 'path', 'ridge', 'trench', 'terraced', 'stairs', 'spiral', 'mesa'].includes(q.kind));
const usesSize = (q) => q.kind !== 'area' && q.kind !== 'ledge';
// 'exactly at' a height (line up plateaus / pits / flat pads anywhere) instead of 'above where you click'
const usesExact = (q) => (q.kind === 'area' ? ['plateau', 'pit', 'flat', 'pond'].includes(q.action) : ['plateau', 'pit', 'pad', 'pond'].includes(q.kind));
const usesLength = (q) => Q.shapeClass(q.kind) === 'point' && q.kind !== 'spiral' && q.kind !== 'stamp' && q.kind !== 'mesa';
const heightLabel = (q) => {
  const k = q.kind === 'area' ? q.action : q.kind;
  if (k === 'raise') return 'Raise by'; if (k === 'lower') return 'Lower by';
  return ['pit', 'pond', 'trench'].includes(k) ? 'Depth' : k === 'crater' ? 'Rim height' : k === 'dunes' ? 'Dune height' : k === 'spiral' ? 'Tower height' : 'Height';
};

export function spec(extra = {}) {
  const q = qs();
  return Object.assign({ kind: q.kind, action: q.action, width: q.width, length: q.length > 0 ? q.length : 0, height: q.height, turn: q.turn, outline: q.outline,
    sides: q.sides, soft: q.soft, steps: q.steps, water: q.water, blur: q.blur, maxSlopeDeg: maxSlope(), absTop: usesExact(q) && q.exact ? q.top : null, rampWidth: q.rampWidth ?? 250, spiralTurns: q.spiralTurns ?? 0.85, bumpSize: q.bumpSize ?? 300, bumpHeight: q.bumpHeight ?? 50 },
    q.kind === 'spiral' ? { outline: 'round', length: 0 } : {},
    q.kind === 'mesa' ? { outline: 'square', length: 0 } : {},
    q.kind === 'area' && q.action === 'restore' ? { orig: origFor() } : {},
    q.kind === 'area' && q.action === 'wall' ? { width: q.wallWidth ?? 150, gap: q.wallGap ?? 400 } : {},
    q.kind === 'ledge' ? { drop: q.ledgeDrop ?? 61, low: q.ledgeLow ?? 400, topW: q.ledgeTop ?? 320, flatTop: q.ledgeFlatTop ?? true, blend: q.ledgeBlend ?? 100, flip: !!q.ledgeFlip } : {},
    q.kind === 'stamp' ? { clip: S.qsClip, mirror: !!q.mirror, scale: q.stampScale ?? 1, raise: q.raise ?? 0, heightScale: q.heightScale ?? 1, keepHeight: !!q.keepHeight,
      border: q.border ?? 100, paint: q.pastePaint ?? true, water: q.pasteWater ?? true, withObjects: q.pasteObjects ?? true } : {}, extra);
}

function describe(q) {
  if (q.kind === 'stamp') {
    const c = S.qsClip; if (!c) return 'Nothing copied yet: Draw an area > Copy first.';
    const k = q.stampScale ?? 1, up = q.raise ?? 0;
    return 'Paste ' + (c.name ? '"' + c.name + '"' : 'the copied ground') + ' (' + m(c.size[0] * k) + ' x ' + m(c.size[1] * k) + ')' + (q.turn ? ', turned ' + q.turn + '°' : '') + (q.mirror ? ', mirrored' : '') +
      ((q.heightScale ?? 1) !== 1 ? ', ' + (q.heightScale ?? 1) + 'x as high' : '') + (q.keepHeight ? ', at the height it was copied' : ', on the ground where you click') +
      (up ? (up > 0 ? ', ' + m(up) + ' higher' : ', ' + m(-up) + ' lower') : '') + ((c.objs || []).length && (q.pasteObjects ?? true) ? ', with the ' + c.objs.length + ' object(s) on it' : '') + '.';
  }
  const k = q.kind === 'area' ? q.action : q.kind, sides = q.sides === 'walkable' ? 'sides as steep as Pikmin can walk (' + maxSlope() + '°)' : q.sides === 'steep' ? 'cliff sides' : 'soft sides ' + m(q.soft) + ' wide';
  const size = q.kind === 'area' ? 'the outline you draw' : Q.shapeClass(q.kind) === 'line' ? m(q.width) + ' wide' : m(q.width) + (q.length > 0 ? ' x ' + m(q.length) : ' wide');
  if (usesExact(q) && q.exact) {
    const at = 'exactly ' + (q.top / 100).toFixed(2) + ' m high';
    if (k === 'plateau' || k === 'flat' || k === 'pad') return (k === 'plateau' ? 'Plateau' : 'Flat ground') + ' (' + size + ') with its top ' + at + ', ' + sides + '.';
    if (k === 'pit' || k === 'pond') return (k === 'pit' ? 'Pit' : 'Pond') + ' (' + size + ') with its bottom ' + at + (k === 'pond' ? ', filled with water' : '') + ', ' + sides + '.';
  }
  switch (k) {
    case 'hill': return 'Hill, ' + size + ', ' + m(q.height) + ' high.';
    case 'plateau': return 'Plateau: flat top (' + size + ') ' + m(q.height) + ' above where you click, ' + sides + '.';
    case 'pit': return 'Pit: flat bottom (' + size + ') ' + m(q.height) + ' deep, ' + sides + '.';
    case 'pond': return 'Pond: ' + size + ', ' + m(q.height) + ' deep, filled with water, ' + sides + '.';
    case 'crater': return 'Crater, ' + size + ': a bowl with a rim ' + m(q.height) + ' high.';
    case 'pad': case 'flat': return 'Flat ground (' + size + ') at the height where you click' + (q.kind === 'area' ? ' first' : '') + ', ' + sides + '.';
    case 'terraced': return 'Terraced hill, ' + size + ', ' + m(q.height) + ' high in ' + q.steps + ' steps.';
    case 'dunes': return 'Dunes over ' + size + ', up to ' + m(q.height) + ' high.';
    case 'spiral': return 'Spiral ramp: a tower ' + m(q.width) + ' wide and ' + m(q.height) + ' high, its ramp (' + m(q.rampWidth ?? 250) + ' wide) going ' + Math.round((q.spiralTurns ?? 0.85) * 100) + ' % of the way round, about ' + Q.spiralSlope(spec()).toFixed(0) + '° steep, ' + sides + '.';
    case 'mesa': return 'Plateau + ramp: a flat top ' + m(q.width) + ' wide, ' + m(q.height) + ' above where you click, with a ' + m(q.rampWidth ?? 250) + ' wide ramp down (Turn = which way it goes, R turns it), ' + sides + '.';
    case 'stairs': return 'Stairs, ' + size + ': ' + q.steps + ' flat steps from the height where you start to the height where you end, ' + sides + '.';
    case 'ramp': return 'Ramp, ' + size + ': from the height where you start to the height where you end, ' + sides + '.';
    case 'path': return 'Path, ' + size + ': follows the ground but smooths away its bumps, ' + sides + '.';
    case 'ridge': return 'Ridge / wall, ' + size + ', ' + m(q.height) + ' high, ' + sides + '.';
    case 'ledge': return 'Bag ledge: a straight edge where you click, the ground ' + ((q.ledgeFlip) ? 'to your left' : 'to your right') + ' cut ' + ((q.ledgeDrop ?? 61) / 100).toFixed(2) + ' m down to a flat floor ' + m(q.ledgeLow ?? 400) + ' deep' + ((q.ledgeFlatTop ?? true) ? ', the top flattened ' + m(q.ledgeTop ?? 320) + ' deep' : '') + '.';
    case 'trench': return 'Trench, ' + size + ', ' + m(q.height) + ' deep' + (q.water ? ', filled with water (a river)' : '') + ', ' + sides + '.';
    case 'water': return 'Water inside the outline (the ground stays as it is).';
    case 'smooth': return 'Smooths the ground inside the outline (soft border ' + m(q.soft) + ').';
    case 'walkable': return 'Eases every slope inside the outline that is too steep for Pikmin (' + maxSlope() + '°).';
    case 'paint': return 'Paints the ground inside the outline by the auto-paint rules (Terrain > Ground > Auto paint).';
    case 'natural': return 'Paints the ground inside the outline like Nintendo (Terrain > Ground > Paint like Nintendo).';
    case 'raise': return 'Raises everything inside the outline by ' + m(q.height) + ' (its bumps stay), the edge fading out over ' + m(q.soft) + '.';
    case 'lower': return 'Lowers everything inside the outline by ' + m(q.height) + ' (its bumps stay), the edge fading out over ' + m(q.soft) + '.';
    case 'rough': return 'Natural bumps inside the outline: up to ' + m(q.bumpHeight ?? 50) + ' high, about ' + m(q.bumpSize ?? 300) + ' apart, fading in over ' + m(q.soft) + ' from the edge.';
    case 'layer': return 'Paints everything inside the outline with ' + (((S.project.layers || [])[q.paintLayer ?? 0] || {}).name || 'layer ' + ((q.paintLayer ?? 0) + 1)) + ' (the ground keeps its shape).';
    case 'wall': return 'A wall along the outline you draw: ' + m(q.wallWidth ?? 150) + ' thick, ' + m(q.height) + ' high, ' + sides + ((q.wallGap ?? 400) > 0 ? ', with a ' + m(q.wallGap ?? 400) + ' way in in the middle of the first side (first corner to second)' : ', closed all round') + '.';
    case 'restore': return origFor() ? 'Puts the ground inside the outline back to how it was when the map was opened (heights, water, paint), the edge fading over ' + m(q.soft) + '. A magic eraser for old mistakes.' : 'The map size changed since it was opened: Restore can not be used now (open the map again).';
    case 'copy': return 'Copies the ground inside the outline (its shape, water and paint) - then click anywhere to paste it.';
  }
  return '';
}
function nextStep(q) {
  const cls = Q.shapeClass(q.kind);
  if (q.kind === 'stamp') return S.qsClip ? 'Click the ground to paste it (as often as you like). R turns it, M mirrors it, [ and ] change the size.' : 'Pick Draw an area > Copy and draw around the ground you want to copy.';
  if (cls === 'point') return 'Click the ground to place it, or click and drag to make it as big as you drag. [ and ] change the size, R turns it.';
  if (cls === 'line' && q.curvy) return pts.length ? pts.length + ' point(s). Click more points; press Enter (or click the last point again) to finish. Backspace removes the last one, Esc cancels.' : 'Click the points the ' + (NAME[q.kind] || 'line').toLowerCase() + ' goes through, one after the other, then press Enter.';
  if (cls === 'line') return pts.length ? 'Now click where it ends (Esc cancels).' : 'Click where it starts, then where it ends - or press, drag and let go.';
  return pts.length ? pts.length + ' corner(s). Click more corners; click the first corner again or press Enter to finish. Backspace removes the last one, Esc cancels.'
    : 'Click the corners of the area on the ground (3 or more), then click the first corner again or press Enter.';
}

// ------------------------------------------------------------------------------------------------------------------------- panel
export function panel(choose) {
  const q = qs(), out = [];
  const pick = (kind, action) => { q.kind = kind; if (action) q.action = action; pts = []; drag = null; last = null; drawPreview(); choose(); if (C.toolHint) C.toolHint(); };
  const grid = (items, isOn, onClick, pic = (k) => k) => h('div', { class: 'opgrid qs-grid' }, items.map(([k, l, tip]) => h('button', { class: 'tbtn' + (isOn(k) ? ' active' : ''), title: tip || '', onclick: () => onClick(k) }, icon(pic(k)), h('span', {}, l))));
  // S125: a flat (new) map offers the starting landscapes first
  const flatMap = (() => { const T = S.terrain; if (!T) return false; let lo = Infinity, hi = -Infinity; for (let k = 0; k < T.h.length; k++) { const v = T.h[k]; if (v < lo) lo = v; if (v > hi) hi = v; } return hi - lo < 1; })();
  if (flatMap) out.push(h('div', { class: 'hint keep' }, 'Your map is still flat: start from a ready landscape, or build it with the shapes below.'), ...landscapeBlock());
  out.push(section('Quick shapes'), h('div', { class: 'hint keep' }, 'Pick a shape, then click the ground. Every shape is one Undo step.'),
    h('div', { class: 'muted small' }, 'One click (or click and drag)'), grid(POINT, (k) => q.kind === k, (k) => pick(k)),
    h('div', { class: 'muted small' }, 'Click the start, then the end'), grid(LINE, (k) => q.kind === k, (k) => pick(k)),
    h('div', { class: 'muted small' }, 'Draw an area (click its corners), then it becomes'), grid(AREA, (k) => q.kind === 'area' && q.action === k, (k) => pick('area', k), (k) => ({ plateau: 'plateau', pit: 'pit', flat: 'pad', pond: 'pond', water: 'pond', smooth: 'dunes', walkable: 'ramp', paint: 'paint', copy: 'copy', raise: 'plateau', lower: 'pit', rough: 'dunes', layer: 'paint', restore: 'area', wall: 'ridge' }[k])));
  if (S.qsClip) out.push(h('div', { class: 'muted small' }, 'Paste what you copied (' + m(S.qsClip.size[0]) + ' x ' + m(S.qsClip.size[1]) + ')'), grid([['stamp', 'Paste', 'Paste the copied ground where you click']], (k) => q.kind === k, (k) => pick(k)),
    h('div', { class: 'row' }, button('Save this copy as a piece…', () => savePiece(), 'mini'), h('span', { class: 'muted small' }, 'to paste it in any map later')));
  out.push(...piecesList(choose));
  out.push(h('div', { class: 'qs-what' }, describe(q)), h('div', { class: 'hint keep qs-next' }, nextStep(q)));
  // settings
  const set = (k, v) => { q[k] = v; drawPreview(); const d = document.querySelector('#rightbody .qs-what'); if (d) d.textContent = describe(q); adjustLast(); };
  const opts = [section('Settings')];
  if (live()) opts.push(h('div', { class: 'qs-live row' }, h('span', { class: 'grow' }, 'Changing these settings changes the ' + (q.kind === 'area' ? 'area' : (NAME[q.kind] || q.kind).toLowerCase()) + ' you just placed.'),
    button('Done', () => { last = null; choose(); }, 'mini')));
  if (q.kind === 'stamp') {
    opts.push(slider('Size', (q.stampScale ?? 1) * 100, 25, 300, 5, (v) => set('stampScale', v / 100), (v) => v + ' %'),
      h('div', { class: 'row' }, slider('Turn', q.turn, -180, 180, 5, (v) => set('turn', v), (v) => v + '°'), button('+90°', () => { set('turn', ((q.turn + 90 + 540) % 360) - 180); choose(); }, 'mini')),
      checkbox('Mirror (flip left and right)', !!q.mirror, (v) => set('mirror', v)),
      select('Height', [{ value: 'click', label: 'stands on the ground where you click' }, { value: 'keep', label: 'exactly as high as where it was copied' }], q.keepHeight ? 'keep' : 'click', (v) => set('keepHeight', v === 'keep')),
      slider('Raise / lower', (q.raise ?? 0) / 100, -10, 10, 0.1, (v) => set('raise', v * 100), (v) => (+v > 0 ? '+' : '') + (+v).toFixed(1) + ' m'),
      slider('Hills and holes', (q.heightScale ?? 1) * 100, 0, 300, 10, (v) => set('heightScale', v / 100), (v) => v + ' % as high'),
      slider('Soft edge', (q.border ?? 100) / 100, 0, 5, 0.25, (v) => set('border', v * 100), (v) => (+v).toFixed(2) + ' m'),
      checkbox('Paste the ground paint', q.pastePaint ?? true, (v) => set('pastePaint', v)), checkbox('Paste the water', q.pasteWater ?? true, (v) => set('pasteWater', v)));
    if (S.qsClip && (S.qsClip.objs || []).length) opts.push(checkbox('Paste the objects on it (' + S.qsClip.objs.length + ')', q.pasteObjects ?? true, (v) => set('pasteObjects', v)));
    out.push(...opts, ...smoothMaker(), h('div', { class: 'hint keep', id: 'terra-read' }, 'Point at the ground: its height and slope show here.'));
    return out;
  }
  if (q.kind === 'area' && !['copy', 'wall'].includes(q.action)) opts.push(select('Corners', [{ value: 'sharp', label: 'sharp (straight sides)' }, { value: 'round', label: 'round (a smooth outline - natural ponds, lakes, hills)' }], q.roundArea ? 'round' : 'sharp', (v) => { set('roundArea', v === 'round'); choose(); }));
  if (q.kind === 'ledge') {
    q.curvy = false;
    const presets = [[61, 'Paper bag (0.61 m)'], [44, 'Small paper bag (0.44 m)']];   // the game's 30 bags: ledge = fall 107 / 90 cm - the bag stands 46 cm up
    opts.push(h('div', { class: 'row' }, ...presets.map(([v, l]) => button(l, () => { set('ledgeDrop', v); choose(); }, 'mini' + ((q.ledgeDrop ?? 61) === v ? ' primary' : '')))),
      slider('Drop (edge to floor)', (q.ledgeDrop ?? 61) / 100, 0.2, 5, 0.01, (v) => set('ledgeDrop', Math.round(v * 100)), (v) => (+v).toFixed(2) + ' m'),
      slider('Floor in front (deep)', (q.ledgeLow ?? 400) / 100, 1, 15, 0.25, (v) => set('ledgeLow', v * 100), (v) => (+v).toFixed(2) + ' m'),
      checkbox('Flatten the top for the bag', q.ledgeFlatTop ?? true, (v) => { set('ledgeFlatTop', v); choose(); }),
      ...((q.ledgeFlatTop ?? true) ? [slider('Flat top (deep)', (q.ledgeTop ?? 320) / 100, 0.5, 10, 0.25, (v) => set('ledgeTop', v * 100), (v) => (+v).toFixed(2) + ' m')] : []),
      slider('Blend into the ground', (q.ledgeBlend ?? 100) / 100, 0, 5, 0.25, (v) => set('ledgeBlend', v * 100), (v) => (+v ? (+v).toFixed(2) + ' m' : 'none (straight walls all round)')),
      checkbox('Cut the other side', !!q.ledgeFlip, (v) => set('ledgeFlip', v)),
      h('div', { class: 'hint keep' }, 'Click where the edge starts and where it ends. The ground to your right (going from the start to the end) is cut down - the outline shows it before you click. The game\'s paper bags stand at a ledge 0.61 m high, the small ones 0.44 m: put the bag on the top facing the edge, then "Fit it to the ledge" in its Inspector.'));
  }
  if (Q.shapeClass(q.kind) === 'line' && q.kind !== 'ledge') opts.push(select('Line', [{ value: 'straight', label: 'straight: click the start and the end' }, { value: 'curvy', label: 'curvy: click points, Enter to finish' }], q.curvy ? 'curvy' : 'straight', (v) => { q.curvy = v === 'curvy'; pts = []; drag = null; drawPreview(); choose(); hintOnly(); }));
  if (usesSize(q)) {
    opts.push(slider(Q.shapeClass(q.kind) === 'line' ? 'Width' : 'Size', q.width / 100, 1, 80, 0.5, (v) => set('width', v * 100), (v) => (+v).toFixed(1) + ' m'));
    if (usesLength(q)) {
      opts.push(slider('Length', (q.length || 0) / 100, 0, 80, 0.5, (v) => set('length', v * 100), (v) => (+v ? (+v).toFixed(1) + ' m' : 'same as size')),
        select('Outline', [{ value: 'round', label: 'round' }, { value: 'square', label: 'square' }], q.outline, (v) => set('outline', v)),
        slider('Turn', q.turn, -180, 180, 5, (v) => set('turn', v), (v) => v + '°'));
    }
  }
  if (usesExact(q)) {
    opts.push(select('Top height', [{ value: 'click', label: 'measured from where you click' }, { value: 'exact', label: 'exactly at a height' }], q.exact ? 'exact' : 'click', (v) => { set('exact', v === 'exact'); choose(); }));
    if (q.exact) opts.push(h('div', { class: 'row' }, h('label', {}, 'At (m)'), h('input', { type: 'number', step: 0.1, value: (q.top / 100).toFixed(2), style: { width: '80px' }, onchange: (ev) => set('top', +ev.target.value * 100) }),
      button('Take from the ground', () => { S.qsTakeTop = true; log('click the ground to take its height'); }, 'mini')));
  }
  if (usesHeight(q) && !(usesExact(q) && q.exact)) opts.push(slider(heightLabel(q), q.height / 100, 0.2, 20, 0.1, (v) => set('height', v * 100), (v) => (+v).toFixed(1) + ' m'));
  if (q.kind === 'terraced' || q.kind === 'stairs') opts.push(slider('Steps', q.steps, q.kind === 'stairs' ? 2 : 1, q.kind === 'stairs' ? 30 : 12, 1, (v) => set('steps', v)));
  if (q.kind === 'mesa') opts.push(slider('Ramp width', (q.rampWidth ?? 250) / 100, 1, 10, 0.25, (v) => set('rampWidth', v * 100), (v) => (+v).toFixed(2) + ' m'),
    slider('Ramp goes', q.turn, -180, 180, 5, (v) => set('turn', v), (v) => v + '°'));
  if (q.kind === 'spiral') opts.push(slider('Ramp width', (q.rampWidth ?? 250) / 100, 1, 10, 0.25, (v) => set('rampWidth', v * 100), (v) => (+v).toFixed(2) + ' m'),
    slider('Goes round', (q.spiralTurns ?? 0.85) * 100, 25, 100, 5, (v) => set('spiralTurns', v / 100), (v) => v + ' %'),
    slider('Starts facing', q.turn, -180, 180, 5, (v) => set('turn', v), (v) => v + '°'));
  if (usesSides(q)) {
    opts.push(select('Sides', [{ value: 'walkable', label: 'Pikmin can walk up (' + maxSlope() + '°)' }, { value: 'steep', label: 'steep cliff' }, { value: 'soft', label: 'soft slope' }], q.sides, (v) => { set('sides', v); choose(); }));
    if (q.sides === 'soft') opts.push(slider('Slope width', q.soft / 100, 0.5, 20, 0.5, (v) => set('soft', v * 100), (v) => (+v).toFixed(1) + ' m'));
  }
  if (q.kind === 'trench') opts.push(checkbox('Fill with water (a river)', q.water, (v) => set('water', v)));
  if (usesPaint(q) && (S.project.layers || []).length) {
    const lays = [{ value: -1, label: 'keep the ground as it is' }, ...S.project.layers.map((l, i) => ({ value: i, label: l.name || 'layer ' + (i + 1) }))];
    const isLayer = q.kind === 'area' && q.action === 'layer';
    if (isLayer) opts.push(select('Paint with', lays.slice(1), q.paintLayer ?? 0, (v) => { set('paintLayer', +v); choose(); }));
    else opts.push(select('Paint the top', lays, q.paintTop ?? -1, (v) => set('paintTop', +v)), select('Paint the sides', lays, q.paintSides ?? -1, (v) => set('paintSides', +v)));
  }
  if (q.kind === 'area' && q.action === 'wall') opts.push(slider('Thickness', (q.wallWidth ?? 150) / 100, 0.5, 10, 0.25, (v) => set('wallWidth', v * 100), (v) => (+v).toFixed(2) + ' m'),
    slider('Way in', (q.wallGap ?? 400) / 100, 0, 20, 0.5, (v) => set('wallGap', v * 100), (v) => (+v ? (+v).toFixed(1) + ' m gap in the middle of the first side' : 'closed all round')));
  if (q.kind === 'area' && (q.action === 'raise' || q.action === 'lower' || q.action === 'restore')) opts.push(slider('Soft edge', q.soft / 100, 0, 20, 0.5, (v) => set('soft', v * 100), (v) => (+v).toFixed(1) + ' m'));
  if (q.kind === 'area' && q.action === 'rough') opts.push(slider('Bump height', (q.bumpHeight ?? 50) / 100, 0.1, 3, 0.05, (v) => set('bumpHeight', v * 100), (v) => (+v).toFixed(2) + ' m'),
    slider('Bump size', (q.bumpSize ?? 300) / 100, 0.5, 20, 0.5, (v) => set('bumpSize', v * 100), (v) => (+v).toFixed(1) + ' m'),
    slider('Soft edge', q.soft / 100, 0, 10, 0.5, (v) => set('soft', v * 100), (v) => (+v).toFixed(1) + ' m'));
  if (q.kind === 'area' && q.action === 'smooth') opts.push(slider('Smoothness', q.blur / 100, 0.5, 6, 0.25, (v) => set('blur', v * 100), (v) => (+v).toFixed(2) + ' m'),
    slider('Soft border', q.soft / 100, 0, 10, 0.5, (v) => set('soft', v * 100), (v) => (+v).toFixed(1) + ' m'));
  out.push(...opts);
  out.push(fold('smooth', smoothMaker()), fold('sym', symmetryBlock()));
  if (!flatMap) out.push(fold('land', landscapeBlock()));
  out.push(h('div', { class: 'hint keep', id: 'terra-read' }, 'Point at the ground: its height and slope show here.'));
  return out;
}

// S125: the whole-map tools fold away (their first element - the section title - is the fold's title); open / closed is remembered
function fold(key, els) {
  const st = (S.qsFold ||= {}), d = h('details', { class: 'qs-fold' }, h('summary', { class: 'section' }, els[0].textContent), ...els.slice(1));
  if (st[key]) d.open = true;
  d.addEventListener('toggle', () => { st[key] = d.open; });
  return d;
}
// --------------------------------------------------------------------------------------------------------------- smooth maker
function smoothMaker() {
  let walkMode = 'both';
  const whole = (label, fn) => {
    const T = S.terrain, before = T.h.slice(), steep0 = Q.steepest(T), work = { n: T.n, cell: T.cell, origin: T.origin, h: T.h.slice(), water: T.water };
    const msg = fn(work);
    let changed = 0; for (let k = 0; k < before.length; k++) if (Math.abs(work.h[k] - before[k]) > 0.5) changed++;
    if (!changed) { log(label + ': nothing to change', 'ok'); return; }
    replaceHeight(C.tv, work.h, label);                // objects on the ground stay on it (S130, replaceHeight's follow hook)
    log(label + ': ' + changed + ' height points changed, steepest slope ' + steep0.toFixed(0) + '° -> ' + Q.steepest(T).toFixed(0) + '°' + (msg ? ' ' + msg : ''), 'ok');
  };
  return [section('Smooth maker (whole map)'),
    h('div', { class: 'row' }, h('label', {}, 'Smooth everything'),
      button('Light', () => whole('smooth the map (light)', (W) => { Q.smoothMap(W, { radius: 100, strength: 0.5 }); }), 'mini'),
      button('Medium', () => whole('smooth the map (medium)', (W) => { Q.smoothMap(W, { radius: 200, strength: 0.8 }); }), 'mini'),
      button('Strong', () => whole('smooth the map (strong)', (W) => { Q.smoothMap(W, { radius: 400, strength: 1 }); }), 'mini')),
    h('div', { class: 'row' }, button('Soften steep edges', () => whole('soften steep edges', (W) => { Q.smoothMap(W, { radius: 150, onlySteep: maxSlope() + 5 }); }), 'mini'),
      button('Remove spikes', () => whole('remove spikes', (W) => { const f = Q.despikeMap(W); return '(' + f + ' spikes)'; }), 'mini')),
    select('Too steep slopes', [{ value: 'both', label: 'meet in the middle' }, { value: 'cut', label: 'cut the high side down' }, { value: 'fill', label: 'fill the low side up' }], walkMode, (v) => (walkMode = v)),
    h('div', { class: 'row' }, button('Make every slope walkable', () => whole('make every slope walkable', (W) => { Q.walkableMap(W, { maxSlopeDeg: maxSlope(), mode: walkMode }); }), 'mini primary')),
    h('div', { class: 'hint keep' }, 'Each button is one Undo step. To smooth only a part of the map: Draw an area > Smooth (or Walkable).')];
}

// ------------------------------------------------------------------------------------------------------- S117 symmetry (whole map)
// battle arenas are fair when both sides are the same: one half (as seen on the map in the corner: left = west, top = north) is copied
// mirrored onto the other, or the whole map turned 180 degrees around its middle; ground, water, paint, and the objects on that half if asked
const SYM = [['lr', 'left half -> right half (mirrored)'], ['rl', 'right half -> left half (mirrored)'], ['tb', 'top half -> bottom half (mirrored)'], ['bt', 'bottom half -> top half (mirrored)'],
  ['rot', 'left half -> right half, turned 180°']];
export function symmetry(mode, withObjects = true) {
  const T = S.terrain, n = T.n, mid = (n - 1) / 2;
  const tgt = (i, j) => (mode === 'lr' || mode === 'rot' ? j > mid : mode === 'rl' ? j < mid : mode === 'tb' ? i > mid : i < mid);
  const src = (i, j) => (mode === 'rot' ? [n - 1 - i, n - 1 - j] : mode === 'lr' || mode === 'rl' ? [i, n - 1 - j] : [n - 1 - i, j]);
  const snap = () => ({ h: T.h.slice(), w: T.water ? T.water.slice() : null, s0: T.splat ? T.splat[0].slice() : null, s1: T.splat ? T.splat[1].slice() : null });
  const old = snap();
  if (C.followBegin) C.followBegin();
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    if (!tgt(i, j)) continue;
    const [si, sj] = src(i, j), k = i * n + j, ks = si * n + sj;
    T.h[k] = old.h[ks]; if (T.water) T.water[k] = old.w[ks];
    if (T.splat) for (let c = 0; c < 4; c++) { T.splat[0][k * 4 + c] = old.s0[ks * 4 + c]; T.splat[1][k * 4 + c] = old.s1[ks * 4 + c]; }
  }
  const nw = snap();
  const use = (st) => { T.h.set(st.h); if (T.water) T.water.set(st.w); if (T.splat) { T.splat[0].set(st.s0); T.splat[1].set(st.s1); } C.tv.updateRect(0, n - 1, 0, n - 1, true); markDirty('height'); markDirty('water'); markDirty('splat'); emit('terrain-changed'); };
  use(nw);
  const label = 'make the map symmetric';
  pushUndo({ label, undo: () => use(old), redo: () => use(nw) });
  if (C.followEnd) C.followEnd(/^make the map symmetric$/);       // S130: objects on the ground of the changed half stay on it
  let copies = [];
  if (withObjects) {
    const cx = T.origin[0] + mid * T.cell, cy = T.origin[1] + mid * T.cell;
    const onSrc = (e) => { const i = (e.pos[1] - T.origin[1]) / T.cell, j = (e.pos[0] - T.origin[0]) / T.cell; return mode === 'lr' || mode === 'rot' ? j < mid : mode === 'rl' ? j > mid : mode === 'tb' ? i < mid : i > mid; };
    copies = (S.project.entities || []).filter((e) => e.pos && e.kind !== 'marker' && e.kind !== 'module' && onSrc(e)).map((e) => {
      const c = JSON.parse(JSON.stringify(e)); c.id = Math.random().toString(36).slice(2, 12);
      const dz = e.pos[2] - Q.groundAt(T, e.pos[0], e.pos[1]);
      if (mode === 'rot') { c.pos[0] = 2 * cx - e.pos[0]; c.pos[1] = 2 * cy - e.pos[1]; c.yaw = (e.yaw || 0) + 180; }
      else if (mode === 'lr' || mode === 'rl') { c.pos[0] = 2 * cx - e.pos[0]; c.yaw = 180 - (e.yaw || 0); }
      else { c.pos[1] = 2 * cy - e.pos[1]; c.yaw = -(e.yaw || 0); }
      c.yaw = +((((c.yaw + 180) % 360) + 360) % 360 - 180).toFixed(1);
      c.pos = [+c.pos[0].toFixed(1), +c.pos[1].toFixed(1), +(Q.groundAt(T, c.pos[0], c.pos[1]) + dz).toFixed(1)];
      return c;
    });
    if (copies.length) { C.ents.addEntities(copies, 'mirror the objects'); mergeUndo(2, label); }
  }
  if (rescueObjects()) mergeUndo(2, label);                 // S141: nothing left standing in new water / on a new cliff
  last = null;
  log(label + ': ' + SYM.find((x) => x[0] === mode)[1] + (copies.length ? ', ' + copies.length + ' object(s) copied over' : ''), 'ok');
  return copies.length;
}
function symmetryBlock() {
  let mode = 'rot', objs = true;
  return [section('Symmetry (whole map)'),
    select('Copy', SYM.map(([value, label]) => ({ value, label })), mode, (v) => (mode = v)),
    checkbox('Copy the objects on that half too', objs, (v) => (objs = v)),
    h('div', { class: 'row' }, button('Make the map symmetric', () => symmetry(mode, objs), 'mini primary')),
    h('div', { class: 'hint keep' }, 'For fair battle arenas: both sides the same (Dandori Battle maps are turned 180°). Objects already on the other half stay. One Undo step.')];
}

// ------------------------------------------------------------------------------------------------------- S118 starting landscapes
// one click: a whole landscape built from quick shapes (the map's ground is flattened first), ONE Undo step; then edit it like any shapes
const LANDS = [['valley', 'Valley with a river', 'Hills on both sides, a winding river through the middle'], ['arena', 'Battle arena', 'A walled arena, plateaus with ramps and ponds, the same on both sides'],
  ['hills', 'Rolling hills', 'Dunes and round hills all over'], ['moat', 'Island with a moat', 'A raised island in the middle, a ring of water round it']];
export function landscape(kind) {
  const T = S.terrain, n = T.n, W = (n - 1) * T.cell, x0 = T.origin[0], y0 = T.origin[1], cx = x0 + W / 2, cy = y0 + W / 2, e = T.cell;
  const P = (fx, fy) => [x0 + fx * W, y0 + fy * W];                 // a point by fractions of the map (0..1)
  let steps = 0;
  const put = (extra, label) => { commit(spec(Object.assign({ turn: 0, outline: 'round', length: 0, exact: false, absTop: null, water: false, noPaint: true, steps: 4 }, extra)), label, true); steps++; };
  // a clean start: everything flat at 0, no water
  const oldW = T.water ? T.water.slice() : null;
  if (T.water) { T.water.fill(0); const nwW = T.water.slice(); const useW = (w) => { T.water.set(w); C.tv.updateRect(0, n - 1, 0, n - 1, false); markDirty('water'); emit('terrain-changed'); }; useW(nwW); pushUndo({ label: 'clear the water', undo: () => useW(oldW), redo: () => useW(nwW) }); steps++; }
  put({ kind: 'area', action: 'flat', poly: [[x0, y0], [x0 + W, y0], [x0 + W, y0 + W], [x0, y0 + W]], baseZ: 0, absTop: 0, sides: 'steep' }, 'flatten the map');
  if (kind === 'valley') {
    put({ kind: 'area', action: 'raise', poly: [P(0, 0), P(0.3, 0), P(0.24, 1), P(0, 1)], height: 500, soft: W * 0.12 }, 'hills');
    put({ kind: 'area', action: 'raise', poly: [P(0.72, 0), P(1, 0), P(1, 1), P(0.78, 1)], height: 400, soft: W * 0.12 }, 'hills');
    put({ kind: 'area', action: 'rough', poly: [P(0, 0), P(1, 0), P(1, 1), P(0, 1)], bumpHeight: 60, bumpSize: W / 12, soft: e }, 'bumps');
    const pts = [P(0.5, -0.02), P(0.42, 0.25), P(0.58, 0.5), P(0.45, 0.75), P(0.52, 1.02)].map(([x, y]) => [x, y, Q.groundAt(T, x, y)]);
    put({ kind: 'trench', pts, a: pts[0].slice(0, 2), b: pts[4].slice(0, 2), zA: pts[0][2], zB: pts[4][2], width: Math.max(W * 0.07, 300), height: 150, sides: 'soft', soft: W * 0.05, water: true }, 'river');
  } else if (kind === 'arena') {
    const r = 0.06, wall = [P(r, r), P(1 - r, r), P(1 - r, 1 - r), P(r, 1 - r)];
    put({ kind: 'area', action: 'wall', poly: wall, width: W * 0.05, gap: 0, height: 300, sides: 'steep' }, 'arena wall');      // one wall: the corners are not higher; S158 steep sides (walkable ones let the Captain walk over it and off the map)
    put({ kind: 'plateau', at: P(0.25, 0.3), width: W * 0.16, outline: 'square', height: 250, sides: 'steep' }, 'plateau');
    put({ kind: 'ramp', a: P(0.25, 0.56), b: P(0.25, 0.38), zA: 0, zB: 250, width: W * 0.05, sides: 'steep' }, 'ramp up to the plateau');
    put({ kind: 'pond', at: P(0.32, 0.75), width: W * 0.12, height: 120, sides: 'soft', soft: 200 }, 'pond');
    put({ kind: 'hill', at: P(0.45, 0.5), width: W * 0.14, height: 200 }, 'hill');
    symmetry('rot', false); steps++;
  } else if (kind === 'hills') {
    put({ kind: 'dunes', at: [cx, cy], width: W * 1.3, height: 150, outline: 'square', seed: 5 }, 'dunes');
    const spots = [[0.25, 0.3, 400], [0.7, 0.25, 300], [0.6, 0.7, 500], [0.2, 0.75, 250], [0.45, 0.5, 200]];
    for (const [fx, fy, hh] of spots) put({ kind: 'hill', at: P(fx, fy), width: W * 0.28, height: hh }, 'hill');
    put({ kind: 'area', action: 'smooth', poly: [P(0, 0), P(1, 0), P(1, 1), P(0, 1)], blur: 150, soft: e }, 'smooth');
  } else if (kind === 'moat') {
    put({ kind: 'plateau', at: [cx, cy], width: W * 0.42, height: 200, sides: 'walkable' }, 'island');
    const R = W * 0.3, pts = []; for (let k = 0; k <= 24; k++) { const t = k / 24 * Math.PI * 2; const x = cx + Math.cos(t) * R, y = cy + Math.sin(t) * R; pts.push([x, y, Q.groundAt(T, x, y)]); }
    put({ kind: 'trench', pts, a: pts[0].slice(0, 2), b: pts[24].slice(0, 2), zA: 0, zB: 0, width: W * 0.09, height: 180, sides: 'soft', soft: W * 0.03, water: true }, 'moat');
    put({ kind: 'area', action: 'rough', poly: [P(0, 0), P(1, 0), P(1, 1), P(0, 1)], bumpHeight: 40, bumpSize: W / 15, soft: e }, 'bumps');
  }
  // S167 a rim just inside the map's edge so nobody walks off (the arena has its own wall): steep, 5 m on the ground there, painted as cliff
  if (kind !== 'arena') { const wd = Math.max(200, W * 0.04), rr = e * 2 + wd / 2; put({ kind: 'area', action: 'wall', poly: [[x0 + rr, y0 + rr], [x0 + W - rr, y0 + rr], [x0 + W - rr, y0 + W - rr], [x0 + rr, y0 + W - rr]], width: wd, gap: 0, height: 500, sides: 'steep' }, 'rim around the map'); }
  const name = LANDS.find((l) => l[0] === kind)[1];
  if (T.splat && (S.project.layers || []).length && autoPaintRun(null, 'paint the landscape')) steps++;
  const saved = rescueObjects(); if (saved) steps++;          // S141: nothing left in the new water or on a new cliff      // S137: painted by the auto-paint rules (rock on cliffs, wet sand at the water ...)
  mergeUndo(steps, 'landscape: ' + name.toLowerCase());
  last = null; drawPreview();
  log('landscape "' + name + '" made - every part can be changed with Quick shapes; Ctrl+Z takes it all back', 'ok');
  redraw();          // S168 the panel leaves its 'still flat' layout (it said so until something else redrew it)
  return steps;
}
// S141: objects (game objects, the Captain start, the ship ...) that ended up in water or on ground steeper than 25 deg move to the nearest dry
// spot no steeper than 15 deg (searched in rings up to 15 m away); one undo step (merged by the caller); returns how many moved
export function rescueObjects() {
  const T = S.terrain; if (!T) return 0;
  const W = (T.n - 1) * T.cell, x0 = T.origin[0], y0 = T.origin[1];
  const wet = (x, y) => { const i = Math.round((y - y0) / T.cell), j = Math.round((x - x0) / T.cell); return T.water && i >= 0 && j >= 0 && i < T.n && j < T.n && T.water[i * T.n + j]; };
  const slope = (x, y) => { const d = 50; return Math.atan(Math.hypot(Q.groundAt(T, x + d, y) - Q.groundAt(T, x - d, y), Q.groundAt(T, x, y + d) - Q.groundAt(T, x, y - d)) / (2 * d)) * 180 / Math.PI; };
  const inMap = (x, y) => x > x0 + 100 && y > y0 + 100 && x < x0 + W - 100 && y < y0 + W - 100;
  const bad = (S.project.entities || []).filter((e) => e.pos && (e.kind === 'game' || e.kind === 'marker') && e.marker !== 'note' && inMap(e.pos[0], e.pos[1]) && (wet(e.pos[0], e.pos[1]) || slope(e.pos[0], e.pos[1]) > 25));
  if (!bad.length) return 0;
  const to = new Map();
  for (const e of bad) {
    let best = null;
    for (let r = 100; r <= 1500 && !best; r += 100) for (let k = 0, m = Math.ceil(2 * Math.PI * r / 100); k < m && !best; k++) {
      const a = k / m * 2 * Math.PI, x = e.pos[0] + Math.cos(a) * r, y = e.pos[1] + Math.sin(a) * r;
      if (inMap(x, y) && !wet(x, y) && slope(x, y) <= 15) best = [x, y];
    }
    if (best) to.set(e.id, best);
  }
  const list = bad.filter((e) => to.has(e.id)); if (!list.length) return 0;
  C.ents._transformCommand(list, (e) => { const [x, y] = to.get(e.id), lift = e.pos[2] - Q.groundAt(T, e.pos[0], e.pos[1]); e.pos = [+x.toFixed(1), +y.toFixed(1), +(C.ents.groundZ(x, y) + Math.max(0, Math.min(lift, 60))).toFixed(1)]; }, 'move objects out of the water');
  log(list.length + ' object(s) were in the water or on a cliff - moved to dry, flat ground nearby' + (bad.length > list.length ? ' (' + (bad.length - list.length) + ' found no spot: move them yourself)' : ''), 'ok');
  return list.length;
}
// S158 is the edge of the map closed? A flood from the Captain start (or the middle of the map) over steps the Captain can walk (up to 50 deg;
// water and invisible-wall boxes stop it): the edge is open where the flood reaches the border of the map (own ground ends there - walk off and
// fall). Cached until the ground, the boxes or the start change. Returns { open: border points reached, metres: about how much edge is open }
let edgeCache = null, groundGen = 0;
on('dirty', (w) => { if (w === 'height' || w === 'water') groundGen++; }); on('terrain-changed', () => { groundGen++; }); on('project-opened', () => { groundGen++; });      // brushes and shapes mark the height
// S173 the grid of what the Captain / Pikmin cannot walk into: water, invisible-wall boxes, steep faces of your own models (shared by the edge
// check and the gate check); cached until the ground, the boxes or the models change
let walkCache = null;
// game props with collision count as walls too (2026-10-30: the Allotment's wooden fence was ignored, 'The edge is closed' said 409 m could be walked
// off): how the game gives each model collision is asked from the backend once (propcollision.plan, the Inspector's 'In the game: ...'), plants stay walk-through
const propPlan = new Map(), propAsked = new Set(); let propGen = 0, propPending = 0;
export function propSolid(e) {
  const set = (e.props && e.props.collision) || 'game'; if (!e.meshPkg || set === 'none') return false;
  const k = e.meshPkg + '|' + set, v = propPlan.get(k);
  if (v !== undefined) return v !== 'none';
  if (!propAsked.has(k)) {
    propAsked.add(k); propPending++;
    fetch('/api/prop-collision?pkg=' + encodeURIComponent(e.meshPkg) + '&setting=' + encodeURIComponent(set)).then((x) => x.json()).then((r) => propPlan.set(k, r.how || 'none')).catch(() => propPlan.set(k, 'none'))
      .finally(() => { if (--propPending === 0) { propGen++; emit('entities-changed'); } });
  }
  return false;
}
function walkBlocked() {
  const T = S.terrain, n = T.n, c = T.cell, x0 = T.origin[0], y0 = T.origin[1];
  const walls = (S.project.volumes || []).filter((v) => v.type === 'airwall');
  const models = (S.project.entities || []).filter((e) => (e.kind === 'mesh' && !(e.props && e.props.collision === 'none')) || (e.kind === 'prop' && propSolid(e)));      // your own models with collision (walls, castles ...) and game props with collision (fences, rocks ...)
  const wb = (S.project.entities || []).filter((e) => /\/GWaterBox/.test(e.cls || '')).map((e) => [e.pos, e.scale, e.yaw]);
  const key = groundGen + '|' + propGen + '|' + JSON.stringify(wb) + '|' + JSON.stringify(walls.map((v) => [v.center, v.size, v.yaw])) + '|' + JSON.stringify(models.map((e) => [e.id, e.pos, e.yaw, e.scale, e.tilt, (() => { let k = 0; const g = C.ents.proxies && C.ents.proxies.get(e.id); if (g) g.traverse((o) => { if (o.isMesh) k++; }); return k; })()]));
  if (walkCache && walkCache.key === key) return walkCache;
  const blocked = new Uint8Array(n * n);
  if (T.water) for (let k = 0; k < n * n; k++) if (T.water[k]) blocked[k] = 1;
  // v4: water boxes (the AI kit's pools and channels) are water too, where the ground is under their top (a box over a dry bank is not)
  for (const e of (S.project.entities || []).filter((e) => e.kind === 'game' && /\/GWaterBox(Deep)?\./.test(e.cls || ''))) {
    const sc = e.scale || [1, 1, 1], hx = 50 * Math.abs(sc[0]), hy = 50 * Math.abs(sc[1]), top = e.pos[2] + 50 * Math.abs(sc[2]), a = -(e.yaw || 0) * Math.PI / 180, ca = Math.cos(a), sa = Math.sin(a), R = Math.hypot(hx, hy);
    const i0 = Math.max(0, Math.floor((e.pos[1] - R - y0) / c)), i1 = Math.min(n - 1, Math.ceil((e.pos[1] + R - y0) / c)), j0 = Math.max(0, Math.floor((e.pos[0] - R - x0) / c)), j1 = Math.min(n - 1, Math.ceil((e.pos[0] + R - x0) / c));
    for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) { const dx = x0 + j * c - e.pos[0], dy = y0 + i * c - e.pos[1], lx = dx * ca - dy * sa, ly = dx * sa + dy * ca; if (Math.abs(lx) <= hx && Math.abs(ly) <= hy && T.h[i * n + j] < top - 10) blocked[i * n + j] = 1; }
  }
  for (const v of walls) {                                   // cells inside an invisible-wall box (turned with it)
    const a = -(v.yaw || 0) * Math.PI / 180, ca = Math.cos(a), sa = Math.sin(a), hx = v.size[0] / 2, hy = v.size[1] / 2, R = Math.hypot(hx, hy);
    const i0 = Math.max(0, Math.floor((v.center[1] - R - y0) / c)), i1 = Math.min(n - 1, Math.ceil((v.center[1] + R - y0) / c)), j0 = Math.max(0, Math.floor((v.center[0] - R - x0) / c)), j1 = Math.min(n - 1, Math.ceil((v.center[0] + R - x0) / c));
    for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) { const dx = x0 + j * c - v.center[0], dy = y0 + i * c - v.center[1], lx = dx * ca - dy * sa, ly = dx * sa + dy * ca; if (Math.abs(lx) <= hx + c / 2 && Math.abs(ly) <= hy + c / 2) blocked[i * n + j] = 1; }
  }
  // S169 your own models block too (golden-reserve's vault walls are models): the cells under their steep faces that stand more than 1.5 m above
  // the ground (flat tops - platforms you walk on - do not block); view space is y-mirrored (U2V)
  const A = new THREE.Vector3(), B = new THREE.Vector3(), Cc = new THREE.Vector3(), N = new THREE.Vector3(), E1 = new THREE.Vector3(), E2 = new THREE.Vector3();
  for (const e of models) {
    const g = C.ents.proxies && C.ents.proxies.get(e.id); if (!g) continue;
    g.updateMatrixWorld(true);
    g.traverse((o) => {
      if (!o.isMesh || !o.geometry || !o.geometry.attributes.position) return;
      const P = o.geometry.attributes.position, I = o.geometry.index, nt = I ? I.count / 3 : P.count / 3, M = o.matrixWorld;
      for (let t = 0; t < nt; t++) {
        const ia = I ? I.getX(3 * t) : 3 * t, ib = I ? I.getX(3 * t + 1) : 3 * t + 1, ic = I ? I.getX(3 * t + 2) : 3 * t + 2;
        A.fromBufferAttribute(P, ia).applyMatrix4(M); B.fromBufferAttribute(P, ib).applyMatrix4(M); Cc.fromBufferAttribute(P, ic).applyMatrix4(M);
        N.crossVectors(E1.subVectors(B, A), E2.subVectors(Cc, A)); const L = N.length(); if (L < 1e-6 || Math.abs(N.z) / L > 0.5) continue;      // steep faces only
        const top = Math.max(A.z, B.z, Cc.z);
        for (const [p, q2] of [[A, B], [B, Cc], [Cc, A]]) {          // a steep face stands on a line: mark the cells along its three edges
          const steps = Math.max(1, Math.ceil(Math.hypot(q2.x - p.x, q2.y - p.y) / (c * 0.5)));
          for (let k = 0; k <= steps; k++) {
            const x = p.x + (q2.x - p.x) * k / steps, y = -(p.y + (q2.y - p.y) * k / steps), j = Math.round((x - x0) / c), i = Math.round((y - y0) / c);
            if (i >= 0 && j >= 0 && i < n && j < n && top > T.h[i * n + j] + 150) blocked[i * n + j] = 1;
          }
        }
      }
    });
  }
  walkCache = { key, blocked };
  return walkCache;
}
export function edgeOpen() {
  const T = S.terrain; if (!T || !S.project) return null;
  const n = T.n, c = T.cell, x0 = T.origin[0], y0 = T.origin[1];
  const st = (S.project.entities || []).find((e) => e.marker === 'player_start');
  let si = Math.round(n / 2), sj = Math.round(n / 2);
  if (st) { si = Math.max(1, Math.min(n - 2, Math.round((st.pos[1] - y0) / c))); sj = Math.max(1, Math.min(n - 2, Math.round((st.pos[0] - x0) / c))); }
  const W0 = walkBlocked(), blocked = W0.blocked;
  const key = W0.key + '|' + si + ',' + sj; if (edgeCache && edgeCache.key === key) return edgeCache.res;
  const step = c * Math.tan(50 * Math.PI / 180), seen = new Uint8Array(n * n), q = new Int32Array(n * n);
  let head = 0, tail = 0, open = 0, at = null; const s0 = si * n + sj;
  if (!blocked[s0]) { seen[s0] = 1; q[tail++] = s0; }
  while (head < tail) {
    const k = q[head++], i = (k / n) | 0, j = k - i * n;
    if (i === 0 || j === 0 || i === n - 1 || j === n - 1) { open++; if (!at) at = [x0 + j * c, y0 + i * c, T.h[k]]; continue; }
    for (const d of [-1, 1, -n, n]) { const m = k + d; if (seen[m] || blocked[m] || Math.abs(T.h[m] - T.h[k]) > step) continue; seen[m] = 1; q[tail++] = m; }
  }
  const res = { open, metres: Math.round(open * c / 100), at };      // at: the first open spot on the edge (for 'Show where')
  edgeCache = { key, res };
  return res;
}
// L2 (user 2026-10-26: AI maps "leave open area without something interesting"): ground the Captain can reach that is more than 7 m from anything
// interesting - a game object, the middle of a group, a big prop (2.5 m+) or a cluster of 3+ props within 3 m. Returns { patches, area, at, total }
// (area in m2; at = the middle of the biggest empty patch, for Show where)
let emptyCache = null;
export function emptySpots(far = 700) {
  const T = S.terrain; if (!T || !S.project) return null;
  const n = T.n, c = T.cell, x0 = T.origin[0], y0 = T.origin[1];
  const ents = S.project.entities || [];
  const W0 = walkBlocked(), blocked = W0.blocked;
  const key = W0.key + '|' + ents.length + '|' + (C.ents.modelGen || 0) + '|' + ents.reduce((a, e) => a + (e.pos ? e.pos[0] + e.pos[1] * 7 : 0), 0).toFixed(0);
  if (emptyCache && emptyCache.key === key) return emptyCache.res;
  // reachable ground from the start (as edgeOpen)
  const st = ents.find((e) => e.marker === 'player_start');
  const toCell = (x, y) => [Math.max(0, Math.min(n - 1, Math.round((y - y0) / c))), Math.max(0, Math.min(n - 1, Math.round((x - x0) / c)))];
  const [si, sj] = st ? toCell(st.pos[0], st.pos[1]) : [Math.round(n / 2), Math.round(n / 2)];
  const step = c * Math.tan(50 * Math.PI / 180), reach = new Uint8Array(n * n), q = new Int32Array(n * n);
  let head = 0, tail = 0; const s0 = si * n + sj;
  if (!blocked[s0]) { reach[s0] = 1; q[tail++] = s0; }
  while (head < tail) {
    const k = q[head++], i = (k / n) | 0, j = k - i * n;
    for (const d of [-1, 1, -n, n]) {
      const m = k + d; if (m < 0 || m >= n * n || (d === -1 && j === 0) || (d === 1 && j === n - 1)) continue;
      if (reach[m] || blocked[m] || Math.abs(T.h[m] - T.h[k]) > step) continue; reach[m] = 1; q[tail++] = m;
    }
  }
  // interesting spots
  // L3 (user 2026-10-26, the AI overworlds "empty"): only game objects and pieces 1 m+ tall count - small plants, even in clusters, do not make a place
  // interesting; pieces 3 m+ tall are 'big features' (Nintendo's areas: 100+ per area, 10 - 14 % of their scenery)
  const pts = [];
  let big3 = 0;
  for (const e of ents) {
    if (!e.pos || e.marker || e.kind === 'module') continue;
    if (e.kind === 'prop' || e.kind === 'mesh') {
      const p = C.ents.proxies.get(e.id); if (!p) continue;
      const b = new THREE.Box3().setFromObject(p); if (b.isEmpty()) continue;
      const hgt = b.max.z - b.min.z;
      if (hgt >= 100) { const c = b.getCenter(new THREE.Vector3()); pts.push([c.x, -c.y]); }
      if (hgt >= 300 && Math.max(b.max.x - b.min.x, b.max.y - b.min.y) <= 1500) big3++;      // slabs, cliffs and walls over 15 m are ground, not features
      continue;
    }
    if (/Sound|AirWall|Invisible|NavMesh|Camera|Volume/i.test((e.cls || '') + ' ' + (e.category || ''))) continue;
    pts.push(e.pos);
  }
  // distance (cells, 8 neighbours) over the reachable ground from every interesting spot
  const dist = new Int32Array(n * n).fill(-1); head = 0; tail = 0;
  for (const p of pts) { const [i, j] = toCell(p[0], p[1]); const k = i * n + j; if (dist[k] < 0) { dist[k] = 0; q[tail++] = k; } }
  while (head < tail) {
    const k = q[head++], i = (k / n) | 0, j = k - i * n;
    for (let di = -1; di <= 1; di++) for (let dj = -1; dj <= 1; dj++) {
      if (!di && !dj) continue; const ii = i + di, jj = j + dj; if (ii < 0 || jj < 0 || ii >= n || jj >= n) continue;
      const m = ii * n + jj; if (dist[m] >= 0) continue; dist[m] = dist[k] + 1; q[tail++] = m;
    }
  }
  const lim = Math.ceil(far / c), seen = new Uint8Array(n * n);
  let patches = 0, area = 0, best = null, total = 0;
  for (let k = 0; k < n * n; k++) {
    if (reach[k]) total++;
    if (!reach[k] || seen[k] || !(dist[k] < 0 || dist[k] > lim)) continue;
    let cnt = 0, sx = 0, sy = 0; head = 0; tail = 0; q[tail++] = k; seen[k] = 1;
    while (head < tail) {
      const m = q[head++], i = (m / n) | 0, j = m - i * n; cnt++; sx += x0 + j * c; sy += y0 + i * c;
      for (const d of [-1, 1, -n, n]) { const o = m + d; if (o < 0 || o >= n * n || seen[o] || !reach[o] || !(dist[o] < 0 || dist[o] > lim)) continue; seen[o] = 1; q[tail++] = o; }
    }
    const m2 = cnt * c * c / 1e4;
    if (m2 < 30) continue;                                   // small leftovers do not count
    patches++; area += m2;
    if (!best || m2 > best.m2) { const i = Math.round((sy / cnt - y0) / c), j = Math.round((sx / cnt - x0) / c); best = { m2, at: [sx / cnt, sy / cnt, T.h[Math.max(0, Math.min(n - 1, i)) * n + Math.max(0, Math.min(n - 1, j))]] }; }
  }
  // L3 rolling ground: the share of reachable ground flatter than 3 deg, slope over +-1 m (Nintendo's navmesh floors, Area001/002/003/004/006: 27 - 38 %,
  // the house Area010 55 %; the AI overworlds that looked empty: 66 - 74 %)
  let flat = 0, nr = 0; const k1 = Math.max(1, Math.round(100 / c)), tan3 = Math.tan(3 * Math.PI / 180);
  for (let i = k1; i < n - k1; i++) for (let j = k1; j < n - k1; j++) {
    const m = i * n + j; if (!reach[m]) continue; nr++;
    const gx = (T.h[m + k1] - T.h[m - k1]) / (2 * k1 * c), gy = (T.h[m + k1 * n] - T.h[m - k1 * n]) / (2 * k1 * c);
    if (Math.hypot(gx, gy) < tan3) flat++;
  }
  const res = { patches, area: Math.round(area), at: best ? best.at : null, total: Math.round(total * c * c / 1e4), points: pts.length, big: big3, flat: nr ? Math.round(100 * flat / nr) : 0 };
  emptyCache = { key, res };
  return res;
}
// L2 the map's giant focal structure (user 2026-10-26: "giants structure made as focal point of the map. Just like the sand castle"): the tallest group
// (or ungrouped big prop) must be 4 m+ high and 6 m+ across, and clearly taller (1.5x) than the next one. Returns { ok, name, height, size, next }
export function focalStructure() {
  if (!S.project) return null;
  // height of a group = its tallest piece above the ground under that piece (a stacked structure counts in full, a spread-out planting does not
  // grow by the slope it covers); size = the group's footprint
  const boxes = new Map();
  for (const e of S.project.entities || []) {
    if (!e.pos || e.marker || (e.kind !== 'prop' && e.kind !== 'mesh' && e.kind !== 'game')) continue;
    const p = C.ents.proxies.get(e.id); if (!p) continue;
    const b = new THREE.Box3().setFromObject(p); if (b.isEmpty()) continue;
    const k = e.group || (e.kind === 'prop' ? 'one ' + (e.name || 'prop') + ' #' + e.id : null); if (!k) continue;
    // the highest ground under the mesh (middle and 4 corners; built-in-place models: the pivot is metres away) - a flat piece across a slope
    // does not count as tall, a piece hanging high up does
    let gz = -Infinity;
    if (C.ents.groundZ) for (const [x, y] of [[(b.min.x + b.max.x) / 2, (b.min.y + b.max.y) / 2], [b.min.x, b.min.y], [b.max.x, b.min.y], [b.min.x, b.max.y], [b.max.x, b.max.y]]) {
      const g = C.ents.groundZ(x, -y, b.max.z); if (isFinite(g) && g > gz) gz = g;
    }
    const top = b.max.z - (isFinite(gz) ? gz : b.min.z);      // how high its top is above the ground under its middle (a piece hanging high counts in full)
    const g = boxes.get(k); if (g) { g.box.union(b); g.top = Math.max(g.top, top); } else boxes.set(k, { box: b.clone(), top });
  }
  // edges (groups named '... edge' / '... line': prop lines along the border) frame the map like Nintendo's backdrop roots and rocks - they may be taller
  const list = [...boxes].filter(([name]) => !/\b(edge|line)\b/i.test(name)).map(([name, g]) => { const sz = g.box.getSize(new THREE.Vector3());
    return { name, height: Math.round(g.top), size: Math.round(Math.max(sz.x, sz.y)) }; }).sort((a, b) => b.height - a.height);
  const top = list[0], next = list[1];
  if (!top) return { ok: false, name: null, height: 0, size: 0, next: 0 };
  const ok = top.height >= 400 && top.size >= 600 && (!next || top.height >= next.height * 1.2);      // L3: 1.2x (big rocks and logs may stand near it, as in Nintendo's areas)
  return { ok, name: top.name.replace(/ #\w+$/, ''), height: top.height, size: top.size, next: next ? next.height : 0, nextName: next ? next.name.replace(/ #\w+$/, '') : null };
}
// S173 a gate / dirt wall / fence in open ground blocks nothing - the Pikmin walk around it: is the ground just in front of it joined to the ground
// just behind it (within 40 m) without going through it? Returns the ones that can be walked around: [{ id, name }]
const GATE_RE = /\/G(VarGate\w*|GateRock\w*|Fence\w*|TriggerDoor\w*)\./;
let gateCache = null;
export function gatesWalkedAround() {
  const T = S.terrain; if (!T || !S.project) return [];
  const gates = (S.project.entities || []).filter((e) => e.kind === 'game' && GATE_RE.test(e.cls || ''));
  if (!gates.length) return [];
  const W0 = walkBlocked(), key = W0.key + '|' + JSON.stringify(gates.map((e) => [e.id, e.pos, e.yaw, e.scale, (() => { let k = 0; const g = C.ents.proxies.get(e.id); if (g) g.traverse((o) => { if (o.isMesh) k++; }); return k; })()]));      // + its model loaded
  if (gateCache && gateCache.key === key) return gateCache.res;
  const n = T.n, c = T.cell, x0 = T.origin[0], y0 = T.origin[1], step = c * Math.tan(50 * Math.PI / 180), R = Math.ceil(4000 / c), out = [];
  const cell = (x, y) => [Math.round((y - y0) / c), Math.round((x - x0) / c)];
  for (const e of gates) {
    const g = C.ents.proxies.get(e.id); if (!g) continue;
    let real = false; g.traverse((o) => { if (o.isMesh && o.userData.model) real = true; }); if (!real) continue;      // its model is not loaded yet: its size is not known
    g.updateMatrixWorld(true);
    const inv = g.matrixWorld.clone().invert(), box = new THREE.Box3(), bb = new THREE.Box3();
    g.traverse((o) => { if (o.isMesh && o.geometry && !o.userData.picture) { if (!o.geometry.boundingBox) o.geometry.computeBoundingBox(); box.union(bb.copy(o.geometry.boundingBox).applyMatrix4(inv.clone().multiply(o.matrixWorld))); } });
    if (box.isEmpty()) continue;
    const sz = box.getSize(new THREE.Vector3()), ctr = box.getCenter(new THREE.Vector3()).applyMatrix4(g.matrixWorld);
    const q = new THREE.Quaternion(); g.getWorldQuaternion(q); const sc = new THREE.Vector3(); g.getWorldScale(sc);
    const thinX = sz.x * sc.x < sz.y * sc.y, ax = new THREE.Vector3(thinX ? 1 : 0, thinX ? 0 : 1, 0).applyQuaternion(q).setZ(0).normalize(), along = new THREE.Vector3(-ax.y, ax.x, 0);
    const half = (thinX ? sz.x * sc.x : sz.y * sc.y) / 2, len = (thinX ? sz.y * sc.y : sz.x * sc.x) / 2;
    // view space -> Unreal (y mirrored); the gate's own cells are blocked on a copy of the grid
    const C0 = [ctr.x, -ctr.y], A = [ax.x, -ax.y], L = [along.x, -along.y], blocked = W0.blocked.slice();
    for (let u = -len - 25; u <= len + 25; u += c / 2) for (let v = -half - 25; v <= half + 25; v += c / 2) { const [i, j] = cell(C0[0] + L[0] * u + A[0] * v, C0[1] + L[1] * u + A[1] * v); if (i >= 0 && j >= 0 && i < n && j < n) blocked[i * n + j] = 1; }
    const [fi, fj] = cell(C0[0] + A[0] * (half + 200), C0[1] + A[1] * (half + 200)), [bi, bj] = cell(C0[0] - A[0] * (half + 200), C0[1] - A[1] * (half + 200));
    const inside = (i, j) => i >= 0 && j >= 0 && i < n && j < n;
    if (!inside(fi, fj) || !inside(bi, bj) || blocked[fi * n + fj] || blocked[bi * n + bj]) continue;
    // breadth first: the length of the shortest way round. A way round that is much longer than walking through is a loop the gate
    // shortens - Nintendo's dirt walls and bridges mostly are (nn-maps/opening_order.py: loop jobs save 11 - 68 m) - so it only counts as
    // "walked around" when it adds less than 15 m
    const dist = new Map([[fi * n + fj, 0]]), qq = [fi * n + fj]; let found = -1;
    for (let h0 = 0; h0 < qq.length && found < 0; h0++) {
      const k = qq[h0], i = (k / n) | 0, j = k - i * n, d0 = dist.get(k);
      for (const [di, dj] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const ii = i + di, jj = j + dj, m = ii * n + jj;
        if (!inside(ii, jj) || Math.abs(ii - fi) > R || Math.abs(jj - fj) > R || dist.has(m) || blocked[m] || Math.abs(T.h[m] - T.h[k]) > step) continue;
        if (ii === bi && jj === bj) { found = d0 + 1; break; }
        dist.set(m, d0 + 1); qq.push(m);
      }
    }
    const through = 2 * half + 400;                                     // front to back straight through the gate (cm)
    if (found >= 0 && found * c - through < 1500) out.push({ id: e.id, name: e.name, detour: Math.round((found * c - through) / 100) });
  }
  gateCache = { key, res: out };
  return out;
}
// S158 a wall all around the map, just inside its edge (5 m high on the ground there, steep sides): one Undo step
export function wallAroundMap() {
  const T = S.terrain; if (!T) return false;
  const W = (T.n - 1) * T.cell, x0 = T.origin[0], y0 = T.origin[1], wd = Math.max(200, W * 0.02), r = T.cell * 2 + wd / 2;
  commit(spec({ kind: 'area', action: 'wall', poly: [[x0 + r, y0 + r], [x0 + W - r, y0 + r], [x0 + W - r, y0 + W - r], [x0 + r, y0 + W - r]], width: wd, gap: 0, height: 500, sides: 'steep', turn: 0, outline: 'round', length: 0, exact: false, absTop: null, water: false, noPaint: false, steps: 4 }), 'wall around the map', true);
  last = null; drawPreview();
  log('a wall around the map: nobody walks off the edge now (Ctrl+Z takes it back)', 'ok');
  return true;
}
function landscapeBlock() {
  return [section('Start from a landscape (whole map)'),
    h('div', { class: 'opgrid qs-grid' }, LANDS.map(([k, l, tip]) => h('button', { class: 'tbtn', title: tip, onclick: async () => {
      if (await confirmBox('Make a new landscape?', 'This replaces the ground of the whole map with "' + l + '" (objects stay). Ctrl+Z takes it back.', 'Make it')) landscape(k);
    } }, icon({ valley: 'trench', arena: 'plateau', hills: 'dunes', moat: 'pond' }[k]), h('span', {}, l)))),
    h('div', { class: 'hint keep' }, 'A quick start: then change it with the Quick shapes. One Undo step.'),
    h('div', { class: 'row' }, button('Add a level to play: start, ship, treasures, enemies, a puzzle', () => C.starterLevel && C.starterLevel(), 'mini')),      // S142
    h('div', { class: 'hint keep' }, 'Puts what is missing on dry, flat ground. One Undo step.')];
}

// ---------------------------------------------------------------------------------------------------------- placing + preview
function commit(sp, label, quiet = false) {
  clearGhost(); hover = null;          // the next shape's preview waits for the mouse to move again (not drawn on top of this one)
  const T = S.terrain, r = Q.shapeRect(T, sp), n = T.n;
  const cut = (arr, st = 1) => { const out = new arr.constructor((r[1] - r[0] + 1) * (r[3] - r[2] + 1) * st); let k = 0; for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) for (let c = 0; c < st; c++) out[k++] = arr[(i * n + j) * st + c]; return out; };
  const paste = (arr, data, st = 1) => { let k = 0; for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) for (let c = 0; c < st; c++) arr[(i * n + j) * st + c] = data[k++]; };
  if (!T.offx) { T.offx = new Float32Array(n * n); T.offy = new Float32Array(n * n); }      // sideways moves (the Bag ledge lays its edge on its line)
  const hasW = !!T.water, oldH = cut(T.h), oldW = hasW ? cut(T.water) : null, oldOX = cut(T.offx), oldOY = cut(T.offy);
  // objects standing on the ground here (treasures, enemies, props ...) move up / down with it (own models stay: they are buildings)
  const x0 = T.origin[0] + r[2] * T.cell, x1 = T.origin[0] + r[3] * T.cell, y0 = T.origin[1] + r[0] * T.cell, y1 = T.origin[1] + r[1] * T.cell;
  const riders = (S.project.entities || []).filter((e) => e.pos && e.kind !== 'mesh' && e.pos[0] >= x0 && e.pos[0] <= x1 && e.pos[1] >= y0 && e.pos[1] <= y1)
    .map((e) => ({ e, z0: e.pos[2], dz: e.pos[2] - Q.groundAt(T, e.pos[0], e.pos[1]) })).filter((o) => Math.abs(o.dz) < 40);
  const oldS0 = cut(T.splat[0], 4), oldS1 = cut(T.splat[1], 4);
  Q.applyShape(T, sp);
  // S137: 'Repaint the ground after every quick shape' - the changed part (and a little around it) by the auto-paint rules, in the same Undo step
  const ap = !sp.noPaint && T.splat && (S.project.settings || {}).autoPaint && S.project.settings.autoPaint.afterShapes && !(sp.kind === 'area' && ['restore', 'layer', 'paint', 'copy'].includes(sp.action)) && !(sp.kind === 'stamp' && sp.paint && sp.clip && sp.clip.splat);      // a paste with its own paint keeps it
  if (ap) AP.autoPaint(T, paintRules(), { rect: r, blend: paintRules().blend ?? 1 });
  const own = paintShape(T, sp, r, oldH);                    // the shape's own top / sides paint goes over the auto paint
  const painted = !!ap || own || (sp.kind === 'area' && sp.action === 'restore' && !!sp.orig && !!T.splat) || (sp.kind === 'stamp' && !!sp.paint && !!T.splat && !!(sp.clip || {}).splat);
  const newH = cut(T.h), newW = hasW ? cut(T.water) : null, newS0 = cut(T.splat[0], 4), newS1 = cut(T.splat[1], 4), newOX = cut(T.offx), newOY = cut(T.offy);
  for (const o of riders) o.z1 = Q.groundAt(T, o.e.pos[0], o.e.pos[1]) + o.dz;
  const moved = riders.filter((o) => Math.abs(o.z1 - o.z0) > 1);
  const wet = hasW && newW.some((v, k) => v !== oldW[k]);
  const place = (which) => { for (const o of moved) { o.e.pos[2] = o[which]; const g = C.ents.proxies && C.ents.proxies.get(o.e.id); if (g) C.ents.applyTransform(o.e, g); } if (moved.length) { markDirty('json'); emit('entity-edited'); } };
  const refresh = () => { C.tv.updateRect(r[0], r[1], r[2], r[3], painted); markDirty('height'); if (wet) markDirty('water'); if (painted) markDirty('splat'); emit('terrain-changed'); };
  refresh(); place('z1');
  let cmd = { label, undo: () => { paste(T.h, oldH); paste(T.offx, oldOX); paste(T.offy, oldOY); if (wet) paste(T.water, oldW); if (painted) { paste(T.splat[0], oldS0, 4); paste(T.splat[1], oldS1, 4); } refresh(); place('z0'); },
    redo: () => { paste(T.h, newH); paste(T.offx, newOX); paste(T.offy, newOY); if (wet) paste(T.water, newW); if (painted) { paste(T.splat[0], newS0, 4); paste(T.splat[1], newS1, 4); } refresh(); place('z1'); } };
  pushUndo(cmd);
  if (sp.kind === 'stamp' && sp.withObjects && ((sp.clip || {}).objs || []).length && pasteObjects(sp)) cmd = mergeUndo(2, label);
  last = { cmd, label, kind: qs().kind, action: qs().action, geom: { at: sp.at, a: sp.a, b: sp.b, poly: sp.poly, baseZ: sp.baseZ, zA: sp.zA, zB: sp.zB, pts: sp.pts } };
  if (quiet) return r;
  if (moved.length) log('  ' + moved.length + ' object(s) on that ground moved with it', 'ok');
  log(label + ' (' + describe(qs()).replace(/\.$/, '') + ')', 'ok');
  return r;
}
// S102: paint the shape's top and / or sides (points it changed outside the top) with a ground layer
function setLayer(T, id, L) { T.splat[0].fill(0, id * 4, id * 4 + 4); T.splat[1].fill(0, id * 4, id * 4 + 4); (L < 4 ? T.splat[0] : T.splat[1])[id * 4 + (L & 3)] = 255; }
function paintShape(T, sp, r, oldH) {
  const q = qs(), isLayer = q.kind === 'area' && q.action === 'layer', top = isLayer ? q.paintLayer ?? 0 : q.paintTop ?? -1, sides = isLayer ? -1 : q.paintSides ?? -1;
  if ((top < 0 && sides < 0) || !usesPaint(q) || !T.splat || sp.noPaint) return false;
  const n = T.n; let k = 0, any = false;
  for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++, k++) {
    const id = i * n + j, s = Q.shapeDistance(sp, T.origin[0] + j * T.cell, T.origin[1] + i * T.cell);
    if (s <= 0 && top >= 0) { setLayer(T, id, top); any = true; }
    else if (s > 0 && sides >= 0 && Math.abs(T.h[id] - oldH[k]) > 5) { setLayer(T, id, sides); any = true; }
  }
  return any;
}
// the auto-paint rules of this map (Terrain > Ground > Auto paint), first guessed from its layer names
export function paintRules() {
  const st = (S.project.settings ||= {});
  const g = AP.guessRules(S.project.layers || []);
  if (!st.autoPaint) st.autoPaint = g;
  for (const k of Object.keys(g)) if (!st.autoPaint[k]) st.autoPaint[k] = g[k];      // rules added later fill in on older maps
  return st.autoPaint;
}
// auto paint the whole map or inside an outline; one undo step
export function autoPaintRun(poly = null, label = 'auto paint the map') {
  const T = S.terrain, n = T.n;
  let r = [0, n - 1, 0, n - 1], mask = null;
  if (poly) {
    const xs = poly.map((p) => p[0]), ys = poly.map((p) => p[1]), m = 300;
    r = [Math.max(0, Math.floor((Math.min(...ys) - m - T.origin[1]) / T.cell)), Math.min(n - 1, Math.ceil((Math.max(...ys) + m - T.origin[1]) / T.cell)),
         Math.max(0, Math.floor((Math.min(...xs) - m - T.origin[0]) / T.cell)), Math.min(n - 1, Math.ceil((Math.max(...xs) + m - T.origin[0]) / T.cell))];
    mask = new Float32Array(n * n);
    for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) {
      const s = Q.shapeDistance({ kind: 'area', poly }, T.origin[0] + j * T.cell, T.origin[1] + i * T.cell);
      mask[i * n + j] = s <= 0 ? 1 : s < 150 ? 1 - s / 150 : 0;
    }
  }
  const old = [T.splat[0].slice(), T.splat[1].slice()];
  const changed = AP.autoPaint(T, paintRules(), { mask, rect: r, blend: (paintRules().blend ?? 1) });
  if (!changed) { log(label + ': nothing to change', 'ok'); return 0; }
  const nw = [T.splat[0].slice(), T.splat[1].slice()];
  const use = (s) => { T.splat[0].set(s[0]); T.splat[1].set(s[1]); C.tv.updateRect(r[0], r[1], r[2], r[3], true); markDirty('splat'); emit('terrain-changed'); };
  use(nw);
  pushUndo({ label, undo: () => use(old), redo: () => use(nw) });
  last = null;
  log(label + ': ' + changed + ' paint values changed', 'ok');
  return changed;
}
function autoPaintArea(poly) { return autoPaintRun(poly, 'auto paint inside the area'); }
// change the live shape to the panel's settings (throttled while a slider moves)
export function adjustLast(now = false) {
  if (!live()) return false;
  clearTimeout(adjTimer);
  const go = () => { if (!live()) return; const L = last; undo(); commit(spec(Object.fromEntries(Object.entries(L.geom).filter(([, v]) => v !== undefined))), L.label, true); drawPreview(); };
  if (now) go(); else adjTimer = setTimeout(go, 60);
  return true;
}
export function endAdjust() { last = null; }
export function placeAt(p, extra = {}) {
  if (qs().kind === 'stamp' && !S.qsClip) { log('nothing copied yet: Draw an area > Copy first', 'warn'); return null; }
  const q = qs(), sp = spec(Object.assign({ at: [p[0], p[1]], baseZ: p[2] }, extra));
  const r = commit(sp, (NAME[q.kind] || q.kind).toLowerCase());
  if (q.kind === 'spiral' && Q.spiralSlope(sp) > maxSlope()) log('this spiral ramp is ' + Q.spiralSlope(sp).toFixed(0) + '° steep - Pikmin can walk up ' + maxSlope() + '°: make the tower wider or lower, or let the ramp go further round', 'warn');
  return r;
}
export function placeLine(a, b) {
  const q = qs(); if (Math.hypot(b[0] - a[0], b[1] - a[1]) < 100) { log('the start and the end are too close (at least 1 m)', 'warn'); return null; }
  const r = commit(spec({ a: [a[0], a[1]], b: [b[0], b[1]], zA: a[2], zB: b[2] }), (NAME[q.kind] || q.kind).toLowerCase());
  const deg = Math.atan(Math.abs(b[2] - a[2]) / Math.hypot(b[0] - a[0], b[1] - a[1])) * 180 / Math.PI;
  const rise = Math.abs(b[2] - a[2]) / Math.max((q.steps || 2) - 1, 1);
  if (q.kind === 'stairs' && Math.atan(rise / S.terrain.cell) * 180 / Math.PI > maxSlope()) log('each step is ' + m(rise) + ' high - that may be too high for Pikmin to walk up: use more steps, or a Ramp', 'warn');
  if (q.kind === 'ramp' && deg > maxSlope()) log('this ramp is ' + deg.toFixed(0) + '° steep - Pikmin can walk up ' + maxSlope() + '°: make it longer (start further away)', 'warn');
  return r;
}
// S109: a curvy line through the clicked points (2 points = a straight one)
export function placeCurve(list) {
  const q = qs(); if (list.length < 2) { log('a line needs at least 2 points', 'warn'); return null; }
  if (list.length === 2) return placeLine(list[0], list[1]);
  const a = list[0], b = list[list.length - 1], sp = spec({ pts: list.map((p) => [p[0], p[1], p[2]]), a: [a[0], a[1]], b: [b[0], b[1]], zA: a[2], zB: b[2] });
  const r = commit(sp, (NAME[q.kind] || q.kind).toLowerCase() + ' (curvy)');
  if (q.kind === 'ramp') {
    let worst = 0; for (let k = 1; k < list.length; k++) worst = Math.max(worst, Math.atan(Math.abs(list[k][2] - list[k - 1][2]) / Math.max(Math.hypot(list[k][0] - list[k - 1][0], list[k][1] - list[k - 1][1]), 1)) * 180 / Math.PI);
    if (worst > maxSlope()) log('a part of this ramp is ' + worst.toFixed(0) + '° steep - Pikmin can walk up ' + maxSlope() + '°: put the points further apart', 'warn');
  }
  log('  ' + (Q.lineLength(sp) / 100).toFixed(1) + ' m long through ' + list.length + ' points', 'ok');
  return r;
}
// S135: the outline the area uses - round corners (a smooth curve through the clicked corners) when chosen
const areaPoly = (q, pts) => { const p = pts.map((x) => [x[0], x[1]]); return q.roundArea && p.length >= 3 && !['copy', 'wall'].includes(q.action) ? Q.smoothPoly(p) : p; };
export function placeArea(poly) {
  const q = qs(); if (poly.length < 3) { log('an area needs at least 3 corners', 'warn'); return null; }
  if (q.action === 'paint') return autoPaintArea(areaPoly(q, poly));
  if (q.action === 'natural') return NPUI.run(areaPoly(q, poly));
  if (q.action === 'copy') return copyArea(poly.map((p) => [p[0], p[1]]));
  if (q.action === 'restore' && !origFor()) { log('the map size changed since it was opened: Restore can not be used now', 'warn'); return null; }
  return commit(spec({ poly: areaPoly(q, poly), baseZ: poly[0][2] }), 'area: ' + q.action);
}

// S110: the objects standing inside the copied outline come along: kept relative to the copy's middle and to the ground under them
function copyObjects(c, poly) {
  const T = S.terrain;
  c.objs = (S.project.entities || []).filter((e) => e.pos && e.kind !== 'marker' && e.kind !== 'module' && !(C.ents.locked && C.ents.locked.has(e.id)) && Q.insidePoly(poly, e.pos[0], e.pos[1]))
    .map((e) => ({ e: JSON.parse(JSON.stringify(e)), lx: e.pos[0] - c.from[0], ly: e.pos[1] - c.from[1], dz: e.pos[2] - Q.groundAt(T, e.pos[0], e.pos[1]) }));
}
// paste them (after the ground): turned / mirrored with the paste, on the new ground; one addEntities step (commit merges it)
function pasteObjects(sp) {
  const T = S.terrain, a = (sp.turn || 0), out = [];
  for (const o of sp.clip.objs) {
    const [x, y] = Q.stampPoint(sp, o.lx, o.ly), c = JSON.parse(JSON.stringify(o.e));
    c.id = Math.random().toString(36).slice(2, 12);
    c.pos = [+x.toFixed(1), +y.toFixed(1), +(Q.groundAt(T, x, y) + o.dz).toFixed(1)];
    c.yaw = +(((((sp.mirror ? 180 - (c.yaw || 0) : (c.yaw || 0)) + a) + 180) % 360 + 360) % 360 - 180).toFixed(1);
    out.push(c);
  }
  if (!out.length) return 0;
  C.ents.addEntities(out, 'paste the objects');
  return out.length;
}
// S115 saved pieces: a copy (Draw an area > Copy) kept under a name in the user's files, to paste in any map
const b64 = (ta) => { const u = new Uint8Array(ta.buffer, ta.byteOffset, ta.byteLength); let t = ''; for (let i = 0; i < u.length; i += 0x8000) t += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000)); return btoa(t); };
const unb64 = (str, Arr) => { const bin = atob(str), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return new Arr(u.buffer); };
export function clipToJson(c) { return Object.assign({}, c, { v: 1, dz: b64(c.dz), water: c.water ? b64(c.water) : null, splat: c.splat ? b64(c.splat) : null }); }
export function clipFromJson(d) { return Object.assign({}, d, { dz: unb64(d.dz, Float32Array), water: d.water ? unb64(d.water, Uint8Array) : null, splat: d.splat ? unb64(d.splat, Uint8Array) : null, objs: d.objs || [], id: Math.random().toString(36).slice(2, 8) }); }
let pieces = null, piecesBusy = false;
export async function refreshPieces() { try { pieces = await (await fetch('/api/pieces')).json(); } catch (e) { pieces = []; } return pieces; }
export async function savePiece(name) {
  if (!S.qsClip) return null;
  if (!name) name = await promptBox('Save this copy as a piece', 'Name', 'My piece');
  if (!name) return null;
  const r = await (await fetch('/api/pieces/' + encodeURIComponent(name), { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(clipToJson(S.qsClip)) })).json();
  if (r.error) { log(r.error, 'warn'); return null; }
  log('saved the piece "' + r.name + '" (' + Math.round(r.bytes / 1024) + ' KB) - Quick shapes > Saved pieces pastes it in any map', 'ok');
  await refreshPieces(); redraw(); return r;
}
// S179 paste a ready-made piece at a spot without touching the Quick shapes settings (Add a level to play puts a Treasure pen): one Undo step
export async function pastePieceAt(name, x, y, turn = 0) {
  const d = await (await fetch('/api/pieces/' + encodeURIComponent(name))).json().catch(() => ({ error: 'no piece' }));
  if (d.error) return false;
  const clip = Object.assign(clipFromJson(d), { name });
  const sp = Object.assign(spec(), { kind: 'stamp', clip, at: [x, y], baseZ: Q.groundAt(S.terrain, x, y), turn, mirror: false, scale: 1, raise: 0, heightScale: 1, keepHeight: false, border: 200, paint: true, water: true, withObjects: true });      // a 2 m blend into the ground around it
  commit(sp, 'paste ' + name.toLowerCase(), true);
  last = null; drawPreview();
  return true;
}
export async function usePiece(name) {
  const d = await (await fetch('/api/pieces/' + encodeURIComponent(name))).json();
  if (d.error) { log(d.error, 'warn'); return null; }
  S.qsClip = Object.assign(clipFromJson(d), { name }); const q = qs(); q.kind = 'stamp'; q.turn = 0; q.mirror = false; q.stampScale = 1; q.raise = 0; q.heightScale = 1; last = null;
  log('piece "' + name + '" ready - click where to paste it', 'ok'); redraw(); return S.qsClip;
}
function piecesList(choose) {
  if (pieces === null) { if (!piecesBusy) { piecesBusy = true; refreshPieces().then(() => { piecesBusy = false; if (pieces.length) choose(); }); } return []; }
  if (!pieces.some((p) => p.kind !== 'set')) return [];
  const withGround = pieces.filter((p) => p.kind !== 'set');          // W4 set pieces (objects only) are in Props > Set pieces
  const ready = withGround.filter((p) => p.builtin), mine = withGround.filter((p) => !p.builtin), out = [];
  const pic = { 'Treasure pen': 'ridge', 'Small treasure pen': 'ridge', 'Electric pen': 'ridge', 'Crystal pen': 'ridge', 'Island treasure': 'pond', 'Gap with bridge parts': 'plateau', 'Hill with a ramp': 'mesa', 'Pond with an island': 'pond', Canyon: 'trench', Crater: 'crater', 'Terraced hill': 'terraced', 'Small arena': 'ridge', 'River bend': 'trench', 'Ledge with stairs': 'stairs', 'Two ledges with a gap': 'plateau', 'Sunken garden': 'pit', 'Lake with a beach': 'pond', 'Mountain with a path': 'spiral' };
  // S134: ready-made pieces that ship with the editor (click one, then click the ground: it pastes like a copy - R turns, M mirrors, [ ] size)
  // S182 the small puzzles (pieces with treasures / obstacles on them) as their own group
  const readyGrid = (list) => h('div', { class: 'opgrid qs-grid' }, list.map((p) => h('button', { class: 'tbtn' + (S.qsClip && S.qsClip.name === p.name ? ' active' : ''), title: (p.about || p.name) + (p.size ? ' - ' + m(p.size[0]) + ' x ' + m(p.size[1]) : ''), onclick: () => usePiece(p.name) },
      icon(pic[p.name] || 'area'), h('span', {}, p.name))));
  const puzzles = ready.filter((p) => p.objects > 0), ground = ready.filter((p) => !(p.objects > 0));
  if (ground.length) out.push(h('div', { class: 'muted small' }, 'Ready-made pieces (click one, then click the ground)'), readyGrid(ground));
  if (puzzles.length) out.push(h('div', { class: 'muted small' }, 'Small puzzles (with a treasure and an obstacle)'), readyGrid(puzzles));
  if (mine.length) out.push(h('div', { class: 'muted small' }, 'Your saved pieces (paste in any map)'), h('div', { class: 'qs-pieces' }, mine.map((p) => h('div', { class: 'row' },
    button(p.name + (p.size ? ' (' + m(p.size[0]) + ' x ' + m(p.size[1]) + (p.objects ? ', ' + p.objects + ' objects' : '') + ')' : ''), () => usePiece(p.name), 'mini grow'),
    button('×', async () => { if (await confirmBox('Delete the piece "' + p.name + '"?')) { await fetch('/api/pieces/' + encodeURIComponent(p.name), { method: 'DELETE' }); await refreshPieces(); choose(); } }, 'mini')))));
  return out;
}
// S124: the ground as it was when the map was opened (for Draw an area > Restore); only while the map keeps that size
let ORIG = null;
on('project-opened', () => { const T = S.terrain; ORIG = T ? { n: T.n, ox: T.origin[0], oy: T.origin[1], h: T.h.slice(), water: T.water ? T.water.slice() : null, s0: T.splat ? T.splat[0].slice() : null, s1: T.splat ? T.splat[1].slice() : null } : null; });
function origFor() { const T = S.terrain; return ORIG && T && ORIG.n === T.n && ORIG.ox === T.origin[0] && ORIG.oy === T.origin[1] ? ORIG : null; }
// S113: a flat pad under each object (as big as it is + 1 m, at the ground height under its middle, soft sides); the objects stay on it;
// one Undo step for all of them
export function flattenUnder(list) {
  const T = S.terrain; if (!T) return 0;
  list = list.filter((e) => e && e.pos && e.kind !== 'module'); if (!list.length) return 0;
  let n = 0;
  for (const e of list) {
    const g = C.ents.proxies && C.ents.proxies.get(e.id), box = g ? new THREE.Box3().setFromObject(g) : null;
    const size = box && isFinite(box.min.x) ? Math.max(box.max.x - box.min.x, box.max.y - box.min.y) : 200;
    const z = Q.groundAt(T, e.pos[0], e.pos[1]);
    commit(spec({ kind: 'pad', at: [e.pos[0], e.pos[1]], baseZ: z, absTop: z, width: Math.min(Math.max(size + 100, 200), 4000), length: 0, outline: 'round', sides: 'soft', soft: 250, noPaint: true }), 'flatten under ' + (e.name || 'it'), true);
    n++;
  }
  if (n > 1) mergeUndo(n, 'flatten the ground under ' + n + ' objects');
  last = null; drawPreview();
  log('flattened the ground under ' + (n === 1 ? list[0].name || 'it' : n + ' objects'), 'ok');
  return n;
}
// W3 the cells under objects and models (their box seen from above + 30 cm): a height brush with 'Leave objects alone' does not change them
export function objectMask() {
  const T = S.terrain; if (!T) return null;
  const n = T.n, c = T.cell, x0 = T.origin[0], y0 = T.origin[1], mask = new Uint8Array(n * n), box = new THREE.Box3(), bb = new THREE.Box3();
  for (const e of S.project.entities || []) {
    const g = C.ents.proxies && C.ents.proxies.get(e.id); if (!g || !e.pos) continue;
    box.makeEmpty(); g.traverse((o) => { if (o.isMesh && o.geometry) { o.updateMatrixWorld(); if (!o.geometry.boundingBox) o.geometry.computeBoundingBox(); box.union(bb.copy(o.geometry.boundingBox).applyMatrix4(o.matrixWorld)); } });
    if (box.isEmpty()) continue;
    const j0 = Math.max(0, Math.floor((box.min.x - 30 - x0) / c)), j1 = Math.min(n - 1, Math.ceil((box.max.x + 30 - x0) / c));
    const i0 = Math.max(0, Math.floor((-box.max.y - 30 - y0) / c)), i1 = Math.min(n - 1, Math.ceil((-box.min.y + 30 - y0) / c));
    for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) mask[i * n + j] = 1;
  }
  return mask;
}
// W3 'Ground meets it': the ground under each selected object / model goes to its foot (the bottom of its model), along its own outline
// (a long wall too), blending into the ground around it over 2.5 m; one Undo step
export function groundMeets(list) {
  const T = S.terrain; if (!T) return 0;
  let n = 0;
  for (const e of list.filter((x) => x && x.pos && x.kind !== 'module')) {
    const g = C.ents.proxies && C.ents.proxies.get(e.id); if (!g) continue;
    g.updateMatrixWorld(true);
    const inv = g.matrixWorld.clone().invert(), lb = new THREE.Box3(), wb = new THREE.Box3(), bb = new THREE.Box3();
    g.traverse((o) => { if (o.isMesh && o.geometry && !o.userData.picture) { if (!o.geometry.boundingBox) o.geometry.computeBoundingBox(); lb.union(bb.copy(o.geometry.boundingBox).applyMatrix4(inv.clone().multiply(o.matrixWorld))); wb.union(bb.copy(o.geometry.boundingBox).applyMatrix4(o.matrixWorld)); } });
    if (lb.isEmpty()) continue;
    const corners = [[lb.min.x - 30, lb.min.y - 30], [lb.max.x + 30, lb.min.y - 30], [lb.max.x + 30, lb.max.y + 30], [lb.min.x - 30, lb.max.y + 30]]
      .map(([x, y]) => { const v = new THREE.Vector3(x, y, lb.min.z).applyMatrix4(g.matrixWorld); return [v.x, -v.y]; });
    const foot = wb.min.z;
    commit(spec({ kind: 'area', action: 'flat', poly: corners, baseZ: foot, absTop: foot, sides: 'soft', soft: 250, noPaint: true, turn: 0, outline: 'round', length: 0, exact: false }), 'ground meets ' + (e.name || 'it'), true);
    n++;
  }
  if (n > 1) mergeUndo(n, 'ground meets ' + n + ' objects');
  last = null; drawPreview();
  if (n) log('the ground meets the foot of ' + (n === 1 ? list[0].name || 'it' : n + ' objects / models') + ' (Ctrl+Z takes it back)', 'ok');
  return n;
}
// S105: copy the ground inside the outline, then the Paste shape follows the mouse
export function copyArea(poly) {
  const c = Q.copyArea(S.terrain, poly), q = qs();
  copyObjects(c, poly);
  S.qsClip = c; q.kind = 'stamp'; q.turn = 0; q.mirror = false; q.stampScale = 1; q.raise = 0; q.heightScale = 1; last = null;
  log('copied ' + m(c.size[0]) + ' x ' + m(c.size[1]) + ' of ground' + (c.water && c.water.some((v) => v) ? ' (with water)' : '') + (c.objs.length ? ' with ' + c.objs.length + ' object(s) on it' : '') + ' - click where to paste it (R turns, M mirrors, [ ] size)', 'ok');
  redraw();
  return c;
}

// the outline lines on the map + the ghost (the finished shape, see-through, before you click)
let lines = [], ghost = null, ghostKey = '', ghostT = 0;
function clearLines() { for (const l of lines) { C.vp.helpers.remove(l); l.geometry.dispose(); } lines = []; }
function clearGhost() { if (ghost) { C.vp.helpers.remove(ghost); ghost.geometry.dispose(); ghost = null; } ghostKey = ''; }
function drawGhost(sp) {
  const key = JSON.stringify(sp, (k, v) => (k === 'clip' ? (v || {}).id : k === 'orig' ? !!v : v)); if (key === ghostKey) return;
  if (performance.now() - ghostT < 90) { clearTimeout(drawGhost._t); drawGhost._t = setTimeout(() => drawPreview(), 100); return; }
  ghostT = performance.now(); clearGhost(); ghostKey = key;
  const T = S.terrain, n = T.n, work = { n, cell: T.cell, origin: T.origin, h: T.h.slice() };
  const r = Q.applyShape(work, sp);
  const rows = r[1] - r[0] + 1, cols = r[3] - r[2] + 1, st = Math.max(1, Math.ceil(Math.max(rows, cols) / 140));   // at most ~140 x 140 points
  const ni = Math.floor((rows - 1) / st) + 1, nj = Math.floor((cols - 1) / st) + 1, pos = new Float32Array(ni * nj * 3), alpha = new Float32Array(ni * nj);
  let any = false, down = 0, up = 0;
  for (let a = 0; a < ni; a++) for (let b = 0; b < nj; b++) {
    const i = r[0] + a * st, j = r[2] + b * st, id = i * n + j, k = a * nj + b, dd = work.h[id] - T.h[id], d = Math.abs(dd);
    if (dd < -3) down += d; else if (dd > 3) up += d;
    const v = U2V(T.origin[0] + j * T.cell, T.origin[1] + i * T.cell, work.h[id] + 6);
    pos[k * 3] = v.x; pos[k * 3 + 1] = v.y; pos[k * 3 + 2] = v.z; alpha[k] = d > 3 ? 1 : 0; if (d > 3) any = true;
  }
  if (!any) return;
  const idx = [];
  for (let a = 0; a < ni - 1; a++) for (let b = 0; b < nj - 1; b++) {
    const k = a * nj + b; if (!(alpha[k] || alpha[k + 1] || alpha[k + nj] || alpha[k + nj + 1])) continue;
    idx.push(k, k + nj, k + 1, k + 1, k + nj, k + nj + 1);
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setIndex(idx); g.computeVertexNormals();
  // a shape that mostly digs (pit, pond, trench) lies under today's ground: drawn through it, so you see the hole
  const digs = down > up;
  ghost = new THREE.Mesh(g, new THREE.MeshLambertMaterial({ color: digs ? '#7fc4ff' : '#ffe066', transparent: true, opacity: digs ? 0.5 : 0.42, depthWrite: false, depthTest: !digs, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2 }));
  ghost.renderOrder = 14; C.vp.helpers.add(ghost);
}
function lineOf(xyz, color, closed, opacity = 1) {
  const g = new THREE.BufferGeometry().setFromPoints(xyz.map(([x, y, z]) => U2V(x, y, z)));
  const l = new (closed ? THREE.LineLoop : THREE.Line)(g, new THREE.LineBasicMaterial({ color, depthTest: false, transparent: opacity < 1, opacity }));
  l.renderOrder = 16; C.vp.helpers.add(l); lines.push(l); return l;
}
const ground = (x, y) => C.tv.heightAt(x, y);
export function drawPreview() {
  if (!C) return;
  clearLines();
  if (!S.terrain || S.tool !== 'terrain' || !S.terra || S.terra.mode !== 'quick') { clearGhost(); return; }
  const q0 = qs(), c0 = Q.shapeClass(q0.kind);
  if ((c0 === 'point' && !(drag ? drag.start : hover)) || (c0 === 'line' && !(pts.length && (hover || q0.curvy))) || (c0 === 'area' && (pts.length + (hover ? 1 : 0) < 3 || ['smooth', 'walkable', 'paint', 'natural', 'copy', 'layer'].includes(q0.action)))) clearGhost();
  const q = qs(), cls = Q.shapeClass(q.kind), T = S.terrain, lift = 20;
  if (cls === 'point') {
    const c = drag ? drag.start : hover; if (!c) return;
    if (q.kind === 'stamp' && !S.qsClip) return;
    const sp = spec({ at: [c[0], c[1]], baseZ: c[2] }); if (drag && drag.width && q.kind !== 'stamp') sp.width = drag.width;
    drawGhost(sp);
    const top = Q.topHeight(T, sp);
    const ring = Q.outlinePoints(sp).map(([x, y]) => [x, y, top != null ? top + lift : ground(x, y) + lift]);
    lineOf(ring, '#ffe066', true);
    // S139: where the objects of a paste land (small rings, at most 60)
    if (q.kind === 'stamp' && (q.pasteObjects ?? true) && S.qsClip && (S.qsClip.objs || []).length) for (const o of S.qsClip.objs.slice(0, 60)) {
      const [ox, oy] = Q.stampPoint(sp, o.lx, o.ly); lineOf(Q.outlinePoints({ kind: 'hill', at: [ox, oy], width: 80, outline: 'round' }).map(([x, y]) => [x, y, ground(x, y) + lift + 30]), '#ffffff', true);
    }
    const reach = Q.previewReach(T, sp);
    if (reach > 0) lineOf(Q.outlinePoints(sp, reach).map(([x, y]) => [x, y, ground(x, y) + lift]), '#ffe066', true, 0.45);
    if (top == null && ['hill', 'terraced', 'dunes', 'crater'].includes(q.kind)) lineOf([[c[0], c[1], c[2]], [c[0], c[1], c[2] + Math.abs(q.height)]], '#ffe066', false);
    return;
  }
  if (cls === 'line' && q.curvy) {
    if (!pts.length) return;
    const all = hover ? pts.concat([hover]) : pts.slice();
    lineOf(all.map((p) => [p[0], p[1], p[2] + lift]), '#ffe066', false, 0.5);
    for (const p of pts) lineOf(Q.outlinePoints({ kind: 'hill', at: [p[0], p[1]], width: 60, outline: 'round' }).map(([x, y]) => [x, y, p[2] + lift]), '#ffffff', true);
    if (all.length >= 2 && Math.hypot(all[all.length - 1][0] - all[0][0], all[all.length - 1][1] - all[0][1]) + all.length > 100) {
      const a = all[0], b = all[all.length - 1], sp = spec(all.length >= 3 ? { pts: all.map((p) => [p[0], p[1], p[2]]), a: [a[0], a[1]], b: [b[0], b[1]], zA: a[2], zB: b[2] } : { a: [a[0], a[1]], b: [b[0], b[1]], zA: a[2], zB: b[2] });
      drawGhost(sp);
      lineOf(Q.outlinePoints(sp).map(([x, y]) => [x, y, ground(x, y) + lift]), '#ffe066', true, 0.6);
    } else clearGhost();
    return;
  }
  if (cls === 'line') {
    if (!pts.length || !hover) return;
    const a = pts[0], b = hover, sp = spec({ a: [a[0], a[1]], b: [b[0], b[1]], zA: a[2], zB: b[2] });
    if (Math.hypot(b[0] - a[0], b[1] - a[1]) >= 100) drawGhost(sp); else clearGhost();
    lineOf([[a[0], a[1], a[2] + lift], [b[0], b[1], b[2] + lift]], '#ffe066', false);
    lineOf(Q.outlinePoints(sp).map(([x, y]) => [x, y, ground(x, y) + lift]), '#ffe066', true, 0.6);
    return;
  }
  if (!pts.length) return;                    // nothing drawn before the first corner
  const all = hover ? pts.concat([hover]) : pts.slice();
  lineOf(all.map((p) => [p[0], p[1], p[2] + lift]), '#ffe066', false);
  if (all.length >= 3 && !['smooth', 'walkable', 'paint', 'natural', 'copy', 'layer'].includes(q.action)) drawGhost(spec({ poly: areaPoly(q, all), baseZ: pts[0][2] }));
  if (all.length >= 3 && q.roundArea && !['copy', 'wall'].includes(q.action)) { const sp = areaPoly(q, all); lineOf(sp.concat([sp[0]]).map(([x, y]) => [x, y, ground(x, y) + lift]), '#ffe066', false, 0.7); }
  if (all.length >= 3) lineOf([[all[all.length - 1][0], all[all.length - 1][1], all[all.length - 1][2] + lift], [all[0][0], all[0][1], all[0][2] + lift]], '#ffe066', false, 0.45);
  for (const p of pts) lineOf(Q.outlinePoints({ kind: 'hill', at: [p[0], p[1]], width: 60, outline: 'round' }).map(([x, y]) => [x, y, p[2] + lift]), '#ffffff', true);
}
export function clear() { pts = []; drag = null; hover = null; if (C) { clearLines(); clearGhost(); } }
const closeTo = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) < Math.max(150, (C.vp.camera.position.distanceTo(U2V(...b)) || 0) * 0.025);

// ---------------------------------------------------------------------------------------------------------------- mouse + keys
export function down(p) {
  if (!p) return;
  if (S.qsTakeTop) { S.qsTakeTop = false; qs().top = Math.round(p[2]); qs().exact = true; log('top height ' + (p[2] / 100).toFixed(2) + ' m (taken from the ground)'); redraw(); return; }
  const q = qs(), cls = Q.shapeClass(q.kind);
  if (cls === 'point') { drag = { start: p, width: 0 }; drawPreview(); return; }
  if (cls === 'line' && q.curvy) {
    if (pts.length >= 2 && closeTo(p, pts[pts.length - 1])) { finishCurve(); return; }     // the last point clicked again: done
    pts.push(p); drawPreview(); hintOnly(); return;
  }
  if (cls === 'line') {
    if (!pts.length) { pts = [p]; drag = { start: p }; drawPreview(); hintOnly(); return; }
    const a = pts[0]; pts = []; drag = null; placeLine(a, p); drawPreview(); redraw(); return;
  }
  if (pts.length >= 3 && closeTo(p, pts[0])) { finishArea(); return; }
  pts.push(p); drawPreview(); hintOnly();
}
let hintT = 0;
export function move(p) {
  hover = p;
  if (C && C.toolHint && performance.now() - hintT > 120) { hintT = performance.now(); C.toolHint(); }
  if (drag && p && Q.shapeClass(qs().kind) === 'point') {
    const d = Math.hypot(p[0] - drag.start[0], p[1] - drag.start[1]);
    drag.width = d > 50 ? Math.max(100, Math.round(d * 2 / 25) * 25) : 0;
  }
  drawPreview();
}
export function up(p) {
  const q = qs(), cls = Q.shapeClass(q.kind);
  if (cls === 'point' && drag) {
    const d = drag; drag = null;
    if (d.width && q.kind !== 'stamp') { q.width = d.width; if (q.length) q.length = 0; }
    placeAt(d.start); drawPreview(); redraw(); return;
  }
  if (cls === 'line' && !q.curvy && drag && pts.length === 1 && p && Math.hypot(p[0] - pts[0][0], p[1] - pts[0][1]) > 100) {
    const a = pts[0]; pts = []; drag = null; placeLine(a, p); drawPreview(); redraw(); return;
  }
  drag = null;
}
function finishCurve() { const list = pts; pts = []; placeCurve(list); drawPreview(); redraw(); }
function finishArea() { const poly = pts; pts = []; placeArea(poly); drawPreview(); redraw(); }
// true = the key was used here
export function key(e) {
  const q = qs(), cls = Q.shapeClass(q.kind);
  if (e.key === 'Escape' && (pts.length || drag)) { pts = []; drag = null; drawPreview(); hintOnly(); log('shape cancelled'); return true; }
  if (e.key === 'Enter' && cls === 'area' && pts.length >= 3) { finishArea(); return true; }
  if (e.key === 'Enter' && cls === 'line' && q.curvy && pts.length >= 2) { finishCurve(); return true; }
  if (e.key === 'Backspace' && (cls === 'area' || (cls === 'line' && q.curvy)) && pts.length) { pts.pop(); drawPreview(); hintOnly(); return true; }
  if ((e.key === 'r' || e.key === 'R') && cls === 'point' && !e.metaKey && !e.ctrlKey) { q.turn = ((q.turn + (e.shiftKey ? -15 : 15) + 540) % 360) - 180; drawPreview(); redraw(); return true; }
  if ((e.key === 'm' || e.key === 'M') && q.kind === 'stamp' && !e.metaKey && !e.ctrlKey) { q.mirror = !q.mirror; drawPreview(); redraw(); log(q.mirror ? 'mirrored' : 'not mirrored'); return true; }
  if ((e.key === '[' || e.key === ']') && q.kind === 'stamp') { q.stampScale = Math.max(0.25, Math.min(3, Math.round((q.stampScale ?? 1) * (e.key === ']' ? 1.1 : 1 / 1.1) * 100) / 100)); drawPreview(); redraw(); log('paste at ' + Math.round(q.stampScale * 100) + ' % size'); return true; }
  if ((e.key === '[' || e.key === ']') && cls !== 'area') { q.width = Math.max(100, Math.min(8000, Math.round(q.width * (e.key === ']' ? 1.2 : 1 / 1.2) / 25) * 25)); drawPreview(); redraw(); log('shape ' + m(q.width) + ' wide'); return true; }
  return false;
}
// the line under the map
export function statusHint() {
  const q = qs(), cls = Q.shapeClass(q.kind), name = q.kind === 'area' ? 'area (' + q.action + ')' : (NAME[q.kind] || q.kind).toLowerCase();
  if (q.kind === 'stamp') return S.qsClip ? 'Click to paste' + (q.turn ? ' (turned ' + q.turn + '°)' : '') + (q.mirror ? ' (mirrored)' : '') + ' · R = turn · M = mirror · [ ] = size · Ctrl+Z = undo' : 'Draw an area > Copy first';
  if (cls === 'point') {
    let at = '';
    if (hover && S.terrain) { const top = Q.topHeight(S.terrain, spec({ at: [hover[0], hover[1]], baseZ: hover[2] })); if (top != null) at = ' · ' + (['pit', 'pond'].includes(q.kind) ? 'bottom' : 'top') + ' at ' + (top / 100).toFixed(2) + ' m'; }
    return 'Click to place a ' + name + (drag && drag.width ? ' ' + m(drag.width) + ' wide' : '') + at + ' · drag = size · [ ] = size · R = turn · Ctrl+Z = undo';
  }
  if (cls === 'line' && q.curvy) return pts.length ? pts.length + ' points · Enter or click the last point = finish · Backspace = undo a point · Esc = cancel' : 'Click the points of the curvy ' + name + ' · Enter = finish';
  if (cls === 'line') return pts.length ? 'Click where the ' + name + ' ends · Esc = cancel' : 'Click where the ' + name + ' starts (or press, drag and let go) · [ ] = width';
  return pts.length ? pts.length + ' corners · click the first corner or Enter = finish · Backspace = undo a corner · Esc = cancel' : 'Click the corners of the ' + name + ' · Enter = finish';
}
export const _state = () => ({ live: live(), pts: pts.length, drag: !!drag, lines: lines.length, ghost: ghost ? ghost.geometry.index.count / 3 : 0 });
