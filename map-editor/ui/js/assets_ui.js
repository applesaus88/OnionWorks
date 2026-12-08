// W5 asset browser (user 2026-10-26: "I think I want it to more easy build new maps with also including the assets. It feels clunky" - finding
// assets was the first clunky thing): every game prop and placeable object in one searchable place over the 3D view (B or Tools > Asset browser).
// Big pictures, a size next to a Captain (0.4 m) and a Pikmin (0.24 m, both measured from the game models), looks (beach, garden, forest ...),
// size classes, favourites, 'used in this map', and a turning 3D preview. Place puts it on the ground with clicks; Paint adds a prop to the brush.
import * as THREE from 'three';
import { S } from './state.js';
import { h, log } from './util.js';
import * as V1 from './v1.js';
import { propPicture, placeProp, terra, refreshTerrainPanel } from './terrain_ui.js';
import * as FAV from './favorites.js';

const CAPTAIN = 0.4, PIKMIN = 0.24;                           // m: SK_chr_Npc_Louie_00 0.41 m, SK_chr_Pikmin_Red_00 0.24 m (cache/glb)
const LOOKS = [['all', 'All looks'], ['beach', 'Beach'], ['garden', 'Garden'], ['forest', 'Forest'], ['backyard', 'Backyard'], ['playground', 'Playground'], ['house', 'House'], ['cave', 'Cave']];
const SIZES = [['all', 'Any size', 0, 1e9], ['tiny', 'Tiny < 0.5 m', 0, 0.5], ['small', 'Small 0.5 - 2 m', 0.5, 2], ['medium', 'Medium 2 - 6 m', 2, 6], ['big', 'Big > 6 m', 6, 1e9]];
// words people search for -> words in the game's names
const SYN = { rock: 'rock|stone|boulder|pebble|crag', stone: 'rock|stone|boulder|pebble', plant: 'plant|grass|weed|fern|foliage|leaf|moss|clover|bush', grass: 'grass|weed|foliage|clover|katabami|yomogi',
  tree: 'tree|stump|root|log|branch|trunk', wood: 'wood|log|branch|stump|plank|board|drift', fence: 'fence|picket', flower: 'flower|tulip|tanpopo|begonia|sakura|blossom|daisy|hinagiku|fuurosou|gennoshoko|nirinsou|shibazakura',
  shell: 'shell|coral', junk: 'can|bottle|pipe|cone|tile|toy|colander|heel', toy: 'toy|tire|puzzle|block|athletic', brick: 'brick|block', wall: 'wall|brick|fence|block', pot: 'pot|planter|pail|bucket' };
const MAX_TILES = 240;

let C = null, panel = null, all = null;
const st = () => (S.assets ||= { q: '', kind: 'props', look: 'all', size: 'all', group: 'all', fav: false, used: false, sel: null });
// one favourites store for the whole editor (favorites.js, same key): the library's Favourites lists, the Inspector star and this browser agree
function favSet() { return FAV.allIds(); }
function toggleFav(id) { const x = (all && Object.values(all).flat().find((y) => y.id === id)) || null; FAV.toggleFav(id, x && x.label); }

