// OnionWorks (the Pikmin 4 level editor; named 2026-12-02, was "P4 Map Editor") - main wiring: tools, input, menus, toolbar, shortcuts
import * as THREE from 'three';
import { S, on, emit, bus, undo, redo, undoState, undoList, pushUndo, markDirty, entityById, setSelection, selectedEntities, catalogEntry, mergeUndo } from './state.js';
import { testLabel, intoText, installedText, isRyujinx, relabelMenus } from './target.js';
import { api } from './api.js';
import { pickMaterial, h, $, log, dialog, confirmBox, promptBox, numfield, textfield, select, checkbox, button, section, slider, clamp, download } from './util.js';
import { Viewport, U2V, V2U } from './viewport.js';
import * as TU from './tools_ui.js';
import { gameDataDialog } from './gamedata_ui.js';
import { TerrainView } from './terrainview.js';
import { Entities, snapOn, setSnapOn, snapXY } from './entities.js';
import { initPlayCheck } from './playcheck.js';
import * as TM from './treasuremarks.js';          // 2026-12-08 Show > Treasure holders          // 2026-11-30 Can it be played? (Check tab, top bar)
import { BrushEngine, setFollowHook, setMaskHook } from './brushes.js';          // the brush ring of Scatter and the Terrain tool
import * as NPUI from './naturalpaint.js';
import * as BP from './basepad.js';
import { initTerrainUI, buildTerrainPanel, refreshTerrainPanel, propDab, propPlaceOne, propSurfacePick, terra, terrainReadout, resizeMap, useSet, loadSets, placeLine, decorateRun, surfaceZ, solidPropMeshes } from './terrain_ui.js';
import * as QS from './quickshapes.js';           // S99 Terrain > Quick shapes + smooth maker
import { Minimap } from './minimap.js';
import { initQuickMenu } from './quickmenu.js';
import * as SP from './setpieces.js';          // W4 set pieces
import * as AB from './assets_ui.js';          // W5 asset browser
import { pickFile } from './util.js';
import { bindContext, openProject, saveProject, startAutosave, openProjectDialog, snapshotsDialog } from './projectio.js';
import { initLeft, makeFromCatalog, placeAtView, loadGeometry, clearGeometry } from './panels_left.js';
import { initRight, buildInspector } from './panels_right.js';
import { initRight2, buildCheck, buildWorld, buildBuild } from './panels_right2.js';
import { buildRules } from './rules_tab.js';
import { buildMessages } from './messages_ui.js';
import * as V1 from './v1.js';
import * as HK from './hack.js';
import * as SUP from './support.js';      // update notice + Report a problem (2026-12-08)
import { questsWindow } from './quests_ui.js';
import { pikminWindow } from './pikmin_ui.js';
import { loadModItems } from './modenemies_ui.js';
import { enemiesWindow } from './enemies_ui.js';
import { mapLookWindow } from './maplook_ui.js';
import { dialogueWindow } from './dialogue_ui.js';
import { cavesWindow } from './caves_ui.js';
import { nightWindow } from './night_ui.js';
import { eventsWindow } from './events_ui.js';
import { initLayout, panelSizesDialog } from './layout.js';
import { setupScreen, setupStatus } from './setup.js';
import { revealHidden, setRevealHidden } from './reveal.js';
import * as UEG from './uegate.js';            // Unreal Engine 4.26 needed for own ground (2026-12-02)
import { initLoadBar, addLoadCounter } from './loadbar.js';          // 2026-12-03 loading bar, bottom right, while a map loads
import { setShowLines, showLines, refreshConnections, connectionsData, updateNavmesh, addCaveEntrance, setLinkEnd, clickPathLink, offerPathLink, relinkPathName } from './connections.js';
import { setZoomSpeed } from './viewport.js';
import { rulesWindow } from './rules_ui.js';
import { openPalette } from './palette.js';
import { startTips } from './tips.js';
import { startKeyLabels } from './keylabels.js';
import { savedShadersWindow } from './shaders_ui.js';
import * as VU from './volumes_ui.js';
import { initOverlayLegend } from './overlay_legend.js';
import * as WH from './workheight.js';
import * as CTL from './cavetiles.js';
import * as GS from './gsculpt.js';          // 2026-12-06 Nintendo ground made moldable (Terrain on an overworld)          // 2026-11-17 the game's cave tiles on the grid

initLoadBar();                                 // counts what a map load still fetches (loadbar.js)
initLayout();                                  // panel sizes (drag the edges, View ▸ Panel sizes…)
const vp = new Viewport($('#viewport'));
const tv = new TerrainView(vp);
// Captain walk test collision: steep / water / hole cells (from the walkability analysis, or a plain slope check) block movement
vp.blockedAt = (ux, uy, h0) => {
  const T = S.terrain; if (!T) return false;
  const [i, j] = tv.cellAt(ux, uy); const ci = Math.round(i), cj = Math.round(j);
  if (ci < 0 || cj < 0 || ci >= T.n || cj >= T.n) return true;
  const id = ci * T.n + cj;
  if (T.holes && T.holes[id]) return true;
  if (S.analysis && S.analysis.cls.length === T.n * T.n) return [1, 4, 5].includes(S.analysis.cls[id]);
  const hh = (a, b) => T.h[Math.min(T.n - 1, Math.max(0, a)) * T.n + Math.min(T.n - 1, Math.max(0, b))];
  return Math.abs(hh(ci + 1, cj) - hh(ci - 1, cj)) / (2 * T.cell) > 1.2 || Math.abs(hh(ci, cj + 1) - hh(ci, cj - 1)) / (2 * T.cell) > 1.2;
};
const ents = new Entities(vp, tv);
const brush = new BrushEngine(tv);
const minimap = new Minimap($('#minimap'), vp, tv);
// M shows / hides the map in the corner (user 2026-10-22: "press M to hide the map"); remembered for next time
function toggleMinimap(show) {
  const m = $('#minimap'); if (!m) return;
  const on = show === undefined ? m.style.display === 'none' : show;
  m.style.display = on ? '' : 'none';
  try { localStorage.setItem('p4.minimap', on ? '1' : '0'); } catch (e) { /* no storage: just for now */ }
  if (show === undefined) log(on ? 'map shown (M hides it)' : 'map hidden (M shows it again)');
}
try { if (localStorage.getItem('p4.minimap') === '0') toggleMinimap(false); } catch (e) { /* default: shown */ }
// the editor's look (user 2026-10-22: "less like it was designed by an AI, more like a quick hobby project based on old code" -> picked the old dark tool)
function setLook(k) { if (k) document.documentElement.dataset.look = k; else delete document.documentElement.dataset.look; }
setLook('olddark');
ents.surfaceZ = surfaceZ;          // buried things: the soil of a pot / planter is their floor (entities.buriedFloorZ)
const C = { vp, tv, ents, brush, setTool, updateRing: () => updateRing(), renderToolbar: () => renderToolbar(), showLeft: null, startRoute, startLink, loadGeometry, clearGeometry, saveProject, openProject, openProjectDialog, offerPathLink, relinkPathName };
// the loading bar's object count: objects whose model is still loading (1) or finished (2) - a fixed total from the moment the map opens
addLoadCounter('objects', () => { let done = 0, total = 0; for (const g of ents.proxies.values()) { const m = g.userData && g.userData.modelLoad; if (m) { total++; if (m === 2) done++; } } return { done, total }; });
bindContext(C); V1.initV1(C); initPlayCheck(C, V1); TM.initTreasureMarks(C); SUP.initUpdateCheck(); C.showRight = (n) => showRight(n); VU.initVolumes(C); WH.initWorkHeight(C); initOverlayLegend({ isEditMap: () => V1.isEditMap() }); HK.initHack(C, V1); initLeft(C); CTL.initCaveTiles(C); GS.init(C); initRight(C); initRight2(C); initTerrainUI(C); NPUI.initNaturalPaint(C); BP.initBasePad(C); C.swapBaseLook = (sp, v) => V1.swapBaseLook(sp, v); C.unswapBaseLook = (b) => V1.unswapBaseLook(b); C.baseLookExists = (sp, v) => V1.baseLookExists(sp, v); SP.initSetPieces(C); AB.initAssets(C); QS.initQuickShapes(C); C.flattenUnder = (l) => QS.flattenUnder(l); C.starterLevel = (o) => V1.starterLevel(o); C.edgeOpen = () => QS.edgeOpen(); C.emptySpots = () => QS.emptySpots(); C.focalStructure = () => QS.focalStructure(); C.gatesWalkedAround = () => QS.gatesWalkedAround(); C.pastePieceAt = (nm, x, y, t) => QS.pastePieceAt(nm, x, y, t); C.groundMeets = (l) => QS.groundMeets(l); setMaskHook(() => QS.objectMask()); C.treasurePen = async () => { V1.openQuickShapes(); await QS.usePiece('Treasure pen'); toolHint(); }; C.wallAroundMap = () => QS.wallAroundMap(); C.followBegin = () => followBegin(true); C.followEnd = (re) => followEnd(re); setFollowHook({ begin: () => followBegin(true), end: (label) => followEnd({ test: (l) => l === label }) }); QS.setRedraw(() => { refreshTerrainPanel(); toolHint(); }); C.toolHint = () => toolHint();
ents.floorZ = V1.floorZ; ents.decorate = true; ents.propSolid = QS.propSolid; ents.baseOf = V1.baseOfClass;      // game props that are solid in the game are floor (2026-12-02)
window.P4 = { VU, SUP, menuEdit: (k) => menuEdit(k), newToolsBanner: () => newToolsBanner(), followBegin: () => followBegin(), followEnd: () => followEnd(), showOnlyDialog: () => showOnlyDialog(), copyObjects: () => copyObjects(), pasteObjects: (at) => pasteObjects(at), makeBridge: (a, b) => makeBridge(a, b), makeZipline: (a, b) => makeZipline(a, b), makeWall: (a, b) => makeWall(a, b), setLinkEnd, V1, HK, CTL, pikminWindow, eventsWindow, connections: () => connectionsData(), openPalette: () => openPalette(paletteCommands()), rulesWindow, cavesWindow, nightWindow, dialogueWindow, questsWindow, enemiesWindow, mapLookWindow, gameDataDialog, S, C, api, openProject, saveProject, setTool, setSelection, showRight: (n) => showRight(n), THREE, pickMaterial, TU, undo: () => doUndo(), redo: () => doRedo(), setLook: (k) => setLook(k), updateNavmesh, addCaveEntrance, terrainTool: { propDab, terra, resizeMap, refresh: () => refreshTerrainPanel(), useSet, loadSets, placeLine, decorateRun }, QS, SP, AB };   // handy for debugging in the console
initQuickMenu(C, V1);                     // hover card + right-click menu in the 3D view

