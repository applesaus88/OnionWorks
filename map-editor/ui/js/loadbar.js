// Loading bar, bottom right of the 3D view (user 2026-12-03: "when you load a map a little load bar appear in the bottom right. So players
// can see that it is slowly rendering stuff"). Opening a map starts a load window (beginLoad()).
// What it counts (user 2026-12-03: "the loading normal and max goes up simultaneously so it is not really a loading bar"): only work whose size
// is known up front - the map's objects (each object with a model: finished or not, entities.js userData.modelLoad) and the game map's own
// pieces (the list comes in one answer, panels_left.loadGeometry) - so the total stays put and the bar really fills. Textures and other
// requests are not shown as a number; they only keep the window open until the editor has been quiet for a moment.
import * as THREE from 'three';

let el = null, fill = null, txt = null;
let active = false, inflight = 0, shownDone = 0;
const hiddenParts = new Set(['map textures']);
let idleTimer = null, showTimer = null, hideTimer = null, tickTimer = null, capTimer = null;
const IDLE_MS = 1200, SHOW_AFTER_MS = 350;
const SKIP = /^\/api\/(job\/|build|setup|emu|install|test)/;      // polls and long jobs have their own progress
const counters = new Map();          // name -> () => {done, total}: always asked (objects)
let parts = new Map();               // name -> {done, total} or () => {done, total}: set by a loader during one load (map pieces, colours, textures);
                                     // total 0 = not started yet: it still takes its share of the bar

function ui() {
  if (el) return;
  const host = document.getElementById('center') || document.body;
  el = document.createElement('div'); el.id = 'loadbar'; el.setAttribute('role', 'progressbar');
  txt = document.createElement('div'); txt.className = 'lb-text';
  const track = document.createElement('div'); track.className = 'lb-track';
  fill = document.createElement('div'); fill.className = 'lb-fill';
  track.append(fill); el.append(txt, track); host.append(el);
}
function tally() {                  // [name, done, total, hidden]: hidden parts are waited for but not in the number (map textures)
  const list = [];
  for (const [name, f] of [...counters, ...parts]) {
    try { const c = typeof f === 'function' ? f() : f; if (c) list.push([name, c.done, c.total, !!(c.hidden || hiddenParts.has(name))]); } catch { /* not ready */ }
  }
  return list.filter(([n, d, t]) => t || parts.has(n));          // a counter with nothing to count drops out; a loader's part waits with 0 / 0
}
function draw() {
  if (!el) return;
  const list = tally();
  // ONE counter (user 2026-12-03: "Maybe just a number counter instead of text? And all the stuff add numbers to that one counter"): every
  // counted part adds to it; it shows only once every part knows its size, so the total does not grow while you watch
  const counted = list.filter((x) => !x[3]), pending = counted.some(([, , t]) => !t);
  const total = counted.reduce((a, x) => a + x[2], 0), done = Math.min(total, counted.reduce((a, x) => a + Math.min(x[1], x[2]), 0));
  shownDone = Math.max(shownDone, pending ? 0 : done);            // never counts back (an object rebuilt mid-load)
  const pct = !active ? 100 : pending || !total ? 0 : Math.min(99, Math.floor(100 * shownDone / total));
  fill.style.width = (active ? Math.max(3, pct) : 100) + '%';
  txt.textContent = !active ? 'Map loaded' : pending || !total ? 'Loading map …' : 'Loading map  ' + shownDone.toLocaleString() + ' / ' + total.toLocaleString();
  el.setAttribute('aria-valuenow', String(pct));
}
// every counted step finished for half a second: loaded (other requests, like the Pikmin paths worked out in the background, do not hold it up)
let doneTicks = 0;
function tick() { draw(); if (active && tally().length && allDone()) { if (++doneTicks >= 2) finish(); } else doneTicks = 0; }
function show() { ui(); clearTimeout(hideTimer); draw(); el.classList.add('on'); clearInterval(tickTimer); doneTicks = 0; tickTimer = setInterval(tick, 250); }
function finish() {
  active = false; clearTimeout(showTimer); clearTimeout(idleTimer); clearTimeout(capTimer); clearInterval(tickTimer);
  if (!el || !el.classList.contains('on')) return;
  draw();
  hideTimer = setTimeout(() => el.classList.remove('on'), 900);
}
// everything counted is finished and nothing is being fetched: done (the textures still arriving keep it open a moment longer)
function allDone() { return tally().every(([, d, t, hidden]) => hidden || (t && d >= t)); }     // the counter is full: loaded (late textures just appear)
let quiet = 0;          // idle checks in a row with nothing being fetched
function idleCheck() {
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => {
    if (inflight) return;
    // all counted work finished; or nothing fetched for ~8 s although some count is short (a model that could not be made): the load is over
    if (allDone() || ++quiet >= 7) finish(); else idleCheck();
  }, IDLE_MS);
}
function started() { if (active) { inflight++; quiet = 0; clearTimeout(idleTimer); } }
function ended() { if (!active) return; inflight = Math.max(0, inflight - 1); if (!inflight) idleCheck(); }

// a new map is opening: count from zero
export function beginLoad() {
  active = true; inflight = 0; shownDone = 0; quiet = 0; parts = new Map();
  clearTimeout(idleTimer); clearTimeout(showTimer); clearTimeout(hideTimer); clearTimeout(capTimer); clearInterval(tickTimer);
  if (el) el.classList.remove('on');
  showTimer = setTimeout(() => { if (active) show(); }, SHOW_AFTER_MS);
  setTimeout(() => { if (active && !inflight) idleCheck(); }, SHOW_AFTER_MS);
  capTimer = setTimeout(() => { if (active) finish(); }, 10 * 60 * 1000);     // a model that never answers does not keep the bar up for ever
}
// a counter asked while loading: () => {done, total}
export function addLoadCounter(name, f) { counters.set(name, f); }
// the loader of one part reports its own progress (only while a map loads)
export function loadPart(name, done, total) { if (active) parts.set(name, typeof done === 'function' ? done : { done, total }); }    // or loadPart(name, () => ({done, total}))
// a loader that stops early (another map opened, an error): its parts count as finished
export function endParts(...names) { for (const n of names) { const c = parts.get(n); if (c) parts.set(n, { done: 1, total: 1 }); } }

export function initLoadBar() {
  const orig = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    const method = ((init && init.method) || (input && input.method) || 'GET').toUpperCase();
    const path = url.replace(/^https?:\/\/[^/]+/, '');
    const count = active && path.startsWith('/api/') && !SKIP.test(path) && method !== 'PUT' && method !== 'DELETE';
    if (!count) return orig(input, init);
    started();
    // the request is done when its body has been read, not when the answer starts: wrap the body readers
    return orig(input, init).then((r) => {
      let left = true; const end = () => { if (left) { left = false; ended(); } };
      for (const k of ['json', 'text', 'arrayBuffer', 'blob']) { const f = r[k].bind(r); r[k] = () => f().finally(end); }
      setTimeout(end, 30000);           // an answer nobody reads still counts as done
      return r;
    }, (e) => { ended(); throw e; });
  };
  // textures (THREE.TextureLoader) go through the default loading manager, not fetch
  const M = THREE.DefaultLoadingManager;
  const s = M.itemStart.bind(M), e = M.itemEnd.bind(M);
  M.itemStart = (u) => { if (active && /\/api\//.test(u)) started(); s(u); };
  M.itemEnd = (u) => { if (active && /\/api\//.test(u)) ended(); e(u); };     // three.js calls itemEnd after an error too
}