export function initAssets(ctx) { C = ctx; }
export const assetsOpen = () => !!panel && panel.style.display !== 'none';
export async function assetBrowser(show = true) {
  if (!S.project) { log('open a map first', 'warn'); return; }
  if (!panel) { panel = h('div', { id: 'assetbrowser', onkeydown: (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); assetBrowser(false); } } }); document.getElementById('viewport').append(panel); }      // Esc also while typing in the search
  if (!show) { panel.style.display = 'none'; stopPreview(); return; }
  panel.style.display = '';
  if (!all) { panel.replaceChildren(h('div', { class: 'muted' }, 'loading the game\'s props ...')); await load(); }
  draw();
}
async function load() {
  let props = [];
  try { props = (await (await fetch('/api/assets')).json()).items || []; } catch (e) { props = []; }
  all = { props: props.map((p) => ({ id: p.pkg, kind: 'props', label: p.label, name: p.name, cat: p.cat, look: p.look, w: p.w, d: p.d, h: p.h, off: p.off, pose: p.pose, sets: p.sets || [], pkg: p.pkg, mesh: p.pkg })),
    objects: V1.LIB.items.filter((i) => !i.noPlace).map((i) => ({ id: i.cls, kind: 'objects', label: i.name, name: i.short || '', cat: i.category, group: i.group || i.category, it: i, mesh: (i.model && i.model.mesh) || i.mesh || null, sets: [] })) };
}
// the filtered list
export function filtered(a = st()) {
  const list = all ? all[a.kind] : [];
  const used = a.used ? usedCounts() : null, f = favSet();
  const words = a.q.trim().toLowerCase().split(/\s+/).filter(Boolean).map((w) => new RegExp(SYN[w] || SYN[w.replace(/s$/, '')] || w.replace(/[^a-z0-9 ]/g, ''), 'i'));
  const [, , lo, hi] = SIZES.find((x) => x[0] === a.size) || SIZES[0];
  return list.filter((x) => (!a.fav || f.has(x.id)) && (!used || used.has(x.id))
    && (a.kind !== 'props' || a.look === 'all' || x.look === a.look)
    && (a.kind !== 'objects' || a.group === 'all' || x.group === a.group)
    && (a.size === 'all' || (x.w != null && Math.max(x.w, x.d || 0) >= lo && Math.max(x.w, x.d || 0) < hi))
    && words.every((rx) => rx.test(x.label) || rx.test(x.name) || rx.test(x.cat || '') || rx.test(x.look || '') || rx.test(x.group || '') || x.sets.some((s) => rx.test(s))));
}
function usedCounts() {
  const m = new Map();
  for (const e of S.project.entities) { const k = e.kind === 'prop' ? e.meshPkg : e.cls; if (k) m.set(k, (m.get(k) || 0) + 1); }
  return m;
}
// a tiny picture of the size: the thing's box next to a Captain (blue) and a Pikmin (green), at the same scale
export function sizeRef(w, hh) {
  if (w == null) return h('span', { class: 'muted small' }, '');
  const s = Math.min(26 / Math.max(hh || 0.1, CAPTAIN), 46 / (w + 0.35)), px = (m) => Math.max(1, m * s);
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'); svg.setAttribute('width', 64); svg.setAttribute('height', 30); svg.setAttribute('class', 'sizeref');
  const rect = (x, y, ww, hh2, c) => { const r = document.createElementNS(ns, 'rect'); Object.entries({ x, y, width: ww, height: hh2, fill: c, rx: 1 }).forEach(([k, v]) => r.setAttribute(k, v)); svg.append(r); };
  const base = 29;
  rect(2, base - px(CAPTAIN), px(0.18), px(CAPTAIN), '#5a8fe0'); rect(4 + px(0.18), base - px(PIKMIN), px(0.09), px(PIKMIN), '#6fbf5a');
  rect(8 + px(0.27), base - px(hh || 0.1), px(w), px(hh || 0.1), '#b8a68a');
  const t = document.createElementNS(ns, 'title'); t.textContent = 'Its size next to a Captain (blue, 0.4 m) and a Pikmin (green, 0.24 m)'; svg.append(t);
  return svg;
}
const m = (v) => (v < 1 ? v.toFixed(2) : v < 10 ? v.toFixed(1) : v.toFixed(0)) + ' m';
export const sizeText = (x) => (x.w == null ? '' : m(Math.max(x.w, x.d || 0)) + ' wide, ' + m(x.h || 0) + ' high (' + (x.h < CAPTAIN ? 'lower than a Captain' : Math.round(x.h / CAPTAIN) + ' Captains high') + ')');

