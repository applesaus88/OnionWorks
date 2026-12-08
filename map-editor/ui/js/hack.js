// Hacks (user 2026-10-19: "a project isn't 1 map, it is a total hack"): one mod made of many maps + game changes.
// The editor always starts here (no silent reopen of the last project), the open hack and its maps sit in the top bar, Test / Export build the whole hack.
import { jobView } from './jobview.js';
import { S, emit, on } from './state.js';
import * as UEG from './uegate.js';
import { revealHidden } from './reveal.js';
import { testLabel, intoText, installedText, isRyujinx, relabelMenus } from './target.js';
import { h, log, dialog, button, section, checkbox, select, $ } from './util.js';

let C = null, V1 = null;
export function initHack(ctx, v1) { C = ctx; V1 = v1; }

const J = (url, body, method) => fetch(url, body || method ? { method: method || 'POST', headers: { 'content-type': 'application/json' }, body: body ? JSON.stringify(body) : undefined } : undefined)
  .then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
const MODE = { day: 'Day', night: 'Night', main: 'Main game', hero: "Olimar's Shipwreck Tale", lvs: 'LVS battle list', demo: 'Cutscene objects' };
// (2026-12-08 player friendly: a new level says what it is in the game - 'Mossy Hollow, sublevel 1' / 'Sublevel' / 'New area',
// a swapped map the level it becomes - not the game map it was copied from)
function newLabel(p) {
  if (!S.hack || !p.newLevel) return null;
  if (!p.caveId) return 'New area';
  const fl = (S.hack.members || []).filter((m) => m.caveId === p.caveId).sort((a, b) => (a.newFloor || 0) - (b.newFloor || 0));
  const cv = (S.hack.caves || {})[p.caveId];
  if (!cv && fl.length < 2) return 'Sublevel';
  return ((cv && cv.name) || (fl[0] && (fl[0].menuName || fl[0].name)) || 'Cave') + ', sublevel ' + (fl.findIndex((m) => m.name === p.name) + 1);
}
export const mapLabel = (p) => (p.data ? 'Game changes (quests, enemies, texts …)' : newLabel(p) || (p.into ? V1.mapName(p.into) : null) || (p.slot ? V1.mapName(p.slot) + (MODE[p.mode] ? ' · ' + MODE[p.mode] : '') + (p.edit ? '' : ' (own map)') : 'Your own ground'));
// the map's own name (user 2026-12-05 "an easy way to rename a map"): its name in the game when it has one, else its project name
export const mapTitle = (p) => (p.menuName || niceTitle({ project: p.name, title: p.name }));      // (2026-12-08: 'Serene shores (day)', not 'my-hack-2-serene-shores-day')
const thumb = (p) => (p.data ? h('span', { class: 'mapthumb none' }, '') : p.slot ? V1.mapThumb(p.slot, p.mode) : h('span', { class: 'mapthumb none' }, ''));
const visible = (n) => !/^zz_/.test(n);
const closeTop = () => { const b = document.querySelector('#dialogs .dialog-back:last-child'); if (b) b.remove(); };

export async function refreshHack(name) {
  S.hack = name ? await J('/api/hack/' + encodeURIComponent(name)).catch(() => null) : null;
  showHack();
  emit('hack-changed', S.hack);
  return S.hack;
}

// every map that opens belongs to a hack: its own one, or the open hack (new maps), or a new hack named after it (old single maps)
export async function attachProject(project) {
  try {
    const hk = await J('/api/hack-attach', { project, current: S.hack && S.hack.name });
    if (!S.hack || S.hack.name !== hk.name || !S.hack.maps.includes(project)) await refreshHack(hk.name);
    else showHack();
  } catch (e) { log('mod: ' + e.message, 'warn'); }
}

