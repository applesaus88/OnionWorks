// Editor v1.0: object library with pictures, thumbnail renderer, start screen, waypoints, game-map editing, test / export / import of mods.
import { jobView } from './jobview.js';
import * as LB from './loadbar.js';
import * as UEG from './uegate.js';
import * as THREE from 'three';
import { S, on, emit, markDirty, pushUndo, setSelection, entityById, mergeUndo } from './state.js';
import { testLabel, intoText, installedText, isRyujinx, relabelMenus } from './target.js';
import { api } from './api.js';
import { snapOn, snapXY } from './entities.js';
import { statusPill, runPlayCheck, headline, rowsView } from './playcheck.js';
import { h, log, dialog, button, select, checkbox, textfield, numfield, section, add, $, niceNumber, foldSection } from './util.js';
import { U2V, V2U } from './viewport.js';
import * as HK from './hack.js';
import * as DM from './decorate_math.js';
import * as FAV from './favorites.js';
import { TransformControls } from 'three/addons/controls/TransformControls.js';

let C = null;
export function initV1(ctx) { C = ctx; }

// ---------------------------------------------------------------- library
export const LIB = { items: [], groups: [], byCls: new Map(), ready: false };
const iconCache = new Map();      // key -> THREE.Texture
export async function loadLibrary() {
  try {
    const r = await fetch('/api/library').then((x) => x.json());
    if (r.error) throw new Error(r.error);
    LIB.items = r.items; LIB.groups = r.groups; LIB.byCls = new Map(r.items.map((i) => [i.cls, i])); LIB.ready = true;
    for (const x of r.extra || []) if (!LIB.byCls.has(x.cls)) {          // only dropped / carried in the game: names + pictures; treasures are placeable like the others
      LIB.byCls.set(x.cls, x);
      if (!x.noPlace) { x.desc = 'In the game only enemies drop this treasure; here you can place it like any other.'; LIB.items.push(x); }
    }
    emit('library-loaded');
    if (r.icons && !r.icons.cached) { await fetch('/api/icons/prepare', { method: 'POST' }); setTimeout(loadLibrary, 15000); }
    bakeThumbnails();
  } catch (e) { log('object library: ' + e.message, 'error'); }
}
export function niceName(e) {
  if (e.marker === 'note') return 'Note: ' + String((e.props && e.props.text) || '').slice(0, 30);
  if (e.marker) return { player_start: 'Captain start', oatchi_start: 'Oatchi start', ship: 'Ship', cave_exit: 'Cave exit', camera_bookmark: 'Camera bookmark' }[e.marker] || e.marker;
  const it = e.cls && libItem(e.cls);
  if (!it && e.kind === 'prop' && /^SM_/.test(e.name || '')) return friendlyMesh(e.name);      // 2026-10-30: the Inspector said 'SM_stg_Area001_Pergola01'
  return it ? it.name : (e.name || e.cls || '?');
}
// a game model's file name as words, the same as the asset browser (backend gamemeshes.friendly): 'SM_stg_Area003_BeachRock05' -> 'Beach rock 5'
const KEEP_SUFFIX = /^(PT\d+|M\d+|S\d+|L\d+|Soft|Sand|Ground|Wall|Top|Wet|Dry|Moss|Red|Green|Blue|White|Black|Yellow|Small|Big|Large|Base|Off|On|Broken|Half|Back|Side|Front|Left|Right|A|B|C|D)$/;
export function friendlyMesh(name) {
  let n = String(name).replace(/^SM_(stg_|CMA_T\d+_(DC|RM)_|CMA_T\d+_)?/, '').replace(/^Area\d+_/, '').replace(/^[A-Z]{2}\d{2}_(?=[A-Z])/, '');
  const parts = n.split('_');
  while (parts.length > 1 && /\d$/.test(parts[parts.length - 2]) && parts[parts.length - 1].length >= 4 && !KEEP_SUFFIX.test(parts[parts.length - 1])) parts.pop();
  n = parts.join(' ').replace(/(?<=[a-z])(?=[A-Z])/g, ' ').replace(/\s*0*(\d+)/g, ' $1').trim();
  return n ? n[0].toUpperCase() + n.slice(1).toLowerCase() : String(name);
}
export function iconKey(it) { return it ? (it.icon || ((it.mesh && it.thumbKey) ? it.thumbKey : it.mesh ? it.short : null)) : null; }
const done = new Set();
// pictures for the picture pickers: an object class ('/Game/…/GOtaDuckL.GOtaDuckL_C' or 'GOtaDuckL') -> {img, glyph}; a map -> the game's photo / radar map
export function libItem(cls) {
  if (!cls) return null;
  const short = String(cls).split('/').pop().split('.')[0];
  return LIB.byCls.get(cls) || LIB.items.find((i) => i.short === short) || null;
}
export function clsPic(cls) { const it = libItem(cls); return { img: it ? iconUrl(it) : null, glyph: (it && it.glyph) || '▫' }; }
export function mapPic(id, kind = 'photo', mode) { return id ? '/api/map-pic/' + encodeURIComponent(String(id).split('/').pop()) + '.jpg?kind=' + kind + (mode ? '&mode=' + mode : '') : null; }
export const PIKMIN_PICS = { Red: 'GPikminRed', Blue: 'GPikminBlue', Yellow: 'GPikminYellow', Purple: 'GPikminPurple', White: 'GPikminWhite', Rock: 'GPikminRock', Wing: 'GPikminWing', Ice: 'GPikminIce', Photon: 'GPikminPhoton' };
export function pikminPic(col) { return PIKMIN_PICS[col] ? '/api/icon/' + PIKMIN_PICS[col] + '.png' : null; }
export function mapThumb(id, mode) {                // the game's own photo of a map (radar map when it has none), for map lists
  return h('img', { class: 'mapthumb', loading: 'lazy', alt: '', src: mapPic(id, 'photo', mode), onerror: (ev) => { const t = ev.target; if (!t.dataset.r) { t.dataset.r = 1; t.src = mapPic(id, 'radar'); } else t.classList.add('none'); } });
}
export function iconUrl(it) { const k = iconKey(it); return k ? '/api/icon/' + encodeURIComponent(k) + '.png' + (done.has(k) ? '?v=1' : '') : null; }
export function glyphCanvas(glyph, color, size = 128) {
  const c = document.createElement('canvas'); c.width = c.height = size; const x = c.getContext('2d');
  x.fillStyle = color || '#888'; x.globalAlpha = 0.9; const r = size * 0.18;
  x.beginPath(); x.roundRect(size * 0.08, size * 0.08, size * 0.84, size * 0.84, r); x.fill();
  x.globalAlpha = 1; x.fillStyle = '#fff'; x.font = 'bold ' + Math.round(size * 0.5) + 'px -apple-system, "Apple Color Emoji", sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';
  x.fillText(glyph || '?', size / 2, size * 0.54); return c;
}
// <img> (or drawn symbol) for a library item
export function picture(it, size = 56) {
  const wrap = h('div', { class: 'pic', style: { width: size + 'px', height: size + 'px' } });
  const fallback = () => { const c = glyphCanvas(it && it.glyph ? it.glyph[0] : (it ? (it.name || '?')[0] : '?'), it && it.glyph ? it.glyph[1] : (it ? it.color : '#888'), size * 2); c.style.width = c.style.height = size + 'px'; wrap.replaceChildren(c); };
  const url = it && !it.glyph ? iconUrl(it) : null;
  if (!url) { fallback(); return wrap; }
  const img = h('img', { src: url, loading: 'lazy', draggable: false, style: { width: size + 'px', height: size + 'px' } });
  img.onerror = () => { if (it.mesh && !done.has(iconKey(it))) { wrap.dataset.wait = iconKey(it); } fallback(); };
  wrap.append(img); return wrap;
}
on('thumb-ready', (k) => document.querySelectorAll('.pic[data-wait="' + CSS.escape(k) + '"]').forEach((w) => { w.removeAttribute('data-wait'); const img = h('img', { src: '/api/icon/' + encodeURIComponent(k) + '.png?v=' + Date.now(), style: { width: w.style.width, height: w.style.height } }); w.replaceChildren(img); }));

// thumbnails for objects without a game icon: rendered from their own 3D model, once, stored by the backend
let baking = false;
async function bakeThumbnails() {
  if (baking) return; baking = true;
  const todo = [];
  for (const it of LIB.items) {
    if (!it.mesh || it.icon) continue;
    const k = iconKey(it); if (!k || done.has(k)) continue;
    const ok = await fetch('/api/icon/' + encodeURIComponent(k) + '.png', { method: 'HEAD' }).then((r) => r.ok).catch(() => false);
    if (ok) { done.add(k); continue; }
    todo.push(it);
  }
  if (!todo.length) { baking = false; return; }
  const W = 160;
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setSize(W, W); renderer.setClearColor(0x000000, 0);
  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xffffff, 0x445566, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 1.6); sun.position.set(-1, -2, 3); scene.add(sun);
  const cam = new THREE.PerspectiveCamera(30, 1, 1, 1e6); cam.up.set(0, 0, 1);
  let st = $('#st-pics'); if (!st) { st = h('span', { id: 'st-pics' }); $('#statusbar').append(st); }
  st.textContent = 'preparing pictures of ' + todo.length + ' objects…';
  const meshes = [...new Set(todo.map((i) => i.mesh))];
  for (let i = 0; i < meshes.length; i += 60) { try { await api.prepareProps(meshes.slice(i, i + 60)); } catch (e) { /* some models cannot be converted */ } st.textContent = 'preparing pictures ' + Math.min(i + 60, meshes.length) + '/' + meshes.length; }
  let n = 0;
  for (const it of todo) {
    n++; st.textContent = 'pictures ' + n + '/' + todo.length;
    try {
      const geo = await C.ents.gameGeo(it.mesh);
      geo.computeBoundingBox(); geo.computeBoundingSphere();
      const col = new THREE.Color(it.color || '#bbbbbb').lerp(new THREE.Color('#d8d4cc'), 0.55);
      const mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: col, roughness: 0.75, metalness: 0.05, side: THREE.DoubleSide }));
      if (it.model && it.model.stand) mesh.rotation.x = THREE.MathUtils.degToRad(it.model.stand[2]);      // paper bags: the file is the fallen bag
      scene.add(mesh); mesh.updateMatrixWorld();
      const s = new THREE.Box3().setFromObject(mesh).getBoundingSphere(new THREE.Sphere()); const c = s.center, r = Math.max(s.radius, 1);
      const d = r / Math.sin(THREE.MathUtils.degToRad(15)) * 1.02;
      cam.position.set(c.x + d * 0.62, c.y - d * 0.62, c.z + d * 0.48); cam.lookAt(c); cam.near = d / 50; cam.far = d * 4; cam.updateProjectionMatrix();
      renderer.render(scene, cam);
      const blob = await new Promise((res) => renderer.domElement.toBlob(res, 'image/png'));
      scene.remove(mesh); mesh.material.dispose();
      const k = iconKey(it);
      await fetch('/api/icon/' + encodeURIComponent(k), { method: 'PUT', body: blob });
      done.add(k); emit('thumb-ready', k);
    } catch (e) { /* model not convertible: the drawn symbol stays */ }
    await new Promise((r) => setTimeout(r, 15));
  }
  renderer.dispose(); st.textContent = '';
  baking = false; log('object pictures ready (' + todo.length + ' rendered from the game models)');
}

// texture for the viewport sprite above an entity
export function iconTexture(it) {
  const key = it ? (it.glyph ? 'g:' + it.glyph[0] + it.glyph[1] : iconKey(it)) : null;
  if (!key) return null;
  if (iconCache.has(key)) return iconCache.get(key);
  let tex;
  if (it.glyph) tex = new THREE.CanvasTexture(glyphCanvas(it.glyph[0], it.glyph[1], 128));
  else {
    tex = new THREE.Texture(); const img = new Image();
    img.onload = () => { tex.image = img; tex.needsUpdate = true; };
    img.onerror = () => { tex.image = glyphCanvas((it.name || '?')[0], it.color, 128); tex.needsUpdate = true; };
    img.src = iconUrl(it);
  }
  tex.colorSpace = THREE.SRGBColorSpace; iconCache.set(key, tex); return tex;
}
on('thumb-ready', (k) => { iconCache.delete(k); if (S.project) C.ents.rebuildAll(); });

// ---------------------------------------------------------------- Objects panel (left)
// user 2026-12-05: "remove the most used category since we now have a favorite category": the list starts on the Favourites
let libGroup = 'Favourites', libQ = '';
const ACTION_ITEMS = { 'action:invisible-block': { cls: 'action:invisible-block', short: 'invisible-block', name: 'Invisible wall', group: 'Walls & gates', category: 'Marker', glyph: ['', '#a05cff'], count: 0, maps: [],
  desc: 'Your own box, purple in the editor and not seen in the game: it blocks the Captain and the Pikmin. It appears in the middle of the view; move, turn and size it like any object.', run: () => addInvisibleBlock() } };
let libSort = (() => { try { return localStorage.getItem('p4me.libsort') || 'family'; } catch (e) { return 'family'; } })();
// the base name of an object: "Gate (Switch Blue)" -> "Gate", "Paper bag (Small)" -> "Paper bag", "Pellet posy 5" -> "Pellet posy"
// S116: the last 8 objects picked, as a row of small pictures at the top (remembered on this computer)
let recent = (() => { try { return JSON.parse(localStorage.getItem('p4me.recent') || '[]'); } catch (e) { return []; } })();
on('place-class', (it) => {
  if (!it || !it.cls) return;
  recent = [it.cls, ...recent.filter((c) => c !== it.cls)].slice(0, 8);
  try { localStorage.setItem('p4me.recent', JSON.stringify(recent)); } catch (e) { /* not kept */ }
});
export const recentClasses = () => recent.slice();
const kindOf = (name) => String(name || '').replace(/\s*\(.*$/, '').replace(/\s+\d+(\s*cm)?$/i, '').trim();
export function buildObjects() {
  const root = h('div', { class: 'objects' });
  if (!LIB.ready) return h('div', { class: 'muted' }, 'Loading the object library…');
  const custom = customItems();
  const all = custom.concat(BASE_ITEMS, isEditMap() ? [] : MARKER_ITEMS, Object.values(ACTION_ITEMS), LIB.items);       // a whole base; own maps: start / ship / exit markers too
  const count = (g) => all.filter((i) => i.group === g).length;
  const search = h('input', { type: 'search', placeholder: 'Search objects…', value: libQ, oninput: (e) => { libQ = e.target.value; grid.replaceChildren(...tiles()); } });
  // a dropdown instead of 18 chips, and a sort order (user 2026-10-19: "make this a dropdown menu" + "sort this on alphabetical or on species")
  const groupSel = h('select', { class: 'libgroup', title: 'What kind of objects to show', onchange: (e) => { libGroup = e.target.value; libQ = ''; C.showLeft('Objects'); } },
    [h('option', { value: 'Favourites', selected: libGroup === 'Favourites' }, '★ Favourites')].concat(LIB.groups.filter((g) => count(g.name)).map((g) => h('option', { value: g.name, selected: g.name === libGroup }, g.name + '  (' + count(g.name) + ')'))));
  const sortSel = h('select', { class: 'libsort', title: 'Order of the pictures', onchange: (e) => { libSort = e.target.value; try { localStorage.setItem('p4me.libsort', libSort); } catch (x) { /* not kept */ } grid.replaceChildren(...tiles()); } },
    [['family', 'By family / kind'], ['az', 'A to Z'], ['used', 'Most used in the game']].map(([v, l]) => h('option', { value: v, selected: v === libSort }, l)));
  const chips = h('div', { class: 'libpick' }, groupSel, libGroup === 'Favourites' && !libQ ? null : sortSel);
  const tiles = () => {
    const f = libQ.toLowerCase();
    if (!f && libGroup === 'Favourites') {                   // the four favourite lists (user 2026-12-05), on this computer for every map
      const L = FAV.favLists(all), out = [];
      // (2026-12-08 "don't put text everywhere": empty lists are left out; one hint only when there are no favourites at all)
      for (const [k, title] of FAV.LISTS) {
        if (!L[k].length) continue;
        out.push(h('div', { class: 'famhead' }, title, h('span', { class: 'muted' }, ' ' + L[k].length)));
        out.push(...L[k].map((x) => (x.it ? tile(x.it) : decoTile(x))));
      }
      if (!out.length && !L.other.length) out.push(h('div', { class: 'muted small favempty' }, 'Press the star on any object to keep it here. Pick a group above to see everything.'));
      if (L.other.length) out.push(h('div', { class: 'famhead' }, 'Other favourites', h('span', { class: 'muted' }, ' ' + L.other.length)), ...L.other.map((x) => tile(x.it)));
      return out;
    }
    let list = all.filter((i) => (f ? (i.name + ' ' + i.short + ' ' + i.cls).toLowerCase().includes(f) : i.group === libGroup)).slice(0, 500);
    const byName = (a, b) => a.name.localeCompare(b.name, 'en', { sensitivity: 'base', numeric: true });
    if (libSort === 'az') list = list.slice().sort(byName);
    if (libSort !== 'family') return list.map(tile);
    // by family: creatures by their Piklopedia family, everything else by its base name (all gates together, all paper bags together); one heading per family
    const fam = (it) => it.family || (it.group === 'Enemies' || it.category === 'Enemy' ? 'Other creatures' : it.group === 'Treasures' ? '' : kindOf(it.name));
    const groups = new Map();
    for (const it of list.slice().sort(byName)) { const k = fam(it); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(it); }
    const keys = [...groups.keys()].sort((a, b) => (a === 'Other creatures') - (b === 'Other creatures') || a.localeCompare(b));
    const many = keys.filter((k) => groups.get(k).length > 1);
    if (many.length < 2) return list.slice().sort(byName).map(tile);        // nothing to group (treasures): A to Z
    const single = keys.filter((k) => groups.get(k).length === 1);
    const out = [];
    for (const k of many) out.push(h('div', { class: 'famhead' }, k + (groups.get(k)[0].family ? ' family' : ''), h('span', { class: 'muted' }, ' ' + groups.get(k).length)), ...groups.get(k).map(tile));
    if (single.length) out.push(h('div', { class: 'famhead' }, libGroup === 'Enemies' || f ? 'Others' : 'More', h('span', { class: 'muted' }, ' ' + single.length)), ...single.map((k) => groups.get(k)[0]).sort(byName).map(tile));
    return out;
  };
  const tile = (it) => h('div', { class: 'tile' + (S.placeClass === it.cls ? ' sel' : ''), title: it.name + '\n' + it.short + (it.count ? '\nused ' + it.count + '× in the game' : '') + (it.desc ? '\n' + it.desc : '') + '\nClick: place with the mouse · Double-click: place at the view centre · Drag onto the map',
      draggable: true, ondragstart: (e) => { e.dataTransfer.setData('text/p4cls', it.cls); },
      onclick: () => { if (it.run) { it.run(); return; } S.placeClass = it.cls; emit('place-class', it); C.setTool('place'); grid.querySelectorAll('.tile.sel').forEach((t) => t.classList.remove('sel')); },
      ondblclick: () => { if (!it.run) placeAtView(it); } }, picture(it, 58), h('div', { class: 'tname' }, it.name), it.custom ? h('div', { class: 'tbadge' }, it.custom === 'apex' ? 'custom' : 'yours') : null,
      FAV.listOfItem(it) || FAV.isFav(it.cls) ? FAV.starButton(h, it.cls, it.name, { small: true, after: () => { if (libGroup === 'Favourites' && !libQ) grid.replaceChildren(...tiles()); } }) : null);
  // a favourite decoration (a model): click, then click the ground to put it down (as often as you like, Esc stops)
  const decoTile = (d) => { const pic = h('div', { class: 'favpic' }); import('./terrain_ui.js').then((T) => pic.append(T.propPicture(d.pkg, 58))).catch(() => {});
    // (2026-12-08: a name saved as the game's code - 'Area003 Hamanigana04 ACT' - is shown as words, like the asset browser)
    const nice = /(^|\s)(Area|Cave)\d{3}\b|\bACT$|_/.test(d.name || '') ? friendlyMesh(String(d.pkg || d.name).split('/').pop().split('.')[0].replace(/[ _]ACT$/, '')) : d.name;
    return h('div', { class: 'tile', title: nice + '\nClick, then click the ground to place it (Esc stops)', onclick: () => placeFavDecoration(d) }, pic, h('div', { class: 'tname' }, nice),
      FAV.starButton(h, d.pkg, d.name, { small: true, after: () => { if (libGroup === 'Favourites' && !libQ) grid.replaceChildren(...tiles()); } })); };
  const grid = h('div', { class: 'tilegrid' }, tiles());
  const rec = recent.map((c) => all.find((i) => i.cls === c)).filter(Boolean);
  const recentRow = rec.length ? h('div', { class: 'librecent' }, h('div', { class: 'muted small' }, 'Recently used'),
    h('div', { class: 'recentgrid' }, rec.map((it) => h('div', { class: 'tile mini' + (S.placeClass === it.cls ? ' sel' : ''), title: it.name + '\nClick: place it · Double-click: at the view centre · Drag onto the map', draggable: true,
      ondragstart: (e) => { e.dataTransfer.setData('text/p4cls', it.cls); }, onclick: () => { S.placeClass = it.cls; emit('place-class', it); C.setTool('place'); }, ondblclick: () => placeAtView(it) }, picture(it, 36), h('div', { class: 'tname' }, it.name))))) : null;
  // the invisible block (user 2026-10-29: game invisible walls do not turn / size like the rest): your own box, purple here, collision only in the game
  add(root, h('div', { class: 'row' }, search), recentRow, chips, grid,
    h('div', { class: 'hint' }, 'Pick an object, then click on the map to place it (Esc stops). Every object starts as an exact copy of a real one from the game, so all its settings are valid.'));
  return root;
}
export async function addInvisibleBlock() {
  if (!S.project || !S.name) return;
  try {
    const m = await fetch('/api/project/' + encodeURIComponent(S.name) + '/invisible-block', { method: 'POST' }).then((r) => r.json());
    if (!m || !m.id) throw new Error((m && m.error) || 'no model');
    S.project.meshes ||= [];
    if (!S.project.meshes.some((x) => x.id === m.id)) S.project.meshes.push(m);
    const t = C.vp.controls.target, x = t.x, y = -t.y;
    const e = C.ents.newEntity({ kind: 'mesh', meshId: m.id, name: 'Invisible block', category: 'Mesh', pos: [+x.toFixed(1), +y.toFixed(1), +C.ents.groundZ(x, y).toFixed(1)], yaw: 0,
      scale: [2, 0.3, 2], props: { collision: 'complex', hidden: true, notes: '' } });      // 2 m wide, 30 cm thick, 2 m high
    C.ents.addEntities([e], 'add an invisible block'); setSelection([e.id]); markDirty('json');
    log('Invisible block added in the middle of the view: move / turn / size it with the handle (1 / 2 / 3). In the game it is not drawn, only its collision.', 'ok');
  } catch (err) { log('invisible block: ' + err.message, 'error'); }
}
on('library-loaded', () => {
  if (C && C.leftCur && C.leftCur() === 'Objects') C.showLeft('Objects');
  // a project opened before the object list arrived drew every object as a symbol (no model known yet): draw them again with their game models
  // (user 2026-10-19: "why are they all spheres and cubes again?")
  if (C && C.ents && S.project && S.project.entities && S.project.entities.length) C.ents.rebuildAll();
});
// the game kind a project-made treasure / creature is made from (its height over the floor, entities.gameLiftFor)
export function baseOfClass(cls) { const it = customItems().find((i) => i.cls === cls); return it ? it.base : null; }
// project-made treasures / enemies (designers) and Apex creatures from the library share the 'Custom' group
function customItems() {
  const P = S.project; if (!P) return [];
  const mk = (cls, name, base, kind) => { const b = libItem(base); return { cls, short: cls.split('.').pop().replace('_C', ''), name, group: 'Custom', category: kind, color: '#39d98a', icon: b && b.icon, mesh: b && !b.icon ? b.mesh : null, thumbKey: b && !b.icon ? b.short : null, glyph: b ? b.glyph : null, model: b ? b.model : null, custom: 'project', base, count: 0, maps: [] }; };
  const tc = (t) => { const n = 'GOtaP4' + String(t.id).replace(/[^A-Za-z0-9]/g, '').slice(0, 10); return '/Game/Carrot4/Placeables/Objects/Otakara/' + n + '.' + n + '_C'; };
  const ec = (e) => { const n = 'GTekP4' + String(e.id).replace(/[^A-Za-z0-9]/g, '').slice(0, 10); return e.base.split('.')[0].replace(/[^/]+$/, '') + n + '.' + n + '_C'; };
  return (P.treasures || []).filter((t) => t.base).map((t) => mk(tc(t), t.name, t.base, 'Treasure')).concat((P.enemies || []).filter((e) => e.base).map((e) => mk(ec(e), e.name, e.base, 'Enemy')));
}
// the places a level made from scratch needs (Captain start, ship, Oatchi, cave exit): editor markers, placed like objects
export const MARKER_ITEMS = [['player_start', 'Captain start', ''], ['ship', 'Ship marker (editor only)', ''], ['oatchi_start', 'Oatchi start (editor only)', ''], ['cave_exit', 'Cave exit marker (editor only)', ''], ['note', 'Note (only in the editor)', '']]      // S172 only the Captain start is built; the others are spots for the editor's checks
  .map(([m, name, g]) => ({ cls: 'marker:' + m, marker: m, short: m, name, group: 'Bases, exits & caves', category: 'Marker', color: '#ffffff', glyph: [m === 'note' ? 'N' : g, m === 'note' ? '#e0b341' : '#3d8bfd'], count: 0, maps: [],
    desc: m === 'note' ? 'A sticky note for yourself ("boss here", "bridge goes here"): only in the editor, never in the game.' : m === 'ship' ? 'Only a spot for the editor (where carried things go in its checks) - it is not in the game. For the game place a Base: it is the real ship (pod) and landing spot.' : m === 'cave_exit' ? 'Only a spot for the editor - it is not in the game. For a real way out place a Base (cave) or a cave exit object (Bases, exits & caves).' : m === 'oatchi_start' ? 'Only a spot for the editor - it is not in the game (Oatchi comes with the Captain).' : 'Where this is in your own level. Needed: a Captain start and a Base (the ship).' }));      // S160 the ship marker is never built
// a whole base in one go (user 2026-10-19: "the base can be one big object with a customizable look for the overworld or a cave"); the parts and their
// spots are the game's own: cave = pod + cave exit + pod landing spot on one spot (Cave000_F00), overworld = pod landing spot + Onion landing spot 2.3 m
// to the side, turned -22 degrees (Area001). Parts stay real game objects; selecting one selects the whole base.
export const BASE_LOOKS = { cave: [['Cave00', 'cave look 1'], ['Cave01', 'cave look 2'], ['Cave02', 'cave look 3'], ['Cave03', 'cave look 4']],
  area: [['', 'overworld'], ['01', 'overworld 2'], ['02', 'overworld 3'], ['03', 'overworld 4'], ['04', 'overworld 5'], ['Simple', 'simple']] };
export const BASE_ITEMS = [['cave', 'Base (cave)', 'The pod, the cave exit and the landing spot as one piece. Choose its look in the Inspector.'],
  ['area', 'Base (overworld)', 'The pod landing spot and the Onion landing spot as one piece. Choose its look in the Inspector.']]
  .map(([k, name, desc]) => ({ cls: 'kit:base-' + k, kit: k, short: 'base-' + k, name, group: 'Bases, exits & caves', category: 'Marker', color: '#ffffff', glyph: ['', '#3d8bfd'], count: 0, maps: [], desc }));
const byShort = (s) => LIB.items.find((i) => i.short === s);
export function placeKit(it, x, y, z, yaw = 0) {
  // overworld: the game's starting base also has the ship (GPod) on the pod landing spot and the Onion (GOnyon) on the Onion spot (Serene Shores'
  // first base, 2026-12-02 "those objects dont spawn everything"); only the first base gets them (one ship) - 'Make this the starting base' moves them
  const first = it.kit !== 'cave' && !S.project.entities.some((e) => /\/GPod\./.test(e.cls || ''));
  const parts = it.kit === 'cave' ? [['GPod', 0, 0, 0], ['GDungeonExit', 0, 0, 0], ['GPodCampCave00', 0, 0, 0]]
    : [['GPodCamp', 0, 0, 0], ['GOnyonCamp', -62, 226, -22], ...(first ? [['GPod', 0, 0, 0], ['GOnyon', -62, 226, -22]] : [])];
  const a = THREE.MathUtils.degToRad(yaw), c = Math.cos(a), s = Math.sin(a);
  const list = [];
  for (const [short, dx, dy, dyaw] of parts) {
    const pi = byShort(short); if (!pi) { log('base part ' + short + ' not in the object list', 'warn'); continue; }
    const en = makeEntity(pi, x + dx * c - dy * s, y + dx * s + dy * c); en.pos[2] = z; en.yaw = +(yaw + dyaw).toFixed(1); list.push(en);
  }
  if (!isEditMap() && !S.project.entities.some((e) => e.marker === 'player_start')) {       // an own level: the Captain starts in front of the base
    const st = makeEntity(MARKER_ITEMS[0], x + 250 * c, y + 250 * s); st.pos[2] = z; list.push(st);
  }
  if (!list.length) return;
  C.ents.addEntities(list, 'place ' + it.name); setSelection([list[0].id]);
  emit('bases-moved', list);                       // basepad.js: the landing spot blends into the ground (2026-12-06)
  log(it.name + ' placed (' + list.length + ' parts, they move together). Its look: Inspector ▸ Base look', 'ok');
}
// basepad.js (2026-12-06): change the look of a base's landing spots without the Inspector -> [[spot, old cls, old name] ...] for unswapBaseLook
const spotShort = (x) => (/PodCamp/.test(x.cls) ? 'GPodCamp' : 'GOnyonCamp');
export function baseLookExists(spots, val) { return spots.every((x) => byShort(spotShort(x) + val)); }
export function swapBaseLook(spots, val) {
  const before = [];
  for (const x of spots) { const it = byShort(spotShort(x) + val); if (!it || it.cls === x.cls) continue; before.push([x, x.cls, x.name]); x.cls = it.cls; x.name = it.name; if (x.props && x.props._source) x.props._clsSwapped = true; C.ents.remove(x.id); C.ents.add(x); }
  markDirty('json'); emit('entity-edited'); return before;
}
export function unswapBaseLook(before) { for (const [x, c0, n0] of before) { x.cls = c0; x.name = n0; C.ents.remove(x.id); C.ents.add(x); } markDirty('json'); emit('entity-edited'); }
export function baseLook(e) {
  const m = /\/G(PodCamp|OnyonCamp)(Cave0\d|0\d|Simple)?\./.exec(e.cls || '') || (/\/GPod\./.test(e.cls || '') ? [null, 'Pod'] : null);
  if (!m) return null;
  const group = [e, ...(S.attached ? [...S.attached].map(entityById).filter(Boolean) : [])];
  const spots = group.filter((x) => /\/G(PodCamp|OnyonCamp)\w*\./.test(x.cls || '')); if (!spots.length) return null;
  const kind = spots.some((x) => /Cave0\d/.test(x.cls)) || group.some((x) => /\/GDungeonExit\./.test(x.cls || '')) ? 'cave' : 'area';
  const cur = (/\/G(?:PodCamp|OnyonCamp)(Cave0\d|0\d|Simple)?\./.exec(spots[0].cls) || [])[1] || '';
  const opts = BASE_LOOKS[kind].filter(([suf]) => spots.every((x) => byShort((/PodCamp/.test(x.cls) ? 'GPodCamp' : 'GOnyonCamp') + suf)));
  return select('Base look', opts.map(([v, l]) => ({ value: v, label: l, glyph: kind === 'cave' ? '' : '' })), cur, (v) => {
    const before = spots.map((x) => [x, x.cls, x.name]);
    for (const x of spots) (x.props ||= {})._lookByHand = true;           // chosen by hand: the automatic blend (basepad.js) keeps it
    const apply = (val) => { for (const x of spots) { const it = byShort((/PodCamp/.test(x.cls) ? 'GPodCamp' : 'GOnyonCamp') + val); if (it) { x.cls = it.cls; x.name = it.name; if (x.props && x.props._source) x.props._clsSwapped = true; C.ents.remove(x.id); C.ents.add(x); } } markDirty('json'); emit('entity-edited'); };
    pushUndo({ label: 'base look', undo: () => { for (const [x, c0, n0] of before) { x.cls = c0; x.name = n0; C.ents.remove(x.id); C.ents.add(x); } markDirty('json'); emit('entity-edited'); }, redo: () => apply(v) });
    apply(v); log('base look: ' + (opts.find((o) => o[0] === v) || [0, v])[1], 'ok');
  });
}
// the starting base of an overworld (user 2026-12-02: "a way to make it so the player spawns at a specific base"): the ship and the Onion stand on
// that base's landing spots, the Captain start (your own level) in front of it
const POD = /\/GPod\./, ONY = /\/GOnyon\./, PODCAMP = /\/GPodCamp\w*\./, ONYCAMP = /\/GOnyonCamp\w*\./;
export function baseStartRow(e) {
  if (!S.project || !PODCAMP.test(e.cls || '') && !ONYCAMP.test(e.cls || '')) return null;
  if (/Cave0\d/.test(e.cls) || S.project.entities.some((x) => /\/GDungeonExit\./.test(x.cls || '') && Math.hypot(x.pos[0] - e.pos[0], x.pos[1] - e.pos[1]) < 50)) return null;   // a cave base: the ship is always there
  const group = [e, ...(S.attached ? [...S.attached].map(entityById).filter(Boolean) : [])];
  const near = (re, at, r = 400) => S.project.entities.filter((x) => re.test(x.cls || '')).sort((a, b) => Math.hypot(a.pos[0] - at[0], a.pos[1] - at[1]) - Math.hypot(b.pos[0] - at[0], b.pos[1] - at[1])).find((x) => Math.hypot(x.pos[0] - at[0], x.pos[1] - at[1]) <= r);
  const pc = group.find((x) => PODCAMP.test(x.cls || '')) || (PODCAMP.test(e.cls) ? e : near(PODCAMP, e.pos));
  const oc = group.find((x) => ONYCAMP.test(x.cls || '')) || near(ONYCAMP, (pc || e).pos);
  if (!pc) return null;
  const pod = S.project.entities.find((x) => POD.test(x.cls || '')), ony = S.project.entities.find((x) => ONY.test(x.cls || ''));
  const here = pod && Math.hypot(pod.pos[0] - pc.pos[0], pod.pos[1] - pc.pos[1]) < 60;
  if (here) return h('div', { class: 'hint keep' }, 'This is the starting base: the ship and the Onion stand here.');
  return h('div', {}, button('Make this the starting base', () => {
    const add = [], move = [];
    if (pod) move.push([pod, pc.pos, pc.yaw]); else { const it = byShort('GPod'); if (it) { const n = makeEntity(it, pc.pos[0], pc.pos[1]); n.pos[2] = pc.pos[2]; n.yaw = pc.yaw || 0; delete n.props._needLift; add.push(n); } }
    if (oc) { if (ony) move.push([ony, oc.pos, oc.yaw]); else { const it = byShort('GOnyon'); if (it) { const n = makeEntity(it, oc.pos[0], oc.pos[1]); n.pos[2] = oc.pos[2]; n.yaw = oc.yaw || 0; delete n.props._needLift; add.push(n); } } }
    const st = !isEditMap() && S.project.entities.find((x) => x.marker === 'player_start');
    if (st) { const a = THREE.MathUtils.degToRad(pc.yaw || 0), x = pc.pos[0] + 250 * Math.cos(a), y = pc.pos[1] + 250 * Math.sin(a); move.push([st, [x, y, C.ents.groundZ(x, y, pc.pos[2] + 100)], pc.yaw]); }
    if (move.length) C.ents.setPose(move.map((m) => m[0]), (x) => { const m = move.find((q) => q[0] === x); x.pos = m[1].map((v) => +(+v).toFixed(1)); x.yaw = m[2] || 0; }, 'starting base');
    if (add.length) C.ents.addEntities(add, 'starting base');
    emit('entity-edited');
    log('Starting base: the ship' + (oc ? ' and the Onion' : '') + ' now stand here' + (st ? ', the Captain starts in front of it' : '') + '. On a save that already has a base, the game still lands at the base that save remembers.', 'ok');
  }, 'primary'), h('div', { class: 'hint' }, 'The ship and the Onion move onto this base, like the game\'s first base.'));
}
export function findItem(cls) { return libItem(cls) || customItems().find((i) => i.cls === cls) || MARKER_ITEMS.find((i) => i.cls === cls) || BASE_ITEMS.find((i) => i.cls === cls) || null; }
export function placeAtView(it) {
  if (!S.project) return;
  const t = C.vp.controls.target; const [x, y] = snapXY(t.x, -t.y);        // the grid (2026-11-30) when it is on
  if (it.kit) { placeKit(it, x, y, C.ents.groundZ(x, y)); return; }
  const e = makeEntity(it, x, y); C.ents.addEntities([e], 'place ' + it.name); setSelection([e.id]); if (C.offerPathLink) C.offerPathLink(e);
}
export function makeEntity(it, x, y) {
  if (it.marker) {                         // a marker, not a game object
    if (it.marker === 'note') return C.ents.newEntity({ kind: 'marker', marker: 'note', cls: '', name: 'Note', category: 'Marker', pos: [x, y, C.ents.groundZ(x, y)], yaw: 0, props: { text: 'my note' } });
    if (it.marker !== 'camera_bookmark') { const old = S.project.entities.find((e) => e.marker === it.marker); if (old) log('note: there was already a ' + it.name + ' - you now have two; delete the old one', 'warn'); }
    return C.ents.newEntity({ kind: 'marker', marker: it.marker, cls: '', name: it.name, category: 'Marker', pos: [x, y, C.ents.groundZ(x, y)], yaw: 0, props: {} });
  }
  return C.ents.newEntity({ cls: it.cls, name: it.name, category: it.category, pos: [x, y, C.ents.groundZ(x, y)], yaw: 0,
    props: { num: 1, radius: 300, activity: 'EActivityTime::Allday', rebirth: 'ERebirthType::NoRebirth', birthCond: [], notes: '', _needLift: true, ...(it.category === 'Enemy' ? { drops: [] } : {}) } });     // a placed enemy drops nothing until you add drops
}
// S108 (user 2026-10-24: "make the edit a lot better ... easier to edit things"): select every object of the same kind; swap objects for
// another kind - same place, turn, size and (same category) spawn settings; one Undo step
const swappable = (e) => e && e.kind === 'game' && e.cls && !C.ents.isOwnedDig(e.id);
export function likeThis(en) { return S.project.entities.filter((e) => e.cls && en && e.cls === en.cls && !C.ents.locked.has(e.id) && !C.ents.isOwnedDig(e.id)); }
export function selectAllLike(en) { const l = likeThis(en); setSelection(l.map((e) => e.id)); log(l.length + ' x ' + (en.name || 'this kind') + ' selected', 'ok'); return l.length; }
export function swapTo(list, it) {
  list = list.filter(swappable); if (!list.length || !it) return [];
  const keep = ['num', 'radius', 'activity', 'rebirth', 'birthCond', 'notes'];
  const news = list.map((e) => {
    const n = makeEntity(it, e.pos[0], e.pos[1]); n.pos[2] = C.ents.groundZ(e.pos[0], e.pos[1], e.pos[2] + 60); n.yaw = e.yaw || 0; n.scale = e.scale.slice(); if (e.tilt) n.tilt = e.tilt.slice();
    if (it.category === e.category) for (const k of keep) if (e.props && e.props[k] !== undefined) n.props[k] = JSON.parse(JSON.stringify(e.props[k]));
    return n;
  });
  C.ents.swapEntities(list.map((e) => e.id), news, 'swap for ' + it.name); setSelection(news.map((n) => n.id));
  log(list.length + ' object(s) swapped for ' + it.name, 'ok');
  return news;
}
export async function swapDialog(list) {
  list = list.filter(swappable);
  if (!list.length) { log('only game objects can be swapped', 'warn'); return null; }
  const items = (LIB.items.length ? LIB.items : S.catalog).filter((x) => x.cls && !x.noPlace && !x.marker);
  const res = h('div', { class: 'swaplist', style: { maxHeight: '340px', overflowY: 'auto', display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '4px', marginTop: '6px' } });
  let pick = null, close = null;
  const show = (q) => {
    const ql = q.trim().toLowerCase(), same = list[0].category;
    const hits = items.filter((x) => !ql || (x.name || '').toLowerCase().includes(ql) || (x.cls || '').toLowerCase().includes(ql) || (x.group || '').toLowerCase().includes(ql))
      .sort((a, b) => (b.category === same) - (a.category === same)).slice(0, 60);
    res.replaceChildren(...hits.map((x) => h('button', { class: 'tbtn', title: x.cls, style: { display: 'flex', flexDirection: 'column', alignItems: 'center', padding: '4px' }, onclick: () => { pick = x; close && close(); } },
      iconUrl(x) ? h('img', { src: iconUrl(x), alt: '', style: { width: '40px', height: '40px', objectFit: 'contain' } }) : picture(x, 40), h('span', { class: 'small' }, x.name))));
    if (!hits.length) res.replaceChildren(h('div', { class: 'muted' }, 'nothing found'));
  };
  const inp = h('input', { type: 'text', placeholder: 'search: bulborb, gold nugget, ...', style: { width: '100%' }, oninput: (e) => show(e.target.value) });
  show('');
  const body = h('div', {}, h('div', { class: 'hint keep' }, 'Swap ' + (list.length === 1 ? list[0].name : list.length + ' objects') + ' for: (same place, turn and size)'), inp, res);
  const p = dialog('Swap for another object', body, [{ label: 'Cancel', value: null }]);
  close = () => { const b = document.querySelector('#dialogs .dialog-back:last-child'); if (b) b.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); };
  await p;
  return pick ? swapTo(list, pick) : null;
}
// drag & drop from the Objects panel onto the map
export function enableDrop(el, surfaceHit) {
  el.addEventListener('dragover', (e) => { if ([...e.dataTransfer.types].includes('text/p4cls')) e.preventDefault(); });
  el.addEventListener('drop', (e) => {
    const cls = e.dataTransfer.getData('text/p4cls'); if (!cls || !S.project) return; e.preventDefault();
    const p = surfaceHit(e); const it = findItem(cls); if (!p || !it) return;
    if (snapOn()) { const [sx, sy] = snapXY(p[0], p[1]), gz = C.ents.groundZ(sx, sy, p[2] + 100); p[0] = sx; p[1] = sy; if (gz != null && isFinite(gz)) p[2] = +gz.toFixed(1); }     // grid + ground (2026-11-30)
    if (it.kit) { placeKit(it, p[0], p[1], p[2]); return; }
    const en = makeEntity(it, p[0], p[1]);
    if (p[2] != null && isFinite(p[2])) en.pos[2] = p[2];                       // exactly where the pointer hit the ground
    const cam = C.vp.camera.position;                                              // face the camera (game yaw turns +X towards +Y; the view's Y is mirrored)
    en.yaw = +(THREE.MathUtils.radToDeg(Math.atan2(-cam.y - p[1], cam.x - p[0]))).toFixed(1);
    C.ents.addEntities([en], 'place ' + it.name); setSelection([en.id]);
    log('placed ' + it.name + ' (drag the arrows to move it, Del removes it)', 'ok'); if (C.offerPathLink) C.offerPathLink(en);
  });
}

