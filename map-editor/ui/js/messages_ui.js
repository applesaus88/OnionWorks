// Messages tab (user 2026-11-16: dialogue triggered by the captain walking into an area, a treasure / enemy being carried, an object being finished,
// something found for the first time ... "fully customisable for a 12 year old"). One card per message: WHEN -> WHO says WHAT -> HOW OFTEN.
// The build turns every card into the game's own pieces (backend/messages.py).
import * as THREE from 'three';
import { S, markDirty, setSelection, emit, on } from './state.js';
import { h, log, button, section, dialog } from './util.js';
import { U2V } from './viewport.js';

const get = (u) => fetch(u).then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
let V = null, NPCS = null;
const M = () => (S.project.messages ||= []);
const V1 = () => window.P4.V1;
const rer = () => { const b = document.getElementById('rightbody'); if (b && b.dataset.tab === 'Messages') b.replaceChildren(buildMessages()); drawAreas(); };
const save = () => { markDirty('json'); drawAreas(); };
const hint = (t) => h('div', { class: 'hint' }, t);

// what can start a message, in plain words (backend messages.WHEN: each one is a check the game's own quests use)
const WHEN = [
  ['start', 'the level starts'],
  ['area', 'the captain walks into an area'],
  ['seconds', 'some seconds have passed'],
  ['carryStart', 'Pikmin start carrying something'],
  ['carryHome', 'something is carried home (Onion / ship)'],
  ['beat', 'an enemy is defeated'],
  ['complete', 'an object is finished (bridge, wall, bag, gate ...)'],
  ['foundEnemy', 'a new creature is found'],
  ['foundTreasure', 'a new treasure is found'],
  ['hurt', 'Pikmin get hurt by fire / ice / electricity'],
  ['deaths', 'some Pikmin have died'],
  ['item', 'a spray or item is used'],
  ['talk', 'the player talks to someone'],
  ['after', 'another message has been shown'],
];

export function buildMessages() {
  const root = h('div', { class: 'rules-tab msgs' });
  if (!S.project) return h('div', { class: 'muted' }, 'Open a project first.');
  if (!V) { get('/api/messages/vocab').then((v) => { V = v; rer(); }).catch((e) => log('messages: ' + e.message, 'error')); return h('div', { class: 'muted' }, 'loading…'); }
  if (!NPCS) get('/api/npc-ids').then((L) => { NPCS = L; rer(); }).catch(() => { NPCS = []; });
  root.append(section('Messages'), hint('Someone says something when something happens in your level. Make a card: WHEN it happens, WHO talks, WHAT they say, and if it is said once or every time.'),
    h('div', { class: 'row' }, button('+ New message', () => { M().push({ id: Math.random().toString(36).slice(2, 8), when: { type: 'start' }, speaker: 'Normal01', mood: '', pages: [''], often: 'once' }); save(); rer(); }, 'primary')));
  if (!M().length) root.append(h('div', { class: 'muted', style: { margin: '10px 0' } }, 'No messages yet.'));
  M().forEach((m, i) => root.append(card(m, i)));
  return root;
}

function pick(label, list, cur, onPick, empty = 'pick…') {
  return h('div', { class: 'row' }, h('label', {}, label), h('select', { onchange: (e) => onPick(e.target.value) },
    h('option', { value: '' }, empty), ...list.map((x) => h('option', { value: x.cid || x.id, selected: (x.cid || x.id) === cur }, x.name))));
}
function num(label, v, f, step = 1, after = '') {
  return h('div', { class: 'row' }, h('label', {}, label), h('input', { type: 'number', min: 0, step, value: v, style: { width: '80px' }, onchange: (e) => f(+e.target.value) }), after ? h('span', { class: 'muted small' }, after) : null);
}

