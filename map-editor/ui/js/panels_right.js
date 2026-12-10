import * as HK from './hack.js';
// Right side (1/2): Inspector, Terrain, Paint
import * as BP from './basepad.js';
import { buryInfo } from './entities.js';
import * as THREE from 'three';
import { modStatsPanel } from './modenemies_ui.js';
import * as VU from './volumes_ui.js';
import * as AR from './arrange_math.js';
import { U2V } from './viewport.js';
import { S, on, emit, entityById, setSelection, markDirty, pushUndo, mergeUndo } from './state.js';
import { testLabel, intoText, installedText, isRyujinx, relabelMenus } from './target.js';
import { api } from './api.js';
import { h, log, button, section, foldSection, slider, numfield, textfield, checkbox, select, colorfield, dialog, confirmBox, promptBox, clamp, download, add, pickMaterial } from './util.js';
import { HEIGHT_OPS, PAINT_OPS, STAMPS, replaceHeight } from './brushes.js';
import { connectionsPanel, wakeRow, typeSettingRow } from './connections.js';
// pots / jars / jellies / dirt mounds / planters keep a plain list of what they release: the full list editor (add, remove, how many, chance), not slots
const CONTAINER = /\/G(CrackPot|CrackPlanter|CrushJelly|Tateana|StickyFloor(?!Parts)|StickyMush)/;     // sticky mold (user 2026-12-05): its own drop list, add / remove
const adv = (el) => { if (el && el.classList) el.classList.add('adv'); return el; };      // expert-only: hidden in Simple mode
const tip = (el, text) => { if (el) el.title = text; return el; };                         // one-line explanation on hover
// expert-only sections: a section header and everything after it up to the next header
function advSections(root, titles) {
  let on = false;
  for (const el of [...root.children]) {
    if (el.classList.contains('section')) on = titles.includes(el.textContent);
    if (on) el.classList.add('adv');
  }
}
import { TAG_NAMES, TAG_COLORS } from './terrainview.js';
import { saveProject } from './projectio.js';
import { focusEntity } from './panels_left.js';
import * as V1 from './v1.js';
import { saveSetPiece } from './setpieces.js';
import { numGateEditor, isNumGate } from './numgate_ui.js';
import { campGuardEditor, isCamp } from './campguard_ui.js';
import { spawnPanel, isSpawnPoint } from './rules_tab.js';      // 2026-12-05 a battle spawn point: what it spawns and when, on the object itself      // 2026-12-03 landing spots that open when enemies are defeated

let C = null;
export function initRight(ctx) { C = ctx; }

// ---------------------------------------------------------------- Inspector
// S191 what the position / turn / size numbers mean (100 cm = 1 m)
const POSE_TIPS = ['Left / right on the map, in cm (100 cm = 1 m). Easier: drag the red arrow.', 'Forward / back on the map, in cm (100 cm = 1 m). Easier: drag the green arrow.',
  'Height in cm (100 cm = 1 m). Drop to ground puts it on the ground.', 'Which way it faces, in degrees (0-360). Easier: Turn in the toolbar (2) and drag the ring.', 'How big it is: 1 = its normal size, 2 = twice as big, 0.5 = half.'];