function draw() {
  const a = st(), list = filtered(a), used = usedCounts(), f = favSet();
  const chip = (on, label, fn, tip) => h('span', { class: 'chip' + (on ? ' active' : ''), title: tip || '', onclick: () => { fn(); draw(); } }, label);
  const search = h('input', { type: 'text', class: 'ab-search', placeholder: 'search: rock, palm, fence, shell, toy, brick ...', value: a.q, oninput: (e) => { a.q = e.target.value; clearTimeout(draw.t); draw.t = setTimeout(() => { draw(); const s = panel.querySelector('.ab-search'); s.focus(); s.setSelectionRange(s.value.length, s.value.length); }, 180); } });
  const groups = a.kind === 'objects' ? ['all', ...new Set(all.objects.map((x) => x.group))] : [];
  const grid = h('div', { class: 'ab-grid' }, list.slice(0, MAX_TILES).map((x) => h('div', { class: 'ab-tile' + (a.sel === x.id ? ' on' : ''), title: x.label + (x.sets.length ? ' - in the sets: ' + x.sets.join(', ') : ''), onclick: () => { a.sel = x.id; draw(); }, ondblclick: () => place(x) },
    x.kind === 'props' ? propPicture(x.pkg, 96) : V1.picture(x.it, 96),
    h('span', { class: 'ab-name' }, x.label),
    h('div', { class: 'ab-size' }, sizeRef(x.w, x.h), h('span', { class: 'muted small' }, x.w != null ? m(Math.max(x.w, x.d || 0)) : x.cat)),
    used.get(x.id) ? h('span', { class: 'ab-used', title: 'used in this map' }, '×' + used.get(x.id)) : null,
    f.has(x.id) ? h('span', { class: 'ab-fav' }, '★') : null)));
  const sel = list.find((x) => x.id === a.sel) || (all[a.kind] || []).find((x) => x.id === a.sel);
  panel.replaceChildren(
    h('div', { class: 'ab-head' }, h('b', {}, 'Assets'), search, h('span', { class: 'muted small' }, list.length + (list.length > MAX_TILES ? ' (first ' + MAX_TILES + ' shown)' : '')), h('button', { class: 'mini', title: 'Close (B or Esc)', onclick: () => assetBrowser(false) }, '×')),
    h('div', { class: 'ab-filters' },
      chip(a.kind === 'props', 'Props (' + all.props.length + ')', () => (a.kind = 'props'), 'Scenery: rocks, plants, wood, shells, junk, toys, bricks'), chip(a.kind === 'objects', 'Objects (' + all.objects.length + ')', () => (a.kind = 'objects'), 'Treasures, enemies, gates, bridges, bases ...'),
      h('span', { class: 'ab-sep' }),
      ...(a.kind === 'props' ? LOOKS.map(([k, l]) => chip(a.look === k, l, () => (a.look = k))) : groups.map((g) => chip(a.group === g, g === 'all' ? 'All kinds' : g, () => (a.group = g)))),
      h('span', { class: 'ab-sep' }),
      ...(a.kind === 'props' ? SIZES.map(([k, l]) => chip(a.size === k, l, () => (a.size = k))) : []),
      chip(a.fav, '★ Favourites', () => (a.fav = !a.fav)), chip(a.used, 'Used in this map', () => (a.used = !a.used))),
    h('div', { class: 'ab-main' }, grid, details(sel)));
  if (sel && sel.mesh) startPreview(sel); else stopPreview();
}
function details(x) {
  if (!x) return h('div', { class: 'ab-side muted' }, 'Click a picture to see it turn in 3D. Double-click places it.');
  const f = favSet();
  return h('div', { class: 'ab-side' },
    h('div', { class: 'ab-view' }, x.mesh ? null : h('div', { class: 'muted' }, 'no 3D model')),
    h('b', {}, x.label), h('div', { class: 'muted small' }, x.name),
    x.w != null ? h('div', {}, sizeText(x)) : null,
    h('div', { class: 'muted small' }, x.kind === 'props' ? (x.cat + ' · ' + x.look + (x.off ? ' · built in place in its level (the editor puts its mesh where you click)' : '')) : x.group),
    x.sets.length ? h('div', { class: 'small' }, 'In the scenery sets: ' + x.sets.join(', ')) : null,
    h('div', { class: 'muted small ab-legend' }, 'Blue = a Captain (0.4 m), green = a Pikmin (0.24 m)'),
    h('div', { class: 'row' }, h('button', { class: 'mini primary', title: 'Click the ground to place it (as often as you like, Esc stops)', onclick: () => place(x) }, 'Place'),
      x.kind === 'props' ? h('button', { class: 'mini', title: 'Add it to the Props brush (Terrain > Props) and paint with it', onclick: () => paint(x) }, 'Paint with the brush') : null,
      h('button', { class: 'mini', onclick: () => { toggleFav(x.id); draw(); } }, f.has(x.id) ? '★ Favourite' : '☆ Favourite')));
}
// Place: an object goes to the Place tool; a prop is put down with each click (its mesh where you click)
export function place(x) {
  assetBrowser(false);
  if (x.kind === 'objects') { S.placeClass = x.id; C.setTool('place'); log('click the ground to place ' + x.label + ' (B opens the assets again)'); return; }
  const pick = { pkg: x.pkg, name: x.label, pose: x.pose || null, off: x.off || null, wm: Math.max(x.w || 0, x.d || 0) };
  const arm = () => { S.pickMove = null; S.pickPoint = (p) => { placeProp(pick, p[0], p[1]); arm(); }; S.pickEnter = null; };
  arm(); const el = document.getElementById('toolhint'); if (el) el.textContent = 'Click to place ' + x.label + ' · Esc = stop · B = the assets';
  log('click the ground to place ' + x.label + ' (as often as you like, Esc stops)');
}
function paint(x) {
  const T = terra(); if (T.set) { T.set = null; T.picks = []; }
  if (!T.picks.some((p) => p.pkg === x.pkg)) T.picks.push({ pkg: x.pkg, name: x.label, pose: x.pose || null, wm: Math.max(x.w || 0, x.d || 0), off: x.off || null });
  T.mode = 'props'; T.erase = false; assetBrowser(false); C.setTool('terrain'); refreshTerrainPanel();
  log(x.label + ' added to the Props brush (' + T.picks.length + ' picked) - drag on the ground to paint');
}