// ---------------------------------------------------------------- game-map editing: geometry as the floor
export function isEditMap() { return !!(S.project && S.project.baseMap); }
const ray = new THREE.Raycaster();
// the game's own Pikmin floor (baked navmesh) of the open game map as a height lookup (user 2026-12-02: "it should change to on navmesh so the under part
// of the object sits on the navmesh ... then we know it is placed correctly" - objects went into bricks / under the ground): triangles in 4 m cells
const NAV_CELL = 400, NAV_SKIP = /WaterSurface|HiddenBox/;        // water: its floor, not the surface Pikmin swim on
let navIdx = { map: null, cells: null, loading: null };
function loadNavIndex() {
  const id = S.project && S.project.baseMap; if (!id || navIdx.map === id || navIdx.loading === id) return;
  navIdx = { map: null, cells: null, loading: id };
  api.mapFloor(id).then((raw) => {
    const cells = new Map();
    for (const [cls, t] of Object.entries(raw || {})) {
      if (NAV_SKIP.test(cls)) continue;
      for (let i = 0; i + 8 < t.length; i += 9) {
        const tri = new Float64Array(t.slice(i, i + 9));
        const i0 = Math.floor(Math.min(tri[0], tri[3], tri[6]) / NAV_CELL), i1 = Math.floor(Math.max(tri[0], tri[3], tri[6]) / NAV_CELL);
        const j0 = Math.floor(Math.min(tri[1], tri[4], tri[7]) / NAV_CELL), j1 = Math.floor(Math.max(tri[1], tri[4], tri[7]) / NAV_CELL);
        for (let a = i0; a <= i1; a++) for (let b = j0; b <= j1; b++) { const k = a + ',' + b; let l = cells.get(k); if (!l) cells.set(k, (l = [])); l.push(tri); }
      }
    }
    if (!S.project || S.project.baseMap !== id) return;
    navIdx = { map: id, cells, loading: null };
  }).catch(() => { navIdx = { map: id, cells: new Map(), loading: null }; });
}
on('project-opened', () => { navIdx = { map: null, cells: null, loading: null }; loadNavIndex(); });
// the navmesh height under (x, y): the highest piece at or below top (null: no Pikmin floor there, or not loaded yet)
export function navZ(x, y, top = Infinity) {
  if (!navIdx.cells) { loadNavIndex(); return null; }
  const l = navIdx.cells.get(Math.floor(x / NAV_CELL) + ',' + Math.floor(y / NAV_CELL)); if (!l) return null;
  let best = null;
  for (const t of l) {
    const d = (t[4] - t[7]) * (t[0] - t[6]) + (t[6] - t[3]) * (t[1] - t[7]); if (Math.abs(d) < 1e-6) continue;
    const a = ((t[4] - t[7]) * (x - t[6]) + (t[6] - t[3]) * (y - t[7])) / d, b = ((t[7] - t[1]) * (x - t[6]) + (t[0] - t[6]) * (y - t[7])) / d, c = 1 - a - b;
    if (a < -1e-4 || b < -1e-4 || c < -1e-4) continue;
    const z = a * t[2] + b * t[5] + c * t[8];
    if (z <= top && (best === null || z > best)) best = z;
  }
  return best;
}
export const navReady = () => !!navIdx.cells;
export function floorZ(x, y, fromZ) {
  // the Pikmin floor itself (the top of a brick, not the ground under it). Measured on Serene Shores' 81 game objects that stand on it: the
  // navmesh is 8 cm from their height (median, 4 over 30 cm); the map's walk / visual model 20 cm (35 over 30 cm) - so the navmesh, plain
  const nz = navZ(x, y, fromZ != null && isFinite(fromZ) ? fromZ + 150 : Infinity);
  if (nz !== null) return nz;
  return geoFloorZ(x, y, fromZ);                 // no Pikmin floor here (or not loaded yet): the map's model
}
export function geoFloorZ(x, y, fromZ, far) {
  // the floor under (x, y): looked for from just above fromZ (an object's own height) so a ledge above it does not count; invisible walls are no floor
  // far: only this far down from fromZ (exactly), the navmesh already chose the floor
  const objs = []; C.ents.ghost.traverse((o) => { if (o.isMesh && o.userData.geoKind && !o.userData.invisibleWall) objs.push(o); });
  if (!objs.length) return null;
  const top = far ? fromZ : fromZ != null && isFinite(fromZ) ? fromZ + 150 : 200000;
  ray.set(U2V(x, y, top), new THREE.Vector3(0, 0, -1)); ray.far = far || top + 200000;
  let hits = ray.intersectObjects(objs, false);
  if (!hits.length && fromZ != null && !far) { ray.set(U2V(x, y, 200000), new THREE.Vector3(0, 0, -1)); ray.far = 400000; hits = ray.intersectObjects(objs, false); }
  const solid = (h0) => { const m = h0.object.material, mt = Array.isArray(m) ? m[h0.face ? h0.face.materialIndex : 0] : m; return !h0.object.userData.water && !(mt && (mt.visible === false || (mt.userData && mt.userData.water))); };
  const col = hits.find((h0) => h0.object.userData.geoKind === 'collision') || hits.find(solid);      // no shadow / effect planes or water surfaces as floor
  return col ? col.point.z : null;
}
export function surfacePick(e) {
  if (!isEditMap()) {           // a project with its own ground (user 2026-10-27: "placing where it lands doesnt work" - every "Pick where ..." click did nothing there)
    const hit = C.vp.pick(e, (C.vp.pickables || []).filter((o) => o.userData && o.userData.kind === 'terrain'));
    return hit ? V2U(hit.point) : null;
  }
  const objs = []; C.ents.ghost.traverse((o) => { if (o.isMesh && o.userData.geoKind && o.visible) objs.push(o); });
  const hit = C.vp.pick(e, objs);
  return hit ? V2U(hit.point) : null;
}
// older Day / Night / main / Shipwreck Tale projects still hold the cutscene-only objects (Demo files): take the untouched ones out (the game keeps them as they are)
const IS_DEMO = (f) => { const x = String(f || '').replace('_C4Upd110', ''); return x.split('_')[0] === 'Demo' || x.startsWith('Hero_Demo'); };
function repairEditTarget() {
  const P = S.project; if (!P || !P.slot || !P.slot.edit || !P.baseMap || P.slot.map === P.baseMap) return;
  log('this project edits ' + mapName(P.baseMap) + ' but was set to build into ' + mapName(P.slot.map) + ' - set back to ' + mapName(P.baseMap), 'warn');
  P.slot.map = P.baseMap; markDirty('json'); updateTopbar();
}
function dropCutsceneObjects() {
  const P = S.project; if (!P || !P.slot || !P.slot.edit || !['day', 'night', 'main', 'hero'].includes(P.slot.mode) || !Array.isArray(P.slot.files)) return;
  if (!P.slot.files.some(IS_DEMO)) return;
  const demo = P.entities.filter((e) => e.props && IS_DEMO(e.props._apFile));
  const touched = demo.filter((e) => (e.props.blobEdits || []).length || e.props.conds || (e.props._orig && Math.hypot(e.pos[0] - e.props._orig.pos[0], e.pos[1] - e.props._orig.pos[1], e.pos[2] - e.props._orig.pos[2]) > 1));
  if (touched.length) { log(touched.length + ' cutscene object(s) you changed stay in this project; the others are cutscene-only (Edit a game map ▸ "Cutscene objects")', 'warn'); return; }
  P.entities = P.entities.filter((e) => !demo.includes(e));
  P.slot.files = P.slot.files.filter((f) => !IS_DEMO(f));
  markDirty('json'); C.ents.rebuildAll();
  log(demo.length + ' cutscene-only object(s) taken out of this project - the game keeps them as they are (edit them with "Cutscene objects")', 'ok');
}
on('project-opened', async () => {
  if (!C) return;
  repairEditTarget(); dropCutsceneObjects();
  C.tv.group.visible = !(S.project.terrain && S.project.terrain.hidden);
  C.clearGeometry(); S.ghostMap = null;                       // the last map's game-map pieces go, whatever kind of map opens now
  updateTopbar();
  if (!isEditMap()) LB.endParts('map pieces', 'map colours', 'map textures');      // no game-map pieces on this map: the loading bar does not wait for them
  if (isEditMap()) {
    S.ghostOffset = [0, 0]; S.ghostMap = S.project.baseMap;
    updateTopbar();
    try { await C.loadGeometry(S.project.baseMap); C.ents.ghost.traverse((o) => { if (o.userData.geoKind === 'collision') o.visible = false; }); S._colFromOverlay = false; C.ents.snapBuried(); ghostOverlay(); } catch (e) { log('map geometry: ' + e.message, 'warn'); LB.endParts('map pieces', 'map colours', 'map textures'); }
    C.ents.buildRoutes();
    const q = (arr, f) => { const a = arr.slice().sort((x, y) => x - y); return a[Math.min(a.length - 1, Math.max(0, Math.round(f * (a.length - 1))))]; };
    const E = S.project.entities; if (E.length) {                                         // frame the objects (middle 90 %), not the far background meshes
      const xs = E.map((e) => e.pos[0]), ys = E.map((e) => e.pos[1]), zs = E.map((e) => e.pos[2]);
      C.vp.focusOn(new THREE.Box3(U2V(q(xs, 0.05), q(ys, 0.95), q(zs, 0.05)), U2V(q(xs, 0.95), q(ys, 0.05), q(zs, 0.95))));
    }
  }
});

// ---------------------------------------------------------------- waypoints (nav links)
export const KIND_STYLE = {
  walk: ['#6fbf5a', 'Pikmin path'], fly: ['#4ad6ff', 'Winged Pikmin flight'], oatchi: ['#ffb74d', 'Oatchi jump'], oatchi_walk: ['#ffd54f', 'Oatchi path (no jump)'],
  carry: ['#e0b341', 'Carry path'], captain: ['#ce93d8', 'Captain + working Pikmin'], pikmin_work: ['#81c784', 'Working Pikmin only'], branch: ['#a1887f', 'Climbing stick'],
  cheap: ['#4db6ac', 'Preferred shortcut'], off: ['#ef5350', 'Closed'], jump: ['#6fbf5a', 'Pikmin path'], ledge: ['#6fbf5a', 'Pikmin path'], climb: ['#6fbf5a', 'Pikmin path'],
};
S.wp = { kind: 'walk', bidir: false };
const QUICK_KINDS = [['walk', 'Pikmin path'], ['fly', 'Winged Pikmin path'], ['oatchi', 'Oatchi jump']];
export const wpBidir = () => S.wp.kind === 'fly' || !!S.wp.bidir;        // Winged Pikmin paths: always both ways (user 2026-12-05)
export function waypointOptions() {
  const SIMPLE_KINDS = ['walk', 'fly', 'oatchi'];        // Simple mode: Pikmin path, Winged Pikmin flight, Oatchi jump
  const kinds = Object.entries(KIND_STYLE).filter(([k]) => !['jump', 'ledge', 'climb'].includes(k) && (!isSimple() || SIMPLE_KINDS.includes(k) || k === S.wp.kind));
  const dd = (opts, val, fn, w) => h('select', { style: { minWidth: w, width: 'auto' }, onchange: (ev) => fn(ev.target.value) }, opts.map(([v, l]) => h('option', { value: v, selected: v === val }, l)));
  return [h('span', { class: 'wpbar' },
    // user 2026-12-05: "make able to easily place winged pikmin paths (these are always both ways) Oatchi jump, or normal pikmin paths"
    ...QUICK_KINDS.map(([k, label]) => button(label, () => { S.wp.kind = k; if (C.renderToolbar) C.renderToolbar(); }, 'mini wpkind' + (S.wp.kind === k ? ' primary' : ''))),
    dd([['', 'More kinds…'], ...kinds.filter(([k]) => !QUICK_KINDS.some((q) => q[0] === k)).map(([k, v]) => [k, v[1]])], QUICK_KINDS.some((q) => q[0] === S.wp.kind) ? '' : S.wp.kind, (v) => { if (v) { S.wp.kind = v; if (C.renderToolbar) C.renderToolbar(); } }, '120px'),
    S.wp.kind === 'fly' ? h('span', { class: 'muted small' }, 'always both ways') : h('label', { class: 'wpchk' }, h('input', { type: 'checkbox', checked: !!S.wp.bidir, onchange: (ev) => { S.wp.bidir = ev.target.checked; } }), ' both ways'),
    h('span', { class: 'muted' }, 'show'),
    dd([['all', 'all paths'], ['walk', 'walking only'], ['fly', 'flying only']], S.wp.show || 'all', (v) => { S.wp.show = v; C.ents.buildRoutes(); }, '130px'),
    S.wp.sel && !S.wp.pending ? button('Delete point', () => deleteWpNode(), 'mini danger') : null,
    S.wp.lsel ? button('Remove this path', () => removeWpLine(), 'mini danger') : null,
    S.wp.multi ? button('Remove ' + (S.wp.multi.own.length + S.wp.multi.game.length) + ' paths', () => removeWpMulti(), 'mini danger') : null,
    S.wp.gsel ? button('Remove (switch off)', () => gameLinkAction('off'), 'mini danger') : null,
    S.wp.gsel && gameEdit(S.wp.gsel) ? button('↺ As in game', () => gameLinkAction('reset'), 'mini') : null,
    S.wp.gsel && S.wp.gsel.kind === 'off' ? h('span', { class: 'wp-why' }, closedWhy(S.wp.gsel)) : null,
    button(S.wp.walkTest ? (S.wp.walkPts && S.wp.walkPts.length ? 'now click where they go…' : 'click where they start…') : 'Can Pikmin walk here?', () => walkTestToggle(), S.wp.walkTest ? 'mini primary' : 'mini'),
    S.wp.walk && S.wp.walk.res ? h('span', { class: 'wp-why walkres' + (S.wp.walk.res.ok ? ' ok' : '') }, walkText(S.wp.walk.res)) : null)];      // what the clicks do: the hint bar over the view
}
// ---- Pikmin paths mode (user 2026-10-19: "no way to remove, move or select waypoints, add waypoints to an existing line"): a line is stored as
// a -> b links; points at the same spot are ONE point (moved and removed together), clicking a line inserts a point, Del joins the neighbours
const SAME = (u, v) => Math.hypot(u[0] - v[0], u[1] - v[1], u[2] - v[2]) < 1;
const wpUndo = (label, before) => { const P = S.project, after = JSON.stringify(P.navlinks); pushUndo({ label, undo: () => { P.navlinks = JSON.parse(before); S.wp.sel = null; C.ents.buildRoutes(); markDirty('json'); emit('entities-changed'); }, redo: () => { P.navlinks = JSON.parse(after); S.wp.sel = null; C.ents.buildRoutes(); markDirty('json'); emit('entities-changed'); } }); };
const wpChanged = () => { C.ents.buildRoutes(); markDirty('json'); emit('entities-changed'); if (C.renderToolbar) C.renderToolbar(); };
export function wpSelect(pos) { S.wp.sel = pos ? pos.slice() : null; C.ents.buildRoutes(); if (C.renderToolbar) C.renderToolbar(); }
function nearSegment(p, withGame) {
  let best = null;
  const test = (l, a, b, game) => {
    const ax = a[0], ay = a[1], bx = b[0], by = b[1], dx = bx - ax, dy = by - ay, L2 = dx * dx + dy * dy; if (L2 < 1) return;
    const t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2; if (t < 0.08 || t > 0.92) return;
    const d = Math.hypot(ax + t * dx - p[0], ay + t * dy - p[1]);
    if (d < 60 && (!best || d < best.d)) best = { l, t, d, game };
  };
  for (const l of S.project.navlinks) if (wpVisible(l.type)) test(l, l.a, l.b, false);
  if (withGame) for (const l0 of (S.project.gameLinks || [])) { if (!wpVisible(l0.kind)) continue; const ge = gameEdit(l0); const l = ge && !ge.off ? ge : l0; test(l0, l.a, l.b, true); }
  return best;
}
// (user 2026-10-19: "I should be able to remove every path, no matter what I have selected as current path") a click on any line selects it
// (yours or the game's, any kind); a double-click on one of your lines puts a new point in it
let lastLineClick = { l: null, t: 0 };
export function removeWpLine() {
  const P = S.project, l = S.wp.lsel; if (!P || !l) return false;
  const before = JSON.stringify(P.navlinks);
  P.navlinks = P.navlinks.filter((x) => x !== l);
  S.wp.lsel = null; wpUndo('remove a path', before); wpChanged(); log('path removed', 'ok'); return true;
}
// a closed game path (red) is opened by the object it belongs to, when the Pikmin finish it - nothing has to be connected (measured: every
// closed link of Sun-Speckled Terrace lies at a paper bag, a clay bridge, a handle board or a pull plug)
const OPENERS = [[/YBox|XBox/, 'is pushed over'], [/BridgeFlexible|BridgeStation/, 'is built'], [/WallFlexible/, 'is built'], [/HandleBoard/, 'is turned'],
  [/PullNekko|String|RopeFishing|RopeBranch/, 'is pulled'], [/Gate|DownWall|OjamaBlock(?!Air)|CrackPot/, 'is broken'], [/NavMeshTrigger/, 'is triggered'], [/Tateana|Excavation/, 'is dug out']];
