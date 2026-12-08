// Backend client
async function j(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).error || msg; } catch (e) { /* not json */ }
    throw new Error(msg);
  }
  return r.json();
}
const post = (url, body) => j(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });

// terrain tool replies: [u32 headerLen][header json][raw typed array]
async function bin(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) { let m = r.statusText; try { m = (await r.json()).error || m; } catch (e) {} throw new Error(m); }
  const buf = await r.arrayBuffer();
  const hl = new DataView(buf).getUint32(0, true);
  const header = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, hl)));
  return { header, data: buf.slice(4 + hl) };
}

export const api = {
  dtList: () => j('/api/dt/list'),
  dtGrid: (asset) => j('/api/dt/grid?asset=' + encodeURIComponent(asset)),
  dtRows: (asset) => j('/api/dt/rows?asset=' + encodeURIComponent(asset)),
  dtRow: (asset, row) => j('/api/dt/row?asset=' + encodeURIComponent(asset) + '&row=' + encodeURIComponent(row)),
  importPackage: (name, buf) => j('/api/package/import?name=' + encodeURIComponent(name), { method: 'POST', body: buf }),
  textTables: () => j('/api/texts/tables'),
  textEntries: (table, q = '') => j('/api/texts/entries?table=' + encodeURIComponent(table) + '&q=' + encodeURIComponent(q)),
  uninstall: (mod) => post('/api/uninstall', { mod }),
  gdPikmin: () => j('/api/gd/pikmin'),
  gdPikminDetail: (c) => j('/api/gd/pikmin/' + c),
  gdTeki: () => j('/api/gd/teki'),
  gdTekiDetail: (c) => j('/api/gd/teki/' + c),
  gdSearch: (q) => j('/api/gd/search?q=' + encodeURIComponent(q)),
  gdValueSearch: (q) => j('/api/gd/value-search?q=' + encodeURIComponent(q)),
  gdBulk: (spec) => post('/api/gd/bulk', spec),
  placeSlots: (cls) => j('/api/placefx/slots?cls=' + encodeURIComponent(cls)),
  placeChoices: () => j('/api/placefx/choices'),
  placeDig: () => j('/api/placefx/dig'),
  assetClones: (clones) => post('/api/asset/clones', { clones }),
  assetRef: (asset) => j('/api/asset/ref?asset=' + encodeURIComponent(asset)),
  assetExportPath: (asset, exp) => post('/api/asset/exportpath', { asset, export: exp }),
  assetSearch: (q) => j('/api/asset/search?q=' + encodeURIComponent(q)),
  assetExports: (asset) => j('/api/asset/exports?asset=' + encodeURIComponent(asset)),
  assetNode: (asset, exp, path) => post('/api/asset/node', { asset, export: exp, path }),
  analyzeLog: (text) => post('/api/logs/analyze', { text }),
  modConflicts: (mod) => j('/api/mods/conflicts?mod=' + encodeURIComponent(mod)),
  saves: () => j('/api/saves'),
  saveTree: (copy, slot, file, path) => post('/api/saves/tree', { copy, slot, file, path }),
  saveSearch: (copy, slot, file, q) => post('/api/saves/search', { copy, slot, file, q }),
  saveSet: (slot, file, edits, copy) => post('/api/saves/set', { slot, file, edits, copy }),
  savesWhere: () => j('/api/saves/where'),
  efwBuild: (id, options) => post('/api/efw/build', { id, options }),
  snapGround: (n) => post('/api/project/' + encodeURIComponent(n) + '/snap-ground', {}),
  mapFloor: (id) => j('/api/map/' + id + '/floor'),
  mapGeometry: (id, mode, project) => j('/api/map/' + id + '/geometry?' + [mode ? 'mode=' + encodeURIComponent(mode) : '', project ? 'project=' + encodeURIComponent(project) : ''].filter(Boolean).join('&')),
  prepareProps: (pkgs) => post('/api/props/prepare', { pkgs }),
  getPropMesh: async (pkg) => { const r = await fetch('/api/prop.mesh?pkg=' + encodeURIComponent(pkg)); if (!r.ok) throw new Error('mesh export failed'); return r.arrayBuffer(); },
  uploadTexture: (n, file, opts = {}) => j('/api/project/' + encodeURIComponent(n) + '/texture?filename=' + encodeURIComponent(file.name) + '&srgb=' + (opts.srgb === false ? 0 : 1) + '&normal=' + (opts.normal ? 1 : 0), { method: 'POST', body: file }),
  texParams: (base) => j('/api/texparams?base=' + encodeURIComponent(base)),
  placementsExport: (n) => j('/api/project/' + encodeURIComponent(n) + '/placements.json'),
  placementsImport: (n, data, replace) => post('/api/project/' + encodeURIComponent(n) + '/placements.json', { data, replace }),
  templates: () => j('/api/templates'),
  fromTemplate: (tid, name, seed = 1) => post('/api/templates/' + tid + '/create', { name, seed }),
  deps: (n) => j('/api/project/' + encodeURIComponent(n) + '/deps'),
  diff: (n, snap) => j('/api/project/' + encodeURIComponent(n) + '/diff' + (snap ? '?snap=' + encodeURIComponent(snap) : '')),
  safety: (n) => j('/api/project/' + encodeURIComponent(n) + '/safety'),
  interop: () => j('/api/interop'),
  info: () => j('/api/info'),
  maps: () => j('/api/maps'),
  placements: (id) => j('/api/map/' + id + '/placements'),
  catalog: () => j('/api/catalog'),
  musicNames: () => j('/api/music-names'),
  materials: (q = '', group = '', limit = 120) => j('/api/materials?q=' + encodeURIComponent(q) + '&group=' + encodeURIComponent(group) + '&limit=' + limit),
  materialGroups: () => j('/api/materials/groups'),
  projects: () => j('/api/projects'),
  getProject: (n) => j('/api/project/' + encodeURIComponent(n)),
  saveProject: (n, p, snapshot = false) => j('/api/project/' + encodeURIComponent(n) + (snapshot ? '?snapshot=1' : ''), { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify(p) }),
  deleteProject: (n) => j('/api/project/' + encodeURIComponent(n), { method: 'DELETE' }),
  getFile: async (n, p) => (await fetch('/api/project/' + encodeURIComponent(n) + '/file/' + p)).arrayBuffer(),
  hasFile: async (n, p) => (await fetch('/api/project/' + encodeURIComponent(n) + '/file/' + p)).ok,
  putFile: (n, p, buf) => j('/api/project/' + encodeURIComponent(n) + '/file/' + p, { method: 'PUT', body: buf }),
  snapshots: (n) => j('/api/project/' + encodeURIComponent(n) + '/snapshots'),
  newProject: (b) => post('/api/project/new', b),          // an empty map (tests; the backend route stayed)
  snapshot: (n, label = '') => post('/api/project/' + encodeURIComponent(n) + '/snapshot?label=' + encodeURIComponent(label), {}),
  restore: (n, s) => post('/api/project/' + encodeURIComponent(n) + '/snapshot/' + s + '/restore', {}),
  getMesh: async (n, id) => (await fetch('/api/project/' + encodeURIComponent(n) + '/mesh/' + id)).arrayBuffer(),
  analyse: (b) => bin('/api/analyse', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(b) }),
  carry: (b) => post('/api/carry', b),
  checklist: (b) => post('/api/checklist', b),
  budget: (b) => post('/api/budget', b),
  exportStart: (b) => post('/api/export', b),
  job: (id, since = 0) => j('/api/job/' + id + '?since=' + since),
  post, get: j,
};
