// W4 set pieces (user 2026-10-26: "it feels clunky ... placing scenery"): a group of placed things (a rock outcrop, a fire pit, a toy corner)
// saved under a name and placed again as one piece in any map - each click puts a copy on the ground there, turned, as its own new group.
// Stored with the saved pieces (backend/pieces.py) as kind 'set': objects only, no ground. Ready-made ones ship in share/pieces.
import { S } from './state.js';
import { h, log, button, checkbox, slider, section, confirmBox, promptBox } from './util.js';
import { showPickPoly } from './panels_right.js';

let C = null, list = null, busy = false, redraw = () => {};
const st = () => (S.setPiece ||= { turn: 0, randTurn: true, name: null, scale: 1 });
export async function refreshSetPieces() { try { list = (await (await fetch('/api/pieces')).json()).filter((p) => p.kind === 'set'); } catch (e) { list = []; } return list; }

// the objects (no Captain start / base markers, no own models: they belong to their map) as a set piece: offsets from the middle, height above the ground
export function pieceFromObjects(ents, ctx = C) {
  const objs = ents.filter((e) => e && e.pos && e.kind !== 'marker' && e.kind !== 'module' && e.kind !== 'mesh');
  if (!objs.length) return null;
  const cx = objs.reduce((a, e) => a + e.pos[0], 0) / objs.length, cy = objs.reduce((a, e) => a + e.pos[1], 0) / objs.length;
  let r = 0;
  const out = objs.map((e) => { const c = JSON.parse(JSON.stringify(e)); delete c.id; delete c.group; const dx = e.pos[0] - cx, dy = e.pos[1] - cy; r = Math.max(r, Math.hypot(dx, dy));
    return { e: c, dx: +dx.toFixed(1), dy: +dy.toFixed(1), dz: +(e.pos[2] - ctx.ents.groundZ(e.pos[0], e.pos[1], e.pos[2] + 60)).toFixed(1) }; });
  return { kind: 'set', v: 1, objs: out, radius: Math.round(r + 100), size: [Math.round(r * 2 + 200), Math.round(r * 2 + 200)] };
}
export async function saveSetPiece(ents, name) {
  const pc = pieceFromObjects(ents); if (!pc) { log('nothing to save: select placed things (not markers or own models)', 'warn'); return null; }
  if (!name) name = await promptBox('Save as a set piece', 'Name (it can be placed in any map: Terrain > Props > Set pieces)', (ents[0] && ents[0].group) || 'My set piece');
  if (!name) return null;
  if (!C) return null;
  const r = await (await fetch('/api/pieces/' + encodeURIComponent(name), { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(pc) })).json();
  if (r.error) { log(r.error, 'warn'); return null; }
  await refreshSetPieces(); redraw(); log('saved the set piece "' + r.name + '" (' + pc.objs.length + ' things) - Terrain > Props > Set pieces places it', 'ok');
  return r.name;
}
// a copy of the piece at (x, y) turned by 'turn' degrees and sized by 'scale', its own new group; one Undo step. A rigid piece (a landmark copied
// from Nintendo's maps) keeps its pieces' heights to each other: all of them stand on the ground height at the centre; other pieces follow the
// ground under each object
export function placeSetPiece(pc, x, y, turn = 0, groupBase = 'set piece', scale = 1) {
  const a = turn * Math.PI / 180, ca = Math.cos(a), sa = Math.sin(a);
  const used = new Set(S.project.entities.map((e) => e.group).filter(Boolean)); let k = 1; while (used.has(groupBase + ' ' + k)) k++;
  const g = groupBase + ' ' + k;
  const z0 = pc.rigid ? C.ents.groundZ(x, y) : 0;
  const out = pc.objs.map((o) => {
    const c = JSON.parse(JSON.stringify(o.e)); c.id = Math.random().toString(36).slice(2, 12); c.group = g;
    const dx = o.dx * scale, dy = o.dy * scale, px = x + dx * ca - dy * sa, py = y + dx * sa + dy * ca;
    c.pos = [+px.toFixed(1), +py.toFixed(1), +((pc.rigid ? z0 : C.ents.groundZ(px, py)) + o.dz * scale).toFixed(1)];
    c.yaw = (((c.yaw || 0) + turn) % 360 + 360) % 360;
    if (scale !== 1) c.scale = (c.scale || [1, 1, 1]).map((v) => +(v * scale).toFixed(4));
    return c;
  });
  C.ents.addEntities(out, 'set piece ' + g);
  log('placed "' + g + '" (' + out.length + ' things; Inspector > Group selects them all)', 'ok');
  return out;
}
// click to place, as often as you like (Esc ends)
export async function useSetPiece(name) {
  const d = await (await fetch('/api/pieces/' + encodeURIComponent(name))).json().catch(() => ({}));
  if (!d || d.kind !== 'set') { log('no set piece "' + name + '"', 'warn'); return false; }
  const s = st(); s.name = name;
  const turnNow = () => (s.randTurn ? Math.round(Math.random() * 8) * 45 : s.turn);
  let t = turnNow();
  const outline = (p) => { if (!p) return showPickPoly([], null); const r = (d.radius || 300) * (s.scale || 1); showPickPoly([[p[0] - r, p[1] - r, p[2]], [p[0] + r, p[1] - r, p[2]], [p[0] + r, p[1] + r, p[2]], [p[0] - r, p[1] + r, p[2]]], null, 'stop'); hint(); };
  const hint = () => { const el = document.getElementById('toolhint'); if (el) el.textContent = 'Click to place "' + name + '" (' + d.objs.length + ' things) · Esc = stop'; };
  const arm = () => { S.pickMove = outline; S.pickPoint = (p) => { showPickPoly([], null); placeSetPiece(d, p[0], p[1], t, name, s.scale || 1); t = turnNow(); arm(); }; S.pickEnter = null; };
  arm(); hint(); log('click the ground to place "' + name + '" (as often as you like, Esc stops)');
  return true;
}
export function setPiecesBlock(ctx, rd) {
  C = ctx; if (rd) redraw = rd;
  const s = st();
  if (list === null) { if (!busy) { busy = true; refreshSetPieces().then(() => { busy = false; redraw(); }); } return [section('Set pieces'), h('div', { class: 'muted' }, 'loading...')]; }
  const marks = list.filter((p) => p.landmark), ready = list.filter((p) => p.builtin && !p.landmark), mine = list.filter((p) => !p.builtin && !p.landmark);
  const btn = (p) => h('button', { class: 'tbtn' + (s.name === p.name ? ' active' : ''), title: (p.about || p.name) + ' (' + p.objects + ' things' + (p.size ? ', ' + Math.round(p.size[0] * (s.scale || 1) / 100) + ' x ' + Math.round(p.size[1] * (s.scale || 1) / 100) + ' m' : '') + (p.height ? ', ' + Math.round(p.height * (s.scale || 1) / 100) + ' m high' : '') + ')', onclick: () => useSetPiece(p.name) }, p.name);
  return [section('Set pieces'),
    marks.length ? h('div', { class: 'muted small' }, 'Landmarks: Nintendo\'s own giant structures, copied piece for piece (placed as one solid piece)') : null,
    marks.length ? h('div', { class: 'opgrid qs-grid' }, marks.map(btn)) : null,
    ready.length ? h('div', { class: 'muted small' }, 'Ready-made (click one, then click the ground)') : null,
    ready.length ? h('div', { class: 'opgrid qs-grid' }, ready.map(btn)) : null,
    mine.length ? h('div', { class: 'muted small' }, 'Your set pieces') : null,
    ...mine.map((p) => h('div', { class: 'row' }, btn(p), button('×', async () => { if (await confirmBox('Delete the set piece "' + p.name + '"?')) { await fetch('/api/pieces/' + encodeURIComponent(p.name), { method: 'DELETE' }); await refreshSetPieces(); redraw(); } }, 'mini'))),
    slider('Size', Math.round((s.scale || 1) * 100), 10, 150, 5, (v) => (s.scale = v / 100), (v) => v + ' %'),
    checkbox('turn each copy randomly', s.randTurn, (v) => (s.randTurn = v)),
    s.randTurn ? null : slider('Turn', s.turn, 0, 359, 15, (v) => (s.turn = v), (v) => v + '°'),
    h('div', { class: 'hint keep' }, 'Make your own: select things that belong together (or one of a group), Inspector > Group > Save as a set piece.')].filter(Boolean);
}
export function initSetPieces(ctx) { C = ctx; }
