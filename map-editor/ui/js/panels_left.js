// Left side: Outliner, Catalog, Game maps
import { loadPart, endParts } from './loadbar.js';
import * as THREE from 'three';
import { S, on, emit, entityById, setSelection, markDirty, customCatalog, catalogEntry } from './state.js';
import { api } from './api.js';
import { h, log, button, section, checkbox, slider, select, dialog, confirmBox, add } from './util.js';
import { CAT_STYLE, VOLUME_STYLE } from './entities.js';
import * as VU from './volumes_ui.js';
import { U2V } from './viewport.js';
import * as V1 from './v1.js';
import * as GS from './gsculpt.js';          // Nintendo ground made moldable: the saved changes go on each ground model as it loads
import { WATER_GEO } from './entities.js';
import { buildPanel as caveTilesPanel, buildDecorPanel, isBuilder, roomsShown } from './cavetiles.js';

let C = null;   // context {vp, tv, ents, setTool}
export function initLeft(ctx) {
  C = ctx;
  const tabs = { Objects: V1.buildObjects, 'Cave tiles': caveTilesPanel, Decorations: buildDecorPanel, Outliner: buildOutliner, 'Game maps': buildMaps };      // 2026-11-17 Decorations (cavetiles.js buildDecorPanel)      // 2026-11-17 Cave tiles (cavetiles.js)      // Props / Modules went with the terrain maker (2026-10-21)
  const tabsEl = document.getElementById('lefttabs'), body = document.getElementById('leftbody');
  // user 2026-12-07: "only have the decorations tab shown when decorations mode is selected and have objects tab shown when in the other
  // modes" - decorations mode = the Decorations tool ('pieces'), and placing a decoration picked in that tab (cave tiles tool 'tiles',
  // which keeps the mode it was started from)
  let deco = S.tool === 'pieces';
  const home = () => (deco ? 'Decorations' : 'Objects');
  let cur = home();
  C.leftCur = () => cur;
  // user 2026-11-30: the modular cave pieces (Cave tiles tab) only in a cave-generation level (Cave builder / random cave)
  const shown = () => Object.keys(tabs).filter((t) => (t !== 'Cave tiles' || isBuilder() || roomsShown())      // + any cave level after its Terrain button (2026-12-06)
    && (t !== 'Decorations' || deco) && (t !== 'Objects' || !deco));
  const show = (name) => {
    if (!S.project) { cur = home(); tabsEl.innerHTML = ''; body.replaceChildren(); return; }
    // asked for the tab of the other mode (an "Open Decorations" button, a "Pick one" treasure link): switch the mode, its tool-changed shows it
    if (name === 'Decorations' && !deco && C.setTool) { C.setTool('pieces'); if (deco) return show(name); }
    if (name === 'Objects' && deco && C.setTool) { C.setTool('select'); if (!deco) return show(name); }
    if (!shown().includes(name)) name = home();
    cur = name; tabsEl.innerHTML = '';
    for (const t of shown()) tabsEl.append(h('span', { class: 'tab' + (t === cur ? ' active' : '') + (['Props', 'Game maps'].includes(t) ? ' adv' : ''), onclick: () => show(t) }, t));
    body.innerHTML = ''; body.append(tabs[name]());
  };
  show(home());
  on('tool-changed', (t) => {
    const d = t === 'pieces' ? true : t === 'tiles' ? deco : false;
    if (d === deco) return;
    deco = d;
    show(d ? 'Decorations' : (cur === 'Decorations' ? 'Objects' : cur));
  });
  on('entities-changed', () => { if (cur === 'Outliner') show('Outliner'); });
  on('selection', () => { if (cur === 'Outliner') markSelected(); });
  on('project-opened', () => show(cur));
  on('catalog-loaded', () => { if (cur === 'Objects') show('Objects'); });
  on('maps-loaded', () => { if (cur === 'Game maps') show('Game maps'); });
  on('meshes-changed', () => { if (cur === 'Outliner') show('Outliner'); });
  C.showLeft = show;
}