// ---------------------------------------------------------------- tools
const TOOLS = [
  ['select', 'Select'], ['place', '＋ Place'], ['scatter', 'Scatter'], ['terrain', 'Terrain'], ['waypoint', '⇢ Pikmin paths'], ['bridgedraw', 'Draw a bridge'], ['walldraw', 'Draw a climbing wall'], ['ziplinedraw', 'Draw a zipline'], ['pieces', 'Decorations'], ['measure', 'Measure'],
];
const GAME_MAP_TOOLS = ['pieces'];                  // only on a game map (its own pieces: flowerpots, bricks, plants ...)
const BRUSH_TOOLS = ['scatter', 'terrain'];
const TERRAIN_TOOLS = ['terrain'];   // own maps only: the Terrain tool (S81: Shape / Ground / Props with one brush; the old clunky terrain maker was removed 2026-10-21)
const TOOL_TIP = {
  select: 'Select: click an object to change it on the right. Drag the coloured arrows to move it. WASD moves the camera, C = Captain\'s eye view (C again: back).',
  place: 'Place: pick an object on the left, then click on the ground. You can also drag a picture straight onto the map.', scatter: 'Scatter: sprinkle many copies (plants, pebbles, enemies) with the brush.',
  waypoint: 'Waypoints: show the Pikmin where they can walk, fly or jump. Click points on the ground; Enter ends a line.',
  pieces: 'Decorations: click a piece of the game map itself (a flowerpot, a brick, a board, a plant ...) and move, turn, size or remove it. Objects cannot be clicked here, so the two never get mixed up.',
  terrain: 'Terrain: shape the ground, paint its layers and paint props (rocks, plants, shells) with one brush. The settings are on the right.',
  bridgedraw: 'Draw a bridge: click where it starts, then where it ends. A clay bridge is made in between and checked: can Pikmin get on and off?',
  walldraw: 'Draw a climbing wall: click the foot of a cliff, then its top. A clay wall the Pikmin build and climb is put against the cliff, as many sections high as the cliff, and checked.',
  ziplinedraw: 'Draw a zipline: click the top (where the Captain jumps on), then where the Captain lands. The wire is made like the game\'s and checked.', measure: 'Measure: click two points to see the distance.',
};
let toolState = {};     // per-tool temporary data (points ...)
let lastPlaced = [], lastPlacedCls = null;            // ids of what the Place tool put down last + its object (a click on it selects it; another object picked: places)
const toolbar = $('#toolbar');
// user 2026-11-30 ("hide buttons that arent needed ... more easy and coherent for noobs"): the tools you use all the time stay on the bar; the
// rarer drawing tools sit under 'More tools', the show / hide switches under 'Show', and Move / Turn / Size appear only while something is selected
const MORE_TOOLS = ['scatter', 'bridgedraw', 'walldraw', 'ziplinedraw', 'measure'];   // Measure under More tools too (user 2026-12-05: "push the measure to the tool" - its place goes to Cave chunks in a cave)
//   // 2026-12-05: Draw a bridge under More tools, Measure on the bar right after Decorations        // Scatter too (user 2026-12-02: "hide the scatter button")
function popMenu(anchor, items) {
  document.querySelectorAll('.projmenu').forEach((m) => m.remove());
  const menu = h('div', { class: 'projmenu' }, ...items.map((it) => h('div', { class: 'item' + (it.on ? ' sel' : ''), title: it.tip || '', onclick: () => { menu.remove(); it.run(); } }, (it.check !== undefined ? (it.check ? '✓ ' : '\u2003 ') : '') + it.label)));
  const r = anchor.getBoundingClientRect(); menu.style.left = Math.max(8, r.left) + 'px'; menu.style.top = (r.bottom + 4) + 'px';
  document.body.append(menu);
  setTimeout(() => addEventListener('click', function off(ev) { if (!menu.contains(ev.target)) { menu.remove(); removeEventListener('click', off); } }), 0);
}
function showMenuItems() {
  return [
    { label: 'Hidden walls', check: !!ents.showInvisible, tip: 'Show the invisible walls, blocking blocks and camera blockers (red), and on your own maps the camera shell over the ground (light blue). They are invisible in the game.', run: () => { ents.setShowInvisible(!ents.showInvisible); renderToolbar(); } },
    { label: 'Treasure holders', check: TM.isShown(), tip: 'Gold rings on every enemy and object that drops a treasure (not the ones that drop nothing or only raw material). Only in the editor.', run: async () => { await TM.setShown(!TM.isShown()); renderToolbar(); } },
    { label: 'Decorations', check: !ents.hideDecor, tip: 'Untick to hide all decorations and scenery (moss, plants, pebbles, rocks ...) so the level itself is easy to see and click. Only in the editor - the game keeps them.', run: () => { ents.setHideDecor(!ents.hideDecor); renderToolbar(); } },
    ];      // low tide: on the Water button now (2026-12-03)
}
function hideButton(id, label, on, tip, flip) {
  return h('button', { class: 'tbtn' + (on ? ' active' : ''), id, title: (on ? 'On: hidden now. Click to show them again. ' : '') + tip, onclick: () => { flip(); renderToolbar(); } }, label);
}
// Show navmesh (user 2026-12-03: "I want to be able to trigger the navmesh even when im not in the nav view"; off at start): on a game map the
// Pikmin floor (blue = Pikmin can walk, red = closed) over whatever the ground shows; on your own map (no game floor to draw) the nav colouring
let navPrevOverlay = 'material';
function navButton() {
  const game = !!(S.project && S.project.baseMap);
  const on = game ? !!S.showFloor : S.overlay === 'nav';
  return h('button', { class: 'tbtn' + (on ? ' active' : ''), id: 'tb-shownav',
    title: (on ? 'On: the navmesh is shown. Click to hide it. ' : '') + (game ? 'Show the Pikmin floor (navmesh) in every tool and view: blue = Pikmin can walk there, red = closed until something opens it.' : 'Colour your ground by the Pikmin floor (navmesh): blue = Pikmin can walk there.') + ' Only in the editor.',
    onclick: () => {
      if (game) V1.setShowFloor(!S.showFloor);
      else if (S.overlay === 'nav') { S.overlay = navPrevOverlay === 'nav' ? 'material' : navPrevOverlay; emit('overlay'); }
      else { navPrevOverlay = S.overlay || 'material'; S.overlay = 'nav'; emit('overlay'); }
      renderToolbar();
    } }, 'Show navmesh');
}
function waterButton() {
  // tide water, or water / swamp you changed (it may follow the time of day now: the low tide shows it)
  const tide = S.project && S.project.entities.some((x) => /\/GWaterBoxFluctuation/.test(x.cls || '') || (/\/G(WaterBox|SwampBox)(?!Nav)\w*\./.test(x.cls || '') && x.props && x.props.blobEdits && x.props.blobEdits.length));
  const state = ents.hideWater ? 'hidden' : tide && S.tidePreview === 'low' ? 'low' : 'high';
  const label = state === 'hidden' ? 'Water: hidden' : !tide ? 'Water: shown' : state === 'low' ? 'Water: low tide' : 'Water: high tide';
  const next = async () => {
    if (state === 'high' && tide) await V1.setTidePreview('low');
    else if (state === 'high' || state === 'low') { if (S.tidePreview === 'low') await V1.setTidePreview('high'); ents.setHideWater(true); }
    else ents.setHideWater(false);
    renderToolbar();
  };
  return h('button', { class: 'tbtn' + (state !== 'high' ? ' active' : ''), id: 'tb-water', onclick: next,
    title: (tide ? 'Click to go: high tide, low tide (each tide box lowered by its "Water rises / falls by"), hidden. ' : 'Click to hide / show the water. ')
      + 'Hidden water makes what is under it easy to click and move. Only in the editor - the game keeps its water.' }, label);
}
function renderToolbar() {
  if (!S.project) { toolbar.replaceChildren(); return; }      // 2026-11-30: no tools without a map
  const caveLvl = (S.project.slot || {}).kind === 'cave' || CTL.isBuilder();
  const tools = TOOLS.filter(([id]) => !(TERRAIN_TOOLS.includes(id) && (V1.isEditMap() || caveLvl)) && !(GAME_MAP_TOOLS.includes(id) && !V1.isEditMap()));
  const more = tools.filter(([id]) => MORE_TOOLS.includes(id)), curMore = more.find(([id]) => id === S.tool);
  const picked = (S.selection && S.selection.length) || S.volSel || S.levelSel;
  const changed = ents.showInvisible || ents.hideDecor;
  toolbar.replaceChildren(
    ...tools.filter(([id]) => !MORE_TOOLS.includes(id)).map(([id, label]) => h('button', { class: 'tbtn' + (S.tool === id ? ' active' : ''), onclick: () => setTool(id), title: TOOL_TIP[id] || id }, label)),
    // a cave level: 'Terrain' = the cave's rooms on the cave grid (Cave tiles tab; user 2026-12-06), where the Cave chunks button was; the ground
    // Terrain tool of your own maps is not shown in a cave
    ...(caveLvl ? [h('button', { class: 'tbtn' + (S.tool === 'tiles' ? ' active' : ''), id: 'tb-caverooms', title: 'Terrain (cave): the game\'s cave rooms and corridors on the cave grid (137.5 cm cells) - pick a room on the left and click on the grid; doors snap together', onclick: () => CTL.openCaveRooms() }, 'Terrain')] : []),       // nothing outside caves (a null showed as the word 'null')
    // an overworld of the game: 'Terrain' = Nintendo's ground made moldable (user 2026-12-06), between Decorations and More tools; the first click asks
    ...(!caveLvl && V1.isEditMap() ? [h('button', { class: 'tbtn' + (S.tool === 'terrain' ? ' active' : ''), id: 'tb-ngterrain', title: 'Terrain: push Nintendo\'s ground up and down with a brush (objects stay where they are)', onclick: () => GS.openFromToolbar(setTool) }, 'Terrain')] : []),
    ...(more.length ? [h('button', { class: 'tbtn' + (curMore ? ' active' : ''), title: 'More tools: scatter, draw a bridge, draw a climbing wall, draw a zipline, measure', onclick: (ev) => popMenu(ev.currentTarget, more.map(([id, l]) => ({ label: l, on: S.tool === id, tip: TOOL_TIP[id], run: () => setTool(id) }))) }, (curMore ? curMore[1] : 'More tools') + ' ▾')] : []),
    h('span', { class: 'tsep' }),
    ...(!picked ? [] : [['translate', 'Move'], ['rotate', 'Turn'], ['scale', 'Size']].map(([m, l]) => h('button', { class: 'tbtn' + (ents.gizmo.mode === m ? ' active' : ''), title: m + ' (' + ['translate', 'rotate', 'scale'].indexOf(m) + 1 + ')', onclick: () => { ents.setGizmoMode(m); V1.pieceGizmoMode(m); VU.volGizmoMode(m); renderToolbar(); ents.refreshSelection(); } }, l))),
    h('button', { class: 'tbtn' + (snapOn() ? ' active' : ''), id: 'tb-snap', title: snapOn() ? 'Snap to grid is on: objects go in 50 cm steps, stand on the ground and turn in 15° steps. Click for free move.' : 'Free move: objects go exactly where you put them. Click to snap to the grid again.',
      onclick: () => { setSnapOn(!snapOn()); ents.setSnap(); renderToolbar(); log(snapOn() ? 'snap to grid: 50 cm steps, on the ground' : 'free move: no grid', 'ok'); } }, snapOn() ? 'Snap to grid' : 'Free move'),
    // water right on the bar, always (user 2026-12-02); 2026-12-03 ("make the water toggle between hidden high tide and low tide"): one button that goes
    // high tide -> low tide -> hidden -> high tide (maps without tide water: shown -> hidden)
    waterButton(),
    // user 2026-12-03: "on the top a hide paths button (standard off), hide triggers button (standard off), hide navmesh button (standard off)"
    hideButton('tb-hidepaths', 'Hide paths', ents.hidePaths, 'Hide the Pikmin paths, carry routes and enemy paths (the lines and dots). They still show in the Pikmin paths tool, where you edit them. Only in the editor.', () => ents.setHidePaths(!ents.hidePaths)),
    hideButton('tb-hidetriggers', 'Hide triggers', ents.hideTriggers, 'Hide the trigger boxes: warps, path-blocker triggers, quest areas, camera and vehicle boxes, cutscene areas. They stay in the map and keep working in the game.', () => ents.setHideTriggers(!ents.hideTriggers)),
    navButton(),
    h('button', { class: 'tbtn' + (changed ? ' active' : ''), title: 'What the editor shows: hidden walls, decorations' + (changed ? ' (something is switched from normal)' : ''), onclick: (ev) => popMenu(ev.currentTarget, showMenuItems()) }, 'Show ▾'),
    h('span', { class: 'tsep' }),
    h('button', { class: 'tbtn', id: 'tb-undo', onclick: () => doUndo() }, 'Undo'), h('button', { class: 'tbtn', id: 'tb-redo', onclick: () => doRedo() }, 'Redo'), h('button', { class: 'tbtn', id: 'tb-history', title: 'Every step you did - click one to go back (or forward) to it', onclick: () => toggleHistory() }, 'History'),
    h('span', { class: 'tsep' }),
    ...toolOptions());
  undoTitles(); toolHint();
}
// undo / redo buttons say what they would undo (user 2026-10-19: easy for a regular human)
function undoTitles() {
  const u = undoState(), a = $('#tb-undo'), b = $('#tb-redo');
  if (a) { a.title = u.canUndo ? 'Undo: ' + u.nextUndo + '  (⌘Z)' : 'Nothing to undo'; a.classList.toggle('dim', !u.canUndo); }
  if (b) { b.title = u.canRedo ? 'Redo: ' + u.nextRedo + '  (⇧⌘Z)' : 'Nothing to redo'; b.classList.toggle('dim', !u.canRedo); }
}
on('undo-changed', undoTitles);

// G1 a big plain line over the view: what to do now with this tool
const TOOL_HINT = {
  select: () => 'click: select | drag: select an area | right-click: menu | WASD: fly | C: eye | M: map',
  place: () => { const it = S.placeClass && (V1.findItem(S.placeClass) || catalogEntry(S.placeClass)); return it ? 'Click on the ground to place: ' + it.name + (S.placeOnce ? ' (one, then back to Select)' : '') + ' · Esc = stop' : 'Pick an object on the left first, then click on the ground'; },
  scatter: () => { const it = S.placeClass && (V1.findItem(S.placeClass) || catalogEntry(S.placeClass)); return it ? 'Click and drag to sprinkle: ' + it.name + ' · [ ] = brush size · Esc = stop' : 'Pick an object on the left first'; },
  waypoint: () => (S.wp && S.wp.walkTest ? 'Click where the Pikmin start, then where they should go: the yellow line is their walk, dashed = the way back when carrying · click again to stop' : S.wp && S.wp.sel ? (S.wp.pending ? 'Click the next spot of the new path' : 'Point selected: drag it · click the ground to continue the line · Del removes it · Enter = done') : S.wp && (S.wp.lsel || S.wp.gsel) ? 'Path selected: / Del removes it · double-click one of your lines to add a point' : 'Click any line or point to select it (the colours are explained top left; ' + (S.project && S.project.baseMap ? (S.wpFloor !== false ? 'the blue floor is where Pikmin walk by themselves' : 'tick "Show the walkable floor" to see where Pikmin walk by themselves') : 'Pikmin walk anywhere on your ground that is not too steep') + ') · click the ground to start a new path'),
  measure: () => 'Click two spots to see how far apart they are',
  terrain: () => { const T = terra(); if (T.mode === 'quick') return QS.statusHint(); return T.mode === 'props' ? (T.erase ? 'Drag to erase props' : T.picks.length ? 'Drag on the ground to paint ' + T.picks.length + ' kind' + (T.picks.length === 1 ? '' : 's') + ' of props' : 'Pick props on the right, then drag on the ground') : 'Hold and drag on the ground · [ ] = brush size · Alt+click = take the height there · Esc = stop'; },
  tiles: () => CTL.hint(),
  pieces: () => (S.levelSel ? 'Drag the arrows to move the piece (Turn / Size in the toolbar) · Delete = remove it · click another piece' : 'Click a piece of the map: a flowerpot, a brick, a board, a plant ... (objects are changed in Select)'),
};
function toolHint() {
  let el = $('#toolhint');
  if (!el) { el = h('div', { id: 'toolhint' }); $('#viewport').append(el); }
  const f = TOOL_HINT[S.tool];
  el.textContent = S.project && f ? f() : '';
  el.style.display = el.textContent ? '' : 'none';
}
on('place-class', () => { renderToolbar(); placePreview(null); });
// Move / Turn / Size only while something is picked (2026-11-30): the bar follows the selection
let tbPicked = false;
const tbFollow = () => { const p = !!((S.selection && S.selection.length) || S.volSel || S.levelSel); if (p !== tbPicked) { tbPicked = p; renderToolbar(); } };
on('selection', tbFollow); on('volume-selected', tbFollow); on('entities-changed', tbFollow);

// G2 a see-through picture of the object you are about to place, standing on the ground under the mouse
let prevSprite = null, prevCls = null;
function placePreview(p) {
  const want = S.project && (S.tool === 'place') && S.placeClass && p;
  if (!want) { if (prevSprite) prevSprite.visible = false; return; }
  if (prevCls !== S.placeClass || !prevSprite) {
    const it = V1.findItem(S.placeClass) || catalogEntry(S.placeClass);
    const tex = it ? V1.iconTexture(it) : null;
    if (prevSprite) { prevSprite.parent && prevSprite.parent.remove(prevSprite); prevSprite.material.dispose(); prevSprite = null; }
    if (!tex) return;
    prevSprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, opacity: 0.7, depthTest: false }));
    prevSprite.scale.set(90, 90, 1); prevSprite.renderOrder = 999; prevSprite.raycast = () => {};
    vp.scene.add(prevSprite); prevCls = S.placeClass;
  }
  prevSprite.position.copy(U2V(p[0], p[1], p[2] + 55)); prevSprite.visible = true;
}