// W2 a named group of objects (e.group, a field of the object outside props: editor-only, the build never reads it): select / make / leave a group, one Undo step each
export function setGroup(list, name) {
  const before = list.map((e) => e.group), put = (vals) => { list.forEach((e, k) => { if (vals[k]) e.group = vals[k]; else delete e.group; }); markDirty('json'); emit('entities-changed'); emit('selection', S.selection); };
  const after = list.map(() => name || undefined);
  pushUndo({ label: name ? 'group "' + name + '"' : 'ungroup', undo: () => put(before), redo: () => put(after) });
  put(after);
}
function groupRow(sel) {
  if (!sel.length) return [];
  const names = [...new Set(sel.map((e) => e.group).filter(Boolean))], all = (g) => S.project.entities.filter((x) => x.group === g);
  const out = h('div', { class: 'row grouprow', title: 'Groups keep things that belong together: select, move, hide or delete them as one (the Outliner can sort by group)' }, h('label', {}, 'Group'),
    h('span', { class: 'muted' }, names.length ? names.join(', ') : 'none'),
    names.length === 1 && all(names[0]).length > sel.length ? button('Select the whole group (' + all(names[0]).length + ')', () => setSelection(all(names[0]).map((x) => x.id)), 'mini') : null,
    button(sel.length > 1 ? 'Make a group…' : 'Put in a group…', async () => { const nm = await promptBox('Group', 'Name of the group (e.g. castle, west beach rocks)', names[0] || ''); if (nm && nm.trim()) setGroup(sel, nm.trim()); }, 'mini'),
    names.length ? button('Leave the group', () => setGroup(sel, null), 'mini') : null,
    names.length === 1 || sel.length > 1 ? button('Save as a set piece…', () => saveSetPiece(names.length === 1 ? all(names[0]) : sel), 'mini') : null);      // W4 place it again in any map
  return [out];
}
export function buildInspector() {
  const root = h('div', {});
  if (!S.project) return h('div', { class: 'muted' }, 'No project open.');
  const sel = S.selection.filter((id) => !(S.attached && S.attached.has(id))).map(entityById).filter(Boolean);     // attached parts (a tunnel's own wall) are part of their object
  if (S.tool === 'pieces') return V1.levelPiecePanel();      // the Map pieces mode: only pieces of the map here
  if (!sel.length && S.volSel) { const vp0 = VU.volumePanel(); if (vp0) return vp0; }      // S147 a picked box (water, hazard, sound ...)
  if (!sel.length) {
    const P = S.project, ed = P.slot && P.slot.edit;
    // (2026-12-08 user: "player friendly ... don't put text everywhere": the map's name, one line of help, notes - no ids, counts or shortcut lists)
    const autoNote = /^(Edit of the game map |Imported from )/.test(S.project.notes || '');
    add(root, h('div', { class: 'card', title: S.name + (P.importedFrom ? ' · imported from ' + P.importedFrom.path.split(/[\\/]/).pop() : '') },
      h('div', {}, h('b', {}, HK.niceTitle({ project: S.name, title: S.name, menuName: P.menuName }))),
      h('div', { class: 'muted' }, P.entities.length + ' objects'),
      h('div', { class: 'hint keep' }, S.tool === 'select' ? 'Click something to change it.' : 'Choose Select and click something to change it.')),
      section('Notes'), h('textarea', { placeholder: 'Your notes about this map', style: { width: '100%', height: '120px' }, oninput: (e) => { S.project.notes = e.target.value; markDirty('json'); } }, autoNote ? '' : (S.project.notes || '')));
    return root;
  }
  const e = sel[0], multi = sel.length > 1;
  // 2026-11-10 user: "remove this checker" - the 'Your level' checklist and its back button are gone from the Inspector (Check tab keeps the problem list)
  if (multi) add(root, section(sel.length + ' selected'));
  else { add(root, V1.inspectorHeader(e)); const ms = modStatsPanel(e); if (ms) add(root, ms); const bl = V1.baseLook(e); if (bl) add(root, bl); const bs = V1.baseStartRow(e); if (bs) add(root, bs); const bp = BP.blendRow(e); if (bp) add(root, bp); }     // an enemy from an installed mod: its basic stats
  if (!multi && e.cls) add(root, h('details', { class: 'clsinfo adv' }, h('summary', {}, 'technical name'), h('div', { class: 'hint keep', style: { wordBreak: 'break-all' } }, e.cls)));
  // transform
  const pose = (fn, label) => C.ents.setPose(sel, fn, label);
  add(root, ...groupRow(sel));      // W2 groups (AI-built maps arrive grouped; make your own)
  add(root, adv(section('Transform')));
  if (!multi) {
    add(root, ...[numfield('X (cm)', e.pos[0].toFixed(1), (v) => pose((q) => { q.pos[0] = v; }, 'move')), numfield('Y (cm)', e.pos[1].toFixed(1), (v) => pose((q) => { q.pos[1] = v; }, 'move')),
      numfield('Z (cm)', e.pos[2].toFixed(1), (v) => pose((q) => { q.pos[2] = v; }, 'move')), numfield('Turn (°)', (e.yaw || 0).toFixed(1), (v) => pose((q) => { q.yaw = v; }, 'rotate')),
      numfield('Size (1 = normal)', e.scale[0].toFixed(2), (v) => pose((q) => { q.scale = [v, v, v]; }, 'scale'), { min: 0.01 })].map((r, k) => Object.assign(r, { title: POSE_TIPS[k] })).map(adv));      // S191 hover texts
    // tilt (user 2026-10-19: a pin stuck against a paper bag, a fan blowing up a slope): the game's pitch / roll, kept when the object is moved
    const t = e.tilt || [0, 0];
    const tiltRow = h('div', { class: 'tiltrow' }, numfield('Tilt forward / back (°)', (+t[0]).toFixed(1), (v) => pose((q) => { q.tilt = [v, (q.tilt || [0, 0])[1]]; }, 'tilt')),
      numfield('Tilt sideways (°)', (+t[1]).toFixed(1), (v) => pose((q) => { q.tilt = [(q.tilt || [0, 0])[0], v]; }, 'tilt')),
      t[0] || t[1] ? button('Stand straight', () => pose((q) => { q.tilt = [0, 0]; }, 'stand straight'), 'mini') : null);
    if (t[0] || t[1]) add(root, tiltRow); else S._tiltRow = tiltRow;      // tilted: shown here; else under More actions (2026-11-30)
    // an uneven size on a creature or a thing Pikmin carry (user 2026-10-29: "the hitbox stretches different than the enemy"): the game stretches its
    // model part by part along the part's own axes, but its hitbox balls grow only by the SMALLEST of the three sizes and capsules by the smaller of
    // X / Y (UE 4.26 USphereComponent / UCapsuleComponent); the Empress Bulblax's hitbox is 10 balls - at 4.5 x 1 x 1 it stays normal size
    const sc = e.scale || [1, 1, 1];
    if (e.kind === 'game' && ['Enemy', 'Treasure', 'Pikmin', 'NPC', 'Pellet', 'Item'].includes(e.category) && (Math.abs(sc[0] - sc[1]) > 1e-3 || Math.abs(sc[1] - sc[2]) > 1e-3)) {
      const big = Math.max(...sc), small = Math.min(...sc);
      add(root, h('div', { class: 'lvl-warn' }, 'Uneven size (' + sc.map((v) => (+v).toFixed(2)).join(' x ') + '): in the game its hitbox (balls and capsules) only grows by the smallest size, ' + (+small).toFixed(2) +
        ' - Pikmin hit, grab and get eaten by a body that does not match the model.'),
        h('div', { class: 'row' }, button('Make it even (' + (+big).toFixed(2) + ')', () => pose((q) => { q.scale = [big, big, big]; }, 'even size'), 'mini primary'),
          button('Even at ' + (+small).toFixed(2), () => pose((q) => { q.scale = [small, small, small]; }, 'even size'), 'mini')));
    }
  }
  // user 2026-11-30 ("hide buttons that arent needed"): the everyday actions stay; the rest folds under More actions (opened once, it stays open)
  const tilt = S._tiltRow; S._tiltRow = null;
  add(root, h('div', { class: 'row' }, button('Duplicate', () => C.ents.duplicateSelected()), button('Drop to ground', () => C.ents.dropToGround()), button('Focus', () => focusEntity(e.id)), button('Delete', () => C.ents.deleteSelected(), 'danger')),
    ...foldSection('More actions', [tilt,
      S.terrain && e.kind !== 'module' ? h('div', { class: 'row' }, button('Flatten the ground under it', () => C.flattenUnder(sel)), Object.assign(button('Ground meets it', () => C.groundMeets(sel)), { title: 'The ground goes up or down to the foot of this object / model, along its own outline (W3)' })) : null,
      h('div', { class: 'row' }, button('Mirror X', () => C.ents.mirrorSelected('x')), button('Mirror Y', () => C.ents.mirrorSelected('y')), button('Array…', () => arrayDialog())),
      e.cls ? h('div', { class: 'row' }, button('Select all like this (' + V1.likeThis(e).length + ')', () => V1.selectAllLike(e)), e.kind === 'game' ? button('Swap for…', () => V1.swapDialog(sel)) : null) : null,
      !multi && e.kind === 'game' && e.cls ? h('div', { class: 'row' }, button('Export parameter code', () => exportParamCode(e))) : null], { what: 'tilt, mirror, copies in a row, swap, ground under it ...' }));
  if (multi) add(root, h('div', { class: 'row' }, ['x', 'y', 'z'].map((ax) => h('span', {}, 'align ' + ax + ': ', button('min', () => C.ents.alignSelected(ax, 'min'), 'mini'), button('mid', () => C.ents.alignSelected(ax, 'mid'), 'mini'), button('max', () => C.ents.alignSelected(ax, 'max'), 'mini')))));
  if (e.kind !== 'module' && e.marker !== 'note') add(root, ...arrangePanel(e, sel));
  // properties
  const edit = (patch, label = 'edit') => {
    const before = sel.map((q) => JSON.parse(JSON.stringify(q.props || {})));
    sel.forEach((q) => { q.props = Object.assign(q.props || {}, patch); });
    const after = sel.map((q) => JSON.parse(JSON.stringify(q.props)));
    pushUndo({ label, undo: () => { sel.forEach((q, i) => (q.props = JSON.parse(JSON.stringify(before[i])))); markDirty('json'); }, redo: () => { sel.forEach((q, i) => (q.props = JSON.parse(JSON.stringify(after[i])))); markDirty('json'); } });
    markDirty('json'); emit('entity-edited');
  };
  const p = e.props || {};
  if (!multi && e.kind === 'game') add(root, isNumGate(e) ? numGateEditor(e, edit) : isCamp(e) ? campGuardEditor(e, edit) : connectionsPanel(e));   // 2026-12-05 a numbered gate: its counting list in place of Connections
  if (!multi && isSpawnPoint(e)) add(root, spawnPanel(e));     // a base: unlocks when the enemies in its list are defeated (right under Connections)
  if (e.kind === 'game') {
    // 2026-11-30 (plain words for beginners): How many / Here / Comes back; the spread of several copies folded
    const nightMap = !!(S.project.slot && S.project.slot.mode === 'night');
    const nightOf = (q) => ((q.birthCond || []).some((c) => /Night/.test(c)) ? (q.nightMission ?? 0) : null);
    const curNight = typeof C.ents.nightFilter === 'number' ? C.ents.nightFilter : 0;
    add(root, section('When and how many'),
      tip(numfield('How many', p.num ?? 1, (v) => edit({ num: Math.max(1, Math.round(v)) }, 'count'), { min: 1 }), 'How many of these appear here (spread around this spot).'),
      (p.num ?? 1) > 1 ? tip(numfield('Spread (cm)', p.radius ?? 300, (v) => edit({ radius: v }, 'radius')), 'How far apart they appear when there is more than one (cm).') : null,
      // user 2026-12-03: "Make this simpler for only at night or at day": a day map has no day / night row (everything in it is by day); a night map
      // asks one thing - only in the night you are looking at (top bar Night 1 / 2 / 3), or every night
      nightMap ? tip(select('At night', [{ value: 'one', label: 'only in night ' + (nightOf(p) ?? curNight) }, { value: 'all', label: 'every night' }], nightOf(p) == null ? 'all' : 'one',
        (v) => { const others = (p.birthCond || []).filter((c) => !/Night/.test(c)); edit(v === 'all' ? { birthCond: others, _birthEdited: true } : { birthCond: [...others, 'NightAdventurePattern'], nightMission: nightOf(p) ?? curNight, _birthEdited: true }, 'which night'); }),
        'This map has three night expeditions (Night 0 / 1 / 2 on the top bar). Only in one night, or in all three.') : null,
      adv(tip(select('Comes back', [{ value: 'ERebirthType::NoRebirth', label: 'never' }, { value: 'ERebirthType::AlwaysRebirth', label: 'every day' }, { value: 'ERebirthType::RebirthLater', label: 'after a few days' }, { value: 'ERebirthType::RebirthFullExplore', label: 'when the area is fully explored' }], p.rebirth || 'ERebirthType::NoRebirth', (v) => edit({ rebirth: v }, 'respawn')), 'Does it come back after the Pikmin beat / collect it?')),
      null);
    if (e.category === 'Enemy' && !multi) add(root, wakeRow(e));        // sleep rules belong with the spawn settings (user 2026-10-21)
    if (!multi) { const ms = (S.project.messages || []).filter((m) => (m.when || {}).box === e.id);       // a Messages-tab area box (2026-11-16)
      if (ms.length) add(root, h('div', { class: 'insblock' }, h('div', { class: 'hint keep' }, 'This area shows ' + (ms.length === 1 ? 'a message' : ms.length + ' messages') + ' when the captain walks in: "' + ((ms[0].pages || [''])[0] || '').slice(0, 50) + '"'),
        h('div', { class: 'row' }, button('Open in Messages', () => window.P4.showRight('Messages'), 'mini')))); }
    if (!multi) add(root, V1.mainSettings(e, edit));
    if (!multi && /\/GDownWall/.test(e.cls || '')) add(root, typeSettingRow(e, 'squashWeight'));          // user 2026-11-16: squashable bag weight
    if (!multi && /\/GPullNekko/.test(e.cls || '')) add(root, typeSettingRow(e, 'pullEnergy'), typeSettingRow(e, 'pullSlots'));   // potted plant strength
    if (!multi) { const tb = V1.tideBlock(e); if (tb) add(root, tb); }
    add(root, e.category === 'Enemy' || CONTAINER.test(e.cls || '') ? null : contentsEditor(e, p, edit), adv(condEditor(e, p, edit)));      // an enemy's drop list is edited in 'Drops of this enemy' (same bytes; user 2026-10-21)
    if (!multi && e.category !== 'Enemy' && !V1.isPathObject(e)) add(root, V1.dropsEditor(e, edit));
    if (!multi && e.category === 'Enemy') add(root, V1.territoryField(e, edit));
    if (!multi && /VarGate/.test(e.cls || '')) add(root, V1.gateLengthField(e, edit));
    if (!multi && e.category === 'Enemy') add(root, V1.dropsEditor(e, edit), V1.enemyStats(e), h('div', { class: 'row' }, button('All settings of this enemy type…', () => window.P4.enemiesWindow(e.cls))));
    if (!multi && V1.isPathObject(e)) add(root, V1.pathEditor(e, edit));
    if (!multi) add(root, adv(V1.paramsEditor(e, edit)));
    if (/PullNekko\/GTekP4flukeweed/.test(e.cls || '')) {
      // Apex Flukeweed: what it holds and how many Winged Pikmin must hang on before it comes out (0 = the item's carry weight, at most 100).
      // Item list = apex-framework/enemies/flukeweed.enemy.json pull.items (keep in the same order).
      // every item / creature of the game (user 2026-11-11), the list of the Flukeweed definition (/api/flukeweed-items = apexfw/flukeitems.py)
      add(root, section('Flukeweed'),
        flukeHolds(p, edit),
        numfield('Winged Pikmin needed (0 = item weight)', p.pullNeed ?? 0, (v) => edit({ pullNeed: Math.max(0, Math.min(100, Math.round(v))) }, 'flukeweed need'), { min: 0 }),
        h('div', { class: 'hint' }, 'Once that many Winged Pikmin hang on, the pull plays 3 times and it pops out. Fewer: nothing happens. A counter above it shows holding / needed.'));
    }
    if (!multi && window.P4.C.ents.digOf(e.id)) add(root, gameDigRow(e));
    else if (buryInfo(e)) add(root, buriedEditor(e, p, edit));
    if (e.category === 'Enemy') add(root, ambushEditor(e, p, edit), adv(h('div', { class: 'hint' }, 'What an enemy TYPE drops when it dies is a table (Build ▸ Game data ▸ Spreadsheet ▸ "Enemy item drops"); for items released by eggs, pots, jellies and spawners use "Contents" above. Territory and search ranges are in "All parameters" below.')));
  }
  if (e.kind === 'mesh') add(root, section('Mesh'), select('Collision', [{ value: 'complex', label: 'exact (triangles)' }, { value: 'box', label: 'bounding box' }, { value: 'none', label: 'none' }], p.collision || 'complex', (v) => edit({ collision: v }, 'collision')),
    select('Surface', TAG_NAMES.slice(1), p.terrainTag || 'Stone', (v) => edit({ terrainTag: v }, 'surface')),
    h('div', { class: 'row' }, h('label', {}, 'Game material'), button((p.material || 'automatic').split('/').pop().slice(0, 28), async () => { const r = await pickMaterial(p.material || ''); if (r !== null) { edit({ material: r || undefined }, 'material'); } })),
    // S101 (2026-10-24: a generated map's models were merged into one piece -> 'split option')
    h('div', { class: 'row', title: 'Gives every separate part of this model (each tower, wall part, ramp ...) its own object you can move, turn, copy or delete. Nothing moves; Undo joins them again. The game build joins pieces of one model again, so building stays as fast.' }, button(multi ? 'Split the selected models into pieces' : 'Split into pieces', () => splitModels(S.selection.map(entityById).filter((x) => x && x.kind === 'mesh')), 'mini primary'),
      p.splitFrom ? button('Select all ' + S.project.entities.filter((x) => x.props && x.props.splitFrom === p.splitFrom).length + ' pieces of this model', () => setSelection(S.project.entities.filter((x) => x.props && x.props.splitFrom === p.splitFrom).map((x) => x.id)), 'mini') : null,
      S.selection.filter((id) => (entityById(id) || {}).kind === 'mesh').length >= 2 ? button('Join the selected into one model', () => joinModels(S.selection.map(entityById).filter((x) => x && x.kind === 'mesh')), 'mini') : null),
    null);
  if (isNumGate(e) && multi) add(root, numGateEditor(e, edit));  // S94: what the numbered gate counts, its box, wait time (single: under Connections)
  if (e.kind === 'prop' && e.meshPkg) {                 // S78: most game rocks / coral have no collision model of their own: 'automatic' uses their shape
    const info = h('div', { class: 'hint keep propcoll' }, '…');
    const show = (v) => fetch('/api/prop-collision?pkg=' + encodeURIComponent(e.meshPkg) + '&setting=' + v).then((x) => x.json()).then((r) => { info.textContent = 'In the game: ' + r.text; }).catch(() => {});
    const poseRow = h('div', { class: 'row' });
    fetch('/api/prop-pose?pkg=' + encodeURIComponent(e.meshPkg)).then((x) => x.json()).then((r) => {
      if (!r.pose) return;
      poseRow.replaceChildren(button('Lay it like the game', () => {            // S83: the model is made to lie tipped over / upside down (open where the ground hides it)
        const s = (e.scale || [1, 1, 1])[2], g = C.ents.groundZ(e.pos[0], e.pos[1]);
        C.ents._transformCommand([e], (x) => { x.tilt = [r.pose.pitch, r.pose.roll]; if (g != null && isFinite(g)) x.pos[2] = g - r.pose.sink * s; }, 'lay like the game');
      }, 'mini'), h('span', { class: 'hint keep' }, 'The game lays this model ' + (Math.abs(r.pose.roll) > 120 || Math.abs(r.pose.pitch) > 120 ? 'upside down' : 'tipped over') + ', partly in the ground - it is open where the ground hides it.'));
    }).catch(() => {});
    add(root, poseRow);
    add(root, section('Collision'), select('Collision', [{ value: 'game', label: 'automatic' }, { value: 'shape', label: 'its own shape (solid)' }, { value: 'none', label: 'none (walk through)' }],
      p.collision || 'game', (v) => { edit({ collision: v }, 'collision'); show(v); }), info);
    show(p.collision || 'game');
  }
  if (e.kind === 'module') add(root, section('Module'), h('div', { class: 'row' }, button('Snap to nearest connector', () => snapModule(e))), h('div', { class: 'hint' }, (e.connectors || []).length + ' connectors. Turn it 90° with R or ⟳ Turn (Modules).'));
  if (e.marker === 'note') {                        // S126: an editor-only note: just its text
    const ta = h('textarea', { style: { width: '100%', height: '70px' } }, (e.props && e.props.text) || '');
    ta.addEventListener('change', () => { const old = (e.props || {}).text, nw = ta.value; const set = (v) => { e.props = Object.assign(e.props || {}, { text: v }); C.ents.remove(e.id); C.ents.add(e); C.ents.refreshSelection(); markDirty('json'); emit('entity-edited'); }; set(nw); pushUndo({ label: 'note text', undo: () => set(old), redo: () => set(nw) }); });
    add(root, Object.assign(section('Note'), { title: 'only in the editor, never in the game' }), ta);
    return root;
  }
  if (e.marker) add(root, select('Marker type', [{ value: 'player_start', label: 'Captain starts here', glyph: '' }, { value: 'oatchi_start', label: 'Oatchi starts here (editor only)', glyph: '' }, { value: 'ship', label: 'Ship (editor only - place a Base for the game)', glyph: '' }, { value: 'cave_exit', label: 'Cave exit (editor only)', glyph: '' }, { value: 'camera_bookmark', label: 'Camera bookmark', glyph: '' }], e.marker, (v) => { e.marker = v; C.ents.rebuildAll(); markDirty('json'); }));
  add(root, section('Notes'), h('textarea', { style: { width: '100%', height: '60px' }, oninput: (ev) => edit({ notes: ev.target.value }, 'notes') }, p.notes || ''));
  return root;
}
// S106 Arrange: copies along a line (click its end), spread evenly, circle, grid, natural look - each one Undo step
const AO = () => (S.arrange ||= { spacing: 300, face: false, turn: false, size: 0, gridSpacing: 300, radius: 0, ringFace: 'out', fillCount: 10, fillSpacing: 200, ringCount: 8 });
let pickLine = null;
function showPickLine(a, b) {
  if (pickLine) { C.vp.helpers.remove(pickLine); pickLine.geometry.dispose(); pickLine = null; }
  if (!a || !b) return;
  const o = AO(), pl = AR.along(a, b, o.spacing), pts = [U2V(a[0], a[1], a[2] + 30), U2V(b[0], b[1], b[2] + 30)];
  const g = new THREE.BufferGeometry().setFromPoints(pts.concat(pl.flatMap((q) => { const z = C.tv.heightAt(q.x, q.y) + 30; return [U2V(q.x - 40, q.y, z), U2V(q.x + 40, q.y, z), U2V(q.x, q.y - 40, z), U2V(q.x, q.y + 40, z)]; })));
  pickLine = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: '#ffe066', depthTest: false })); pickLine.renderOrder = 16; C.vp.helpers.add(pickLine);
  const st = document.getElementById('toolhint'); if (st) st.textContent = 'Click where the line ends: ' + pl.length + ' copies, ' + (Math.hypot(b[0] - a[0], b[1] - a[1]) / 100).toFixed(1) + ' m · Esc = cancel';
}
// S112: the outline of the area to fill while its corners are clicked
export function showPickPoly(pts, hover, what = 'fill it', open = false) {      // open: a line (W4 Along a line), not an area
  if (pickLine) { C.vp.helpers.remove(pickLine); pickLine.geometry.dispose(); pickLine = null; }
  const all = hover ? pts.concat([hover]) : pts; if (!all.length) return;
  const seg = []; for (let k = 0; k < all.length; k++) { const a = all[k], b = all[(k + 1) % all.length]; if (k === all.length - 1 && (all.length < 3 || open)) break; seg.push(U2V(a[0], a[1], a[2] + 30), U2V(b[0], b[1], b[2] + 30)); }
  for (const p of pts) seg.push(U2V(p[0] - 50, p[1], p[2] + 30), U2V(p[0] + 50, p[1], p[2] + 30), U2V(p[0], p[1] - 50, p[2] + 30), U2V(p[0], p[1] + 50, p[2] + 30));
  pickLine = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(seg), new THREE.LineBasicMaterial({ color: '#ffe066', depthTest: false })); pickLine.renderOrder = 16; C.vp.helpers.add(pickLine);
  const st = document.getElementById('toolhint'); if (st) st.textContent = pts.length + (open ? ' point(s) · click more points' : ' corner(s) · click more corners') + ' · Enter = ' + what + ' · Esc = cancel';
}
// the new copies lean with the ground when ticked (one Undo step together with making them)
function leanCopies(out, label) {
  if (!AO().lean || !out.length) return;
  const keep = S.selection.slice(); setSelection(out.map((c) => c.id));
  if (C.ents.leanWithGround(1)) mergeUndo(2, label);
  setSelection(keep);
}
// S123: copies in a ring round a clicked middle, through the object itself ('How many' in the ring counts the object too)
export function ringAround(e, c) {
  const o = AO(), n = Math.max(2, Math.round(o.ringCount)), R = Math.hypot(e.pos[0] - c[0], e.pos[1] - c[1]);
  if (R < 50) { log('click a point further away from it: that is the middle of the circle', 'warn'); return []; }
  const a0 = Math.atan2(e.pos[1] - c[1], e.pos[0] - c[0]), nat = AR.natural(n, { size: o.size, seed: Math.floor(Math.random() * 1e6) }), places = [];
  for (let k = 1; k < n; k++) {
    const a = a0 + k * 2 * Math.PI / n, deg = a * 180 / Math.PI;
    places.push({ x: c[0] + Math.cos(a) * R, y: c[1] + Math.sin(a) * R, yaw: o.ringFace === 'out' ? deg : o.ringFace === 'in' ? deg + 180 : (e.yaw || 0) + (deg - a0 * 180 / Math.PI), scale: nat[k].scale });
  }
  const out = C.ents.copiesAt(e, places, 'copies in a circle');
  leanCopies(out, 'copies in a circle');
  log(out.length + ' copies of ' + (e.name || 'it') + ' in a circle ' + (R / 100).toFixed(1) + ' m round the middle', 'ok');
  return out;
}
export function fillAreaWith(e, poly) {
  const o = AO(), pos = AR.fillPoly(poly, Math.round(o.fillCount), o.fillSpacing, Math.floor(Math.random() * 1e6)), nat = AR.natural(pos.length, { turn: o.turn, size: o.size, seed: Math.floor(Math.random() * 1e6) });
  if (!pos.length) { log('nothing fits in that area', 'warn'); return []; }
  const out = C.ents.copiesAt(e, pos.map((p, k) => ({ x: p[0], y: p[1], yaw: nat[k].yaw, scale: nat[k].scale })), 'fill an area');
  leanCopies(out, 'fill an area');
  log(out.length + ' copies of ' + (e.name || 'it') + ' in the area' + (out.length < o.fillCount ? ' (only ' + out.length + ' fit ' + (o.fillSpacing / 100) + ' m apart)' : ''), 'ok');
  return out;
}
function startFill(e) {
  const pts = [];
  const arm = () => {
    S.pickMove = (p) => showPickPoly(pts, p);
    S.pickPoint = (p) => { pts.push(p); showPickPoly(pts, null); arm(); };
    S.pickEnter = () => { showPickPoly([], null); if (pts.length < 3) { log('an area needs at least 3 corners', 'warn'); return; } fillAreaWith(e, pts.map((p) => [p[0], p[1]])); };
  };
  arm(); log('click the corners of the area to fill, then press Enter (Esc cancels)');
}
export function copiesAlongTo(e, b) {
  const o = AO(), nat = AR.natural(64, { turn: o.turn, size: o.size, seed: Math.floor(Math.random() * 1e6) });
  const places = AR.along(e.pos, b, o.spacing).map((q, k) => ({ x: q.x, y: q.y, yaw: o.face ? q.yaw : nat[k % 64].yaw, scale: nat[k % 64].scale }));
  const out = C.ents.copiesAt(e, places);
  leanCopies(out, 'copies along a line');
  log(out.length + ' copies of ' + (e.name || 'it') + ' along the line (' + (o.spacing / 100) + ' m apart)', 'ok');
  return out;
}
// S120: lean with the slope under them (rocks, plants, treasures on a hill) / stand up straight again
const leanRow = () => h('div', { class: 'row' }, button('Lean with the ground', () => { const n = C.ents.leanWithGround(1); log(n ? n + ' object(s) lean with the ground now' : 'nothing on the ground selected', n ? 'ok' : 'warn'); }, 'mini'),
  button('Stand straight', () => C.ents._transformCommand(S.selection.map(entityById).filter(Boolean), (q) => { q.tilt = [0, 0]; }, 'stand straight'), 'mini'),
  button('Turn to face a point…', () => startFace(), 'mini'));