// ---------------------------------------------------------------- top bar: the hack name (big) + which of its maps is open
export function showHack() {
  const pn = $('#projname'); if (!pn) return;
  pn.classList.add('projpill', 'hackpill');
  pn.title = 'The mod you are working on (one mod with all its maps). Click: rename, open another mod, start a new one';
  pn.replaceChildren(h('b', {}, S.hack ? S.hack.name : 'no mod open'), h('span', { class: 'muted' }, ' ▾'));
  pn.onclick = (ev) => { ev.stopPropagation(); hackMenu(pn); };
  document.title = (S.hack ? S.hack.name + ' — ' : '') + 'OnionWorks';
}
export function mapSwitcher() {
  if (!S.hack) return null;
  const cur = (S.hack.members || []).find((p) => p.name === S.name);
  const n = (S.hack.members || []).length;
  return h('span', { class: 'mappill mapswitch', title: 'The map of your mod you are editing. Click: switch to another map of this mod or add one', onclick: (ev) => { ev.stopPropagation(); mapMenu(ev.currentTarget); } },
    cur ? thumb(cur) : null, h('b', {}, cur ? mapTitle(cur) : 'no map open'), cur ? h('span', { class: 'muted small' }, ' ' + mapLabel(cur)) : null, h('span', { class: 'muted' }, '  ' + (n === 1 ? '1 map' : n + ' maps') + ' ▾'));
}
function popup(anchor, ...rows) {
  document.querySelectorAll('.projmenu').forEach((m) => m.remove());
  const menu = h('div', { class: 'projmenu' }, ...rows);
  const r = anchor.getBoundingClientRect();
  menu.style.left = Math.max(8, Math.min(r.left, innerWidth - 380)) + 'px'; menu.style.top = (r.bottom + 4) + 'px';
  document.body.append(menu);
  setTimeout(() => addEventListener('click', function off(ev) { if (!menu.contains(ev.target)) { menu.remove(); removeEventListener('click', off); } }), 0);
  return menu;
}
const saveFirst = async () => { if (S.name && S.dirty.size) await C.saveProject(); };
async function mapMenu(anchor) {
  if (!S.hack) return;
  await refreshHack(S.hack.name);
  const go = async (fn) => { document.querySelectorAll('.projmenu').forEach((m) => m.remove()); await saveFirst(); await fn(); };
  popup(anchor, h('div', { class: 'muted small' }, 'Maps of ' + S.hack.name),
    ...(S.hack.members || []).map((p) => h('div', { class: 'item hk-map' + (p.name === S.name ? ' sel' : ''), onclick: () => (p.name === S.name ? document.querySelectorAll('.projmenu').forEach((m) => m.remove()) : go(() => C.openProject(p.name))) },
      thumb(p), h('div', {}, h('b', {}, mapTitle(p)), h('div', { class: 'sub' }, mapLabel(p) + ' · ' + p.entities + ' objects')),
      h('span', { class: 'hk-x hk-ren', title: 'Rename this map', onclick: (ev) => { ev.stopPropagation(); go(() => renameMap(p)); } }, 'rename'),
      p.name === S.name ? null : h('span', { class: 'hk-x', title: 'Take this map out of the mod (it is kept, under "Older single maps")', onclick: (ev) => { ev.stopPropagation(); go(() => removeMap(p)); } }, '✕'))),
    h('div', { class: 'msep' }),
    h('div', { class: 'item', onclick: () => go(addMapDialog) }, 'Add a map to this mod…'),
    h('div', { class: 'item', onclick: () => go(whereWindow) }, 'Where your maps go…'),
    h('div', { class: 'item', onclick: () => go(cavesWindow) }, 'Caves and sublevels…'),
    S.name && (S.hack.maps || []).includes(S.name) ? h('div', { class: 'item', onclick: () => go(() => renameMap((S.hack.members || []).find((p) => p.name === S.name) || { name: S.name })) }, 'Rename this map…') : null,
    S.project && S.project.slot && !S.project.slot.edit && !S.project.slot.dataOnly ? h('div', { class: 'item', onclick: () => go(() => V1.chooseMapDialog()) }, 'Which game map does this one replace…') : null);
}
async function removeMap(p) {
  if ((await dialog('Take "' + mapTitle(p) + '" out of ' + S.hack.name + '?', h('div', {}, h('p', {}, 'Nothing is deleted: it stays under "Older single maps" on the start screen.')),
    [{ label: 'Cancel', value: null }, { label: 'Take it out', danger: true, value: 'ok' }])) !== 'ok') return;
  await J('/api/hack/' + encodeURIComponent(S.hack.name) + '/remove', { project: p.name });
  await refreshHack(S.hack.name); emit('hack-maps');
  log(p.name + ' is no longer part of ' + S.hack.name);
}
function hackMenu(anchor) {
  const go = async (fn) => { document.querySelectorAll('.projmenu').forEach((m) => m.remove()); await saveFirst(); await fn(); };
  popup(anchor, h('div', { class: 'muted small' }, S.hack ? 'Your mod: ' + S.hack.name : 'No mod open'),
    S.hack ? h('div', { class: 'item', onclick: () => go(renameHack) }, 'Rename this mod…') : null,
    S.hack ? h('div', { class: 'item', onclick: () => go(addMapDialog) }, 'Add a map…') : null,
    S.hack ? h('div', { class: 'item', onclick: () => go(whereWindow) }, 'Where your maps go…') : null,
    S.hack ? h('div', { class: 'item', title: S.hack.folder || '', onclick: () => go(() => showFolder(S.hack.name)) }, 'Show the mod\'s folder') : null,
    h('div', { class: 'msep' }),
    S.hack ? h('div', { class: 'item', onclick: () => go(deleteHack) }, 'Delete this mod…') : null,
    h('div', { class: 'msep' }),
    h('div', { class: 'item', onclick: () => go(() => startScreen()) }, 'Open another mod…'),
    h('div', { class: 'item', onclick: () => go(newHack) }, ' New mod…'));
}
// the hack's own folder (hack.json, maps/<map>/, build/ = the last built mod) in Finder / Explorer (user 2026-10-19: "make me see the folder")
export async function showFolder(name) {
  try { const r = await J('/api/hack/' + encodeURIComponent(name) + '/show-folder', {}); log('mod folder: ' + r.folder, 'ok'); } catch (e) { log('could not open the folder: ' + e.message, 'error'); }
}
// any hack (the open one from the File menu, every hack of the start screen's list - user 2026-11-10: "where your hacks give the option to delete a mod")
async function deleteHack(hk = S.hack) {
  if (!hk) return;
  const n = (hk.maps || []).length; let binMaps = false, uninstall = false;
  const tgt = (S.info && S.info.install) || { name: 'the emulator' };
  const box = h('input', { type: 'checkbox', onchange: (e) => { binMaps = e.target.checked; } });
  const box2 = h('input', { type: 'checkbox', onchange: (e) => { uninstall = e.target.checked; } });
  const r = await dialog('Delete the mod "' + hk.name + '"?', h('div', {}, h('p', {}, 'The mod goes away. Its ' + n + (n === 1 ? ' map stays' : ' maps stay') + ' under "Older single maps" on the start screen, unless you tick:'),
    h('label', { class: 'row' }, box, ' also put its maps in the bin (map-editor/trash - you can still get them back from there)'),
    h('label', { class: 'row' }, box2, ' also remove the installed mod "' + (hk.modName || hk.name) + '" from ' + tgt.name)), [{ label: 'Cancel', value: null }, { label: 'Delete', danger: true, value: 'ok' }]);
  if (r !== 'ok') return false;
  if (binMaps) for (const m of hk.maps || []) await fetch('/api/project/' + encodeURIComponent(m), { method: 'DELETE' });
  if (uninstall) {
    const u = await J('/api/uninstall', { mod: hk.modName || hk.name }).catch((e) => ({ error: e.message }));
    log(u && u.removed ? 'installed mod removed: ' + (u.path || hk.modName) : 'the mod was not installed in ' + tgt.name, u && u.removed ? 'ok' : 'warn');
  }
  await fetch('/api/hack/' + encodeURIComponent(hk.name), { method: 'DELETE' });
  log('mod "' + hk.name + '" deleted' + (binMaps ? ' (its maps are in map-editor/trash)' : ''), 'ok');
  if (S.hack && S.hack.name === hk.name) { S.hack = null; S.name = null; S.project = null; location.reload(); }     // the open hack: back to the start screen
  return true;
}
// Caves and sublevels (user 2026-12-05: "let me chain things together even if they are different caves> so i for instance easily move floors
// around and that the game fixes stuff in the background"): cave floors of the mod (own maps, copies of floors of any game cave) become the
// sublevels of one new cave; the build numbers them, points every hole at the next sublevel, sends every exit where sublevel 1's goes, gives the
// cave one name and one treasure list. Each change is saved right away.
// (2026-12-08: the panel also sits in the 'Where your maps go' window)
function cavesPanel(onChange) {
  const enc = encodeURIComponent(S.hack.name);
  const box = h('div', { class: 'caveswin' });
  let data = null;
  const post = async (body) => {
    try {
      data = await J('/api/hack/' + enc + '/cave', body); await refreshHack(S.hack.name);
      await syncOpenFromDisk();
      draw(); if (onChange) onChange();
    }
    catch (e) { log(e.message, 'error'); }
  };
  const nm = (m) => { const p = (S.hack.members || []).find((x) => x.name === m.project); return p ? mapTitle(p) : m.title; };
  // user 2026-12-08 ("the add sublevel should let me add every sublevel"): every floor of the game's caves is offered too - picking one makes
  // a copy of it (an edit of that game floor, like Add a map > Cave floor), puts it in the mod and adds it as the next sublevel
  const gameFloors = () => (S.maps || []).filter((m) => /^Madori\/Cave\/Cave\d{3}\/Cave\d{3}_F\d{2}$/.test(m.id))
    .sort((a, b) => a.id.localeCompare(b.id));
  const gameGroup = () => h('optgroup', { label: 'Floors of the game\'s caves (a copy is made)' }, ...gameFloors().map((m) => h('option', { value: 'game:' + m.id }, V1.mapName(m.id) + '  (' + m.id.split('/').pop() + ')')));
  const fromGame = async (id) => {
    let name = (S.hack.name + '-' + V1.mapName(id)).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 56);
    name = await freeMapName(name); if (!name) return null;
    log('copying ' + V1.mapName(id) + ' into the mod … (this takes a few seconds)');
    const r = await fetch('/api/open-game-map', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name, map: id, mode: null }) }).then((x) => x.json()).catch((e) => ({ error: e.message }));
    if (r.error) { log('could not copy ' + V1.mapName(id) + ': ' + r.error, 'error'); return null; }
    await J('/api/hack/' + enc + '/add', { project: name });
    log(V1.mapName(id) + ' is now the map "' + name + '" of this mod', 'ok');
    return name;
  };
  const pickFloor = async (v) => (v.startsWith('game:') ? fromGame(v.slice(5)) : v);
  const newName = h('input', { type: 'text', placeholder: 'Name of the new cave', title: 'The cave\'s name: shown at its entrance and in Leads to' });
  const from = (m) => (m.edit && m.slot ? 'copy of ' + V1.mapName(m.slot) : 'your own ground');
  const draw = () => {
    const caves = data.caves || [], free = data.free || [], loose = data.loose || [];
    const looseGroup = () => (loose.length ? h('optgroup', { label: 'Your sublevels' }, ...loose.map((f) => h('option', { value: f.project }, nm(f) + ' - ' + from(f)))) : null);
    box.replaceChildren(...[
      // (2026-12-08: the long intro went - user "don't put text everywhere")
      ...caves.map((cv) => {
        const ids = cv.floors.map((f) => f.project);
        const move = (i, d) => { const a = ids.slice(); const [x] = a.splice(i, 1); a.splice(i + d, 0, x); post({ id: cv.id, floors: a, name: cv.name }); };
        const name = h('input', { type: 'text', value: cv.name, onchange: (e) => post({ id: cv.id, floors: ids, name: e.target.value }) });
        const addSel = h('select', { onchange: async (e) => { const v = e.target.value; if (!v) return; e.target.disabled = true; const f = await pickFloor(v); if (f) await post({ id: cv.id, floors: [...ids, f], name: cv.name }); else draw(); } },
          h('option', { value: '' }, '+ Add a sublevel…'),
          looseGroup(),
          h('optgroup', { label: 'Maps of this mod' }, ...free.map((f) => h('option', { value: f.project }, nm(f) + ' - ' + from(f))),
            ...caves.filter((o) => o.id !== cv.id).flatMap((o) => o.floors.map((f) => h('option', { value: f.project }, nm(f) + ' (now in ' + o.name + ')')))),
          gameGroup());
        return h('div', { class: 'card cavecard' },
          h('div', { class: 'row', title: cv.id }, h('label', {}, 'Cave'), name),
          ...cv.floors.map((f, i) => h('div', { class: 'row cavefloor' },
            h('b', {}, 'Sublevel ' + (i + 1)), h('span', {}, ' ' + nm(f)), h('span', { class: 'muted small' }, ' ' + from(f)),
            h('span', { style: { flex: '1' } }),
            h('button', { title: 'Up', disabled: i === 0, onclick: () => move(i, -1) }, '▲'),
            h('button', { title: 'Down', disabled: i === cv.floors.length - 1, onclick: () => move(i, 1) }, '▼'),
            h('button', { title: 'Take it out of this cave (it stays a sublevel in no cave)', onclick: () => post({ id: cv.id, floors: ids.filter((x) => x !== f.project), name: cv.name }) }, '✕'),
            h('button', { title: 'Open this map', onclick: async () => { closeTop(); await saveFirst(); await C.openProject(f.project); } }, 'open'))),
          h('div', { class: 'row' }, addSel),
          null);
      }),
      // (user 2026-12-08: '"Sublevels in no cave yet" this doesnt matter' - no card for them; they are offered in the two lists)
      h('div', { class: 'row' }, newName, h('select', { onchange: async (e) => { const v = e.target.value; if (!v) return; e.target.disabled = true; const f = await pickFloor(v); if (f) await post({ id: null, floors: [f], name: newName.value.trim() || undefined }); else draw(); } },
        h('option', { value: '' }, '+ New cave, starting with…'),
        looseGroup(),
        free.length ? h('optgroup', { label: 'Maps of this mod' }, ...free.map((f) => h('option', { value: f.project }, nm(f) + ' - ' + from(f)))) : null,
        gameGroup()))].filter(Boolean));
  };
  const load = async () => { data = await J('/api/hack/' + enc + '/caves'); draw(); };
  return { box, load };
}
// the open map: take over what a window changed on disk (its next save must not undo it)
async function syncOpenFromDisk() {
  if (!S.name || !S.project) return;
  const pj = await J('/api/project/' + encodeURIComponent(S.name)).catch(() => null);
  if (!pj) return;
  S.project.newEntry = pj.newEntry; S.project.slot = Object.assign(S.project.slot || {}, { map: (pj.slot || {}).map, kind: (pj.slot || {}).kind });
  S.project.build = Object.assign(S.project.build || {}, { newCaveId: (pj.build || {}).newCaveId, newFloor: (pj.build || {}).newFloor, newAreaId: (pj.build || {}).newAreaId });
  emit('target-changed');
}
export async function cavesWindow() {
  if (!S.hack) return;
  if (S.name && S.dirty.size) await C.saveProject();
  const cp = cavesPanel();
  try { await cp.load(); } catch (e) { log(e.message, 'error'); return; }
  await dialog('Caves and sublevels - ' + S.hack.name, cp.box, [{ label: 'Close' }]);
}
// rename a map of the open mod: its name (the folder) and its name in the game (menus, radar map, the map button) - user 2026-12-05
export async function renameMap(p) {
  if (!S.hack || !p) return;
  const all = await fetch('/api/projects').then((r) => r.json()).catch(() => []), taken = new Set((Array.isArray(all) ? all : []).map((x) => x.name));
  const inp = h('input', { type: 'text', value: p.name, style: { width: '100%' } });
  const game = h('input', { type: 'text', value: p.menuName || '', placeholder: 'shown at the entrance, in menus and on the radar map', style: { width: '100%' } });
  const err = h('div', { class: 'lvl-warn small' });
  const check = () => { const nm = inp.value.trim().replace(/[^A-Za-z0-9_-]+/g, '-'); err.textContent = nm !== p.name && taken.has(nm) ? 'There is already a map called "' + nm + '": pick another name, or the two overwrite each other.' : ''; };
  inp.addEventListener('input', check);
  const r = await dialog('Rename map', h('div', {}, h('div', { class: 'row' }, h('label', {}, 'Name'), inp), h('div', { class: 'row' }, h('label', {}, 'Name in the game'), game), err,
    null),
  [{ label: 'Cancel', value: null }, { label: 'Rename', primary: true, value: 'ok' }]);
  if (r !== 'ok') return;
  const to = inp.value.trim().replace(/[^A-Za-z0-9_-]+/g, '-') || p.name;
  if (to !== p.name && taken.has(to)) { await dialog('"' + to + '" is taken', h('div', {}, 'There is already a map called "' + to + '". Two maps with one name would overwrite each other: pick another name.'), [{ label: 'OK', primary: true }]); return renameMap(p); }
  const open = p.name === S.name;
  if (open) await saveFirst();
  try {
    const res = await J('/api/hack/' + encodeURIComponent(S.hack.name) + '/rename-map', { from: p.name, to, menuName: game.value });
    if (open) { await C.openProject(res.name); } else await refreshHack(S.hack.name);
    emit('hack-maps');
    log('map renamed: ' + (to !== p.name ? p.name + ' -> ' + to : to) + (res.menuName ? ' (in the game: ' + res.menuName + ')' : ''), 'ok');
  } catch (e) { log('could not rename the map: ' + e.message, 'error'); }
}
// a name for a new map that no other map has (user 2026-12-05: "a warning ... if you want to add a map that has the same name as a map in the
// project. So they dont overwrite each other"): asks for another name while it is taken; null = cancelled
export async function freeMapName(nm) {
  const all = await fetch('/api/projects').then((r) => r.json()).catch(() => []), taken = new Set((Array.isArray(all) ? all : []).map((x) => x.name));
  // (user 2026-12-06 "it says that I already have that level but I removed it a couple of minutes ago"): a map taken out of its mod with ✕ is kept
  // (Older single maps), so its name stays taken. Such a map - in no mod at all - can be put in the bin right here and its name used again
  const hk = taken.has(nm) ? await fetch('/api/hacks').then((r) => r.json()).catch(() => null) : null, loose = new Set(((hk && hk.loose) || []).map((p) => p.name));
  while (nm && taken.has(nm)) {
    const inHack = S.hack && (S.hack.maps || []).includes(nm), old = loose.has(nm) && nm !== S.name;     // never the map that is open now
    let sug = nm.replace(/-\d+$/, ''), i = 2; while (taken.has(sug + '-' + i)) i++; sug = sug + '-' + i;
    const inp = h('input', { type: 'text', value: sug, style: { width: '100%' } });
    const r = await dialog('"' + nm + '" already exists', h('div', {},
      h('p', {}, old ? 'There is still a map called "' + nm + '": one you took out of a mod (taking a map out keeps it, under "Older single maps" on the start screen). Put that old one in the bin to use its name, or give the new one another name.'
        : 'There is already a map called "' + nm + '"' + (inHack ? ' in this mod' : ' in another mod') + '. Two maps with the same name overwrite each other: give the new one another name.'),
      h('div', { class: 'row' }, h('label', {}, 'New name'), inp)),
      [{ label: 'Cancel', value: null }, ...(old ? [{ label: 'Put the old one in the bin', danger: true, value: '\u0000bin' }] : []), { label: 'Use this name', primary: true, onClick: () => inp.value }]);
    if (!r) return null;
    if (r === '\u0000bin') {
      await fetch('/api/project/' + encodeURIComponent(nm), { method: 'DELETE' });
      log('the old "' + nm + '" is in the bin (map-editor/trash): its name is free', 'ok');
      return nm;
    }
    nm = String(r).trim().replace(/[^A-Za-z0-9_-]+/g, '-');
  }
  return nm || null;
}
// two maps of the mod that replace the same game map (user 2026-12-05: "a warning if two maps try to replace the same map"): Day and Night of
// one area are separate games (both allowed); the same game, or 'everything at once' next to any of them, clash. Returns the other map or null.
export function slotClashWith(slot, mode, skip) {
  if (!S.hack || !slot) return null;
  return (S.hack.members || []).find((m) => m.name !== skip && m.slot === slot && !m.newLevel && !m.data && (!m.mode || !mode || m.mode === mode)) || null;
}
// a cave floor (incl. Dandori Challenges) or an overworld area can become a new level of its own; a Dandori Battle arena cannot
export const canBeNewLevel = (slot) => !!slot && (slot.includes('Madori/Cave') || slot.includes('Main/Area/'));
// a duplicate of one of your maps (user 2026-12-08): '<name>-copy', a new level of its own when it can be one, added to the mod and opened
export async function duplicateMap(from) {
  const p = (S.hack && (S.hack.members || []).find((m) => m.name === from)) || {};
  const asNew = canBeNewLevel(p.slot);
  const all = await fetch('/api/projects').then((x) => x.json()).catch(() => []), taken = new Set((Array.isArray(all) ? all : []).map((x) => x.name));
  let nm = from + '-copy'; for (let i = 2; taken.has(nm); i++) nm = from + '-copy-' + i;      // a free name, no question
  log('duplicating ' + mapTitle(p.name ? p : { name: from }) + ' …');
  const r = await J('/api/map-copy', { from, to: nm, newLevel: asNew }).catch((e) => ({ error: e.message }));
  if (!r || r.error) { log('could not duplicate it: ' + ((r && r.error) || '?'), 'error'); return null; }
  if (asNew) { const q = await J('/api/project/' + encodeURIComponent(nm) + '/new-level', { on: true }).catch((e) => ({ error: e.message })); if (!q || q.error) log('could not give it its own slot: ' + ((q && q.error) || '?'), 'error'); }
  await addExisting(nm);
  log('"' + nm + '" is a duplicate of ' + mapTitle(p.name ? p : { name: from }) + (asNew ? ', as a new level of its own' : ''), 'ok');
  return nm;
}
// asks what to do when another map of the mod already replaces it: 'open' (that map is opened), 'take' (the other leaves the mod), null (cancel)
export async function slotClashDialog(other, slot) {
  const r = await dialog(V1.mapName(slot) + ' is already changed in this mod', h('div', {},
    // (2026-12-08 player friendly: one line; what each button does is on the button / its hover text)
    h('p', {}, '"' + mapTitle(other) + '" already replaces it' + (other.mode ? ' (' + (MODE[other.mode] || other.mode) + ')' : '') + '. Two maps on one game map overwrite each other.')),
  [{ label: 'Cancel', value: null }, { label: 'Take its place', value: 'take', title: '"' + mapTitle(other) + '" leaves this mod (kept under Older single maps, nothing is deleted)' }, canBeNewLevel(slot) ? { label: 'Duplicate it', value: 'dup', title: 'A copy of "' + mapTitle(other) + '" as a new level of its own; both stay in the mod' } : null, { label: 'Open "' + mapTitle(other) + '"', primary: true, value: 'open' }].filter(Boolean));
  // (user 2026-12-08: "give the option to duplicate it") a copy of the mod's map as a new level of its own - both stay in the mod, nothing clashes
  if (r === 'dup') { const nm = await duplicateMap(other.name); return nm ? { dup: nm } : null; }
  if (r === 'open') { await saveFirst(); await C.openProject(other.name); return 'open'; }
  if (r === 'take') { await J('/api/hack/' + encodeURIComponent(S.hack.name) + '/remove', { project: other.name }); await refreshHack(S.hack.name); log('"' + other.name + '" left the mod: ' + V1.mapName(slot) + ' is now the new map\'s', 'ok'); return 'take'; }
  return null;
}
async function renameHack() {
  const inp = h('input', { type: 'text', value: S.hack.name });
  const r = await dialog('Rename mod', h('div', { class: 'row' }, h('label', {}, 'Name'), inp), [{ label: 'Cancel', value: null }, { label: 'Rename', primary: true, onClick: () => inp.value }]);
  const nm = (r || '').trim().replace(/[^A-Za-z0-9 _.-]+/g, '-');
  if (!nm || nm === S.hack.name) return;
  try { await J('/api/hack/' + encodeURIComponent(S.hack.name) + '/rename', { to: nm }); await refreshHack(nm); log('mod renamed to ' + nm, 'ok'); } catch (e) { log(e.message, 'error'); }
}