function toolOptions() {
  const B = S.brush;
  const mini = (label, val, min, max, step, fn) => h('label', { class: 'muted', style: { display: 'flex', gap: '4px', alignItems: 'center' } }, label, h('input', { type: 'range', min, max, step, value: val, style: { width: '80px' }, oninput: (e) => fn(+e.target.value) }));
  if (S.tool === 'place') { const it = S.placeClass && (V1.findItem(S.placeClass) || catalogEntry(S.placeClass));
    return [it ? h('span', { class: 'placing' }, V1.picture(it, 24), it.name) : h('span', { class: 'muted' }, 'pick an object on the left'), checkbox('turn each one randomly', S.placeRandYaw, (v) => (S.placeRandYaw = v))]; }
  if (S.tool === 'scatter') { const Sc = (S.scatter ||= { count: 6, minSpacing: 120, maxSlope: 35, scaleVar: 0.2 }); return [h('span', { class: 'muted' }, S.placeClass ? S.placeClass.split('/').pop().split('.')[0] : 'pick a type'), mini('size', B.radius, 2, 120, 1, (v) => { B.radius = v; updateRing(); }), mini('count', Sc.count, 1, 40, 1, (v) => (Sc.count = v)), mini('spacing', Sc.minSpacing, 0, 600, 10, (v) => (Sc.minSpacing = v)), mini('max slope', Sc.maxSlope, 5, 80, 1, (v) => (Sc.maxSlope = v))]; }
  if (S.tool === 'route') return [h('span', { class: 'muted' }, 'click points, Enter to finish (' + (toolState.route?.type || '') + ')')];
  if (S.tool === 'navlink') return [h('span', { class: 'muted' }, 'click start, click end')];
  if (S.tool === 'waypoint') return V1.waypointOptions();
  if (S.tool === 'pathdraw') return [h('span', { class: 'muted' }, 'enemy path: click points on the ground, Enter = done')];
  if (S.tool === 'measure') return [h('span', { class: 'muted', id: 'measureout' }, 'click two points')];
  return [];
}
function setTool(t) {
  const was = S.tool;
  S.tool = t; toolState = {}; drawTemp(); cancelRect();
  if (was === 'measure' && t !== 'measure') { const m = vp.measure; m.pts = []; if (m.line) { vp.helpers.remove(m.line); m.line = null; } if (m.marks) { vp.helpers.remove(m.marks); m.marks = null; } }     // its dots go with the tool if (t !== 'place') S.placeOnce = false; if (was === 'tiles' && t !== 'tiles') CTL.leave();
  if (t === 'terrain' && was !== 'terrain' && (!V1.isEditMap() || GS.converted()) && !UEG.ueReady()) UEG.askForUE('terrain');      // (Nintendo ground: no Unreal needed, the build changes the game's files in place)      // the ground you shape needs Unreal to become game files
  if (t === 'terrain' && was !== 'terrain' && S.terrain) { S._otherRadius = S.brush.radius; S.brush.radius = terra().width * 100 / 2 / S.terrain.cell; }   // its own size: starts 1 m wide (user 2026-10-23)
  if (was === 'terrain' && t !== 'terrain' && S.terrain) { terra().width = S.brush.radius * 2 * S.terrain.cell / 100; if (S._otherRadius) S.brush.radius = S._otherRadius; }
  if (t === 'terrain') { if (rightCur !== 'Terrain') showRight('Terrain'); }      // already showing (opened from its tab): no rebuild - it jumped to the top (user 2026-10-28)
  else if (was === 'terrain' && rightCur === 'Terrain') showRight('Inspector');
  if (was === 'terrain' && t !== 'terrain') QS.clear();
  if (t === 'pieces' && was !== 'pieces') { setSelection([]); showRight('Inspector'); } else if (was === 'pieces' && t !== 'pieces') { V1.clearPiece(); showRight('Inspector'); } setTimeout(toolHint); if (t !== 'place') placePreview(null);
  if ((was === 'waypoint') !== (t === 'waypoint') && S.project) { if (S.wp) { S.wp.sel = null; S.wp.gsel = null; } ents.buildRoutes(); }     // the paths mode shows the game paths' ends
  vp.controls.enabled = vp.mode === 'orbit';
  ents.refreshSelection(); renderToolbar(); updateRing(true); $('#st-tool').textContent = 'tool: ' + t;
  emit('tool-changed', t);
}
const ring = new THREE.LineLoop(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: '#ffffff', transparent: true, opacity: 0.9, depthTest: false }));
ring.renderOrder = 30; ring.visible = false; vp.helpers.add(ring);
// (user 2026-10-27: "I dont always see the white circle when editing terrain") a 1 px line got lost on light ground (the blue navmesh view, sand):
// the ring is also drawn as a band a few pixels wide - white in the middle, dark at its edges - its width following the camera distance
const ringBand = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({ color: '#ffffff', transparent: true, opacity: 0.95, depthTest: false, side: THREE.DoubleSide }));
const ringEdge = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({ color: '#101418', transparent: true, opacity: 0.75, depthTest: false, side: THREE.DoubleSide }));
ringEdge.renderOrder = 29; ringBand.renderOrder = 31; ringBand.visible = ringEdge.visible = false; ringBand.raycast = ringEdge.raycast = () => {}; vp.helpers.add(ringEdge); vp.helpers.add(ringBand);
function bandGeo(g, cx, cy, r, half) {
  const pos = [], idx = [], K = 96;
  for (let k = 0; k <= K; k++) {
    const a = (k / K) * Math.PI * 2, c = Math.cos(a), s = Math.sin(a);
    for (const rr of [Math.max(r - half, 0), r + half]) { const x = cx + c * rr, y = cy + s * rr, v = U2V(x, y, tv.heightAt(x, y) + 15); pos.push(v.x, v.y, v.z); }
    if (k < K) { const q = k * 2; idx.push(q, q + 1, q + 2, q + 1, q + 3, q + 2); }
  }
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setIndex(idx); g.computeBoundingSphere();
}
let ringPos = null;
function updateRing(hide) {
  if (hide && !BRUSH_TOOLS.includes(S.tool)) { ring.visible = ringBand.visible = ringEdge.visible = false; return; }
  if (!ringPos || !BRUSH_TOOLS.includes(S.tool) || !S.terrain || (S.tool === 'terrain' && terra().mode === 'quick')) { ring.visible = ringBand.visible = ringEdge.visible = false; return; }
  const r = S.brush.radius * S.terrain.cell, pts = [];
  for (let k = 0; k < 64; k++) { const a = (k / 64) * Math.PI * 2, x = ringPos[0] + Math.cos(a) * r, y = ringPos[1] + Math.sin(a) * r; pts.push(U2V(x, y, tv.heightAt(x, y) + 15)); }
  ring.geometry.setFromPoints(pts); ring.visible = true;
  const dist = vp.camera.position.distanceTo(U2V(ringPos[0], ringPos[1], ringPos[2] || 0)), px = dist * 0.0016;   // ~1.5 px per unit of this at the usual view
  bandGeo(ringEdge.geometry, ringPos[0], ringPos[1], r, px * 2.6); bandGeo(ringBand.geometry, ringPos[0], ringPos[1], r, px * 1.1);
  ringBand.visible = ringEdge.visible = true;
  ring.material.color.set(S.tool === 'terrain' && terra().mode === 'props' ? (terra().erase ? '#e5604f' : '#6fbf5a') : S.tool === 'scatter' ? '#6fbf5a' : S.brush.op === 'lower' || S.brush.op === 'erase-layer' || S.brush.op === 'unwater' || S.brush.op === 'unhole' ? '#e5604f' : '#ffffff');
  ringBand.material.color.copy(ring.material.color);
}

// ---------------------------------------------------------------- right panel tabs
const rightTabs = { Inspector: buildInspector, Terrain: () => (V1.isEditMap() && !GS.converted() ? GS.panel() : V1.isEditMap() ? h('div', {}, GS.convertedNote(), buildTerrainPanel()) : buildTerrainPanel()), Check: buildCheck, World: buildWorld, Build: buildBuild, Rules: buildRules, Messages: buildMessages };   // Rules: 2026-11-16 (next to Build)
let rightCur = 'Inspector';
function showRight(name) {
  if (!S.project) { $('#righttabs').replaceChildren(); const b = $('#rightbody'); b.replaceChildren(h('div', { class: 'muted', style: { padding: '8px' } }, 'No map open.')); b.dataset.tab = ''; rightCur = 'Inspector'; return; }
  const terraTab = () => (S.terrain && S.project && (!V1.isEditMap() || GS.converted())) || (V1.isEditMap() && GS.active());
  if (name === 'Terrain' && !terraTab()) name = 'Inspector';
  rightCur = name; const t = $('#righttabs'); t.replaceChildren(...Object.keys(rightTabs).filter((k) => k !== 'Terrain' || terraTab()).map((k) => h('span', { class: 'tab' + (k === name ? ' active' : '') + (['World', 'Build', 'Terrain', 'Paint'].includes(k) && !(S.project && !(S.project.slot && S.project.slot.edit)) ? ' adv' : '') + (['World', 'Build'].includes(k) ? ' adv' : ''), onclick: () => showRight(k) }, k)));
  const b = $('#rightbody'), same = b.dataset.tab === name, top = b.scrollTop;
  b.replaceChildren(rightTabs[name]()); b.dataset.tab = name;
  if (same) b.scrollTop = top;                       // the same panel drawn again (a selection, an edit): it stays where it was scrolled to
}
showRight('Inspector');
on('level-piece', () => { showRight('Inspector'); toolHint(); });
on('project-opened', () => { renderToolbar(); showRight(rightCur || 'Inspector'); });
// a map opens showing what spawns by day (user 2026-12-03: "set the default spawn of maps on day and not everything"); a night map keeps
// everything (its objects are all night ones). View > Show everything / only night N switch it as before.
on('hide-changed', () => renderToolbar());                    // e.g. Hide triggers went off because you placed a trigger
on('show-floor', () => renderToolbar());
on('overlay', () => renderToolbar());                         // the Show navmesh button follows View > Overlay: nav
on('project-opened', () => { if (S.project) { ents.showTime(S.project.slot && S.project.slot.mode === 'night' ? 0 : 'day'); V1.updateTopbar(); } });     // a night map opens on Night 1 (its own creatures: v1.nightSwitch)
on('selection', () => { if (rightCur === 'World' || rightCur === 'Rules') showRight(rightCur); });      // their 'with the selected' buttons follow the selection
on('selection', () => { if (rightCur === 'Inspector') showRight('Inspector'); $('#st-sel').textContent = S.selection.length ? S.selection.length + ' selected' : ''; });
on('entity-edited', () => { if (rightCur === 'Inspector' && !ents.dragging) showRight('Inspector'); });
on('project-opened', () => { showRight(rightCur); renderToolbar(); });
on('overlay', () => { if (rightCur === 'Check') showRight('Check'); });
on('undo-changed', () => renderToolbar());

// ---------------------------------------------------------------- pointer input
const el = vp.renderer.domElement;
let stroke = null, rectSel = null, rectEl = null, lastScatter = 0, wpRect = null;
const terrainHit = (e) => { if (S.work && S.work.on && S.tool !== 'terrain') return WH.workHit(e);      // W1 the work height (the Terrain tool keeps shaping the ground)
  if (V1.isEditMap()) return V1.surfacePick(e); const hit = vp.pick(e, vp.pickables.filter((o) => o.userData.kind === 'terrain')); return hit ? V2U(hit.point) : null; };