// S121: click a point - the selected objects turn to face it (enemies facing the way in, a row of statues facing the middle); one Undo step
function startFace() {
  log('click the point they should face (Esc cancels)');
  S.pickMove = (p) => { const st = document.getElementById('toolhint'); if (st && p) st.textContent = 'Click the point they should face · Esc = cancel'; };
  S.pickPoint = (p) => faceTo(p);
}
export function faceTo(p) {
  C.ents.arrangeSelected((l) => l.map((q) => (Math.hypot(p[0] - q.pos[0], p[1] - q.pos[1]) < 1 ? {} : { yaw: Math.atan2(p[1] - q.pos[1], p[0] - q.pos[0]) * 180 / Math.PI })), 'turn to face a point');
  log(S.selection.length + ' object(s) now face that point', 'ok');
}
function arrangePanel(e, sel) {
  const o = AO(), out = [], multi = sel.length > 1;     // S149 folded under its title (it is long; most edits do not need it)
  const setO = (k, v) => { o[k] = v; };
  if (!multi) {
    out.push(h('div', { class: 'row' }, button('Copies along a line…', () => {
      log('click where the line of copies ends (Esc cancels)');
      S.pickMove = (p) => showPickLine(p ? e.pos : null, p);
      S.pickPoint = (p) => { showPickLine(null); copiesAlongTo(e, p); };
    }, 'primary'), h('span', { class: 'muted small' }, 'then click where the line ends')),
    slider('Every', o.spacing / 100, 0.5, 20, 0.25, (v) => setO('spacing', v * 100), (v) => (+v).toFixed(2) + ' m'),
    checkbox('Copies face along the line', o.face, (v) => setO('face', v)),
    h('div', { class: 'row' }, button('Copies in a circle…', () => { log('click the middle of the circle (Esc cancels)'); S.pickMove = null; S.pickPoint = (p) => ringAround(e, p); }), h('span', { class: 'muted small' }, 'then click its middle')),
    slider('How many in the circle', o.ringCount, 3, 40, 1, (v) => setO('ringCount', v)),
    select('They face', [{ value: 'out', label: 'out' }, { value: 'in', label: 'the middle' }, { value: 'keep', label: 'turned with the circle' }], o.ringFace, (v) => setO('ringFace', v)),
    h('div', { class: 'row' }, button('Fill an area with copies…', () => startFill(e)), h('span', { class: 'muted small' }, 'click its corners, then Enter')),
    slider('How many', o.fillCount, 2, 100, 1, (v) => setO('fillCount', v)),
    slider('At least apart', o.fillSpacing / 100, 0.5, 20, 0.25, (v) => setO('fillSpacing', v * 100), (v) => (+v).toFixed(2) + ' m'),
    h('div', { class: 'muted small' }, 'All copies'),
    checkbox('Random turn', o.turn, (v) => setO('turn', v)),
    slider('Random size', o.size * 100, 0, 50, 5, (v) => setO('size', v / 100), (v) => (+v ? '± ' + v + ' %' : 'off')),
    checkbox('Lean with the ground', !!o.lean, (v) => setO('lean', v)),
    h('div', { class: 'muted small' }, 'This object'),
    leanRow());
    return foldSection('Arrange', out, { what: multi ? 'spread, circle, grid, random turn ...' : 'copies in a line, a circle or an area ...' });
  }
  const A = (fn, label) => () => C.ents.arrangeSelected(fn, label);
  const P = (list) => list.map((q) => [q.pos[0], q.pos[1]]);
  out.push(h('div', { class: 'row' }, button('Spread evenly', A((l) => AR.spread(P(l)), 'spread evenly'), 'mini'), h('span', { class: 'muted small' }, 'on a line between the two outermost')),
    h('div', { class: 'row' }, button('In a circle', A((l) => AR.ring(P(l), o.radius, o.ringFace === 'keep' ? null : o.ringFace).pos, 'arrange in a circle'), 'mini'), h('span', { class: 'muted small' }, 'evenly round their middle')),
    select('They face', [{ value: 'out', label: 'out' }, { value: 'in', label: 'the middle' }, { value: 'keep', label: 'as they do now' }], o.ringFace, (v) => setO('ringFace', v)),
    slider('Circle size', o.radius / 100, 0, 40, 0.5, (v) => setO('radius', v * 100), (v) => (+v ? (+v).toFixed(1) + ' m' : 'as they stand')),
    h('div', { class: 'row' }, button('In a grid', A((l) => AR.grid(P(l), o.gridSpacing), 'arrange in a grid'), 'mini'), h('span', { class: 'muted small' }, 'rows as square as it gets')),
    slider('Grid spacing', o.gridSpacing / 100, 0.5, 20, 0.25, (v) => setO('gridSpacing', v * 100), (v) => (+v).toFixed(2) + ' m'),
    h('div', { class: 'row' }, button('Random turn', A((l) => AR.natural(l.length, { turn: true, seed: Math.floor(Math.random() * 1e6) }), 'random turn'), 'mini'),
      button('Random size', A((l) => AR.natural(l.length, { size: 0.2, seed: Math.floor(Math.random() * 1e6) }), 'random size'), 'mini'),
      button('Same turn as the first', A((l) => l.map(() => ({ yaw: l[0].yaw || 0 })), 'same turn'), 'mini')),
    leanRow());
  return foldSection('Arrange', out, { what: (multi ? 'spread, circle, grid, random turn' : 'copies in a line, a circle or an area') + '. Things on the ground stay on the ground; each button is one Undo step' });
}

