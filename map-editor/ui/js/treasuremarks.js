// Treasure holders (user 2026-12-08: "make a higlighter that shows all enemies that drop a treasure. Dont highlight them if they drop nothing or only
// drop raw materials. Do the highlight also other things that drop a treasure"): Show > Treasure holders puts a gold ring + a small gold diamond on
// every object whose drop list or contents name a treasure (backend treasureholders.py - the same lists the build writes). The marks hang on the
// object's own 3D group, so they move with it; the list is read again after every save.
import * as THREE from 'three';
import { S, on } from './state.js';
import { log } from './util.js';

let C = null, shown = false, list = [];
export const holders = () => list;
export const isShown = () => shown;
export function initTreasureMarks(ctx) {
  C = ctx;
  on('saved', () => { if (shown) refresh(); });
  on('project-opened', () => { list = []; if (shown) refresh(); });
  on('entities-changed', () => { if (shown) draw(); });
  on('entity-edited', () => { if (shown) draw(); });
}
export async function fetchHolders() {
  if (!S.project || !S.name) return [];
  const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/treasure-holders').then((x) => x.json()).catch(() => ({ holders: [] }));
  list = r.holders || [];
  return list;
}
async function refresh() { await fetchHolders(); draw(); }
const GOLD = '#ffcf3f';
function mark(size) {
  const g = new THREE.Group(); g.userData.treasureMark = true;
  const top = { depthTest: false, transparent: true };
  const r = Math.max(60, size * 0.6);
  const ring = new THREE.Mesh(new THREE.RingGeometry(r - 8, r, 40), new THREE.MeshBasicMaterial({ color: GOLD, side: THREE.DoubleSide, opacity: 0.9, ...top }));
  ring.position.z = 4; ring.renderOrder = 10;
  const tip = new THREE.Mesh(new THREE.OctahedronGeometry(18), new THREE.MeshBasicMaterial({ color: GOLD, ...top }));
  tip.position.z = Math.max(90, size) + 40; tip.renderOrder = 10;
  for (const o of [ring, tip]) o.raycast = () => {};
  g.add(ring, tip);
  return g;
}
function clear() {
  if (!C || !C.ents) return;
  for (const g of C.ents.proxies.values()) for (const k of [...g.children]) if (k.userData && k.userData.treasureMark) g.remove(k);
}
function draw() {
  clear();
  if (!shown || !C || !C.ents) return;
  for (const hd of list) {
    const g = C.ents.proxies.get(hd.id); if (!g) continue;
    const b = new THREE.Box3().setFromObject(g), sz = b.isEmpty() ? 80 : b.getSize(new THREE.Vector3());
    const m = mark(typeof sz === 'number' ? sz : Math.max(sz.x, sz.y, sz.z) / Math.max(g.scale.x || 1, 0.01));
    m.userData.treasureMark = true; g.add(m);
  }
}
export async function setShown(v) {
  shown = !!v;
  if (shown) {
    if (C && C.saveProject && S.dirty && S.dirty.size) await C.saveProject();
    await refresh();
    log(list.length ? list.length + ' thing' + (list.length === 1 ? ' holds' : 's hold') + ' a treasure (gold rings)' : 'Nothing in this level holds a treasure', list.length ? 'ok' : 'info');
  } else clear();
}