V1.enableDrop(vp.renderer.domElement, terrainHit);
C.terrainHit = terrainHit;                     // a click's ground point (game cm) for pick modes (numbered gate: Move the box)
// Pikmin paths (user 2026-10-29: "snap to slightly above the ground so they can go from a planter to the ground"): a point lands on what was clicked -
// the ground, a solid prop (planter, pot, crate - the props tool's own list) or one of your own models - and 10 cm over it; the build joins a path
// end to the floor within 50 cm of it (levels_edit.add_nav_links snapHeight), so the planter top or the ground under it
const WP_LIFT = 10;
const wpHit = (e) => {
  let p = null;
  if (S.work && S.work.on) p = WH.workHit(e);
  else if (V1.isEditMap()) p = V1.surfacePick(e);
  else { const hit = vp.pick(e, vp.pickables.filter((o) => o.userData.kind === 'terrain').concat(solidPropMeshes(), ents._solidMeshes())); p = hit ? V2U(hit.point) : null; }
  return p ? [p[0], p[1], p[2] + WP_LIFT] : null;
};
function updateCursor(e) {
  const p = terrainHit(e);
  placePreview(p);
  ringPos = p; if (p) $('#st-cursor').textContent = 'x ' + p[0].toFixed(0) + '  y ' + p[1].toFixed(0) + '  z ' + p[2].toFixed(0) + (S.terrain ? '   cell ' + tv.cellAt(p[0], p[1]).map((v) => Math.round(v)).join(',') : '');
  updateRing(); if (S.tool === 'terrain' && V1.isEditMap() && !GS.converted()) GS.showRing(p); else if (S.tool === 'terrain') terrainReadout(p);
  return p;
}
el.addEventListener('pointermove', (e) => {
  const p = updateCursor(e);
  if (S.pickPoint && S.pickMove) S.pickMove(p);         // S106: choosing a point (e.g. the end of a line of copies)
  if (V1.handleMove(S.tool === 'waypoint' && V1.isDragging() ? wpHit(e) : p, e)) return;      // the prop-aware point only while a path point is dragged (one ray over every prop per move was slow)
  if (rectSel) { rectSel.x1 = e.clientX; rectSel.y1 = e.clientY; drawRect(); }
  if (wpRect) { wpRect.x1 = e.clientX; wpRect.y1 = e.clientY; if (Math.hypot(wpRect.x1 - wpRect.x0, wpRect.y1 - wpRect.y0) >= 4) { rectSel = null; drawRect(wpRect); } return; }
  if (stroke && p) { stroke.last = stroke.props ? (propSurfacePick(e) || p) : p; }      // the Props brush follows the tops of solid props too
  if (S.tool === 'terrain' && S.terra && S.terra.mode === 'quick') QS.move(p);
  if (S.tool === 'tiles') CTL.move(e);
});
el.addEventListener('pointerdown', (e) => {
  if (e.button === 0 && e.altKey && S.tool === 'terrain' && S.project) {          // Alt+click: take the ground's height for 'Set height'
    const q = terrainHit(e); if (q) { S.brush.target = q[2]; S.brush.op = 'level'; terra().mode = 'shape'; refreshTerrainPanel(); log('Set height: ' + (q[2] / 100).toFixed(2) + ' m (taken from the ground)'); }
    return;
  }
  if (e.button !== 0 || !S.project || e.altKey) return;
  try { el.setPointerCapture(e.pointerId); } catch (err) { /* synthetic or lost pointer */ }
  const p = terrainHit(e);
  if (S.pickPoint) { if (p) { const fn = S.pickPoint; S.pickPoint = null; if (S.pickMove) S.pickMove(null); S.pickMove = null; fn(p); } return; }   // S106: the click chooses a point
  if (S.pathLinkFor && clickPathLink(e)) return;           // a new path-walking enemy: this click on a path links it (connections.startPathLink)
  const t = S.tool;
  if (t === 'select') {
    if (V1.handleDown(e)) { ents.gizmo.dragging = false; ents.gizmo.axis = null; vp.controls.enabled = false; return; }   // a path point / waypoint end wins over the gizmo
    if (ents.gizmo.visible && ents.gizmo.axis) return;      // dragging the gizmo
    if (VU.volGizmoBusy()) return;                          // S147 dragging the picked box's handles
    const id = ents.entityAt(e);
    if (id && !ents.locked.has(id)) { if (e.shiftKey) setSelection(S.selection.includes(id) ? S.selection.filter((x) => x !== id) : [...S.selection, id]); else setSelection([id]); }
    else { rectSel = { x0: e.clientX, y0: e.clientY, x1: e.clientX, y1: e.clientY, add: e.shiftKey }; }
  } else if (t === 'tiles') {
    CTL.down(e);
  } else if (t === 'pieces') {
    if (V1.pieceGizmoBusy()) return;                   // dragging the piece's handle
    V1.pickPiece(e);
  } else if (t === 'terrain' && V1.isEditMap() && !GS.converted()) {          // Nintendo ground (gsculpt.js); a converted map uses the full Terrain editor below
    if (!p || !GS.active()) return;
    vp.controls.enabled = false; stroke = { last: p, gs: true }; GS.begin(p);
  } else if (t === 'terrain') {
    if (terra().mode === 'props' && S.terrain) {             // user 2026-10-29: edit props without leaving the props panel
      if (ents.gizmo.visible && ents.gizmo.axis) return;      // dragging the selected prop's handle
      if (terra().placeOne !== false && !terra().erase && !e.shiftKey) {   // a click on a placed prop selects it; Shift+click places on top of it
        const id = ents.entityAt(e), en = id && entityById(id);
        if (en && en.kind === 'prop' && !ents.locked.has(id)) { setSelection([id]); return; }
      }
    }
    if (!p || !S.terrain) return;
    if (S.terraPick) { S.brush.target = p[2]; S.brush.op = 'level'; S.terraPick = false; refreshTerrainPanel(); log('Set height: ' + (p[2] / 100).toFixed(2) + ' m (taken from the ground)'); return; }
    vp.controls.enabled = false;
    if (terra().mode === 'quick') { stroke = { last: p, quick: true }; QS.down(p); }
    else if (terra().mode === 'props' && terra().placeOne !== false && !terra().erase && !terra().set) { const pe = propPlaceOne(propSurfacePick(e) || p); if (pe) setSelection([pe.id]); stroke = { last: p, one: true }; }      // Place one: one click, no painting while held (the stroke only gives the camera back on release)
    else if (terra().mode === 'props') { const ps = terra().erase ? p : (propSurfacePick(e) || p); stroke = { last: ps, props: true, dabs: propDab(ps) ? 1 : 0 }; lastScatter = performance.now(); }
    else { followBegin(); S.brush.cursorZ = p[2]; brush.begin(S.brush.op); brush.apply(p[0], p[1], 0.016); stroke = { last: p, terrain: true }; if (S.brush.op === 'stamp') { brush.end(); followEnd(); stroke = null; } }
  } else if (t === 'scatter') {
    if (!p || !S.placeClass) { if (!S.placeClass) log('pick an entity type in the Catalog first', 'warn'); return; }
    stroke = { last: p, scatter: true }; doScatter(p);
  } else if (t === 'place') {
    // a click on what was just placed (on it, or the same spot) selects it instead of placing a second one (user 2026-12-02: "when i place something and
    // then I click again in the same spot I automatically go to the select so I can change the object"); Shift+click still places another
    if (!e.shiftKey && lastPlaced.length && lastPlacedCls === S.placeClass) {
      const hitId = ents.entityAt(e), alive = lastPlaced.map(entityById).filter(Boolean);
      // the spot the new one would get (grid + the floor under it, like placing below), not the raw pointer hit (that can be a treetop far above)
      let q = p && p.slice(); if (q && snapOn()) { const [sx, sy] = snapXY(q[0], q[1]), gz = ents.groundZ(sx, sy, q[2] + 100); q[0] = sx; q[1] = sy; if (gz != null && isFinite(gz)) q[2] = gz; }
      const near = (x, a) => a && Math.hypot(x.pos[0] - a[0], x.pos[1] - a[1]) < 60 && Math.abs(x.pos[2] - a[2]) < 150;
      const same = alive.find((x) => x.id === hitId) || alive.find((x) => near(x, q) || near(x, p));
      if (same) { lastPlaced = []; setTool('select'); setSelection([same.id]); log('selected ' + (same.name || 'it') + ' - change it in the Inspector (Shift+click places another one there)'); return; }
    }
    if (!p) return;
    if (!S.placeClass) return log('pick an object in the Objects tab first', 'warn');
    const c = V1.findItem(S.placeClass) || catalogEntry(S.placeClass); if (!c) return;
    const once = () => { if (S.placeOnce) { S.placeOnce = false; setTool('select'); log('placed - you are back in Select (pick it again on the left to place more)'); } };      // S170
    // snapped (user 2026-11-30): on the grid and on the ground right under that grid point, turned in 45 degree steps towards the camera
    if (snapOn()) { const [sx, sy] = snapXY(p[0], p[1]), gz = ents.groundZ(sx, sy, p[2] + 100); p[0] = sx; p[1] = sy; if (gz != null && isFinite(gz)) p[2] = +gz.toFixed(1); }
    if (c.kit) { const n0 = S.project.entities.length; V1.placeKit(c, p[0], p[1], p[2]); lastPlaced = S.project.entities.slice(n0).map((x) => x.id); lastPlacedCls = S.placeClass; once(); return; }
    const en = V1.makeEntity(c, p[0], p[1]); en.pos[2] = p[2];
    const face = THREE.MathUtils.radToDeg(Math.atan2(-vp.camera.position.y - p[1], vp.camera.position.x - p[0]));
    en.yaw = S.placeRandYaw ? Math.round(Math.random() * 360) : snapOn() ? Math.round(face / 45) * 45 : +face.toFixed(1);   // faces the camera, like a dropped picture
    if (/\/GWallFlexible/.test(en.cls || '')) { const r = ents.faceCliff(en); if (r) { delete en.props._needLift; log('climbing wall ' + r, 'ok'); } else log('climbing wall: no cliff within 4 m - put it at the foot of a cliff (or use More tools > Draw a climbing wall)', 'warn'); }
    ents.addEntities([en], 'place ' + c.name); setSelection([en.id]); lastPlaced = [en.id]; lastPlacedCls = S.placeClass; offerPathLink(en); if (!e.shiftKey) { /* keep placing: it is a brush-like tool */ }
    once();
  } else if (t === 'route') {
    if (!p) return; (toolState.pts ||= []).push(p); drawTemp();
  } else if (t === 'bridgedraw') {                      // click A, then B: a clay bridge in between (user 2026-10-21)
    if (!p) return; (toolState.pts ||= []).push(p); drawTemp();
    if (toolState.pts.length === 2) { const [a, b] = toolState.pts; toolState.pts = []; drawTemp(); makeBridge(a, b); }
  } else if (t === 'walldraw') {                        // click the foot, then the cliff top: a climbing wall against the cliff (S88)
    if (!p) return; (toolState.pts ||= []).push(p); drawTemp();
    if (toolState.pts.length === 2) { const [a, b] = toolState.pts; toolState.pts = []; drawTemp(); makeWall(a, b); }
  } else if (t === 'ziplinedraw') {                     // click the top, then the landing: a zipline with a game-like wire (S87)
    if (!p) return; (toolState.pts ||= []).push(p); drawTemp();
    if (toolState.pts.length === 2) { const [a, b] = toolState.pts; toolState.pts = []; drawTemp(); makeZipline(a, b); }
  } else if (t === 'pathdraw') {
    if (!p) return; (toolState.pts ||= []).push(p); drawTemp();
  } else if (t === 'waypoint') {
    // a click on empty ground waits for the button to lift: a drag draws a box that selects paths (user 2026-12-05), a click does what it did
    const hp = vp.pick(e, [ents.pathGroup]), gp = wpHit(e);
    if (gp && !(S.wp && S.wp.walkTest) && !(hp && hp.object.userData.handle)) { wpRect = { x0: e.clientX, y0: e.clientY, x1: e.clientX, y1: e.clientY, ev: e, p: gp }; vp.controls.enabled = false; return; }
    if (S.wp) S.wp.multi = null;
    if (V1.wpPointerDown(e, wpHit(e))) { vp.controls.enabled = false; setTimeout(() => { if (!e.buttons) vp.controls.enabled = vp.mode === 'orbit'; }, 0); }
  } else if (t === 'navlink') {
    if (!p) return; (toolState.pts ||= []).push(p);
    if (toolState.pts.length === 2) { S.project.navlinks.push({ id: Math.random().toString(36).slice(2, 10), type: toolState.linkType || 'jump', a: toolState.pts[0], b: toolState.pts[1] }); ents.buildRoutes(); markDirty('json'); emit('entities-changed'); toolState.pts = []; log('nav link added'); }
  } else if (t === 'measure') {
    if (!p) return; const r = vp.measureClick(U2V(...p));
    if (r) { const t2 = $('#measureout'); const msg = (r.dist / 100).toFixed(2) + ' m  (flat ' + (r.horizontal / 100).toFixed(2) + ' m, Δz ' + (r.dz / 100).toFixed(2) + ' m)  ≈ ' + r.pikmin.toFixed(1) + ' Pikmin / ' + r.captain.toFixed(1) + ' Captains'; if (t2) t2.textContent = msg; log('measure: ' + msg); }
  }
});
addEventListener('pointerup', (e) => {
  if (V1.handleUp()) return;
  if (wpRect) {
    const r = wpRect; wpRect = null; if (rectEl) { rectEl.remove(); rectEl = null; } vp.controls.enabled = vp.mode === 'orbit';
    if (Math.hypot(r.x1 - r.x0, r.y1 - r.y0) >= 4) V1.wpSelectRect(r.x0, r.y0, r.x1, r.y1);
    else { S.wp.multi = null; V1.wpPointerDown(r.ev, r.p); renderToolbar(); }
    return;
  }
  if (S.tool === 'tiles' && CTL.up()) return;
  // user 2026-10-29: "zooming and moving stop working in pikmin path mode" - a click that adds a path point turns the camera's mouse control off for
  // the click; it came back only for a click without buttons (never), so after the first point the view was stuck: back on when the button lifts
  if (S.tool === 'waypoint' && !vp.controls.enabled) vp.controls.enabled = vp.mode === 'orbit';
  if (stroke && stroke.gs) { GS.end(); stroke = null; vp.controls.enabled = vp.mode === 'orbit'; return; }
  if (stroke) { if (stroke.terrain) { brush.end(); followEnd(); updateRing(); } if (stroke.quick) QS.up(stroke.last);
    // user 2026-10-28: 'Can the undo of the brush undo the last brush and not the last placed item?' - every dab of one prop brush stroke (or eraser
    // stroke) is one Undo step
    if (stroke.props && stroke.dabs > 1) { const n = Math.min(stroke.dabs, undoList().past.length); mergeUndo(n, terra().erase ? 'erase props (' + stroke.dabs + ' dabs)' : 'paint props (' + stroke.dabs + ' dabs)'); } stroke = null; if (S.tool === 'terrain') vp.controls.enabled = vp.mode === 'orbit'; }
  if (rectSel) {
    const r = rectSel; cancelRect();
    // S147 a click (no drag) on a box picks it - but only when no object is selected: a click on empty space first lets go of the selection as
    // before (big sound boxes cover most of sandspire-bay); another box switches, the picked box again lets it go
    if (Math.hypot(r.x1 - r.x0, r.y1 - r.y0) < 4) { if (!r.add) { const vid = S.selection.length ? null : VU.volumeAt(e); if (vid && vid !== S.volSel) VU.selectVolume(vid); else { VU.clearVolume(true); setSelection([]); } } }
    else { const ids = ents.entitiesInRect(r.x0, r.y0, r.x1, r.y1); setSelection(r.add ? [...new Set([...S.selection, ...ids])] : ids); }
  }
});
vp.onFrame.push((dt) => {
  if (stroke && stroke.scatter && stroke.last && performance.now() - lastScatter > 140) doScatter(stroke.last);
  if (stroke && stroke.gs && stroke.last) GS.apply(stroke.last, Math.min(dt, 0.05));
  if (stroke && stroke.terrain && stroke.last) { S.brush.cursorZ = stroke.last[2]; brush.apply(stroke.last[0], stroke.last[1], Math.min(dt, 0.05)); }      // cursorZ: Level paint edge
  if (stroke && stroke.props && stroke.last && performance.now() - lastScatter > 140) { lastScatter = performance.now(); if (propDab(stroke.last)) stroke.dabs++; }
});
function doScatter(p) {
  lastScatter = performance.now(); const Sc = S.scatter || { count: 6, minSpacing: 120, maxSlope: 35, scaleVar: 0.2 };
  const cls = V1.findItem(S.placeClass) || catalogEntry(S.placeClass); if (!cls) return;
  ents.scatter([p[0], p[1]], S.brush.radius * S.terrain.cell, [cls], Math.round(Sc.count), { minSpacing: Sc.minSpacing, maxSlope: Sc.maxSlope, scaleVar: Sc.scaleVar });
}
function drawRect(src) { if (!rectEl) { rectEl = h('div', { style: { position: 'fixed', border: '1px dashed #6fbf5a', background: '#6fbf5a22', pointerEvents: 'none', zIndex: 20 } }); document.body.append(rectEl); } const r = src || rectSel; Object.assign(rectEl.style, { left: Math.min(r.x0, r.x1) + 'px', top: Math.min(r.y0, r.y1) + 'px', width: Math.abs(r.x1 - r.x0) + 'px', height: Math.abs(r.y1 - r.y0) + 'px' }); }
function cancelRect() { rectSel = null; if (rectEl) { rectEl.remove(); rectEl = null; } }
let tempLine = null;
export function clickMarks(pts, color = '#ffee55') {          // view-space points -> a group of dots on poles
  const grp = new THREE.Group();
  for (const q of pts) {
    const dot = new THREE.Mesh(new THREE.SphereGeometry(22, 14, 10), new THREE.MeshBasicMaterial({ color, depthTest: false }));
    dot.position.copy(q); dot.position.z += 8; dot.renderOrder = 16; grp.add(dot);
    const pole = new THREE.Line(new THREE.BufferGeometry().setFromPoints([q, q.clone().setZ(q.z + 140)]), new THREE.LineBasicMaterial({ color, depthTest: false }));
    pole.renderOrder = 16; grp.add(pole);
  }
  return grp;
}
function drawTemp(wp) {
  if (tempLine) { vp.helpers.remove(tempLine); tempLine = null; }
  if (wp) { const q = toolState.pts || []; if (!q.length) return; const g = new THREE.Mesh(new THREE.SphereGeometry(26, 12, 8), new THREE.MeshBasicMaterial({ color: (V1.KIND_STYLE[S.wp.kind] || V1.KIND_STYLE.walk)[0], depthTest: false })); g.position.copy(U2V(...q[q.length - 1])); g.position.z += 30; g.renderOrder = 15; tempLine = g; vp.helpers.add(g); return; }
  const pts = (toolState.pts || []).map((p) => U2V(p[0], p[1], p[2] + 25)); if (pts.length < 1) return;
  // a marker on every point clicked so far (user 2026-12-03: "when you click to make a bridge or climbing wall or zipline or measure ... you get a
  // point where you clicked first"): a dot with a short pole, drawn over everything
  tempLine = clickMarks(pts.map((q) => q.clone().setZ(q.z - 25)));
  if (pts.length > 1) { const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: '#ffee55', depthTest: false })); l.renderOrder = 15; tempLine.add(l); }
  vp.helpers.add(tempLine);
}
async function makeBridge(a, b) {
  await saveProject();
  const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/bridge-plan', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ a, b }) }).then((x) => x.json()).catch((e) => ({ error: e.message }));
  if (!r || r.error) { log('bridge: ' + ((r && r.error) || 'no answer'), 'warn'); dialog('Draw a bridge', h('div', { class: 'lvl-warn' }, (r && r.error) || 'no answer')); return; }
  const c = (S.catalog || []).find((x) => /\/GBridgeFlexible\./.test(x.cls)); if (!c) return log('no clay bridge in the object list', 'error');
  const en = V1.makeEntity(V1.findItem(c.cls) || c, r.pos[0], r.pos[1]);
  en.pos = r.pos.slice(); en.yaw = r.yaw; en.tilt = [0, -r.slope]; delete en.props._needLift; en.props._bridgeN = r.n;
  ents.addEntities([en], 'draw a bridge'); setSelection([en.id]);
  const ok = r.checks.every((x) => x[0]);
  log('clay bridge drawn: ' + r.n + ' sections (' + r.length_m + ' m), slope ' + r.slope + ' degrees - ' + r.checks.map((x) => (x[0] ? '✓ ' : '✕ ') + x[1]).join(', '), ok ? 'ok' : 'warn');
  if (!ok) dialog('Bridge drawn - check this', h('div', {}, ...r.checks.map((x) => h('div', { class: x[0] ? 'lvl-ok' : 'lvl-warn' }, (x[0] ? '✓ ' : '! ') + x[1])),
    h('div', { class: 'hint' }, 'Move the start / end to open ground (blue in Pikmin paths) and draw it again, or keep it like this.')));
}
async function makeWall(a, b) {
  await saveProject();
  const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/wall-plan', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ a, b }) }).then((x) => x.json()).catch((e) => ({ error: e.message }));
  if (!r || r.error) { log('climbing wall: ' + ((r && r.error) || 'no answer'), 'warn'); dialog('Draw a climbing wall', h('div', { class: 'lvl-warn' }, (r && r.error) || 'no answer')); return; }
  const c = V1.findItem(r.cls) || (S.catalog || []).find((x) => x.cls === r.cls); if (!c) return log('no climbing wall in the object list', 'error');
  const en = V1.makeEntity(c, r.pos[0], r.pos[1]);
  en.pos = r.pos.slice(); en.yaw = r.yaw; delete en.props._needLift; en.props._wallN = r.n;
  ents.addEntities([en], 'draw a climbing wall'); setSelection([en.id]);
  const ok = r.checks.every((x) => x[0]);
  log('climbing wall drawn: ' + r.n + ' sections for a ' + r.height_m + ' m cliff - ' + r.checks.map((x) => (x[0] ? '✓ ' : '✕ ') + x[1]).join(', '), ok ? 'ok' : 'warn');
  if (!ok) dialog('Climbing wall drawn - check this', h('div', {}, ...r.checks.map((x) => h('div', { class: x[0] ? 'lvl-ok' : 'lvl-warn' }, (x[0] ? '✓ ' : '! ') + x[1])),
    h('div', { class: 'hint' }, 'Draw it again at another spot of the cliff, or change its Height on the right.')));
}
async function makeZipline(a, b) {
  await saveProject();
  const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/zipline-plan', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ a, b }) }).then((x) => x.json()).catch((e) => ({ error: e.message }));
  if (!r || r.error) { log('zipline: ' + ((r && r.error) || 'no answer'), 'warn'); dialog('Draw a zipline', h('div', { class: 'lvl-warn' }, (r && r.error) || 'no answer')); return; }
  const c = (S.catalog || []).find((x) => /\/GZiplineSplineMesh\./.test(x.cls)); if (!c) return log('no zipline in the object list', 'error');
  const en = V1.makeEntity(V1.findItem(c.cls) || c, r.pos[0], r.pos[1]);
  en.pos = r.pos.slice(); en.yaw = r.yaw; delete en.props._needLift; en.props.path = r.path;
  ents.addEntities([en], 'draw a zipline'); setSelection([en.id]);
  const ok = r.checks.every((x) => x[0]);
  log('zipline drawn: ' + r.across_m + ' m across, ' + r.drop_m + ' m down, ' + r.points + ' wire points - ' + r.checks.map((x) => (x[0] ? '✓ ' : '✕ ') + x[1]).join(', '), ok ? 'ok' : 'warn');
  if (!ok) dialog('Zipline drawn - check this', h('div', {}, ...r.checks.map((x) => h('div', { class: x[0] ? 'lvl-ok' : 'lvl-warn' }, (x[0] ? '✓ ' : '! ') + x[1])),
    h('div', { class: 'hint' }, 'Draw it again from a higher spot or to a different landing, or move the wire points on the right (Shift + drag = up / down).')));
}
function startRoute(type) { setTool('route'); toolState = { type, pts: [] }; renderToolbar(); log('route (' + type + '): click points, Enter to finish'); }
function startLink(type) { setTool('navlink'); toolState = { linkType: type, pts: [] }; log('nav link (' + type + '): click start then end'); }
async function finishPath() {
  if (S.tool === 'pathdraw') {
    const pts = toolState.pts || []; const en = entityById(S.pathEdit);
    if (en && pts.length >= 2) { const before = JSON.stringify(en.props.path); en.props.path = pts.map((q) => q.map((v) => +v.toFixed(1))); markDirty('json'); const after = JSON.stringify(en.props.path); pushUndo({ label: 'path', undo: () => { en.props.path = before ? JSON.parse(before) : undefined; ents.buildRoutes(); markDirty('json'); emit('entity-edited'); }, redo: () => { en.props.path = JSON.parse(after); ents.buildRoutes(); markDirty('json'); emit('entity-edited'); } }); log('path: ' + pts.length + ' points'); }
    toolState.pts = []; drawTemp(); setTool('select'); ents.buildRoutes(); setSelection([S.pathEdit]); return;
  }
  if (S.tool === 'waypoint') { S.wp.pending = false; V1.wpSelect(null); return; }
  const pts = toolState.pts || []; if (pts.length < 2) { toolState.pts = []; drawTemp(); return; }
  if (S.tool === 'route') { S.project.routes.push({ id: Math.random().toString(36).slice(2, 10), type: toolState.type || 'carry', points: pts, closed: false }); ents.buildRoutes(); markDirty('json'); emit('entities-changed'); log('route added (' + pts.length + ' points)'); }
  toolState.pts = []; drawTemp();
}