// ---------------------------------------------------------------- start: a hack must be chosen (no silent reopen)
export async function startScreen() {
  const health = await fetch('/api/health').then((r) => r.json()).catch(() => null);
  const all = await J('/api/hacks').catch(() => ({ hacks: [], loose: [] }));
  const hacks = all.hacks.filter((x) => visible(x.name)), loose = all.loose.filter((p) => visible(p.name));
  const locked = !S.project;
  const pick = async (fn) => { closeTop(); await saveFirst(); await fn(); };
  const hackRow = (x) => h('div', { class: 'item hk-row', onclick: () => pick(() => openHack(x.name)) },
    h('div', { class: 'hk-thumbs' }, ...(x.members.length ? x.members.slice(0, 3).map(thumb) : [h('span', { class: 'mapthumb none' }, '')])),
    h('div', {}, h('b', {}, x.name), h('div', { class: 'sub' }, x.members.length ? x.members.length + (x.members.length === 1 ? ' map: ' : ' maps: ') + x.members.slice(0, 4).map((p) => p.menuName || niceTitle({ project: p.name, title: p.name }, x.name)).join(', ') + (x.members.length > 4 ? ' …' : '') : 'no maps yet')),
    h('span', { class: 'hk-date' }, new Date(x.mtime * 1000).toLocaleDateString()),      // (not .sub: that class is pinned to column 2 and broke the row in two)
    h('span', { class: 'hk-x hk-folder', title: 'Show the folder of this mod: ' + (x.folder || ''), onclick: (ev) => { ev.stopPropagation(); showFolder(x.name); } }, 'folder'),
    h('span', { class: 'hk-x hk-del', title: 'Delete this mod (the mod)', onclick: async (ev) => {
      ev.stopPropagation();
      if (await deleteHack(x)) { closeTop(); startScreen(); }
    } }, 'delete'));
  const body = h('div', { class: 'start' },
    h('div', { class: 'scards' },
      h('div', { class: 'scard big', title: 'A mod is your mod: one or more maps (your own levels or changed game maps) that you can test and share.', onclick: () => pick(newHack) }, h('b', {}, 'New mod'), h('div', { class: 'muted small', style: { marginTop: '6px' } }, 'Make a level or change a game map.')),   // S156 what a hack is
      h('div', { class: 'scard big', title: 'Turn an existing mod (a folder, .zip or .pak - also tsuchi / Kadan maps) into a map you can edit here.', onclick: () => pick(V1.importModDialog) }, h('b', {}, 'Import a mod'),
        h('div', { class: 'muted small', style: { marginTop: '6px' } }, 'Change and play someone else\'s mod.')),
      hacks.length ? h('div', { class: 'scard big', onclick: () => pick(() => openHack(hacks[0].name)) }, h('div', { class: 'hk-thumbs' }, ...(hacks[0].members.slice(0, 3).map(thumb))), h('b', {}, 'Continue "' + hacks[0].name + '"')) : null),
    hacks.length ? h('div', {}, section('Your mods'), h('div', { class: 'recent hk-list' }, hacks.map(hackRow))) : null,
    loose.length ? h('details', { class: 'hk-loose', open: !hacks.length }, h('summary', {}, 'Older single maps (' + loose.length + ')'),
      h('div', { class: 'recent' }, loose.slice(0, 40).map((p) => h('div', { class: 'item', onclick: () => pick(async () => { S.hack = null; await C.openProject(p.name); }) }, thumb(p), h('b', {}, p.name),
        h('span', { class: 'sub' }, mapLabel(p) + ' · ' + p.entities + ' objects · ' + new Date(p.mtime * 1000).toLocaleDateString(),
          h('span', { class: 'hk-x', title: 'Put this map in the bin (map-editor/trash)', onclick: async (ev) => { ev.stopPropagation();
            if ((await dialog('Put "' + p.name + '" in the bin?', h('div', {}, 'It moves to map-editor/trash (put the folder back into projects/ to get it back).'), [{ label: 'Cancel', value: null }, { label: 'Put in the bin', danger: true, value: 'ok' }], {})) !== 'ok') return;
            await fetch('/api/project/' + encodeURIComponent(p.name), { method: 'DELETE' }); ev.target.closest('.item').remove(); log(p.name + ' is in the bin', 'ok'); } }, ' ')))))) : null,
    health ? h('details', { class: 'health', open: !health.ready }, h('summary', {}, health.ready ? 'Setup: ok' : 'Setup: something is missing'),
      health.items.map((i) => h('div', { class: i.ok ? 'lvl-ok' : i.required ? 'lvl-error' : 'lvl-warn' }, (i.ok ? '✓ ' : i.required ? '✕ ' : '– ') + i.name, h('span', { class: 'sub' }, ' ' + i.path)))) : null);
  return dialog(locked ? 'Open a mod' : 'Mods', body, locked ? [] : [{ label: 'Close' }], { locked });
}
export async function openHack(name) {
  const hk = await refreshHack(name);
  if (!hk) return startScreen();
  const last = (hk.members || []).slice().sort((a, b) => b.mtime - a.mtime)[0];
  if (last) { S.hack = hk; await C.openProject(last.name); }
  else await addMapDialog(true);
}
export async function newHack() {
  const all = await J('/api/hacks').catch(() => ({ hacks: [] }));
  const free = (b) => { let n = b, i = 2; while (all.hacks.some((x) => x.name === n)) n = b + '-' + i++; return n; };
  const inp = h('input', { type: 'text', value: free('my-hack') });
  const r = await dialog('New mod', h('div', {}, h('div', { class: 'row' }, h('label', {}, 'Name of your mod'), inp),
    null),
  [{ label: 'Back', value: null }, { label: 'Create', primary: true, onClick: () => inp.value }], { locked: !S.project });
  const nm = (r || '').trim().replace(/[^A-Za-z0-9 _.-]+/g, '-');
  if (!nm) return S.project ? null : startScreen();
  try { await J('/api/hack/new', { name: nm }); } catch (e) { log(e.message, 'error'); return newHack(); }
  await refreshHack(nm);
  log('new mod "' + nm + '": add its first map', 'ok');
  return addMapDialog(true);
}
// what kind of map to add: every way to start a map; whatever opens joins the open hack (attachProject)
export async function addMapDialog(first) {
  if (!S.hack) return newHack();
  const all = await J('/api/hacks').catch(() => ({ loose: [] }));
  const loose = all.loose.filter((p) => visible(p.name));
  let chose = false;
  const card = (icon, title, text, fn, pic) => h('div', { class: 'scard big', onclick: async () => { chose = true; closeTop(); await fn(); if (!S.project && !document.querySelector('#dialogs .dialog-back')) addMapDialog(true); } }, pic ? V1.mapThumb(pic) : h('div', { class: 'sicon' }, icon), h('b', {}, title), h('div', { class: 'muted' }, text));
  // user 2026-12-02: "Make this clearer. Remove the game changes option. Give the options. Empty level. Overworld level. Cave floor. dandori battle.
  // dandori challenge. (hide the cave generator for now.)" + "Also hide the make a random challenge" + "or random other level": five cards; the rest
  // only with Help > Debug: show hidden options (reveal.js)
  const dbg = revealHidden();
  const body = h('div', { class: 'start' }, null,
    h('div', { class: 'scards' },
      card('', 'Empty level', 'Flat ground to shape yourself.', () => newLevelDialog({ empty: true })),
      card('', 'Overworld level', 'Change a big area.', () => V1.openGameMapDialog(null, 'area'), 'Area001'),
      card('', 'Cave floor', 'Change a cave floor.', () => V1.openGameMapDialog(null, 'cave'), 'Cave000_F00'),
      card('', 'Dandori Battle', 'Change a battle arena.', () => V1.openGameMapDialog(null, 'battle'), 'DDB_AI001'),
      card('', 'Dandori Challenge', 'Change a challenge.', () => V1.openGameMapDialog(null, 'challenge'), 'Cave003_F00')),
    dbg ? h('div', {}, h('p', { class: 'muted' }, 'Hidden options (Help > Debug: show hidden options):'),
      h('div', { class: 'scards' },
        card('', 'Cave builder', 'Build a cave from the game\'s own cave tiles on a grid with no edge: rooms, corridors, dead ends; they always connect.', newCaveBuilder),
        card('', 'A random battle arena', 'A new Dandori Battle arena for one of the six game arenas, drawn from a seed.', randomArenaDialog),
        card('', 'A random challenge', 'A complete Dandori Challenge drawn from a seed.', randomChallengeDialog),
        card('', 'From a mod', 'The map changes of an existing mod (folder, zip or .pak).', V1.importModDialog),
        card('', 'Game changes', 'Quests, enemies, Pikmin, dialogue and data tables (no map).', V1.newDataProject))) : null,
    dbg && loose.length ? h('details', {}, h('summary', {}, 'One of your older single maps (' + loose.length + ')'),
      h('div', { class: 'recent' }, loose.slice(0, 40).map((p) => h('div', { class: 'item', onclick: async () => { chose = true; closeTop(); await addExisting(p.name); } }, thumb(p), h('b', {}, p.name), h('span', { class: 'sub' }, mapLabel(p)))))) : null,
    null);
  const locked = !S.project;
  const r = await dialog(first ? 'First map' : 'Add a map', body, locked ? [{ label: 'Back', value: 'back' }] : [{ label: 'Cancel', value: null }], { locked });
  if (!chose && locked) return startScreen();           // still no map open: back to the start
  return r;
}
// W-R a random challenge (free-rein 2026-11-22): samples/make_random_challenge.py draws a whole Dandori Challenge from a seed (rooms 3 m apart,
// a lock per neck that the newest Pikmin type opens, wild types in the rooms, treasures, a landmark), checks it and saves it as a project
export async function randomChallengeDialog() {
  if (!S.hack) return newHack();
  const have = await fetch('/api/projects').then((r) => r.json()).catch(() => []), names = new Set((Array.isArray(have) ? have : []).map((p) => p.name));
  const inp = h('input', { type: 'number', min: '1', max: '99999', value: String(1 + Math.floor(Math.random() * 99999)) });
  const diff = h('select', {}, [['normal', 'Normal (7:00)'], ['easy', 'Easy (9:00, fewer creatures)'], ['hard', 'Hard (5:30, more and tougher creatures)']].map(([v, t]) => h('option', { value: v }, t)));
  const r = await dialog('A random challenge', h('div', {}, seedRow(inp), h('div', { class: 'row' }, h('label', {}, 'Difficulty'), diff),
    h('div', { class: 'hint' }, 'The same seed always draws the same level. It takes the place of Last-Frost Cavern, like the other challenge levels. Drawing and checking it takes about a minute.')),
  [{ label: 'Cancel', value: null }, { label: 'Draw it', primary: true, onClick: () => inp.value + ':' + diff.value }]);
  const [seedTxt, level] = String(r || '').split(':');
  const seed = parseInt(seedTxt, 10);
  if (!seed) return null;
  const dn = level && level !== 'normal' ? '-' + level : '';
  let nm = (S.hack.name + '-random-' + seed + dn).toLowerCase().replace(/[^a-z0-9_-]+/g, '-');
  for (let i = 2; names.has(nm); i++) nm = (S.hack.name + '-random-' + seed + dn + '-' + i).toLowerCase().replace(/[^a-z0-9_-]+/g, '-');
  log('drawing random challenge ' + seed + ' (about a minute) ...');
  let res;
  try { res = await J('/api/random-challenge', { seed, name: nm, difficulty: level || 'normal' }); } catch (e) { log(e.message, 'error'); return null; }
  log(res.pitch.replace(/^seed \d+: /, ''), 'ok');
  (res.route || []).forEach((l) => log('  ' + l));
  await addExisting(res.name);
  return res;
}
// today's seed (2026-11-23): the same number for everyone on the same day, a new one each day
const todaySeed = () => (Math.floor(Date.now() / 86400000) % 99999) + 1;
const seedRow = (inp) => h('div', { class: 'row' }, h('label', {}, 'Seed'), inp,
  h('button', { type: 'button', title: 'A new level every day: the same seed for everyone today', onclick: () => { inp.value = String(todaySeed()); } }, "Today's seed"));