export function closedOwner(l0) {
  if (!l0) return null;
  if (l0._owner !== undefined) return l0._owner;
  const m = [0, 1, 2].map((i) => (l0.a[i] + l0.b[i]) / 2);
  let best = null;
  for (const e of S.project.entities) {
    const short = String(e.cls || '').split('.').pop();
    const op = OPENERS.find(([re]) => re.test(short)); if (!op) continue;
    const d = Math.hypot(e.pos[0] - m[0], e.pos[1] - m[1], e.pos[2] - m[2]);
    if (d < 600 && (!best || d < best.d)) best = { e, d, how: op[1] };
  }
  Object.defineProperty(l0, '_owner', { value: best, enumerable: false, configurable: true });     // not saved with the project
  return best;
}
export function closedWhy(l0) {
  const o = closedOwner(l0);
  return o ? 'Closed until the ' + niceName(o.e) + ' ' + o.how + ' (the object opens it itself, nothing to connect)' : 'Closed in the game: an object nearby opens it when the Pikmin finish it';
}
export function wpPointerDown(ev, p) {
  if (S.wp.walkTest) { if (p) walkClick(p); return !!p; }
  const hit = C.vp.pick(ev, [C.ents.pathGroup]); const hd = hit && hit.object.userData.handle;
  if (hd && hd.kind === 'wp') { handleDown(ev); S.wp.gsel = null; S.wp.lsel = null; wpSelect(hd.l[hd.end]); return true; }                // a point: select it (and drag it)
  if (hd && hd.kind === 'gl') { handleDown(ev); S.wp.sel = null; S.wp.lsel = null; S.wp.gsel = hd.l; C.ents.buildRoutes(); if (C.renderToolbar) C.renderToolbar(); return true; }   // a game path end: drag first (the toolbar change can shift the view)
  if (!p) return false;
  const P = S.project, before = JSON.stringify(P.navlinks);
  const seg = nearSegment(p, true);
  const again = seg && lastLineClick.l === seg.l && performance.now() - lastLineClick.t < 450;
  if (seg && !again) {                                                                               // a click on a line: select it
    lastLineClick = { l: seg.l, t: performance.now() };
    S.wp.sel = null; S.wp.pending = false;
    if (seg.game) { S.wp.lsel = null; S.wp.gsel = seg.l; } else { S.wp.gsel = null; S.wp.lsel = seg.l; }
    C.ents.buildRoutes(); if (C.renderToolbar) C.renderToolbar();
    log(seg.game ? (seg.l.kind === 'off' ? closedWhy(seg.l) : 'a path of the game: / Del switches it off, drag its ends to move it') : 'your path: / Del removes it · double-click it to add a point', 'info');
    return true;
  }
  lastLineClick = { l: null, t: 0 };
  S.wp.lsel = null;
  if (seg && !seg.game) {                                                                            // a double-click on your line: a new point in it
    const l = seg.l, q = p.map((v) => +v.toFixed(1));
    const l2 = { id: Math.random().toString(36).slice(2, 10), type: l.type, a: q.slice(), b: l.b.slice(), bidir: l.bidir };
    l.b = q.slice(); P.navlinks.splice(P.navlinks.indexOf(l) + 1, 0, l2);
    wpUndo('add a point to the path', before); wpSelect(q); wpChanged(); log('point added to the path: drag it where it should be', 'ok'); return true;
  }
  const q = p.map((v) => +v.toFixed(1));
  if (S.wp.sel && !S.wp.pending) {                                                                   // continue from the selected point
    P.navlinks.push({ id: Math.random().toString(36).slice(2, 10), type: S.wp.kind, a: S.wp.sel.slice(), b: q, bidir: wpBidir() });
    wpUndo('waypoint', before); wpSelect(q); wpChanged(); return true;
  }
  if (S.wp.sel && S.wp.pending) {                                                                    // the second point of a new line
    P.navlinks.push({ id: Math.random().toString(36).slice(2, 10), type: S.wp.kind, a: S.wp.sel.slice(), b: q, bidir: wpBidir() });
    S.wp.pending = false; wpUndo('waypoint', before); wpSelect(q); wpChanged(); return true;
  }
  S.wp.pending = true; wpSelect(q); log('first point of a new path: click the next spot', 'info'); return true;      // start a new line here
}
export function deleteWpNode() {
  const P = S.project, n = S.wp.sel; if (!P || !n) return false;
  if (S.wp.pending) { S.wp.pending = false; wpSelect(null); return true; }
  const before = JSON.stringify(P.navlinks);
  const touch = P.navlinks.filter((l) => SAME(l.a, n) || SAME(l.b, n));
  if (!touch.length) { wpSelect(null); return false; }
  const into = touch.filter((l) => SAME(l.b, n)), out = touch.filter((l) => SAME(l.a, n));
  P.navlinks = P.navlinks.filter((l) => !touch.includes(l));
  if (into.length === 1 && out.length === 1 && touch.length === 2) {                                // a point in the middle of a line: the line stays whole
    P.navlinks.push({ id: into[0].id, type: into[0].type, a: into[0].a.slice(), b: out[0].b.slice(), bidir: into[0].bidir && out[0].bidir });
  }
  wpUndo('remove path point', before); wpSelect(null); wpChanged(); log('path point removed', 'ok'); return true;
}

export function waypointClick(state, p) {
  (state.pts ||= []).push(p);
  if (state.pts.length >= 2) {
    const a = state.pts[state.pts.length - 2], b = state.pts[state.pts.length - 1];
    const l = { id: Math.random().toString(36).slice(2, 10), type: S.wp.kind, a: a.map((v) => +v.toFixed(1)), b: b.map((v) => +v.toFixed(1)), bidir: wpBidir() };
    const P = S.project; P.navlinks.push(l);
    pushUndo({ label: 'waypoint', undo: () => { P.navlinks = P.navlinks.filter((x) => x !== l); C.ents.buildRoutes(); markDirty('json'); emit('entities-changed'); }, redo: () => { P.navlinks.push(l); C.ents.buildRoutes(); markDirty('json'); emit('entities-changed'); } });
    C.ents.buildRoutes(); markDirty('json'); emit('entities-changed');
  }
}
export function drawWaypoints(group, mk, dot) {
  const P = S.project; if (!P) return;
  const arrow = (a, b, col) => {
    const A = U2V(a[0], a[1], a[2] + 30), B = U2V(b[0], b[1], b[2] + 30); const dir = B.clone().sub(A); const len = dir.length(); if (len < 1) return;
    const cone = new THREE.Mesh(new THREE.ConeGeometry(14, 44, 10), new THREE.MeshBasicMaterial({ color: col, depthTest: false }));
    cone.position.copy(A.clone().add(dir.clone().multiplyScalar(0.6))); cone.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize()); cone.renderOrder = 9; group.add(cone);
  };
  const arc = (a, b, fly) => { if (!fly) return [a, b]; const m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, Math.max(a[2], b[2]) + Math.hypot(a[0] - b[0], a[1] - b[1]) * 0.25]; const pts = []; for (let i = 0; i <= 12; i++) { const t = i / 12, u = 1 - t; pts.push([u * u * a[0] + 2 * u * t * m[0] + t * t * b[0], u * u * a[1] + 2 * u * t * m[1] + t * t * b[1], u * u * a[2] + 2 * u * t * m[2] + t * t * b[2]]); } return pts; };
  // the paths your new / moved objects bring (the build bakes them) and the game paths of a moved object's old place they replace
  const cd = connData && connData(), near = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]) < 40;
  const replaced = (l) => ((cd && cd.objLinksOff) || []).some(([a, b]) => near(a, l.a) && near(b, l.b));
  if (S.showGameLinks !== false || S.tool === 'waypoint') for (const l0 of (P.gameLinks || [])) {
    if (!wpVisible(l0.kind)) continue;
    if (replaced(l0)) continue;                              // its object moved: drawn at the new place below
    const ge = gameEdit(l0), l = ge && !ge.off ? { ...l0, a: ge.a, b: ge.b } : l0, sel = (S.wp.gsel && SAME(S.wp.gsel.a, l0.a) && SAME(S.wp.gsel.b, l0.b)) || (S.wp.multi && S.wp.multi.game.includes(l0));
    const col = ge && ge.off ? OFF_BY_YOU : (KIND_STYLE[l.kind] || KIND_STYLE.walk)[0];
    const line = mk(arc(l.a, l.b, l.kind === 'fly'), sel ? '#ffffff' : col, l0.kind === 'off'); line.material.transparent = true; line.material.opacity = sel ? 1 : ge ? 0.9 : 0.75; group.add(line);
    if (S.tool === 'waypoint' && !(ge && ge.off)) { arrow(l.a, l.b, sel ? '#ffffff' : col); if (l.bidir) arrow(l.b, l.a, sel ? '#ffffff' : col); }     // which way the Pikmin go (down a ledge: top -> bottom)
    if (S.tool === 'waypoint' && l0.kind === 'off' && !(ge && ge.off)) { const o = closedOwner(l0); if (o) { const m = [0, 1, 2].map((i) => (l.a[i] + l.b[i]) / 2); const dl = mk([m, o.e.pos], sel ? '#ffffff' : '#ef5350', true); dl.material.transparent = true; dl.material.opacity = sel ? 0.9 : 0.45; group.add(dl); } }
    if (S.tool === 'waypoint') for (const end of ['a', 'b']) { const d = dot(l[end], sel ? '#ffffff' : col, sel ? 16 : 9); d.material.transparent = true; d.material.opacity = 0.85; d.userData.handle = { kind: 'gl', l: l0, end }; group.add(d); }
  }
  if (S.showGameLinks !== false || S.tool === 'waypoint') for (const l of (cd && cd.objLinks) || []) {
    const kind = l.area === 'NavArea_Off' ? 'off' : 'walk'; if (!wpVisible(kind)) continue;
    const col = (KIND_STYLE[kind] || KIND_STYLE.walk)[0];
    const line = mk([l.a, l.b], col, kind === 'off'); line.material.transparent = true; line.material.opacity = 0.75; line.userData.objLink = l.id; group.add(line);
    if (S.tool === 'waypoint') { arrow(l.a, l.b, col); if (l.bidir) arrow(l.b, l.a, col); }
    const o = l.id && entityById(l.id);
    if (S.tool === 'waypoint' && kind === 'off' && o) { const m = [0, 1, 2].map((i) => (l.a[i] + l.b[i]) / 2); const dl = mk([m, o.pos], '#ef5350', true); dl.material.transparent = true; dl.material.opacity = 0.45; dl.userData.objLinkOwner = l.id; group.add(dl); }
  }
  for (const l of P.navlinks) {
    if (!wpVisible(l.type)) continue;
    const lsel = S.wp.lsel === l || !!(S.wp.multi && S.wp.multi.own.includes(l)), col = lsel ? '#ffffff' : (KIND_STYLE[l.type] || KIND_STYLE.walk)[0];
    group.add(mk(arc(l.a, l.b, l.type === 'fly'), col, false));
    const da = dot(l.a, col, 24), db = dot(l.b, col, 24); da.userData.handle = { kind: 'wp', l, end: 'a' }; db.userData.handle = { kind: 'wp', l, end: 'b' }; group.add(da); group.add(db);
    arrow(l.a, l.b, col); if (l.bidir) arrow(l.b, l.a, col);
  }
  if ((S.tool === 'waypoint' && S.wpFloor !== false) || S.showFloor) floorOverlay(group);
  const W = S.tool === 'waypoint' && S.wp.walk;
  if (W) {                                                     // the walk test: the way there (yellow), the way back (dashed), throw spot (orange)
    const r = W.res || {};
    if (r.path) group.add(mk(r.path, '#ffd54f', false));
    if (r.back && r.back.path && !r.ok) group.add(mk(r.back.path, '#ffd54f', true));
    if (r.throw && r.throwFrom) { group.add(mk([r.throwFrom, [r.throwFrom[0], r.throwFrom[1], Math.max(r.throwFrom[2], W.b[2]) + 150], W.b], '#ff9800', true)); arrow(r.throwFrom, W.b, '#ff9800'); }
    group.add(dot(W.a, '#66bb6a', 26)); if (W.b) group.add(dot(W.b, r.ok ? '#66bb6a' : '#ef5350', 26));
  } else if (S.tool === 'waypoint' && S.wp.walkPts && S.wp.walkPts.length) group.add(dot(S.wp.walkPts[0], '#66bb6a', 26));
  if (S.wp.sel && S.tool === 'waypoint') { const s = dot(S.wp.sel, '#ffffff', 34); s.material.transparent = true; s.material.opacity = 0.8; s.userData.wpSel = true; s.raycast = () => {}; group.add(s); }   // the selected point (a marker only: the point's own handle under it takes the click - it blocked dragging the selected point)
  wpLegend();
}
// the game's real Pikmin paths: the walkable floor of the map's navmesh (user 2026-10-20: "why are all the pikmin paths just green dots in pairs?").
// Pikmin walk anywhere on it; the lines are only the extra hops between floor pieces (ledges, gaps, flights).
export const FLOOR_STYLE = { walk: ['#4fc3f7', 'Floor the Pikmin walk on', 'Pikmin walk anywhere on this floor by themselves: these are the game\'s real Pikmin paths. The lines only join floor pieces that do not touch (a ledge to jump down, a gap, a flight).'],
  water: ['#1e5bd8', 'Water floor', 'Pikmin that are not Blue (or Ice) drown here.'],
  closed: ['#ef5350', 'Closed floor', 'Not walkable until something opens it (like the red lines): a gate broken, a bridge built ...'],
  object: ['#ffa726', 'Floor under an object', 'An object stands on this floor (a pot, a wall, a box ...); Pikmin walk here once it is gone or moved.'] };
const floorKind = (cls) => /Water/.test(cls) ? 'water' : /ObstacleOff|NavArea_Off\b|_Off$/.test(cls) ? 'closed' : /Obstacle/.test(cls) ? 'object' : 'walk';
let floorData = { map: null, by: null, loading: false };
let connData = null;                                       // connections.js imports this file, so it is loaded late
import('./connections.js').then((m) => { connData = m.connectionsData; }).catch(() => {});
on('connections-updated', () => { if (S.project && S.project.baseMap && floorData.by && C && C.ents) C.ents.buildRoutes(); });
function floorOverlay(group) {
  const id = S.project && S.project.baseMap; if (!id) return;
  if (floorData.map !== id) {
    if (floorData.loading === id) return;
    floorData = { map: null, by: null, loading: id };
    api.mapFloor(id).then((raw) => {
      const by = {};
      for (const [cls, t] of Object.entries(raw || {})) { const k = floorKind(cls); (by[k] ||= []).push(t); }
      const meshes = {};
      for (const [k, parts] of Object.entries(by)) {
        const n = parts.reduce((a, t) => a + t.length, 0), arr = new Float32Array(n); let o = 0;
        for (const t of parts) for (let i = 0; i < t.length; i += 3) { arr[o++] = t[i]; arr[o++] = -t[i + 1]; arr[o++] = t[i + 2] + 8; }   // Unreal -> view (y mirrored), a little above the ground
        const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.BufferAttribute(arr, 3));
        const mat = new THREE.MeshBasicMaterial({ color: FLOOR_STYLE[k][0], transparent: true, opacity: k === 'walk' ? 0.3 : 0.45, side: THREE.DoubleSide, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 });
        meshes[k] = { geo, mat, tris: n / 9 };
      }
      if (!S.project || S.project.baseMap !== id) return;
      floorData = { map: id, by: meshes, loading: false }; C.ents.buildRoutes();
    }).catch(() => { floorData = { map: id, by: {}, loading: false }; });
    return;
  }
  for (const [k, f] of Object.entries(floorData.by || {})) { const m = new THREE.Mesh(f.geo, f.mat); m.renderOrder = 3; m.raycast = () => {}; m.userData.wpFloor = k; group.add(m); }
  // the floor new / moved objects bring with them (the build bakes it, objlinks.project_stamps); a moved object's old place is normal floor again
  const cd = connData && connData(); if (!cd || !cd.floors) return;
  for (const d of cd.decks || []) {                         // your own bridges: the closed floor along the deck (opens when the Pikmin build it), sloped with the bridge
    const v = d.pts.map(([x, y, z]) => [x, -y, z + 6]), arr = new Float32Array([...v[0], ...v[1], ...v[2], ...v[0], ...v[2], ...v[3]]);
    const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.BufferAttribute(arr, 3));
    const m = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: FLOOR_STYLE.closed[0], transparent: true, opacity: 0.6, side: THREE.DoubleSide, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -3 }));
    m.renderOrder = 4; m.raycast = () => {}; m.userData.deckFloor = d.id; group.add(m);
  }
  for (const f of cd.floors) {
    const k = f.old ? 'walk' : floorKind(f.area), sh = new THREE.Shape(f.pts.map(([x, y]) => new THREE.Vector2(x, -y)));
    const m = new THREE.Mesh(new THREE.ShapeGeometry(sh), new THREE.MeshBasicMaterial({ color: f.old ? '#5d7a8c' : FLOOR_STYLE[k][0], transparent: true, opacity: f.old ? 0.85 : 0.6, side: THREE.DoubleSide, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -3 }));
    m.position.z = f.z + 10; m.renderOrder = 4; m.raycast = () => {}; m.userData.objFloor = f.id || 'deleted'; group.add(m);
  }
}
// "Can Pikmin walk here?": click a start and an end; the route over the map's floor and its links (backend/navroute.py)
S.showFloor = false;          // off at every start (user 2026-12-03: the top bar's Show navmesh starts off); it was remembered before
// the view modes on a game map (user 2026-10-29: "on normal nintendo map the view change doesnt work ... i cant see the navmesh or height"): its ground is the
// game's own model there, not a heightfield - height / slope colour that model by world height / steepness, collision shows the game's walk model,
// nav shows the game's own baked Pikmin floor (the Pikmin paths tool's floor view); material is the normal look again
const OV_VS = 'varying vec3 vW; void main() { vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }';
const OV_FS = {
  height: `uniform float zMin; uniform float zMax; varying vec3 vW;
    void main() { vec3 n = normalize(cross(dFdx(vW), dFdy(vW))); float t = clamp((vW.z - zMin) / max(zMax - zMin, 1.0), 0.0, 1.0);
      vec3 c = t < 0.5 ? mix(vec3(0.15, 0.35, 0.95), vec3(0.2, 0.85, 0.3), t * 2.0) : mix(vec3(0.2, 0.85, 0.3), vec3(0.95, 0.25, 0.2), (t - 0.5) * 2.0);
      gl_FragColor = vec4(c * (0.55 + 0.45 * abs(n.z)), 1.0); }`,
  slope: `varying vec3 vW;
    void main() { vec3 n = normalize(cross(dFdx(vW), dFdy(vW))); float s = degrees(acos(clamp(abs(n.z), 0.0, 1.0))); float t = clamp(s / 60.0, 0.0, 1.0);
      vec3 c = t < 0.5 ? mix(vec3(0.2, 0.85, 0.3), vec3(0.95, 0.85, 0.2), t * 2.0) : mix(vec3(0.95, 0.85, 0.2), vec3(0.95, 0.25, 0.2), (t - 0.5) * 2.0);
      gl_FragColor = vec4(c * (0.6 + 0.4 * abs(n.z)), 1.0); }` };
const ovMats = {};
function ghostRange() {                 // height range of the game's walk model (its collision), not the far background
  const b = new THREE.Box3(); C.ents.ghost.traverse((o) => { if (o.isMesh && o.userData.geoKind === 'collision' && o.geometry) { if (!o.geometry.boundingBox) o.geometry.computeBoundingBox(); b.union(o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld)); } });
  return b.isEmpty() ? [-500, 3000] : [b.min.z, b.max.z];
}
export function ghostOverlay() {
  if (!isEditMap() || !C.ents || !C.ents.ghost) return;
  const mode = S.overlay || 'material', col = mode === 'height' || mode === 'slope';
  if (col) {
    ovMats[mode] ||= new THREE.ShaderMaterial({ uniforms: { zMin: { value: 0 }, zMax: { value: 1 } }, vertexShader: OV_VS, fragmentShader: OV_FS[mode], side: THREE.DoubleSide });
    if (mode === 'height') { C.ents.ghost.updateMatrixWorld(true); const [z0, z1] = ghostRange(); ovMats.height.uniforms.zMin.value = z0; ovMats.height.uniforms.zMax.value = z1; }
  }
  C.ents.ghost.traverse((o) => {
    if (!o.isMesh || o.userData.geoKind !== 'visual' || o.userData.water || o.userData.invisibleWall) return;
    if (col) { if (!o.userData.ovKeep) o.userData.ovKeep = o.material; o.material = ovMats[mode]; }
    else if (o.userData.ovKeep) { o.material = o.userData.ovKeep; delete o.userData.ovKeep; }
  });
  if (mode === 'collision' && !S._colFromOverlay) { S._colFromOverlay = true; C.ents.ghost.traverse((o) => { if (o.userData.geoKind === 'collision' && !o.userData.invisibleWall) o.visible = true; }); }
  else if (mode !== 'collision' && S._colFromOverlay) { S._colFromOverlay = false; C.ents.ghost.traverse((o) => { if (o.userData.geoKind === 'collision') o.visible = false; }); }
  if (mode === 'nav' && !S.showFloor) { S._floorFromOverlay = true; setShowFloor(true); }
  else if (mode !== 'nav' && S._floorFromOverlay) { S._floorFromOverlay = false; setShowFloor(false); }
}
on('overlay', () => ghostOverlay());
// the tide as the editor shows it: the tide boxes are placed at high tide (user 2026-10-29); low = each box lowered by its own change distance
export async function setTidePreview(mode) {
  S.tidePreview = mode;
  // the game's tide water, and any water / swamp box you changed (2026-12-03: placed water given a tide did not move): those that follow the time of
  // day with a distance are lowered by it
  const tideWater = (x) => /\/GWaterBoxFluctuation/.test(x.cls || '');
  const boxes = S.project.entities.filter((x) => tideWater(x) || (/\/G(WaterBox|SwampBox)(?!Nav)\w*\./.test(x.cls || '') && x.props && x.props.blobEdits && x.props.blobEdits.length));
  C.ents._tideDist ||= new Map();
  if (mode === 'low') for (const x of boxes) {
    if (C.ents._tideDist.has(x.id)) continue;
    const d = await fetch('/api/project/' + encodeURIComponent(S.name) + '/params', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: x }) }).then((r) => r.json()).catch(() => null);
    let dist = tideWater(x) ? (/Deep/.test(x.cls) ? 15 : 50) : 0, sun = tideWater(x) ? 1 : 0;
    for (const b of (d && d.blocks) || []) for (const f of b.fields || []) {
      if (f.label === 'Water level change distance') dist = +(f.edited ?? f.value);
      if (f.label === 'Uses sun meter') sun = +(f.edited ?? f.value);
    }
    C.ents._tideDist.set(x.id, sun ? dist : 0);
  }
  for (const x of boxes) { const g = C.ents.proxies.get(x.id); if (g) C.ents.applyTransform(x, g); }
  const moved = boxes.filter((x) => (C.ents._tideDist.get(x.id) || 0) > 0).length;
  log(mode === 'low' ? 'low tide shown: ' + moved + ' water box' + (moved === 1 ? '' : 'es') + ' with a tide lowered by their distance (only here; the game keeps its own tide)' : 'high tide shown (the water as placed)', 'ok');
}
on('project-opened', () => { S.tidePreview = 'high'; if (C.ents && C.ents._tideDist) C.ents._tideDist.clear(); });
on('entity-edited', () => { if (C.ents && C.ents._tideDist) C.ents._tideDist.clear(); if (S.tidePreview === 'low') setTidePreview('low'); });
export function ghostOverlayMesh(o) {        // a game map piece that arrives after the view was chosen gets it too (panels_left addPiece)
  const mode = S.overlay;
  if (o.userData.geoKind === 'collision') { if (S._colFromOverlay && !o.userData.invisibleWall) o.visible = true; return; }
  if (!isEditMap() || !ovMats[mode] || (mode !== 'height' && mode !== 'slope') || o.userData.geoKind !== 'visual' || o.userData.water || o.userData.invisibleWall) return;
  o.userData.ovKeep = o.material; o.material = ovMats[mode];
}
export function setShowFloor(v) { S.showFloor = v; C.ents.buildRoutes(); emit('show-floor'); log('Pikmin floor ' + (v ? 'shown in every mode' : 'shown only in ⇢ Pikmin paths'), 'info'); }
function walkTestToggle() { S.wp.walkTest = !S.wp.walkTest; S.wp.walkPts = []; if (!S.wp.walkTest) S.wp.walk = null; C.ents.buildRoutes(); if (C.renderToolbar) C.renderToolbar(); }
const KIND_WORD = { walk: 'ledge hop', fly: 'flight', oatchi: 'Oatchi jump', carry: 'carry path', branch: 'stick climb', cheap: 'shortcut', captain: 'Captain path', pikmin_work: 'work path', oatchi_walk: 'Oatchi path' };
function walkText(r) {
  if (r.error) return r.error;
  const uses = (u) => Object.entries(u || {}).map(([k, n]) => n + ' ' + (KIND_WORD[k] || k) + (n > 1 ? 's' : '')).join(', ');
  let t = r.ok ? '✓ Yes, they walk there by themselves (' + r.length_m + ' m' + (uses(r.uses) ? ', ' + uses(r.uses) : '') + ')' + (r.water ? ' · through water: only Blue / Ice Pikmin are safe' : '') : '' + r.reason;
  if (r.back && !r.ok) t += r.back.ok ? ' · carrying back: ✓ they walk back (' + r.back.length_m + ' m' + (uses(r.back.uses) ? ', ' + uses(r.back.uses) : '') + ', dashed)' : ' · carrying back: no way back';
  return t;
}
export async function walkClick(p) {
  S.wp.walkPts = [...(S.wp.walkPts || []), p.map((v) => +v.toFixed(1))];
  if (S.wp.walkPts.length === 1) { S.wp.walk = null; C.ents.buildRoutes(); if (C.renderToolbar) C.renderToolbar(); return; }
  const [a, b] = S.wp.walkPts; S.wp.walkPts = [];
  S.wp.walk = { a, b, res: { reason: 'reading the floor…' } }; if (C.renderToolbar) C.renderToolbar();
  const P = S.project;
  const res = await fetch('/api/project/' + encodeURIComponent(S.name) + '/walk', { method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ a, b, baseMap: P.baseMap || null, gameLinks: P.gameLinks || [], gameLinkEdits: P.gameLinkEdits || [], navlinks: P.navlinks || [] }) }).then((x) => x.json()).catch((e) => ({ error: String(e) }));
  if (!S.wp.walk || S.wp.walk.a !== a) return;
  S.wp.walk.res = res; log('' + walkText(res), res.ok ? 'ok' : 'info');
  C.ents.buildRoutes(); if (C.renderToolbar) C.renderToolbar();
}
// the same walk test between two given spots (a clay bridge: from the base to the bridge - Pikmin fetch the parts from the ship)
export async function walkBetween(a, b) {
  const P = S.project;
  const res = await fetch('/api/project/' + encodeURIComponent(S.name) + '/walk', { method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ a, b, baseMap: P.baseMap || null, gameLinks: P.gameLinks || [], gameLinkEdits: P.gameLinkEdits || [], navlinks: P.navlinks || [] }) }).then((x) => x.json()).catch((e) => ({ error: String(e) }));
  S.wp.walk = { a, b, res }; C.ents.buildRoutes(); if (C.renderToolbar) C.renderToolbar();
  return { res, text: walkText(res) };
}
export const floorInfo = () => ({ map: floorData.map, kinds: Object.fromEntries(Object.entries(floorData.by || {}).map(([k, f]) => [k, f.tris])) });
// which colour is which path (user 2026-10-19: "say what colour corresponds to which path ... what are the green paths"): only the kinds this map has
const OFF_BY_YOU = '#8a8f98';
export const CARRY_ROUTE = '#c6ff00';
export const CARRY_ROUTE_BIG = '#ffb300';       // a big treasure's route (it needs a way about 1.4 m wide, analysis.CARRY_RADIUS)           // the treasure carry routes of the level check (were white like the selection, and not in the colour list)
// the blue walkable floor is drawn only for a game map's floor; on your own ground Pikmin walk anywhere that is not too steep
export const floorShown = () => !!(S.project && S.project.baseMap && floorData.by && S.wpFloor !== false);
const KIND_HELP = {
  walk: 'A hop between two floor pieces that do not touch: Pikmin jump down a ledge or cross a gap here (the arrow shows the way; both ways when it has two). On the blue floor they walk anywhere by themselves.',
  fly: 'Only Winged Pikmin fly here.', oatchi: 'Oatchi jumps here (with the Captain on his back).', oatchi_walk: 'Oatchi walks here but does not jump.',
  carry: 'Pikmin carrying something use this.', captain: 'The Captain and Pikmin at work.', pikmin_work: 'Only Pikmin at work (carrying, pushing).', branch: 'Pikmin climb a stick here.',
  cheap: 'A shortcut the Pikmin prefer.', off: 'Closed: the object next to it (dotted line) opens it when the Pikmin finish it - a paper bag pushed over, a bridge built, a board turned, a plug pulled.' };