async function arrayDialog() {
  const f = { count: 4, dx: 300, dy: 0, dz: 0 };
  const body = h('div', {}, numfield('Copies', f.count, (v) => (f.count = v)), numfield('Step X (cm)', f.dx, (v) => (f.dx = v)), numfield('Step Y (cm)', f.dy, (v) => (f.dy = v)), numfield('Step Z (cm)', f.dz, (v) => (f.dz = v)));
  if ((await dialog('Array', body, [{ label: 'Cancel', value: null }, { label: 'Create', primary: true, value: 'ok' }])) === 'ok') C.ents.arraySelected(Math.round(f.count), f.dx, f.dy, f.dz);
}

// ---------------------------------------------------------------- Terrain

// ---------------------------------------------------------------- Paint
function fillTags() {
  const T = S.terrain, names = S.project.layers.map((l) => Math.max(0, TAG_NAMES.indexOf(l.tag)));
  for (let id = 0; id < T.n * T.n; id++) { let best = 0, bw = -1; for (let l = 0; l < 8; l++) { const w = l < 4 ? T.splat[0][id * 4 + l] : T.splat[1][id * 4 + l - 4]; if (w > bw) { bw = w; best = l; } } T.tags[id] = T.water[id] ? 8 : names[best]; }
  markDirty('tags'); emit('overlay'); log('surface tags filled from the dominant layer');
}
function autoPaint(ap) {
  const T = S.terrain, n = T.n, cell = T.cell; const old = [T.splat[0].slice(), T.splat[1].slice()];
  const set = (id, l) => { T.splat[0].fill(0, id * 4, id * 4 + 4); T.splat[1].fill(0, id * 4, id * 4 + 4); (l < 4 ? T.splat[0] : T.splat[1])[id * 4 + (l & 3)] = 255; };
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const id = i * n + j, hl = T.h[i * n + Math.max(j - 1, 0)], hr = T.h[i * n + Math.min(j + 1, n - 1)], hu = T.h[Math.max(i - 1, 0) * n + j], hd = T.h[Math.min(i + 1, n - 1) * n + j];
    const slope = Math.atan(Math.hypot((hr - hl) / (2 * cell), (hd - hu) / (2 * cell))) * 57.2958, z = T.h[id];
    set(id, z >= ap.rockAbove ? 6 : slope > ap.steep ? 2 : z < ap.sand ? 3 : slope > ap.steep * 0.6 ? 1 : 0);
  }
  const nw = [T.splat[0].slice(), T.splat[1].slice()];
  C.tv.recolorAll(); markDirty('splat');
  const apply = (s) => { T.splat[0].set(s[0]); T.splat[1].set(s[1]); C.tv.recolorAll(); markDirty('splat'); };
  pushUndo({ label: 'auto-paint', undo: () => apply(old), redo: () => apply(nw) });
  log('auto-paint applied');
}