// W-R2 a random battle arena (free-rein 2026-11-22): samples/make_random_arena.py, the arena's gameplay objects kept exactly
const ARENAS = [[1, 'Trial Run'], [2, 'Battle in a Box'], [3, 'Dandori Castle'], [4, 'Leafy Showdown'], [5, 'Hot Sandy Duel'], [6, 'Final Battle']];
export async function randomArenaDialog() {
  if (!S.hack) return newHack();
  const have = await fetch('/api/projects').then((r) => r.json()).catch(() => []), names = new Set((Array.isArray(have) ? have : []).map((p) => p.name));
  const sel = h('select', {}, ARENAS.map(([n, t]) => h('option', { value: String(n) }, t)));
  const inp = h('input', { type: 'number', min: '1', max: '99999', value: String(1 + Math.floor(Math.random() * 99999)) });
  const r = await dialog('A random battle arena', h('div', {}, h('div', { class: 'row' }, h('label', {}, 'Replaces'), sel), seedRow(inp),
    h('div', { class: 'hint' }, 'The same arena and seed always draw the same map. Drawing and checking it takes about a minute.')),
  [{ label: 'Cancel', value: null }, { label: 'Draw it', primary: true, onClick: () => sel.value + ':' + inp.value }]);
  if (!r) return null;
  const [slot, seed] = r.split(':').map((v) => parseInt(v, 10));
  if (!slot || !seed) return null;
  let nm = (S.hack.name + '-arena-' + slot + '-' + seed).toLowerCase().replace(/[^a-z0-9_-]+/g, '-');
  for (let i = 2; names.has(nm); i++) nm = (S.hack.name + '-arena-' + slot + '-' + seed + '-' + i).toLowerCase().replace(/[^a-z0-9_-]+/g, '-');
  log('drawing random battle arena ' + seed + ' (about a minute) ...');
  let res;
  try { res = await J('/api/random-arena', { seed, slot, name: nm }); } catch (e) { log(e.message, 'error'); return null; }
  log(res.pitch.replace(/^seed \d+: /, ''), 'ok');
  await addExisting(res.name);
  return res;
}
// S157 a new level of your own from the start / add-a-map screen (before: only from File > New from template, Expert only, outside the hack):
// flat ground of the chosen size that takes the place of the first cave (the one 'Which game map' suggests) unless another map of the hack has it
const FIRST_CAVE = 'Madori/Cave/Cave000/Cave000_F00';
const SIZES = [['small', 'Small (64 m)', 129, 50, 'Like a small cave floor: quick to build and to walk round. A ready landscape fills it.'], ['medium', 'Medium (128 m)', 257, 50, 'Room for a landscape AND a small puzzle (Add a level to play puts a treasure pen too).'], ['big', 'Big (256 m, less detail)', 257, 100, 'Like a big overworld area; the ground has less detail.']];
export async function newLevelDialog(opts = {}) {
  // 2026-11-30 (user: "make a new level and even say that the new level is a duplicate from an old level or just an empty plane"): start from
  // empty ground or a copy of a game cave floor; it gets its own slot (a new cave next to the game's, newcave.py) or takes a game level's place
  if (!S.hack) return newHack();
  const have = await fetch('/api/projects').then((r) => r.json()).catch(() => []), names = new Set((Array.isArray(have) ? have : []).map((p) => p.name));
  let nm = (S.hack.name + '-level').toLowerCase().replace(/[^a-z0-9_-]+/g, '-'); for (let i = 2; names.has(nm); i++) nm = (S.hack.name + '-level-' + i).toLowerCase().replace(/[^a-z0-9_-]+/g, '-');
  const used = new Set(((S.hack.members || []).map((p) => p.slot)).filter(Boolean)), freeSlot = used.has(FIRST_CAVE) ? null : FIRST_CAVE;
  let size = 'medium', start = 'empty', where = 'new', src = null, q = '', ekind = 'cave';      // ekind: empty ground as a cave floor or an overworld area (2026-12-06)
  const inp = h('input', { type: 'text', value: nm });
  const title = h('input', { type: 'text', placeholder: 'shown at the entrance and on the radar map' });
  const chipRow = (list, get, set) => { const row = h('div', { class: 'chips' }); const draw = () => row.replaceChildren(...list.map(([k, l, tip]) => h('span', { class: 'chip' + (k === get() ? ' active' : ''), title: tip || '', onclick: () => { set(k); draw(); redraw(); } }, l))); draw(); return row; };
  const sizeRow = h('div', {}, h('div', { class: 'row' }, h('label', {}, 'Size'), chipRow(SIZES.map(([k, l, , , tip]) => [k, l, tip]), () => size, (v) => { size = v; })),
    h('div', { class: 'row' }, h('label', {}, 'Kind'), chipRow([['cave', 'Cave floor', 'A cave floor (CaveNNN_F00)'], ['area', 'Overworld area', 'An overworld area with day and night (AreaNNN)']], () => ekind, (v) => { ekind = v; redraw(); })));
  // 2026-12-05 (user: "when making a new level have an option to make a copy of an old level to edit"): your own maps first (a copy you change
  // on its own), then every game level - cave floors, the overworld areas, the Dandori Battle arenas
  const KIND = { cave: 'Cave floors and Dandori Challenges', area: 'Overworld areas', ddb: 'Dandori Battle arenas' };
  const games = (S.maps || []).filter((m) => KIND[m.kind]);
  const mine = (have || []).filter((p) => p && p.name && !p.data).sort((a, b) => (b.mtime || 0) - (a.mtime || 0) || a.name.localeCompare(b.name));
  // (2026-12-08: a map of yours is a cave floor / overworld area by its slot; its 'kind' field says edit / own, not this)
  const slotKind = (sl) => (!sl ? 'cave' : sl.includes('Madori/Cave') ? 'cave' : sl.includes('Main/Area/') ? 'area' : 'ddb');      // own ground (no slot) starts as a cave floor
  const kindOf = (id) => id && id.startsWith('own:') ? slotKind(((S.hack.members || []).find((m) => 'own:' + m.name === id) || mine.find((p) => 'own:' + p.name === id) || {}).slot)
    : ((games.find((m) => m.id === id) || {}).kind);
  const list = h('div', { class: 'maplist', style: { maxHeight: '260px' } });
  let autoName = nm;      // the name field follows the picked duplicate ('<map>-copy') until you type your own
  const item = (id, pic, title, sub) => h('div', { class: 'item' + (id === src ? ' sel' : ''), onclick: () => {
    src = id; if (!['cave', 'area'].includes(kindOf(id))) where = 'replace'; else if (start === 'dup') where = 'new';
    if (start === 'dup' && inp.value === autoName) { let n = id.slice(4) + '-copy'; for (let i = 2; names.has(n); i++) n = id.slice(4) + '-copy-' + i; inp.value = autoName = n; }
    drawList(); redraw(); } }, pic, h('b', {}, title), h('span', { class: 'sub' }, sub));
  const hit = (t) => !q || t.toLowerCase().includes(q);
  const drawList = () => {
    const out = [];
    // (user 2026-12-08: "add the option to duplicate a level") 'A duplicate of your level': this mod's maps first, then your other maps;
    // 'A copy of a game level': only the game's levels
    if (start === 'dup') {
      const inMod = new Set((S.hack.members || []).map((m) => m.name));
      const mem = (S.hack.members || []).filter((m) => !m.data && hit(m.name + ' ' + (m.menuName || '') + ' ' + mapTitle(m)));
      if (mem.length) out.push(h('div', { class: 'famhead' }, 'In this mod'), ...mem.map((m) => item('own:' + m.name, thumb(m), mapTitle(m), mapLabel(m))));
      const other = mine.filter((p) => !inMod.has(p.name) && hit(p.name + ' ' + (p.menuName || '')));
      if (other.length) out.push(h('div', { class: 'famhead' }, 'Your other maps'), ...other.map((p) => item('own:' + p.name, thumb(p), mapTitle(p), p.slot ? V1.mapName(p.slot) : 'your own ground')));
      list.replaceChildren(...out); return;
    }
    for (const k of Object.keys(KIND)) {
      const L = games.filter((m) => m.kind === k && hit(V1.mapName(m.id) + ' ' + m.id));
      if (L.length) out.push(h('div', { class: 'famhead' }, KIND[k]), ...L.map((m) => item(m.id, V1.mapThumb(m.id), V1.mapName(m.id), m.id.split('/').pop())));
    }
    list.replaceChildren(...out);
  };
  const copyHint = h('div', { class: 'hint' }, 'You get the level with all its objects to edit; the one you copied stays as it is. A hole to a deeper floor keeps going into the game\'s own cave.');
  const copyBox = h('div', {}, h('input', { type: 'search', placeholder: 'search…', oninput: (e) => { q = e.target.value.toLowerCase(); drawList(); } }), list, copyHint);
  const whereHint = h('p', { class: 'muted' });
  const redraw = () => {
    sizeRow.style.display = start === 'empty' ? '' : 'none';
    copyBox.style.display = start !== 'empty' ? '' : 'none';
    copyHint.style.display = start === 'copy' ? '' : 'none';
    const areaNew = where === 'new' && ((start === 'empty' && ekind === 'area') || (start !== 'empty' && kindOf(src) === 'area'));
    // (2026-12-08 player friendly: one short line each; the details live where you act - Build tab Change…, Where your maps go)
    whereHint.textContent = areaNew ? 'A new overworld area. Every game area stays as it is.'
      : where === 'new' ? 'A new sublevel. Put it in a cave under Where your maps go > Caves.'
      : start !== 'empty' ? (!src ? (start === 'dup' ? 'Pick the level to duplicate.' : 'Pick the level to copy.') : src.startsWith('own:') ? 'It replaces the same game level as the original.' : 'You edit ' + V1.mapName(src) + '.')
        : (freeSlot ? 'It takes the place of ' + V1.mapName(freeSlot) + '.' : 'Pick the game map it replaces later, on the Build tab.');
  };
  drawList();
  const body = h('div', {}, h('div', { class: 'row' }, h('label', {}, 'Name of the level'), inp),
    opts.empty ? null : h('div', { class: 'row' }, h('label', {}, 'Starts as'), chipRow([['empty', 'Empty ground', 'Flat ground you shape yourself'], ['copy', 'A copy of a game level', 'A game level with all its objects'], ['dup', 'A duplicate of your level', 'One of your maps with all your changes; the original stays as it is']], () => start, (v) => { if (v !== start) src = null; start = v; drawList(); })),
    sizeRow, copyBox,
    h('div', { class: 'row' }, h('label', {}, 'In the game'), chipRow([['new', 'A new level of its own', 'Its own slot: the game keeps all its levels (caves)'], ['replace', 'Instead of a game level', 'It takes a game level\'s place']], () => where, (v) => { if (v === 'new' && start !== 'empty' && src && !['cave', 'area'].includes(kindOf(src))) { log('a Dandori Battle arena cannot be a new level of its own: it takes an arena\'s place', 'warn'); return; } where = v; })),
    h('div', { class: 'row' }, h('label', {}, 'Name in the game'), title),
    whereHint,
    null);      // (2026-12-08: no 'Next: ...' line - the Check tab shows what is still missing)
  redraw();
  if ((await dialog('A new level', body, [{ label: 'Cancel', value: null }, { label: 'Make it', primary: true, value: 'ok' }])) !== 'ok') return;
  const name = (inp.value || nm).trim().replace(/[^A-Za-z0-9_-]+/g, '-');
  if (names.has(name)) { await dialog('"' + name + '" already exists', h('div', {}, 'There is already a map called "' + name + '". Two maps with the same name overwrite each other: pick another name.'), [{ label: 'OK', primary: true }]); return newLevelDialog(opts); }
  if (start !== 'empty' && !src) { log(start === 'dup' ? 'pick the level to duplicate' : 'pick the game level to copy', 'warn'); return newLevelDialog(opts); }
  if (start === 'empty') {
    const [, , n, cell] = SIZES.find((x) => x[0] === size);
    const r = await J('/api/project/new', { name, n, cell, slot: ekind === 'area' ? { kind: 'area', map: 'Main/Area/Area001' } : { kind: 'cave', map: where === 'new' ? FIRST_CAVE : freeSlot } }).catch((e) => ({ error: e.message }));
    if (!r || r.error) { log('could not make the level: ' + ((r && r.error) || '?'), 'error'); return; }
  } else if (src.startsWith('own:')) {
    const from = src.slice(4);
    log('copying your map ' + from + ' …');
    const r = await J('/api/map-copy', { from, to: name, newLevel: where === 'new' }).catch((e) => ({ error: e.message }));
    if (!r || r.error) { log('could not copy the map: ' + ((r && r.error) || '?'), 'error'); return; }
  } else {
    log('copying ' + V1.mapName(src) + ' …');
    const r = await fetch('/api/open-game-map', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name, map: src, mode: null }) }).then((x) => x.json()).catch((e) => ({ error: e.message }));
    if (!r || r.error) { log('could not copy the level: ' + ((r && r.error) || '?'), 'error'); return; }
  }
  let lvl = null;
  if (where === 'new') {
    const r = await J('/api/project/' + encodeURIComponent(name) + '/new-level', { on: true }).catch((e) => ({ error: e.message }));
    if (!r || r.error) log('could not give it its own slot: ' + ((r && r.error) || '?'), 'error');
    else lvl = r.level;
  }
  if (title.value.trim()) {
    const pj = await J('/api/project/' + encodeURIComponent(name)).catch(() => null);
    if (pj) { pj.menuName = title.value.trim(); await fetch('/api/project/' + encodeURIComponent(name), { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify(pj) }); }
  }
  await addExisting(name);
  if (start === 'empty') V1.openQuickShapes();      // the step-by-step guide is in Help (2026-11-30: nothing pops up by itself)
  log('your new level "' + name + '" is ready' + (lvl ? ' as a new level: connect a cave entrance to it in an overworld area of this mod' : '') + (start === 'empty' ? ': pick a landscape on the right, or shape the ground yourself' : ''), 'ok');
  return name;
}
// Cave builder (user 2026-11-17: "Make a map called cave builder to easy build caves. Make its plane technically infinite"): a tiles-only cave
// (backend project.create base 'cavebuilder'), opened with the Cave tiles tab, a first room and the base already in it (cavetiles.starterCave)
export async function newCaveBuilder() {
  if (!S.hack) return newHack();
  const have = await fetch('/api/projects').then((r) => r.json()).catch(() => []), names = new Set((Array.isArray(have) ? have : []).map((p) => p.name));
  let nm = 'cave-builder'; for (let i = 2; names.has(nm); i++) nm = 'cave-builder-' + i;
  const used = new Set(((S.hack.members || []).map((p) => p.slot)).filter(Boolean)), slot = used.has(FIRST_CAVE) ? null : FIRST_CAVE;
  const inp = h('input', { type: 'text', value: nm });
  const body = h('div', {}, h('div', { class: 'row' }, h('label', {}, 'Name of the cave'), inp),
    h('p', { class: 'muted' }, slot ? 'It takes the place of ' + V1.mapName(slot) + ' (Build tab > Change…).' : 'Pick the cave floor it replaces on the Build tab.'));
  if ((await dialog('Cave builder', body, [{ label: 'Cancel', value: null }, { label: 'Make it', primary: true, value: 'ok' }])) !== 'ok') return;
  const name = (inp.value || nm).trim().replace(/[^A-Za-z0-9_-]+/g, '-');
  if (names.has(name)) { log('a map called "' + name + '" already exists - pick another name', 'warn'); return newCaveBuilder(); }
  const r = await J('/api/project/new', { name, n: 33, cell: 100, slot: { kind: 'cave', map: slot }, base: 'cavebuilder' }).catch((e) => ({ error: e.message }));
  if (!r || r.error) { log('could not make the cave: ' + ((r && r.error) || '?'), 'error'); return; }
  await addExisting(name);
  log('Cave builder "' + name + '" is ready', 'ok');
  return name;
}
async function addExisting(name) {
  await J('/api/hack/' + encodeURIComponent(S.hack.name) + '/add', { project: name });
  await saveFirst();
  await C.openProject(name);
}

