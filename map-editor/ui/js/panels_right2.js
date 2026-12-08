// Right side (2/2): Check (Pikmin-proof), World (lighting, volumes, routes, links, references), Build
import { jobView } from './jobview.js';
import * as THREE from 'three';
import * as UEG from './uegate.js';
import { S, on, emit, entityById, setSelection, markDirty, pushUndo } from './state.js';
import { testLabel, intoText, installedText, isRyujinx, relabelMenus } from './target.js';
import { api } from './api.js';
import { h, log, button, section, slider, numfield, textfield, checkbox, select, colorfield, dialog, confirmBox, promptBox, add } from './util.js';
import { saveProject } from './projectio.js';
import { VOLUME_STYLE } from './entities.js';
import * as VU from './volumes_ui.js';
import { TAG_NAMES, WALK_COLORS } from './terrainview.js';
import { doctorSection } from './doctor_ui.js';
import { playCheckPanel } from './playcheck.js';
import { foldSection } from './util.js';

let C = null;
export function initRight2(ctx) { C = ctx; }

// ---------------------------------------------------------------- Check
import { logicCheckList, mapPic, levelIdBadge, levelId, mapName } from './v1.js';
import * as HK from './hack.js';
export function buildCheck() {
  let root = h('div', {});
  if (!S.terrain) return h('div', { class: 'muted' }, 'Open a project first.');
  const rer = () => document.getElementById('rightbody').replaceChildren(buildCheck());
  const A = S.project.settings;
  // problems in plain words straight away (each with Show me / a fix button); "Check again" after changes
  const lc = h('div', {}, h('div', { class: 'muted' }, 'checking…'));
  const run = async () => { lc.replaceChildren(h('div', { class: 'muted' }, 'checking…')); lc.replaceChildren(await logicCheckList(), button('Check again', run, 'mini')); };
  // 2026-11-30: "Can it be played?" first (the eight lines); the full list of link messages folded under it
  add(root, section('Can it be played?'), playCheckPanel(), ...foldSection('Every message', [lc], { what: 'all link and data messages, one by one' }));
  run();
  if (S.project.slot && (S.project.slot.edit || S.project.slot.dataOnly)) return root;
  // 2026-11-30: the expert checks (ground doctor, walk colours, carry lines, checklist, Switch budget) under one fold below the eight lines
  const expert = root; const more = h('div', {}); root = more;
  add(more, ...doctorSection(C, rer));
  // the walk check's own button name (2026-10-30: it was a second 'Check the ground' next to the ground doctor's; the advanced copy 'Analyse walkability' is gone)
  add(root, section('Can the Pikmin walk everywhere?'), h('div', { class: 'row' }, button('Show where they can walk', () => runAnalysis(rer), 'primary'), button('Hide colours', () => { S.overlay = 'material'; emit('overlay'); })),
    h('div', { class: 'hint' }, 'Green = they can walk there, red = too steep, orange = a step too high, black = a hole. The checklist (click on empty space) checks if every treasure can be carried home.'));
  const advBox = h('div', { class: 'adv' });
  add(root, advBox);
  const addAdv = (...els) => advBox.append(...els.filter(Boolean));
  addAdv(section('Who has to walk here?'),
    select('Agent', [{ value: 'pikmin', label: 'Pikmin (small, slopes ≤ 50°)' }, { value: 'captain', label: 'Captain (≤ 45°)' }, { value: 'oatchi', label: 'Oatchi (big, ≤ 55°)' }], A.agent, (v) => { A.agent = v; markDirty('json'); }),
    h('div', { class: 'hint' }, 'Slope limit, step height and the width a character needs are checked on the terrain grid (Show where they can walk, above). Limits can be tuned below.'));
  const P = S.project.settings.agentParams ||= {};
  const ag = S.info.agents[A.agent];
  addAdv(numfield('Max slope (°)', P.max_slope_deg ?? ag.max_slope_deg, (v) => { P.max_slope_deg = v; markDirty('json'); }), numfield('Step height (cm)', P.step ?? ag.step, (v) => { P.step = v; markDirty('json'); }),
    numfield('Radius (cm)', P.radius ?? ag.radius, (v) => { P.radius = v; markDirty('json'); }));
  if (S.analysis) {
    const st = S.analysis.stats;
    add(root, section('Result'), h('div', { class: 'card' }, h('div', {}, 'Walkable: ' + st.walkable_pct.toFixed(1) + ' %   ·   reachable from start: ' + st.reachable_pct.toFixed(1) + ' %'),
      h('table', { class: 'tbl' }, S.analysis.classNames.map((n, i) => h('tr', {}, h('td', {}, h('span', { class: 'swatch', style: { background: WALK_COLORS[i] } })), h('td', {}, n), h('td', {}, (st.counts[n] || 0).toLocaleString()))))),
      st.unreachable_walkable_cells > 0 ? h('div', { class: 'lvl-warn' }, '' + st.unreachable_walkable_cells.toLocaleString() + ' walkable cells cannot be reached from the player start (purple). Add a ramp, lower the cliffs, or connect them: Draw a bridge, Draw a climbing wall, Draw a zipline or a waypoint.') : h('div', { class: 'lvl-ok' }, '✓ every walkable area is connected to the start'),
      st.joinedBy && Object.keys(st.joinedBy).length ? h('div', { class: 'hint keep' }, 'Joined to the start by ' + Object.entries(st.joinedBy).map(([t, k]) => k + ' ' + ({ waypoint: 'waypoint', bridge: 'clay bridge', wall: 'climbing wall', zipline: 'zipline' }[t] || t) + (k === 1 ? '' : 's')).join(', ') + ' (bridges and walls once the Pikmin build them).') : null);
  }
  addAdv(section('Overlays'), h('div', { class: 'chips' }, ['material', 'slope', 'walk', 'tags', 'height', 'collision', 'nav', 'lod'].map((m) => h('span', { class: 'chip' + (S.overlay === m ? ' active' : ''), onclick: () => { S.overlay = m; emit('overlay'); rer(); } }, m))));
  add(root, section('Carry routes'),
    h('div', { class: 'hint' }, 'Sends a carry job from every treasure and pellet to the nearest Onion or pod and reports the ones nobody can deliver.'),
    h('div', { class: 'row' }, button('Simulate carrying', () => runCarry(rer), 'primary'), button('Clear paths', () => { S.carry = null; C.ents.buildRoutes(); rer(); })));
  if (S.carry) {
    const bad = S.carry.results.filter((r) => !r.reachable), ok = S.carry.results.filter((r) => r.reachable);
    add(root, h('div', { class: 'card' }, h('div', { class: bad.length ? 'lvl-warn' : 'lvl-ok' }, ok.length + ' deliverable, ' + bad.length + ' blocked' + (S.carry.goals ? '' : '  (no Onion/pod placed!)')),
      bad.map((r) => h('div', { class: 'item', onclick: () => setSelection([r.id]) }, '✕ ' + (r.name || r.id) + (r.size === 'big' ? '  (a big treasure: its way must be about 1.4 m wide)' : ''))),
      ok.slice(0, 40).map((r) => h('div', { class: 'item', onclick: () => setSelection([r.id]) }, '✓ ' + (r.name || r.id), h('span', { class: 'sub' }, (r.length_cm != null ? (r.length_cm / 100).toFixed(0) + ' m' : '') + (r.via ? ' over ' + (r.via === 'bridge' ? 'the bridge "' + (r.viaName || 'clay bridge') + '" (once the Pikmin build it)' : 'a waypoint') : ''))))));
  }
  const chk = h('div', { id: 'chk' });
  add(root, section('Checklist'), h('div', { class: 'row' }, button('Run checklist', async () => { await saveProject(); const r = await api.checklist({ project: S.name }); chk.replaceChildren(...r.map((c) => h('div', { class: 'lvl-' + c.level }, (c.level === 'ok' ? '✓ ' : c.level === 'warn' ? '' : '✕ ') + c.text))); })), chk);
  const bud = h('div', { id: 'bud' });
  add(root, section('Performance budget (Switch)'), h('div', { class: 'row' }, button('Estimate', async () => { await saveProject(); const b = await api.budget({ project: S.name }); bud.replaceChildren(
    meter('Triangles', b.triangles, b.limits.triangles), meter('Draw calls', b.draw_calls, b.limits.draw_calls), h('div', { class: 'hint' }, b.chunks + ' terrain chunks of ' + b.verts_per_chunk + ' vertices' + (b.index16_ok ? ' (fits the 16-bit index limit)' : ' ✕ too many vertices per chunk')),
    b.meshes.map((m) => h('div', { class: m.index16 ? '' : 'lvl-error' }, '▣ ' + m.name + ': ' + m.tris.toLocaleString() + ' tris' + (m.index16 ? '' : ' — over 65,535 vertices, will be split on export')))); })), bud);
  add(expert, ...foldSection('More checks', [more], { what: 'ground doctor, walk colours, carry lines, checklist, Switch budget' }));
  return expert;
}
const meter = (label, v, max) => h('div', { class: 'row' }, h('label', {}, label), h('div', { class: 'progress', style: { flex: 1 } }, h('div', { style: { width: Math.min(100, (v / max) * 100) + '%', background: v > max ? 'var(--err)' : v > max * 0.7 ? 'var(--warn)' : 'var(--accent)' } })), h('span', { class: 'val', style: { flex: '0 0 130px' } }, v.toLocaleString() + ' / ' + max.toLocaleString()));
async function runAnalysis(rer) {
  try {
    await saveProject(); log('analysing walkability ...');
    const P = S.project.settings.agentParams || {};
    const { header, data } = await api.analyse({ project: S.name, agent: S.project.settings.agent, params: Object.keys(P).length ? P : null });
    S.analysis = { cls: new Uint8Array(data), stats: header.stats, classNames: header.classNames };
    S.overlay = 'walk'; emit('overlay'); emit('analysis'); rer();
    log('walkable ' + header.stats.walkable_pct.toFixed(1) + ' %, reachable ' + header.stats.reachable_pct.toFixed(1) + ' %');
  } catch (e) { log('analysis failed: ' + e.message, 'error'); }
}
async function runCarry(rer) {
  try {
    await saveProject(); log('simulating carry routes ...');
    S.carry = await api.carry({ project: S.name, agent: S.project.settings.agent, params: S.project.settings.agentParams });
    C.ents.buildRoutes(); rer();
    log('carry: ' + S.carry.results.filter((r) => r.reachable).length + ' ok, ' + S.carry.results.filter((r) => !r.reachable).length + ' blocked');
  } catch (e) { log('carry simulation failed: ' + e.message, 'error'); }
}