function whenPart(m) {
  const w = (m.when ||= { type: 'start' }), set = (k, v) => { w[k] = v; save(); rer(); };
  const sel = h('select', { onchange: (e) => { m.when = { type: e.target.value }; save(); rer(); } }, WHEN.map(([k, l]) => h('option', { value: k, selected: w.type === k }, l)));
  const parts = [h('div', { class: 'row' }, h('label', {}, h('b', {}, 'When')), sel)];
  const t = w.type;
  if (t === 'area') {
    const box = S.project.entities.find((x) => x.id === w.box);
    if (!box) parts.push(h('div', { class: 'row' }, button('Place the area here', () => placeArea(m), 'primary'), h('span', { class: 'muted small' }, 'in the middle of the view')));
    else {
      const half = (box.props.boxHalf ||= [150, 150, 150]);
      const sz = (k) => (v) => { half[k] = Math.max(25, v * 50); save(); };
      parts.push(h('div', { class: 'row' }, button('Show the area', () => setSelection([box.id]), 'mini'), button('Move it here', () => { const c = window.P4.C, tg = c.vp.controls.target; box.pos = [tg.x, -tg.y, c.ents.groundZ(tg.x, -tg.y)]; c.ents.applyTransform(box, c.ents.proxies.get(box.id)); save(); }, 'mini')),
        num('Width (m)', +(half[0] / 50).toFixed(1), sz(0), 0.5), num('Depth (m)', +(half[1] / 50).toFixed(1), sz(1), 0.5), num('Height (m)', +(half[2] / 50).toFixed(1), sz(2), 0.5),
        hint('The yellow box in the view. Move and turn it like any object. The game reacts when the captain walks IN; for "leaves", put a second area just outside.'));
    }
  } else if (t === 'seconds' || t === 'start') {
    if (t === 'seconds') parts.push(num('Seconds', w.seconds ?? 30, (v) => set('seconds', Math.max(1, v))));
  } else if (t === 'carryStart' || t === 'carryHome') {
    parts.push(pick('What', [...V.treasures, ...V.enemies.map((x) => ({ ...x, name: x.name + ' (body)' }))], w.cid, (v) => set('cid', v)));
  } else if (t === 'beat') {
    parts.push(pick('Which enemy', V.enemies, w.cid, (v) => set('cid', v)), num('How many', w.count ?? 1, (v) => set('count', Math.max(1, v))));
  } else if (t === 'complete') {
    parts.push(pick('Which object', V.objects, w.cid, (v) => set('cid', v)));
  } else if (t === 'foundEnemy' || t === 'foundTreasure') {
    parts.push(pick(t === 'foundEnemy' ? 'Which creature' : 'Which treasure', t === 'foundEnemy' ? V.enemies : V.treasures, w.cid, (v) => set('cid', v)),
      hint('The first time it goes into the Piklopedia / Treasure Catalog. (The game uses this check for "found N creatures"; one named kind is not tested in the game yet.)'));
  } else if (t === 'hurt') {
    parts.push(pick('By', [{ id: 'fire', name: 'fire' }, { id: 'ice', name: 'ice' }, { id: 'electric', name: 'electricity' }], w.hurt || 'fire', (v) => set('hurt', v)));
  } else if (t === 'deaths') {
    parts.push(num('Pikmin lost', w.count ?? 1, (v) => set('count', Math.max(1, v))));
  } else if (t === 'item') {
    parts.push(pick('Which', V.items, w.item, (v) => set('item', v)));
  } else if (t === 'talk') {
    parts.push(pick('Who', (NPCS || []).map((x) => ({ id: x.id, name: x.name + ' (' + x.kind + ')' })), w.npc, (v) => set('npc', v)));
  } else if (t === 'after') {
    const others = M().filter((x) => x !== m).map((x) => ({ id: x.id, name: '"' + ((x.pages || [''])[0] || '').slice(0, 30) + '"' }));
    parts.push(pick('After', others, w.after, (v) => set('after', v), others.length ? 'pick a message…' : 'make another message first'));
  }
  return parts;
}

function pagesPart(m) {
  const pages = (m.pages ||= ['']);
  const L = V.line || 44, N = V.lines || 2;
  const wrapCount = (t) => { let lines = 0; for (const para of String(t).split('\n\n')) { let cur = 0, n = para.trim() ? 1 : 0; for (const w of para.split(/\s+/).filter(Boolean)) { if (cur && cur + 1 + w.length > L) { n++; cur = w.length; } else cur += (cur ? 1 : 0) + w.length; } lines += n; } return lines; };
  const out = pages.map((p, i) => {
    const info = h('span', { class: 'muted small' });
    const upd = (t) => { const n = wrapCount(t), boxes = Math.max(1, Math.ceil(n / N)); info.textContent = n ? boxes + (boxes === 1 ? ' box' : ' boxes') + ' in the game' : ''; };
    const ta = h('textarea', { rows: 3, placeholder: 'What do they say?', style: { width: '100%', boxSizing: 'border-box', resize: 'vertical' }, oninput: (e) => { pages[i] = e.target.value; upd(e.target.value); markDirty('json'); } }, p);
    upd(p);
    return h('div', { class: 'msg-page' }, h('div', { class: 'row' }, h('span', { class: 'muted small' }, 'Box ' + (i + 1)), h('span', { class: 'grow' }), info,
      pages.length > 1 ? button('✕', () => { pages.splice(i, 1); save(); rer(); }, 'mini') : null), ta);
  });
  return [...out, h('div', { class: 'row' }, button('+ another box', () => { pages.push(''); save(); rer(); }, 'mini'), h('span', { class: 'muted small' }, 'long text is split into boxes of ' + N + ' lines by itself'))];
}

