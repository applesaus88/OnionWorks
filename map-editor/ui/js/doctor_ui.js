// Ground doctor in the editor (user 2026-10-29: "I want a program that systematiclly can look for these flaws and fix them"): backend/grounddoctor.py
// measures the ground exactly as the build makes it (folds, fins, teeth, paint spikes, zigzag paint, stretched texture, shading jumps, cracks),
// lists every place with Show me, and fixes them - each fix is measured again and kept only when its own count drops and no other gets worse.
// The fixed files come back into the editor as ONE undo step (and an editor snapshot 'ground doctor' is in History).
import * as THREE from 'three';
import { S, markDirty, pushUndo } from './state.js';
import { api } from './api.js';
import { h, log, button, section } from './util.js';
import { saveProject } from './projectio.js';
import { seamlessUV } from './terrainview.js';

const HELP = {
  fold: 'Triangles turned over or squeezed flat by the sideways moves of the cliff tools.',
  fin: 'Ridges on a wall: triangles that turn away from the wall\'s real direction.',
  tooth: 'A wall\'s top or foot that zigzags seen from above instead of following a smooth line, from 1 cm.',
  spike: 'A paint border on a wall that runs up and down instead of along the wall.',
  ptooth: 'A paint border that zigzags seen from above (often where a wall\'s paint meets the floor), from 1 cm.',
  pspeck: 'Paint thinner than 1.5 grid steps: lone specks and thin spikes sticking out of a painted area.',
  pflip: 'On flatter ground a paint is shown that is not the one you painted there (a wall\'s paint reaching onto the flat).',
  stretch: 'Steep ground whose texture is pulled out of shape (streaks).',
  shading: 'Triangles lit from a direction far from their own face (dark slivers).',
  crack: 'A gap between two pieces of the ground.',
};
let markers = null;

function showMarkers(C, findings) {
  if (markers) { C.vp.helpers.remove(markers); markers.traverse((o) => o.geometry && o.geometry.dispose()); }
  markers = new THREE.Group(); markers.name = 'ground doctor';
  const mat = new THREE.MeshBasicMaterial({ color: '#ff2a2a', transparent: true, opacity: 0.8, depthTest: false, side: THREE.DoubleSide });
  for (const f of findings || []) {
    const r = 40 + Math.min(160, f.count * 6);
    const m = new THREE.Mesh(new THREE.RingGeometry(r * 0.82, r, 24), mat); m.position.set(f.x, -f.y, f.z + 30); m.renderOrder = 999;
    markers.add(m);
  }
  C.vp.helpers.add(markers);
}
export function hideDoctorMarkers(C) { if (markers) { C.vp.helpers.remove(markers); markers = null; } }

function showMe(C, f) {
  const t = new THREE.Vector3(f.x, -f.y, f.z);
  C.vp.setMode('orbit'); C.vp.controls.target.copy(t); C.vp.camera.position.set(t.x + 300, t.y - 300, t.z + 240); C.vp.camera.lookAt(t);
}

async function runJob(mode, kinds, out) {
  const { job } = await fetch('/api/project/' + encodeURIComponent(S.name) + '/doctor', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ mode, kinds }) }).then((r) => r.json());
  let since = 0;
  for (;;) {
    const j = await api.job(job, since); since = j.next;
    if (j.log.length) { out.textContent += j.log.map((l) => l.replace(/^\d\d:\d\d:\d\d\s+/, '')).join('\n') + '\n'; out.scrollTop = out.scrollHeight; }
    if (j.done) { if (!j.ok) throw new Error('the ground doctor failed (see the Log)'); return j.result; }
    await new Promise((ok) => setTimeout(ok, 500));
  }
}

// the terrain files the fixers may change, read into the editor's arrays (as projectio.openProject) / copies of them for undo
async function readGround() {
  const n = S.terrain.n, name = S.name, f32 = async (rel, len) => new Float32Array((await api.getFile(name, rel)).slice(0, len * 4));
  const hb = await api.getFile(name, 'terrain/height.f32');
  const off = (await api.hasFile(name, 'terrain/offset.f32')) ? await f32('terrain/offset.f32', 2 * n * n) : null;
  return {
    h: new Float32Array(hb.slice(4)),
    offx: off ? off.slice(0, n * n) : null, offy: off ? off.slice(n * n) : null,
    edgez: (await api.hasFile(name, 'terrain/edgez.f32')) ? await f32('terrain/edgez.f32', n * n) : null,
    uvfix: (await api.hasFile(name, 'terrain/uvfix.u8')) ? new Uint8Array((await api.getFile(name, 'terrain/uvfix.u8')).slice(0, n * n)) : null,
    s0: new Uint8Array((await api.getFile(name, 'terrain/splat0.rgba')).slice(0, n * n * 4)), s1: new Uint8Array((await api.getFile(name, 'terrain/splat1.rgba')).slice(0, n * n * 4)),
  };
}
function copyGround() {
  const T = S.terrain;
  return { h: T.h.slice(), offx: T.offx ? T.offx.slice() : null, offy: T.offy ? T.offy.slice() : null, edgez: T.edgez ? T.edgez.slice() : null, uvfix: T.uvfix ? T.uvfix.slice() : null, s0: T.splat[0].slice(), s1: T.splat[1].slice() };
}
function putGround(C, g) {
  const T = S.terrain, n = T.n;
  T.h.set(g.h);
  if (g.offx) { if (!T.offx) { T.offx = new Float32Array(n * n); T.offy = new Float32Array(n * n); } T.offx.set(g.offx); T.offy.set(g.offy); }
  if (g.edgez) { if (!T.edgez) T.edgez = new Float32Array(n * n).fill(NaN); T.edgez.set(g.edgez); }
  if (g.uvfix) { if (!T.uvfix) T.uvfix = new Uint8Array(n * n); T.uvfix.set(g.uvfix); }
  T.splat[0].set(g.s0); T.splat[1].set(g.s1);
  T.aox = null;                                             // the automatic cliff lines again for the whole map
  C.tv.updateRect(0, n - 1, 0, n - 1, true);
  for (const k of ['height', 'splat', 'uvfix', 'edgez']) markDirty(k);
}