export function wpLegend() {
  let box = document.getElementById('wplegend');
  if (!S.project || S.tool !== 'waypoint') { if (box) box.remove(); return; }
  if (!box) { box = h('div', { id: 'wplegend', class: (() => { try { return localStorage.getItem('p4me.wplegend') === 'full' ? '' : 'compact'; } catch (e) { return 'compact'; } })() }); document.getElementById('center').append(box); }
  const have = new Set([...(S.project.gameLinks || []).map((l) => l.kind), ...S.project.navlinks.map((l) => l.type)].map((k) => (['jump', 'ledge', 'climb'].includes(k) ? 'walk' : k)));
  const anyOff = (S.project.gameLinkEdits || []).some((g) => g.off);
  const row = (col, name, help) => h('div', { class: 'wl-row', title: help }, h('span', { class: 'wl-sw', style: { background: col } }), h('div', {}, h('b', {}, name), h('div', { class: 'wl-help' }, help)));
  const flip = () => { box.classList.toggle('compact'); try { localStorage.setItem('p4me.wplegend', box.classList.contains('compact') ? 'compact' : 'full'); } catch (e) { /* not kept */ } wpLegend(); };
  box.replaceChildren(h('div', { class: 'wl-head', title: 'Click: show / hide what each colour means', onclick: flip }, 'Path colours', h('span', { class: 'wl-x' }, box.classList.contains('compact') ? 'what do they mean? ▸' : '▾')),
    ...(floorData.by && S.wpFloor !== false ? Object.keys(FLOOR_STYLE).filter((k) => floorData.by[k]).map((k) => row(FLOOR_STYLE[k][0], FLOOR_STYLE[k][1], FLOOR_STYLE[k][2])) : []),
    ...(S.project.baseMap ? [h('label', { class: 'wl-row wl-floor', title: 'Show the floor the Pikmin walk on (the game\'s real paths)' }, h('input', { type: 'checkbox', checked: S.wpFloor !== false, onchange: (e) => { S.wpFloor = e.target.checked; C.ents.buildRoutes(); } }), 'Show the walkable floor')] : []),
    ...Object.keys(KIND_HELP).filter((k) => have.has(k)).map((k) => row(KIND_STYLE[k][0], KIND_STYLE[k][1], KIND_HELP[k])),
    ...(anyOff ? [row(OFF_BY_YOU, 'Switched off by you', 'A game path you removed: Pikmin no longer use it (↺ As in game brings it back).')] : []),
    row('#ffffff', 'Selected', 'Click any line or point to select it; or Del removes it.'),
    ...((S.project.gameLinks || []).length ? [h('div', { class: 'wl-help' }, 'Faint lines are the game\'s own paths, bright ones are yours.')] : []));
}
// the game's own paths: edits keyed by the original ends (a0, b0); off = switched off, else moved to a / b (user 2026-10-19)
export function gameEdit(l0) { return (S.project.gameLinkEdits || []).find((g) => SAME(g.a0, l0.a) && SAME(g.b0, l0.b)); }
function gameEditOf(l0) {
  let g = gameEdit(l0);
  if (!g) { g = { a0: l0.a.slice(), b0: l0.b.slice(), a: l0.a.slice(), b: l0.b.slice(), area: l0.area, kind: l0.kind, bidir: !!l0.bidir }; (S.project.gameLinkEdits ||= []).push(g); }
  return g;
}
export function gameLinkAction(what) {
  const l0 = S.wp.gsel; if (!l0) return;
  const before = JSON.stringify(S.project.gameLinkEdits || []);
  if (what === 'off') gameEditOf(l0).off = true;
  else S.project.gameLinkEdits = (S.project.gameLinkEdits || []).filter((g) => !(SAME(g.a0, l0.a) && SAME(g.b0, l0.b)));
  const after = JSON.stringify(S.project.gameLinkEdits);
  pushUndo({ label: what === 'off' ? 'switch off a game path' : 'game path back', undo: () => { S.project.gameLinkEdits = JSON.parse(before); C.ents.buildRoutes(); markDirty('json'); }, redo: () => { S.project.gameLinkEdits = JSON.parse(after); C.ents.buildRoutes(); markDirty('json'); } });
  C.ents.buildRoutes(); markDirty('json'); if (C.renderToolbar) C.renderToolbar();
  log(what === 'off' ? 'game path switched off (red): Pikmin no longer use it' : 'game path back as in the game', 'ok');
}
// box select (user 2026-12-05 "when I click and drag let me select multiple paths to easily remove them"): every shown path whose middle is in the
// screen box - yours and the game's; Del / Remove N paths takes yours out and switches the game's off, one undo step
export function wpSelectRect(x0, y0, x1, y1) {
  const P = S.project; if (!P) return 0;
  const rc = C.vp.renderer.domElement.getBoundingClientRect(), L = Math.min(x0, x1), R = Math.max(x0, x1), T = Math.min(y0, y1), B = Math.max(y0, y1);
  const inside = (a, b) => { const v = U2V((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2).project(C.vp.camera); if (v.z > 1) return false; const x = rc.left + (v.x + 1) / 2 * rc.width, y = rc.top + (1 - v.y) / 2 * rc.height; return x >= L && x <= R && y >= T && y <= B; };
  const own = P.navlinks.filter((l) => wpVisible(l.type) && inside(l.a, l.b));
  const game = (S.showGameLinks !== false || S.tool === 'waypoint') ? (P.gameLinks || []).filter((l0) => { if (!wpVisible(l0.kind)) return false; const ge = gameEdit(l0); if (ge && ge.off) return false; const l = ge ? ge : l0; return inside(l.a, l.b); }) : [];
  S.wp.sel = null; S.wp.lsel = null; S.wp.gsel = null; S.wp.pending = false;
  S.wp.multi = own.length + game.length ? { own, game } : null;
  C.ents.buildRoutes(); if (C.renderToolbar) C.renderToolbar();
  if (S.wp.multi) log((own.length + game.length) + ' paths selected (' + own.length + ' yours, ' + game.length + ' of the game) - Del removes them', 'info');
  return own.length + game.length;
}
export function removeWpMulti() {
  const P = S.project, m = S.wp.multi; if (!P || !m) return false;
  const before = { n: JSON.stringify(P.navlinks), g: JSON.stringify(P.gameLinkEdits || []) };
  P.navlinks = P.navlinks.filter((l) => !m.own.includes(l));
  for (const l0 of m.game) gameEditOf(l0).off = true;
  const after = { n: JSON.stringify(P.navlinks), g: JSON.stringify(P.gameLinkEdits || []) };
  const put = (v) => { P.navlinks = JSON.parse(v.n); P.gameLinkEdits = JSON.parse(v.g); S.wp.multi = null; C.ents.buildRoutes(); markDirty('json'); emit('entities-changed'); if (C.renderToolbar) C.renderToolbar(); };
  pushUndo({ label: 'remove ' + (m.own.length + m.game.length) + ' paths', undo: () => put(before), redo: () => put(after) });
  S.wp.multi = null; wpChanged(); log(m.own.length + ' of your paths removed' + (m.game.length ? ', ' + m.game.length + ' game paths switched off' : ''), 'ok'); return true;
}
// walking only / flying only (user 2026-10-19: "have the flying only walking routes")
export function wpVisible(kind) { const f = S.wp.show || 'all'; return f === 'all' || (f === 'fly' ? kind === 'fly' : kind !== 'fly'); }

// ---------------------------------------------------------------- top bar: map, test, export
let mapNames = {};
export async function loadMapNames() { try { mapNames = await fetch('/api/map-names').then((r) => r.json()); } catch (e) { mapNames = {}; } updateTopbar(); }
export const mapName = (id) => (id ? mapNames[id] || id.split('/').pop() : '—');
// the Simple / Expert switch was removed (user 2026-10-22: "remove the simple thing"): everything is always shown
export function isSimple() { return false; }
export function setSimple() { document.body.classList.remove('simple'); }
document.body.classList.remove('simple');
// the open project as a button: recent projects (one click switches, the current one is saved first) + start something new
export async function projectMenu(anchor) {
  document.querySelectorAll('.projmenu').forEach((m) => m.remove());
  const list = (await api.projects().catch(() => [])).filter((p) => !/^zz_/.test(p.name)).sort((a, b) => b.mtime - a.mtime).slice(0, 12);
  const go = async (fn) => { menu.remove(); if (S.name && S.dirty.size) await C.saveProject(); await fn(); };
  const kind = (p) => (p.data ? 'game changes only' : p.edit ? mapName(p.slot) + ({ day: ' · Day', night: ' · Night', hero: ' · Shipwreck Tale', main: '', lvs: ' · LVS', demo: ' · Cutscenes' }[p.mode] || '') : 'own map' + (p.slot ? ' → ' + mapName(p.slot) : ''));
  const menu = h('div', { class: 'projmenu' },
    h('div', { class: 'muted small' }, 'Your projects'),
    ...list.map((p) => h('div', { class: 'item' + (p.name === S.name ? ' sel' : ''), onclick: () => (p.name === S.name ? menu.remove() : go(() => C.openProject(p.name))) }, h('b', {}, p.name), h('span', { class: 'sub' }, kind(p)))),
    h('div', { class: 'msep' }),
    h('div', { class: 'item', onclick: () => go(() => openGameMapDialog()) }, 'Edit a game map…'),
    h('div', { class: 'item', onclick: () => go(() => newLevelWizard()) }, 'Make a level…'),
    h('div', { class: 'item', onclick: () => go(() => C.openProjectDialog()) }, 'All projects…'));
  const r = anchor.getBoundingClientRect();
  menu.style.left = Math.max(8, r.left) + 'px'; menu.style.top = (r.bottom + 4) + 'px';
  document.body.append(menu);
  setTimeout(() => addEventListener('click', function off(ev) { if (!menu.contains(ev.target)) { menu.remove(); removeEventListener('click', off); } }), 0);
}
// the level's id in the game, over the map (user 2026-12-06: "totally new level should have their in game name placed over map. So we can call
// this specific map"): a new level of its own = CaveNNN_Fxx, everything else = the game map it builds into (overworld areas cannot be new yet)
export function levelId(P = S.project) {
  if (!P || !P.slot) return null;
  const b = P.build || {};
  // (2026-12-08 player friendly: a new level by its name in the mod - 'Mossy Hollow, sublevel 1' / the map's game name - the id small)
  const me = S.hack && (S.hack.members || []).find((m) => m.name === P.name);
  const own = P.menuName || (me && HK.mapLabel(me) !== 'Sublevel' && me.caveId ? HK.mapLabel(me) : null) || HK.niceTitle({ project: P.name, title: P.name });
  if (P.newEntry && P.slot.kind === 'cave') return { id: (b.newCaveId || P.newCaveId || 'Cave900') + '_F' + String(+b.newFloor || 0).padStart(2, '0'), name: me && me.caveId && HK.mapLabel(me) !== 'Sublevel' ? HK.mapLabel(me) : own, note: '' };
  if (P.newEntry && P.slot.kind === 'area') return { id: b.newAreaId || 'Area900', name: own, note: '' };       // newarea.py (2026-12-06)
  const into = b.intoMap, full = into || P.slot.map || P.baseMap || '', m = full.split('/').pop();
  if (!m || P.slot.dataOnly) return null;
  // (2026-12-08 player friendly: the game's name big, the file id small; a swap shows the place it goes)
  return { id: m, name: mapName(full), note: into ? 'copy of ' + mapName(P.baseMap) : '' };
}
export function levelIdBadge() {
  const c = document.getElementById('center'); if (!c) return;
  let el = document.getElementById('levelid');
  const L = levelId();
  if (!L) { if (el) el.remove(); return; }
  if (!el) { el = h('div', { id: 'levelid' }); c.append(el); }
  el.title = 'This map\'s name in the game files: ' + L.id;
  // (2026-12-08: a named level shows its name only - the file id is in the hover text; a copy still says 'copy of …')
  el.replaceChildren(...(L.name ? [h('b', {}, L.name), L.note ? h('span', {}, L.note) : null].filter(Boolean) : [h('b', {}, L.id), h('span', {}, L.note)]));
}
export function updateTopbar() {
  HK.showHack();                        // the hack's name, big, top left
  levelIdBadge();
  const bar = $('#v1bar'); if (!bar) return;
  if (!S.project) { bar.replaceChildren(h('button', { class: 'tbtn', onclick: () => startScreen() }, 'Start')); return; }
  const P = S.project, mode = P.slot && P.slot.edit ? 'editing' : P.slot && P.slot.append ? 'adding to' : 'replaces';
  bar.replaceChildren(
    S.hack ? HK.mapSwitcher() : P.slot && P.slot.dataOnly ? h('span', { class: 'mappill' }, h('b', {}, 'Game changes only'), ' (no map)') : h('span', { class: 'mappill', title: P.slot && P.slot.edit ? 'This project edits this game map. Click: your projects (to work on another map)' : 'Game map this project replaces (' + ((P.slot && P.slot.map) || 'none') + ') - click to choose', onclick: (ev) => { if (P.slot && P.slot.edit) { ev.stopPropagation(); projectMenu(ev.currentTarget); } else chooseMapDialog(); } }, h('span', { class: 'muted' }, mode + ' '), h('b', {}, mapName(P.slot && P.slot.map) + ({ day: ' · Day', night: ' · Night', main: ' · Main game', hero: " · Olimar's Shipwreck Tale", lvs: ' · LVS battle list', demo: ' · Cutscene objects' }[P.slot && P.slot.mode] || '')), ' ▾'),
    ...[nightSwitch()].filter(Boolean),          // only on a night map (a bare null printed 'null' on the bar)
    navButton(),
    statusPill(() => C.showRight && C.showRight('Check')),
    h('button', { class: 'tbtn go', title: 'Build the mod and ' + (isRyujinx() ? 'install it into the emulator' : intoText()) + ' (start the game yourself)', onclick: () => testInRyujinx() }, '▶ ' + testLabel()),
    h('button', { class: 'tbtn', title: 'Make a release zip of this map mod', onclick: () => exportModDialog() }, '⇪ Export mod'));
}
on('hack-changed', () => updateTopbar());
// a night map is three maps in one (user 2026-12-03: "the night maps should have different maps based on the mission ... so it only shows the
// creatures of that specific night"): the game keeps all three night expeditions in the same files, so they cannot be separate projects (the
// builds would overwrite each other). Night 1 / 2 / 3 show that night's creatures + what is there every night; what you place goes into it.
function nightSwitch() {
  if (!(S.project && S.project.slot && S.project.slot.mode === 'night') || !C.ents) return null;
  const f = C.ents.nightFilter, go = (n) => { C.ents.showTime(n); updateTopbar(); log(n == null ? 'all three nights shown together' : 'night ' + n + ': what is there in night ' + n + ' (and every night); the rest is hidden. New objects go into night ' + n, 'ok'); };
  return h('span', { class: 'nightswitch', id: 'nightswitch', title: 'This map has three night expeditions (night 0, 1, 2). Pick one to see only what is there that night.' },
    // user 2026-12-03: "have a button to show all. Show night 0, night 1, night 2. and show all. So the player can easily see what is active which night"
    ...[0, 1, 2].map((n) => h('button', { class: 'tbtn' + (f === n ? ' active' : ''), title: 'Only what is there in night ' + n + ' (the game\'s night pattern ' + n + '); the rest is hidden', onclick: () => go(n) }, 'Night ' + n)),
    h('button', { class: 'tbtn' + (f == null ? ' active' : ''), title: 'All three nights at once', onclick: () => go(null) }, 'Show all'));
}
// the Pikmin floor (navmesh) is updated when you press this (user 2026-10-22: place many objects, then update in one go); a build always updates it first
const navUpdate = () => import('./connections.js').then((m) => m.updateNavmesh());
function navButton() {
  const n = S.navPending || 0;
  return h('button', { class: 'tbtn navupd' + (n ? ' due' : ''), id: 'navupd', style: { display: n ? '' : 'none' }, title: 'Update the floor the Pikmin walk on, the fallen paper bags, bridges and connection lines for your changes (the editor stops for a moment while it works). Test this level and Export mod do this by themselves.', onclick: () => navUpdate() },
    n ? 'Update Pikmin floor (' + n + (n === 1 ? ' change' : ' changes') + ')' : '');
}
on('nav-pending', () => { const b = document.getElementById('navupd'); if (b) b.replaceWith(navButton()); });
on('playcheck', () => { const b = document.getElementById('pc-pill'); if (b) b.replaceWith(statusPill(() => C.showRight && C.showRight('Check'))); });
export async function chooseMapDialog() {
  const P = S.project; if (!P) return;
  if (P.slot && P.slot.edit) {         // a game-map edit belongs to its map: moving it to another map mixes two maps (user 2026-10-19: ducks never showed up)
    await dialog('This project edits ' + mapName(P.baseMap || P.slot.map), h('div', {}, h('p', {}, 'Its objects come from that map, so it always builds into that map.'),
      h('p', {}, 'To work on another map: (top left) ▸ Edit a game map.')), [{ label: 'OK', primary: true }]);
    return;
  }
  const SUGGEST = 'Madori/Cave/Cave000/Cave000_F00';                       // the first cave of the game: reached in minutes, a good place to try a level
  const maps = S.maps.filter((m) => ['area', 'cave'].includes(m.kind)).sort((a, b) => (b.id === SUGGEST) - (a.id === SUGGEST));
  let q = '', chosen = P.slot.map || (P.slot.edit ? null : SUGGEST);
  const list = h('div', { class: 'maplist' });
  const draw = () => list.replaceChildren(...maps.filter((m) => !q || (mapName(m.id) + m.id).toLowerCase().includes(q)).map((m) => h('div', { class: 'item' + (m.id === chosen ? ' sel' : ''), onclick: () => { chosen = m.id; draw(); } }, mapThumb(m.id), h('b', {}, (m.id === SUGGEST && !P.slot.edit ? '' : '') + mapName(m.id)), h('span', { class: 'sub' }, m.kind + ' · ' + m.id.split('/').pop()))));
  draw();
  const body = h('div', {}, P.slot.edit ? null : h('div', { class: 'card' }, 'Easiest to try: ', h('b', {}, mapName(SUGGEST)), ' - the first cave of the game. Your level appears when you walk into it (you reach it a few minutes into a new game).'),
    h('input', { type: 'search', placeholder: 'search maps…', oninput: (e) => { q = e.target.value.toLowerCase(); draw(); } }), list,
    h('div', { class: 'hint' }, P.slot.edit ? 'This project edits a game map. Picking another map moves your objects to that map (positions stay the same numbers).' : 'Your map takes the place of the chosen game map when the mod is enabled. Remove the mod to get the original back.'));
  if ((await dialog('Which game map?', body, [{ label: 'Cancel', value: null }, { label: 'Use this map', primary: true, value: 'ok' }])) !== 'ok' || !chosen) return;
  if (!(await HK.slotFree(chosen))) return;
  P.slot.map = chosen; P.slot.kind = chosen.includes('/Ddb/') ? 'ddb' : chosen.includes('Madori/') ? 'cave' : 'area'; markDirty('json'); updateTopbar(); log('target map: ' + mapName(chosen));
}
async function runJob(options, title) {
  const JV = jobView(title, 'Building…'), out = JV.out, status = JV.status, dlgP = JV.dlg;      // the big build screen (2026-12-06)
  await C.saveProject({ snapshot: true });
  try {
    const { job } = await api.exportStart({ project: S.name, options });
    let since = 0;
    for (;;) {
      const j = await api.job(job, since); since = j.next;
      JV.addLog(j.log); JV.progress(j.progress);
      if (j.done) {
        JV.finish(j.ok); status.className = 'jobstatus bj-status ' + (j.ok ? 'ok' : 'err');
        status.textContent = j.ok ? (j.result && j.result.installed ? (isRyujinx() ? '✓ Installed into the emulator as "' + j.result.mod + '". Enable it in the emulator (Manage mods) and start the game. If the game is open, restart it.' : installedText(j.result.mod, j.result.installed)) : j.result && j.result.release ? '✓ Release zip: ' + j.result.release : '✓ Done') : '✕ Build failed: see the log below.';
        log(j.ok ? 'build finished' : 'build FAILED', j.ok ? 'info' : 'error');
        return { ok: j.ok, result: j.result, dlg: dlgP };
      }
      await new Promise((r) => setTimeout(r, 400));
    }
  } catch (e) { JV.finish(false); status.className = 'jobstatus bj-status err'; status.textContent = '✕ ' + e.message; return { ok: false }; }
}
// user 2026-11-30: "a test this level and on the main menu you get a test level button that brings you to that exact level. And only that level has
// to be baked" + "not every player is going to use ryujinx": only the open level is built (since 2026-12-05 the other maps are left out of the test mod),
// installed wherever Help > Setup says (Ryujinx, another emulator, a folder, a Switch SD card); the code extra "Test this level" renames the title
// screen's main button and takes you to the level after your save loads
export async function testInRyujinx() {
  const P = S.project; if (!P) return;
  if (!P.slot || (!P.slot.map && !P.slot.dataOnly)) { await chooseMapDialog(); if (!P.slot.map) return; }
  if (UEG.makesGround(P) && !UEG.ueReady()) { await UEG.askForUE('build'); return; }        // own ground: Unreal makes it (2026-12-02)
  const B = (P.build ||= { chunk: 128, lods: 3, collision: 'complex', install: true, release: false, modName: P.name, includeEntities: true, version: '1.0' });
  const f = { reset: B.resetGen ?? (P.slot.kind === 'cave'), full: false, oatchi: B.testOatchi || 1, tools: B.testTools === true };
  if (S.navPending) await navUpdate();
  await C.saveProject();
  const pc = await runPlayCheck().catch(() => null), hd = headline(pc);
  const checks = pc ? h('div', { class: 'card' }, h('div', { class: 'pc-head pc-' + hd.state }, h('b', {}, hd.text)), pc.todo ? rowsView(pc, true) : null) : null;
  const name = P.menuName || S.name;
  // (2026-12-05: the other maps of the mod are not in a test build any more - user "only build the current map for test this level" - so
  // their missing game map does not stop it)
  const more = [
    // (2026-12-06: the test runs in save E, a fresh copy of the test save at every start - the player's own saves are not used, so no map reset)
    P.slot.dataOnly ? null : checkbox('Build everything again (ground and level too)', false, (v) => (f.full = v)),
    (P.slot.dataOnly || P.slot.edit) ? null : checkbox('Bake soft light and shadows into the ground (slower)', (P.settings || {}).bakeLighting === true, (v) => { f.bake = v; }),
    S.hack ? h('div', { class: 'card' }, HK.extrasBlock()) : null];
  // user 2026-12-08: where this map goes, with the same fixes as the 'Where your maps go' window; Build and test waits until nothing stops it
  const whereLine = h('div', {});
  let testStop = false, testBtn = null;
  const redrawLine = async () => {
    if (!S.hack || P.slot.dataOnly) return;
    try {
      const d = await HK.whereData(), r = (d.maps || []).find((x) => x.project === S.name);
      if (!r) return;
      testStop = r.problems.some((q) => q.level === 'stop');
      whereLine.replaceChildren(HK.whereTable(d, redrawLine, { only: S.name }));
      if (testBtn) { testBtn.disabled = testStop; testBtn.title = testStop ? 'Fix the red problem above first' : ''; }
    } catch (e) { log(e.message, 'warn'); }
  };
  await redrawLine();
  // (2026-12-08 user: "don't put text everywhere": one short line instead of the build explanation + numbered steps; details in hover hints)
  const tt = checkbox('Test tools in the game (hold L + R, press Minus)', f.tools, (v) => { f.tools = v; });
  tt.title = 'A tool bar at the bottom of the screen: fly, save a spot and go back to it, jump to the landing spots, next / previous cave floor, restart the level, grow Oatchi and reset the map save. Only in this test, never in an exported mod.';
  const body = h('div', {}, whereLine,
    P.slot.dataOnly ? null : h('div', { class: 'card teststeps' },
      h('div', { class: 'muted', title: 'Only this level is built' + (/Madori\/Cave/.test(P.slot.map || '') ? ' (with the other floors of its cave)' : '') + '; Export mod builds every map of the mod. The test uses save E, so your own saves stay as they are.' },
        'Start the game: it goes straight into this level.'),
      select('Oatchi', [{ value: '1', label: 'Small (pup)' }, { value: '2', label: 'Middle' }, { value: '3', label: 'Full grown' }], String(f.oatchi), (v) => { f.oatchi = +v; }),
      // 2026-12-07 (user: an extra setting when testing a mod): the in-game Test tools of the test-level code extra (line 3 of level.txt)
      tt),
    checks, ...foldSection('More options', more, { what: 'save reset, build everything, light' }));
  const tpr = dialog('Test this level', body, [{ label: 'Cancel', value: null }, { label: 'Build and test', primary: true, value: 'ok' }]);
  testBtn = document.querySelector('#dialogs .dialog-back:last-child .btns button.primary');
  if (testBtn) { testBtn.disabled = testStop; testBtn.title = testStop ? 'Fix the red problem above first' : ''; }
  if ((await tpr) !== 'ok') return;
  B.resetGen = f.reset; B.testOatchi = f.oatchi; B.testTools = f.tools; markDirty('json');
  if (f.bake !== undefined && f.bake !== ((P.settings || {}).bakeLighting === true)) { (P.settings ||= {}).bakeLighting = f.bake; markDirty('json'); await C.saveProject(); }
  // S171 a build that was installed ticks 'Try it in the game' (with the time; changes after it do not untick it)
  const done = (r) => { if (r && r.ok && r.result && r.result.installed) { P.testedAt = Date.now(); markDirty('json'); C.saveProject().catch(() => {}); refillChecklists(); } };
  if (S.hack) { await HK.hackSettings({ resetGen: f.reset }); done(await HK.buildHack({ install: true, release: false, resetGen: f.reset, fullBuild: f.full, onlyMap: S.name, testMap: P.slot.dataOnly ? null : S.name, testOatchi: f.oatchi, testTools: f.tools, modName: S.hack.modName, version: S.hack.version }, 'Test this level')); return; }
  done(await runJob(Object.assign({}, B, { install: true, release: false, resetGen: f.reset, fullBuild: f.full, testMap: P.slot.dataOnly ? null : S.name, testOatchi: f.oatchi, testTools: f.tools }), 'Test this level'));
}
// what this build changes and what to look at in the game (v3 C5), in plain words
export function changeSummary(P) {
  const E = P.entities || [];
  const added = E.filter((e) => e.kind === 'game' && !(e.props && e.props._source));
  const moved = E.filter((e) => e.props && e.props._orig && e.props._source && Math.hypot(e.pos[0] - e.props._orig.pos[0], e.pos[1] - e.props._orig.pos[1], e.pos[2] - e.props._orig.pos[2]) > 1);
  const tuned = E.filter((e) => e.props && ((e.props.blobEdits || []).length || (e.props.drops && e.props._source) || e.props.conds));
  const names = (L) => { const c = {}; L.forEach((e) => { c[e.name] = (c[e.name] || 0) + 1; }); return Object.entries(c).slice(0, 6).map(([n, k]) => (k > 1 ? k + '× ' : '') + n).join(', ') + (Object.keys(c).length > 6 ? ' …' : ''); };
  const data = (P.dataEdits || []).length + (P.questEdits || []).length + (P.questNew || []).length + (P.texts || []).length;
  const mode = { day: ' in the day', night: ' at night', hero: " in Olimar's Shipwreck Tale", main: '', lvs: '' }[P.slot && P.slot.mode] || '';
  const lines = [];
  if (added.length) lines.push('New: ' + names(added));
  if (moved.length) lines.push('Moved: ' + names(moved));
  if (tuned.length) lines.push('Changed settings / connections / drops: ' + names(tuned));
  if (data) lines.push(data + ' game-wide change' + (data === 1 ? '' : 's') + ' (enemies, quests, rules or texts)');
  if (!lines.length) lines.push('Nothing changed yet - the game will look exactly as before.');
  const look = [];
  if (P.slot && P.slot.map) look.push('Go to ' + mapName(P.slot.map) + mode + '.');
  if (added.length || moved.length) look.push('Look for: ' + names([...added, ...moved]) + '.');
  if (tuned.length) look.push('Try the changed ones: ' + names(tuned) + '.');
  look.push('Restart the game in the emulator after it is installed (it only loads mods at start).');
  return h('div', { class: 'card' }, section('What you changed'), ...lines.map((l) => h('div', {}, '• ' + l)),
    section('What to look at in the game'), ...look.map((l) => h('div', {}, '• ' + l)));
}
export async function exportModDialog() {
  const P = S.project; if (!P) return;
  if (S.navPending) await navUpdate();
  if (S.hack) {                          // one zip with every map of the hack
    const f = { name: S.hack.modName || S.hack.name, version: S.hack.version || '1.0' };
    const n = (S.hack.members || []).length;
    const body = h('div', {}, textfield('Mod name', f.name, (v) => (f.name = v)), textfield('Version', f.version, (v) => (f.version = v)),
      h('div', { class: 'card' }, HK.extrasBlock()));
    // user 2026-12-08 ("put the build menu when you click on export mod ... it is confusing now"): where every map goes, on top; Make zip waits
    // until nothing stops the build (the build used to stop at map 8 of 9 on an edit set to another map)
    const where = h('div', {}), whereHead = h('div', {});
    let stops = 0, zipBtn = null;
    const redrawWhere = async () => {
      let d; try { d = await HK.whereData(); } catch (e) { log(e.message, 'error'); return; }
      stops = d.stops || 0;
      whereHead.replaceChildren(...[section('Where your maps go'), stops ? h('div', { class: 'where-stoptext' }, 'Fix the red ' + (stops === 1 ? 'row' : 'rows') + ' first.') : null].filter(Boolean));
      where.replaceChildren(HK.whereTable(d, redrawWhere));
      if (zipBtn) { zipBtn.disabled = stops > 0; zipBtn.title = stops ? 'Fix the red problems above first' : ''; }
    };
    body.prepend(whereHead, where);
    await redrawWhere();
    const pr = dialog('Export mod', body, [{ label: 'Cancel', value: null }, { label: 'Make zip', primary: true, value: 'ok' }], { cls: 'wide' });
    zipBtn = document.querySelector('#dialogs .dialog-back:last-child .btns button.primary');
    if (zipBtn) { zipBtn.disabled = stops > 0; zipBtn.title = stops ? 'Fix the red problems above first' : ''; }
    if ((await pr) !== 'ok') return;
    await HK.hackSettings({ modName: f.name.trim().replace(/ /g, '-'), version: f.version });
    await HK.buildHack({ install: false, release: true, modName: S.hack.modName, version: S.hack.version }, 'Export mod');
    return;
  }
  const B = (P.build ||= { modName: P.name, version: '1.0' });
  const f = { name: B.modName || P.name, version: B.version || '1.0' };
  const body = h('div', {}, textfield('Mod name', f.name, (v) => (f.name = v)), textfield('Version', f.version, (v) => (f.version = v)),
    h('div', { class: 'hint' }, 'Makes ONE zip with the plain folder layout (' + (f.name || 'mod') + '/romfs/…) that players copy into the mods folder of their emulator or atmosphere/contents/0100B7C00933A000 (Switch). Saved to the modkit release folder on the SSD.'));
  if ((await dialog('Export mod', body, [{ label: 'Cancel', value: null }, { label: 'Make zip', primary: true, value: 'ok' }])) !== 'ok') return;
  B.modName = f.name.trim().replace(/ /g, '-'); B.version = f.version; markDirty('json');
  await runJob(Object.assign({}, B, { install: false, release: true }), 'Export mod');
}

// ---------------------------------------------------------------- start screen
// ---- guided start + level checklist (v3 C1: a 12-year-old should get from nothing to a tested level)
export async function newLevelWizard() {
  let close = null;
  const card = (icon, title, text, fn, pic) => h('div', { class: 'scard big', onclick: async () => { close && close(); await fn(); } }, pic ? mapThumb(pic) : h('div', { class: 'sicon' }, icon), h('b', {}, title), h('div', { class: 'muted' }, text));
  const body = h('div', { class: 'start' }, h('p', {}, 'Where should your level be?'),
    h('div', { class: 'scards' },
      card('', 'A cave floor', 'Start from one of the game\'s cave floors: walls and floor are there, you add the fun.', () => openGameMapDialog(null, 'cave'), 'Cave000_F00'),
      card('', 'An overworld area', 'Start from a big area (choose Day, Night or Olimar\'s Shipwreck Tale).', () => openGameMapDialog(null, 'area'), 'Area001')),
    h('div', { class: 'hint' }, 'After it opens, the checklist on the right (click on empty space) shows what your level still needs.'));
  const p = dialog('Make a level', body, [{ label: 'Close' }]);
  close = () => { const b = document.querySelector('#dialogs .dialog-back:last-child'); if (b) b.remove(); };
  return p;
}
// "Add one" in the level checklist: open that group AND start placing a first pick (the game's most used one that is not in the level yet), so the next click on
// the ground places it (round 2026-10-22: the button only switched the list and wrote a hint in the log, easy to miss). Another picture on the left changes it.
const FIRST_PICKS = ['GKochappy', 'GChappy', 'GFrog', 'GTobinko', 'GKaburi', 'GMar', 'GVarGateSoftNoPillar', 'GHiba', 'GYBoxSmall'];      // well-known enemies first (the most used one is the Mitite swarm); S164 obstacles: a dirt wall, a fire geyser, a paper bag (the most used walls are invisible blocking blocks)
// S159 the checklist's 'Place it' for the Captain start / ship of an own level: picked like a picture on the left, then click the ground
export function addMarker(m) {
  const it = MARKER_ITEMS.find((x) => x.marker === m); if (!it) return;
  S.placeClass = it.cls; emit('place-class', it); setLibGroup('Bases, exits & caves'); C.setTool('place'); S.placeOnce = true; if (C.toolHint) C.toolHint();
  log('click on the ground to place the ' + it.name + ' (Esc = stop)', 'ok');
}
export function addOne(g) {
  const first = (it) => { const i = FIRST_PICKS.indexOf(it.short); return i < 0 ? 99 : i; };
  const inLevel = new Set(((S.project && S.project.entities) || []).map((e) => e.cls));
  const pick = LIB.items.filter((it) => it.group === g && !it.noPlace && !it.onlyDropped && it.count > 0 && !/^Night|Spline/.test((it.short || '').replace(/^G/, '')))
    .sort((a, b) => (inLevel.has(a.cls) - inLevel.has(b.cls)) || (first(a) - first(b)) || (b.count - a.count))[0];
  if (pick) { S.placeClass = pick.cls; emit('place-class', pick); }
  setLibGroup(g);
  if (!pick) { log('pick a picture on the left, then click on the ground (or drag it onto the map)'); return; }
  C.setTool('place'); S.placeOnce = true; if (C.toolHint) C.toolHint();      // S170 'Add one' places one, then back to Select (a second click selects instead of placing again)
  log('click on the ground to place: ' + pick.name + ' (or pick another picture on the left; Esc = stop)', 'ok');
  setTimeout(() => { const t = document.querySelector('#left .tilegrid .tile.sel'); if (t) t.scrollIntoView({ block: 'center' }); }, 300);
}
// S142: a level to play in one click, on an own map: what is missing of a Captain start + ship (in the west quarter), 5 treasures and 4 enemies (well-known
// ones), all on dry flat ground (decorate_math 'flat'), spread out, treasures and enemies at least 12 m from the start; one Undo step
export async function starterLevel(opt = {}) {
  const P = S.project, T = S.terrain; if (!P || !T || isEditMap()) { log('a starter level is for your own maps', 'warn'); return 0; }
  const W = (T.n - 1) * T.cell, x0 = T.origin[0], y0 = T.origin[1], seed = Math.floor(Math.random() * 1e6);
  const spots = (poly, spacing, n) => DM.decorate(T, 'flat', { perArea: 50, spacing, poly, seed, max: n * 4 }).pos;
  const out = [], has = (m) => P.entities.some((e) => e.marker === m), has0 = { start: has('player_start'), ship: realWayOut(P.entities) };
  const west = [[x0 + W * 0.1, y0 + W * 0.2], [x0 + W * 0.3, y0 + W * 0.2], [x0 + W * 0.3, y0 + W * 0.8], [x0 + W * 0.1, y0 + W * 0.8]];      // S167: from 10 % in (the landscapes' rim reaches ~6 %; its flat top is no start)
  const startSpots = spots(west, 400, 4);
  let steps = 0;
  // S160 the ship = a real Base (pod + landing spot, + cave exit in a cave slot; a Ship marker is never built); it puts the Captain start in front of it
  // (the start first, on its own dry flat spot: the Base kit would put one 2.5 m in front of it without looking at the ground)
  let start = (P.entities.find((e) => e.marker === 'player_start') || {}).pos;
  if (!start && startSpots.length) { const [x, y] = startSpots.shift(), en = makeEntity(MARKER_ITEMS[0], x, y); en.pos[2] = C.ents.groundZ(x, y); C.ents.addEntities([en], 'starter level: Captain start'); steps++; start = en.pos; }
  if (!has0.ship && startSpots.length) { const [x, y] = startSpots.shift(), kit = BASE_ITEMS.find((b) => b.kit === ((P.slot || {}).kind === 'area' ? 'area' : 'cave')); placeKit(kit, x, y, C.ents.groundZ(x, y)); steps++; }
  const s0 = start || [x0 + W * 0.15, y0 + W / 2];
  // S143: only ground the Pikmin can walk to from the start (the walkability analysis, class 0 = walkable and reachable); without it: dry flat ground
  if (out.length) { C.ents.addEntities(out.splice(0), 'starter level: Captain start'); steps++; }
  let reach = null;
  try {
    await C.saveProject();
    const AP = (P.settings && P.settings.agentParams) || {}, res = await api.analyse({ project: S.name, agent: P.settings && P.settings.agent, params: Object.keys(AP).length ? AP : null });
    const cls = new Uint8Array(res.data); if (cls.length === T.n * T.n) reach = cls;
  } catch (e) { /* no analysis: dry flat ground is used */ }
  const reachable = (p) => { if (!reach) return true; const i = Math.round((p[1] - y0) / T.cell), j = Math.round((p[0] - x0) / T.cell); return i >= 0 && j >= 0 && i < T.n && j < T.n && reach[i * T.n + j] === 0; };
  // S179 a small puzzle too: a Treasure pen (a walled yard, its door a dirt wall the Pikmin break, a treasure inside) on flat dry ground the Pikmin
  // reach, 16 m or more from the start, its door toward the start; put in before the treasures and enemies, which keep out of its square
  let pen = null, penHalf = 1100;
  if (opt.pen !== false && C.pastePieceAt && !P.entities.some((e) => /GVarGateSoftNoPillar/.test(e.cls || ''))) {
    const n = T.n, objs = P.entities.filter((e) => e.pos);
    // the big pen (22 m square) where there is room, else the small one (14 m)
    const flatSq = (x, y, half) => { let lo = Infinity, hi = -Infinity; for (let dx = -half; dx <= half; dx += 100) for (let dy = -half; dy <= half; dy += 100) {
      const X = x + dx, Y = y + dy; if (X < x0 + W * 0.08 || Y < y0 + W * 0.08 || X > x0 + W * 0.92 || Y > y0 + W * 0.92) return false;
      const k = Math.round((Y - y0) / T.cell) * n + Math.round((X - x0) / T.cell); if (T.water && T.water[k]) return false; lo = Math.min(lo, T.h[k]); hi = Math.max(hi, T.h[k]); } return hi - lo < 150; };      // the paste flattens its square (the landscapes' bumps are ~0.5 m)
    const cand = spots(null, 500, 100).filter((p) => reachable(p) && Math.hypot(p[0] - s0[0], p[1] - s0[1]) > 1600);
    for (const [piece, half] of [['Treasure pen', 1100], ['Small treasure pen', 750]]) {
      const spot = cand.find((p) => objs.every((e) => Math.abs(e.pos[0] - p[0]) > half + 200 || Math.abs(e.pos[1] - p[1]) > half + 200) && flatSq(p[0], p[1], half));
      if (spot && await C.pastePieceAt(piece, spot[0], spot[1], Math.round(Math.atan2(s0[1] - spot[1], s0[0] - spot[0]) * 180 / Math.PI) + 90)) { steps++; pen = spot; penHalf = half; break; }
    }
    if (!pen) log('no flat room for a treasure pen here - Your level > Obstacles > Treasure pen puts one where you click', 'info');
  }
  const outPen = (p) => !pen || Math.abs(p[0] - pen[0]) > penHalf + 300 || Math.abs(p[1] - pen[1]) > penHalf + 300;
  const far = spots(null, 800, 60).filter((p) => Math.hypot(p[0] - s0[0], p[1] - s0[1]) > 1200 && reachable(p) && outPen(p));
  const inLevel = new Set(P.entities.map((e) => e.cls));
  const pickT = LIB.items.filter((it) => it.group === 'Treasures' && !it.noPlace && !it.onlyDropped && it.count > 0 && !inLevel.has(it.cls)).sort((a, b) => b.count - a.count).slice(0, 40);
  const ENEMIES = ['GKochappy', 'GKochappy', 'GFrog', 'GChappy'].map((sh) => LIB.items.find((it) => it.short === sh && !it.noPlace)).filter(Boolean);
  const nT = opt.treasures ?? 5, nE = opt.enemies ?? 4;
  for (let k = 0; k < nT && far.length && pickT.length; k++) { const [x, y] = far.shift(), it = pickT.splice(Math.floor(Math.random() * pickT.length), 1)[0], en = makeEntity(it, x, y); en.yaw = Math.round(Math.random() * 360); out.push(en); }
  for (let k = 0; k < nE && far.length && ENEMIES.length; k++) { const [x, y] = far.shift(), it = ENEMIES[k % ENEMIES.length], en = makeEntity(it, x, y); en.yaw = Math.round(Math.atan2(s0[1] - y, s0[0] - x) * 180 / Math.PI); out.push(en); }   // they look towards the start
  if (!out.length && !steps) { log('no room found for a starter level (no dry, flat ground the Pikmin can reach?)', 'warn'); return 0; }
  if (out.length) { C.ents.addEntities(out, 'starter level: ' + out.length + ' objects'); steps++; }
  if (steps > 1) mergeUndo(steps, 'starter level');
  const nT2 = out.filter((e) => e.category === 'Treasure').length, nE2 = out.filter((e) => e.category === 'Enemy').length;
  const newMarks = [!has0.start && has('player_start') && 'Captain start', !has0.ship && realWayOut(P.entities) && 'a base (the ship)'].filter(Boolean);
  log('starter level: ' + newMarks.concat([nT2 + ' treasures', nE2 + ' enemies'], pen ? ['a treasure pen (break its dirt-wall door)'] : []).join(', ') + (reach ? ' (all where the Pikmin can walk from the start)' : '') + ' - move them where you like, then ▶ Test', 'ok');
  if (nT2) setTimeout(() => checkCarry(), 0);      // S163 the Your level rows 'can carry every treasure home' / 'walk everywhere' answer at once
  return out.length + newMarks.length;
}
// S168 Help > Make your first level: the steps in order, each ticked when done, each with a button that does it (user 2026-10-18: "a 12 year old
// can use this tool to make his own custom level with enemies, obstacles, treasures, terrain with pikmin waypoints")
export function firstLevelGuide() {
  const P = S.project, own = !!(P && S.terrain && !isEditMap()), E = (P && P.entities) || [];
  const grp = (g) => E.filter((e) => e.cls && (findItem(e.cls) || {}).group === g).length;
  const obs = E.filter((e) => e.cls && ['Walls & gates', 'Hazards', 'Bridges & climbing'].includes((findItem(e.cls) || {}).group)).length;
  const go = (fn) => () => { document.querySelectorAll('#dialogs .dialog-back').forEach((d) => d.remove()); fn(); };
  const steps = [
    [own, 'Make a level of your own', 'Start > New mod (or the map button at the top > Add a map) > A new level of your own.', 'Do it', () => (S.hack ? HK.addMapDialog() : HK.newHack())],
    [own && !flatGround(), 'Shape the ground', 'Pick a ready landscape (valley, arena, hills, island) or build hills, ponds and ramps with Quick shapes.', 'Landscapes', openQuickShapes],
    [own && E.some((e) => e.marker === 'player_start') && realWayOut(E), 'The start and the ship', 'A Captain start and a Base (the ship). Add a level to play puts them, 5 treasures, 4 enemies and a treasure pen on good spots.', 'Add a level to play', () => C.starterLevel && C.starterLevel()],
    [grp('Treasures') > 0 && grp('Enemies') > 0, 'Treasures and enemies', 'Drag pictures from the Objects tab onto the map; move them with the arrows (1 / 2 / 3: move, turn, size).', 'Add a treasure', () => addOne('Treasures')],
    [obs > 0, 'Obstacles', 'Gates and walls the Pikmin break, fire or water, bridges they build - they make it a puzzle. Easiest: a Treasure pen (a walled yard with a dirt-wall door and a treasure inside).', 'Add a treasure pen', () => (C.treasurePen ? C.treasurePen() : addOne('Walls & gates'))],      // S176
    [!!(P && (P.navlinks.length || (lastCarry && lastCarry.project === S.name && lastCarry.results.length && lastCarry.results.every((x) => x.reachable)))), 'Pikmin paths (only where needed)', 'Pikmin walk on your ground by themselves. Add a path only where they must jump down a ledge, fly or climb.', 'Pikmin paths', () => C.setTool('waypoint')],      // S187 nothing needed when every treasure can get home (as the checklist)
    [!!(P && P.testedAt), 'Check and play it', 'Your level (Inspector, nothing selected) shows what is missing; then Test this level builds it and puts it where you play.', 'Test this level', testInRyujinx],
  ];
  dialog('Make your first level', h('div', { class: 'guide', style: { minWidth: '520px' } }, steps.map(([ok, title, text, label, fn], k) => h('div', { class: 'lc-row' + (ok ? ' ok' : ''), title: text },
    h('span', { class: 'lc-ic' }, ok ? '✓' : String(k + 1)), h('div', { class: 'lc-t' }, h('b', {}, title), h('div', { class: 'muted small' }, text)), button(label, go(fn), 'mini' + (!ok && steps.slice(0, k).every((x) => x[0]) ? ' primary' : ''))))));
}
on('favs-changed', (id) => { if (id == null && libGroup === 'Favourites' && C.showLeft && document.querySelector('.objects')) C.showLeft('Objects'); });     // the file arrived after the list was drawn
export function setLibGroup(g) { libGroup = g; libQ = ''; if (C.showLeft) C.showLeft('Objects'); }
const CHECK_RE = { exit: /GDungeonExit|GDownPortal|GExtraCavePortal|GMadoriRuins/, onion: /GOnyon|GOnyonCamp|GPodCamp/, base: /\/G(Pod|PodCamp\w*|OnyonCamp\w*)\./ };
// S160 a way out the game knows: a pod / landing spot / cave exit object (a Ship marker is only for the editor's checks and is never built)
const realWayOut = (E) => E.some((e) => CHECK_RE.exit.test(e.cls || '') || CHECK_RE.base.test(e.cls || ''));
export function addBase() { const it = BASE_ITEMS.find((b) => b.kit === ((S.project.slot || {}).kind === 'area' ? 'area' : 'cave')); S.placeClass = it.cls; emit('place-class', it); setLibGroup('Bases, exits & caves'); C.setTool('place'); S.placeOnce = true; if (C.toolHint) C.toolHint(); log('click on the ground to place the ' + it.name + ' (the ship, its landing spot' + (it.kit === 'cave' ? ' and the cave exit' : '') + '; Esc = stop)', 'ok'); }
let lastCarry = null;
// the carry check runs big treasures on the game's big-treasure floor (70 cm around them, backend analysis.CARRY_RADIUS): say so when one is stuck
const bigNote = (b) => (b && b.size === 'big' ? ' (a big treasure: its way must be about 1.4 m wide)' : '');
async function checkCarry() {
  await C.saveProject();
  try {
    const r = await api.carry({ project: S.name, agent: S.project.settings && S.project.settings.agent, params: S.project.settings && S.project.settings.agentParams });
    lastCarry = Object.assign({ project: S.name }, r);
    S.carry = r; C.ents.buildRoutes();
    const bad = r.results.filter((x) => !x.reachable).length;
    const blocked = r.results.filter((x) => !x.reachable && x.blockedBy).length;
    log(bad ? bad + ' treasure(s) cannot get home' + (blocked ? ' (' + blocked + ' behind solid models: see the checklist)' : ' - use "Add waypoint" in the checklist') : 'every treasure can be carried home', bad ? 'warn' : 'ok');
  } catch (e) { log('carry check failed: ' + e.message, 'error'); }
  refillChecklists();
}
function addSuggestedLink(sg) {
  const l = { id: Math.random().toString(36).slice(2, 10), type: 'walk', a: sg.a, b: sg.b, bidir: true };
  const P = S.project; P.navlinks.push(l);
  pushUndo({ label: 'suggested waypoint', undo: () => { P.navlinks = P.navlinks.filter((x) => x !== l); C.ents.buildRoutes(); markDirty('json'); emit('entities-changed'); }, redo: () => { P.navlinks.push(l); C.ents.buildRoutes(); markDirty('json'); emit('entities-changed'); } });
  C.ents.buildRoutes(); markDirty('json'); emit('entities-changed');
  log('waypoint added: the Pikmin can now jump / walk across there. Press "Check again" to see the result.', 'ok');
  checkCarry();
}
// S131: is the own ground still flat (a new map)? / open Terrain > Quick shapes (a flat map shows the landscapes at the top)
function flatGround() { const T = S.terrain; if (!T) return false; let lo = Infinity, hi = -Infinity; for (let k = 0; k < T.h.length; k++) { const v = T.h[k]; if (v < lo) lo = v; if (v > hi) hi = v; } return hi - lo < 1; }
export function openQuickShapes() { C.setTool('terrain'); if (S.terra) S.terra.mode = 'quick'; if (window.P4 && window.P4.showRight) window.P4.showRight('Terrain'); }
export function levelChecklist() {
  const root = h('div', { class: 'lvlcheck' });
  const fill = async () => {
    const P = S.project; if (!P) { root.replaceChildren(); return; }
    const ed = isEditMap(), cave = !!(P.baseMap && P.baseMap.includes('Madori/Cave')), E = P.entities;
    const n = (f) => E.filter(f).length;
    const tre = n((e) => e.category === 'Treasure'), ene = n((e) => e.category === 'Enemy');
    const obs = n((e) => e.cls && ['Walls & gates', 'Hazards', 'Bridges & climbing'].includes((findItem(e.cls) || {}).group));      // S164 the user's 'obstacles'
    let warns = 0, skip = [];
    try { const { connectionsData, pathsSkippingBlockers } = await import('./connections.js'); const cd = connectionsData(); warns = Object.values(cd.needs || {}).flat().filter((x) => !x.ok && !x.game).length; skip = pathsSkippingBlockers(); } catch (e) { /* none */ }
    const add = (g, label) => button(label || 'Add one', () => addOne(g), 'mini');
    const items = [
      [ed || E.some((e) => e.marker === 'player_start'), 'Where the Captain starts', ed ? 'the game\'s own start' : E.some((e) => e.marker === 'player_start') ? 'Captain start placed' : 'drag "Captain start" onto the map (Objects ▸ Bases, exits & caves)', !ed && !E.some((e) => e.marker === 'player_start') ? button('Place it', () => addMarker('player_start'), 'mini') : null],      // S159
      [ed ? (!cave || E.some((e) => CHECK_RE.exit.test(e.cls || '') || ['cave_exit', 'ship'].includes(e.marker))) : realWayOut(E), 'A way out', cave ? 'a cave exit or a hole to the next floor' : 'the ship / landing site', ed ? add('Bases, exits & caves') : !realWayOut(E) ? button('Place a base', () => addBase(), 'mini') : null],      // S159 / S160 own level: a real Base (a Ship marker is never built)
      [tre > 0, 'Treasures to collect', tre + ' treasure' + (tre === 1 ? '' : 's'), add('Treasures')],
      [ene > 0, 'Enemies', ene + ' enem' + (ene === 1 ? 'y' : 'ies') + ' (optional, but fun)', add('Enemies')],
      [ed || P.navlinks.length > 0 || !!(lastCarry && lastCarry.project === S.name && lastCarry.results.every((x) => x.reachable)), 'Pikmin can walk everywhere',
        ed ? 'the game\'s own paths (add jumps / flights with Waypoints)' : 'they walk on your ground by themselves; waypoints only where they must jump, climb or fly (' + P.navlinks.length + ' so far)', button('Pikmin paths', () => C.setTool('waypoint'), 'mini')],
      [warns === 0, 'Everything has its partner', warns ? warns + ' thing' + (warns === 1 ? '' : 's') + ' still need' + (warns === 1 ? 's' : '') + ' a partner' : 'tunnels, buttons, gates, path openers and cave doors are complete', warns ? button('Show', () => window.P4.showRight('Check'), 'mini') : null],
      [!!P.testedAt, 'Try it in the game', P.testedAt ? 'built and put in the emulator at ' + new Date(P.testedAt).toTimeString().slice(0, 5) + ' - play it, ▶ Test again after changes' : 'build it and play it in the emulator', button('▶ Test', testInRyujinx, 'mini primary')],      // S171
    ];
    // a Pikmin path that jumps across a gate / bag / rock lets the Pikmin skip it (user 2026-10-19: "how would it work with blocking walls like bags?")
    items.splice(items.length - 1, 0, [!skip.length, 'Paths do not skip gates', skip.length ? skip.length + ' path' + (skip.length === 1 ? '' : 's') + ' jump' + (skip.length === 1 ? 's' : '') + ' across ' + [...new Set(skip.map((x) => x.blocker.name))].slice(0, 2).join(', ') + ': Pikmin could go round it before it is open'
      : 'paths that start or end inside a gate / bag area stay closed until it is open',
      skip.length ? button('Show', () => { const x = skip[0]; C.setTool('waypoint'); if (x.mine) wpSelect(x.l.a); C.vp.focusOn(new THREE.Box3().setFromPoints([U2V(...x.a), U2V(...x.b)]).expandByScalar(400)); }, 'mini') : null]);
    // v4 (Potting Shed Rise): a gate's point is at one END of the gate (apex_ow gate(): centre - half its length along it), against the passage
    // wall - its ground is measured under the middle of its model
    const standsAt = (e) => { if (!/\/G(VarGate|GateRock)/.test(e.cls || '')) return e.pos; const g = C.ents.proxies.get(e.id); if (!g) return e.pos;
      let real = false; g.traverse((o) => { if (o.isMesh && o.userData.model) real = true; }); if (!real) return e.pos;
      const b = new THREE.Box3(); g.traverse((o) => { if (o.isMesh && o.userData.model) b.expandByObject(o); }); if (b.isEmpty()) return e.pos;
      const c = b.getCenter(new THREE.Vector3()); return [c.x, -c.y]; };
    // new or moved objects that float in the air or stick in the ground (the game's own objects are left alone). Not clay bridges (they span a gap,
    // user 2026-10-22: 'don't have the set all to ground mode the bridge element') and not paper bags (their own ledge check; a taller bag stands higher)
    const off = E.filter((e) => (e.kind === 'game' || e.kind === 'marker') && !(e.props && (e.props._buried || e.props.hung)) && !/Sound|NavMeshTrigger|QuestArea|AirWall|WaterBox|Spline|Perch|Point|BridgeFlexible|WallFlexible|GYBox|\/GString\./.test(e.cls || '')      // S190 climbing ropes hang from above; water boxes are volumes
      && (!(e.props && e.props._source) || (e.props._orig && Math.hypot(e.pos[0] - e.props._orig.pos[0], e.pos[1] - e.props._orig.pos[1], e.pos[2] - e.props._orig.pos[2]) > 1)))
      .filter((e) => { const [gx, gy] = standsAt(e), g = (e.props && e.props.buried && C.ents.isBuryable(e)) ? C.ents.buriedFloorZ(e.pos[0], e.pos[1], e.pos[2]) : C.ents.groundZ(gx, gy, e.pos[2]); const lf = (e.props && e.props.buried) ? 0 : (C.ents._lift.get(e.cls) || 0); return g != null && isFinite(g) && (e.pos[2] - g - lf > 60 || e.pos[2] - g - lf < -40); });   // a buried treasure's point is its dig spot: on the ground
    items.splice(5, 0, [!off.length, 'Everything stands on the ground', off.length ? off.length + ' thing' + (off.length === 1 ? '' : 's') + ' float' + (off.length === 1 ? 's' : '') + ' or stick' + (off.length === 1 ? 's' : '') + ' in the ground: ' + off.slice(0, 3).map((e) => niceName(e)).join(', ') + (off.length > 3 ? ' …' : '') : 'nothing floats or is buried by mistake',
      off.length ? button('Put them on the ground', () => { C.ents._transformCommand(off, (e) => { const g = (e.props && e.props.buried && C.ents.isBuryable(e)) ? C.ents.buriedFloorZ(e.pos[0], e.pos[1], e.pos[2]) : C.ents.groundZ(e.pos[0], e.pos[1], e.pos[2]); if (g != null && isFinite(g)) e.pos[2] = g + ((e.props && e.props.buried) ? 0 : (C.ents._lift.get(e.cls) || 0)); }, 'put on the ground'); refillChecklists(); }, 'mini primary') : null]);
    // which Pikmin the level needs (from its hazards and obstacles), so the player brings the right ones
    const NEED = [[/Hiba|FireFloor|Burning|Tanebi|Charcoal|Fire/, 'Red (fire)'], [/WaterBox|Swamp|Mizu/, 'Blue (water)'], [/Elec|Denki/, 'Yellow (electricity)'],
      [/Crystal|Iwakko|Glass|CrackPot|GateRock/, 'Rock (crystal, glass)'], [/Poison|Doku|Spicy/, 'White (poison)'], [/Cold|Icicle|Ice(?!Pikmin)|Frozen/, 'Ice (ice)']];
    const types = NEED.filter(([re]) => E.some((e) => re.test(e.cls || ''))).map(([, t]) => t);
    const groundWaterOnly = !types.includes('Blue (water)');
    if (!ed && S.terrain && S.terrain.water && groundWaterOnly && S.terrain.water.some((v) => v)) types.splice(Math.min(1, types.length), 0, 'Blue (water)');      // S177 water made with the ground (ponds, rivers, a moat)
    // S183 an own level in the first cave (Burrow of Beginnings): the player only has Red Pikmin (and Oatchi) there - other types cannot be used yet
    const early = !ed && P.slot && P.slot.map === 'Madori/Cave/Cave000/Cave000_F00' && types.some((t) => !/^Red/.test(t) && !(t === 'Blue (water)' && groundWaterOnly));      // ponds and rivers do not need Blue unless something is across them (the carry check tells)
    if (types.length) items.splice(6, 0, [!early, 'Pikmin you need', types.join(', ') + (early ? ' - but Burrow of Beginnings (the first cave) is usually reached early, with only Red Pikmin: pick a later cave (map button at the top > Which game map) or keep to obstacles Red Pikmin can do' : ''),
      early ? button('Which game map', () => chooseMapDialog(), 'mini') : null]);
    if (!ed && tre) {                     // own terrain: can the Pikmin carry every treasure home? (route search over the ground + your waypoints)
      const c = lastCarry && lastCarry.project === S.name ? lastCarry : null;
      const bad = c ? c.results.filter((x) => !x.reachable) : [];
      items.splice(5, 0, [!!c && !bad.length, 'Pikmin can carry every treasure home', c ? (c.results.length - bad.length) + ' of ' + c.results.length + ' can get home' + (c.goals ? '' : ' (place the ship / an Onion first)') : 'not checked yet',
        button(c ? 'Check again' : 'Check', checkCarry, 'mini')]);
      for (const b of bad) {
        if (b.blockedBy && b.blockedBy.length) {             // S80: solid rocks / coral / your models block like in the game
          const k = b.blockedBy[0], nb = b.blockedBy.length;
          items.splice(6, 0, [false, '' + (b.name || 'treasure') + ' cannot get home' + bigNote(b), nb + ' solid model' + (nb === 1 ? ' is' : 's are') + ' in the way: ' + b.blockedBy.slice(0, 2).map((x) => x.name).join(', '),
            h('span', { class: 'blockrow' }, button('Show it', () => { setSelection([k.id]); import('./panels_left.js').then((m) => m.focusEntity(k.id)); }, 'mini'),
              button('Walk through it', () => { const es = b.blockedBy.map((x) => entityById(x.id)).filter(Boolean); C.ents._transformCommand(es, (e) => { e.props = Object.assign({}, e.props, { collision: 'none' }); }, 'walk through'); checkCarry(); }, 'mini'))]);
          continue;
        }
        if (!b.suggest) continue;
        items.splice(6, 0, [false, '' + (b.name || 'treasure') + ' cannot get home' + bigNote(b), 'a ' + (b.suggest.drop_cm > 30 ? 'drop of ' + (b.suggest.drop_cm / 100).toFixed(1) + ' m' : b.suggest.drop_cm < -30 ? 'climb of ' + (-b.suggest.drop_cm / 100).toFixed(1) + ' m' : 'gap') + ' is in the way',
          button('Add waypoint', () => addSuggestedLink(b.suggest), 'mini primary')]);
      }
    }
    // S158 own ground ends at the map's border: can the Captain walk off it? (a flood from the start over walkable steps; water / invisible walls stop it)
    const eo = !ed && S.terrain && C.edgeOpen ? C.edgeOpen() : null;
    if (eo) items.splice(items.length - 1, 0, [!eo.open, 'The edge is closed', eo.open ? 'about ' + eo.metres + ' m of the map\'s edge can be walked off' : 'walls, cliffs or water all around',
      eo.open ? h('span', { class: 'blockrow' }, button('Show where', () => { const [x, y, z] = eo.at; C.vp.focusOn(new THREE.Box3().setFromCenterAndSize(U2V(x, y, z), new THREE.Vector3(2000, 2000, 1000))); }, 'mini'), button('Put a wall around', () => C.wallAroundMap(), 'mini')) : null]);      // S169 Show where
    // L2 (user 2026-10-26): a giant focal structure, and no big empty ground (before the last row 'Try it in the game')
    const fo = !ed && S.terrain && C.focalStructure ? C.focalStructure() : null;
    if (fo) items.splice(items.length - 1, 0, [fo.ok, 'A giant focal point', fo.ok ? fo.name + ', ' + (fo.height / 100).toFixed(1) + ' m high' : fo.name ? 'the tallest is ' + fo.name + ', ' + (fo.height / 100).toFixed(1) + ' m high' + (fo.next && fo.height < fo.next * 1.2 ? ' (not 1.2x taller than ' + (fo.nextName || 'the next') + ', ' + (fo.next / 100).toFixed(1) + ' m)' : '') + ': place a landmark or build something giant (4 m+)' : 'nothing yet: place a landmark (Terrain > Props > Set pieces) or build something giant',
      fo.ok ? null : button('Landmarks', () => { S.terra = Object.assign(S.terra || {}, { mode: 'props' }); C.setTool('terrain'); }, 'mini')]);
    const em = !ed && S.terrain && C.emptySpots ? C.emptySpots() : null;
    // L2 interactive objects (measured 2026-10-26 in Nintendo's maps: areas 100 - 220, median 126; cave floors median 12; both about 2 - 3 per 100 m2):
    // at least 2 per 100 m2 of reachable ground, no upper limit (user: "remove the maximum")
    if (em && em.total > 0) {
      const gim = (S.project.entities || []).filter((e) => (e.category === 'Gimmick' || e.category === 'Obstacle') && !/Sound|AirWall|Invisible|Volume|Camera|NavLink|Quest|Warp|Trigger|Spawner|Lock|Deco/i.test((e.cls || '') + ' ' + (e.name || ''))).length;
      const want = Math.ceil(em.total * 2 / 100);
      items.splice(items.length - 1, 0, [gim >= want, 'Things to interact with', gim + ' gates, bridges, pots, geysers, hazards ... - ' + (gim >= want ? 'at least ' : 'want ') + want + ' for ' + em.total + ' m2 (Nintendo: 2 - 3 per 100 m2, more is fine)', null]);
    }
    // L3 (user 2026-10-26, the AI overworlds "empty"), measured on the walkable navmesh floor of Nintendo's Area001/002/003/004/006/010: 0.7 - 2.7 pieces
    // 3 m+ tall (at most 15 m across) per 100 m2, and 27 - 38 % of the floor flatter than 3 deg (the house 55 %); the AI maps that looked empty: 0.2 - 1.9 and 66 - 74 %
    if (em && em.total > 0) { const want = Math.ceil(em.total * 0.7 / 100);
      items.splice(items.length - 1, 0, [em.big >= want, 'Big features', em.big + ' pieces 3 m or taller (rocks, logs, tall grass, roots, junk) - ' + (em.big >= want ? 'at least ' : 'want ') + want + ' for ' + em.total + ' m2 (Nintendo: 0.7 - 1.2 per 100 m2 outdoors)', null]);
      items.splice(items.length - 1, 0, [em.flat <= 55, 'Rolling ground', em.flat + ' % of the reachable ground is flat (under 3 deg)' + (em.flat <= 55 ? '' : ' - want 55 % or less: add Small hill pieces, mounds, dips and slopes') + ' (Nintendo: 27 - 38 % outdoors, 55 % in the house)', null]); }
    if (em) items.splice(items.length - 1, 0, [!em.patches, 'Something to do everywhere', em.patches ? em.patches + ' empty area' + (em.patches === 1 ? '' : 's') + ' (' + em.area + ' m2) more than 7 m from any game object or piece 1 m or taller' : 'every reachable spot is within 7 m of a game object or a piece 1 m or taller',
      em.patches && em.at ? button('Show where', () => { const [x, y, z] = em.at; C.vp.focusOn(new THREE.Box3().setFromCenterAndSize(U2V(x, y, z), new THREE.Vector3(2000, 2000, 1000))); }, 'mini') : null]);
    // S131: the new terrain tools, from the checklist (added last so the fixed positions above stay as they were)
    if (!ed && S.terrain) items.splice(2, 0, [!flatGround(), 'Shape the ground', flatGround() ? 'your map is still flat: start from a ready landscape, or add hills, paths and water' : 'hills, paths, water ... (Terrain > Quick shapes)',
      button(flatGround() ? 'Landscapes' : 'Quick shapes', () => openQuickShapes(), 'mini')]);
    // S164 the user's 'obstacles' (optional), right after Enemies - put in last so the rows placed by position above stay where they were
    // S173 own levels: gates the Pikmin can simply walk around block nothing (put them in a narrow passage)
    const around = [];                                                 // walk-around gate check removed 2026-12-05 (user: "remove the gates and walls check everywhere")
    items.splice(items.findIndex((x) => x[1] === 'Enemies') + 1, 0, [obs > 0 && !around.length, 'Obstacles', obs + ' obstacle' + (obs === 1 ? '' : 's') + (around.length ? ' - ' + around.length + ' the Pikmin can just walk around (put ' + (around.length === 1 ? 'it' : 'them') + ' across a narrow passage): ' + around.map((x) => x.name).slice(0, 3).join(', ') : ': gates, hazards, bridges to build (optional, they make it a puzzle)'),
      around.length ? button('Show', () => { setSelection([around[0].id]); import('./panels_left.js').then((m) => m.focusEntity(around[0].id)); }, 'mini') : !ed && S.terrain && C.treasurePen ? h('span', { class: 'blockrow' }, add('Walls & gates'), Object.assign(button('Treasure pen', () => C.treasurePen(), 'mini'), { title: 'A walled yard with a dirt-wall door and a treasure inside (a ready-made piece): click where to put it.' })) : add('Walls & gates')]);      // S176
    root.replaceChildren(section('Your level'), ...items.map(([ok, title, sub, act]) => h('div', { class: 'lc-row' + (ok ? ' ok' : ''), title: sub ? title + ': ' + sub : title },      // S166 the whole explanation on hover (only numbers are shown)
      h('span', { class: 'lc-ic' }, ok ? '✓' : '○'), h('div', { class: 'lc-t' }, h('b', {}, title), /\d/.test(String(sub || '')) ? h('span', { class: 'muted' }, ' - ' + sub) : null), act || h('span', {}))));      // only the numbers (user 2026-10-22: less text)
  };
  root._fill = fill; fill();
  return root;
}
const refillChecklists = () => document.querySelectorAll('.lvlcheck').forEach((el) => el._fill && el._fill());
on('entities-changed', refillChecklists); on('connections-updated', refillChecklists);
let refillT = 0; on('terrain-changed', () => { clearTimeout(refillT); refillT = setTimeout(refillChecklists, 600); });      // S158 the edge row follows the ground
// the start screen chooses a hack (one mod of many maps): see hack.js
export async function startScreen() { return HK.startScreen(); }
const editName = (id) => ((S.hack ? S.hack.name + '-' : '') + mapName(id) + (S.hack ? '' : '-edit')).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 56);
// the game's challenge / Sage Leaf Trial slots, asked once (3-4 s the first time) and started a few seconds after the editor opens
const SLOTS = {};
const slotsOf = (k) => (SLOTS[k] ||= fetch('/api/levelrules/slots?kind=' + k).then((r) => r.json()).then((x) => { if (!Array.isArray(x) || !x.length) delete SLOTS[k]; return Array.isArray(x) ? x : []; }).catch(() => { delete SLOTS[k]; return []; }));
setTimeout(() => { slotsOf('challenge').then(() => slotsOf('trial')); }, 4000);
export async function openGameMapDialog(pre, kindPre) {
  // 2026-12-02 map chooser: 'battle' / 'challenge' list only the game's Dandori Battle arenas / Dandori Challenges (levelrules.slots_of), no tabs
  // user 2026-12-06: a Dandori Challenges tab, with the Sage Leaf Trials (Cave035, rule 'trial') under it - both out of the Cave floors tab
  const slots = slotsOf;
  // (the first look-up takes 3-4 s: the chooser opens at once and sorts the challenges out when they arrive; only 'challenge' waits for them)
  const CHAL = new Set(), TRIAL = new Set();
  const got = Promise.all([slots('challenge'), slots('trial')]).then(([c, t]) => { for (const x of [...c, ...t]) CHAL.add(x); for (const x of t) TRIAL.add(x); });
  if (kindPre === 'challenge') await got;
  const only = kindPre === 'battle' ? new Set(S.maps.filter((m) => m.kind === 'ddb').map((m) => m.id))         // the six arenas (Madori/Ddb)
    : kindPre === 'challenge' ? CHAL : null;
  const kindOf = (m) => (CHAL.has(m.id) ? 'challenge' : m.kind);
  const maps = S.maps.filter((m) => (only ? only.has(m.id) : ['area', 'cave', 'ddb', 'special'].includes(m.kind)));
  let q = '', chosen = typeof pre === 'string' ? pre : null, kind = only ? 'only' : chosen ? kindOf(maps.find((m) => m.id === chosen) || { kind: 'area' }) : (kindPre || 'area');
  const list = h('div', { class: 'maplist' });
  const name = h('input', { type: 'text', placeholder: 'project name' });
  const row = (m) => h('div', { class: 'item' + (m.id === chosen ? ' sel' : ''), onclick: () => { chosen = m.id; name.value = editName(m.id); draw(); } }, mapThumb(m.id), h('b', {}, mapName(m.id)), h('span', { class: 'sub' }, m.id.split('/').pop()));
  const draw = () => {
    const L = maps.filter((m) => (only || kindOf(m) === kind) && (!q || (mapName(m.id) + m.id).toLowerCase().includes(q)));
    if (only !== CHAL && kind !== 'challenge') return list.replaceChildren(...L.map(row));
    const a = L.filter((m) => !TRIAL.has(m.id)), b = L.filter((m) => TRIAL.has(m.id));
    list.replaceChildren(...(a.length ? [h('div', { class: 'subsec' }, 'Dandori Challenges'), ...a.map(row)] : []), ...(b.length ? [h('div', { class: 'subsec' }, 'Sage Leaf Trials (Cave035)'), ...b.map(row)] : []));
  };
  if (chosen) name.value = editName(chosen);
  got.then(() => { if (!only && chosen && CHAL.has(chosen) && kind === 'cave') { kind = 'challenge'; tabs.querySelectorAll('.chip').forEach((c) => c.classList.toggle('active', c.dataset.k === kind)); } draw(); });
  const tabs = h('div', { class: 'chips' }, [['area', 'Overworld areas'], ['cave', 'Cave floors'], ['challenge', 'Dandori Challenges'], ['ddb', 'Dandori Battle arenas'], ['special', 'Special (ending, Piklopedia, character creator)']].map(([k, l]) => h('span', { class: 'chip' + (k === kind ? ' active' : ''), 'data-k': k, onclick: (e) => { kind = k; tabs.querySelectorAll('.chip').forEach((c) => c.classList.remove('active')); e.currentTarget.classList.add('active'); draw(); } }, l)));
  draw();
  // an overworld area holds three games: day, night and Olimar's Shipwreck Tale - each can be its own project
  let mode = 'day', modeFor;
  const MODE_LABEL = { day: 'Day', night: 'Night', main: 'Main game', hero: "Olimar's Shipwreck Tale", lvs: 'Second battle list (LVS)', demo: 'Cutscene objects', all: 'Everything at once' };
  const modeRow = h('div', { class: 'chips mode-chips' });
  const suffix = () => (mode === 'all' ? '' : '-' + mode);
  const baseName = () => editName(chosen);
  const drawModes = async () => {
    const ms = chosen ? await fetch('/api/map-modes?map=' + encodeURIComponent(chosen)).then((r) => r.json()).catch(() => []) : [];
    if (!Array.isArray(ms) || !ms.length) { mode = 'all'; modeFor = chosen; modeRow.replaceChildren(); return; }
    if (chosen !== modeFor || (mode !== 'all' && !ms.includes(mode))) { modeFor = chosen; mode = ms[0]; }   // a newly picked map starts on its first game (Day / Main game), never on 'Everything at once' (user 2026-12-05)
    modeRow.replaceChildren(h('span', { class: 'muted' }, 'Which game: '), ...[...ms, 'all'].map((k) => h('span', { class: 'chip' + (k === mode ? ' active' : ''), 'data-mode': k, onclick: () => { mode = k; name.value = baseName() + suffix(); drawModes(); } }, MODE_LABEL[k])));
    name.value = baseName() + suffix();
  };
  list.addEventListener('click', () => setTimeout(drawModes, 0));
  drawModes();
  const body = h('div', {}, only ? null : tabs, h('input', { type: 'search', placeholder: 'search…', oninput: (e) => { q = e.target.value.toLowerCase(); draw(); } }), list, modeRow, h('div', { class: 'row' }, h('label', {}, 'Project name'), name),
    only || kindPre === 'cave' ? null : h('div', { class: 'hint' }, 'Day, Night and Olimar\'s Shipwreck Tale are separate projects of the same area: each shows and changes only its own objects (objects that are there day and night belong to both Day and Night).'),
    h('div', { class: 'hint' }, 'Every object of the map becomes editable. Objects you do not touch are written back exactly as in the game.'));
  if ((await dialog({ battle: 'Change a Dandori Battle arena', challenge: 'Change a Dandori Challenge', area: 'Change an overworld level', cave: 'Change a cave floor' }[kindPre] || 'Edit a game map', body, [{ label: 'Cancel', value: null }, { label: 'Open', primary: true, value: 'ok' }])) !== 'ok' || !chosen) return;
  let nm = (name.value || 'map-edit').trim().replace(/[^A-Za-z0-9_-]+/g, '-');
  // a project with that name already exists: the same map (and day / night …) -> just open it; something else -> a free name
  const wantMode = mode === 'all' ? null : mode;
  // user 2026-12-05: "a warning if two maps try to replace the same map" + "a warning ... if you want to add a map that has the same name as a map
  // in the project. So they dont overwrite eachother" (before: the same map was opened silently, a taken name got -2 silently)
  if (S.hack) {
    await HK.refreshHack(S.hack.name);
    const other = HK.slotClashWith(chosen, wantMode);
    if (other) { const a = await HK.slotClashDialog(other, chosen); if (a === 'open') return other.name; if (a && a.dup) return a.dup; if (!a) return; }
  }
  nm = await HK.freeMapName(nm); if (!nm) return;
  if (S.name && S.dirty.size) await C.saveProject();
  log('opening ' + mapName(chosen) + ' …');
  const r = await fetch('/api/open-game-map', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name: nm, map: chosen, mode: mode === 'all' ? null : mode }) }).then((x) => x.json());
  if (r.error) { log(r.error, 'error'); await dialog('Could not open the map', h('div', {}, r.error)); return; }
  (r.log || []).forEach((l) => log(l));
  await C.openProject(nm);
  return nm;
}
export async function importModDialog() {
  const mods = await fetch('/api/mods/installed').then((r) => r.json()).catch(() => []);
  let path = '';
  const pathIn = h('input', { type: 'text', placeholder: '/path/to/mod folder, .zip or .pak', style: { width: '100%' }, oninput: (e) => (path = e.target.value) });
  const body = h('div', {}, section('Installed in the emulator'), h('div', { class: 'maplist', style: { maxHeight: '180px' } }, (Array.isArray(mods) ? mods : []).map((m) => h('div', { class: 'item', onclick: (e) => { path = m.path; pathIn.value = m.path; e.currentTarget.parentNode.querySelectorAll('.sel').forEach((x) => x.classList.remove('sel')); e.currentTarget.classList.add('sel'); } }, m.name))),
    section('Or a file / folder'), Object.assign(pathIn, { title: 'Its maps become maps you can edit; other changes (data tables, models) are listed, not imported' }));
  if ((await dialog('Import a mod', body, [{ label: 'Cancel', value: null }, { label: 'Scan', primary: true, value: 'ok' }])) !== 'ok' || !path) return;
  log('scanning ' + path + ' …');
  const scan = await fetch('/api/mod/scan', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ path }) }).then((x) => x.json());
  if (scan.error) { log(scan.error, 'error'); await dialog('Could not read the mod', h('div', {}, scan.error)); return; }
  (scan.log || []).forEach((l) => log(l));
  if (!scan.maps.length) { await dialog('Import a mod', h('div', {}, 'This mod does not change any map placements.' + (scan.otherAssets ? ' (It changes ' + scan.otherAssets + ' other game files.)' : ''))); return; }
  let chosen = scan.maps[0].id;
  const nm = h('input', { type: 'text', value: (path.split(/[\\/]/).pop().replace(/\.(zip|pak|utoc)$/i, '') + '-import').replace(/[^A-Za-z0-9_-]+/g, '-') });
  const body2 = h('div', {}, h('div', { class: 'maplist' }, scan.maps.map((m) => h('div', { class: 'item' + (m.id === chosen ? ' sel' : ''), onclick: (e) => { chosen = m.id; e.currentTarget.parentNode.querySelectorAll('.sel').forEach((x) => x.classList.remove('sel')); e.currentTarget.classList.add('sel'); } }, mapThumb(m.id), h('b', {}, mapName(m.id)), h('span', { class: 'sub' }, m.ap.length + ' placement files' + (m.level ? ' + level (waypoints)' : ''))))),
    h('div', { class: 'row' }, h('label', {}, 'Project name'), nm), scan.otherAssets ? h('div', { class: 'hint' }, 'Note: the mod also changes ' + scan.otherAssets + ' other game files; keep that mod enabled next to yours if you need them.') : null);
  if ((await dialog('Import which map?', body2, [{ label: 'Cancel', value: null }, { label: 'Import', primary: true, value: 'ok' }])) !== 'ok') return;
  // a name that is taken (user 2026-11-10): import under a new name, or replace the old map (it goes to the bin)
  let name = nm.value.trim().replace(/[^A-Za-z0-9_-]+/g, '-'), overwrite = false;
  const taken = new Set(((await fetch('/api/projects').then((x) => x.json()).catch(() => [])) || []).map((p) => p.name));
  const freeName = (b) => { let n = b, i = 2; while (taken.has(n)) n = b.replace(/-\d+$/, '') + '-' + i++; return n; };
  while (name && taken.has(name) && !overwrite) {
    const inp = h('input', { type: 'text', value: freeName(name), style: { width: '100%' } });
    const a = await dialog('"' + name + '" already exists', h('div', {},
      h('p', {}, 'There is already a map called "' + name + '". Import this one under a new name, or replace the old one (the old map goes to the bin, map-editor/trash).'),
      h('div', { class: 'row' }, h('label', {}, 'New name'), inp)),
    [{ label: 'Cancel', value: null }, { label: 'Replace the old one', danger: true, value: 'overwrite' }, { label: 'Import with the new name', primary: true, value: 'rename' }]);
    if (!a) return;
    if (a === 'overwrite') overwrite = true;
    else name = inp.value.trim().replace(/[^A-Za-z0-9_-]+/g, '-');
  }
  if (!name) return;
  if (overwrite && S.name === name) { S.name = null; S.project = null; }          // the open map is the one being replaced: nothing saves over it
  // a wait window until the project is open (2026-11-10: a tsuchi map takes about a minute to convert and nothing showed that it was working)
  log('importing ' + path.split(/[\\/]/).pop() + ' … (converting its files, about a minute)');
  // the import runs as a job: a real bar (user 2026-11-10: "give this a loading bar") - converting the mod's files is most of it
  const bar = h('div', { style: { width: '0%' } }), what = h('div', { class: 'su-what' }, 'starting …');
  dialog('Importing the mod', h('div', {}, h('p', {}, 'Converting the mod\'s files and building the project …'), what, h('div', { class: 'progress su-bar' }, bar),
    h('div', { class: 'hint' }, 'This takes about a minute. The map opens by itself when it is ready.')), [], { locked: true });
  const busy = document.querySelector('#dialogs .dialog-back:last-child');
  const done = () => { if (busy) busy.remove(); };
  let r;
  try {
    const st = await fetch('/api/mod/import-job', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name, path, map: chosen, overwrite }) }).then((x) => x.json());
    if (st.error) throw new Error(st.error);
    let since = 0; const lines = [];
    for (;;) {
      const j = await fetch('/api/job/' + st.job + '?since=' + since).then((x) => x.json());
      (j.log || []).forEach((l) => { lines.push(l); log(l.replace(/^\d\d:\d\d:\d\d {2}/, '')); });
      since = j.next;
      if (j.progress) { bar.style.width = Math.max(2, Math.min(100, j.progress.pct)) + '%'; what.textContent = j.progress.step + ' (' + Math.round(j.progress.pct) + ' %)'; }
      if (j.done) { r = j.ok ? (j.result || {}) : { error: (lines.find((l) => l.includes('FAILED')) || 'the import failed: see the log').replace(/^.*FAILED: /, '') }; break; }
      await new Promise((ok) => setTimeout(ok, 600));
    }
  } catch (e) { r = { error: e.message }; }
  if (r.error) { done(); log(r.error, 'error'); await dialog('Import failed', h('div', {}, r.error)); return; }
  what.textContent = 'opening the map …'; bar.style.width = '100%';
  try { await C.openProject(name); } finally { done(); }
}

