// Extra dialogs: placement JSON, templates, dependency view, diff, scripting, save safety, interop
import { S } from './state.js';
import { api } from './api.js';
import { h, log, dialog, textfield, select, download } from './util.js';
import { saveProject, openProject } from './projectio.js';

const need = () => { if (!S.project) { log('open a project first', 'warn'); return false; } return true; };
const list = (items, f) => h('div', {}, items.length ? items.map((x) => h('div', { class: 'item' }, f(x))) : h('div', { class: 'muted' }, 'nothing'));

export async function exportPlacements() {
  if (!need()) return; await saveProject();
  const d = await api.placementsExport(S.name);
  download(S.name + '-placements.json', JSON.stringify(d, null, 1), 'application/json'); log('exported ' + d.entities.length + ' placements');
}
export function importPlacements() {
  if (!need()) return;
  const inp = h('input', { type: 'file', accept: '.json' });
  inp.onchange = async () => {
    try {
      const data = JSON.parse(await inp.files[0].text());
      const n = await api.placementsImport(S.name, data, false);
      log('imported ' + n.imported + ' placements'); await openProject(S.name);
    } catch (e) { log('import failed: ' + e.message, 'error'); }
  };
  inp.click();
}
export async function templateDialog(afterCreate) {
  const ts = await api.templates(); const f = { tid: ts[0].id, name: 'MyMap' };
  const r = await dialog('New project from template', h('div', {}, textfield('Project name', f.name, (v) => (f.name = v)),
    select('Template', ts.map((t) => ({ value: t.id, label: t.label })), f.tid, (v) => (f.tid = v))), [{ label: 'Cancel', value: null }, { label: 'Create', primary: true, value: 'ok' }]);
  if (r !== 'ok') return;
  try { await api.fromTemplate(f.tid, f.name.trim().replace(/[^A-Za-z0-9_-]/g, '_')); await afterCreate(f.name.trim().replace(/[^A-Za-z0-9_-]/g, '_')); } catch (e) { log('template failed: ' + e.message, 'error'); }
}
export async function depsDialog() {
  if (!need()) return; await saveProject();
  const d = await api.deps(S.name);
  dialog('Dependencies', h('div', {}, h('h3', {}, 'New in this mod'), list(d.new, (x) => x.asset + '  — ' + x.why), h('h3', {}, 'Overrides game files'), list(d.overridden, (x) => x.asset + '  — ' + x.why), h('h3', {}, 'Uses existing game assets'), list(d.used, (x) => x.asset.split('/').pop() + '  — ' + x.why)));
}
export async function diffDialog() {
  if (!need()) return; await saveProject();
  const snaps = await api.snapshots(S.name); const names = (snaps.snapshots || snaps || []).map((s) => s.name || s);
  if (!names.length) { log('no snapshots yet - one is taken when you build the mod', 'warn'); return; }
  const f = { snap: names[names.length - 1] }; const out = h('div', {});
  const run = async () => { const d = await api.diff(S.name, f.snap); out.replaceChildren(...['added', 'removed', 'moved', 'changed'].map((k) => h('div', {}, h('b', {}, k + ' (' + d[k].length + '): '), d[k].join(', '))), h('div', {}, 'lighting changed: ' + (d.lighting.join(', ') || '—')), h('div', {}, 'treasures Δ ' + d.treasures + ' · volumes Δ ' + d.volumes)); };
  await dialog('What changed since a snapshot', h('div', {}, select('Compare with', names, f.snap, (v) => { f.snap = v; run(); }), out), [{ label: 'Close' }]).catch?.(() => {});
}
export async function safetyDialog() {
  if (!need()) return;
  const n = await api.safety(S.name);
  dialog('Save-game safety', h('div', {}, n.map((x) => h('div', { class: 'lvl-' + (x.level === 'warn' ? 'warn' : x.level === 'error' ? 'error' : 'ok') }, x.text))));
}
export async function interopDialog() {
  const d = await api.interop();
  dialog('Use together with other mods', h('div', {}, h('p', {}, d.advice), list(d.mods, (m) => m.mod + ': ' + m.paks.join(', ') + ' (' + m.folder + ')')));
}