// ---------------------------------------------------------------- keyboard
const inField = () => document.activeElement && document.activeElement.matches('input,textarea,select');
// ---------------------------------------------------------------- S103 history panel (user 2026-10-24: 'make the edit a lot better ... easier to edit things')
// every step you did, newest at the bottom; click one to undo / redo up to it. Floats over the 3D view, updates by itself.
function ago(t) { const s = Math.round((Date.now() - (t || Date.now())) / 1000); return s < 60 ? s + ' s ago' : s < 3600 ? Math.round(s / 60) + ' min ago' : Math.round(s / 3600) + ' h ago'; }
function renderHistory() {
  const el = $('#historypanel'); if (!el) return;
  const L = undoList(), list = h('div', { class: 'hist-list' });
  const row = (lab, sub, cls, go) => h('div', { class: 'hist-row ' + cls, onclick: go, title: go ? 'go to this step' : '' }, h('span', {}, lab), h('span', { class: 'muted small' }, sub));
  list.append(row('Start (when the map was opened)', '', L.past.length ? 'past' : 'now', L.past.length ? () => jumpHistory(-L.past.length) : null));
  L.past.forEach((c, k) => { const back = L.past.length - 1 - k; list.append(row(c.label, ago(c.t), back ? 'past' : 'now', back ? () => jumpHistory(-back) : null)); });
  L.future.forEach((c, k) => list.append(row(c.label, 'undone', 'future', () => jumpHistory(k + 1))));
  el.replaceChildren(h('div', { class: 'hist-head' }, h('b', {}, 'History'), h('span', { class: 'grow' }), h('span', { class: 'muted small' }, L.past.length + ' step' + (L.past.length === 1 ? '' : 's') + ' (the last 60 are kept)'),
    button('✕', () => toggleHistory(false), 'mini')), list);
  const now = list.querySelector('.now'); if (now) now.scrollIntoView({ block: 'nearest' });
}
function jumpHistory(d) {
  for (let k = 0; k < Math.abs(d); k++) d < 0 ? undo() : redo();
  ents.refreshGates(); ents.refreshSelection(); emit('entities-changed');
  log((d < 0 ? 'went back ' : 'went forward ') + Math.abs(d) + ' step' + (Math.abs(d) === 1 ? '' : 's'));
}
function toggleHistory(show) {
  let el = $('#historypanel');
  if (show === undefined) show = !el;
  if (!show) { if (el) el.remove(); $('#tb-history')?.classList.remove('active'); return; }
  if (!el) { el = h('div', { id: 'historypanel' }); $('#viewport').append(el); }
  $('#tb-history')?.classList.add('active'); renderHistory();
}
on('undo-changed', () => renderHistory());