// ---------------------------------------------------------------- inspector extras
let OBJLINKS = null;
fetch('/api/objlinks/classes').then((r) => r.json()).then((x) => { OBJLINKS = x; }).catch(() => {});
export async function placeFavDecoration(d) {
  if (S.tool === 'pieces') C.setTool('select');
  const T = await import('./terrain_ui.js'), pick = { pkg: d.pkg, name: d.name, pose: null, off: null, wm: 0 };
  const arm = () => { S.pickMove = null; S.pickPoint = (p) => { T.placeProp(pick, p[0], p[1]); arm(); }; S.pickEnter = null; };
  arm(); const el = document.getElementById('toolhint'); if (el) el.textContent = 'Click to place ' + d.name + ' · Esc = stop';
  log('click the ground to place ' + d.name + ' (as often as you like, Esc stops)');
}
// the star in the Inspector: the four lists take creatures, treasures, hazards and models (decorations); anything else already starred can be taken out
function headerStar(e, it) {
  if (e.kind === 'prop' && e.meshPkg) return FAV.starButton(h, e.meshPkg, e.name || FAV.favName(e.meshPkg));
  if (it && (FAV.listOfItem(it) || FAV.isFav(it.cls))) return FAV.starButton(h, it.cls, it.name);
  return null;
}
export function inspectorHeader(e) {
  const it = e.cls ? findItem(e.cls) : null;
  const ownPath = OBJLINKS && e.cls && OBJLINKS[e.cls];
  return h('div', { class: 'inshead' }, it ? picture(it, 64) : null, h('div', {}, h('div', { class: 'insname' }, niceName(e)), h('div', { class: 'muted' }, it ? it.group : (e.category || '')),
    e.props && e.props._source ? h('div', { class: 'tag', title: e.props._apFile || '' }, 'from ' + (e.props._source.path ? 'the imported mod' : 'the game')) : null,
    it && it.requires ? h('div', { class: 'tag warn' }, 'needs mod "' + it.requires + '" enabled') : null,
    ownPath ? h('div', { class: 'tag', title: 'The game bakes this object\'s own path (climb / cross / jump) into the map. When you place or move it, the editor writes that path at the new spot.' }, 'brings its own path') : null,
    null), headerStar(e, it));
}
const TEKI = 'Carrot4/Core/GActor/DT_TekiParameter';
const STAT_GROUPS = [['Health & damage', ['MaxLife', 'PlayerDamage', 'OtherDamage']], ['Carrying & rewards', ['CarryWeightMin', 'CarryWeightMax', 'CarryIncPikmins', 'Poko', 'Kira', 'DropStationPieceNum']],
  ['Weak / strong against (1 = normal, 0 = immune)', ['BombHit', 'PoisonHit', 'PurpleDirectHit', 'PressHit', 'IceBombHit', 'FreezeHit', 'CrushHit', 'StoneDamage', 'SnowBallDamage']], ['Stun', ['ThunderStopTime', 'CrushStopTime', 'FlashbangRate']]];