// textures & custom materials -------------------------------------------------------------------------
import { pickMaterial } from './util.js';
import { markDirty } from './state.js';
export async function textureDialog() {
  if (!need()) return;
  const P = S.project; P.textures ||= []; P.materials ||= [];
  const body = h('div', {});
  const draw = () => {
    body.replaceChildren(
      h('h3', {}, 'Textures'), list(P.textures, (t) => h('span', {}, t.name + '  ' + t.w + '×' + t.h + (t.normal ? ' (normal map)' : '') + '  ~' + (t.vramKB || '?') + ' KB VRAM  ', h('button', { onclick: () => { P.textures = P.textures.filter((x) => x.id !== t.id); markDirty('json'); draw(); } }, 'remove'))),
      h('div', { class: 'row' }, h('button', { onclick: () => pick(false) }, 'Import texture…'), h('button', { onclick: () => pick(true) }, 'Import normal map…')),
      h('h3', {}, 'Custom materials'), list(P.materials, (m) => h('span', {}, '' + m.name + ' (copy of ' + m.base.split('/').pop().split('.')[0] + ')  ', h('button', { onclick: () => { P.materials = P.materials.filter((x) => x.id !== m.id); markDirty('json'); draw(); } }, 'remove'))),
      h('button', { onclick: newMat }, 'New material from a game material…'),
      h('div', { class: 'hint' }, 'A custom material copies a game material instance and swaps its textures. Use it on terrain layers or imported meshes via "Game material". Textures are converted to the game format by the Unreal bridge on build.'));
  };
  const pick = (normal) => {
    const inp = h('input', { type: 'file', accept: '.png,.jpg,.jpeg,.tga,.bmp' });
    inp.onchange = async () => {
      try { await saveProject(); const rec = await api.uploadTexture(S.name, inp.files[0], { normal, srgb: !normal }); P.textures.push(rec); log('texture ' + rec.name + ' ' + rec.w + 'x' + rec.h + (rec.warnings.length ? ' (' + rec.warnings.join(', ') + ')' : '')); await saveProject(); draw(); }
      catch (e) { log('texture import failed: ' + e.message, 'error'); }
    };
    inp.click();
  };
  const newMat = async () => {
    const base = await pickMaterial(''); if (!base || base.startsWith('custom:')) return;
    let params; try { params = await api.texParams(base); } catch (e) { log(e.message, 'error'); return; }
    if (!params.length) { log('that material has no texture parameters', 'warn'); return; }
    if (!P.textures.length) { log('import a texture first', 'warn'); return; }
    const f = { name: 'Material' + (P.materials.length + 1), map: {} };
    const rows = params.map((pn) => select(pn, [{ value: '', label: '(keep game texture)' }, ...P.textures.map((t) => ({ value: t.id, label: t.name }))], '', (v) => (f.map[pn] = v)));
    const ok = await dialog('New custom material', h('div', {}, textfield('Name', f.name, (v) => (f.name = v)), ...rows), [{ label: 'Cancel', value: null }, { label: 'Create', primary: true, value: 'ok' }]);
    if (ok !== 'ok') return;
    const mp = Object.fromEntries(Object.entries(f.map).filter(([, v]) => v));
    if (!Object.keys(mp).length) { log('choose at least one texture', 'warn'); return; }
    P.materials.push({ id: 'm' + Math.random().toString(36).slice(2, 8), name: f.name, base, params: mp }); markDirty('json'); draw();
  };
  draw();
  dialog('Textures & materials', body);
}

// text overrides -----------------------------------------------------------------------------------------
export async function textDialog() {
  if (!need()) return;
  const P = S.project; P.texts ||= [];
  const tables = await api.textTables();
  const f = { table: tables.find((t) => t === 'ActionGuide') || tables[0], q: '' };
  const list = h('div', { style: { maxHeight: '260px', overflow: 'auto', border: '1px solid #444' } });
  const mine = h('div', {});
  const drawMine = () => mine.replaceChildren(h('h3', {}, 'Your overrides (' + P.texts.length + ')'), ...P.texts.map((t, i) => h('div', { class: 'item' }, t.table + ' / ' + t.key + ' → ' + t.text.slice(0, 40), h('button', { onclick: () => { P.texts.splice(i, 1); markDirty('json'); drawMine(); } }, '✕'))));
  const load = async () => {
    const r = await api.textEntries(f.table, f.q);
    list.replaceChildren(...r.map((e) => h('div', { class: 'item', onclick: async () => {
      const inp = h('textarea', { style: { width: '100%', height: '70px' } }, e.text);
      const ok = await dialog('Override text: ' + e.key, h('div', {}, h('div', { class: 'hint' }, 'English (US + UK) only. Original: ' + e.text), inp), [{ label: 'Cancel', value: null }, { label: 'Save', primary: true, value: 'ok' }]);
      if (ok === 'ok') { P.texts = P.texts.filter((t) => !(t.table === f.table && t.key === e.key)); P.texts.push({ table: f.table, key: e.key, text: inp.value }); markDirty('json'); drawMine(); }
    } }, e.key + '  —  ' + e.text.slice(0, 60))));
  };
  const sel = select('Text table', tables, f.table, (v) => { f.table = v; load(); });
  const search = h('input', { type: 'text', placeholder: 'search key or text', style: { width: '100%' }, oninput: (ev) => { f.q = ev.target.value; clearTimeout(search._t); search._t = setTimeout(load, 200); } });
  load(); drawMine();
  dialog('Custom text (menus, names, guide texts)', h('div', {}, sel, search, list, mine, h('div', { class: 'hint' }, 'Overrides are packed into a small text pak on build (en-US and en-GB).')));
}

// sharing -------------------------------------------------------------------------------------------------
export async function sharePackage() {
  if (!need()) return; await saveProject();
  const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/package');
  if (!r.ok) { log('package failed', 'error'); return; }
  download(S.name + '.p4map.zip', await r.arrayBuffer(), 'application/zip'); log('project package saved (share it together with the built mod zip)');
}
export function importPackage() {
  const inp = h('input', { type: 'file', accept: '.zip' });
  inp.onchange = async () => {
    const f = inp.files[0]; const name = f.name.replace(/\.p4map\.zip$|\.zip$/i, '').replace(/[^A-Za-z0-9_-]/g, '_');
    try { await api.importPackage(name, await f.arrayBuffer()); log('imported project ' + name); await openProject(name); } catch (e) { log('import failed: ' + e.message, 'error'); }
  };
  inp.click();
}

// game data tables (enemy stats, treasure values, Pikmin properties ...) --------------------------------