// join two cave modules: move/rotate the module so its connector meets the closest free connector of another module, facing it
function snapModule(e) {
  const world = (m) => (m.connectors || []).map((c) => { const a = (m.yaw || 0) * Math.PI / 180, ca = Math.cos(a), sa = Math.sin(a); return { x: m.pos[0] + c.loc[0] * ca - c.loc[1] * sa, y: m.pos[1] + c.loc[0] * sa + c.loc[1] * ca, yaw: (m.yaw || 0) + c.yaw }; });
  const mine = world(e); let best = null;
  for (const o of S.project.entities) {
    if (o === e || o.kind !== 'module') continue;
    for (const b of world(o)) for (const a of mine) { const d = Math.hypot(a.x - b.x, a.y - b.y); if (!best || d < best.d) best = { d, a, b }; }
  }
  if (!best) { log('no other module with connectors to snap to', 'warn'); return; }
  const dyaw = ((best.b.yaw + 180) - best.a.yaw);
  const before = { pos: [...e.pos], yaw: e.yaw || 0 };
  e.yaw = (e.yaw || 0) + dyaw;
  const after = world(e); const idx = mine.indexOf(best.a); const a2 = after[idx];
  e.pos = [e.pos[0] + best.b.x - a2.x, e.pos[1] + best.b.y - a2.y, e.pos[2]];
  C.ents.rebuildAll(); markDirty('json'); log('module snapped (moved ' + Math.round(best.d) + ' cm)');
}