export function enemyStats(e) {
  const root = h('details', { class: 'insblock' }, h('summary', {}, 'Enemy stats (every ' + niceName(e) + ')'));
  root.addEventListener('toggle', async () => {
    if (!root.open || root.dataset.loaded) return; root.dataset.loaded = 1;
    const it = findItem(e.cls); const cls = it && it.base ? it.base : e.cls;
    const r = await fetch('/api/teki-row?cls=' + encodeURIComponent(cls)).then((x) => x.json()).catch(() => ({}));
    if (!r.row) { root.append(h('div', { class: 'hint keep' }, 'This object has no enemy stat row.')); return; }
    S.project.dataEdits ||= [];
    const key = (f) => ({ asset: TEKI, row: r.row, prop: f });
    const same = (a, b) => a.asset === b.asset && (a.row || '') === (b.row || '') && a.prop === b.prop && !a.export;
    for (const [g, fs] of STAT_GROUPS) {
      const have = fs.filter((f) => f in r.fields); if (!have.length) continue;
      root.append(h('div', { class: 'subsec' }, g));
      for (const f of have) {
        const van = r.fields[f]; const cur = S.project.dataEdits.find((x) => same(x, key(f)));
        const inp = h('input', { type: 'number', step: 'any', value: cur ? cur.value : van, style: { width: '90px' } });
        const row = h('div', { class: 'row' + (cur ? ' changed' : ''), title: 'game value: ' + van }, h('label', {}, f.replace(/([a-z])([A-Z])/g, '$1 $2')), inp, h('span', { class: 'muted' }, ' was ' + van));
        inp.addEventListener('change', () => {
          const D = S.project.dataEdits;
          const i = D.findIndex((x) => same(x, key(f))); if (i >= 0) D.splice(i, 1);
          const v = inp.value === '' ? van : Number.isInteger(van) ? Math.round(+inp.value) : +inp.value;
          if (v !== van) D.push({ ...key(f), value: v, was: van });
          row.classList.toggle('changed', v !== van); markDirty('json');
        });
        root.append(row);
      }
    }
    root.append(h('div', { class: 'hint' }, 'These numbers belong to the enemy TYPE (row ' + r.row + '), so they change every ' + niceName(e) + ' in the game while the mod is on. More fields: Build ▸ Game data.'));
  });
  return root;
}
export function paramsEditor(e, edit) {
  const root = h('details', { class: 'insblock' }, h('summary', {}, 'All parameters of this object (advanced)'));
  root.addEventListener('toggle', async () => {
    if (!root.open || root.dataset.loaded) return; root.dataset.loaded = 1;
    const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/params', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e }) }).then((x) => x.json());
    if (r.error) { root.append(h('div', { class: 'hint keep' }, r.error)); return; }
    root.append(h('div', { class: 'hint' }, 'The values this object is saved with in the map (starting from the ' + r.source + '). Names are only known for some fields; "game uses" shows what the original game puts there for this kind of object. A changed field is only written if the start data still matches, so nothing else can shift.'));
    for (const b of r.blocks) {
      const blk = h('details', {}, h('summary', {}, b.sec + (b.part === 'Dynamic' ? ' (state)' : '') + ' · ' + b.fields.length + ' fields', h('span', { class: 'muted' }, '  ' + b.help)));
      for (const f of b.fields) {
        const cur = f.edited ?? f.value;
        const vr = f.vanilla ? (f.vanilla.values ? 'game uses: ' + f.vanilla.values.map((v) => '"' + v + '"').join(', ') : f.vanilla.min === f.vanilla.max ? 'game uses: ' + f.vanilla.min : 'game uses: ' + f.vanilla.min + ' … ' + f.vanilla.max) : '';
        const inp = f.readonly ? h('span', { class: 'muted' }, String(cur)) : f.bool ? h('input', { type: 'checkbox', checked: !!cur })
          : f.choices ? h('select', {}, [...new Set([...Object.keys(f.choices).map(Number), cur])].map((k) => h('option', { value: k, selected: k === cur }, (f.choices[k] || 'value ' + k))))
          : h('input', { type: f.type === 'str' ? 'text' : 'number', step: f.type === 'f32' ? 'any' : '1', value: cur, style: { width: f.type === 'str' ? '220px' : '90px' } });
        inp.addEventListener('change', () => {
          const list = ((e.props && e.props.blobEdits) || []).filter((x) => !(x.sec === b.sec && x.part === b.part && +x.off === f.off));
          const v = f.bool ? (inp.checked ? 1 : 0) : f.choices ? +inp.value : f.type === 'str' ? inp.value : f.type === 'f32' ? +inp.value : Math.round(+inp.value);
          if (v !== f.value) list.push({ sec: b.sec, part: b.part, off: f.off, type: f.type, old: f.old, value: v, blen: b.size });
          edit({ blobEdits: list }, 'parameter'); row.classList.toggle('changed', v !== f.value);
        });
        const row = h('div', { class: 'row' + (f.edited != null ? ' changed' : ''), title: b.sec + '.' + b.part + ' @' + f.off + ' (' + f.type + ')' }, h('label', {}, f.label || ('#' + f.index + ' ' + { str: 'text', f32: 'number', i32: 'whole number', u8: 'byte', i16: 'small number', i64: 'id' }[f.type])), inp, h('span', { class: 'muted small' }, vr));
        blk.append(row);
      }
      root.append(blk);
    }
  });
  return root;
}
export function waypointList() {
  const P = S.project; if (!P || !(P.navlinks.length || (P.gameLinks || []).length)) return null;
  return h('div', {}, section('Waypoints (' + P.navlinks.length + ' yours' + ((P.gameLinks || []).length ? ', ' + P.gameLinks.length + ' from the game' : '') + ')'),
    (P.gameLinks || []).length ? checkbox('Show the game\'s own waypoints', S.showGameLinks !== false, (v) => { S.showGameLinks = v; C.ents.buildRoutes(); }) : null,
    P.navlinks.map((l, i) => h('div', { class: 'item wp' }, h('span', { class: 'dot', style: { background: (KIND_STYLE[l.type] || KIND_STYLE.walk)[0] } }),
      select('', Object.entries(KIND_STYLE).filter(([k]) => !['jump', 'ledge', 'climb'].includes(k)).map(([k, v]) => ({ value: k, label: v[1] })), KIND_STYLE[l.type] && !['jump', 'ledge', 'climb'].includes(l.type) ? l.type : 'walk', (v) => { l.type = v; if (v === 'fly') l.bidir = true; C.ents.buildRoutes(); markDirty('json'); }),
      h('span', { title: 'both ways', class: 'muted', style: { cursor: 'pointer' }, onclick: (ev) => { l.bidir = !l.bidir; ev.currentTarget.textContent = l.bidir ? '⇄' : '→'; C.ents.buildRoutes(); markDirty('json'); } }, l.bidir ? '⇄' : '→'),
      button('◎', () => C.vp.focusOn(new THREE.Box3().setFromPoints([U2V(...l.a), U2V(...l.b)]).expandByScalar(300)), 'mini'),
      button('✕', () => { P.navlinks.splice(i, 1); C.ents.buildRoutes(); markDirty('json'); emit('entities-changed'); }, 'mini'))));
}
export function setTheme(t) {
  const link = document.getElementById('funtheme');
  if (t === 'fun') { if (!link) document.head.append(h('link', { rel: 'stylesheet', href: '/ui/css/highschool.css', id: 'funtheme' })); }
  else if (link) link.remove();
  try { localStorage.setItem('p4me.theme', t); } catch (e) { /* private mode */ }
}