function markSelected() { document.querySelectorAll('#leftbody .item[data-id]').forEach((el) => el.classList.toggle('sel', S.selection.includes(el.dataset.id))); }

// ---------------------------------------------------------------- Outliner
let outFilter = '', outCat = '';
const outFolded = new Map();          // S104: group name -> folded (big groups start folded)
let outSort = (() => { try { return localStorage.getItem('p4me.outsort') || 'family'; } catch (e) { return 'family'; } })();
const kindOf = (name) => String(name || '').replace(/\s*\(.*$/, '').replace(/\s+\d+(\s*cm)?$/i, '').trim();
function buildOutliner() {
  const root = h('div', {});
  if (!S.project) return h('div', { class: 'muted' }, 'Open or create a project (File menu).');
  const search = h('input', { type: 'text', placeholder: 'search…', value: outFilter, oninput: (e) => { outFilter = e.target.value; list.replaceChildren(...rows()); } });
  const grp = (e) => (e.marker ? 'Markers' : e.kind === 'mesh' || e.kind === 'prop' ? 'Meshes' : e.kind === 'module' ? 'Cave pieces' : (V1.libItem(e.cls) || {}).group || e.category || 'Other');
  const cats = [...new Set(S.project.entities.map(grp))].sort();
  // the same two dropdowns as the object library (user 2026-10-19): which kind of object, and in which order
  const n = (c) => S.project.entities.filter((e) => grp(e) === c).length;
  if (outCat && !cats.includes(outCat)) outCat = '';
  const chips = h('div', { class: 'libpick' },
    h('select', { class: 'libgroup', onchange: (e) => { outCat = e.target.value; list.replaceChildren(...rows()); } },
      h('option', { value: '', selected: !outCat }, 'Everything  (' + S.project.entities.length + ')'), ...cats.map((c) => h('option', { value: c, selected: c === outCat }, c + '  (' + n(c) + ')'))),
    h('select', { class: 'libsort', onchange: (e) => { outSort = e.target.value; try { localStorage.setItem('p4me.outsort', outSort); } catch (x) { /* not kept */ } list.replaceChildren(...rows()); } },
      [['family', 'By family / kind'], ['group', 'By group'], ['az', 'A to Z'], ['map', 'As in the map file']].map(([v, l]) => h('option', { value: v, selected: v === outSort }, l))));
  const rows = () => {
    const f = outFilter.toLowerCase();
    let L = S.project.entities.filter((e) => {
      const cat = grp(e);
      return (!outCat || outCat === cat) && (!f || (V1.niceName(e) + ' ' + e.name + ' ' + (e.marker || '') + ' ' + cat).toLowerCase().includes(f));
    }).slice(0, 600);
    const byName = (a, b) => V1.niceName(a).localeCompare(V1.niceName(b), 'en', { sensitivity: 'base', numeric: true });
    if (outSort === 'map') return L.map(row);
    L = L.slice().sort(byName);
    if (outSort === 'az') return L.map(row);
    // by family: creatures by their Piklopedia family, the rest by kind (all gates together); outside one category the category comes first
    const famOf = (e) => { const it = e.cls ? V1.libItem(e.cls) : null; if (outSort === 'group') return e.group ? 'Group: ' + e.group : '(no group) ' + grp(e);      // W2
      if (e.props && e.props.splitFrom) return (outCat ? '' : grp(e) + ' · ') + String(e.name || 'model').replace(/\s+\d+$/, '') + ' - pieces';
      return (outCat ? '' : grp(e) + ' · ') + ((it && it.family) ? it.family + ' family' : kindOf(V1.niceName(e))); };
    const groups = new Map();
    for (const e of L) { const k = famOf(e); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(e); }
    const out = [];
    for (const k of [...groups.keys()].sort()) {
      const g = groups.get(k), folded = outFolded.has(k) ? outFolded.get(k) : (g.length > 40 && !f);
      out.push(h('div', { class: 'famhead fold', title: 'click to ' + (folded ? 'open' : 'fold') + ' this group', onclick: () => { outFolded.set(k, !folded); list.replaceChildren(...rows()); } },
        (folded ? '▸ ' : '▾ ') + k, h('span', { class: 'muted' }, ' ' + g.length),
        h('a', { href: '#', class: 'famsel', title: 'select all ' + g.length, onclick: (ev) => { ev.preventDefault(); ev.stopPropagation(); setSelection(g.filter((e) => !C.ents.locked.has(e.id)).map((e) => e.id)); } }, 'select all'),
        h('a', { href: '#', class: 'famsel', title: 'hide / show all ' + g.length, onclick: (ev) => { ev.preventDefault(); ev.stopPropagation(); const hide = !g.every((e) => C.ents.hidden.has(e.id)); g.forEach((e) => C.ents.setHidden(e.id, hide)); list.replaceChildren(...rows()); } }, g.every((e) => C.ents.hidden.has(e.id)) ? 'show' : 'hide')));      // W2
      if (!folded) out.push(...g.map(row));
    }
    return out;
  };
  const row = (e) => {
      const st = C.ents.styleOf(e);
      const eye = h('span', { title: 'show/hide', style: { cursor: 'pointer', opacity: C.ents.hidden.has(e.id) ? 0.3 : 1, fontSize: '11px' }, onclick: (ev) => { ev.stopPropagation(); C.ents.setHidden(e.id, !C.ents.hidden.has(e.id)); ev.currentTarget.style.opacity = C.ents.hidden.has(e.id) ? 0.3 : 1; } }, 'show');
      const lock = h('span', { title: 'lock', style: { cursor: 'pointer', opacity: C.ents.locked.has(e.id) ? 1 : 0.3 }, onclick: (ev) => { ev.stopPropagation(); C.ents.locked.has(e.id) ? C.ents.locked.delete(e.id) : C.ents.locked.add(e.id); ev.currentTarget.style.opacity = C.ents.locked.has(e.id) ? 1 : 0.3; } }, 'lock');
      return h('div', { class: 'item' + (S.selection.includes(e.id) ? ' sel' : ''), 'data-id': e.id, onclick: (ev) => selectClick(e.id, ev), ondblclick: () => focusEntity(e.id) },
        e.cls && V1.findItem(e.cls) ? V1.picture(V1.findItem(e.cls), 22) : h('span', { class: 'dot', style: { background: st.c } }), h('span', { class: 'nm' }, V1.niceName(e)), h('span', { class: 'sub' }, (e.props && e.props.num > 1 ? '×' + e.props.num + ' ' : '') + ((e.props && e.props.activity === 'EActivityTime::Nighttime') ? '' + ((e.props.birthCond || []).length ? (e.props.nightMission ?? 0) + 1 : '') : '')), eye, lock);
  };
  const list = h('div', {}, rows());
  const vols = S.project.volumes.length || S.project.routes.length || S.project.navlinks.length ? h('div', {}, section('Volumes / routes / links'),
    S.project.volumes.map((v) => h('div', { class: 'item' + (S.volSel === v.id ? ' sel' : ''), title: 'Click: pick this box (move / turn / size it). Double-click: go to it.', onclick: (ev) => { if (!ev.target.closest('button')) VU.selectVolume(v.id); }, ondblclick: () => { const g = C.ents.volGroup.children.find((x) => x.userData.volumeId === v.id); if (g) C.vp.focusOn(new THREE.Box3().setFromObject(g)); } },   // S154
      h('span', { class: 'dot', style: { background: VOLUME_STYLE[v.type] || '#fff' } }), VU.volName(v), button('✕', () => VU.deleteVolume(v.id), 'mini'))),
    S.project.routes.map((r) => h('div', { class: 'item' }, '' + r.type + ' route (' + r.points.length + ' pts)', button('✕', () => { S.project.routes = S.project.routes.filter((x) => x !== r); C.ents.buildRoutes(); markDirty('json'); emit('entities-changed'); }, 'mini'))),
    S.project.navlinks.map((l) => h('div', { class: 'item' }, '⇄ nav link ' + l.type, button('✕', () => { S.project.navlinks = S.project.navlinks.filter((x) => x !== l); C.ents.buildRoutes(); markDirty('json'); emit('entities-changed'); }, 'mini')))) : null;
  const own = S.project.meshes.filter((m) => !m.piece);           // S101: pieces of a split model are objects on the map, not models to place
  const meshes = own.length ? h('div', {}, section('Imported meshes'), own.map((m) => h('div', { class: 'item', title: m.tris + ' triangles' }, '▣ ' + m.name, h('span', { class: 'sub' }, m.verts + ' v'), button('place', () => placeMesh(m), 'mini')))) : null;
  add(root, h('div', { class: 'row' }, search), chips, h('div', { class: 'hint' }, S.project.entities.length + ' objects. Click = select, ⇧/⌘-click = add, double-click = focus.'), list, V1.waypointList(), vols, meshes);
  return root;
}
function selectClick(id, ev) {
  if (C.ents.locked.has(id)) return;
  if (ev.shiftKey || ev.metaKey || ev.ctrlKey) setSelection(S.selection.includes(id) ? S.selection.filter((x) => x !== id) : [...S.selection, id]); else setSelection([id]);
}
export function focusEntity(id) { const g = C.ents.proxies.get(id); if (g) C.vp.focusOn(new THREE.Box3().setFromObject(g)); }
function placeMesh(m) {
  const t = C.vp.controls.target; const x = t.x, y = -t.y;
  const e = C.ents.newEntity({ kind: 'mesh', meshId: m.id, name: m.name, category: 'Mesh', pos: [x, y, C.ents.groundZ(x, y)], props: { collision: 'complex', terrainTag: 'Stone', notes: '' } });
  C.ents.addEntities([e], 'place mesh'); setSelection([e.id]);
}

// ---------------------------------------------------------------- Catalog
let catCat = 'Treasure', catFilter = '';
function buildCatalog() {
  const root = h('div', {});
  if (!S.catalog.length) return h('div', { class: 'muted' }, 'Loading the game\'s entity list…');
  const cats = [...new Set(S.catalog.map((c) => c.category))];
  const search = h('input', { type: 'text', placeholder: 'search ' + S.catalog.length + ' entity types…', value: catFilter, oninput: (e) => { catFilter = e.target.value; list.replaceChildren(...rows()); } });
  const chips = h('div', { class: 'chips' }, cats.map((c) => h('span', { class: 'chip' + (c === catCat ? ' active' : ''), onclick: () => { catCat = c; C.showLeft('Catalog'); } }, c)));
  const rows = () => {
    const f = catFilter.toLowerCase();
    return customCatalog().concat(S.catalog).filter((c) => (f ? c.name.toLowerCase().includes(f) || c.cls.toLowerCase().includes(f) : c.category === catCat)).slice(0, 400).map((c) => {
      const st = CAT_STYLE[c.category] || CAT_STYLE.Other;
      return h('div', { class: 'item' + (S.placeClass === c.cls ? ' sel' : ''), title: c.cls + '\nused in ' + c.maps.length + '+ maps', onclick: () => { S.placeClass = c.cls; emit('place-class', c); C.setTool('place'); C.showLeft('Catalog'); }, ondblclick: () => placeAtView(c) },
        h('span', { class: 'dot', style: { background: st.c } }), c.name, h('span', { class: 'sub' }, c.custom ? 'yours' : '×' + c.count));
    });
  };
  const list = h('div', {}, rows());
  add(root, h('div', { class: 'row' }, search), chips, h('div', { class: 'hint' }, 'Click a type, then click the terrain to place it. Double-click places it at the view centre. Every type is cloned from a real game entry so its parameters stay valid.'), list);
  return root;
}
export function placeAtView(c) {
  if (!S.project) return;
  const t = C.vp.controls.target; const x = t.x, y = -t.y;
  C.ents.addEntities([makeFromCatalog(c, x, y)], 'place ' + c.name);
}
export function makeFromCatalog(c, x, y) {
  const props = { num: 1, radius: 300, activity: 'EActivityTime::Allday', rebirth: 'ERebirthType::NoRebirth', birthCond: [], notes: '', _needLift: true, ...(c.category === 'Enemy' ? { drops: [] } : {}) };      // _needLift: raised to rest on the ground once its model is known; a new enemy drops nothing
  const e = C.ents.newEntity({ cls: c.cls, name: c.name, category: c.category, pos: [x, y, C.ents.groundZ(x, y)], yaw: 0, props });
  return e;
}

// ---------------------------------------------------------------- Game maps
// (user 2026-10-19) no more loading a map over the open one or porting its objects / geometry into it: a click picks a map, a double-click opens it
// INSTEAD of the open one (in the open hack). The geometry buttons work on the map that is open.
let mapKind = 'cave', mapPicked = null;
const KIND_NAMES = { area: 'Overworld areas', cave: 'Cave floors', ddb: 'Dandori Battle arenas', special: 'Special (ending, Piklopedia, character creator)' };
function openMap(m) { if (m) V1.openGameMapDialog(m.id); }
function buildMaps() {
  const root = h('div', {});
  if (!S.maps.length) return h('div', { class: 'muted' }, 'Loading maps…');
  const kinds = [...new Set(S.maps.map((m) => m.kind))];
  const kindSel = h('select', { class: 'libgroup', onchange: (e) => { mapKind = e.target.value; mapPicked = null; C.showLeft('Game maps'); } },
    kinds.map((k) => h('option', { value: k, selected: k === mapKind }, (KIND_NAMES[k] || k) + '  (' + S.maps.filter((m) => m.kind === k).length + ')')));
  const list = S.maps.filter((m) => m.kind === mapKind).sort((a, b) => V1.mapName(a.id).localeCompare(V1.mapName(b.id), 'en', { numeric: true }));
  const rows = list.map((m) => h('div', { class: 'item gm-row' + (mapPicked === m.id ? ' sel' : '') + (S.project && S.project.baseMap === m.id ? ' cur' : ''), title: m.id + '\nDouble-click: open this map',
    onclick: (ev) => { mapPicked = m.id; ev.currentTarget.parentElement.querySelectorAll('.gm-row.sel').forEach((x) => x.classList.remove('sel')); ev.currentTarget.classList.add('sel'); pickedCard.replaceChildren(...picked()); },
    ondblclick: () => openMap(m) }, V1.mapName(m.id), h('span', { class: 'sub' }, m.name + (S.project && S.project.baseMap === m.id ? ' · open now' : ''))));
  const picked = () => { const m = S.maps.find((x) => x.id === mapPicked); return m ? [h('b', {}, V1.mapName(m.id)), h('div', { class: 'row' }, button('Open this map', () => openMap(m), 'primary'))] : []; };
  const pickedCard = h('div', { class: 'card gm-picked' }, ...picked());
  const base = S.project && S.project.baseMap;
  add(root, h('div', { class: 'libpick' }, kindSel),
    h('div', { class: 'hint' }, 'Double-click a map to open it (it takes the place of the map you have open; your work is saved first). It joins your mod.'),
    pickedCard,
    base ? h('div', { class: 'card' }, h('b', {}, 'The open map: ' + V1.mapName(base)), h('div', { class: 'row' },
      button('Show map geometry', () => loadGeometry(base)), button('Toggle collision', () => toggleGeo('collision')), button('Toggle visual', () => toggleGeo('visual')))) : null,
    h('div', { class: 'gm-list' }, rows));
  return root;
}

// ---------------------------------------------------------------- Props (all game static meshes)
let propQ = '', propGroup = '', propGroups = null;

// the game map's own meshes (cave modules, props) as a read-only reference, with their collision pieces
const geoVis = { visual: true, collision: true };
const INVISIBLE_WALL = /AirWall/i;                // invisible in the game (map bounds, photo camera walls): hidden until View ▸ Show invisible blocks & walls
function toggleGeo(kind) { geoVis[kind] = !geoVis[kind]; C.ents.ghost.traverse((o) => { if (o.userData.geoKind === kind) { o.userData.geoOn = geoVis[kind]; o.visible = geoVis[kind] && (!o.userData.invisibleWall || C.ents.showInvisible); } }); }
let geoGen = 0;                                    // a newer load (the project opened again) stops an older one, so pieces are never added twice
// the read-only game-map pieces gone and a load still running stopped (user 2026-10-29: switching from a game-map edit to an own map kept the old
// map's house, gate and walls on screen - only edit maps cleared them)
export function clearGeometry() { ++geoGen; if (C && C.ents) C.ents.ghost.clear(); }
export async function loadGeometry(id) {
  if (!id) return;
  const my = ++geoGen;
  log('loading geometry of ' + id + ' ...');
  for (const n of ['map pieces', 'map colours', 'map textures']) loadPart(n, 0, 0);     // the loading bar: these steps are coming
  const mode = S.project && S.project.slot && S.project.baseMap === id ? S.project.slot.mode : null;     // only this version's scenery (no night / Shipwreck Tale pieces in a Day project)
  // a map imported from a mod with its own level (tsuchi / Kadan): that level is drawn too (2026-11-10)
  const modProject = S.project && S.project.baseMap === id && S.project.tsuchi ? S.name : null;
  const list = (await api.mapGeometry(id, mode, modProject)).filter((g) => g.mesh);
  loadPart('map pieces', 0, list.length);              // the loading bar: the map's own pieces and their colours, totals known now
  loadPart('map colours', 0, new Set(list.filter((g) => g.kind === 'visual').map((g) => g.mesh)).size || 1);
  const pkgs = [...new Set(list.map((g) => g.mesh))];
  const r = await api.prepareProps(pkgs);
  if (my !== geoGen) return;
  C.ents.ghost.clear();
  if (r.failed.length) log(r.failed.length + ' meshes could not be converted', 'warn');
  const off = S.ghostOffset || [0, 0];
  let n = 0;
  const vcol = new THREE.MeshStandardMaterial({ color: '#c9c3b6', roughness: 0.9, side: THREE.DoubleSide });      // until the colours arrive
  const ccol = new THREE.MeshBasicMaterial({ color: '#4aa3ff', wireframe: true, transparent: true, opacity: 0.35 });
  const wallMat = new THREE.MeshBasicMaterial({ color: '#ff3b5c', transparent: true, opacity: 0.3, side: THREE.DoubleSide, depthWrite: false });   // invisible walls, when shown
  const F = new THREE.Matrix4().makeScale(1, -1, 1);
  const missing = [];
  // objects of the map are drawn by the editor (with their own model, selectable): the level's copy of the same mesh at the same spot would stay
  // behind as an unselectable twin, also after the object is moved or deleted (user 2026-10-20). Matched on class + mesh + within 3 m.
  // each object of the map takes ITS OWN pieces from the level (gate length, pillars, bridge pieces ...): matched on class + root within 3 m;
  // those pieces are drawn as part of the object (it moves with them) and left out of the map geometry (user 2026-10-20)
  const matched = new Set(), inst = new Map(), groups = new Map(), fit = { dist: 0, yaw: 0, turned: [] };
  for (const g of list) if (g.root && g.cls) { const k = g.level + '|' + g.actor; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(g); }
  const cand = new Map();
  for (const e of (S.project && S.project.entities) || []) if (e.cls && !e.marker && !['Treasure', 'Enemy'].includes(e.category) && !((V1.findItem(e.cls) || {}).model || {}).stand) { if (!cand.has(e.cls)) cand.set(e.cls, []); cand.get(e.cls).push(e); }
  for (const [k, gs] of groups) {
    const r = gs[0].root, es = (cand.get(gs[0].cls) || []).filter((e) => !inst.has(e.id));
    let best = null, bd = 300;
    for (const e of es) { const d = Math.hypot(e.pos[0] - r[3], e.pos[1] - r[7], e.pos[2] - r[11]); if (d < bd) { bd = d; best = e; } }
    if (!best) continue;
    const yawR = Math.atan2(r[4], r[0]) * 180 / Math.PI, dy = Math.abs((((best.yaw || 0) - yawR) % 360 + 540) % 360 - 180);
    fit.dist = Math.max(fit.dist, bd); fit.yaw = Math.max(fit.yaw, dy); if (dy > 2) fit.turned.push(best.name + ' ' + Math.round(dy) + '°');
    const Ri = new THREE.Matrix4().set(...r).invert();
    inst.set(best.id, gs.map((g) => ({ mesh: g.mesh, kind: g.kind, cs: g.cs, m: Ri.clone().multiply(new THREE.Matrix4().set(...g.m)).transpose().elements.map((v) => +v.toFixed(3)) })));
    matched.add(k);
  }
  C.ents.instParts = inst; C.ents.instFit = fit;
  const own = new Map();
  for (const e of (S.project && S.project.entities) || []) { const it = e.cls && V1.findItem(e.cls); const mm = it && it.model && it.model.mesh; if (mm) { const k = e.cls + '|' + mm; if (!own.has(k)) own.set(k, []); own.get(k).push(e.pos); } }
  const twin = (g) => { if (!g.cls || g.kind !== 'visual') return false; const ps = own.get(g.cls + '|' + g.mesh); if (!ps) return false; const x = g.m[3], y = g.m[7], z = g.m[11]; return ps.some((p) => Math.hypot(p[0] - x, p[1] - y, p[2] - z) < 300); };
  let twins = 0, gone = 0;
  const addPiece = async (g) => {
    if (g.root && matched.has(g.level + '|' + g.actor)) { twins++; return false; }
    // the level's copy of a game placement that this project no longer has there (moved, deleted, swapped for another type): the game makes the
    // object from the placement files, so the copy is not in the game (user 2026-11-12: two dirt walls, one not clickable)
    if (g.placed && g.root && S.project && S.project.baseMap === id) { gone++; return false; }
    if (twin(g)) { twins++; return false; }
    let geo; try { geo = await C.ents.gameGeo(g.mesh); } catch (e) { missing.push(g); return false; }
    if (my !== geoGen) return false;
    const M = new THREE.Matrix4().set(...g.m);                     // row-major UE matrix
    const Mv = F.clone().multiply(M).multiply(F);
    const mesh = new THREE.Mesh(geo, INVISIBLE_WALL.test(g.mesh) ? wallMat : g.kind === 'collision' ? ccol : vcol);
    mesh.matrixAutoUpdate = false; mesh.matrix.copy(Mv); mesh.matrix.premultiply(new THREE.Matrix4().makeTranslation(off[0], -off[1], 0));
    mesh.userData.geoKind = g.kind; mesh.userData.invisibleWall = INVISIBLE_WALL.test(g.mesh);           // air walls (incl. the photo-camera ones): invisible in the game, hidden here too
    mesh.visible = geoVis[g.kind] && (!mesh.userData.invisibleWall || C.ents.showInvisible); mesh.userData.ghostGeo = true; mesh.userData.actor = g.actor; mesh.userData.level = g.level;
    mesh.userData.base = mesh.matrix.clone(); mesh.userData.meshPkg = g.mesh;
    mesh.userData.water = WATER_GEO.test(g.mesh); if (mesh.userData.water && C.ents.hideWater) mesh.visible = false;
    C.ents.ghost.add(mesh); GS.onPiece(mesh); if (window.P4 && window.P4.V1 && window.P4.V1.ghostOverlayMesh) window.P4.V1.ghostOverlayMesh(mesh); n++; return true;
  };
  for (const id of inst.keys()) { const e = S.project.entities.find((x) => x.id === id); if (e && C.ents.proxies.has(id)) { C.ents.remove(id); C.ents.add(e); } }   // redraw them with their own pieces
  if (inst.size) { C.ents.refreshPickables(); C.ents.refreshSelection(); }
  let k = 0;
  for (const g of list) { await addPiece(g); if (my !== geoGen) return; if (++k % 10 === 0 || k === list.length) loadPart('map pieces', k, list.length); }
  log('map geometry: ' + n + ' pieces (' + pkgs.length + ' different meshes)' + (twins ? ', ' + twins + ' pieces drawn as part of their objects (' + inst.size + ' objects with their own shape)' : '') + (gone ? ', ' + gone + ' pieces of objects your map moved, removed or changed left out' : '') + (missing.length ? ', ' + missing.length + ' not loaded yet (tried again shortly)' : ''));
  // pieces that did not load (busy disk, a conversion hiccup) are tried again instead of being forgotten (user 2026-10-19)
  if (missing.length) (async () => {
    for (const wait of [20000, 60000]) {
      if (!missing.length) break;
      await new Promise((res) => setTimeout(res, wait));
      if (my !== geoGen) return;
      const again = missing.splice(0);
      try { await api.prepareProps([...new Set(again.map((g) => g.mesh))]); } catch (e) { /* next round */ }
      let got = 0; for (const g of again) if (await addPiece(g)) got++;
      if (got) { log('map geometry: ' + got + ' more pieces loaded'); colourGeometry(again.map((g) => g.mesh), my); }
    }
  })();
  colourGeometry(list.filter((g) => g.kind === 'visual').map((g) => g.mesh), my, true);
  C.vp.focusOn(new THREE.Box3().setFromObject(C.ents.ghost));
}

// the map's ground, walls and rocks with their own game textures (grey until the textures are converted; first time a few seconds per map)
async function colourGeometry(pkgs, my, bar = false) {         // bar: the map's first colouring, counted by the loading bar
  if (!C.ents.textures) { endParts('map colours', 'map textures'); return; }
  const todo = [...new Set(pkgs)];
  let done = 0;
  if (bar) loadPart('map colours', 0, todo.length || 1);
  for (let i = 0; i < todo.length; i += 60) {
    try {
      const inf = await fetch('/api/model-info', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ pkgs: todo.slice(i, i + 60) }) }).then((r) => r.json());
      for (const [k, v] of Object.entries(inf || {})) C.ents._modelInfo.set(k, v);
    } catch (e) { /* stays grey */ }
    done = Math.min(i + 60, todo.length);
    if (bar) loadPart('map colours', done, todo.length);
    const st = document.getElementById('st-tool'); if (st) st.textContent = 'map colours ' + done + '/' + todo.length;
  }
  if (bar) loadPart('map colours', todo.length || 1, todo.length || 1);
  if (my !== undefined && my !== geoGen) { endParts('map colours', 'map textures'); return; }
  let n = 0;
  C.ents.ghost.traverse((o) => {          // under a height / slope view (v1.ghostOverlay) the texture waits in ovKeep
    if (o.isMesh && o.userData.geoKind === 'visual' && o.userData.meshPkg) {
      const mats = C.ents.texturedMats(o.userData.meshPkg, o.geometry);
      if (mats) { if (o.userData.ovKeep) o.userData.ovKeep = mats; else o.material = mats; n++; if (mats.some((m) => m.userData.water)) { o.userData.water = true; if (C.ents.hideWater) o.visible = false; } }
    }
  });
  const st = document.getElementById('st-tool'); if (st) st.textContent = '';
  log('map colours: ' + n + ' pieces textured');
  // the loading bar: the map's texture pictures still arriving (a fixed list now)
  const texs = new Set(); C.ents.ghost.traverse((o) => { if (o.isMesh && Array.isArray(o.material)) for (const m of o.material) if (m && m.map) texs.add(m.map); });
  loadPart('map textures', () => { let d = 0; for (const t of texs) if (t.image && (t.image.complete === undefined || t.image.complete) && t.image.width) d++; return { done: d, total: texs.size || 1 } ; });
  if (!texs.size) endParts('map textures');
}