// ---------------------------------------------------------------- game rules per object: when it appears / disappears / wakes / sleeps
const COND_HELP = {
  birth: ['CollectUniteOnyon', 'MorePikminNumber', 'LessPikminNumber', 'QuestOrder', 'QuestClear', 'MoreRescuerNumber', 'NoRescueSurvivor', 'RescueSurvivor', 'MoreRescuerLeafNumber', 'MoreRescuerNpcNumber', 'ResistActorGlobalId', 'UnclearCaveAfterEnding',
    'NightAdventurePattern', 'OnlyDaytime', 'ExploreRateNotLessThen', 'ExploreRateLessThen', 'RematchVsGame', 'SpecifiedDay', 'LessMaxPikminLimit', 'QuestActive', 'UnionPikmin'],
  wake: ['TimeCourse', 'WaterBoxFluctuation', 'DayEndStart', 'QuestEvent'],
};
COND_HELP.erase = COND_HELP.birth; COND_HELP.sleep = COND_HELP.wake;
const COND_HINT = {
  MorePikminNumber: 'needs at least N Pikmin (number; colour optional)', LessPikminNumber: 'fewer than N Pikmin', QuestOrder: 'quest (name) is ordered', QuestClear: 'quest (name) is cleared', QuestActive: 'quest (name) is active',
  SpecifiedDay: 'on day N', OnlyDaytime: 'only in the daytime', NightAdventurePattern: 'night mission pattern N', ExploreRateNotLessThen: 'explored at least N %', ExploreRateLessThen: 'explored less than N %', LessMaxPikminLimit: 'Pikmin limit below N',
  QuestEvent: 'quest event id (number)', DayEndStart: 'at the start of day end', TimeCourse: 'time of day course', WaterBoxFluctuation: 'water level changes',
};
// names shown in the condition dropdown (the game's own name is the hover text)
const COND_NAME = {
  CollectUniteOnyon: 'Onions joined', MorePikminNumber: 'at least N Pikmin', LessPikminNumber: 'fewer than N Pikmin', QuestOrder: 'quest ordered', QuestClear: 'quest cleared',
  MoreRescuerNumber: 'at least N rescued', NoRescueSurvivor: 'castaway not rescued', RescueSurvivor: 'castaway rescued', MoreRescuerLeafNumber: 'at least N leafling castaways rescued',
  MoreRescuerNpcNumber: 'at least N crew rescued', ResistActorGlobalId: 'object id N', UnclearCaveAfterEnding: 'cave not cleared after the ending', NightAdventurePattern: 'night mission pattern N',
  OnlyDaytime: 'daytime only', ExploreRateNotLessThen: 'explored at least N %', ExploreRateLessThen: 'explored less than N %', RematchVsGame: 'Dandori battle rematch', SpecifiedDay: 'on day N',
  LessMaxPikminLimit: 'Pikmin limit below N', QuestActive: 'quest active', UnionPikmin: 'Pikmin type joined',
  TimeCourse: 'time of day', WaterBoxFluctuation: 'water level changes', DayEndStart: 'day end starts', QuestEvent: 'quest event N',
};
const condOptions = (kind, cur) => [...new Set([...COND_HELP[kind].filter((c) => c !== 'NightAdventurePattern'), cur].filter(Boolean))].map((c) => h('option', { value: c, selected: c === cur, title: c }, COND_NAME[c] || c));
let questNames = null;
function condEditor(e, p, edit) {
  const root = h('div', {}, Object.assign(section('When it is there'), { title: 'Rules: when it appears, disappears, wakes up or sleeps' }),
    h('div', { class: 'hint' }, 'The game\'s own conditions per object (like the quest-gated objects of the story). "Appears only when" and "Disappears when" use the full list (Pikmin counts, quests, day, explored %); "Wakes / sleeps when" use quest events and time.'));
  let base = p.conds || { birth: [], erase: [], wake: [], sleep: [] };
  const conds = () => JSON.parse(JSON.stringify(p.conds || base));
  if (!p.conds && e.props && e.props._source && !e._condsLoaded) {          // imported object: show (and start editing from) its original conditions
    fetch('/api/project/' + encodeURIComponent(S.name) + '/conds', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e }) }).then((r) => r.json())
      .then((c) => { if (c && !c.error && Object.values(c).some((l) => l.length)) { e._condsLoaded = c; root.replaceWith(condEditor(e, p, edit)); } });
  }
  if (!p.conds && e._condsLoaded) base = e._condsLoaded;
  const titles = { birth: 'Appears only when', erase: 'Disappears when', wake: 'Wakes up when', sleep: 'Goes to sleep when' };
  const dl = h('datalist', { id: 'quest-names' });
  if (!questNames) fetch('/api/quests').then((r) => r.json()).then((L) => { questNames = L.map((x) => x.key); dl.replaceChildren(...L.map((x) => h('option', { value: x.key, label: x.title || '' }))); }).catch(() => {}); else dl.replaceChildren(...questNames.map((n) => h('option', { value: n })));
  root.append(dl);
  for (const kind of ['birth', 'erase', 'wake', 'sleep']) {
    const list = ((p.conds || base)[kind]) || [];
    if ((kind === 'wake' || kind === 'sleep') && e.category !== 'Enemy' && !list.length) continue;      // 2026-11-30: only creatures wake up and sleep
    // the night pattern is not shown here (user 2026-12-03: "dont have both these since they are the same"): the "At night" row above sets it
    const shown = list.filter((c) => c.c !== 'NightAdventurePattern');
    if (shown.length) root.append(h('div', { class: 'hint keep condtitle', style: { marginTop: '6px', fontWeight: 'bold' } }, titles[kind] + ':'));     // the title says which list the rows below belong to
    list.forEach((c, i) => {
      if (c.c === 'NightAdventurePattern') return;
      const upd = (patch) => { const cc = conds(); Object.assign(cc[kind][i], patch); edit({ conds: cc }, 'rules'); };
      root.append(h('div', { class: 'row condrow' },
        h('select', { style: { flex: '1 1 140px', minWidth: '120px' }, title: 'game condition: ' + c.c, onchange: (ev) => upd({ c: ev.target.value }) }, condOptions(kind, c.c)),
        h('input', { type: 'number', value: c.i ?? 0, title: COND_HINT[c.c] || 'number', style: { width: '70px' }, onchange: (ev) => upd({ i: parseInt(ev.target.value, 10) || 0 }) }),
        h('input', { type: 'text', value: c.n && c.n !== 'None' ? c.n : '', placeholder: 'quest name', list: 'quest-names', style: { width: '120px' }, onchange: (ev) => upd({ n: ev.target.value || 'None' }) }),
        c.n && c.n !== 'None' ? button('→', () => window.P4.questsWindow(c.n), 'mini') : null,
        (kind === 'birth' || kind === 'erase') ? select('', ['Undef', 'Red', 'Blue', 'Yellow', 'Purple', 'White', 'Rock', 'Wing', 'Ice', 'Photon'].map((x) => ({ value: x, label: x === 'Undef' ? 'any Pikmin' : x === 'Photon' ? 'Glow' : x, img: V1.pikminPic(x), glyph: '' })), c.col || 'Undef', (v) => upd({ col: v })) : null,
        button('✕', () => { const cc = conds(); cc[kind].splice(i, 1); edit({ conds: cc }, 'rules'); setSelection([...S.selection]); }, 'mini')));
      if (COND_HINT[c.c]) root.append(h('div', { class: 'hint' }, '   ' + COND_HINT[c.c]));
    });
    root.append(h('div', { class: 'row' }, button('+ ' + titles[kind].toLowerCase(), () => { const cc = conds(); cc[kind] ||= []; cc[kind].push({ c: COND_HELP[kind][kind === 'wake' || kind === 'sleep' ? 3 : 17], i: 0, n: 'None', col: 'Undef' }); edit({ conds: cc }, 'rules'); setSelection([...S.selection]); }, 'mini')));
  }
  return root;
}