export function doctorSection(C, rer) {
  const box = h('div', {}), out = h('pre', { class: 'mono', style: { maxHeight: '180px', overflow: 'auto', whiteSpace: 'pre-wrap', fontSize: '11px' } });
  const list = h('div', {});
  const render = (res) => {
    const L = res.labels || {}, sum = res.after || res.summary, before = res.before;
    // the seamless mapping (default since 2026-10-30) has no texture fix to try: what is left sits where the cliff lines pull two points close together
    const help = (k) => (k === 'stretch' && seamlessUV() ? 'Steep ground whose texture is pulled out of shape. With the seamless texture what is left sits where the cliff lines pull two points close together (small triangles at a cliff\'s foot); there is no texture fix to try.' : HELP[k] || '');
    const rows = Object.keys(sum).map((k) => h('div', { class: sum[k].units ? 'lvl-warn' : 'lvl-ok', title: help(k) },
      (sum[k].units ? '' : '✓ ') + (L[k] || k) + ': ' + sum[k].places + ' places (' + sum[k].units + ')' + (before ? '   was ' + before[k].units : ''),
      sum[k].units && !(k === 'stretch' && seamlessUV()) ? h('span', { style: { marginLeft: '8px' } }, button('Fix', () => fix([k]), 'mini')) : null));
    const top = {};
    for (const f of res.findings || []) (top[f.kind] ||= []).length < 8 && top[f.kind].push(f);
    const items = Object.entries(top).map(([k, fs]) => h('div', {}, h('div', { class: 'sub' }, L[k] || k), ...fs.map((f) => h('div', { class: 'item', onclick: () => showMe(C, f) },
      'Show me: x ' + Math.round(f.x / 100) + ' m, y ' + Math.round(f.y / 100) + ' m - ' + f.count + ', worst ' + f.worst + ' ' + f.unit))));
    const steps = (res.steps || []).map((s) => h('div', { class: s.kept ? 'lvl-ok' : 'muted' }, (s.kept ? 'kept: ' : 'undone: ') + (s.kind === 'all' ? 'all fixers together (every flaw)' : (L[s.kind] || s.kind)) + ' ' + s.before + ' -> ' + s.after + ' (' + s.note + ')'));
    list.replaceChildren(...rows, ...(steps.length ? [h('div', { class: 'sub' }, 'What the fixers did'), ...steps] : []), ...items);
    showMarkers(C, res.findings);
  };
  const check = async () => {
    out.textContent = ''; list.replaceChildren(h('div', { class: 'muted' }, 'measuring the ground as the game gets it (about half a minute)…'));
    try { await saveProject(); render(await runJob('check', null, out)); } catch (e) { log(e.message, 'error'); list.replaceChildren(h('div', { class: 'lvl-warn' }, e.message)); }
  };
  const fix = async (kinds) => {
    out.textContent = ''; list.replaceChildren(h('div', { class: 'muted' }, 'trying every fix and measuring again (a few minutes)…'));
    try {
      await saveProject();
      const old = copyGround();
      const res = await runJob('fix', kinds, out);
      if (res.snapshot) {
        const nw = await readGround(); putGround(C, nw);
        // project settings the doctor changed (the texture mapping): into the editor's copy too, or its next save would put the old ones back
        const st = S.project.settings ||= {}, oldSet = JSON.parse(JSON.stringify(Object.fromEntries(Object.keys(res.settings || {}).map((k) => [k, st[k]])))), newSet = res.settings || {};
        const putSet = (v) => { for (const [k, x] of Object.entries(v)) { if (x === undefined) delete st[k]; else st[k] = JSON.parse(JSON.stringify(x)); } if (Object.keys(v).length) markDirty('json'); };
        putSet(newSet);
        // objects that stood on the ground moved with it (grounddoctor._follow_ground): the same in the editor's copy
        const mv = res.moved || [], byId = new Map(S.project.entities.map((e) => [e.id, e]));
        const shift = (sg) => { for (const m of mv) { const e = byId.get(m.id); if (e && e.pos) e.pos[2] = +(e.pos[2] + sg * m.dz).toFixed(2); } if (mv.length) { C.ents.rebuildAll(); markDirty('json'); } };
        shift(1);
        pushUndo({ label: 'ground doctor', undo: () => { putGround(C, old); putSet(oldSet); shift(-1); }, redo: () => { putGround(C, nw); putSet(newSet); shift(1); } });
        log('ground doctor: fixes written (snapshot ' + res.snapshot + ' in History); Undo takes them back', 'ok');
      } else log('ground doctor: no fix made the ground better - nothing changed', 'info');
      render(res);
    } catch (e) { log(e.message, 'error'); list.replaceChildren(h('div', { class: 'lvl-warn' }, e.message)); }
  };
  box.append(h('div', { class: 'hint' }, 'Looks for flaws in your ground exactly as the game will get it - folded triangles, fins and teeth on walls, paint spikes and zigzag paint, stretched texture, shading jumps, cracks - and fixes them. Each fix is measured again and kept only when it really helps. Red rings mark what is left.'),
    h('div', { class: 'row' }, button('Check the ground', check, 'primary'), button('Fix everything', () => fix(null)), button('Hide rings', () => hideDoctorMarkers(C), 'mini')), list, out);
  return [section('Ground doctor'), box];
}