// S106-S123: a half-chosen point (line end, circle middle, fill corners, face a point) belongs to the map it was started in
on('project-opened', () => { if (S.pickMove) S.pickMove(null); S.pickPoint = S.pickEnter = S.pickMove = null; });
// S119 (user 2026-10-24: "make the edit a lot better ... easier to edit things"): copy / paste objects, also into another map of the same
// session - ⌘C keeps the selection, ⌘V puts it under the mouse (same layout), standing on the ground like before; one Undo step
let objClip = null, lastEditKey = 0;
// S138: the native Edit menu's Copy / Paste / Select All (⌘C / ⌘V / ⌘A) come here first: 'native' = let the text field do it, 'done' = handled
function menuEdit(kind) {
  const a = document.activeElement, field = a && (/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) || a.isContentEditable), sel = String((window.getSelection && window.getSelection()) || '').length > 0;
  if (field || (kind === 'copy' && sel) || !S.project) return 'native';
  if (performance.now() - lastEditKey < 400) return 'done';                // the key reached the page too and it already did it
  if (kind === 'copy') copyObjects(); else if (kind === 'paste') pasteObjects(); else if (kind === 'selectAll') setSelection(S.project.entities.filter((x) => !ents.locked.has(x.id)).map((x) => x.id));
  return 'done';
}
function copyObjects() {
  const list = S.selection.map(entityById).filter((e) => e && e.pos && e.kind !== 'marker' && e.kind !== 'module');
  if (!list.length) { log('select something to copy first', 'warn'); return 0; }
  const cx = list.reduce((a, e) => a + e.pos[0], 0) / list.length, cy = list.reduce((a, e) => a + e.pos[1], 0) / list.length;
  objClip = { from: S.name, list: list.map((e) => ({ e: JSON.parse(JSON.stringify(e)), dx: e.pos[0] - cx, dy: e.pos[1] - cy, dz: e.pos[2] - ents.groundZ(e.pos[0], e.pos[1], e.pos[2] + 60) })) };
  log(list.length + ' object(s) copied - ⌘V pastes them where the mouse is (also in another map)', 'ok');
  return list.length;
}
function pasteObjects(at) {
  if (!objClip) { log('nothing copied yet: select objects and press ⌘C', 'warn'); return []; }
  at = at || ringPos || [vp.controls.target.x, -vp.controls.target.y, 0];
  const other = objClip.from !== S.name;
  // own models and own custom treasures / creatures live in the map they were made in: not into another one
  const own = (e) => e.kind === 'mesh' || /\/(GOtaP4|GTekP4)/.test(e.cls || '');
  const skip = other ? objClip.list.filter((o) => own(o.e)).length : 0;
  const copies = objClip.list.filter((o) => !(other && own(o.e))).map((o) => {
    const c = JSON.parse(JSON.stringify(o.e)); c.id = Math.random().toString(36).slice(2, 12);
    const x = at[0] + o.dx, y = at[1] + o.dy; c.pos = [+x.toFixed(1), +y.toFixed(1), +(ents.groundZ(x, y) + o.dz).toFixed(1)];
    return c;
  });
  if (skip) log(skip + ' own model(s) / own treasure(s) not pasted: they belong to the map "' + objClip.from + '"', 'warn');
  if (!copies.length) return [];
  ents.addEntities(copies, 'paste ' + copies.length + ' object(s)'); setSelection(copies.map((c) => c.id));
  log(copies.length + ' object(s) pasted', 'ok');
  return copies;
}
// S128: a busy map - show only one kind of object for a while (View > Show only one kind…); right-click the ground > Show hidden objects ends it
async function showOnlyDialog() {
  if (!S.project) return;
  const counts = new Map(); for (const e of S.project.entities) { const g = ents.groupOf(e); counts.set(g, (counts.get(g) || 0) + 1); }
  const groups = [...counts.keys()].sort();
  const v = await dialog('Show only one kind', h('div', { class: 'hint keep' }, 'The other objects are hidden until you pick Every kind (or right-click the ground > Show hidden objects).'),
    [...groups.map((g) => ({ label: g + ' (' + counts.get(g) + ')', value: g })), { label: 'Every kind', value: '*', primary: true }, { label: 'Cancel', value: null }]);
  if (v === null || v === undefined) return;
  ents.showOnly(v === '*' ? null : v); setSelection(S.selection.filter((id) => !ents.hidden.has(id)));
  log(v === '*' ? 'showing every kind again' : 'showing only ' + v + ' - View > Show only one kind > Every kind shows the rest again', 'ok');
}
// S130: what stands on the ground stays on it when the ground is sculpted with a brush (raise, lower, smooth ...): each object's height above
// the floor is noted when the stroke starts and kept when it ends; one Undo step with the stroke
let follow = null;
function followBegin(force = false) {
  follow = null;
  if (!S.project || (!force && brush.kindOf(S.brush.op) !== 'height')) return;
  follow = new Map();
  for (const e of S.project.entities) if (e.pos && ents.followsGround(e)) { const so = ents._standOff(e); if (so != null) follow.set(e.id, so); }
}
function followEnd(labelRe = / stroke$/) {
  const f = follow; follow = null;
  if (!f || !f.size || !labelRe.test((undoList().past.at(-1) || {}).label || '')) return 0;
  const moved = [];
  for (const [id, so] of f) { const e = entityById(id); if (!e) continue; const z = ents.groundZ(e.pos[0], e.pos[1], e.pos[2] + 200) + so; if (isFinite(z) && Math.abs(z - e.pos[2]) > 1) moved.push([e, z]); }
  if (!moved.length) return 0;
  const zs = new Map(moved.map(([e, z]) => [e.id, z]));
  ents._transformCommand(moved.map(([e]) => e), (e) => { e.pos[2] = +zs.get(e.id).toFixed(1); }, 'objects follow the ground');
  mergeUndo(2, (undoList().past.at(-2) || {}).label || 'stroke');
  return moved.length;
}
function doUndo() { const l = undo(); if (l) { log('undo: ' + l); ents.refreshGates(); ents.refreshSelection(); emit('entities-changed'); } }
function doRedo() { const l = redo(); if (l) { log('redo: ' + l); ents.refreshGates(); ents.refreshSelection(); emit('entities-changed'); } }
addEventListener('keydown', (e) => {
  if (inField()) return;
  if (e.key === 'Escape' && S.pickPoint) { S.pickPoint = null; S.pickEnter = null; if (S.pickMove) S.pickMove(null); S.pickMove = null; log('cancelled'); e.preventDefault(); return; }
  if (e.key === 'Enter' && S.pickEnter) { const f = S.pickEnter; S.pickEnter = null; S.pickPoint = null; if (S.pickMove) S.pickMove(null); S.pickMove = null; e.preventDefault(); f(); return; }   // S112: finish choosing points
  if (S.tool === 'terrain' && S.terra && S.terra.mode === 'quick' && QS.key(e)) { e.preventDefault(); return; }   // S99 quick shapes: Esc / Enter / Backspace / R / [ ]
  const mod = e.metaKey || e.ctrlKey;
  if (S.tool === 'tiles' && !mod && CTL.key(e)) { e.preventDefault(); return; }
  if (mod && e.key === 'k') { e.preventDefault(); openPalette(paletteCommands()); return; }
  if (e.key === '?' && !mod) { e.preventDefault(); shortcuts(); return; }
  if (mod && e.altKey && (e.key === 'z' || e.key === 'Ω')) { e.preventDefault(); toggleHistory(); return; }
  if (mod && e.key === 'z') { e.preventDefault(); e.shiftKey ? doRedo() : doUndo(); return; }
  if (mod && e.key === 'y') { e.preventDefault(); doRedo(); return; }
  if (mod && e.key === 's') { e.preventDefault(); saveProject().then(() => log('saved')); return; }
  if (S.tool === 'pieces' && mod && (e.key === 'c' || e.key === 'v' || e.key === 'd')) {          // Decorations: copy / paste the map piece (user 2026-12-05)
    e.preventDefault();
    if (e.key === 'c') V1.copyPiece(); else if (e.key === 'v') V1.pastePiece(ringPos); else if (V1.copyPiece()) V1.pastePiece();
    return;
  }
  if (mod && e.key === 'd') { e.preventDefault(); if (S.volSel && !S.selection.length) { VU.duplicateVolume(); return; } ents.duplicateSelected(); return; }
  if (mod && e.key === 'c' && S.project) { e.preventDefault(); lastEditKey = performance.now(); copyObjects(); return; }
  if (mod && e.key === 'v' && S.project) { e.preventDefault(); lastEditKey = performance.now(); pasteObjects(); return; }
  if (mod && e.key === 'a') { e.preventDefault(); lastEditKey = performance.now(); if (S.project) setSelection(S.project.entities.filter((x) => !ents.locked.has(x.id)).map((x) => x.id)); return; }
  if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); if (S.tool === 'waypoint' && S.wp && S.wp.multi) { V1.removeWpMulti(); return; } if (S.tool === 'waypoint' && S.wp && S.wp.sel) { V1.deleteWpNode(); return; } if (S.tool === 'waypoint' && S.wp && S.wp.gsel) { V1.gameLinkAction('off'); return; } if (S.tool === 'waypoint' && S.wp && S.wp.lsel) { V1.removeWpLine(); return; } if (S.tool === 'waypoint') return; if (S.tool === 'pieces') { V1.removeSelectedPiece(); return; } if (S.volSel && !S.selection.length && VU.deleteVolume()) return; ents.deleteSelected(); return; }
  if (e.code === 'KeyB' && !mod && !e.altKey && S.project) { e.preventDefault(); AB.assetBrowser(!AB.assetsOpen()); return; }      // W5 the asset browser
  if (e.key === 'Escape' && AB.assetsOpen()) { e.preventDefault(); AB.assetBrowser(false); return; }
  if ((e.code === 'PageUp' || e.code === 'PageDown') && !mod) { e.preventDefault(); WH.stepWork((e.code === 'PageUp' ? 1 : -1) * (e.shiftKey ? 25 : 100)); return; }      // W1 work height
  if (e.key === 'Enter') { finishPath(); return; }
  if (e.key === 'Escape') { if (S.tool === 'waypoint' && (toolState.pts || []).length) { finishPath(); return; } toolState = {}; drawTemp(); if (stroke && stroke.terrain) { brush.end(); followEnd(); } stroke = null; VU.clearVolume(true); setSelection([]); S.placeClass = null; renderToolbar(); setTool('select'); return; }
  if ((e.key === '[' || e.key === ']') && S.terrain) {             // 25 % smaller / bigger per press, 0.2 - 60 m wide (S81: down to a Dwarf Bulborb)
    const cell = S.terrain.cell, w = clamp(S.brush.radius * 2 * cell / 100 * (e.key === '[' ? 0.8 : 1.25), 0.2, 60);
    S.brush.radius = w * 100 / 2 / cell; updateRing(); renderToolbar(); if (S.tool === 'terrain') refreshTerrainPanel(); log('brush ' + (w < 1 ? w.toFixed(2) : w.toFixed(1)) + ' m wide');
  }
  if (/^Digit[1-9]$/.test(e.code) && e.shiftKey && !mod) { const i = +e.code.slice(5); if (vp.loadBookmark(i)) log('bookmark ' + i); return; }
  if (/^Digit[1-9]$/.test(e.code) && mod && e.shiftKey) { e.preventDefault(); vp.saveBookmark(+e.code.slice(5)); log('bookmark ' + e.code.slice(5) + ' saved'); return; }
  if (!mod && !e.shiftKey && e.code === 'Digit1') { ents.setGizmoMode('translate'); VU.volGizmoMode('translate'); renderToolbar(); }
  if (!mod && !e.shiftKey && e.code === 'Digit2') { ents.setGizmoMode('rotate'); VU.volGizmoMode('rotate'); renderToolbar(); }
  if (!mod && !e.shiftKey && e.code === 'Digit3') { ents.setGizmoMode('scale'); VU.volGizmoMode('scale'); renderToolbar(); }
  if (e.code === 'KeyF' && !mod) { const sel = S.selection.map((i) => ents.proxies.get(i)).filter(Boolean); if (sel.length) { const b = new THREE.Box3(); sel.forEach((g) => b.expandByObject(g)); vp.focusOn(b); } else if (S.terrain) vp.focusOn(tv.bbox()); }
  if (e.code === 'KeyH' && !mod) { e.altKey ? ents.showAll() : S.selection.forEach((i) => ents.setHidden(i, true)); emit('entities-changed'); }
  if (e.code === 'Tab' || (e.code === 'Escape' && ['captain', 'drone'].includes(vp.mode))) { e.preventDefault(); if (['captain', 'drone'].includes(vp.mode)) vp.exitSpecial(); else vp.setMode(vp.mode === 'orbit' ? 'fly' : 'orbit'); log('camera: ' + vp.mode); }
  if (e.code === 'KeyM' && !mod && !e.shiftKey) { toggleMinimap(); return; }
  if (e.code === 'KeyC' && !mod && !e.shiftKey) { log(vp.captainEye((x, y) => ents.groundZ(x, y)) === 'back' ? 'back to your view' : "Captain's eye (C again: back)"); return; }
});

// ---------------------------------------------------------------- menus
// expert-only menu items (hidden in Simple mode; the toggle is in the top bar)
const ADV_MENU = ['Share project package', 'Import project package', 'New from template', 'Snapshots', 'Which game map',
  'Snap spawn', 'Overlay: ', 'Wireframe', 'Entity labels', 'Game map: show collision', 'Game map: show waypoints', 'Camera: fly', 'Camera: walk',
  'Model textures', 'Real 3D models', 'Pikmin, data tables', 'Export placements', 'Import placements', 'Textures & materials', 'Custom text', 'Game data:',
  'Dependencies', 'What changed', 'Save-game safety', 'Use with other mods', 'Theme:'];
const isAdv = (label) => ADV_MENU.some((a) => String(label).startsWith(a));
// S145 hover texts for the other menus (user 2026-10-25 "show what it does when hover"; View has its own tip per item)
const MENU_TIPS = {
  'New mod…': 'Start a new mod. One mod can hold several maps and game changes.',
  'Open a mod…': 'Open one of your mods to keep working on it.',
  'Add a map to this mod…': 'Put another map in this mod: a new map of your own, or a game map to change.',
  'Where your maps go…': 'Every map of the mod and the game map it replaces (or the new level it becomes), problems in red with their fix, and the caves made of sublevels.',
  'Show the mod\'s folder': 'Open the folder on this Mac where this mod is saved.',
  'Import a mod…': 'Load a Pikmin 4 mod made by someone else (or an older one of yours) to look at it or change it.',
  'Share project package…': 'Save this map as one file you can give to a friend; they open it with Import project package.',
  'Import project package…': 'Open a map file a friend made with Share project package.',
  'New from template…': 'Start a new map from a ready example instead of an empty one.',
  'Save': 'Save your work (also saved by itself when you test or build).',
  'Saved shaders of imported mods…': 'The shaders that mods you imported brought along, kept on this computer: see or remove them.',
  'Test this level…': 'Build only this level (a cave floor: its whole cave), put it where you play (Help > Setup) and start the game: the title screen\'s main button takes you to it.',
  'Export mod (release zip)…': 'Make a zip file of your mod that other people can install.',
  'Undo': 'Take back the last change.', 'Redo': 'Do again what Undo took back.',
  'History (go back to any step)…': 'A list of every change; click one to go back to that moment.',
  'Copy objects': 'Copy the selected objects (paste them in this map or another one).',
  'Paste objects (where the mouse was)': 'Put the copied objects where the mouse last was on the map.',
  'Duplicate': 'Make a copy of the selected objects right next to them.', 'Delete': 'Remove the selected objects.',
  'Select all': 'Select every object in the map.',
  'Mirror copy (left/right)': 'Make a mirrored copy of the selection on the other side of the map - handy for fair battle maps.',
  'Add a cave entrance (to one of your maps)': 'Put a cave entrance in this map that leads to one of your other maps.',
  'Drop to ground': 'Move the selected objects straight down until they stand on the ground.',
  'Snap spawn / exit / ship to the floor': 'Put the Captain start, the way out and the ship exactly on the floor, so nobody starts in the air or under the ground.',
  'Pikmin (speed, strength, immunities…)…': 'Change the Pikmin themselves: how fast they run, how hard they hit, what they are safe from (fire, water ...).',
  'Quests…': 'Change the game\'s quests (tasks the game gives you).',
  'Enemies, Pikmin & treasures…': 'Change enemy health, attack and more; treasure values; Pikmin numbers.',
  'Map look (lighting, sky, fog)…': 'Change the light, the sky colour and the fog of this map.',
  'Dialogue & texts…': 'Change what characters say and other texts of the game.',
  'Caves…': 'Change the game\'s caves: how many floors, which maps, names.',
  'Night expeditions…': 'Change the night missions: which enemies come and how many glow pellets you need.',
  'Events (what each number means)…': 'A list of the game\'s event numbers and what each one does (for switches, gates, cutscenes).',
  'Game rules (start, shop, items, camera …)…': 'Change the rules of the game: how a day starts, what the shop sells, items, the camera.',
  'Pikmin, data tables, save…': 'Expert: every data table of the game, and the save file.',
  'Export placements (JSON)…': 'Expert: save every object of the map as a text file (JSON).',
  'Import placements (JSON)…': 'Expert: load objects from such a JSON text file.',
  'Textures & materials…': 'Use your own pictures (textures) on the ground or models.',
  'Custom text…': 'Your own texts for this mod (names, messages).',
  'Dependencies…': 'Which other mods or game files this mod needs.',
  'What changed (diff)…': 'A list of everything this map changes compared to the game\'s map.',
  'Save-game safety notes…': 'What this mod can do to a save file, and how to keep your save safe.',
  'Use with other mods…': 'How to use this mod together with other mods without them breaking each other.',
  'Build mod…': 'Open the Build tab to turn your map into a mod.', 'Run checklist': 'Open the Check tab: is everything in your level ready to play?',
  'New tools (what they do and where)': 'The tools added in October 2026, where to find them and what they do.',
  'Shortcuts': 'All keyboard keys and mouse moves of the editor.', 'Setup (game files, folders)': 'Where the editor finds the game files, the emulator and your mods.',
  'About': 'Version and who made the editor.',
};
// S144 (user 2026-10-25 "show me what is on or off also show what it does when hover"): an item with on() gets a tick while it is on
// (checked each time the menu opens), tip = the text shown when the mouse rests on it
// 2026-11-30 ("only buttons show that can be used in the current screen"): a menu item that needs something shows only when it is there
const MSEL = () => !!(S.selection && S.selection.length), MPROJ = () => !!S.project, MOWN = () => !!S.project && !V1.isEditMap(), MGAME = () => !!S.project && V1.isEditMap(),
  MAREA = () => !!S.project && (S.project.slot || {}).kind === 'area';
const MENU_WHEN = [['Copy objects', MSEL], ['Duplicate', MSEL], ['Delete', MSEL], ['Mirror copy', MSEL], ['Drop to ground', MSEL], ['Paste objects', MPROJ], ['Select all', MPROJ],
  ['Game map: ', MGAME], ['Add a cave entrance', MAREA],
  ['Add a map to this mod', () => !!S.hack], ['Where your maps go', () => !!S.hack], ["Show the mod's folder", () => !!S.hack], ['Save', MPROJ], ['Test this level', MPROJ], ['Export mod', MPROJ],
  ['Snap spawn / exit / ship', MOWN], ['Share project package', MPROJ], ['Overlay: ', MPROJ], ['Update the Pikmin floor', MPROJ], ['Show only one kind', MPROJ]];