// ---------------------------------------------------------------- one build for the whole hack
export async function buildHack(options, title) {
  const JV = jobView(title, 'Building ' + S.hack.name + '…'), out = JV.out, status = JV.status, dlgP = JV.dlg;      // the big build screen (2026-12-06)
  await C.saveProject({ snapshot: true });
  try {
    const { job } = await J('/api/hack/' + encodeURIComponent(S.hack.name) + '/build', { options });
    let since = 0;
    for (;;) {
      const j = await fetch('/api/job/' + job + '?since=' + since).then((r) => r.json()); since = j.next;
      if (j.log.length) { JV.addLog(j.log); UEG.watchUE(j.log); }
      JV.progress(j.progress);
      if (j.done) {
        const R = j.result || {};
        JV.finish(j.ok); status.className = 'jobstatus bj-status ' + (j.ok ? 'ok' : 'err');
        status.textContent = j.ok ? (R.installed ? (isRyujinx() ? '✓ Installed into the emulator as "' + R.mod + '" (' + Object.keys(R.maps || {}).length + ' maps in one mod). Enable it in the emulator (Manage mods) and start the game. If the game is open, restart it.' : installedText(R.mod, R.installed))
          : R.release ? '✓ Release zip: ' + R.release : '✓ Done') + ((R.overlaps || []).length ? '  ' + R.overlaps.length + ' file(s) are changed by two maps: see NOTE lines in the log.' : '') : '✕ Build failed: see the log below.';
        const warns = out.textContent.split('\n').filter((l) => /WARNING/.test(l));       // something you set was not built: say so, not only in the log
        if (warns.length) status.append(h('div', { class: 'lvl-warn' }, '! ' + warns.length + ' thing' + (warns.length > 1 ? 's' : '') + ' you set did not make it into the mod:'), ...warns.slice(0, 6).map((l) => h('div', { class: 'lvl-warn small' }, l.replace(/^.*WARNING:\s*/, ''))));
        log(j.ok ? 'mod built' + (warns.length ? ' (' + warns.length + ' warnings)' : '') : 'mod build FAILED', j.ok ? (warns.length ? 'warn' : 'info') : 'error');
        return { ok: j.ok, result: R, dlg: dlgP };
      }
      await new Promise((r) => setTimeout(r, 400));
    }
  } catch (e) { JV.finish(false); status.className = 'jobstatus bj-status err'; status.textContent = '✕ ' + e.message; return { ok: false }; }
}
export async function hackSettings(patch) {
  if (!S.hack) return;
  S.hack = Object.assign(S.hack, await J('/api/hack/' + encodeURIComponent(S.hack.name) + '/settings', patch));
}