// ---------------------------------------------------------------- contents (what an object releases) and buried treasures
let _choices = null;
function contentsEditor(e, p, edit) {
  const root = h('div', {});
  api.placeSlots(e.cls).then(async (slots) => {
    if (!slots.length) return;
    _choices ||= await api.placeChoices();
    // wild Pikmin / sprout spawners (GNoraSpawner*): the slots are the game's RandomActorSpawnList (SDK FNoraSpawnerAIParameter), not a release on
    // plucking - most game spawners list a Nectar egg + a Honeywisp there (user 2026-12-05: "it says that it releases this? Is that correct")
    if (/\/GNoraSpawner/.test(e.cls || '')) root.append(section('Random extras'), h('div', { class: 'hint' }, 'Extra things the game may put at this spot as well (its random-spawn list; most game spots list a Nectar egg and a Honeywisp). Plucking the Pikmin does not release them.'));
    else root.append(Object.assign(section('Contents'), { title: 'what it releases' }), h('div', { class: 'hint' }, 'This object holds ' + slots.length + ' item slot' + (slots.length > 1 ? 's' : '') + ' in the game. Pick what each slot releases (honey, parts, survivors, eggs, treasures, enemies ...).'));
    const nice = (c) => ((V1.LIB && V1.LIB.byCls.get(c.cls)) || {}).name || c.name;      // 'Nectar egg', not 'GEgg'
    slots.forEach((s, i) => {
      const cur = (p.contents && p.contents[i]) || s.cls;
      const opts = _choices.some((c) => c.cls === cur) ? _choices : [{ cls: cur, name: cur.split('/').pop().split('.')[0] }, ..._choices];
      root.append(select('Slot ' + (i + 1), opts.map((c) => ({ value: c.cls, label: nice(c), ...V1.clsPic(c.cls) })), cur, (v) => { const c = { ...(p.contents || {}) }; c[i] = v; edit({ contents: c }, 'contents'); }));
    });
  }).catch((err) => { root.append(h('div', { class: 'hint keep' }, 'contents: ' + err.message)); });
  return root;
}
// buried (user 2026-10-20 / 2026-10-21: one "Buried" switch on the thing itself - the game's own buried things and the ones you bury look and work the same).
// Game pairs: the game's dig spot right on it is part of it (moves, turns, is copied / deleted with it). Yours: the dig spot is made at build time.
const DIG_SIZE = { GExcavationS: 'small mound', GExcavationM: 'medium mound', GExcavationL: 'large mound', GExcavationUnder: 'hidden underground (nothing shows)', GExcavationUnderS: 'hidden underground, small (nothing shows)', GExcavationOnyon: 'Onion mound' };
const DIG_KEYS = { S: 'GExcavationS', M: 'GExcavationM', L: 'GExcavationL', Under: 'GExcavationUnder', UnderS: 'GExcavationUnderS', Onyon: 'GExcavationOnyon' };
const BURY_HINT = 'Pikmin dig it up. In the 3D view the soil mound shows where it is buried, the thing sits in it like in the game.';
function gameDigRow(e) {
  const ents = window.P4.C.ents, d = ents.digOf(e.id);
  const kind = DIG_SIZE[(d.cls.split('.').pop() || '').replace(/_C$/, '')] || 'dig spot';
  return h('div', {}, checkbox('Buried (Pikmin dig it up)', true, (v) => {
    if (v) return;
    const P = S.project, i = P.entities.indexOf(d);           // un-bury: the game's dig spot is removed (undo puts it back)
    P.entities.splice(i, 1); ents.remove(d.id); markDirty('json'); emit('entities-changed'); setSelection([...S.selection]);
    pushUndo({ label: 'not buried', undo: () => { P.entities.splice(Math.min(i, P.entities.length), 0, d); ents.add(d); markDirty('json'); emit('entities-changed'); setSelection([...S.selection]); },
               redo: () => { P.entities.splice(P.entities.indexOf(d), 1); ents.remove(d.id); markDirty('json'); emit('entities-changed'); setSelection([...S.selection]); } });
    log(e.name + ': not buried any more (dig spot removed)', 'ok');
  }), h('div', { class: 'row' }, h('label', {}, 'Dig spot'), h('span', {}, kind + ' (the game\'s own)')),
  h('div', { class: 'hint' }, BURY_HINT + ' Untick to leave it on the ground.'));
}
// falls from above when the Captain comes near (user 2026-10-21: "it didn't drop from the ceiling"): built as the game's own falling actor spawner
function ambushEditor(e, p, edit) {
  const am = p.ambush || null;
  return h('div', {}, checkbox('Falls from above when the Captain comes near', !!am, (v) => { edit({ ambush: v ? { r: 600, h: 600, v: 0 } : null, dropHeight: 0 }, 'falls from above'); window.P4.C.ents.remake(e); setSelection([...S.selection]); }),
    am ? numfield('When the Captain is this close (m)', +(am.r / 100).toFixed(1), (v) => { edit({ ambush: { ...am, r: Math.max(1, v) * 100 } }, 'ambush distance'); window.P4.C.ents.remake(e); }, { min: 1 }) : null,
    am ? numfield('Falls from this high (m)', +((am.h || 600) / 100).toFixed(1), (v) => { edit({ ambush: { ...am, h: Math.max(0.5, v) * 100 } }, 'ambush height'); window.P4.C.ents.remake(e); }, { min: 0.5 }) : null,
    am ? select('Crushes Pikmin when it lands', [{ value: '', label: 'no' }, { value: 'S', label: 'yes, small area (0.6 m)' }, { value: 'M', label: 'yes, medium area (1.2 m)' }, { value: 'L', label: 'yes, big area (2 m)' }],
      am.crush || '', (v) => { edit({ ambush: { ...am, crush: v || undefined } }, 'crushes when it lands'); window.P4.C.ents.remake(e); }) : null,
    am ? numfield('Extra fall speed (m/s, 0 = just drops)', +((am.v || 0) / 100).toFixed(1), (v) => edit({ ambush: { ...am, v: Math.max(0, v) * 100 } }, 'fall speed'), { min: 0 }) : null,
    am ? h('div', { class: 'hint' }, 'The orange area on the ground is where the Captain (or a Pikmin) sets it off; the dashed line is how high it falls from. Until then it is not there; then it drops down once - the way the game drops fleas. Crushing Pikmin when it lands is not in the game\'s data (planned as a code mod). It then has the normal settings of its kind (its own drops / territory here are not used). Leave room above it (no ceiling right over it).') : null);
}
let _dig = null;
// what shows in the game: the thing's top over the mound's (2026-10-30, the kendama that 'did not keep its rotation' was mostly inside the 50 cm mound)
function pokesHint(e, ents) {
  const el = h('div', { class: 'hint keep' });
  const fill = (tries) => {
    const r = ents.pokesOut(e);
    if (!r) { if (tries > 0) setTimeout(() => fill(tries - 1), 700); return; }
    el.textContent = 'In the game the mound stands ' + Math.round(r.mound) + ' cm high; ' + (r.over > 2 ? 'the top ' + Math.round(r.over) + ' cm of this sticks out above it.' : r.over > -2 ? 'its top just reaches the mound\'s top - little of it shows.' : 'it stays ' + Math.round(-r.over) + ' cm under the mound\'s top - only what reaches out at the sides shows.');
  };
  fill(6);
  return el;
}
function buriedEditor(e, p, edit) {
  const root = h('div', {}), ents = window.P4.C.ents;
  // a game map's hanging treasure: its rope is its own object above it (Giant's Hearth: GRopeBranchSmall 97 cm above the Slapstick Crescent, 16 cm aside;
  // user 2026-12-05 "it hangs from a rope ... but it says hang from rope no?")
  const gameRope = () => p.hung ? null : S.project.entities.find((r) => /\/GRopeBranch(Small)?\./.test(r.cls || '') && Math.hypot(r.pos[0] - e.pos[0], r.pos[1] - e.pos[1]) < 60 && r.pos[2] - e.pos[2] > 40 && r.pos[2] - e.pos[2] < 170);
  let rope = null;
  const draw = async () => {
    rope = gameRope();
    root.replaceChildren(...[checkbox('Buried (Pikmin dig it up)', !!p.buried, (v) => {
      if (v) { const gz = ents.buriedFloorZ(e.pos[0], e.pos[1], e.pos[2]); if (gz != null && isFinite(gz)) e.pos[2] = +gz.toFixed(1); }   // the dig spot is made on the ground (or the soil of a pot / planter) at its point
      edit({ buried: v, ...(v ? { hung: '' } : {}) }, 'buried'); ents.remake(e); setSelection([...S.selection]);
    }),
    p.buried ? null : select('Hanging from a rope', [{ value: '', label: 'no', glyph: '' }, { value: 'Branch', label: 'yes, long rope (like the billiard ball in the Discotheque)' + (rope && !/Small/.test(rope.cls) ? ' - the game\'s rope above it' : ''), glyph: '' }, { value: 'Small', label: 'yes, short rope' + (rope && /Small/.test(rope.cls) ? ' - the game\'s rope above it' : ''), glyph: '' }],
      p.hung || (rope ? (/Small/.test(rope.cls) ? 'Small' : 'Branch') : ''), (v) => {
        if (rope) {                                     // the game's own rope goes; the editor's rope (made at build) takes over, or it drops to the ground
          ents.deleteEntities([rope.id], 'rope');
          if (!v) { const g = ents.groundZ(e.pos[0], e.pos[1], e.pos[2]); if (g != null && isFinite(g)) e.pos[2] = +g.toFixed(1); }
        }
        edit({ hung: v }, 'hanging'); ents.remake(e); draw(); })].filter(Boolean));
    if (!p.buried) return;
    if (/^Under/.test(p.digSize || '') && p.digDz == null) { p.digDz = ents.buryDz(e, p.digSize); markDirty('json'); }   // chosen before the depth was measured
    _dig ||= await api.placeDig();
    root.append(select('Dig spot', Object.keys(_dig.sizes).filter((k) => k !== 'Onyon' || buryInfo(e).size === 'Onyon').map((k) => ({ value: k, label: DIG_SIZE[DIG_KEYS[k]] || k })), p.digSize || buryInfo(e).size, (v) => { edit({ digSize: v, digMound: '', digTag: '', digDz: /^Under/.test(v) ? ents.buryDz(e, v) : null }, 'dig size'); ents.remake(e); }),
      /^Under/.test(p.digSize || '') ? null : h('div', { class: 'row' }, numfield('Height over its dig spot (cm)', +ents.buryDz(e).toFixed(1), (v) => { edit({ digDz: v }, 'height in the mound'); ents.remake(e); }),
        p.digDz != null ? button('Auto', () => { edit({ digDz: null }, 'height in the mound'); ents.remake(e); }, 'mini') : null),
      /^Under/.test(p.digSize || '') ? null : h('div', { class: 'hint' }, 'Auto: like the game\'s own - upright 31 cm on a medium spot, lying on its side 8 cm (Nintendo\'s lying Tasty Shoots: 6 and 10).'),
      /^Under/.test(p.digSize || '') || p.digLook === 'none' ? null : pokesHint(e, ents),
      /^Under/.test(p.digSize || '') ? null : select('Mound look', [{ value: '', label: 'like this map\'s own dig spots' }, { value: 'ground', label: 'like the ground under it (its paint)' }, { value: 'dirt', label: 'dirt' }, { value: 'sand', label: 'sand' }, { value: 'none', label: 'no texture (the mound is not seen)' }],
        p.digLook || '', (v) => { edit({ digLook: v }, 'mound look'); ents.remake(e); }),
      h('div', { class: 'hint' }, /^Under/.test(p.digSize || '') || p.digLook === 'none'
        ? 'Fully hidden: nothing shows on the ground in the game - no mound, no patch, nothing sticks out. Only Pikmin find it (they dig where it is). In the editor: the dashed circle.'
        : BURY_HINT + (p.digLook === 'ground' ? ' The mound gets the texture of the paint right under its point, the way the game\'s own mounds use their area\'s ground (paint that cannot be mixed: like this map\'s own dig spots).' : '') + ' Untick to leave it on the ground.'));       // mound look / ground type removed: the game picks them itself (user 2026-10-21);
  };
  draw();
  return root;
}