const menuWhen = (label) => (MENU_WHEN.find(([k]) => String(label).startsWith(k)) || [])[1];
function menu(title, items) {
  const ticks = [], hasTicks = items.some((i) => i !== '-' && i.on), conds = [];
  const refresh = () => ticks.forEach(([i, row]) => { let v = false; try { v = !!i.on(); } catch (err) { /* not ready yet: no tick */ } row.classList.toggle('on', v); });
  const showable = () => conds.forEach(([w, row]) => { let v = true; try { v = !!w(); } catch (err) { v = true; } row.style.display = v ? '' : 'none'; });
  const m = h('div', { class: 'menu' + (title === 'Build' ? ' adv' : '') }, h('div', { class: 'mtitle', onclick: (e) => { showable(); document.querySelectorAll('.menu.open').forEach((x) => x !== m && x.classList.remove('open')); m.classList.toggle('open'); if (m.classList.contains('open')) refresh(); e.stopPropagation(); } }, title),
    h('div', { class: 'mitems' }, items.map((i) => {
      if (i === '-') return h('div', { class: 'msep' });
      const row = h('div', { class: 'mitem' + (isAdv(i.label) ? ' adv' : ''), title: i.tip || MENU_TIPS[i.label] || null, onclick: async () => { m.classList.remove('open'); try { await i.run(); } catch (err) { log(i.label + ': ' + err.message, 'error'); } } },
        hasTicks ? h('span', { class: 'tick' }) : null, h('span', { class: 'mlabel' }, i.label), h('span', { class: 'key' }, i.key || ''));
      if (i.on) ticks.push([i, row]);
      const w = i.when || menuWhen(i.label); if (w) conds.push([w, row]);
      return row;
    })));
  return m;
}
addEventListener('click', () => document.querySelectorAll('.menu.open').forEach((x) => x.classList.remove('open')));
startTips();          // S146 hover texts for panel buttons without one
startKeyLabels();     // Windows / Linux: ⌘Z shown as Ctrl+Z (2026-11-10)
on('place-class', () => { S.placeOnce = false; });      // S170 a picture picked on the left: keep placing as before ('Add one' sets placeOnce after this)
$('#menus').append(
  menu('File', [
    { label: 'New mod…', run: HK.newHack }, { label: 'Open a mod…', run: HK.startScreen }, { label: 'Add a map to this mod…', run: () => HK.addMapDialog() }, { label: 'Where your maps go…', tip: 'Every map of the mod and the game map it replaces, with its problems and the caves made of sublevels', run: () => HK.whereWindow() }, { label: 'New cave (Cave builder)…', when: revealHidden, tip: 'A cave built from the game\'s own cave tiles on a grid with no edge', run: () => HK.newCaveBuilder() }, { label: 'Show the mod\'s folder', run: () => (S.hack ? HK.showFolder(S.hack.name) : log('open a mod first', 'warn')) }, '-', { label: 'Import a mod…', run: V1.importModDialog }, '-',
    { label: 'Share project package…', run: TU.sharePackage }, { label: 'Import project package…', run: TU.importPackage }, { label: 'New from template…', run: () => TU.templateDialog((n) => openProject(n)) }, { label: 'Save', key: '⌘S', run: async () => { await saveProject(); log('saved'); } }, '-',
    { label: 'Test this level…', run: V1.testInRyujinx }, { label: 'Export mod (release zip)…', run: V1.exportModDialog }, '-',
    { label: 'Saved shaders of imported mods…', run: savedShadersWindow }]),
  menu('Edit', [
    { label: 'Undo', key: '⌘Z', run: doUndo }, { label: 'Redo', key: '⇧⌘Z', run: doRedo }, { label: 'History (go back to any step)…', key: '⌥⌘Z', run: () => toggleHistory() }, '-', { label: 'Copy objects', key: '⌘C', run: () => copyObjects() }, { label: 'Paste objects (where the mouse was)', key: '⌘V', run: () => pasteObjects() }, { label: 'Duplicate', key: '⌘D', run: () => ents.duplicateSelected() }, { label: 'Delete', key: '⌫', run: () => ents.deleteSelected() },
    { label: 'Select all', key: '⌘A', run: () => setSelection(S.project.entities.map((x) => x.id)) }, { label: 'Mirror copy (left/right)', run: () => ents.mirrorSelected('x') }, { label: 'Add a cave entrance (to one of your maps)', run: () => addCaveEntrance() }, { label: 'Drop to ground', run: () => ents.dropToGround() }, { label: 'Snap spawn / exit / ship to the floor', run: async () => { await saveProject(); const r = await api.snapGround(S.name); log(r.changes.length ? r.changes.map((c) => c.name + ' ' + c.from + ' → ' + c.to).join(', ') : 'spawn / exit / ship already on the floor'); if (r.changes.length) await openProject(S.name); } }, '-']),
  menu('View', [
    ...[['material', 'the paint (grass, sand, rock ...) - the normal look'], ['slope', 'how steep it is: green = flat, yellow = sloped, red = very steep'], ['walk', 'where Pikmin can walk: green = walkable, red = too steep, orange = a step, yellow = too narrow, blue = water, black = hole, purple = cannot be reached'],
      ['tags', 'its ground type (the sound and footprints in the game)'], ['height', 'how high it is: blue = low, green = middle, red = high'], ['collision', 'what the game walks on: green = floor, red = wall, black = a hole'],
      ['nav', 'the Pikmin floor: blue = Pikmin can go there'], ['lod', 'how far it is from the Captain start: green = near (most detail) ... red = far (least detail); white lines = map blocks']]
      .map(([m, tip]) => ({ label: 'Overlay: ' + m, tip: 'Colour the ground by ' + tip + '.', on: () => (S.overlay || 'material') === m, run: () => { S.overlay = m; emit('overlay'); } })), '-',
    { label: 'Wireframe', tip: 'Draw the ground as lines (the triangles it is made of), so you see its shape.', on: () => tv.wire, run: () => tv.setWire(!tv.wire) },
    { label: 'Entity labels', tip: 'Write the name of every object next to it.', on: () => ents.labels, run: () => ents.setLabels(!ents.labels) },
    { label: 'Pictures above objects', tip: 'A small picture floats above every object, so you can find and click it from far away.', on: () => ents.pictures, run: () => { ents.pictures = !ents.pictures; ents.rebuildAll(); } },
    { label: 'Game map: show collision', tip: 'In a game map: show the invisible floor and walls the game really walks on (green / red), on top of what you see.', on: () => { let v = false; ents.ghost.traverse((o) => { if (o.userData.geoKind === 'collision' && o.visible) v = true; }); return v; }, run: () => ents.ghost.traverse((o) => { if (o.userData.geoKind === 'collision' && (!o.userData.invisibleWall || ents.showInvisible)) o.visible = !o.visible; }) },
    { label: 'Game map: show waypoints of the game', tip: 'In a game map: show the paths the game\'s own Pikmin and Oatchi follow (you can still add your own).', on: () => S.showGameLinks !== false, run: () => { S.showGameLinks = S.showGameLinks === false; ents.buildRoutes(); } },
    { label: 'Show boxes (water, hazards, sound, walls)', tip: 'All the coloured boxes of your map. Untick to hide them all here (they stay in the map and keep working in the game).', on: () => !ents.hideBoxes, run: () => { ents.setHideBoxes(!ents.hideBoxes); log('boxes ' + (ents.hideBoxes ? 'hidden (View > Show boxes brings them back)' : 'shown')); } },
    { label: 'Show sound objects (background sounds)', tip: 'The cyan sound boxes and sound objects (wind, water, birds ...). Untick to hide them here; they stay in the map and keep working in the game.', on: () => !ents.hideSound, run: () => { ents.setHideSound(!ents.hideSound); log('sound boxes and objects ' + (ents.hideSound ? 'hidden (View > Show sound objects brings them back)' : 'shown')); } },
    { label: 'Theme: normal / fun', tip: 'Switch between the normal dark look and a bright, fun look. Ticked = fun.', on: () => !!document.getElementById('funtheme'), run: () => V1.setTheme(document.getElementById('funtheme') ? 'normal' : 'fun') },
    { label: 'Show / hide the map', key: 'M', tip: 'The small map in the corner of the view (the M key does the same).', on: () => { const mm = $('#minimap'); return !!mm && mm.style.display !== 'none'; }, run: () => toggleMinimap() }, '-',
    { label: 'Camera: orbit', tip: 'Turn around a point with the right mouse button, zoom with the wheel. The normal camera.', on: () => vp.mode === 'orbit', run: () => vp.setMode('orbit') },
    { label: 'Camera: fly', key: 'Tab', tip: 'Fly freely with W A S D (Q / E = down / up, Shift = faster); look with the right mouse button.', on: () => vp.mode === 'fly', run: () => vp.setMode('fly') },
    { label: 'Camera: walk (Captain eye height)', tip: 'Walk over the ground at the height of the Captain\'s eyes, to see the level like a player.', on: () => vp.mode === 'walk', run: () => vp.setMode('walk') },
    // 2026-12-03: no day + night view in the menu; a day map shows its day, a night map one night (or all three: Show all on the top bar)
    ...[0, 1, 2].map((n) => ({ label: 'Night ' + n + ' (what is there that night)', tip: 'This night map: show night ' + n + ' (also on the top bar).', when: () => !!(S.project && S.project.slot && S.project.slot.mode === 'night'), on: () => ents.nightFilter === n, run: () => { ents.showTime(n); V1.updateTopbar(); } })),
    { label: 'All three nights', tip: 'This night map: show night 0, 1 and 2 together (Show all on the top bar).', when: () => !!(S.project && S.project.slot && S.project.slot.mode === 'night'), on: () => ents.nightFilter == null, run: () => { ents.showTime(null); V1.updateTopbar(); } },
    { label: 'Show only one kind (enemies, treasures …)…', tip: 'Show only one kind of object for a while, e.g. only the enemies. Ticked = a kind is picked; pick Everything to see all again.', on: () => !!ents.kindFilter, run: () => showOnlyDialog() }, '-',
    { label: 'Real 3D models (enemies, treasures, objects)', tip: 'Draw objects with their real game model. Unticked: simple coloured shapes (faster on a slow computer).', on: () => ents.realModels, run: () => { ents.realModels = !ents.realModels; ents.rebuildAll(); log('real models ' + (ents.realModels ? 'on' : 'off')); } },
    { label: 'Model textures', tip: 'Give the real models their game colours and pictures. Unticked: plain grey models.', on: () => ents.textures, run: () => { ents.textures = !ents.textures; ents.rebuildAll(); log('model textures ' + (ents.textures ? 'on' : 'off')); } },
    { label: 'Show invisible helpers (walls, blocks, camera zones)', tip: 'Show what you never see in the game: invisible walls, blocks that keep Pikmin out, camera zones.', on: () => ents.showInvisible, run: () => { ents.setShowInvisible(!ents.showInvisible); renderToolbar(); log('invisible walls, blocks and camera zones ' + (ents.showInvisible ? 'shown' : 'hidden')); } },
    { label: 'Show connections (lines between linked objects)', tip: 'Lines between objects that work together, e.g. a switch and the gate it opens.', on: () => showLines, run: () => setShowLines(!showLines) },
    { label: 'Update the Pikmin floor now', tip: 'Work out again where Pikmin can walk, after you changed the ground.', run: () => updateNavmesh() },
    { label: 'Show the Pikmin floor in every mode', tip: 'Show where Pikmin can walk all the time, not only in the Pikmin paths tool.', on: () => !!S.showFloor, run: () => V1.setShowFloor(!S.showFloor) },
    { label: 'Panel sizes…', tip: 'Make the side panels wider or narrower.', run: panelSizesDialog }, { label: 'Zoom speed…', tip: 'How fast the mouse wheel / trackpad zooms.', run: zoomDialog }, '-',
    { label: "Captain's eye view / back (centre of the screen)", key: 'C', tip: 'Jump down to the Captain\'s eyes where the middle of the screen is; C again goes back.', run: () => vp.captainEye((x, y) => ents.groundZ(x, y)) },
    { label: 'Focus on everything', key: 'F', tip: 'Move the camera so the whole map fits on the screen.', run: () => S.terrain && vp.focusOn(tv.bbox()) },
    { label: 'Top-down view', tip: 'Look straight down on the whole map, like a paper map.', run: () => { const c = tv.center(); const T = S.terrain; vp.setMode('orbit'); vp.controls.target.set(c[0], -c[1], 0); vp.camera.position.set(c[0], -c[1] + 1, (T.n - 1) * T.cell * 0.9); } }]),
  menu('Tools', [{ label: 'Asset browser (every prop and object)…', key: 'B', tip: 'Search all game props and objects: big pictures, sizes next to a Captain, looks (beach, garden, cave ...), favourites, a 3D preview; Place puts it on the ground.', run: () => AB.assetBrowser(!AB.assetsOpen()) }, '-', ...TOOLS.map(([id, label]) => ({ label, tip: TOOL_TIP[id], on: () => S.tool === id, run: () => setTool(id) }))]),
  menu('Game', [{ label: 'Pikmin (speed, strength, immunities…)…', run: () => pikminWindow() }, { label: 'Quests…', run: () => questsWindow() }, { label: 'Enemies, Pikmin & treasures…', run: () => enemiesWindow() }, { label: 'Map look (lighting, sky, fog)…', run: () => mapLookWindow() }, { label: 'Dialogue & texts…', run: () => dialogueWindow() }, { label: 'Caves…', run: () => cavesWindow() }, { label: 'Night expeditions…', run: () => nightWindow() }, { label: 'Events (what each number means)…', run: () => eventsWindow() }, { label: 'Game rules (start, shop, items, camera …)…', run: () => rulesWindow() }, { label: 'Pikmin, data tables, save…', run: gameDataDialog }]),
  menu('Build', [{ label: 'Export placements (JSON)…', run: TU.exportPlacements }, { label: 'Import placements (JSON)…', run: TU.importPlacements }, { label: 'Textures & materials…', run: TU.textureDialog }, { label: 'Custom text…', run: TU.textDialog }, { label: 'Dependencies…', run: TU.depsDialog }, { label: 'What changed (diff)…', run: TU.diffDialog }, { label: 'Save-game safety notes…', run: TU.safetyDialog }, { label: 'Use with other mods…', run: TU.interopDialog }, '-', { label: 'Build mod…', run: () => showRight('Build') }, { label: 'Run checklist', run: () => showRight('Check') }]),
  menu('Help', [{ label: 'Make your first level (step by step)', tip: 'The steps from an empty map to a level you can play, each with a button that does it; ticked when done.', run: () => V1.firstLevelGuide() }, { label: 'New tools (what they do and where)', run: () => newTools() }, { label: 'Shortcuts', run: shortcuts }, { label: 'Setup (game files, folders)', run: () => setupScreen() }, { label: 'Debug: show hidden options', on: revealHidden, tip: 'Shows the options that are hidden for now: Cave builder, random levels, From a mod, Game changes, the routes the carry check draws, and the ExeFS and Apex creatures steps of the setup.', run: () => { setRevealHidden(!revealHidden()); if (C.ents && C.ents.buildRoutes) C.ents.buildRoutes(); log('hidden options ' + (revealHidden() ? 'shown' : 'hidden again'), 'ok'); } }, { label: 'Check for updates…', run: () => SUP.checkForUpdates() }, '-', { label: 'About', run: () => dialog('OnionWorks', h('div', {}, h('img', { src: '/ui/onionworks-icon.png', alt: '', style: 'width:96px;height:96px;display:block;margin:0 auto 8px' }), h('p', {}, 'A level editor for Pikmin 4 · version ' + (S.info.version || '?') + ' · for Pikmin 4 v1.1.1 (emulators and Switch).'), h('p', {}, h('b', {}, 'OnionWorks made by'), h('br'), 'Piook8', h('br'), 'Applesaus88', h('br'), 'K'), h('p', {}, 'Based on ', h('a', { href: 'https://github.com/Chagrilled/P4-DandoriDesktop', target: '_blank', rel: 'noopener', class: 'about-link' }, 'Dandori Desktop'), ' by Noodl/Chagrilled'), h('p', {}, 'Icon/logo made by epicwade123128'), h('p', {}, h('a', { href: 'https://discord.gg/B3C9xsSHeC', target: '_blank', rel: 'noopener', class: 'about-link' }, 'Pikmin 4 Modding Discord server')),
      h('p', { class: 'muted' }, 'Pikmin is a trademark of Nintendo. OnionWorks is a free fan project, not made or endorsed by Nintendo. It contains no game files: it works with your own copy of Pikmin 4. '
        + 'Everything stays on this computer; the game files are only read. It only goes online to ask GitHub whether there is a newer version.'), h('p', { class: 'muted' }, 'Designed and tested by Piook8, Applesaus88 and K; much of the code was written with the AI assistant Claude (Anthropic).'))) }]));