// Hack extras (user 2026-10-27: "a menu that just bakes the extra code mods into one file and releases it in the same hack"): tick code / data mods;
// shown in the Build tab and in the hack's Test in Ryujinx / Export mod dialogs (user 2026-10-28: "I dont see where i could edit which extra mods got build in"). Test in Ryujinx and Export mod of the hack bake every ticked code mod into ONE exefs/subsdkN (+ main.npdm) and the data ones into the map's pak
export function extrasBlock() {
  const box = h('div', { class: 'extras' }, section('Extras'), h('div', { class: 'muted small' }, 'loading the list...'));
  const hk = S.hack, name = hk.name, enc = encodeURIComponent(name);
  // every change is made on the hack's list as it is NOW (a quick second tick must not undo the first one)
  const change = (id, fn) => { const ex = Object.assign({}, S.hack.extras || {}); const cur = typeof ex[id] === 'object' ? Object.assign({}, ex[id]) : { on: ex[id] === true }; ex[id] = fn(cur); S.hack.extras = ex; return save({ extras: ex }); };
  const save = async (patch) => { const r = await fetch('/api/hack/' + enc + '/settings', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(patch) }).then((x) => x.json()); Object.assign(S.hack, r); fill(); };
  const fill = async () => {
    const [cat, chk] = await Promise.all([fetch('/api/hack-extras').then((x) => x.json()), fetch('/api/hack/' + enc + '/extras-check').then((x) => x.json())]);
    const ex = S.hack.extras || {}, dflt = new Set(cat.filter((e) => e.default).map((e) => e.id)),
      on = (id) => (ex[id] === undefined && dflt.has(id)) || !!(ex[id] && (ex[id] === true || ex[id].on));      // build-lock-off: on unless unticked (2026-12-06)
    const rows = cat.filter((e) => e.available && !e.hidden).map((e) => {      // hidden (2026-12-07): Bigger Oatchi, Test this level, New levels
      const cur = typeof ex[e.id] === 'object' ? ex[e.id] : {};
      const opts = Object.entries(e.options || {}).map(([k, o]) => select(o.label, o.values.map(([v, l]) => ({ value: v, label: l })), cur[k] || o.default,
        (v) => change(e.id, (c) => Object.assign(c, { [k]: v }))));
      // 'New levels' is always on in a mod with a new level (user 2026-12-05): ticked and locked
      if (e.id === 'new-levels' && (S.hack.members || []).some((p) => p.newLevel)) {
        const cb = checkbox(e.name, true, () => {}); cb.querySelectorAll('input').forEach((i) => { i.checked = true; i.disabled = true; });
        return h('div', { class: 'extra-row' }, cb, h('div', { class: 'hint keep' }, 'Always on: this mod has a new level, and the game finds new levels only with it.'));
      }
      // (2026-12-08 "don't put text everywhere": what an extra does shows on hover, not as a line under every box)
      const cb = checkbox(e.name, on(e.id), (v) => change(e.id, (c) => Object.assign(c, { on: v }))); cb.title = e.about || '';
      return h('div', { class: 'extra-row' }, cb, ...(on(e.id) ? opts : []));
    });
    const anyCode = cat.some((e) => e.kind === 'code' && on(e.id));
    const notes = [];
    if (anyCode) box.title = ('The ticked code mods go into ONE file, exefs/subsdk' + (chk.slot ?? '?') + (chk.npdm && chk.npdm.ok ? ' (with main.npdm)' : '') + ', in this mod - by Test this level and Export mod. ' +
      'Other code mods enabled in ' + (isRyujinx() ? 'the emulator' : ((S.info && S.info.install && S.info.install.name) || 'your emulator')) + ' use: ' + (Object.entries(chk.used || {}).map(([k, v]) => 'subsdk' + k + ' (' + v.join(', ') + ')').join(', ') || 'nothing') + '.');
    if (anyCode && chk.npdm && !chk.npdm.ok) notes.push(h('div', { class: 'hint keep' }, chk.npdm.text + '.'));
    for (const [nm, twin] of chk.twins || []) notes.push(h('div', { class: 'lvl-warn' }, '! ' + nm + ' is also enabled on its own in the emulator (' + twin + '): turn that one off there, or it runs twice.'));
    box.replaceChildren(section('Extras'), h('div', { class: 'extras-grid' }, ...rows), ...notes);
  };
  fill().catch((e) => box.append(h('div', { class: 'lvl-warn' }, 'extras: ' + e.message)));
  return box;
}