// the object's saved settings (the raw byte blocks the game reads in a fixed order) as one commented Python file to share
// (user 2026-10-22: "a button to export the specific parameter code of a specific piece like the wall, with comments so I can share it")
async function exportParamCode(e) {
  try {
    const r = await api.post('/api/project/' + encodeURIComponent(S.name) + '/param-code', { entity: e });
    download(r.name, new TextEncoder().encode(r.text), 'text/x-python');
    log('parameter code saved: ' + r.name);
  } catch (ex) { log('parameter code failed: ' + ex.message, 'error'); }
}

// S101: split own models into their separate pieces (backend/meshsplit.py); all of them = one undo step
async function splitModels(list) {
  if (!list.length) return;
  await saveProject();
  const add = [], gone = [], reg = [];
  for (const e of list) {
    const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/split-mesh', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e }) }).then((x) => x.json()).catch((err) => ({ error: err.message }));
    if (!r || r.error) { log((e.name || 'model') + ': ' + ((r && r.error) || 'no answer'), 'warn'); continue; }
    const props = Object.assign({}, e.props || {}, { splitFrom: String(e.meshId).split('__p')[0] });
    for (const pc of r.pieces) add.push(window.P4.C.ents.newEntity({ kind: 'mesh', meshId: pc.meshId, name: pc.name, category: e.category || 'Mesh', pos: pc.pos.slice(), yaw: e.yaw || 0,
      scale: (e.scale || [1, 1, 1]).slice(), ...(e.tilt ? { tilt: e.tilt.slice() } : {}), props: JSON.parse(JSON.stringify(props)) }));
    gone.push(e.id); reg.push(...r.meshes);
    log((e.name || 'model') + ' is now ' + r.count + ' pieces - click one in the 3D view to select it', 'ok');
  }
  if (gone.length) window.P4.C.ents.swapEntities(gone, add, 'split into pieces', reg);
}

// S104: join several selected own models / pieces into ONE model (one undo step); it keeps the material etc. of the first one
async function joinModels(list) {
  if (list.length < 2) return log('select two or more of your own models to join', 'warn');
  await saveProject();
  const first = list[0], base = (first.name || 'model').replace(/\s+\d+$/, '');
  const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/join-meshes', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entities: list, name: base + ' (joined)' }) }).then((x) => x.json()).catch((err) => ({ error: err.message }));
  if (!r || r.error) return log('join: ' + ((r && r.error) || 'no answer'), 'warn');
  const props = JSON.parse(JSON.stringify(first.props || {}));
  const sameModel = list.every((e) => e.props && e.props.splitFrom && e.props.splitFrom === props.splitFrom);
  if (!sameModel) delete props.splitFrom;
  const mats = new Set(list.map((e) => (e.props || {}).material || ''));
  const en = window.P4.C.ents.newEntity({ kind: 'mesh', meshId: r.meshId, name: r.name, category: first.category || 'Mesh', pos: r.pos.slice(), yaw: 0, scale: [1, 1, 1], props });
  window.P4.C.ents.swapEntities(list.map((e) => e.id), [en], 'join into one model', r.meshes);
  setSelection([en.id]);
  log(list.length + ' models joined into "' + r.name + '" (' + r.tris + ' triangles)' + (mats.size > 1 ? ' - they had different materials: it uses the first one\'s' : ''), mats.size > 1 ? 'warn' : 'ok');
}


// the Flukeweed's "Holds": a search box over its full list (446: every treasure, creature, pellet, egg ... + the Pikmin 3 treasures), the choice below
let _flukeItems = null;
function flukeHolds(p, edit) {
  const box = h('div', { class: 'flukeholds' });
  const cur = +(p.pullItem ?? 0);
  const draw = (list) => {
    const label = (x) => x.name + (x.kind ? ' - ' + x.kind : '') + ' (weight ' + x.weight + ')';
    const sel = h('select', { style: { width: '100%' }, onchange: (e) => edit({ pullItem: Number(e.target.value) }, 'flukeweed item') });
    const fill = (q) => {
      const ql = (q || '').toLowerCase();
      const shown = list.filter((x) => !ql || x.name.toLowerCase().includes(ql) || (x.kind || '').toLowerCase().includes(ql) || x.i === cur).slice(0, 400);
      sel.replaceChildren(...shown.map((x) => h('option', { value: String(x.i), selected: x.i === cur }, label(x))));
    };
    const search = h('input', { type: 'text', placeholder: 'search ' + list.length + ' items and creatures …', style: { width: '100%' }, oninput: (e) => fill(e.target.value) });
    fill('');
    box.replaceChildren(h('div', { class: 'row' }, h('label', {}, 'Holds'), h('div', { style: { flex: 1 } }, search, sel)));
  };
  if (_flukeItems) draw(_flukeItems);
  else { box.textContent = 'loading the item list …'; fetch('/api/flukeweed-items').then((r) => r.json()).then((l) => { _flukeItems = l; draw(l); }).catch(() => { box.textContent = 'item list not found'; }); }
  return box;
}