// ---------------------------------------------------------------- World
export function buildWorld() {
  if (!window.__musicNames) { window.__musicNames = []; api.musicNames().then((n) => { window.__musicNames = n; document.getElementById('rightbody')?.replaceChildren(buildWorld()); }).catch(() => {}); }
  const root = h('div', {});
  if (!S.project) return h('div', { class: 'muted' }, 'Open a project first.');
  const L = S.project.lighting, rer = () => document.getElementById('rightbody').replaceChildren(buildWorld());
  const set = (k) => (v) => { L[k] = v; markDirty('json'); emit('lighting'); };
  add(root, section('Sky & lighting'),
    select('Time of day', [{ value: 'day', label: 'day' }, { value: 'night', label: 'night' }], L.time, set('time')),
    slider('Sun direction', L.sunYaw, 0, 360, 1, set('sunYaw'), (v) => v + '°'), slider('Sun height', -L.sunPitch, 5, 85, 1, (v) => set('sunPitch')(-v), (v) => v + '°'), slider('Sun strength', L.sunIntensity, 0, 6, 0.1, set('sunIntensity')),
    colorfield('Sun colour', L.sunColor, set('sunColor')), colorfield('Sky colour', L.skyColor, set('skyColor')), slider('Ambient', L.ambient, 0, 1, 0.01, set('ambient'), (v) => v.toFixed(2)),
    colorfield('Fog colour', L.fogColor, set('fogColor')), slider('Fog', L.fogDensity * 1e5, 0, 20, 0.1, (v) => set('fogDensity')(v / 1e5), (v) => v.toFixed(1)),
    select('Background music', [{ value: '', label: 'the game\'s music' }, ...(window.__musicNames || []).map((n) => ({ value: n, label: n })), ...(L.bgm && !(window.__musicNames || []).includes(L.bgm) ? [{ value: L.bgm, label: L.bgm }] : [])], L.bgm || '', set('bgm')),
    h('div', { class: 'hint' }, 'Exported to the map: sun direction/colour/strength, sky light, fog (height fog) and the background music (written into the game\'s cave/area sound table row of the replaced slot). Time of day (day/night) changes the exported sun, sky light and fog to a dim moonlight preset.'));
  const cv = (S.project.cave ||= { name: '', theme: 'Soil', floor: 1, floors: 1, enemyBudget: 12, treasureBudget: 8 });
  const cnt = (c) => S.project.entities.filter((e) => e.category === c).length;
  if ((S.project.slot || {}).kind === 'cave') add(root, section('Cave definition'),      // only for a cave floor (2026-10-30: it showed on overworld maps too)
    textfield('Cave name', cv.name, (v) => { cv.name = v; markDirty('json'); }), select('Theme', ['Soil', 'Garden', 'Brick', 'Concrete', 'Metal', 'Sand', 'Blocks', 'Aquarium', 'Last', 'Common'], cv.theme, (v) => { cv.theme = v; markDirty('json'); }),
    numfield('This floor', cv.floor, (v) => { cv.floor = Math.max(1, Math.round(v)); markDirty('json'); }), numfield('Floors in the cave', cv.floors, (v) => { cv.floors = Math.max(1, Math.round(v)); markDirty('json'); }),
    numfield('Enemy budget', cv.enemyBudget, (v) => { cv.enemyBudget = v; markDirty('json'); }), numfield('Treasure budget', cv.treasureBudget, (v) => { cv.treasureBudget = v; markDirty('json'); }),
    h('div', { class: cnt('Enemy') > cv.enemyBudget ? 'lvl-warn' : 'lvl-ok' }, 'Enemies ' + cnt('Enemy') + ' / ' + cv.enemyBudget), h('div', { class: cnt('Treasure') > cv.treasureBudget ? 'lvl-warn' : 'lvl-ok' }, 'Treasures ' + cnt('Treasure') + ' / ' + cv.treasureBudget),
    h('div', { class: 'hint' }, 'One project = one floor. A multi-floor cave is several projects built into consecutive cave floor slots (Build tab); the exit/geyser objects between floors are placed like any other object. The numbers here are your own planning budget.'));
  const links = (S.project.links ||= []);
  const addLink = (kind) => { const s = S.selection; if (s.length < 2) { log('select two objects first', 'warn'); return; } links.push({ from: s[0], to: s[s.length - 1], kind }); markDirty('json'); C.ents.buildRoutes(); rer(); };
  const ents = S.project.entities;
  add(root, section('Triggers & links'),
    h('div', { class: 'hint' }, '"Pair" writes the game\'s MyID/RefID so two objects reference each other (Hariuo, Amembo and other linked pairs). "Trigger link" gives a switch and its target (door, fence, floor, conveyor ...) the same link tag, copied from a real linked object of that class (the game links these by name); only classes that have a linked example in the game work, others are reported at build time.'),
    links.map((l, i) => h('div', { class: 'item' }, (entityById(l.from)?.name || '?') + ' → ' + (entityById(l.to)?.name || '?') + ' (' + l.kind + ')', button('✕', () => { links.splice(i, 1); markDirty('json'); C.ents.buildRoutes(); rer(); }, 'mini'))),
    S.selection.length >= 2 ? h('div', { class: 'row' }, button('Pair two selected objects', () => addLink('pair')), button('Trigger link (first → last)', () => addLink('trigger'))) : h('div', { class: 'hint keep' }, 'Select two objects to pair or link them.'));
  // (2026-12-08 player friendly: the boxes' plain names (VOL_INFO), what they do on hover - not airwall / killplane / navmodifier)
  add(root, section('Hazards and zones'),
    h('div', { class: 'chips' }, Object.keys(VOLUME_STYLE).map((t) => h('span', { class: 'chip', title: (VU.VOL_INFO[t] || ['', ''])[1], onclick: () => addVolume(t) }, '+ ' + (VU.VOL_INFO[t] || [t])[0]))),
    h('div', { class: 'hint' }, 'A new box is put in the middle of the view. Click a box in the view (or Pick here) to move, turn or size it with the handles; Delete removes it. Rest the mouse on a + button to see what the box does.'),
    S.project.volumes.map((v, i) => h('div', { class: 'card' + (S.volSel === v.id ? ' active' : '') }, h('b', { title: (VU.VOL_INFO[v.type] || ['', ''])[1] }, VU.volName(v)), ' ', button('Pick', () => { VU.selectVolume(v.id); const g = C.ents.volGroup.children.find((x) => x.userData.volumeId === v.id); if (g) C.vp.focusOn(new THREE.Box3().setFromObject(g)); }, 'mini'), ' ', button('numbers', () => editVolume(v), 'mini'), ' ', button('✕', () => { VU.deleteVolume(v.id); rer(); }, 'mini'))));
  add(root, section('Paths'),
    h('div', { class: 'chips' }, [['walk', 'Pikmin path'], ['fly', 'Winged Pikmin flight'], ['oatchi', 'Oatchi jump'], ['carry', 'Carry path'], ['captain', 'Captain + workers']].map(([k, l]) => h('span', { class: 'chip', onclick: () => { S.wp.kind = k; C.setTool('waypoint'); } }, '+ ' + l))),
    h('div', { class: 'hint' }, 'The game finds paths by itself on the ground. Waypoints add the connections it cannot find: a jump down a ledge, a flight over a gap for Winged Pikmin, an Oatchi jump, a carry shortcut. Click a start and an end point (or several in a row), Enter ends the chain. They are written into the map\'s navigation for every Pikmin / treasure size. Each end must be on walkable ground.'),
    S.project.routes.length ? h('div', { class: 'hint' }, S.project.routes.length + ' planning line(s) from older versions are shown but not exported.') : null);
  add(root, section('Size guides'),
    h('div', { class: 'chips' }, ['captain', 'pikmin', 'oatchi', 'treasure', 'enemy', 'onion'].map((k) => h('span', { class: 'chip', onclick: () => { const t = C.vp.controls.target; C.vp.addReference(k, new THREE.Vector3(t.x, t.y, C.tv.heightAt(t.x, -t.y))); } }, '+ ' + k.charAt(0).toUpperCase() + k.slice(1))), h('span', { class: 'chip', onclick: () => C.vp.clearReferences() }, 'clear')));
  add(root, section('Camera'),
    h('div', { class: 'chips' }, ['orbit', 'fly', 'walk'].map((m) => h('span', { class: 'chip' + (C.vp.mode === m ? ' active' : ''), onclick: () => { C.vp.setMode(m); rer(); } }, m))),
    h('div', { class: 'hint' }, 'orbit: right-drag rotates, WASD/QE moves. fly/walk: hold right mouse to look, WASD to move (walk follows the ground at Captain eye height). Bookmarks: ⇧1–9 jump, ⌘⇧1–9 save.'));
  return root;
}
function addVolume(type) {
  const t = C.vp.controls.target; const x = t.x, y = -t.y;
  const v = { id: Math.random().toString(36).slice(2, 10), type, center: [x, y, C.tv.heightAt(x, y)], size: type === 'airwall' ? [3000, 100, 1500] : type === 'killplane' ? [6000, 6000, 100] : [1500, 1500, 400], yaw: 0, name: '' };
  C.ents.addVolume(v); log('box added: ' + VU.volName(v) + ' - drag its handles to move, turn or size it'); VU.selectVolume(v.id);
  document.getElementById('rightbody').replaceChildren(buildWorld());
}
async function editVolume(v) {
  const body = h('div', {}, ['X', 'Y', 'Z'].map((a, i) => numfield('Center ' + a, v.center[i], (q) => (v.center[i] = q))), ['W', 'D', 'H'].map((a, i) => numfield('Size ' + a, v.size[i], (q) => (v.size[i] = q))), numfield('Yaw', v.yaw, (q) => (v.yaw = q)), textfield('Name', v.name, (q) => (v.name = q)),
    v.type === 'sound' ? select('Ambient sound actor', [{ value: '', label: 'default for this map type' }, ...S.catalog.filter((c) => c.category === 'Sound').map((c) => ({ value: c.name, label: c.name }))], v.soundClass || '', (q) => (v.soundClass = q || undefined)) : null);
  await dialog('Edit volume: ' + v.type, body, [{ label: 'Done', primary: true }]);
  C.ents.buildVolumes(); markDirty('json');
}
function startRoute(type) { C.startRoute(type); }