// 2026-11-16 (user: "the replace function doesnt work since it says it clashes with a map that is already called that"): two maps of one hack in the
// same game map write the same game files. Picking a game map another map of the hack already takes asks first: take its place (the other map
// leaves this hack - it is kept as a loose map, nothing deleted) or keep the old choice. true = go ahead.
export async function slotFree(slot) {
  if (!slot || !S.hack) return true;
  const other = (S.hack.members || []).find((m) => m.name !== S.name && m.slot === slot);
  if (!other) return true;
  const r = await dialog(V1.mapName(slot) + ' is already used in this mod', h('div', {},
    h('p', {}, '"' + (other.menuName || other.name) + '" already takes the place of ' + V1.mapName(slot) + ' in "' + S.hack.name + '". Two maps in the same game map write the same game files and clash.'),
    h('p', { class: 'muted' }, 'Take its place: "' + other.name + '" leaves this mod (it stays in your maps, nothing is deleted; add it back with Add a map). Or pick another game map.')),
    [{ label: 'Pick another map', value: null }, { label: 'Take its place', primary: true, value: 'take' }]);
  if (r !== 'take') return false;
  await J('/api/hack/' + encodeURIComponent(S.hack.name) + '/remove', { project: other.name });
  await refreshHack(S.hack.name);
  log('"' + other.name + '" left the mod: ' + V1.mapName(slot) + ' is now yours', 'ok');
  return true;
}