// (user 2026-12-08: 'Make the report a problem button next to help so it is better visible') - its own button on the menu bar, right of Help
$('#menus').append(h('div', { class: 'menu menu-report' }, h('div', { class: 'mtitle', title: 'Makes one zip with the logs to post on the Discord', onclick: () => SUP.reportProblem() }, 'Report a problem')));

// S129: the tools added in October 2026, where to find them and what they do (so they are found, not only by accident)
const NEW_TOOLS = [
  ['Seamless slope texture', 'Terrain > Ground > Texture on slopes', 'No more lines where the ground turns steep (in the editor and the game); the old mapping is still there to compare.'],
  ['Big treasures need room', 'Your level > Pikmin can carry every treasure home > Check', 'Big treasures are checked on the game\'s big-treasure floor (about 1.4 m of room) and get an amber route; small ones lime.'],
  ['Make your first level', 'Help > Make your first level', 'The steps from an empty map to a level you can play, each with a button; ticked when done.'],
  ['A new level of your own', 'Start screen > New mod, or the map button at the top > Add a map', 'Empty ground you shape yourself, in the place of the first cave of the game. Pick a size, then a landscape.'],
  ['Start from a landscape', 'Terrain > Quick shapes (at the top on a new, flat map)', 'Valley with a river, battle arena, rolling hills, island with a moat - in one click.'],
  ['A level to play', 'Terrain > Quick shapes > Add a level to play', 'Puts a Captain start, a Base (the ship), 5 treasures, 4 enemies and a treasure pen (a small puzzle) on dry, flat ground - then move them where you like.'],
  ['Quick shapes', 'Terrain > Quick shapes', 'Hills, plateaus (also with a ramp up), pits, ponds, ramps, paths, walls, rivers, stairs, spiral ramps - click the ground. Line: curvy = click points, Enter.'],
  ['Draw an area', 'Terrain > Quick shapes', 'Click corners, Enter: plateau, pit, pond, water, smooth, walkable, raise, lower, roughen, paint, wall around (with a way in), restore (back to how it was).'],
  ['Copy and paste ground', 'Draw an area > Copy, then Paste', 'Copy a hill with its treasures and paste it anywhere: turned (R), mirrored (M), bigger / smaller ([ ]). Save it as a piece to use in any map.'],
  ['Ready-made pieces', 'Terrain > Quick shapes > Ready-made pieces', 'Hill with a ramp, pond with an island, canyon, mountain with a path, two ledges for a bridge; small puzzles: treasure pens with a dirt-wall, electric (Yellow) or crystal (Rock) door, an island treasure for Blue Pikmin, a gap with bridge parts ... 18 of them: click one, then the ground.'],
  ['Symmetry', 'Terrain > Quick shapes > Symmetry', 'Make both halves of a battle arena the same.'],
  ['Auto paint', 'Terrain > Ground > Auto paint', 'Paints the whole map by rules: rock on cliffs, wet sand at the water ... Tick Repaint after every quick shape and new shapes get painted too.'],
  ['Decorate automatically', 'Terrain > Props (pick props first)', 'Scatters the picked rocks / plants over the map or an area: on flat ground, on slopes, along the water or everywhere.'],
  ['Arrange', 'Inspector > Arrange (select objects first)', 'Copies along a line, in a circle, filling an area; spread evenly, circle, grid; random turn / size; lean with the ground; face a point.'],
  ['Select all like this / Swap for', 'Right-click an object', 'Select every one of that kind; swap them all for another object, standing where they were.'],
  ['Flatten the ground under it', 'Right-click an object', 'A flat spot under treasures, buildings, gates.'],
  ['Copy / paste objects', '⌘C / ⌘V', 'Also into another map.'],
  ['Notes', 'Right-click the ground > Put a note here', 'Yellow notes for yourself - never in the game.'],
  ['Show only one kind', 'View > Show only one kind', 'Only the enemies (or treasures ...) for a while.'],
  ['History', 'Toolbar History, or ⌥⌘Z', 'Every step; click one to go back to it.'],
  ['Recently used', 'Objects tab, at the top', 'The last objects you picked.'],
  ['Bigger interface', '⌘+ / ⌘- / ⌘0 (View menu at the top of the screen)', 'Makes all text and buttons bigger or smaller.'],
  ['Hover to learn', 'Rest the mouse on any menu item or button', 'A short text says what it does. The View menu ticks what is on.'],
  ['Click a box', 'Click a water / hazard / sound box in the view', 'It gets Move / Turn / Size handles and its own Inspector; Delete removes it. New boxes: World tab.'],
  ['Colour legend', 'View > Overlay: slope, walk, height ...', 'A small legend in the corner says what each colour means; Normal colours goes back.'],
  ['Gates that block', 'Inspector > Your level > Obstacles', 'Tells you when the Pikmin can simply walk around a gate or dirt wall (put it across a narrow passage).'],
  ['Closed edge', 'Inspector > Your level (own maps)', 'Tells you when the Captain could walk off the edge of your map; Put a wall around closes it.'],
  ['Hide boxes', 'View > Show boxes / Show sound objects', 'Untick Show boxes to hide every coloured box, or Show sound objects for only the cyan sound boxes and objects (only in the editor).'],
  ['Split into pieces', 'Inspector of your own model', 'A merged model becomes pieces you can move one by one; Join puts them together again.'],
];
// S133: once per computer, a small banner about the new tools (Help > New tools has the list); 'Not now' or 'Show me' hides it for good
const NEW_TOOLS_VER = '2026-10-25';      // S165 bumped: shown once more for the 2026-10-25 tools
function newToolsBanner() {
  let seen = null; try { seen = localStorage.getItem('p4me.newtools'); } catch (e) { return; }      // no storage: no banner (it would come back every time)
  if (seen === NEW_TOOLS_VER || $('#newtoast')) return;
  const done = () => { try { localStorage.setItem('p4me.newtools', NEW_TOOLS_VER); } catch (e) { /* not kept */ } el.remove(); };
  const el = h('div', { id: 'newtoast' }, h('b', {}, 'New: '), 'start a level of your own from the start screen, rest the mouse on any button to learn what it does, click a water / sound box to move it, a closed-edge check, a level to play in one click and more.',
    h('div', { class: 'row' }, button('Show me', () => { done(); newTools(); }, 'mini primary'), button('Not now', done, 'mini')));
  $('#viewport').append(el);
}
// the 'New tools' banner no longer pops up by itself (user 2026-11-30: not more tutorial); Help > New tools still lists them
function newTools() {
  dialog('New tools', h('div', { style: { maxHeight: '60vh', overflowY: 'auto' } }, h('table', { class: 'tbl' }, NEW_TOOLS.map(([name, where, what]) => h('tr', {}, h('td', {}, h('b', {}, name), h('div', { class: 'muted small' }, where)), h('td', {}, what))))));
}
function zoomDialog() {
  const val = h('span', { class: 'muted' }, vp.controls.zoomSpeed.toFixed(1));
  const r = h('input', { type: 'range', min: 0.5, max: 10, step: 0.5, value: vp.controls.zoomSpeed, style: { width: '100%' }, oninput: (e) => { setZoomSpeed(vp, +e.target.value); val.textContent = (+e.target.value).toFixed(1); } });
  const cur = h('input', { type: 'checkbox', checked: vp.controls.zoomToCursor, onchange: (e) => { vp.controls.zoomToCursor = e.target.checked; } });
  dialog('Zoom speed', h('div', { style: { minWidth: '360px' } }, h('div', { class: 'row' }, h('label', {}, 'Mouse wheel / trackpad'), r, val), h('label', {}, cur, ' zoom towards the mouse pointer')));
}

function paletteCommands() {
  return [{ label: testLabel(), run: V1.testInRyujinx }, { label: 'Export mod (release zip)', run: V1.exportModDialog }, { label: 'Save', run: () => saveProject().then(() => log('saved')) },
    { label: 'Start page', run: V1.startScreen }, { label: 'Add a cave entrance (to one of your maps)', run: () => addCaveEntrance() }, { label: 'Edit a game map', run: () => V1.openGameMapDialog() }, { label: 'Import a mod', run: V1.importModDialog }, { label: 'Game changes only (new project)', run: V1.newDataProject },
    { label: 'Pikmin settings (speed, strength, throw, immunities)', run: () => pikminWindow() }, { label: 'Quests', run: () => questsWindow() }, { label: 'Enemies, Pikmin & treasures', run: () => enemiesWindow() }, { label: 'Caves', run: () => cavesWindow() }, { label: 'Dialogue & texts', run: () => dialogueWindow() }, { label: 'Night expeditions', run: () => nightWindow() }, { label: 'Events (what each number means)', run: () => eventsWindow() },
    ...(S.project && S.project.slot && S.project.slot.mode === 'night' ? [0, 1, 2].map((n) => ({ label: 'Night ' + n, run: () => { ents.showTime(n); V1.updateTopbar(); } })) : []),
    { label: 'Game rules', run: () => rulesWindow() }, { label: 'Map look (lighting)', run: () => mapLookWindow() }, { label: 'Pikmin paths (waypoints)', run: () => setTool('waypoint') }, { label: 'Which game map', run: V1.chooseMapDialog },
    { label: 'Shortcuts', run: shortcuts }];
}
function shortcuts() {
  const rows = [['⌘K', 'search everything (objects, quests, enemies, maps, commands)'], ['right-drag', 'turn the camera'], ['middle-drag', 'move the camera sideways'], ['wheel', 'zoom (keeps going close up)'],
    ['W A S D, Q / E', 'move the camera (Shift = faster)'], ['C', "Captain's eye view (C again: back to your view)"], ['M', 'show / hide the map in the corner'], ['B', 'the asset browser (every prop and object)'], ['PgUp / PgDn', 'work height 1 m up / down (Shift: 25 cm)'], ['F', 'focus on the selection'], ['Tab', 'fly camera on / off'],
    ['click', 'select'], ['drag a picture onto the map', 'place it'], ['double-click a picture', 'place it in the middle of the view'],
    ['1 / 2 / 3', 'move / turn / size arrows'], ['click a box (nothing selected)', 'pick a water / hazard / sound box: its handles, Delete, ⌘D copies it'], ['⌘D', 'duplicate'], ['Del', 'delete'], ['⌘Z / ⇧⌘Z', 'undo / redo'], ['⌘A', 'select all'],
    ['H / ⌥H', 'hide the selection / show everything'], ['Enter', 'finish a waypoint line or path'], ['Esc', 'stop placing / cancel connecting'], ['[ ]', 'brush size (Sculpt / Paint) · shape size (Terrain > Quick shapes)'], ['R / ⇧R', 'turn the shape (Terrain > Quick shapes)'], ['Enter / Backspace', 'finish a drawn area / remove its last corner (Quick shapes)'],
    ['⇧⌘1-9 / ⇧1-9', 'save / jump to a camera bookmark'], ['⌘S', 'save'], ['⌥⌘Z', 'History: every step, click one to go back to it'], ['⌘C / ⌘V', 'copy objects / paste them where the mouse is (also into another map)'], ['⌘+ / ⌘- / ⌘0', 'bigger / smaller / normal interface (View menu at the top of the screen)'],
    ['R / ⇧R', 'Quick shapes: turn the shape (or the paste) 15°'], ['M', 'Quick shapes > Paste: mirror it'], ['Enter', 'finish an area, a curvy line, or the corners of Fill an area'],
    ['Backspace', 'Quick shapes: remove the last corner / point'], ['Esc', 'cancel a shape, a paste or choosing a point'], ['right-click an object', 'Select all like this, Swap for another object, Flatten the ground under it']];
  dialog('Shortcuts', h('table', { class: 'tbl' }, rows.map(([k, v]) => h('tr', {}, h('td', {}, h('kbd', {}, k)), h('td', {}, v)))));
}

// ---------------------------------------------------------------- start up
async function boot() {
  try {
    S.info = await api.info();
    relabelMenus();                                   // another emulator / folder / SD card chosen in the setup: the File menu's Test item
    log('OnionWorks ' + (S.info.version || '') + ' ready - game v' + S.info.game + (S.info.ue ? ', Unreal 4.26 found' : ', Unreal NOT found') + (S.info.legacy111 ? '' : ', legacy asset tree missing'));
    S.maps = await api.maps(); emit('maps-loaded'); S.catalog = await api.catalog(); emit('catalog-loaded');
    await V1.loadMapNames(); V1.loadLibrary();
    { let once = false; on('library-loaded', () => { if (!once) { once = true; setTimeout(loadModItems, 500); } }); }     // objects of installed mods (Apex creatures, other mods' enemies)
    log(S.maps.length + ' game maps, ' + S.catalog.length + ' object types');
  } catch (e) { log('backend not reachable: ' + e.message, 'error'); }
  ents.setSnap(S.snap.on, S.snap.grid, S.snap.angle);
  renderToolbar(); startAutosave();
  $('#clearlog').onclick = () => ($('#logbody').textContent = '');
  // no silent reopen of the last project (user 2026-10-19): always choose a hack first - new, one of yours, or an older single map
  try { localStorage.removeItem('p4me.last'); } catch (e) { /* nothing remembered */ }
  HK.showHack(); V1.updateTopbar();
  const su = await setupStatus();                    // no game data yet (a shared copy of the editor): the first-start setup instead of the start screen
  if (su && !su.ready) return setupScreen({ locked: true });
  HK.startScreen();
}
try { if (localStorage.getItem('p4me.theme') === 'fun') V1.setTheme('fun'); } catch (e) { /* private mode */ }
boot();
