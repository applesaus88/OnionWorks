// Favourites (user 2026-12-05: "Make a favorite button. Like a little star on the icon and in the inspector ... favorite enemies, treasures, hazards,
// decorations list. So 4 lists ... when I have the decoration button and select something and favorite I can thus place that object easily in another level").
// One set of ids on this computer, shared by every map (and with the asset browser, same key as before): an object's class path, or a decoration's model
// package. Which list an id is in follows from what it is: creatures -> Enemies, treasures -> Treasures, the Hazards group -> Hazards, models -> Decorations.
import { emit } from './state.js';

// kept in the editor's own folder (favourites.json via /api/favourites; user 2026-12-05 "The stars are global and are part of the editor ... the same no
// matter what hack you have opened") - not in the window's storage, which belongs to one address / port. Stars from that old storage are merged in once.
const KEY = 'p4.assetFavs', NAMES = 'p4.favNames';
let favs = new Set(), names = {}, loaded = false;
export const ready = (async () => {
  try {
    const d = await fetch('/api/favourites').then((r) => r.json());
    favs = new Set(d.ids || []); names = d.names || {};
    let old = []; try { old = JSON.parse(localStorage.getItem(KEY) || '[]'); } catch (e) { old = []; }
    if (old.length) {                                // the window storage of before: into the file, then cleared
      let on = {}; try { on = JSON.parse(localStorage.getItem(NAMES) || '{}') || {}; } catch (e) { on = {}; }
      for (const id of old) { favs.add(id); if (on[id] && !names[id]) names[id] = on[id]; }
      await save(); try { localStorage.removeItem(KEY); localStorage.removeItem(NAMES); } catch (e) { /* none */ }
    }
  } catch (e) { /* no backend answer: empty until the next start */ }
  loaded = true; emit('favs-changed', null);
})();
function load() { /* the file is read once at start (ready) */ }
function save() { return fetch('/api/favourites', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ ids: [...favs], names }) }).catch(() => {}); }
export const allIds = () => new Set(favs);

export const LISTS = [['enemies', 'Favourite enemies'], ['treasures', 'Favourite treasures'], ['hazards', 'Favourite hazards'], ['decorations', 'Favourite decorations']];
// the list a library item belongs in (null: none of the four)
export function listOfItem(it) {
  if (!it) return null;
  if (it.category === 'Enemy' || it.group === 'Enemies') return 'enemies';
  if (it.category === 'Treasure' || it.group === 'Treasures') return 'treasures';
  if (it.group === 'Hazards') return 'hazards';
  return null;
}
export function isFav(id) { load(); return !!id && favs.has(id); }
export function setFav(id, on, name) {
  load(); if (!id) return false;
  if (on) { favs.add(id); if (name) names[id] = name; } else { favs.delete(id); delete names[id]; }
  save(); emit('favs-changed', id); return on;
}
export function toggleFav(id, name) { return setFav(id, !isFav(id), name); }
export const favName = (id) => { load(); return names[id] || String(id).split('/').pop().replace(/^SM_|^MDL_stg_/, '').replace(/_/g, ' '); };
// the four lists: library items for objects ({it}), model packages for decorations ({pkg, name}); stars on other objects (from the asset browser) under 'other'
export function favLists(libItems) {
  load();
  const out = { enemies: [], treasures: [], hazards: [], decorations: [], other: [] };
  const byCls = new Map(libItems.map((i) => [i.cls, i]));
  for (const id of favs) {
    const it = byCls.get(id);
    if (it) { (out[listOfItem(it) || 'other']).push({ it }); continue; }
    if (/\.\w+_C$/.test(id) || id.startsWith('tile:')) continue;       // an object class no longer in the library; cave tiles (their own list in Cave tiles)
    out.decorations.push({ pkg: id, name: favName(id) });
  }
  return out;
}
// a small star button: ★ in the list, ☆ not
export function starButton(h, id, name, opts = {}) {
  const b = h('button', { class: 'favstar' + (isFav(id) ? ' on' : '') + (opts.small ? ' small' : ''), title: isFav(id) ? 'In your favourites (click: take it out)' : 'Add to your favourites',
    onclick: (ev) => { ev.stopPropagation(); ev.preventDefault(); const on = toggleFav(id, name); b.classList.toggle('on', on); b.textContent = on ? '★' : '☆'; b.title = on ? 'In your favourites (click: take it out)' : 'Add to your favourites'; if (opts.after) opts.after(on); } },
  isFav(id) ? '★' : '☆');
  return b;
}
