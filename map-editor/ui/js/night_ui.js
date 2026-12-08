// Night expeditions window: per overworld area, what each of its 3 night patterns spawns (BirthCond NightAdventurePattern 0 / 1 / 2),
// with a jump into the map showing only that night.
import { S } from './state.js';
import { h, log, button, section } from './util.js';
import { openWorkspace, closeWorkspace } from './workspace.js';
import * as V1 from './v1.js';

const get = (u) => fetch(u).then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
let cur = null;
export async function nightWindow(map) {
  if (!S.project) { log('open a project first', 'warn'); return; }
  const L = await get('/api/night');
  openWorkspace('Night expeditions', { sub: L.length + ' areas · ' + L.reduce((a, x) => a + x.patterns.length, 0) + ' night patterns', list: (listEl, body) => {
    const draw = () => listEl.replaceChildren(h('div', { class: 'ws-items' }, L.map((a) => h('div', { class: 'item' + (cur === a.map ? ' sel' : ''), onclick: () => { cur = a.map; draw(); show(body, a); } },
      a.name, h('span', { class: 'sub' }, a.map.split('/').pop() + ' · ' + a.patterns.reduce((n, p) => n + p.enemyCount, 0) + ' enemies')))));
    draw();
    const pre = L.find((a) => a.map === (map || cur));
    if (pre) { cur = pre.map; draw(); show(body, pre); }
  } });
}

export async function showNightInMap(mapId, n) {
  const here = S.project && S.project.baseMap === mapId && S.project.slot && S.project.slot.edit;
  if (!here) {
    closeWorkspace();
    if (!(await V1.openGameMapDialog(mapId))) return;
  } else closeWorkspace();
  window.P4.C.ents.showTime(n);
  log('showing only night ' + (n + 1) + ' (pattern ' + n + '); View ▸ Show everything brings the rest back');
}

function row(it, enemy) {
  const lib = V1.findItem(it.cls);
  return h('div', { class: 'item', title: it.cls, onclick: enemy ? () => window.P4.enemiesWindow(it.cls) : null },
    lib ? V1.picture(lib, 22) : h('span', { class: 'dot' }), h('span', {}, it.name), h('span', { class: 'sub' }, '×' + it.count));
}

function show(body, a) {
  body.replaceChildren(
    h('div', { class: 'qhead' }, h('div', {}, h('div', { class: 'insname' }, a.name + ' at night'),
      h('div', { class: 'muted' }, a.map + ' · from ' + a.files.join(', ') + (a.nightOnly ? ' · plus ' + a.nightOnly + ' night-time objects without a pattern (all nights)' : '')))),
    h('div', { class: 'qgrid', style: { gridTemplateColumns: 'repeat(' + Math.max(1, a.patterns.length) + ', 1fr)' } }, a.patterns.map((p) => h('div', { class: 'qsec night-pattern' },
      section('Night ' + (p.n + 1) + ' · pattern ' + p.n),
      h('div', { class: 'muted' }, p.enemyCount + ' enemies · ' + p.total + ' placements'),
      button('edit this night in the map', () => showNightInMap(a.map, p.n), 'mini'),
      h('div', { class: 'subsec' }, 'Enemies'), ...p.enemies.map((e) => row(e, true)),
      h('div', { class: 'subsec' }, 'Objects'), ...p.objects.map((o) => row(o, false))))),
    h('div', { class: 'qsec hint' }, 'Which night pattern is used is chosen by the game (the night quests); the number of the pattern is set on every object in the inspector ("Night mission only" ▸ Night pattern). New night objects: place them, tick "Night mission only" and pick the pattern. The night texts and hints are in Dialogue & texts ▸ Guides & tips and Game ▸ Pikmin, data tables ▸ Night expeditions.'));
}