// ---------------------------------------------------------------- the turning 3D preview, with a Captain and a Pikmin to compare
let pr = null;
function startPreview(x) {
  const host = panel.querySelector('.ab-view'); if (!host) return;
  if (!pr) {
    const r = new THREE.WebGLRenderer({ antialias: true, alpha: true }); r.setSize(240, 190); r.setClearColor(0x000000, 0);
    const scene = new THREE.Scene(); scene.add(new THREE.HemisphereLight(0xffffff, 0x445566, 1.6)); const sun = new THREE.DirectionalLight(0xffffff, 1.4); sun.position.set(-1, -2, 3); scene.add(sun);
    const cam = new THREE.PerspectiveCamera(30, 240 / 190, 1, 1e6); cam.up.set(0, 0, 1);
    const fig = (hh, rad, c) => { const g = new THREE.Mesh(new THREE.CapsuleGeometry(rad, Math.max(1, hh - rad * 2), 4, 10), new THREE.MeshLambertMaterial({ color: c })); g.rotation.x = Math.PI / 2; g.position.z = hh / 2; return g; };
    const ref = new THREE.Group(); const cap = fig(CAPTAIN * 100, 9, 0x5a8fe0), pik = fig(PIKMIN * 100, 4.5, 0x6fbf5a); pik.position.x = 22; ref.add(cap, pik); scene.add(ref);
    pr = { r, scene, cam, ref, holder: null, id: null, raf: 0, t: 0 };
  }
  host.replaceChildren(pr.r.domElement);
  if (pr.id !== x.id) {
    pr.id = x.id; if (pr.holder) pr.scene.remove(pr.holder);
    const holder = new THREE.Group(); pr.holder = holder; pr.box = null;
    C.ents._loadMeshInto({ id: '__ab', kind: 'prop', meshPkg: x.mesh }, holder).then(() => {
      if (pr.holder !== holder) return;
      holder.updateMatrixWorld(true); const b = new THREE.Box3().setFromObject(holder); if (b.isEmpty()) return;
      const c = b.getCenter(new THREE.Vector3()); holder.position.set(-c.x, -c.y, -b.min.z); pr.scene.add(holder); holder.updateMatrixWorld(true);
      const bb = new THREE.Box3().setFromObject(holder); pr.ref.position.set(bb.min.x - 40, bb.min.y - 10, 0);
      pr.box = bb.union(new THREE.Box3().setFromObject(pr.ref));
    }).catch(() => {});
  }
  if (!pr.raf) { const tick = () => { pr.raf = requestAnimationFrame(tick); if (!assetsOpen()) return stopPreview(); render(); }; pr.raf = requestAnimationFrame(tick); }
}
function render() {
  if (!pr || !pr.box) { pr && pr.r.render(pr.scene, pr.cam); return; }
  pr.t += 0.008; const s = pr.box.getBoundingSphere(new THREE.Sphere()), c = s.center, d = Math.max(s.radius, 30) / Math.sin(THREE.MathUtils.degToRad(15)) * 1.05;
  pr.cam.position.set(c.x + Math.cos(pr.t) * d * 0.8, c.y + Math.sin(pr.t) * d * 0.8, c.z + d * 0.5); pr.cam.lookAt(c); pr.cam.near = d / 50; pr.cam.far = d * 4; pr.cam.updateProjectionMatrix();
  pr.r.render(pr.scene, pr.cam);
}
function stopPreview() { if (pr && pr.raf) { cancelAnimationFrame(pr.raf); pr.raf = 0; } }
