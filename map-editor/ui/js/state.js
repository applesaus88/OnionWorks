// Application state, event bus and undo/redo
export const bus = new EventTarget();
export const emit = (name, detail) => bus.dispatchEvent(new CustomEvent(name, { detail }));
export const on = (name, fn) => bus.addEventListener(name, (e) => fn(e.detail));

export const S = {
  info: null,
  name: null,            // project name
  project: null,         // project.json object (entities, layers, lighting ...)
  terrain: null,         // { n, cell, origin:[x,y], h:Float32Array, tags:Uint8Array, holes:Uint8Array, water:Uint8Array, splat:[Uint8Array, Uint8Array] }
  dirty: new Set(),      // 'json','height','tags','holes','water','splat'
  tool: 'select',
  selection: [],         // entity ids
  catalog: [],
  maps: [],
  overlay: 'material',   // material | slope | walk | tags | height
  brush: { op: 'raise', radius: 12, strength: 0.5, falloff: 0.6, layer: 0, tag: 1, sym: 'none', noiseScale: 8, stamp: 'hill', target: null },
  analysis: null,        // { cls:Uint8Array, stats, classNames }
  carry: null,
  snap: { on: false, grid: 50, angle: 15 },        // grid snapping removed from the editor (user 2026-10-21); kept off for old code paths
  lastSave: 0,
};

// undo --------------------------------------------------------------------------------------------
const undoStack = [], redoStack = [];
export function pushUndo(cmd) { cmd.t ||= Date.now(); undoStack.push(cmd); if (undoStack.length > 60) undoStack.shift(); redoStack.length = 0; emit('undo-changed'); }
export function undo() { const c = undoStack.pop(); if (!c) return false; c.undo(); redoStack.push(c); emit('undo-changed'); return c.label; }
export function redo() { const c = redoStack.pop(); if (!c) return false; c.redo(); undoStack.push(c); emit('undo-changed'); return c.label; }
export const undoTop = () => undoStack.at(-1);
// S110: the last n steps become one (a paste of ground + the objects on it); returns the new step
export function mergeUndo(n, label) {
  if (n < 2 || undoStack.length < n) return undoStack.at(-1);
  const list = undoStack.splice(-n, n);
  const c = { label: label || list.at(-1).label, t: list[0].t, undo: () => { for (let k = list.length - 1; k >= 0; k--) list[k].undo(); }, redo: () => { for (const x of list) x.redo(); } };
  undoStack.push(c); emit('undo-changed'); return c;
}
// S103 history panel: what can be undone (oldest first) and redone (next first)
export const undoList = () => ({ past: undoStack.map((c) => ({ label: c.label, t: c.t })), future: redoStack.slice().reverse().map((c) => ({ label: c.label, t: c.t })) });       // S99: quick shapes check that the last step is still theirs before changing it
export const undoState = () => ({ canUndo: undoStack.length > 0, canRedo: redoStack.length > 0, nextUndo: undoStack.at(-1)?.label, nextRedo: redoStack.at(-1)?.label });
export function clearUndo() { undoStack.length = 0; redoStack.length = 0; emit('undo-changed'); }

export function markDirty(what) { S.dirty.add(what); emit('dirty', what); }

// entity helpers ------------------------------------------------------------------------------------
export const entityById = (id) => S.project?.entities.find((e) => e.id === id);
export function selectedEntities() { return S.selection.map(entityById).filter(Boolean); }
// parts that belong to one object in the game: a carry-tunnel end and its invisible wall (same spot) move, turn and go away together (user 2026-10-19)
const BASE = /\/G(Pod|PodCamp\w*|OnyonCamp\w*|Onyon|DungeonExit)\./;     // a base: pod / landing spots / Onion / cave exit close together
const ATTACH = [[/\/GWarpCarry(Floor|Wall)(Cave)?\./, /\/GInvisibleWallForWarpCarry\./, 40], [BASE, BASE, 350]];
export function attachedOf(e) {
  if (!e || !S.project) return [];
  if (e.p3copy) return S.project.entities.filter((x) => x !== e && x.p3copy === e.p3copy);      // the parts of one placed Pikmin 3 model (2026-11-10)
  if (e.kind === 'module' && e.props && e.props.tile && e.props.tile.kind !== 'DC') return S.project.entities.filter((x) => x.props && x.props.tile && x.props.tile.on === e.id);   // a cave tile's own decorations (cavetiles.js 2026-11-17)
  const rule = ATTACH.find(([a]) => a.test(e.cls || '')); if (!rule) return [];
  return S.project.entities.filter((x) => x !== e && rule[1].test(x.cls || '') && Math.hypot(x.pos[0] - e.pos[0], x.pos[1] - e.pos[1]) < rule[2] && Math.abs(x.pos[2] - e.pos[2]) < 80);
}
export function setSelection(ids) {
  const out = [...ids], extra = new Set();
  for (const id of ids) { const e = entityById(id); for (const a of attachedOf(e)) if (!out.includes(a.id)) { out.push(a.id); extra.add(a.id); } }
  S.selection = out; S.attached = extra; emit('selection', S.selection);
}

// custom (project-defined) treasures appear in the catalog next to the game's own
export const treasureClass = (t) => { const n = 'GOtaP4' + String(t.id).replace(/[^A-Za-z0-9]/g, '').slice(0, 10); return '/Game/Carrot4/Placeables/Objects/Otakara/' + n + '.' + n + '_C'; };
export const enemyClass = (e) => { const n = 'GTekP4' + String(e.id).replace(/[^A-Za-z0-9]/g, '').slice(0, 10); return e.base.split('.')[0].replace(/[^/]+$/, '') + n + '.' + n + '_C'; };
export function customCatalog() {
  return (S.project?.treasures || []).filter((t) => t.base).map((t) => ({ cls: treasureClass(t), name: t.name, category: 'Treasure', group: 'Custom', count: 0, maps: [], custom: true, base: t.base }))
    .concat((S.project?.enemies || []).filter((e) => e.base).map((e) => ({ cls: enemyClass(e), name: e.name, category: 'Enemy', group: 'Custom', count: 0, maps: [], custom: true, base: e.base })));
}
export const catalogEntry = (cls) => S.catalog.find((c) => c.cls === cls) || customCatalog().find((c) => c.cls === cls);