// open (or reuse) an edit project of a game map and select one of its original objects (from the Quests / Enemies windows)
export async function showGameObject(map, file, index) {
  const { closeWorkspace } = await import('./workspace.js');
  const projects = await api.projects().catch(() => []);
  const inHack = S.hack ? new Set(S.hack.maps) : null;      // only maps of the open hack (another hack's map would switch hacks)
  const mine = projects.find((p) => p.slot === map && p.edit && (!inHack || inHack.has(p.name)));
  if (S.project && S.project.baseMap === map) { /* already open */ }
  else if (mine) await C.openProject(mine.name);
  else {
    const nm = (mapName(map) + '-edit').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
    const r = await fetch('/api/open-game-map', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name: nm, map }) }).then((x) => x.json());
    if (r.error && !/exists/.test(r.error)) { log(r.error, 'error'); return; }
    await C.openProject(nm);
  }
  closeWorkspace();
  const e = S.project.entities.find((x) => x.props && x.props._source && x.props._source.index === index && (x.props._source.file === file || (x.props._source.path || '').includes(file)));
  if (e) { setSelection([e.id]); const g = C.ents.proxies.get(e.id); if (g) C.vp.focusOn(new THREE.Box3().setFromObject(g).expandByScalar(800)); }
  else log('object not found in the project (it may have been deleted)', 'warn');
}

// what THIS enemy leaves behind when it dies (its own drop list in the map, on top of the type's table drops)
// objects (hidden boxes, mushrooms, dig spots, gates ...) carry the same list; it is only shown when the object has one and no 'Contents' slots
const list0 = (e) => e.props && Array.isArray(e.props.drops);
export function dropsEditor(e, edit) {
  const enemy = e.category === 'Enemy';
  // an enemy's drops: always shown, as a normal section (user 2026-10-21 "always have the what the enemy drops section big ... players always can see")
  const box = /\/G(CrackPot|CrackPlanter|CrushJelly|Tateana|StickyFloor(?!Parts)|StickyMush)/.test(e.cls || '');     // + sticky mold (user 2026-12-05 "no way to add or remove thing that a sticky mold can spawn")     // user 2026-11-16 "I cant add or remove things that a jug spawns"
  const root = enemy ? h('div', { class: 'insblock dropsblock' }, section('What it drops')) : box ? h('div', { class: 'insblock dropsblock' }, section('What it releases'))
    : h('details', { class: 'insblock', open: !!(e.props && e.props.drops) }, h('summary', {}, 'Drops of this object'));
  if (!enemy && !box) root.style.display = 'none';
  const load = async () => {
    const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/drops', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e }) }).then((x) => x.json());
    if (r.error || r.drops === null) { if (enemy) root.append(h('div', { class: 'hint keep' }, 'This enemy has no drop list of its own.')); return; }
    if (enemy && !list0(e) && !(e.props && e.props._source)) { e.props.drops = []; markDirty('json'); }     // a placed enemy starts with no drops (user 2026-10-21); add them here
    if (!enemy && !box) {
      const slots = await api.placeSlots(e.cls).catch(() => []);
      if ((slots || []).length) return;                                      // the Contents section edits this list
      root.style.display = '';
    }
    const opts = [];
    const seen = new Set();
    const push = (cls, label) => { if (!seen.has(cls)) { seen.add(cls); opts.push({ value: cls, label }); } };
    r.choices.forEach((c) => push(c.cls, '' + ((libItem(c.cls) || {}).name || c.cls.split('.').pop())));
    LIB.items.filter((i) => ['Treasures', 'Pellets & nectar', 'Items', 'Survivors & NPCs', 'Enemies', 'Containers & dig spots'].includes(i.group)).forEach((i) => push(i.cls, i.group + ': ' + i.name));
    const flagsOf = (cls) => { const c = r.choices.find((x) => x.cls === cls); return c ? c.flags : (libItem(cls) || {}).group === 'Treasures' || /\/Teki\//.test(cls) ? 0 : 269; };     // enemies: the game's enemy-drop flags (the build also gives them their own territory)
    let list = (e.props && e.props.drops) || r.drops;
    const draw = () => {
      body.replaceChildren(...list.map((d, i) => h('div', { class: 'maprow' },
        select('', opts.map((o) => ({ ...o, ...clsPic(o.value) })), d.cls, (v) => { list = list.map((x, j) => (j === i ? { ...x, cls: v, flags: flagsOf(v), keep: undefined } : x)); save(); }),
        h('input', { type: 'number', min: 0, value: d.min, title: 'at least', style: { width: 'calc(5ch + 34px)' }, onchange: (ev) => { list[i] = { ...list[i], min: Math.max(0, Math.round(+ev.target.value)) }; save(); } }),
        h('input', { type: 'number', min: 0, value: d.max, title: 'at most', style: { width: 'calc(5ch + 34px)' }, onchange: (ev) => { list[i] = { ...list[i], max: Math.max(0, Math.round(+ev.target.value)) }; save(); } }),
        h('input', { type: 'number', min: 0, max: 100, value: Math.round(d.chance * 100), title: 'chance %', style: { width: 'calc(4ch + 34px)' }, onchange: (ev) => { list[i] = { ...list[i], chance: Math.min(100, Math.max(0, +ev.target.value)) / 100 }; save(); } }), h('span', { class: 'muted small' }, '%'),
        button('✕', () => { list = list.filter((_, j) => j !== i); save(); }, 'mini'))),
        h('div', { class: 'row' }, button('+ add a drop', () => { list = [...list, { cls: r.choices[0] ? r.choices[0].cls : opts[0].value, min: 1, max: 1, chance: 1, flags: r.choices[0] ? r.choices[0].flags : 269 }]; save(); }, 'mini'),
          e.props && e.props.drops ? button('back to the game\'s drops', () => { list = r.drops; edit({ drops: undefined }, 'drops'); draw(); }, 'mini') : null),
        ...(list.some((d) => /\/Teki\//.test(d.cls || '') && d.max > 10) ? [h('div', { class: 'hint warn' }, 'The game itself drops at most 10 enemies at once (10 Mitites from an egg). Many big enemies at the same time can slow the game down.')] : []),
        null,
        h('div', { class: 'hint' }, enemy ? 'object · at least · at most · chance. = things the game\'s enemies and objects drop. These are this placed enemy\'s own drops; the enemy TYPE\'s drops are in Game ▸ Enemies.'
          : 'object · at least · at most · chance. What this object gives when it is broken, opened or finished (= things game objects drop). Most game objects have an empty list.'));
    };
    const save = () => { edit({ drops: list.map((d) => ({ ...d })) }, 'drops'); draw(); };
    const body = h('div', {}); root.append(body); draw();
  };
  root.addEventListener('toggle', () => { if (root.open && !root.dataset.l) { root.dataset.l = 1; load(); } });
  if (root.open || enemy || !enemy) { root.dataset.l = 1; load(); }
  return root;
}

// ---------------------------------------------------------------- enemy paths (GSpline* objects)
export const isPathObject = (e) => /\/GSpline[A-Za-z_]+\./.test(e.cls || '') || isPlatform(e) || isWire(e);
export const isPlatform = (e) => /\/GMoveFloor(?!SlowTrigger)[A-Za-z]*\./.test(e.cls || '');     // moving / flying platforms: their route (user 2026-10-19)
export const isWire = (e) => /\/GZipline[A-Za-z]*\./.test(e.cls || '');                          // wire gliders: the wire the Captain slides down
export async function loadPaths() {
  S.paths = {};
  const list = (S.project ? S.project.entities : []).filter(isPathObject);
  for (const e of list) {
    try { const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/path', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e }) }).then((x) => x.json()); if (r && r.points) S.paths[e.id] = r; } catch (err) { /* not a path */ }
  }
  uniquePathNames();
  C.ents.buildRoutes();
}
// every enemy path of yours gets a name no other path has (user 2026-10-29: "if there already is a path with the same name it creates a new path"):
// enemies find their path by its name, so a placed or copied path whose name is taken gets the next free one (SplineKumaChappy_A -> _A_2); the build
// writes it (props.pathTag, placements). The game's own paths keep theirs, and the first of several of yours keeps its name.
const ENEMY_PATH = /\/GSpline[A-Za-z_]+\./;
const isCopyOf = (e) => { const src = e.props && e.props._source; return !!src && !new RegExp('^.+_' + (+src.index) + '_[a-z0-9]{0,12}$').test(e.id || ''); };   // placements.is_copy
export const pathName = (e) => (e && e.props && e.props.pathTag) || ((S.paths || {})[e && e.id] || {}).tag || null;
function uniquePathNames() {
  const list = S.project.entities.filter((e) => ENEMY_PATH.test(e.cls || '') && (S.paths || {})[e.id]);
  const game = (e) => !!(e.props && e.props._source) && !isCopyOf(e);
  const taken = new Set(list.filter(game).map(pathName).filter(Boolean)), renamed = [];
  for (const e of list.filter((x) => !game(x))) {
    const t = pathName(e); if (!t) continue;
    if (!taken.has(t)) { taken.add(t); continue; }
    const base = t.replace(/_\d+$/, ''); let k = 2; while (taken.has(base + '_' + k)) k++;
    const nt = base + '_' + k; (e.props ||= {}).pathTag = nt; S.paths[e.id].tag = nt; taken.add(nt); renamed.push(nt);
  }
  if (renamed.length) { markDirty('json'); log('new path name' + (renamed.length > 1 ? 's' : '') + ' (the old one was taken): ' + renamed.join(', '), 'ok'); emit('entity-edited'); }
}
on('project-opened', () => loadPaths());
on('entities-changed', () => { if (!S.project) return; const miss = S.project.entities.filter((e) => isPathObject(e) && !(S.paths || {})[e.id]); if (miss.length) loadPaths(); });
on('selection', () => { if (S.paths && Object.keys(S.paths).length) C.ents.buildRoutes(); });
export function pathEditor(e, edit) {
  const root = h('div', { class: 'insblock' }, h('b', {}, 'Path'));
  const p = (S.paths || {})[e.id];
  if (!p) { root.append(h('div', { class: 'hint keep' }, 'loading the path…')); loadPaths().then(() => emit('entity-edited')); return root; }
  const plat = isPlatform(e), wire = isWire(e);
  const pts = ((e.props && e.props.path) || p.points).map((q) => q.slice());
  if (plat && pts.length) pts[0] = e.pos.slice();                 // a platform's route starts at the platform itself
  const users = S.project.entities.filter((x) => x !== e && x.category === 'Enemy' && !isPathObject(x)).length;
  const same = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) < 5;
  const closed = pts.length > 2 && same(pts[0], pts[pts.length - 1]);
  const set = (n, label) => { if (plat && n.length) n[0] = e.pos.slice(); edit({ path: n.map((q) => q.map((v) => +(+v).toFixed(1))) }, label || 'path'); C.ents.buildRoutes(); };
  const mv = (i, d) => { const n = pts.map((x) => x.slice()); const j = i + d; [n[i], n[j]] = [n[j], n[i]]; set(n, 'reorder path'); };
  root.firstChild.textContent = plat ? 'Route of the platform' : wire ? 'The wire' : 'Path';
  if (ENEMY_PATH.test(e.cls || '') && pathName(e)) {
    const cur = pathName(e);
    root.append(h('div', { class: 'row' }, h('label', { title: 'Enemies walk this path by its name (their "Path name to follow"). Every path of yours gets a name of its own.' }, 'Path name'),
      h('input', { type: 'text', value: cur, style: { width: '22ch' }, onchange: (ev) => {
        const v = ev.target.value.trim();
        if (!/^[A-Za-z0-9_]{1,60}$/.test(v)) { log('a path name is letters, digits and _ only', 'warn'); ev.target.value = cur; return; }
        if (v === cur) return;
        if (S.project.entities.some((x) => x !== e && ENEMY_PATH.test(x.cls || '') && pathName(x) === v)) { log('another path is already called ' + v, 'warn'); ev.target.value = cur; return; }
        edit({ pathTag: v }, 'path name'); if (S.paths[e.id]) S.paths[e.id].tag = v;
        const n = C.relinkPathName ? C.relinkPathName(cur, v) : 0;
        log('path name: ' + v + (n ? ' (' + n + ' enem' + (n === 1 ? 'y follows' : 'ies follow') + ' it)' : ''), 'ok');
      } })));
  }
  const first = plat ? 1 : 0;                                     // the platform's own point cannot move away from it
  const head = plat ? 'Point 1 is the platform itself (it moves with it). ' + (closed ? 'The route is a loop: it goes round and round.' : 'It goes from point 1 to the last point and back.') + ' Drag a point on the map; hold Shift while dragging to move it up / down.'
    : wire ? pts.length + ' points: the Captain slides from the first point to the last (' + (Math.round(Math.hypot(pts[pts.length - 1][0] - pts[0][0], pts[pts.length - 1][1] - pts[0][1]) / 10) / 10) + ' m across, ' + (Math.round((pts[0][2] - pts[pts.length - 1][2]) / 10) / 10) + ' m down). Drag the points; hold Shift to move one up / down.'
    : 'Drag the points on the map; hold Shift to move one up / down.';
  root.append(h('div', { class: 'hint' }, head),
    ...pts.map((q, i) => (plat && i === 0) ? h('div', { class: 'maprow' }, h('span', { class: 'muted small' }, '#1'), h('span', { class: 'muted' }, '= the platform'))
      : h('div', { class: 'maprow' }, h('span', { class: 'muted small' }, '#' + (i + 1) + (closed && i === pts.length - 1 ? ' (back to #1)' : '')),
        ...[0, 1, 2].map((k) => h('input', { type: 'number', value: Math.round(q[k]), title: ['X (cm)', 'Y (cm)', 'height (cm)'][k], style: { width: 'calc(6ch + 20px)' }, onchange: (ev) => { const n = pts.map((x) => x.slice()); n[i][k] = +ev.target.value; set(n); } })),
        button('▲', () => { const n = pts.map((x) => x.slice()); n[i][2] += 50; set(n, 'point up'); }, 'mini'),
        button('▼', () => { const n = pts.map((x) => x.slice()); n[i][2] -= 50; set(n, 'point down'); }, 'mini'),
        i > first ? button('↑', () => mv(i, -1), 'mini') : null, i < pts.length - 1 ? button('↓', () => mv(i, 1), 'mini') : null,
        i < pts.length - 1 ? button('+', () => { const n = pts.map((x) => x.slice()); n.splice(i + 1, 0, [0, 1, 2].map((k) => (pts[i][k] + pts[i + 1][k]) / 2)); set(n, 'add path point'); }, 'mini') : null,
        button('✕', () => { if (pts.length <= 2) return; set(pts.filter((_, j) => j !== i), 'remove path point'); }, 'mini'))),
    h('div', { class: 'row' },
      button('+ point', () => { const l = pts[closed ? pts.length - 2 : pts.length - 1]; const n = pts.map((x) => x.slice()); n.splice(closed ? n.length - 1 : n.length, 0, [l[0] + 300, l[1], l[2]]); set(n, 'add path point'); }, 'mini'),
      pts.length > 2 && !closed ? button('Connect last to first', () => set([...pts, pts[0].slice()], 'close the loop'), 'mini primary') : null,
      closed ? button('Disconnect', () => set(pts.slice(0, -1), 'open the loop'), 'mini') : null,
      button('⇄ Reverse', () => { const n = pts.map((x) => x.slice()); const rest = n.slice(first).reverse(); set([...n.slice(0, first), ...rest], 'reverse path'); }, 'mini'),
      button('Redraw on the map…', () => { S.pathEdit = e.id; C.setTool('pathdraw'); log('click the new path points on the ground, Enter = done, Esc = cancel'); }, 'mini'),
      e.props && e.props.path ? button('Game path', () => { edit({ path: undefined }, 'path'); C.ents.buildRoutes(); }, 'mini') : null),
    ...(plat || wire ? [] : [h('div', { class: 'hint' }, 'Points are where the enemy walks (corners keep the game\'s curve style). ' + (users ? '' : 'Place the enemy that uses this path near it.'))]));
  if (wire) {                                                     // S87: check the wire like Draw a zipline does
    const out = h('div', {});
    root.append(h('div', { class: 'row' }, button('Check the wire', async () => {
      out.replaceChildren(h('div', { class: 'hint keep' }, 'checking…'));
      const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/zipline-check', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ path: pts }) }).then((x) => x.json()).catch((er) => ({ error: er.message }));
      if (!r || r.error) { out.replaceChildren(h('div', { class: 'lvl-warn' }, (r && r.error) || 'no answer')); return; }
      out.replaceChildren(h('div', { class: 'muted small' }, r.across_m + ' m across, ' + r.drop_m + ' m down, wire ' + r.length_m + ' m'), ...r.checks.map((x) => h('div', { class: x[0] ? 'lvl-ok' : 'lvl-warn' }, (x[0] ? '✓ ' : '! ') + x[1])));
    }, 'mini primary'), button('Redraw with Draw a zipline', () => { C.setTool('ziplinedraw'); log('click the top of the zipline, then where the Captain lands'); }, 'mini')), out,
    h('div', { class: 'hint' }, 'Point 1 is the start block. The Captain jumps on there, slides along the points and lets go at the last one, which should sit at the landing ground.'));
  }
  return root;
}

// ---------------------------------------------------------------- decoration pieces of game maps (plants, background, effects)
function ueMat(loc, rot, sc) {          // same convention as backend/mapgeom._mat (UE space, row-major)
  const [p, y, r] = rot.map((v) => v * Math.PI / 180);
  const cy = Math.cos(y), sy = Math.sin(y), cp = Math.cos(p), sp = Math.sin(p), cr = Math.cos(r), sr = Math.sin(r);
  const Rz = new THREE.Matrix4().set(cy, -sy, 0, 0, sy, cy, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1);
  const Ry = new THREE.Matrix4().set(cp, 0, -sp, 0, 0, 1, 0, 0, sp, 0, cp, 0, 0, 0, 0, 1);
  const Rx = new THREE.Matrix4().set(1, 0, 0, 0, 0, cr, -sr, 0, 0, sr, cr, 0, 0, 0, 0, 1);
  const M = Rz.multiply(Ry).multiply(Rx).multiply(new THREE.Matrix4().makeScale(...sc));
  M.setPosition(loc[0], loc[1], loc[2]); return M;
}
const F = new THREE.Matrix4().makeScale(1, -1, 1);
const pieceEdits = () => (S.project.levelEdits ||= []);
function pieceEdit(level, actor) { return pieceEdits().find((e) => e.level === level && e.actor === actor); }
function previewPiece(info) {
  const ed = pieceEdit(info.level, info.actor) || {};
  const nw = ed.removed ? ueMat([info.loc[0], info.loc[1], -1e6], info.rot, info.scale) : ueMat(ed.loc || info.loc, ed.rot || info.rot, ed.scale || info.scale);
  const D = nw.multiply(ueMat(info.loc, info.rot, info.scale).invert());
  const Dv = F.clone().multiply(D).multiply(F);
  C.ents.ghost.traverse((o) => { if (o.userData.actor === info.actor && o.userData.level === info.level && o.userData.base) { o.matrix.copy(Dv.clone().multiply(o.userData.base)); o.visible = !ed.removed && (o.userData.geoKind !== 'collision' || o.visible); } });
}
export function applyPieceEdits() { for (const e of (S.project.levelEdits || [])) fetch('/api/level-part?map=' + encodeURIComponent(S.project.baseMap) + '&level=' + e.level + '&actor=' + e.actor).then((r) => r.json()).then((i) => !i.error && previewPiece(i)); }
on('project-opened', () => setTimeout(() => { if (isEditMap()) applyPieceEdits(); }, 4000));
let selBox = null;
// ---- the Map pieces mode (user 2026-10-22: "an editor mode where you can move and edit the map items itself - the flowerpot or the brick and the other
// items. But make this another mode ... so those items don't get cluttered with the game's normal items"): only pieces of the map are clicked here,
// only objects in Select. A piece: every mesh of one actor of a map sublevel (its look and its collision move together).
const pieceMeshes = (ls) => { const L = []; C.ents.ghost.traverse((o) => { if (o.isMesh && o.userData.actor === ls.actor && o.userData.level === ls.level) L.push(o); }); return L; };
const infoCache = new Map();
async function pieceInfo(ls) {
  const k = ls.level + '|' + ls.actor;
  if (!infoCache.has(k)) infoCache.set(k, await fetch('/api/level-part?map=' + encodeURIComponent(S.project.baseMap) + '&level=' + ls.level + '&actor=' + ls.actor).then((r) => r.json()));
  return infoCache.get(k);
}
function origBox(ls) {                                     // the piece's box where the game placed it, in Unreal space (for the build's floor fix)
  const box = new THREE.Box3(), bb = new THREE.Box3();
  for (const o of pieceMeshes(ls)) { if (!o.geometry.boundingBox) o.geometry.computeBoundingBox(); bb.copy(o.geometry.boundingBox).applyMatrix4(o.userData.base || o.matrixWorld); box.union(bb); }
  if (box.isEmpty()) return null;
  return { min: [box.min.x, -box.max.y, box.min.z].map((v) => +v.toFixed(1)), max: [box.max.x, -box.min.y, box.max.z].map((v) => +v.toFixed(1)) };
}
export function pickPiece(ev) {
  if (!isEditMap() || S.tool !== 'pieces') return false;
  const objs = []; C.ents.ghost.traverse((o) => { if (o.isMesh && o.userData.actor && o.visible && o.userData.geoKind === 'visual') objs.push(o); });
  const hit = C.vp.pick(ev, objs); if (!hit) { clearPiece(); return false; }
  const u = hit.object.userData;
  S.levelSel = { level: u.level, actor: u.actor };
  showPieceBox(S.levelSel); attachPieceGizmo(S.levelSel);
  emit('level-piece', S.levelSel); return true;
}
export function clearPiece() {
  if (selBox) { C.vp.helpers.remove(selBox); selBox = null; }
  S.levelSel = null; if (pg) { pg.detach(); pg.visible = false; }
  emit('level-piece', null);
}
on('selection', (ids) => { if (ids && ids.length && S.levelSel) clearPiece(); });
// a whole piece of the game map selected (its box)
export function showPieceBox(ls) {
  if (selBox) C.vp.helpers.remove(selBox);
  const box = new THREE.Box3(); for (const o of pieceMeshes(ls)) if (o.visible) box.expandByObject(o);
  selBox = new THREE.Box3Helper(box, 0x4ad6ff); C.vp.helpers.add(selBox);
}
// the move / turn / size handle of a piece (Move, Turn, Size buttons of the toolbar); turning is around the up axis only
let pg = null, anchor = null, pdrag = null;
function pieceGizmo() {
  if (pg) return pg;
  anchor = new THREE.Object3D(); C.vp.scene.add(anchor);
  pg = new TransformControls(C.vp.camera, C.vp.renderer.domElement); pg.setSize(0.9); C.vp.scene.add(pg); pg.visible = false;
  pg.addEventListener('dragging-changed', (ev) => { C.vp.controls.enabled = !ev.value && C.vp.mode === 'orbit'; pg.dragging = ev.value; if (ev.value) pieceDragStart(); else pieceDragEnd(); });
  pg.addEventListener('objectChange', () => pieceDragMove());
  return pg;
}
export function pieceGizmoMode(m) { if (!pg) return; pg.setMode(m); pg.showX = m !== 'rotate'; pg.showY = m !== 'rotate'; pg.showZ = true; }
export const pieceGizmoBusy = () => !!(pg && pg.visible && (pg.axis || pg.dragging));
function pieceCenter(ls) {                                 // the middle of the piece as it is drawn now (many pieces have their origin at the map's 0,0,0)
  const box = new THREE.Box3(); for (const o of pieceMeshes(ls)) { o.updateMatrixWorld(); if (!o.geometry.boundingBox) o.geometry.computeBoundingBox(); box.union(o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld)); }
  return box.isEmpty() ? null : box.getCenter(new THREE.Vector3());
}
async function attachPieceGizmo(ls) {
  const info = await pieceInfo(ls); if (info.error || !S.levelSel || S.levelSel.actor !== ls.actor) return;
  const g = pieceGizmo(), ed = pieceEdit(info.level, info.actor) || {};
  if (ed.removed) { g.detach(); g.visible = false; return; }
  const c = pieceCenter(ls); if (!c) return;
  anchor.position.copy(c); anchor.rotation.set(0, 0, 0); anchor.scale.set(1, 1, 1); anchor.updateMatrixWorld();
  g.attach(anchor); g.visible = true; pieceGizmoMode(C.ents.gizmo.mode || 'translate');
}
function pieceDragStart() {
  const ls = S.levelSel; if (!ls) return;
  const info = infoCache.get(ls.level + '|' + ls.actor); if (!info || info.error) return;
  const ed = pieceEdit(info.level, info.actor);
  pdrag = { info, before: ed ? JSON.parse(JSON.stringify(ed)) : null, c0: anchor.position.clone(), loc: (ed && ed.loc || info.loc).slice(), rot: (ed && ed.rot || info.rot).slice(), scale: (ed && ed.scale || info.scale).slice() };
}
function pieceDragMove() {
  if (!pdrag) return;
  const { info, c0 } = pdrag, e = pieceEntry(info, S.levelSel);
  // turn and size around the piece's middle (view space), then back to Unreal (y mirrored)
  const L = new THREE.Vector3(pdrag.loc[0], -pdrag.loc[1], pdrag.loc[2]).sub(c0);
  L.multiply(anchor.scale).applyAxisAngle(new THREE.Vector3(0, 0, 1), anchor.rotation.z).add(anchor.position);
  e.loc = [L.x, -L.y, L.z].map((v) => +v.toFixed(2));
  e.rot = [pdrag.rot[0], +(pdrag.rot[1] - THREE.MathUtils.radToDeg(anchor.rotation.z)).toFixed(2), pdrag.rot[2]];       // the view is mirrored: turning left here = right in Unreal
  e.scale = pdrag.scale.map((v, k) => +(v * [anchor.scale.x, anchor.scale.y, anchor.scale.z][k]).toFixed(3));
  previewPiece(info);
}
function pieceDragEnd() {
  if (!pdrag) return;
  const { info, before } = pdrag, ls = { ...S.levelSel }, after = JSON.parse(JSON.stringify(pieceEdit(info.level, info.actor)));
  pdrag = null;
  const put = (v) => { S.project.levelEdits = pieceEdits().filter((x) => !(x.level === info.level && x.actor === info.actor)); if (v) S.project.levelEdits.push(JSON.parse(JSON.stringify(v))); markDirty('json'); previewPiece(info); if (S.levelSel && S.levelSel.actor === ls.actor) { showPieceBox(ls); attachPieceGizmo(ls); } emit('level-piece', S.levelSel); emit('entities-changed'); };
  pushUndo({ label: 'move map piece', undo: () => put(before), redo: () => put(after) });
  markDirty('json'); showPieceBox(ls); attachPieceGizmo(ls); emit('level-piece', ls); emit('entities-changed');
}
function pieceEntry(info, ls) {                             // the edit of this piece, made with what the build needs (where the game had it + its box)
  let e = pieceEdit(info.level, info.actor);
  if (!e) { e = { level: info.level, actor: info.actor }; pieceEdits().push(e); }
  if (!e.orig) e.orig = { loc: info.loc, rot: info.rot, scale: info.scale };
  if (info.solid && !e.box) { const b = origBox(ls || info); if (b) e.box = b; }
  e.solid = !!info.solid;
  return e;
}
export async function setPieceEdit(ls, patch) {
  const info = await pieceInfo(ls);
  if (info.error) { log(info.error, 'error'); return; }
  const before = pieceEdit(info.level, info.actor) ? JSON.parse(JSON.stringify(pieceEdit(info.level, info.actor))) : null;
  Object.assign(pieceEntry(info, ls), patch); markDirty('json'); previewPiece(info); emit('level-piece', ls);
  const after = JSON.parse(JSON.stringify(pieceEdit(info.level, info.actor)));
  const put = (v) => { S.project.levelEdits = pieceEdits().filter((x) => !(x.level === info.level && x.actor === info.actor)); if (v) S.project.levelEdits.push(JSON.parse(JSON.stringify(v))); markDirty('json'); previewPiece(info); emit('level-piece', S.levelSel); };
  pushUndo({ label: 'change map piece', undo: () => put(before), redo: () => put(after) });
  if (S.levelSel && S.levelSel.actor === ls.actor) { showPieceBox(ls); attachPieceGizmo(ls); }
  emit('entities-changed');
}
export function pieceDragTest(dx, turnDeg) {           // the editor tests: one drag of the handle (move dx cm, turn by turnDeg)
  if (!pg || !pg.visible) return 'no handle';
  const c = anchor.position.clone(); pg.dispatchEvent({ type: 'dragging-changed', value: true });
  anchor.position.x += dx; anchor.rotation.z = THREE.MathUtils.degToRad(turnDeg); pg.dispatchEvent({ type: 'objectChange' });
  pg.dispatchEvent({ type: 'dragging-changed', value: false });
  return c.toArray().map(Math.round).join(',');
}
// copy / paste a map piece in Decorations (user 2026-12-05 "When I got Decorations button on let me easily copy and past a part that I have selected"):
// the copy is a decoration of your own (kind 'prop', the piece's own model package), with the piece's place, turn and size as it is now
let pieceClip = null;
export const hasPieceClip = () => !!pieceClip;
export function copyPiece() {
  const ls = S.levelSel; if (!ls) { log('click a piece of the map first', 'warn'); return false; }
  const ms = pieceMeshes(ls).filter((o) => o.userData.geoKind === 'visual' && o.userData.meshPkg && o.visible);
  if (!ms.length) { log('this piece has no model that can be copied', 'warn'); return false; }
  const items = ms.map((o) => { const pos = new THREE.Vector3(), q = new THREE.Quaternion(), sc = new THREE.Vector3(); o.updateMatrixWorld(); o.matrixWorld.decompose(pos, q, sc);
    const eu = new THREE.Euler().setFromQuaternion(q, 'ZYX'); return { pkg: o.userData.meshPkg, pos: [pos.x, -pos.y, pos.z], yaw: -THREE.MathUtils.radToDeg(eu.z), tilted: Math.abs(eu.x) + Math.abs(eu.y) > 0.02, scale: [Math.abs(sc.x), Math.abs(sc.y), Math.abs(sc.z)] }; });
  const cx = items.reduce((t, i) => t + i.pos[0], 0) / items.length, cy = items.reduce((t, i) => t + i.pos[1], 0) / items.length, gz = C.ents.groundZ(cx, cy, Math.max(...items.map((i) => i.pos[2])) + 200);
  pieceClip = { items, c: [cx, cy, gz != null && isFinite(gz) ? gz : Math.min(...items.map((i) => i.pos[2]))], name: (pieceInfoName(ls) || 'map piece') };
  log('copied ' + pieceClip.name + ' - ⌘V pastes it where the mouse is', 'ok'); return true;
}
function pieceInfoName(ls) { const k = ls.level + '|' + ls.actor, i = infoCache.get(k); return i && i.cls ? i.cls.replace(/^MDL_stg_|^CMA_|_C$/g, '').replace(/_/g, ' ') : null; }
export function pastePiece(at) {
  if (!pieceClip) { log('nothing copied yet: click a piece and press ⌘C', 'warn'); return []; }
  const c = pieceClip.c; at = at || [c[0] + 250, c[1], c[2]];
  const g0 = C.ents.groundZ(at[0], at[1], at[2] + 200), base = g0 != null && isFinite(g0) ? g0 : at[2];
  const list = pieceClip.items.map((i) => C.ents.newEntity({ kind: 'prop', meshPkg: i.pkg, name: pieceClip.name, category: 'Prop',
    pos: [+(at[0] + i.pos[0] - c[0]).toFixed(1), +(at[1] + i.pos[1] - c[1]).toFixed(1), +(base + i.pos[2] - c[2]).toFixed(1)], yaw: +i.yaw.toFixed(2), scale: i.scale.map((v) => +v.toFixed(3)), props: {} }));
  C.ents.addEntities(list, 'paste ' + pieceClip.name);
  if (pieceClip.items.some((i) => i.tilted)) log('the piece was tilted: the copy stands upright (turn it with the handles)', 'info');
  clearPiece(); C.setTool('select'); setSelection(list.map((x) => x.id));
  log('pasted ' + pieceClip.name + ' (a decoration of your own: move it here in Select)', 'ok'); return list;
}
export function removeSelectedPiece() { if (S.levelSel) setPieceEdit(S.levelSel, { removed: true }); }
export function levelPiecePanel() {
  const root = h('div', {});
  const ls = S.levelSel;
  if (!ls) {
    add(root, section('Decorations'), h('div', { class: 'card' }, h('div', {}, 'Click a piece of the map: a flowerpot, a brick, a board, a plant, a rock ...'),
      h('div', { class: 'hint keep' }, 'Then drag the arrows to move it (Turn / Size in the toolbar), or remove it. Objects (treasures, enemies, gates ...) are changed in Select mode.')));
    return root;
  }
  pieceInfo(ls).then((info) => {
    if (info.error) { root.append(h('div', { class: 'lvl-error' }, info.error)); return; }
    const ed = pieceEdit(info.level, info.actor);
    const vec = (label, key, cur) => h('div', { class: 'row' }, h('label', {}, label), ...[0, 1, 2].map((k) => h('input', { type: 'number', step: 'any', value: +cur[k].toFixed(2), style: { width: '78px' },
      onchange: (ev) => { const v = (ed && ed[key] ? ed[key] : info[key]).slice(); v[k] = +ev.target.value; setPieceEdit(ls, { [key]: v }); } })));
    const pname = info.cls.replace(/^MDL_stg_|^CMA_|_C$/g, '').replace(/_/g, ' ');
    const pkg = (pieceMeshes(ls).find((o) => o.userData.geoKind === 'visual' && o.userData.meshPkg) || { userData: {} }).userData.meshPkg;
    add(root, section('Map piece'), h('div', { class: 'card' }, h('div', { class: 'row' }, h('b', {}, pname), pkg ? FAV.starButton(h, pkg, pname) : null,
      pkg ? h('span', { class: 'muted small' }, FAV.isFav(pkg) ? ' in Favourite decorations' : ' star: keep it in Favourite decorations (Objects > Favourites), for any level') : null), h('div', { class: 'hint keep' }, (info.solid ? 'Solid piece' : 'Decoration') + ' · ' + info.level + ' · ' + info.actor)),
      vec('Position', 'loc', (ed && ed.loc) || info.loc), vec('Rotation (pitch, yaw, roll)', 'rot', (ed && ed.rot) || info.rot), vec('Scale', 'scale', (ed && ed.scale) || info.scale),
      h('div', { class: 'row' }, ed && ed.removed ? button('Put it back', () => setPieceEdit(ls, { removed: false })) : button('Remove from the map', () => setPieceEdit(ls, { removed: true }), 'danger'),
        ed ? button('Back to the game\'s place', () => setPieceEdit(ls, { loc: info.loc, rot: info.rot, scale: info.scale, removed: false })) : null),
      h('div', { class: 'row' }, button('Copy (⌘C)', () => copyPiece(), 'mini'), button('Paste a copy (⌘V)', () => pastePiece(), 'mini primary'), h('span', { class: 'muted small' }, ' ⌘D: a copy right next to it')),
      h('div', { class: 'hint' }, info.solid
        ? 'Pikmin cannot walk through it. When you build, the floor where it now stands is closed for the Pikmin and its old top is closed too. The spot where it stood stays out of their walking floor, so Pikmin walk around it (the game\'s floor there is pre-built). Press "Update Pikmin floor" to see it in Pikmin paths.'
        : 'Decoration: Pikmin walk through it, nothing else changes.'));
  });
  return root;
}

export async function newDataProject() {
  const name = h('input', { type: 'text', value: 'my-game-changes' });
  if ((await dialog('Game changes only', h('div', {}, h('div', { class: 'row' }, h('label', {}, 'Project name'), name), h('div', { class: 'hint' }, 'Then use the Game menu: Quests, Enemies & Pikmin, Dialogue, data tables. ▶ Test this level builds one mod with all of it.')), [{ label: 'Cancel', value: null }, { label: 'Create', primary: true, value: 'ok' }])) !== 'ok') return;
  const nm = name.value.trim().replace(/[^A-Za-z0-9_-]+/g, '-');
  const r = await fetch('/api/new-data-project', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name: nm }) }).then((x) => x.json());
  if (r.error) { log(r.error, 'error'); return; }
  await C.openProject(nm);
}

