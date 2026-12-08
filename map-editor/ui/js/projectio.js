// Project open / save / new / import, autosave, snapshots
import { S, emit, markDirty, clearUndo, pushUndo } from './state.js';
import { api } from './api.js';
import { h, log, dialog, textfield, numfield, select, button, section, confirmBox, pickFile, h as H, promptBox } from './util.js';
import { replaceHeight } from './brushes.js';
import { attachProject } from './hack.js';
import { beginLoad, loadPart } from './loadbar.js';

let ctx = null;   // { tv, vp, ents }
export function bindContext(c) { ctx = c; }

const u8 = (buf, len) => { const a = new Uint8Array(len); if (buf && buf.byteLength) a.set(new Uint8Array(buf).subarray(0, len)); return a; };

export async function openProject(name) {
  log('opening project ' + name + ' ...');
  beginLoad();                       // the loading bar, bottom right, counts the models and textures this map fetches
  const proj = await api.getProject(name);
  const n = proj.terrain.n;
  const hb = await api.getFile(name, 'terrain/height.f32');
  const hn = new DataView(hb).getUint32(0, true);
  if (hn !== n) throw new Error('terrain size mismatch');
  const T = {
    n, cell: proj.terrain.cell, origin: proj.terrain.origin.slice(),
    h: new Float32Array(hb.slice(4)),
    tags: u8(await api.getFile(name, 'terrain/tags.u8'), n * n),
    holes: u8(await api.getFile(name, 'terrain/holes.u8'), n * n),
    water: (await api.hasFile(name, 'terrain/water.u8')) ? u8(await api.getFile(name, 'terrain/water.u8'), n * n) : new Uint8Array(n * n),
    nonav: (await api.hasFile(name, 'terrain/nonav.u8')) ? u8(await api.getFile(name, 'terrain/nonav.u8'), n * n) : new Uint8Array(n * n),    // the No navmesh paint
    ...(await (async () => { if (!(await api.hasFile(name, 'terrain/offset.f32'))) return {}; const a = new Float32Array((await api.getFile(name, 'terrain/offset.f32')).slice(0, n * n * 8)); return a.length === 2 * n * n ? { offx: a.slice(0, n * n), offy: a.slice(n * n) } : {}; })()),    // cliff lines: sideways moves, cm
    edgez: (await api.hasFile(name, 'terrain/edgez.f32')) ? new Float32Array((await api.getFile(name, 'terrain/edgez.f32')).slice(0, n * n * 4)) : new Float32Array(n * n).fill(NaN),    // Level paint edge (NaN = none)
    uvfix: (await api.hasFile(name, 'terrain/uvfix.u8')) ? u8(await api.getFile(name, 'terrain/uvfix.u8'), n * n) : new Uint8Array(n * n),    // the Fix stretched texture brush
    splat: [u8(await api.getFile(name, 'terrain/splat0.rgba'), n * n * 4), u8(await api.getFile(name, 'terrain/splat1.rgba'), n * n * 4)],
  };
  if (proj.baseMap) for (const n of ['map pieces', 'map colours', 'map textures']) loadPart(n, 0, 0);   // the loading bar: a game map's own pieces are coming (v1.js ends them when not)
  S.name = name; S.project = proj; S.terrain = T; S.dirty.clear(); S.analysis = null; S.carry = null; S.selection = [];
  proj.entities ||= []; proj.routes ||= []; proj.navlinks ||= []; proj.volumes ||= []; proj.meshes ||= [];
  clearUndo();
  ctx.tv.build();
  ctx.ents.rebuildAll();
  const [cx, cy] = ctx.tv.center();
  ctx.vp.camera.position.set(cx + (n - 1) * T.cell * 0.55, -(cy - (n - 1) * T.cell * 0.55), Math.max(3000, (n - 1) * T.cell * 0.4));
  ctx.vp.controls.target.set(cx, -cy, 0);
  ctx.vp.applyLighting();
  try { localStorage.removeItem('p4me.last'); } catch (e) { /* nothing remembered */ }   // the editor no longer reopens the last project by itself (user 2026-10-19)
  await attachProject(name);
  // projects made before tilts were read: the game's own tilt of its objects (pins stuck to bags, fans) - shown and kept, not a change
  if (proj.entities.some((e) => e.props && e.props._source && !('tilt' in e))) {
    fetch('/api/project/' + encodeURIComponent(name) + '/tilts').then((r) => r.json()).then((t) => {
      if (S.name !== name || !t || t.error) return;
      let n = 0;
      for (const e of proj.entities) { if (t[e.id]) { e.tilt = t[e.id]; if (e.props._orig) e.props._orig.tilt = t[e.id].slice(); const g = ctx.ents.proxies.get(e.id); if (g) ctx.ents.applyTransform(e, g); n++; } }
      if (n) { markDirty('json'); log(n + ' tilted objects (as in the game) now shown tilted'); }
    }).catch(() => {});
  }
  emit('project-opened', name);
  log('project loaded: ' + proj.entities.length + ' entities');
}