// ---------------------------------------------------------------- Build
// the map becomes a new level of its own (on) or replaces its game map again (off); a free level number on the way in
async function makeNewEntry(P, B, v) {
  P.newEntry = v;
  const area = P.slot.kind === 'area';                // a new OVERWORLD level (newarea.py, 2026-12-06): Area100 - Area999
  if (v && (!P.slot.map || (area ? !/^Main\/Area\//.test(P.slot.map) : !/^Madori\/Cave\//.test(P.slot.map)))) P.slot.map = area ? 'Main/Area/Area001' : 'Madori/Cave/Cave000/Cave000_F00';   // only the template it is made from
  const key = area ? 'newAreaId' : 'newCaveId';
  if (v && !B[key]) { const r = await fetch('/api/new-level/free?kind=' + (area ? 'area' : 'cave') + '&skip=' + encodeURIComponent(S.name || '')).then((x) => x.json()).catch(() => ({})); if (r.id) B[key] = r.id; }
  markDirty('json'); if (S.hack) await HK.refreshHack(S.hack.name).catch(() => null);
  document.getElementById('rightbody').replaceChildren(buildBuild());
}
// user 2026-12-08 ("it is confusing now"): in a mod, where this map goes is one line + Change (the same chooser as the 'Where your maps go'
// window, which lists every map of the mod); the Type / Map lists stay only for a map that is in no mod
function whereBuild(P) {
  const line = h('div', { class: 'where-line muted' }, 'Where this map goes: …');
  const redraw = () => { const rb = document.getElementById('rightbody'); if (rb) rb.replaceChildren(buildBuild()); };
  HK.whereData().then((d) => {
    const r = (d.maps || []).find((x) => x.project === S.name);
    if (!r) { line.replaceChildren('This map is not in the mod list yet.'); return; }
    line.replaceChildren(HK.whereTable(d, redraw, { only: S.name }), h('div', { class: 'row' }, button('Where all maps of the mod go…', async () => { await HK.whereWindow(); redraw(); })));
    line.classList.remove('muted');
  }).catch((e) => line.replaceChildren('could not read where the maps go: ' + e.message));
  return h('div', {}, section('Where this map goes'), line);
}
export function buildBuild() {
  const root = h('div', {});
  if (!S.project) return h('div', { class: 'muted' }, 'Open a project first.');
  levelIdBadge();
  const P = S.project; P.build ||= { chunk: 128, lods: 3, collision: 'complex', install: true, release: false, modName: P.name, includeEntities: true, version: '1.0' };
  const B = P.build;
  const maps = S.maps.filter((m) => m.kind === (P.slot.kind || 'area'));
  const out = h('pre', { id: 'joblog', style: { maxHeight: '240px', overflow: 'auto', fontSize: '11px', background: 'var(--bg)', padding: '6px', borderRadius: '6px', whiteSpace: 'pre-wrap' } });
  const isArea = P.slot.kind === 'area', nid = isArea ? (B.newAreaId || 'Area900') : (B.newCaveId || 'Cave900');
  add(root, ...(S.hack ? [whereBuild(P), isArea && P.newEntry && !P.slot.edit ? select('Starts from', maps.map((m) => ({ value: m.id, label: m.name, sub: m.id.split('/').pop(), img: mapPic(m.id), wide: true })), P.slot.map || 'Main/Area/Area001',
      (v) => { P.slot.map = v; markDirty('json'); document.getElementById('rightbody').replaceChildren(buildBuild()); }) : null] : [
section(P.newEntry ? 'Where your new level starts from (the game\'s level stays)' : 'Which game map is replaced?'),
    select('Type', [{ value: 'area', label: 'overworld area' }, { value: 'cave', label: 'cave floor' }], P.slot.kind || 'area', async (v) => { P.slot.kind = v; if (P.newEntry && !P.slot.edit) { P.slot.map = null; await makeNewEntry(P, B, true); return; } if (P.newEntry) { P.newEntry = false; log('this map is an edit of a game level: it cannot change kind as a new level', 'warn'); } markDirty('json'); document.getElementById('rightbody').replaceChildren(buildBuild()); }),
    // user 2026-12-05: "instead of choose you can say generate an new level entry" - the first row of the cave list makes the map a new level
    // of its own (the floor it starts from stays the one chosen before, or the first cave); picking a game map makes it replace that map again
    select('Map', [...(P.slot.map || P.newEntry ? [] : [{ value: '', label: '— choose —', glyph: '' }]), ...(['cave', 'area'].includes(P.slot.kind || 'area') ? [{ value: '__new', label: 'A new level of its own', sub: 'generate a new level entry: every game level stays', glyph: '+', wide: true }] : []),
      // user 2026-12-08: an edit of a game map picked Cave000_F00 here and the mod build stopped - an edit only builds into its own game map
      // (its walls and ground are that map's files): the list offers that map and 'A new level of its own' (a copy), nothing else
      ...maps.filter((m) => !(P.slot.edit && P.baseMap) || m.id === P.baseMap).map((m) => ({ value: m.id, label: m.name, sub: m.id.split('/').pop(), img: mapPic(m.id), glyph: '', wide: true }))],
    P.newEntry ? '__new' : (P.slot.map || ''), async (v) => {
      if (v === '__new') { await makeNewEntry(P, B, true); return; }
      if (v && P.slot.edit && P.baseMap && v !== P.baseMap) { log(v.split('/').pop() + ' cannot be used: this map is an edit of ' + P.baseMap.split('/').pop() + ' and only builds into that map (or as a new level of its own)', 'warn'); document.getElementById('rightbody').replaceChildren(buildBuild()); return; }
      if (v && !(await HK.slotFree(v))) { document.getElementById('rightbody').replaceChildren(buildBuild()); return; }
      P.slot.map = v || null; if (P.newEntry) { P.newEntry = false; markDirty('json'); document.getElementById('rightbody').replaceChildren(buildBuild()); return; } markDirty('json'); }),
    P.slot.kind === 'cave' && P.newEntry && S.hack ? (() => {      // 2026-12-05 caves of several sublevels
      const cid = B.newCaveId || 'Cave900', fl = (S.hack.members || []).filter((m) => m.caveId === cid).sort((a, b) => (a.newFloor || 0) - (b.newFloor || 0) || a.name.localeCompare(b.name));
      const i = fl.findIndex((m) => m.name === S.name), cn = ((S.hack.caves || {})[cid] || {}).name || (fl[0] ? fl[0].menuName || fl[0].name : cid);
      return h('div', { class: 'row' }, h('span', {}, fl.length > 1 ? 'Sublevel ' + (i + 1) + ' of ' + fl.length + ' of "' + cn + '"' : 'A one-sublevel cave'),
        button('Caves and sublevels…', () => HK.cavesWindow()));
    })() : null,
    isArea && P.newEntry && !P.slot.edit ? select('Starts from', maps.map((m) => ({ value: m.id, label: m.name, sub: m.id.split('/').pop(), img: mapPic(m.id), wide: true })), P.slot.map || 'Main/Area/Area001',
      (v) => { P.slot.map = v; markDirty('json'); document.getElementById('rightbody').replaceChildren(buildBuild()); }) : null,
    P.newEntry && P.slot.map ? h('div', { class: 'hint' }, 'Starts from: ' + ((S.maps.find((m) => m.id === P.slot.map) || {}).name || P.slot.map) + (P.slot.edit ? ' (a copy of it, with all its objects)' : ' (the game floor it is made from; that floor itself stays as it is)')) : null,
    h('div', { class: 'hint' }, 'The new map takes the place of this one: same files, your terrain and placements. Pick one you do not use (for example a cave floor late in a cave).'),
    ]),
    // (2026-12-08 player friendly: no 'Name in the game files' row - the banner over the map shows the id small; height fixes, chunk size,
    // collision and 'Include entities' moved into a closed Advanced fold below)
    // (empty: the game's own name shows in grey - what players see when nothing is typed)
    textfield('Name in the game', P.menuName || '', (v) => { P.menuName = v; markDirty('json'); }, { placeholder: (() => { const id = (P.build && P.build.intoMap) || P.slot.map || P.baseMap; return id && !P.newEntry ? mapName(id) : P.name; })() }),
    (['cave', 'area'].includes(P.slot.kind || 'area')) ? h('div', {}, S.hack ? null : checkbox('A new level in its own slot (the game\'s level stays as it is)', !!P.newEntry, (v) => makeNewEntry(P, B, v)),
      P.newEntry ? textfield(isArea ? 'Level number (Area100 - Area999)' : 'Level number (Cave100 - Cave999)', nid, async (v) => {
        // 2026-12-05: 100-999 (was 900-999), never a number the game uses or another map of a mod has (the backend knows both)
        const n = String(v).trim(), r = await fetch('/api/new-level/check?id=' + encodeURIComponent(n) + '&skip=' + encodeURIComponent(S.name || '')).then((x) => x.json()).catch(() => ({ ok: false, error: 'could not check the number' }));
        if (!r.ok || (isArea !== n.startsWith('Area'))) { log((r.error || ('an ' + (isArea ? 'overworld level number is Area100 - Area999' : 'cave level number is Cave100 - Cave999'))) + ' - the level keeps ' + nid, 'warn'); document.getElementById('rightbody').replaceChildren(buildBuild()); return; }
        B[isArea ? 'newAreaId' : 'newCaveId'] = n; markDirty('json'); levelIdBadge(); }) : null,
      // 2026-11-30 (user: new levels + warps to them from an area): newcave.py, code extra "New levels"
      P.newEntry && isArea ? h('div', { class: 'hint' }, 'Built as a new overworld area ' + nid + ' next to the game\'s areas: the area above is only where it starts from (its scenery, plants and lighting are shared with it). To reach it, pick ' + nid + ' under Connections > Leads to on a cave exit (or a cave entrance) in another map of this mod. The mod switches on the code extra "New levels" by itself. Untested in the game: ship landing, night and day end in a new area.') : null,
      P.newEntry && !isArea ? h('div', { class: 'hint' }, 'Built as a new one-floor cave ' + (B.newCaveId || 'Cave900') + '_F00 next to the game\'s caves; the floor above is only where it starts from. To reach it, open an overworld area in this mod and pick this level under a cave entrance\'s Connections > Leads to. With no warp leading to it, the build puts an entrance in the Rescue Command Post. Every level needs its own number; the mod switches on the code extra "New levels" by itself.') : null) : null,
    // in a mod the mod's own name / version count (Export mod): the map's fields only for a lone map
    S.hack ? null : section('Options'), S.hack ? null : textfield('Mod name', B.modName, (v) => (B.modName = v), { placeholder: String(S.name || '').replace(/ /g, '-') + ' (when empty)' }), S.hack ? null : textfield('Version', B.version, (v) => (B.version = v), { placeholder: '1.0 (when empty)' }),
    checkbox(isRyujinx() ? 'Install into the emulator' : 'Install (' + intoText() + ')', B.install, (v) => (B.install = v)), checkbox('Make release zip', B.release, (v) => (B.release = v)),
    S.hack ? HK.extrasBlock() : null,
    ...foldSection('Advanced', [
      h('div', { class: 'hint keep' }, 'Height fixes (cm, + = up) for when something sits too high or too low in the game.'),
      ...[['pod', 'Ship / camp pods'], ['exit', 'Exits / portals'], ['start', 'Captain start'], ['startSphere', 'Captain start sphere (115)']].map(([k, label]) => numfield(label, (P.offsets ||= {})[k] ?? (k === 'startSphere' ? 115 : 0), (v) => { P.offsets[k] = v; markDirty('json'); })),
      P.baseMap ? null : select('Chunk size', [{ value: 64, label: '64 cells (more, smaller meshes)' }, { value: 128, label: '128 cells' }], B.chunk, (v) => (B.chunk = +v)),
      P.baseMap ? null : select('Collision', [{ value: 'complex', label: 'exact triangles' }, { value: 'box', label: 'simple' }], B.collision, (v) => (B.collision = v)),
      P.baseMap ? null : (() => { const c = checkbox('Keep the camera out of the ground (crashed the game once)', (P.settings || {}).cameraGuard === true, (v) => { (P.settings ||= {}).cameraGuard = v; markDirty('json'); }); c.title = 'Off: the first build with it crashed the game within a minute. An invisible smooth shell over your ground and walls that only the camera bumps into. Shown with Hidden walls.'; return c; })(),      // S95
      checkbox('Include objects', B.includeEntities, (v) => (B.includeEntities = v))].filter(Boolean), { what: 'height fixes, collision' }),
    // 2026-12-07 (user's map in the mod my-hack-3: 'Build mod' made the map on its own - no code extras, and its install switched the mod's
    // test folder off): a map of a mod builds the whole mod, with its code extras
    h('div', { class: 'row' }, button(S.hack && (S.hack.maps || []).length > 1 ? 'Build the whole mod' : 'Build mod', () => (S.hack ? HK.buildHack({ install: B.install, release: B.release, modName: S.hack.modName, version: S.hack.version }, 'Build mod') : runBuild(out)), 'primary')), out);      // 'Take this mod out of Ryujinx' removed (user 2026-12-06)
  return root;
}
async function runBuild(out) {
  if (UEG.makesGround() && !UEG.ueReady()) { await UEG.askForUE('build'); return; }      // own ground: Unreal makes it (2026-12-02)
  await saveProject({ snapshot: true });
  out.textContent = '';
  const JV = jobView('Build mod', 'Building ' + S.name + '…');      // the big build screen (user 2026-12-06); the log also stays in the panel
  try {
    const { job } = await api.exportStart({ project: S.name, options: S.project.build });
    let since = 0;
    for (;;) {
      const j = await api.job(job, since); since = j.next;
      if (j.log.length) { out.textContent += j.log.join('\n') + '\n'; out.scrollTop = out.scrollHeight; JV.addLog(j.log); UEG.watchUE(j.log); }
      JV.progress(j.progress);
      if (j.done) {
        log(j.ok ? 'build finished' : 'build FAILED', j.ok ? 'info' : 'error'); if (j.result) out.textContent += JSON.stringify(j.result, null, 1) + '\n';
        JV.finish(j.ok); JV.status.className = 'jobstatus bj-status ' + (j.ok ? 'ok' : 'err');
        JV.status.textContent = j.ok ? '✓ Built' + (j.result && j.result.installed ? ' and installed as "' + j.result.mod + '"' : '') + '.' : '✕ Build failed: see the log below.';
        break;
      }
      await new Promise((r) => setTimeout(r, 500));
    }
  } catch (e) { out.textContent += 'error: ' + e.message + '\n'; log('build failed: ' + e.message, 'error'); JV.finish(false); JV.status.textContent = '✕ ' + e.message; }
}