function card(m, i) {
  const who = V.speakers.find((x) => x.id === m.speaker) || V.speakers[0];
  return h('div', { class: 'card rules-card msg-card' },
    h('div', { class: 'row' }, h('b', {}, 'Message ' + (i + 1)), h('span', { class: 'grow' }),
      button('Preview', () => preview(m), 'mini'), button('Delete', () => { const b = S.project.entities.find((x) => x.id === (m.when || {}).box); M().splice(i, 1); if (b && !M().some((x) => (x.when || {}).box === b.id)) { const ix = S.project.entities.indexOf(b); if (ix >= 0) { S.project.entities.splice(ix, 1); window.P4.C.ents.remove(b.id); emit('entities-changed'); } } save(); rer(); }, 'mini')),
    ...whenPart(m),
    h('div', { class: 'row' }, h('label', {}, h('b', {}, 'Who talks')), h('select', { onchange: (e) => { m.speaker = e.target.value; save(); } }, V.speakers.map((x) => h('option', { value: x.id, selected: x.id === who.id }, x.name)))),
    h('div', { class: 'row' }, h('label', {}, 'Looks'), h('select', { onchange: (e) => { m.mood = e.target.value; save(); } }, V.moods.map((x) => h('option', { value: x.id, selected: x.id === (m.mood || '') }, x.name)))),
    h('div', { class: 'row' }, h('label', {}, h('b', {}, 'Says'))), ...pagesPart(m),
    h('div', { class: 'row' }, h('label', {}, h('b', {}, 'How often')), h('select', { onchange: (e) => { m.often = e.target.value; save(); } },
      h('option', { value: 'once', selected: m.often !== 'always' }, 'once (the first time)'), h('option', { value: 'always', selected: m.often === 'always' }, 'every time you play the level'))));
}

async function preview(m) {
  const r = await fetch('/api/messages/preview', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(m) }).then((x) => x.json());
  const who = (V.speakers.find((x) => x.id === m.speaker) || {}).name || m.speaker;
  const boxes = (r.pages || []).map((pg, i) => h('div', { class: 'msg-bubble' }, h('div', { class: 'msg-who' }, who + ((V.moods.find((x) => x.id === m.mood) || {}).id ? ' (' + V.moods.find((x) => x.id === m.mood).name + ')' : '')), ...pg.map((l) => h('div', {}, l || ' ')), h('div', { class: 'muted small', style: { textAlign: 'right' } }, (i + 1) + ' / ' + r.pages.length)));
  await dialog('How it looks in the game', h('div', {}, ...boxes, h('div', { class: 'hint' }, 'Each box is one press of the button in the game (at most ' + V.lines + ' lines of about ' + V.line + ' letters).')), [{ label: 'Close' }]);
}

function placeArea(m) {
  const c = window.P4.C, tg = c.vp.controls.target, it = V1().findItem(V.areaBox);
  if (!it) { log('the game\'s area box (GQuestAreaBox) is not in the object library', 'error'); return; }
  const e = V1().makeEntity(it, tg.x, -tg.y); e.name = 'Message area'; (e.props ||= {}).boxHalf = [300, 300, 150];
  c.ents.addEntities([e], 'add a message area'); m.when.box = e.id; save(); setSelection([e.id]); rer();
  log('area placed in the middle of the view: move it where the captain should walk in', 'ok');
}

// the areas as yellow boxes in the 3D view
let group = null;
export function drawAreas() {
  const c = window.P4 && window.P4.C; if (!c || !c.vp || !S.project) return;
  if (!group) { group = new THREE.Group(); group.name = 'message-areas'; c.vp.scene.add(group); }
  group.clear();
  for (const m of S.project.messages || []) {
    const w = m.when || {}; if (w.type !== 'area' || !w.box) continue;
    const e = S.project.entities.find((x) => x.id === w.box); if (!e) continue;
    const hh = (e.props && e.props.boxHalf) || [150, 150, 150], sc = e.scale || [1, 1, 1], a = THREE.MathUtils.degToRad(e.yaw || 0);
    const P = (x, y, z) => { const X = x * hh[0] * sc[0], Y = y * hh[1] * sc[1]; return U2V(e.pos[0] + X * Math.cos(a) - Y * Math.sin(a), e.pos[1] + X * Math.sin(a) + Y * Math.cos(a), e.pos[2] + (z + 1) * hh[2] * sc[2]); };
    const corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]];
    const pts = [];
    for (const z of [-1, 1]) for (let k = 0; k < 4; k++) pts.push(P(...corners[k], z), P(...corners[(k + 1) % 4], z));
    for (let k = 0; k < 4; k++) pts.push(P(...corners[k], -1), P(...corners[k], 1));
    const l = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: '#ffd23f', depthTest: false }));
    l.renderOrder = 9; group.add(l);
  }
}
on('entity-edited', () => drawAreas());
on('project-opened', () => { group && group.clear(); setTimeout(drawAreas, 500); });