// "Main settings": the one or two values a level maker wants for common objects, from the object's own saved data (Simple-mode friendly)
const MAIN_FIELDS = { 'Which NPC (character id)': 'Which character', 'Maximum health (this object)': 'Strength (how much it takes to break)', 'Wild Pikmin: how many': 'How many Pikmin', 'Pikmin colour': 'Pikmin type',
  'Max Ice Pikmin': 'Ice Pikmin to freeze it',   'Pikmin needed': 'Pikmin needed', 'Pieces in the pile': 'Bridge pieces in the pile', 'Pieces put in': 'Pieces already built', 'Pieces already put in': 'Raw material already put in',
  'Pellet colour': 'Pellet colour', 'Pellet size': 'Pellet size', 'Time to grow the flower (s)': 'Seconds until it flowers',
  'Sections to build': 'Sections the Pikmin build', 'Decor type': 'Decor Pikmin look',
  'Water level change distance': 'Water falls by (cm)', 'Water level change time': 'Seconds for a rise or fall', 'Uses sun meter': 'Follows the time of day (tide)',
  // bInitWaterLevelDown (SDK FWaterLevel): 1 in all 220 game water boxes, drainable ponds too - the water starts as placed (high) and its first change
  // is down (user 2026-12-03: "the text should say start at high tide because that is the default and the text above should say water falls")
  'Starts low (low tide first)': 'Starts at high tide', 'Tide turns at (part of the day)': 'Tide turns at (% of the day: 0 = morning, 100 = evening)' };
// settings shown on another scale than the game keeps them (user 2026-12-03: "make this a percentage scale in the editor from 0 to 100")
const MAIN_SCALE = { 'Tide turns at (part of the day)': 100 };
// the tide of a whole map at once (user 2026-10-29: "In serene shore how can i set it to low tide? Also enable this for other map"): every tide water box
// (GWaterBoxFluctuation*, any map - place 'Tide water' from Objects to give another map a tide) gets the same start and the same time-of-day rule
export function tideBlock(e) {
  if (!/\/GWaterBoxFluctuation/.test(e.cls || '')) return null;
  const boxes = S.project.entities.filter((x) => /\/GWaterBoxFluctuation/.test(x.cls || ''));
  const setAll = async (low, follow, label) => {
    const before = boxes.map((x) => JSON.stringify((x.props && x.props.blobEdits) || []));
    for (const x of boxes) {
      const d = await fetch('/api/project/' + encodeURIComponent(S.name) + '/params', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: x }) }).then((r) => r.json()).catch(() => null);
      let list = ((x.props && x.props.blobEdits) || []).slice();
      for (const b of (d && d.blocks) || []) for (const f of b.fields || []) {
        const want = f.label === 'Starts low (low tide first)' ? low : f.label === 'Uses sun meter' ? follow : undefined;
        if (want === undefined) continue;
        list = list.filter((y) => !(y.sec === b.sec && y.part === b.part && +y.off === f.off));
        if (want !== null && want !== f.value) list.push({ sec: b.sec, part: b.part, off: f.off, type: f.type, old: f.old, value: want, blen: b.size });
      }
      (x.props ||= {}).blobEdits = list;
    }
    const after = boxes.map((x) => JSON.stringify(x.props.blobEdits));
    const put = (st) => { boxes.forEach((x, i) => { x.props.blobEdits = JSON.parse(st[i]); }); markDirty('json'); emit('entity-edited'); };
    put(after); pushUndo({ label, undo: () => put(before), redo: () => put(after) });
    log(label + ': ' + boxes.length + ' tide water box' + (boxes.length === 1 ? '' : 'es') + ' in this map', 'ok');
  };
  return h('div', {}, Object.assign(section('Tide'), { title: 'the whole map' }),
    // 2026-12-03: the start switch is bInitWaterLevelDown = 1 in every game water box (ponds too): the water starts as placed (high) and falls
    h('div', { class: 'row' }, button('High tide all day', () => setAll(1, 0, 'high tide all day'), 'mini primary'), button('Starts low, no tide', () => setAll(0, 0, 'starts low, no tide'), 'mini'),
      button('Like the game', () => setAll(null, null, 'tide like the game'), 'mini')),
    h('div', { class: 'hint' }, 'The game\'s tide (Serene Shores): every tide box starts at high tide (where it is placed) and falls by its distance (50 cm) when the day is half over. "Starts low, no tide" flips the start switch; not tested in the game. ' + boxes.length +
      ' tide water box' + (boxes.length === 1 ? '' : 'es') + ' in this map. Another map gets a tide by placing "Tide water" (Objects) where the water should rise and fall.'));
}
export function mainSettings(e, edit) {
  const root = h('div', {});
  if (e.category === 'Enemy' || !e.cls) return root;
  fetch('/api/project/' + encodeURIComponent(S.name) + '/params', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e }) }).then((r) => r.json()).then((d) => {
    const rows = [], seen = new Set();
    for (const b of d.blocks || []) for (const f of b.fields || []) {
      const nice = f.label === 'Pieces in the pile' && /Kinkai/.test(e.cls || '') ? 'Gold nugget pieces in the pile' : MAIN_FIELDS[f.label]; if (!nice || seen.has(f.label) || f.readonly) continue; seen.add(f.label);
      if (f.label === 'Sections to build' && /BridgeFlexible|WallFlexible/.test(e.cls)) continue;      // walls (S88): 'Height (sections)' under Connections      // clay bridges: "Length (sections)" under Connections also moves the path's far end
      const k = MAIN_SCALE[f.label] || 1;
      const cur = (f.edited ?? f.value) * (k !== 1 ? k : 1);
      const save = (v0) => {
        const v = k !== 1 ? +(v0 / k).toFixed(4) : v0;
        const list = ((e.props && e.props.blobEdits) || []).filter((x) => !(x.sec === b.sec && x.part === b.part && +x.off === f.off));
        if (v !== f.value) list.push({ sec: b.sec, part: b.part, off: f.off, type: f.type, old: f.old, value: v, blen: b.size });
        edit({ blobEdits: list }, nice.toLowerCase());
      };
      if (f.label === 'Which NPC (character id)') {        // user 2026-11-16: "no way to set which npc this is" - every character the game knows, by name
        const sel = h('select', { onchange: (ev) => save(ev.target.value) }, h('option', { value: cur }, String(cur)));
        fetch('/api/npc-ids').then((r) => r.json()).then((L) => { if (!Array.isArray(L)) return; const has = L.some((x) => x.id === cur);
          sel.replaceChildren(...(has ? [] : [h('option', { value: cur, selected: true }, cur + ' (game: own id)')]), ...L.map((x) => h('option', { value: x.id, selected: x.id === cur }, x.name + ' (' + x.kind + ', ' + x.id + ')'))); }).catch(() => {});
        rows.push(h('div', { class: 'row' + (f.edited != null ? ' changed' : '') }, h('label', {}, nice), sel, h('span', { class: 'muted small' }, ' game: ' + f.value)));
        continue;
      }
      const inp = f.choices ? h('select', { onchange: (ev) => save(+ev.target.value) }, Object.entries(f.choices).map(([k, v]) => h('option', { value: k, selected: +k === +cur }, v)))
        : f.bool ? h('input', { type: 'checkbox', checked: !!cur, onchange: (ev) => save(ev.target.checked ? 1 : 0) })
        : h('input', { type: 'number', step: k !== 1 ? '1' : f.type === 'f32' ? 'any' : '1', min: k !== 1 ? 0 : undefined, max: k !== 1 ? 100 : undefined, value: k !== 1 ? +cur.toFixed(1) : cur, style: { width: '90px' }, onchange: (ev) => save(f.type === 'f32' ? +ev.target.value : Math.round(+ev.target.value)) });
      rows.push(h('div', { class: 'row' + (f.edited != null ? ' changed' : '') }, h('label', {}, nice), h('span', { class: 'fwrap' }, inp, f.choices ? null : h('span', { class: 'muted small' }, ' game: ' + (k !== 1 ? niceNumber(+(f.value * k).toFixed(1)) + ' %' : niceNumber(f.value))))));
    }
    if (rows.length) root.replaceChildren(section('Main settings'), ...rows);
  }).catch(() => {});
  return root;
}

// a gate's length (wall units of 25 cm: AddWallNum, written into its settings at build): the drawn gate follows right away
export function gateLengthField(e, edit) {
  const root = h('div', {}, h('div', { class: 'row' }, h('label', {}, 'Length'), h('span', { class: 'muted' }, '…')));
  C.ents.gateLength(e).then((L) => {
    if (!L) { root.replaceChildren(); return; }
    const m = (n) => (n * 0.25).toFixed(2).replace(/0$/, '') + ' m';
    const out = h('span', { class: 'muted' }, m(L.n) + ' of wall');
    const inp = h('input', { type: 'number', min: 1, max: 30, step: 1, value: L.n, style: { width: 'calc(4ch + 34px)' }, onchange: () => {
      const v = Math.max(1, Math.min(30, Math.round(+inp.value || L.n0)));
      inp.value = v; out.textContent = m(v) + ' of wall';
      edit({ wallNum: v === L.n0 && C.ents.instParts && C.ents.instParts.get(e.id) ? undefined : v }, 'gate length');   // a game gate back to its own length: no change written
      const g = C.ents.proxies.get(e.id); if (g) { C.ents.remove(e.id); C.ents.add(e); C.ents.refreshPickables(); C.ents.refreshSelection(); }
    } });
    root.replaceChildren(h('div', { class: 'row', title: 'How long the wall is, in pieces of 25 cm (the game\'s own walls: 2 to 15). The pillars / end pieces move along.' }, h('label', {}, 'Length'), inp, h('span', { class: 'muted' }, '× 25 cm'), out),
      isEditMap() ? h('div', { class: 'hint keep' }, 'On a game map the Pikmin floor is pre-built for the old length: a longer wall may let Pikmin walk through the new part\'s spot, a shorter one leaves a blocked gap. Check with ▶ Test.') : null);
  });
  return root;
}
// "How far it chases": this enemy's territory radius in metres (its own saved data; the red ring follows). Simple-mode friendly.
export function territoryField(e, edit) {
  const root = h('div', { class: 'row' }, h('label', { title: 'How far from its spot this enemy notices and chases Pikmin (its territory). The red ring shows it.' }, 'How far it chases'), h('span', { class: 'muted' }, '…'));
  fetch('/api/project/' + encodeURIComponent(S.name) + '/params', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e }) }).then((r) => r.json()).then((d) => {
    const ai = (d.blocks || []).find((b) => b.sec === 'AI' && b.part === 'Static');
    const f = ai && ai.fields.find((x) => x.label === 'Territory radius');
    if (!f) { root.replaceChildren(); return; }
    const cur = f.edited ?? f.value;
    const inp = h('input', { type: 'number', min: 0.5, max: 60, step: 0.5, value: (cur / 100).toFixed(1), style: { width: '80px' }, onchange: () => {
      const v = Math.max(50, Math.min(6000, Math.round(+inp.value * 100)));
      const list = ((e.props && e.props.blobEdits) || []).filter((x) => !(x.sec === ai.sec && x.part === ai.part && +x.off === f.off));
      if (v !== f.value) list.push({ sec: ai.sec, part: ai.part, off: f.off, type: f.type, old: f.old, value: v, blen: ai.size });
      edit({ blobEdits: list }, 'how far it chases');
    } });
    root.replaceChildren(root.firstChild, h('span', { class: 'fwrap' }, inp, h('span', { class: 'muted small' }, ' m' + (cur !== f.value ? ' (game: ' + (f.value / 100).toFixed(1) + ' m)' : ''))));
  }).catch(() => root.replaceChildren());
  return root;
}

// ---------------------------------------------------------------- territory ring of the selected enemy (from its saved data, with your edits)
let terrRing = null;
export async function showTerritory() {
  if (terrRing) { C.vp.helpers.remove(terrRing); terrRing = null; }
  const e = S.selection.length === 1 && entityById(S.selection[0]);
  if (!e || e.category !== 'Enemy' || !S.name) return;
  let d;
  try { d = await fetch('/api/project/' + encodeURIComponent(S.name) + '/params', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e }) }).then((r) => r.json()); } catch (err) { return; }
  if (!d || !d.blocks || S.selection[0] !== e.id) return;
  const ai = d.blocks.find((b) => b.sec === 'AI' && b.part === 'Static'); if (!ai) return;
  const val = (label) => { const f = ai.fields.find((x) => x.label === label); return f ? (f.edited ?? f.value) : null; };
  const r = val('Territory radius'); if (!r || r <= 0) return;
  const cx = val('Territory centre X') || 0, cy = val('Territory centre Y') || 0;
  const pts = []; for (let k = 0; k <= 64; k++) { const a = (k / 64) * Math.PI * 2; pts.push(U2V(e.pos[0] + cx + Math.cos(a) * r, e.pos[1] + cy + Math.sin(a) * r, e.pos[2] + 15)); }
  // the chase range, easy to see (user 2026-10-21 "make the chase range more visible"): a see-through red area with a bright edge
  terrRing = new THREE.Group();
  const edge = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: '#ff5a44', depthTest: false, transparent: true, opacity: 0.95 }));
  const edge2 = edge.clone(); edge2.position.z = 6;
  const disc = new THREE.Mesh(new THREE.CircleGeometry(r, 64), new THREE.MeshBasicMaterial({ color: '#ff5a44', transparent: true, opacity: 0.16, depthTest: false, depthWrite: false, side: THREE.DoubleSide }));
  disc.position.copy(U2V(e.pos[0] + cx, e.pos[1] + cy, e.pos[2] + 12));
  terrRing.add(disc, edge, edge2); terrRing.traverse((o) => { o.renderOrder = 14; o.raycast = () => {}; }); C.vp.helpers.add(terrRing);
}
on('selection', () => showTerritory());
on('entity-edited', () => { clearTimeout(showTerritory._t); showTerritory._t = setTimeout(showTerritory, 400); });

// dragging path points / waypoint ends on the map (select tool)
let drag = null;
export function handleDown(ev) {
  const hit = C.vp.pick(ev, [C.ents.pathGroup]);
  const hd = hit && hit.object.userData.handle; if (!hd) return false;
  const e = hd.kind === 'path' ? entityById(hd.id) : null;
  const pts = hd.kind === 'path' ? ((e.props && e.props.path) || S.paths[hd.id].points).map((q) => q.slice()) : null;
  const ends = hd.kind === 'wp' ? S.project.navlinks.flatMap((l) => ['a', 'b'].filter((k) => SAME(l[k], hd.l[hd.end])).map((k) => ({ l, k }))) : null;   // the shared point
  if (hd.kind === 'gl') { drag = { hd, gl: true, moved: false, before: JSON.stringify(S.project.gameLinkEdits || []) }; C.vp.controls.enabled = false; return true; }
  drag = { hd, e, pts, ends, before: hd.kind === 'path' ? JSON.stringify(e.props.path || null) : JSON.stringify(S.project.navlinks) };
  C.vp.controls.enabled = false; return true;
}
export const isDragging = () => !!drag;
export function handleMove(p, ev) {
  if (!drag) return false;
  if (ev && ev.shiftKey && drag.hd.kind === 'path') {          // Shift: straight up / down (a platform point in the air), on an upright plane facing the camera
    const cur = drag.pts[drag.hd.i], P = U2V(cur[0], cur[1], cur[2]), cam = C.vp.camera.position;
    const n = new THREE.Vector3(cam.x - P.x, cam.y - P.y, 0); if (n.lengthSq() < 1) n.set(1, 0, 0); n.normalize();
    const hit = new THREE.Vector3();
    if (C.vp.ray(ev).intersectPlane(new THREE.Plane().setFromNormalAndCoplanarPoint(n, P), hit)) {
      drag.pts[drag.hd.i] = [cur[0], cur[1], +hit.z.toFixed(1)]; drag.e.props.path = drag.pts; C.ents.buildRoutes(); emit('entity-edited');
    }
    return true;
  }
  if (!p && ev) {                                   // no floor under the mouse: move on a flat plane at the point's height
    const cur = drag.hd.kind === 'path' ? drag.pts[drag.hd.i] : drag.hd.l[drag.hd.end];
    const hit = new THREE.Vector3();
    if (C.vp.ray(ev).intersectPlane(new THREE.Plane(new THREE.Vector3(0, 0, 1), -cur[2]), hit)) p = V2U(hit);
  }
  if (!p) return true;
  const q = p.map((v) => +v.toFixed(1));
  if (drag.gl) { const g = gameEditOf(drag.hd.l); g.off = false; g[drag.hd.end] = q.slice(); drag.moved = true; C.ents.buildRoutes(); return true; }
  if (drag.hd.kind === 'path') { drag.pts[drag.hd.i] = q; drag.e.props.path = drag.pts; } else { for (const x of drag.ends) x.l[x.k] = q.slice(); if (S.wp.sel) S.wp.sel = q.slice(); }
  C.ents.buildRoutes(); return true;
}
export function handleUp() {
  if (!drag) return false;
  const d = drag; drag = null; C.vp.controls.enabled = C.vp.mode === 'orbit';
  if (d.gl) {
    if (d.moved) { const after = JSON.stringify(S.project.gameLinkEdits); pushUndo({ label: 'move a game path', undo: () => { S.project.gameLinkEdits = JSON.parse(d.before); C.ents.buildRoutes(); markDirty('json'); }, redo: () => { S.project.gameLinkEdits = JSON.parse(after); C.ents.buildRoutes(); markDirty('json'); } }); markDirty('json'); }
    return true;
  }
  if (d.hd.kind === 'path') {
    // user 2026-12-05 "undo and redo dont work when they should undo or redo a path": a click on a point (no move) put an empty step on top (undo
    // seemed to do nothing) and its redo threw on a game path (JSON.parse(undefined)); now only a real move is a step, both ways safe
    const after = JSON.stringify(d.e.props.path || null), en = d.e;
    if (after === d.before) return true;
    const put = (v) => { en.props.path = JSON.parse(v) || undefined; C.ents.buildRoutes(); markDirty('json'); emit('entity-edited'); };
    pushUndo({ label: 'move path point', undo: () => put(d.before), redo: () => put(after) });
  } else {
    if (d.before === JSON.stringify(S.project.navlinks)) return true;                                // only selected, not moved
    wpUndo('move path point', d.before);
  }
  markDirty('json'); emit('entity-edited'); return true;
}

export async function logicCheckList() {
  const box = h('div', { class: 'checks' }, h('div', { class: 'muted' }, 'checking links…'));
  try {
    const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/logiccheck', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ proj: S.project }) }).then((x) => x.json());   // the project as it is now (also unsaved changes)
    const { fixProblem, FIX_LABEL } = await import('./connections.js');
    box.replaceChildren(...(Array.isArray(r) ? r : []).map((m) => h('div', { class: 'check-row lvl-' + (m.level === 'error' ? 'error' : m.level === 'warn' ? 'warn' : 'ok') },
      h('div', {}, (m.level === 'error' ? '✕ ' : m.level === 'warn' ? '' : '✓ ') + m.text),
      m.entity || m.fix ? h('div', { class: 'row' },
        m.entity ? button('Show me', () => fixProblem({ entity: m.entity, fix: 'select' }), 'mini') : null,
        m.fix && m.fix !== 'select' ? button(FIX_LABEL[m.fix] || 'Fix it', () => { document.querySelectorAll('#dialogs .dialog-back').forEach((d) => d.remove()); fixProblem(m); }, 'mini primary') : null) : null)));
    // S185 many objects with an editor-made switch id nothing uses (water boxes before S185): one row to fix them all
    const clr = (Array.isArray(r) ? r : []).filter((m) => m.fix === 'clear-switch' && m.entity);
    if (clr.length > 1) box.prepend(h('div', { class: 'check-row lvl-warn' }, h('div', {}, clr.length + ' objects (water boxes ...) got a switch id of their own from the editor by mistake and nothing uses it.'),
      h('div', { class: 'row' }, button('Make all ' + clr.length + ' work on their own', async () => { document.querySelectorAll('#dialogs .dialog-back').forEach((d) => d.remove()); const { clearSwitches } = await import('./connections.js'); await clearSwitches(clr.map((m) => m.entity)); }, 'mini primary'))));
    // S161 own levels: the two things the game needs that the link check does not see - a real ship (Base) and a closed edge
    if (!isEditMap() && S.terrain) {
      const close = () => document.querySelectorAll('#dialogs .dialog-back').forEach((d) => d.remove());
      const row = (lvl, text, label, fn) => h('div', { class: 'check-row lvl-' + lvl }, h('div', {}, (lvl === 'error' ? '✕ ' : '') + text), h('div', { class: 'row' }, button(label, () => { close(); fn(); }, 'mini primary')));
      const extra = [];
      if (!realWayOut(S.project.entities)) extra.push(row('error', 'No ship in the level: place a Base (the ship and its landing spot) - a Ship marker is only for the editor.', 'Place a base', addBase));
      const eo = C.edgeOpen ? C.edgeOpen() : null;
      if (eo && eo.open) extra.push(row('warn', 'About ' + eo.metres + ' m of the map\'s edge can be walked off.', 'Put a wall around', () => C.wallAroundMap()));
      // (the "can just walk around it" gate warning was removed 2026-12-05 at the user's request)
      box.prepend(...extra);
    }
  } catch (e) { box.replaceChildren(h('div', { class: 'muted' }, 'logic check failed: ' + e.message)); }
  return box;
}