// ---------------------------------------------------------------- Where your maps go (user 2026-12-08: "make a big overview of what mod get
// replaced with what. Also maybe put the build menu when you click on export mod ... it is confusing now"). One list of every map of the mod:
// what it is, which game map it replaces (or which new level it becomes), problems in red with their fix. The same list sits in Export mod
// (Make zip waits until nothing stops the build) and in the Build tab (one line + Change). Every change is saved right away (backend
// hacks.where / set_target).
const KIND = { edit: 'edit of a game map', own: 'your own map', append: 'adds objects to a game map', data: 'game changes (no map)', '?': 'cannot be read' };
export async function whereData() { return S.hack ? J('/api/hack/' + encodeURIComponent(S.hack.name) + '/where') : null; }
// (2026-12-08 user: "make it intuitive, don't put text everywhere": plain names, no level numbers)
export function goesInto(r) {
  if (r.kind === 'data') return 'Game changes';
  if (r.into) return V1.mapName(r.into) + ' (copy of ' + V1.mapName(r.base) + ')';
  if (r.newLevel && r.newLevel.kind === 'area') {
    const via = Object.entries((S.hack && S.hack.travel) || {}).filter(([, v]) => v === r.newLevel.id).map(([k]) => V1.mapName('Main/Area/' + k));
    return 'New area' + (via.length ? ' · travel map: ' + via.join(', ') : '');
  }
  if (r.newLevel && r.newLevel.loose) return 'Sublevel';
  if (r.newLevel) return r.newLevel.kind === 'area' ? 'New area' : 'New cave "' + r.newLevel.cave + '"' + (r.newLevel.floors > 1 ? ', sublevel ' + (r.newLevel.floor + 1) : '');
  return r.target ? V1.mapName(r.target) + (MODE[r.mode] && r.mode !== 'main' ? ' · ' + MODE[r.mode] : '') : 'Not chosen yet';
}
// a map's name as a player reads it: its name in the game, else the project name without the mod's name and dashes
export function niceTitle(r, hackName = S.hack && S.hack.name) {
  const t = r.menuName || r.title || r.project || '';
  if (t !== r.project) return t;
  const s = hackName && t.startsWith(hackName + '-') ? t.slice(hackName.length + 1) : t;
  const m = s.match(/^(.*)-(day|night)$/), base = (m ? m[1] : s).replace(/-s-/g, "'s ").replace(/-/g, ' ');
  return base.charAt(0).toUpperCase() + base.slice(1) + (m ? ' (' + m[2] + ')' : '');
}
const memberOf = (r) => (S.hack.members || []).find((p) => p.name === r.project) || { name: r.project };
async function setTarget(r, to, map) {
  await saveFirst();
  await J('/api/hack/' + encodeURIComponent(S.hack.name) + '/target', { project: r.project, to, map });
  await refreshHack(S.hack.name); await syncOpenFromDisk();
  log('"' + r.title + '" now goes into ' + goesInto((await whereData()).maps.find((x) => x.project === r.project) || r), 'ok');
}
// a list of the game's maps to pick one from (own maps: which game map it replaces)
async function pickGameMap(r, swap) {
  const kinds = r.slotKind === 'area' ? ['area'] : r.slotKind === 'cave' ? ['cave'] : ['area', 'cave'];
  // swap (an edit in another game map's place, 2026-12-08): areas for an area, cave floors for a cave floor, never its own map
  const same = swap ? (/^Main\/Area\/Area\d{3}$/.test(r.base) ? /^Main\/Area\/Area(?!500)\d{3}$/ : /^Madori\/Cave\/Cave\d{3}\/Cave\d{3}_F\d{2}$/) : null;
  const maps = S.maps.filter((m) => (swap ? same.test(m.id) && m.id !== r.base : kinds.includes(m.kind)));
  let q = '', chosen = swap ? (r.into || null) : (r.target || null);
  const list = h('div', { class: 'maplist' }), story = h('div', { class: 'hint keep' });
  const draw = () => list.replaceChildren(...maps.filter((m) => !q || (V1.mapName(m.id) + m.id).toLowerCase().includes(q)).map((m) => h('div', { class: 'item' + (m.id === chosen ? ' sel' : ''), onclick: () => { chosen = m.id; draw();
    // the one note that matters (2026-12-08): the story starts in Sun-Speckled Terrace
    if (swap) story.textContent = chosen === 'Main/Area/Area001' ? 'Note: a new game starts its story here, so a new game may not start right. Your saves and Test this level work.' : ''; } },
    V1.mapThumb(m.id), h('b', {}, V1.mapName(m.id)), h('span', { class: 'muted small' }, ' ' + m.id.split('/').pop()))));
  draw();
  const ok = await dialog(swap ? 'In the place of which game map?' : 'Which game map does "' + niceTitle(r) + '" replace?', h('div', {}, h('input', { type: 'search', placeholder: 'search maps…', oninput: (e) => { q = e.target.value.toLowerCase(); draw(); } }), list,
    h('div', { class: 'hint' }, swap ? 'A copy of ' + V1.mapName(r.base) + ' with your changes takes the place of this game map. ' + V1.mapName(r.base) + ' itself stays as the game has it.'
      : 'Your map takes the place of this game map while the mod is on. Turn the mod off and the game has its own map back.'), story),
  [{ label: 'Cancel', value: null }, { label: 'Use this map', primary: true, value: 'ok' }]);
  return ok === 'ok' ? chosen : null;
}
// the only choices that work for this map (an edit: its own game map or a copy as a new level; an own map: any game map or a new level)
export async function changeTarget(r) {
  if (!S.hack || r.kind === 'data') return false;
  const edit = r.kind === 'edit' || r.kind === 'append', ddb = /\/Ddb\//.test(r.base || r.target || '');
  const own = edit ? (r.base || r.target) : null;
  const opts = edit ? [
    { to: 'own', label: 'Replace its own game map: ' + V1.mapName(own), sub: 'The usual choice. Your changes go into ' + V1.mapName(own) + ' (' + String(own).split('/').pop() + '): its walls and ground are that map\'s own game files.' },
    ddb ? null : { to: 'new', label: 'A new level of its own', sub: 'A copy of ' + V1.mapName(own) + ' with your changes, in a new slot. ' + V1.mapName(own) + ' itself stays as the game has it. Reach it with a warp (Connections > Leads to) or, for caves, as a sublevel in Caves and sublevels.' },
    // user 2026-12-08 ("how can I change that serene-shores-day goes over sun-speckled terrace?"): mapswap.py
    ddb || !/^(Main\/Area\/Area(?!500)\d{3}|Madori\/Cave\/Cave\d{3}\/Cave\d{3}_F\d{2})$/.test(own || '') ? null
      : { to: 'into', label: 'Another game map\'s place…', sub: 'A copy of ' + V1.mapName(own) + ' with your changes takes the place of another ' + (/Main\/Area/.test(own) ? 'overworld area' : 'cave floor') + ' (you pick it next). ' + V1.mapName(own) + ' itself stays as the game has it. Not tested in the game yet.' },
  ] : [
    { to: 'map', label: 'Replace a game map…', sub: 'Pick the game map your map takes the place of.' },
    ddb ? null : { to: 'new', label: 'A new level of its own', sub: 'Your map gets a new slot: every game map stays as it is.' },
  ];
  let pick = null;
  const cur = r.newLevel ? 'new' : r.into ? 'into' : edit ? (r.target === own ? 'own' : null) : (r.target ? 'map' : null);
  const box = h('div', {}, h('p', {}, h('b', {}, r.title), h('span', { class: 'muted' }, ' - ' + KIND[r.kind] + '. Now: ' + goesInto(r))),
    ...opts.filter(Boolean).map((o) => h('label', { class: 'card where-choice' }, h('input', { type: 'radio', name: 'where-to', checked: o.to === cur, onchange: () => { pick = o.to; } }),
      h('div', {}, h('b', {}, o.label), h('div', { class: 'muted small' }, o.sub)))),
    null);
  pick = cur;
  if ((await dialog('Where does this map go?', box, [{ label: 'Cancel', value: null }, { label: 'OK', primary: true, value: 'ok' }])) !== 'ok' || !pick) return false;
  if (pick === cur && pick !== 'map' && pick !== 'into') return false;
  try {
    if (pick === 'map') { const m = await pickGameMap(r); if (!m) return false; await setTarget(r, 'map', m); }
    else if (pick === 'into') { const m = await pickGameMap(r, true); if (!m) return false; await setTarget(r, 'into', m); }
    else await setTarget(r, pick);
    return true;
  } catch (e) { log(e.message, 'error'); return false; }
}
// the table (window + Export mod): onChange redraws whoever shows it
export function whereTable(data, onChange, opts = {}) {
  const fixes = (r, p) => {
    const b = (label, fn) => h('button', { onclick: async () => { try { await fn(); } catch (e) { log(e.message, 'error'); } if (onChange) onChange(); } }, label);
    if (p.code === 'wrong') return [b('Put it back', () => setTarget(r, 'own'))];
    if (p.code === 'none' || p.code === 'clash' || p.code === 'swap') return [b('Change…', () => changeTarget(r))];
    if (p.code === 'samename') return [b('Rename this map…', () => renameMap(memberOf(r)))];
    if (p.code === 'name') return [b('Rename…', () => renameMap(memberOf(r))), b('Take it out of the mod…', () => removeMap(memberOf(r)))];
    return [];
  };
  const rows = (data.maps || []).filter((r) => !opts.only || r.project === opts.only).map((r) => {
    const stop = r.problems.some((p) => p.level === 'stop'), warn = r.problems.length > 0;
    return h('div', { class: 'where-row' + (stop ? ' stop' : warn ? ' warn' : '') },
      h('div', { class: 'where-main' },
        // (no map pictures, no 'OK' / kind lines: user 2026-12-08 "without all the pictures", "I shouldnt get all these errors")
        h('div', { class: 'where-name' }, h('b', { title: r.project }, niceTitle(r))),
        h('div', { class: 'where-arrow' }, '→'),
        h('div', { class: 'where-into' }, goesInto(r)),
        h('span', { class: 'where-badge' + (stop || warn ? '' : ' none') }, stop ? 'FIX' : warn ? 'CHECK' : ''),
        h('div', { class: 'where-btns' },          // (fixed width: the open map's row has no Open button and must line up with the others)
          opts.compact || r.kind === 'data' ? null : h('button', { onclick: async () => { if (await changeTarget(r) && onChange) onChange(); } }, 'Change…'),
          opts.compact || r.project === S.name ? null : h('button', { title: 'Open this map', onclick: async () => { closeTop(); await saveFirst(); await C.openProject(r.project); } }, 'Open'))),
      ...r.problems.map((p) => h('div', { class: 'where-problem ' + p.level }, h('span', {}, p.text), ...fixes(r, p))));
  });
  return h('div', { class: 'where-table' }, ...rows);
}
// Travel map redirects (user 2026-12-08: "say this level spawns you to this map" instead of replacing a map; backend travel.py): every area of
// the game's travel map with where choosing it sends you - the game's own area, another game area or a new area of this mod
const TRAVEL_AREAS = ['Area001', 'Area002', 'Area003', 'Area004', 'Area006', 'Area010'];      // (Area011 has no travel map card in DT_UIMoveArea)
export function travelPanel(d, onChange) {
  const tr = Object.assign({}, S.hack.travel || {});
  // user 2026-12-08 "In the travel map I should also be able to pick other overworld maps": every overworld map of the mod (new areas, swaps,
  // edits - by the level they become) and every overworld map of the game (also Area011 and the Rescue Command Post, which have no travel card)
  const lvl = (r) => (r.newLevel && r.newLevel.kind === 'area' ? r.newLevel.id : String(r.into || r.target || '').match(/^Main\/Area\/(Area\d{3})$/)?.[1]);
  const news = (d.maps || []).filter((r) => lvl(r) && (r.slotKind === 'area' || (r.newLevel && r.newLevel.kind === 'area'))).map((r) => ({ id: lvl(r), name: niceTitle(r) }));
  const gameAll = (S.maps || []).map((m) => (m.id.match(/^Main\/Area\/(Area\d{3})$/) || [])[1]).filter(Boolean);
  const gname = (a) => { const n = V1.mapName('Main/Area/' + a); return n === a ? a + (a === 'Area500' ? ' (Rescue Command Post)' : '') : n; };
  const row = (a) => {
    const cur = tr[a] || a;
    const sel = h('select', { onchange: async (e) => {
      const v = e.target.value; if (v === a) delete tr[a]; else tr[a] = v;
      try { await hackSettings({ travel: tr }); log('travel map: ' + gname(a) + ' now leads to ' + (v === a ? 'itself' : (news.find((n) => n.id === v) || {}).name || gname(v)), 'ok'); } catch (x) { log(x.message, 'error'); }
      onChange && onChange();
    } },
      h('option', { value: a, selected: cur === a }, gname(a)),
      news.length ? h('optgroup', { label: 'Your overworld maps' }, ...news.map((n) => h('option', { value: n.id, selected: cur === n.id && !gameAll.includes(cur) }, n.name + (gameAll.includes(n.id) ? ' (' + gname(n.id) + ')' : '')))) : null,
      h('optgroup', { label: 'Game overworld maps' }, ...gameAll.filter((x) => x !== a).map((x) => h('option', { value: x, selected: cur === x }, gname(x)))));
    return h('div', { class: 'travel-row' + (cur !== a ? ' changed' : '') }, h('span', {}, gname(a)), h('span', { class: 'where-arrow' }, '→'), sel);
  };
  return h('div', { class: 'travel-grid', title: 'Choosing an area on the travel map takes you to the level picked here. The game\'s own area is not changed.' }, ...TRAVEL_AREAS.map(row));
}
// Dandori Challenge + arena redirects (user 2026-12-08 "Also make the same thing for the dandori levels and challenges" / "and battle arenas";
// backend redirects.py): every challenge / arena of the game with the level it opens - its own, another game one, or one of this mod's
let _scenes = null;
export async function redirectPanel(d, kind, onChange) {
  _scenes ||= await J('/api/redirect-scenes').catch(() => ({ challenges: {}, arenas: {} }));
  const red = Object.assign({}, S.hack.redirects || {});
  const ch = kind === 'challenge';
  const keys = ch ? Object.keys(_scenes.challenges).sort() : Object.keys(_scenes.arenas).sort();
  const levelOf = (k) => (ch ? _scenes.challenges[k] : k);                               // the level the game opens
  const mapId = (lv) => (ch ? 'Madori/Cave/' + lv + '/' + lv + '_F00' : 'Madori/Ddb/' + lv);
  const gname = (lv) => { const n = V1.mapName(mapId(lv)); return n && n !== lv ? n.replace(/ - floor \d+$/, '') : lv; };
  const games = keys.map(levelOf);
  const mine = (d.maps || []).flatMap((r) => {
    const t = String(r.target || ''), m = ch ? t.match(/^Madori\/Cave\/(Cave\d{3})\/Cave\d{3}_F00$/) : t.match(/^Madori\/Ddb\/(DDB_AI\d{3})$/);
    if (ch && r.newLevel && r.newLevel.kind === 'cave' && !r.newLevel.floor && r.rule === 'challenge') return [{ id: r.newLevel.id, name: r.newLevel.loose ? niceTitle(r) : r.newLevel.cave }];
    if (m && !r.newLevel && games.includes(m[1])) return [{ id: m[1], name: niceTitle(r) + ' (in place of ' + gname(m[1]) + ')', edit: true }];
    return [];
  });
  const row = (k) => {
    const own = levelOf(k), cur = red[k] || own;
    const sel = h('select', { onchange: async (e) => {
      const v = e.target.value; if (v === own) delete red[k]; else red[k] = v;
      try { await hackSettings({ redirects: red }); log(gname(own) + ' now opens ' + ((mine.find((x) => x.id === v && !x.edit) || {}).name || gname(v)), 'ok'); } catch (x) { log(x.message, 'error'); }
      onChange && onChange();
    } },
      h('option', { value: own, selected: cur === own }, gname(own)),
      mine.length ? h('optgroup', { label: ch ? 'Your challenges' : 'Your arenas' }, ...mine.filter((x) => !x.edit || x.id !== own).map((x) => h('option', { value: x.id, selected: cur === x.id && !x.edit }, x.name))) : null,
      h('optgroup', { label: ch ? 'Game Dandori Challenges' : 'Game arenas' }, ...games.filter((x) => x !== own).map((x) => h('option', { value: x, selected: cur === x }, gname(x)))));
    return h('div', { class: 'travel-row' + (cur !== own ? ' changed' : '') }, h('span', {}, gname(own)), h('span', { class: 'where-arrow' }, '→'), sel);
  };
  return h('div', { class: 'travel-grid', title: ch ? 'Entering a Dandori Challenge plays the level picked here; it keeps the challenge\'s name and medals. Pick a level with challenge rules.' : 'Picking an arena in Dandori Battle plays the level picked here.' }, ...keys.map(row));
}
export async function whereWindow() {
  if (!S.hack) return;
  await saveFirst();
  const tbl = h('div', {}), head = h('p', { class: 'muted' });
  const caves = cavesPanel(() => redraw(false));
  const redraw = async (withCaves = true) => {
    let d;
    try { d = await whereData(); } catch (e) { log(e.message, 'error'); return; }
    head.replaceChildren(d.stops ? h('b', { class: 'where-stoptext' }, 'Fix the red ' + (d.stops === 1 ? 'row' : 'rows') + ' to build the mod.') : '');
    // user 2026-12-08 ("The upper part of where your maps go shouldnt be needed anymore"): the window lists only the maps that need a fix;
    // where one map goes is changed on its Build tab, and Export mod still lists every map before the zip is made
    const bad = (d.maps || []).filter((r) => (r.problems || []).length);
    tbl.replaceChildren(bad.length ? whereTable(Object.assign({}, d, { maps: bad }), () => redraw()) : '');
    travelBox.replaceChildren(travelPanel(d, () => redraw(false)));
    challBox.replaceChildren(await redirectPanel(d, 'challenge', () => redraw(false)));
    arenaBox.replaceChildren(await redirectPanel(d, 'arena', () => redraw(false)));
    if (withCaves) caves.load().catch((e) => log(e.message, 'error'));
  };
  const travelBox = h('div', {}), challBox = h('div', {}), arenaBox = h('div', {});
  await redraw();
  await dialog('Where your maps go', h('div', { class: 'where-win' }, head, tbl,
    section('Caves'), caves.box,
    section('Travel map'), travelBox,
    section('Dandori Challenges'), challBox,
    section('Dandori Battle arenas'), arenaBox,
    h('div', { class: 'row' }, button('Add a map to this mod…', async () => { closeTop(); await addMapDialog(); }))), [{ label: 'Close' }], { cls: 'wide' });
}