export async function saveProject({ snapshot = false } = {}) {
  if (!S.name) return;
  const name = S.name, T = S.terrain, proj = S.project;
  const tasks = [];
  if (S.dirty.has('height')) {
    const buf = new ArrayBuffer(4 + T.h.byteLength); new DataView(buf).setUint32(0, T.n, true); new Float32Array(buf, 4).set(T.h);
    tasks.push(api.putFile(name, 'terrain/height.f32', buf));
  }
  if (S.dirty.has('tags')) tasks.push(api.putFile(name, 'terrain/tags.u8', T.tags));
  if (S.dirty.has('holes')) tasks.push(api.putFile(name, 'terrain/holes.u8', T.holes));
  if (S.dirty.has('water')) tasks.push(api.putFile(name, 'terrain/water.u8', T.water));
  if (S.dirty.has('uvfix')) tasks.push(api.putFile(name, 'terrain/uvfix.u8', T.uvfix));
  if (S.dirty.has('nonav')) tasks.push(api.putFile(name, 'terrain/nonav.u8', T.nonav));
  if (S.dirty.has('height') && T.offx) { const a = new Float32Array(2 * T.n * T.n); a.set(T.offx, 0); a.set(T.offy, T.n * T.n); tasks.push(api.putFile(name, 'terrain/offset.f32', a)); }
  if (S.dirty.has('edgez') && T.edgez) tasks.push(api.putFile(name, 'terrain/edgez.f32', T.edgez));
  if (S.dirty.has('splat')) { tasks.push(api.putFile(name, 'terrain/splat0.rgba', T.splat[0])); tasks.push(api.putFile(name, 'terrain/splat1.rgba', T.splat[1])); }
  await Promise.all(tasks);
  await api.saveProject(name, proj, snapshot);
  S.dirty.clear(); S.lastSave = Date.now();
  setSaveState('saved ' + new Date().toLocaleTimeString());
  emit('saved');
}
function setSaveState(t) { const el = document.getElementById('savestate'); if (el) el.textContent = t; }

export function startAutosave() {
  setInterval(async () => {
    if (S.name && S.dirty.size) { try { await saveProject(); log('autosaved'); } catch (e) { log('autosave failed: ' + e.message, 'error'); } }
  }, 45000);
  addEventListener('beforeunload', (e) => { if (S.dirty.size) { e.preventDefault(); e.returnValue = ''; } });
  import('./state.js').then(({ on }) => on('dirty', () => setSaveState('unsaved changes')));
}

// ---------------------------------------------------------------- dialogs

export async function openProjectDialog() {
  const list = await api.projects();
  let chosen = null;
  const body = h('div', {}, list.length ? list.map((p) => h('div', { class: 'item', onclick: (e) => { chosen = p.name; [...body.children].forEach((c) => c.classList.remove('sel')); e.currentTarget.classList.add('sel'); } },
    h('b', {}, p.name), h('span', { class: 'sub' }, p.n + '² · ' + p.entities + ' entities · ' + new Date(p.mtime * 1000).toLocaleString()))) : h('div', { class: 'muted' }, 'No projects yet. Use File → New project.'));
  const r = await dialog('Open project', body, [{ label: 'Cancel', value: null }, { label: 'Delete', danger: true, value: 'del' }, { label: 'Open', primary: true, value: 'open' }]);
  if (!chosen) return;
  if (r === 'open') await openProject(chosen);
  if (r === 'del' && (await confirmBox('Delete project', 'Delete "' + chosen + '" and all its files?', 'Delete'))) { await api.deleteProject(chosen); log('deleted ' + chosen); }
}



export async function snapshotsDialog() {
  if (!S.name) return;
  const snaps = await api.snapshots(S.name);
  let chosen = null;
  const body = h('div', {}, snaps.length ? snaps.slice().reverse().map((s) => h('div', { class: 'item', onclick: (e) => { chosen = s; [...body.children].forEach((c) => c.classList.remove('sel')); e.currentTarget.classList.add('sel'); } }, s)) : h('div', { class: 'muted' }, 'No snapshots yet.'));
  const r = await dialog('Snapshots', body, [{ label: 'Close', value: null }, { label: 'Take snapshot now', value: 'make' }, { label: 'Restore selected', primary: true, value: 'restore' }]);
  if (r === 'make') { await saveProject({ snapshot: true }); log('snapshot taken'); }
  if (r === 'restore' && chosen && (await confirmBox('Restore snapshot', 'Restore "' + chosen + '"? A snapshot of the current state is taken first.', 'Restore'))) { await api.restore(S.name, chosen); await openProject(S.name); }
}
