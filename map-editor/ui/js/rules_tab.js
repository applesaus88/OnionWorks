// Rules tab (user 2026-11-16: "how we can create dandori challenges with timers and conditions and how they got triggered ... dandori battles when
// enemies spawn, the roulette with mystery balls, AI agressiveness ... mario maker style"; "do these things in a tab next to build").
// The game's real rule data (backend/levelrules.py) shown as cards, sliders and timelines; the choices go to project.rules and are written by the build.
import { S, markDirty, setSelection, emit, on } from './state.js';
import { h, log, button, section, dialog, add } from './util.js';

const get = (u) => fetch(u).then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
const COLORS = ['Red', 'Blue', 'Yellow', 'Rock', 'Wing', 'Purple', 'White', 'Ice'];
const CNAME = { Wing: 'Winged' };
const DIFF = [['Veryeasy', 'Very easy'], ['Easy', 'Easy'], ['Normal', 'Normal'], ['Hard', 'Hard'], ['Max', 'Max']];
// IfChip / IfEmpty read from the game's 113 rows (IfEmpty rows always allow 1 at a time, IfChip rows 2-4; 'chip' = a piece missing): not proven in its code
const TRIG = [['Always', 'all the time'], ['IfChip', 'whenever one of them is missing'], ['IfEmpty', 'only when all of them are gone']];
const KINDS = [['cave', 'Normal level'], ['challenge', 'Dandori Challenge'], ['battle', 'Dandori Battle']];
// the level's own kind (its game-rule object) and the one the project asks for (2026-11-16: any level can be any kind; the rule inside the level changes)
const ownKind = (I) => { const o = (I.kindInfo || {}).own || I.kind; return o === 'treasure' || o === 'trial' || o === 'challenge' ? 'challenge' : o === 'battle' ? 'battle' : 'cave'; };
const effKind = (I) => R().kind || ownKind(I);
const ownGoal = (I) => (((I.kindInfo || {}).own) === 'trial' ? ((I.kindInfo.trial || {}).goal || 'GenseiDead') : 'Treasure');
const effGoal = (I) => R().goal || ownGoal(I);
const mmss = (t) => Math.floor(t / 60) + ':' + String(Math.round(t % 60)).padStart(2, '0');
let cache = { slot: null, info: null, points: null };

const R = () => (S.project.rules ||= {});
const V1 = () => window.P4.V1;
const rer = () => { const b = document.getElementById('rightbody'); if (b && b.dataset.tab === 'Rules') b.replaceChildren(buildRules()); };
// a battle arena: the rules are read with the editor's current spawn points, so the table follows them (2026-12-05: rows of removed points are
// dropped, a new point's group gets its own row)
const POP = /\/GPopPlaceActor\./;
const isBattleSlot = (slot) => /\/Ddb\//.test(slot || '');
function loadInfo(slot) {
  if (!isBattleSlot(slot)) return get('/api/levelrules?slot=' + encodeURIComponent(slot) + '&project=' + encodeURIComponent(S.name || ''));
  const entities = (S.project.entities || []).filter((e) => POP.test(e.cls || ''));
  return fetch('/api/levelrules', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ slot, project: S.name, entities }) })
    .then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
}
const slotOf = () => { const P = S.project || {}; return (P.slot && (P.slot.map || P.baseMap)) || P.baseMap || ''; };
let staleT = 0;
function stale() {               // spawn points added / removed / changed: read the rules again (the Rules tab and an open spawn point panel)
  if (!S.project || !isBattleSlot(slotOf())) return;
  clearTimeout(staleT);
  staleT = setTimeout(() => { cache = { slot: null, info: null, points: null }; rer(); emit('spawn-rules-changed'); }, 500);
}
on('entities-changed', stale);
on('entity-edited', stale);
on('project-opened', () => { cache = { slot: null, info: null, points: null }; seenPop = null; });
function setRule(k, v) { const r = R(); if (v === undefined || v === null) delete r[k]; else r[k] = v; markDirty('json'); }
function setIn(group, key, field, v) { const g = (R()[group] ||= {}); const o = (g[key] ||= {}); if (v === undefined || v === null) delete o[field]; else o[field] = v; if (!Object.keys(o).length) delete g[key]; markDirty('json'); }
const card = (...kids) => h('div', { class: 'card rules-card' }, ...kids);
const hint = (t) => h('div', { class: 'hint' }, t);
const chip = (label, on, click, title) => h('span', { class: 'chip' + (on ? ' active' : ''), onclick: click, title: title || '' }, label);

export function buildRules() {
  const root = h('div', { class: 'rules-tab' });
  const P = S.project;
  if (!P) return h('div', { class: 'muted' }, 'Open a project first.');
  const slot = P.slot && (P.slot.map || P.baseMap);
  if (!slot) return add(root, section('Rules'), hint('Choose which game map your level replaces first (Build tab ▸ Which game map is replaced?). The rules come from that map.'));
  if (cache.slot !== slot) {
    cache = { slot, info: null, points: null };
    loadInfo(slot).then((I) => { if (cache.slot === slot) { cache.info = I; rer(); } }).catch((e) => log('rules: ' + e.message, 'error'));
    return add(root, h('div', { class: 'muted' }, 'reading the rules of ' + V1().mapName(slot) + '…'));
  }
  const I = cache.info;
  if (!I) return add(root, h('div', { class: 'muted' }, 'reading…'));
  add(root, kindCard(I, slot));
  const K = effKind(I);
  if (K === 'challenge' || K === 'battle') add(root, timerCard(I));
  if (K === 'challenge') add(root, challengeCard(I));
  if (I.ui && I.ui.key) add(root, recommendCard(I));
  if (I.start) add(root, startCard(I));
  if (I.pictureKey) add(root, pictureCard(slot, I.pictureKey));
  if (K === 'battle' && I.kind === 'battle') add(root, rivalCard(I), spawnCard(I), bonusCard(I), rouletteCard(I));
  if (I.handicap && K === 'battle' && I.kind === 'battle') add(root, handicapCard(I));
  add(root, fallCard(I));
  add(root, whenThenCard());
  return root;
}

// ---------------------------------------------------------------- what kind of level (the rule INSIDE this level changes; nothing is replaced)
function kindCard(I, slot) {
  const own = ownKind(I), cur = effKind(I), KI = I.kindInfo || {};
  const pick = async (k) => {
    if (k === cur) return;
    if (k === 'battle' && own !== 'battle') {
      await dialog('Dandori Battle', h('div', {}, h('p', {}, 'Turning a level into a Dandori Battle also needs two team bases, spawn points and the battle settings in the level, and a place in the battle stage list. That part comes next.'),
        h('p', { class: 'muted' }, 'Normal level and Dandori Challenge work now. The game\'s own battle arenas can be edited already (Edit a game map ▸ Dandori Battle arenas).')), [{ label: 'OK', primary: true }]);
      return;
    }
    setRule('kind', k === own ? null : k);
    if (k !== 'challenge') setRule('goal', null);
    log('this level becomes ' + KINDS.find((x) => x[0] === k)[1].toLowerCase() + (k === own ? ' again (its own kind)' : ' - its game rule is changed when you build'), 'ok'); rer();
  };
  return card(section('What kind of level is this?'),
    // (2026-12-08 player friendly: a choice that cannot be made yet is greyed out with the reason on hover - no popup that says 'comes next')
    h('div', { class: 'chips' }, KINDS.map(([k, l]) => { const off = k === 'battle' && own !== 'battle';
      const c = Object.assign(chip(l, cur === k, () => { if (!off) pick(k); }), { title: off ? 'Not yet: edit a game battle arena instead (Add a map > Dandori Battle)' : k === own ? 'What this map is in the game' : '' });
      if (off) c.style.opacity = '0.45'; return c; })),
    hint(cur === own ? 'Its own kind. Pick another to turn this level into it: the build changes the game rule inside the level itself (nothing is replaced).'
      : 'Becomes a ' + KINDS.find((x) => x[0] === cur)[1] + ' when you build: the game rule inside ' + (KI.level || V1().mapName(slot)) + ' is changed, and it gets its own menu card' + (cur === 'challenge' ? ', medals and place in the challenge list' : '') + '.'),
    S.project.newEntry ? hint('Built as a new entry (' + (KI.level || '') + '): the game\'s own level stays as it is.') : null);
}

// ---------------------------------------------------------------- time limit
function timerCard(I) {
  const cur = R().timer ?? I.timer.seconds;
  const val = h('b', {}, mmss(cur));
  const inp = h('input', { type: 'range', min: 60, max: 1200, step: 10, value: cur, style: { width: '100%' },
    oninput: (e) => { val.textContent = mmss(+e.target.value); }, onchange: (e) => { const v = +e.target.value; setRule('timer', v === I.timer.seconds && !R().timer ? null : v); rer(); } });
  return card(section('Time limit'), h('div', { class: 'row' }, h('label', {}, 'Time'), val, R().timer != null ? button('game value', () => { setRule('timer', null); rer(); }, 'mini') : null), inp,
    hint('The game\'s value for this map: ' + mmss(I.timer.seconds) + (I.timer.stored ? '' : ' (from the menu table; the map itself stores none)') + '. Written into the map\'s game-rule object and the menus.'));
}

// ---------------------------------------------------------------- medals
function medalCard(I) {
  const m = I.medals || {}, cur = R().medals || {};
  const row = (k, label, cls) => {
    const v = cur[k] ?? m[k] ?? 0;
    return h('div', { class: 'row' }, h('span', { class: 'medal ' + cls }, label), h('input', { type: 'number', min: 0, step: 5, value: v, style: { width: '80px' },
      onchange: (e) => { const md = { ...(R().medals || {}) }; md[k] = +e.target.value; setRule('medals', md); rer(); } }), h('span', { class: 'muted small' }, 'game: ' + (m[k] ?? '?')));
  };
  const g = cur.Gold ?? m.Gold, s = cur.Silver ?? m.Silver, c = cur.Copper ?? m.Copper;
  const warn = !(g >= s && s >= c) ? h('div', { class: 'lvl-warn' }, 'Gold should need the most points, then silver, then bronze.') : null;
  return card(Object.assign(section('Medals'), { title: 'points needed' }), row('Gold', 'Gold', 'gold'), row('Silver', 'Silver', 'silver'), row('Copper', 'Bronze', 'bronze'), warn,
    hint('Points = the value of what you bring back (treasures, creatures). The game keeps one row per challenge: ' + (m.key || '?') + '.'));
}

// ---------------------------------------------------------------- recommended Pikmin
function recommendCard(I) {
  const cur = R().recommend ?? I.ui.recommend ?? [];
  const toggle = (c) => { const s = new Set(cur); s.has(c) ? s.delete(c) : s.add(c); setRule('recommend', COLORS.filter((x) => s.has(x))); rer(); };
  return card(Object.assign(section('Recommended Pikmin'), { title: 'shown before you go in' }),
    h('div', { class: 'chips' }, COLORS.map((c) => h('span', { class: 'chip pik' + (cur.includes(c) ? ' active' : ''), onclick: () => toggle(c) }, V1().pikminPic(c) ? h('img', { src: V1().pikminPic(c), style: { width: '18px', height: '18px', verticalAlign: 'middle' } }) : null, ' ' + (CNAME[c] || c)))),
    R().recommend ? button('game value', () => { setRule('recommend', null); rer(); }, 'mini') : null,
    hint('The Pikmin icons on the cave / challenge card. ' + (I.ui.shared ? 'Note: the game keeps these per CAVE (' + I.ui.key + '), so every floor of this cave shows them.' : 'Row ' + I.ui.key + '.')));
}

// ---------------------------------------------------------------- falling into the abyss (user 2026-11-17): the game's own switch in the level's
// game rule (bHellKill, on in 24 of the game's cave floors) and the depths at which a fall counts (FallZLimit / FallZLimitForPlayer, world height)
function fallCard(I) {
  const F0 = I.fall || {}, F = R().fall || {}, set = (k, v) => { const n = { ...(R().fall || {}) }; if (v == null) delete n[k]; else n[k] = v; setRule('fall', Object.keys(n).length ? n : null); rer(); };
  const kill = F.hellKill ?? F0.hellKill ?? false, gameKill = F0.hellKill ?? false;
  const num = (label, k, game, tip) => h('div', { class: 'row', title: tip }, h('label', {}, label),
    h('input', { type: 'number', step: 50, style: { width: '90px' }, value: F[k] ?? game ?? '', placeholder: 'default', onchange: (e) => set(k, e.target.value === '' ? null : Math.round(+e.target.value)) }), h('span', { class: 'muted small' }, 'cm'),
    F[k] != null ? button('game value', () => set(k, null), 'mini') : null);
  return card(section('Falling into the abyss'),
    h('div', { class: 'chips' }, Object.assign(chip('Put back', !kill, () => set('hellKill', gameKill === false ? null : false)), { title: !gameKill ? 'What this map does in the game' : '' }), Object.assign(chip('Killed', kill, () => set('hellKill', gameKill === true ? null : true)), { title: gameKill ? 'What this map does in the game' : '' })),
    hint('What happens to whatever falls off a ledge into the abyss. The game\'s own switch (bHellKill): it is on in 24 of the game\'s cave floors. It is one switch for everything that falls; separate switches for Pikmin and enemies and the captain / Oatchi damage need a code mod (being worked on).'),
    num('Fall depth', 'depth', F0.depth, 'how low (world height) something must fall before it counts; the game\'s floors with an abyss use -1500'),
    num('Player fall depth', 'playerDepth', F0.playerDepth, 'the same for the captains and Oatchi; the game\'s floors with an abyss use -700'),
    hint('Heights are world heights (the Cave builder floor is 0 cm; a hilly cave goes down to about -300 cm). Empty = the game\'s default for maps that set nothing. Written into this level\'s game rule when you build. Untested in the game.'));
}

// ---------------------------------------------------------------- battle: rival
function rivalCard(I) {
  const cur = R().difficulty || I.difficulty;
  return card(Object.assign(section('Rival strength'), { title: 'this battle' }),
    h('div', { class: 'chips' }, DIFF.map(([k, l]) => chip(l, cur === k, () => { setRule('difficulty', k === I.difficulty && !R().difficulty ? null : k); rer(); }))),
    hint('The computer rival\'s level written into this map (game: ' + (DIFF.find((x) => x[0] === I.difficulty) || [, I.difficulty])[1] + (I.difficultyStored ? '' : ', the game default') + '). How each level plays is under Rival levels below.'));
}

// ---------------------------------------------------------------- battle: spawn timeline
function spawnRow(s, I, total) {
  const key = s.table + '|' + s.row, ed = (R().spawns || {})[key] || {};
  const v = (f) => (ed[f] ?? s[f]);
  const start = Math.max(0, +v('start') || 0), end = Math.min(total, +v('end') || total);
  const pct = (t) => (100 * Math.max(0, Math.min(total, t)) / total) + '%';
  const bar = h('div', { class: 'tl-bar k-' + s.kind, style: { left: pct(start), width: 'calc(' + pct(end) + ' - ' + pct(start) + ')' }, title: s.what + ': ' + mmss(start) + ' – ' + mmss(end) });
  const lane = h('div', { class: 'tl-lane' }, bar);
  // drag the bar (move) or its ends (resize): seconds snap to 5
  const drag = (mode) => (ev) => {
    ev.preventDefault(); ev.stopPropagation();
    const r = lane.getBoundingClientRect(), x0 = ev.clientX, s0 = start, e0 = end;
    const move = (e) => {
      const dt = Math.round(((e.clientX - x0) / r.width) * total / 5) * 5;
      let a = s0, b = e0;
      if (mode === 'move') { a = Math.max(0, Math.min(total - (e0 - s0), s0 + dt)); b = a + (e0 - s0); } else if (mode === 'l') a = Math.max(0, Math.min(e0 - 5, s0 + dt)); else b = Math.min(total, Math.max(s0 + 5, e0 + dt));
      bar.style.left = pct(a); bar.style.width = 'calc(' + pct(b) + ' - ' + pct(a) + ')'; bar.dataset.a = a; bar.dataset.b = b; bar.title = mmss(a) + ' – ' + mmss(b);
    };
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up);
      if (bar.dataset.a !== undefined) { setIn('spawns', key, 'start', +bar.dataset.a === s.start ? null : +bar.dataset.a); setIn('spawns', key, 'end', +bar.dataset.b === s.end ? null : +bar.dataset.b); rer(); } };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
  };
  bar.append(h('span', { class: 'tl-h l', onpointerdown: drag('l') }), h('span', { class: 'tl-h r', onpointerdown: drag('r') }));
  bar.addEventListener('pointerdown', drag('move'));
  const changed = Object.keys(ed).length > 0;
  return h('div', { class: 'tl-row' + (changed ? ' changed' : ''), onclick: (e) => { if (!e.target.closest('.tl-bar')) spawnEditor(s, I); } },
    h('div', { class: 'tl-name', title: s.table.split('/').pop() + ' · ' + s.row }, h('b', {}, s.what), h('span', { class: 'muted small' }, ' ' + (s.what === s.kindName ? '' : s.kindName + ' · ') + mmss(start) + ' · max ' + v('max') + (v('interval') ? ' · every ' + v('interval') + ' s' : ''))), lane);
}
function spawnCard(I) {
  const total = R().timer ?? I.timer.seconds ?? 240;
  const kinds = [...new Set(I.spawns.filter((s) => !s.dropped).map((s) => s.kind))];
  const shared = [...new Set(I.spawns.flatMap((s) => s.sharedWith))];
  const ticks = h('div', { class: 'tl-ticks' }, [0, 0.25, 0.5, 0.75, 1].map((f) => h('span', { style: { left: (f * 100) + '%' } }, mmss(f * total))));
  return card(Object.assign(section('What spawns when'), { title: 'timeline' }),
    hint('Each bar: when that thing can spawn during the battle. Drag a bar to move it, drag its ends to make it longer or shorter; click a row\'s name for how often, how many, where and its trigger.'),
    h('div', { class: 'tl' }, h('div', { class: 'tl-row tl-head' }, h('div', { class: 'tl-name' }), ticks),
      ...kinds.flatMap((k) => I.spawns.filter((s) => s.kind === k && !s.dropped).map((s) => spawnRow(s, I, total)))),
    shared.length ? h('div', { class: 'hint keep' }, 'Some of these tables are shared with other battles (' + shared.join(', ') + '): a change there changes those battles too.') : null);
}
// the settings of one spawn rule (the Rules tab's dialog and the spawn point's own panel, 2026-12-05 "make that editable on the object itself")
function spawnFields(s) {
  const key = s.table + '|' + s.row, ed = () => (R().spawns || {})[key] || {};
  const v = (f) => (ed()[f] ?? s[f]);
  const num = (label, f, step, help) => h('div', { class: 'row' }, h('label', {}, label), h('input', { type: 'number', step, value: v(f), style: { width: '90px' }, onchange: (e) => { setIn('spawns', key, f, +e.target.value === s[f] ? null : +e.target.value); emit('spawn-rules-changed'); } }), help ? h('span', { class: 'muted small' }, help) : null);
  const trig = h('select', { onchange: (e) => setIn('spawns', key, 'trigger', e.target.value === s.trigger ? null : e.target.value) }, TRIG.map(([k, l]) => h('option', { value: k, selected: v('trigger') === k }, l)));
  return [whatRow(s, key), num('From (s)', 'start', 5), num('Until (s)', 'end', 5), num('Every (s)', 'interval', 5, 'seconds between spawns'), num('Give or take (s)', 'jitter', 1, 'random extra / less time'), num('At most', 'max', 1, 'on the field at once'),
    h('div', { class: 'row' }, h('label', {}, 'Spawns'), trig)];
}
async function spawnEditor(s, I) {
  const pts = await pointsOf(s.groups);
  const body = h('div', {},
    h('p', {}, h('b', {}, s.what), ' (' + s.kindName + ')' + (s.added ? ' - your new rule' : '')),
    ...spawnFields(s),
    h('div', { class: 'row' }, h('label', {}, 'Where'), h('span', {}, 'spawn point group ' + s.groups.join(', ') + ': ' + pts.length + ' point' + (pts.length === 1 ? '' : 's') + ' in your level'),
      pts.length ? button('Show them', () => { setSelection(pts.map((p) => p.id)); log(pts.length + ' spawn points of group ' + s.groups.join(', ') + ' selected', 'ok'); }, 'mini') : null),
    pts.length ? null : h('div', { class: 'lvl-warn' }, 'No spawn point of group ' + s.groups.join(', ') + ' in your level: it can not spawn. Place a Dandori Battle spawn point (Pop place) and give it this group id.'),
    s.sharedWith.length ? h('div', { class: 'hint keep' }, 'This table is also used by ' + s.sharedWith.join(', ') + '.') : null);
  await dialog('Spawn rule', body, [{ label: 'Done', primary: true }]);
  rer();
}
async function pointsOf(groups) {
  if (!cache.points) cache.points = (cache.info && cache.info.points) || await get('/api/project/' + encodeURIComponent(S.name) + '/spawnpoints').catch(() => []);
  return cache.points.filter((p) => groups.map(Number).includes(Number(p.group)));
}

// ---------------------------------------------------------------- battle: bonus windows
function bonusCard(I) {
  if (!I.bonus || !I.bonus.length) return null;
  const total = R().timer ?? I.timer.seconds ?? 240;
  const rows = I.bonus.map((b) => {
    const ed = (R().bonus || {})[b.i] || {};
    const a = ed.start ?? b.start, z = ed.end ?? b.end;
    const nm = b.themes.map(([t, c]) => c ? c.replace(/^OTA/, '').toLowerCase() : t).join(', ');
    return h('div', { class: 'row' + (Object.keys(ed).length ? ' changed' : '') }, h('label', { title: nm }, 'Window ' + (b.i + 1)),
      h('input', { type: 'number', step: 5, value: Math.round(a), style: { width: '64px' }, onchange: (e) => { setIn('bonus', b.i, 'start', +e.target.value); rer(); } }), '–',
      h('input', { type: 'number', step: 5, value: Math.round(z), style: { width: '64px' }, onchange: (e) => { setIn('bonus', b.i, 'end', +e.target.value); rer(); } }),
      h('span', { class: 'muted small' }, ' s · ' + b.count + ' of: ' + nm + ' · x' + b.rate));
  });
  return card(Object.assign(section('Bonus windows'), { title: 'worth extra' }), ...rows,
    hint('In each window the game picks bonus things from the list; they are worth more points. Battle length: ' + mmss(total) + '.' + (I.bonusShared.length ? ' Shared with ' + I.bonusShared.join(', ') + '.' : '')));
}

// ---------------------------------------------------------------- battle: mystery-ball roulette
function pie(items) {
  const tot = items.reduce((a, x) => a + (x.off ? 0 : x.w), 0) || 1;
  let a0 = -Math.PI / 2; const cx = 46, cy = 46, r = 42;
  const cols = ['#e57373', '#64b5f6', '#ffd54f', '#a1887f', '#f48fb1', '#ba68c8', '#e0e0e0', '#4dd0e1', '#81c784', '#ffb74d', '#9575cd'];
  const paths = items.map((x, i) => {
    if (x.off || !x.w) return null;
    const a1 = a0 + 2 * Math.PI * x.w / tot, large = a1 - a0 > Math.PI ? 1 : 0;
    const d = 'M' + cx + ',' + cy + ' L' + (cx + r * Math.cos(a0)) + ',' + (cy + r * Math.sin(a0)) + ' A' + r + ',' + r + ' 0 ' + large + ' 1 ' + (cx + r * Math.cos(a1)) + ',' + (cy + r * Math.sin(a1)) + ' Z';
    a0 = a1;
    const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', d); p.setAttribute('fill', cols[i % cols.length]);
    const t = document.createElementNS('http://www.w3.org/2000/svg', 'title'); t.textContent = x.name + ': ' + Math.round(100 * x.w / tot) + ' %'; p.append(t);
    return p;
  }).filter(Boolean);
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); svg.setAttribute('width', 92); svg.setAttribute('height', 92); svg.append(...paths);
  return { svg, cols, tot };
}
function rouletteCard(I) {
  if (!I.roulette || !I.roulette.length) return null;
  return card(section('Mystery-ball roulette'), hint('What the roulette can give when a team cashes in a mystery ball. Each slider is how likely that item is; the circle shows the chances. Off = never.'),
    ...I.roulette.map((t) => {
      const items = t.items.map((x) => { const ed = (R().roulette || {})[t.table + '|' + x.row] || {}; return { ...x, w: ed.rarity ?? x.rarity, off: ed.off ?? x.off, changed: Object.keys(ed).length > 0 }; });
      const P = pie(items);
      return h('div', { class: 'roul' }, h('div', { class: 'subsec' }, 'Table ' + t.name + (t.sharedWith.length ? ' (also ' + t.sharedWith.join(', ') + ')' : '')),
        h('div', { class: 'row', style: { alignItems: 'flex-start' } }, P.svg, h('div', { style: { flex: '1' } }, items.map((x, i) => h('div', { class: 'row' + (x.changed ? ' changed' : '') },
          h('span', { class: 'swatch', style: { background: P.cols[i % P.cols.length] } }), h('label', { title: x.item }, x.name),
          h('input', { type: 'range', min: 0, max: 1, step: 0.01, value: x.w, disabled: x.off, style: { width: '90px' }, onchange: (e) => { setIn('roulette', t.table + '|' + x.row, 'rarity', +e.target.value === x.rarity ? null : +e.target.value); rer(); } }),
          h('span', { class: 'muted small' }, x.off ? 'off' : Math.round(100 * x.w / P.tot) + ' %'),
          h('input', { type: 'checkbox', checked: !x.off, title: 'on / off', onchange: (e) => { setIn('roulette', t.table + '|' + x.row, 'off', (!e.target.checked) === t.items.find((y) => y.row === x.row).off ? null : !e.target.checked); rer(); } }))))));
    }));
}

// ---------------------------------------------------------------- rival levels (game-wide)
function handicapCard(I) {
  const rows = I.handicap.map((x) => {
    const ed = (R().handicap || {})[x.row] || {};
    const v = (f) => ed[f] ?? x[f];
    const n = (f, w) => h('input', { type: 'number', min: 0, value: v(f), style: { width: w + 'px' }, onchange: (e) => { setIn('handicap', x.row, f, +e.target.value === x[f] ? null : +e.target.value); rer(); } });
    return h('div', { class: 'row' + (Object.keys(ed).length ? ' changed' : '') }, h('label', {}, x.name),
      h('select', { onchange: (e) => { setIn('handicap', x.row, 'cpu', e.target.value === x.cpu ? null : e.target.value); rer(); } }, DIFF.map(([k, l]) => h('option', { value: k, selected: v('cpu') === k }, l))),
      h('span', { class: 'muted small' }, ' Pikmin'), n('pikmin', 52), h('span', { class: 'muted small' }, ' candy'), n('candy', 44),
      h('label', { class: 'small' }, h('input', { type: 'checkbox', checked: v('rush'), onchange: (e) => { setIn('handicap', x.row, 'rush', e.target.checked === x.rush ? null : e.target.checked); rer(); } }), ' rushes you'));
  });
  return card(Object.assign(section('Rival levels'), { title: 'all battles against the computer' }), ...rows,
    hint('The levels you pick before a battle against the computer: how smart it plays, the Pikmin and candy it starts with, and whether it charges at you. These rows are game-wide (every battle).'));
}

// ---------------------------------------------------------------- when ... then ...
const HOW = { birth: 'appears', erase: 'disappears', wake: 'wakes up', sleep: 'goes to sleep' };
function whenThenCard() {
  const ents = S.project.entities || [];
  const conds = ents.filter((e) => e.props && e.props.conds);
  const conn = window.P4.connections ? window.P4.connections() : null;
  const links = (conn && conn.links) || [];
  const byId = (id) => ents.find((x) => x.id === id);
  const rows = [];
  for (const e of conds) for (const [k, list] of Object.entries(e.props.conds)) for (const c of list || []) {
    rows.push(h('div', { class: 'wt-row' }, h('span', { class: 'wt-when' }, 'When ' + condText(c)), h('span', { class: 'wt-arrow' }, '→'),
      h('span', { class: 'wt-then' }, e.name + ' ' + HOW[k]), button('Show', () => setSelection([e.id]), 'mini')));
  }
  for (const l of links) {
    const a = byId(l.a), b = byId(l.b);
    if (!a || !b) continue;
    rows.push(h('div', { class: 'wt-row' }, h('span', { class: 'wt-when' }, 'When ' + a.name + ' ' + (l.kind === 'switch' ? 'is pressed' : l.kind === 'warp' ? 'is used' : l.kind === 'opens' ? 'is cleared' : 'acts')), h('span', { class: 'wt-arrow' }, '→'),
      h('span', { class: 'wt-then' }, b.name + ' ' + (l.label || 'reacts')), button('Show', () => setSelection([a.id, b.id]), 'mini')));
  }
  for (const e of ents.filter((x) => (x.cls || '') === SPAWNER)) {
    const d = e.props && e.props.skyDrop;
    rows.push(h('div', { class: 'wt-row' }, h('span', { class: 'wt-when' }, 'When ' + (d ? TRIG_SP.find((x) => x[0] === d.trig)[1] + ' (' + d.r + ' m)' : 'its trigger fires (game drop-in object)')), h('span', { class: 'wt-arrow' }, '→'),
      h('span', { class: 'wt-then' }, d ? ((V1().findItem(d.what) || {}).name || d.what.split('.').pop()) + ' drops in from ' + d.hgt + ' m' + (d.total ? ' (' + d.total + ')' : ' (keeps coming)') : e.name), button('Show', () => setSelection([e.id]), 'mini')));
  }
  for (const e of ents.filter((x) => /\/GTriggerDoor\.GTriggerDoor_C$/.test(x.cls || ''))) {
    const g = e.props && e.props.numGate, foes = ((e.props && e.props.gateFoes) || []).filter(byId);
    rows.push(h('div', { class: 'wt-row' }, h('span', { class: 'wt-when' }, 'When ' + (g ? (g.cids.length ? 'all ' + g.cids.join(', ') + ' in its box are defeated / collected' : 'nothing (it counts nothing yet)') : 'its game list is defeated / collected')), h('span', { class: 'wt-arrow' }, '→'),
      h('span', { class: 'wt-then' }, e.name + ' opens'), button('Show', () => setSelection([e.id, ...foes]), 'mini')));
  }
  for (const mm of S.project.messages || []) {          // the Messages tab's cards
    const w = mm.when || {}, txt = ((mm.pages || [''])[0] || '').slice(0, 40);
    rows.push(h('div', { class: 'wt-row' }, h('span', { class: 'wt-when' }, 'When ' + ({ start: 'the level starts', area: 'the captain walks into the area', seconds: (w.seconds || 30) + ' seconds have passed', carryStart: (w.cid || '?') + ' is picked up', carryHome: (w.cid || '?') + ' is carried home', beat: (w.cid || '?') + ' is defeated', complete: (w.cid || '?') + ' is finished', foundEnemy: (w.cid || '?') + ' is found', foundTreasure: (w.cid || '?') + ' is found', hurt: 'Pikmin get hurt (' + (w.hurt || 'fire') + ')', deaths: (w.count || 1) + ' Pikmin are lost', item: (w.item || '?') + ' is used', talk: 'someone is talked to', after: 'another message was shown' }[w.type] || w.type)),
      h('span', { class: 'wt-arrow' }, '→'), h('span', { class: 'wt-then' }, 'message: "' + txt + (txt.length >= 40 ? '…' : '') + '"'), button('Open', () => window.P4.showRight('Messages'), 'mini')));
  }
  return card(Object.assign(section('When … then …'), { title: 'triggers in this level' }),
    rows.length ? h('div', { class: 'wt' }, rows) : null,
    // (2026-12-08 player friendly: plain button names, what they make is on hover)
    h('div', { class: 'row' }, Object.assign(button('+ New rule', () => newWhenThen(), 'primary'), { title: 'When something happens to the selected object, something else happens' }),
      Object.assign(button('+ Drop from the sky', () => newSkyDrop()), { title: 'Something drops in from the sky when …' }),
      S.selection && S.selection.length ? Object.assign(button('+ Gate opens when they are beaten', () => connectGate()), { title: 'A gate opens when the selected enemies are defeated' }) : null),
    hint('Every rule of the level in one list: objects that appear / disappear / wake / sleep on a condition, and switches, blockers and tunnels with what they work on. Select an object in the view, then + New.'));
}
function condText(c) {
  const n = c.i ?? 0, nm = { QuestEvent: 'event ' + n + ' happens', MorePikminNumber: 'you have at least ' + n + ' Pikmin', LessPikminNumber: 'you have fewer than ' + n + ' Pikmin',
    QuestClear: 'quest ' + c.n + ' is done', QuestActive: 'quest ' + c.n + ' is on', TimeCourse: 'the time of day is ' + n, OnlyDaytime: 'it is daytime', SpecifiedDay: 'it is day ' + n }[c.c];
  return (nm || (c.c + ' ' + n)) + (c.col && c.col !== 'Undef' ? ' (' + (CNAME[c.col] || c.col) + ')' : '');
}
async function newWhenThen() {
  const sel = (S.selection || []).map((id) => S.project.entities.find((x) => x.id === id)).filter(Boolean);
  if (!sel.length) { log('select the object first (the "then" part), then + New', 'warn'); return; }
  // the game's own lists (panels_right COND_HELP): appear / disappear use the save-state conditions, wake / sleep the event and time ones
  const WHEN = { birth: [['MorePikminNumber', 'you have at least N Pikmin', true], ['LessPikminNumber', 'you have fewer than N Pikmin', true], ['UnionPikmin', 'a Pikmin type has joined you', false],
      ['OnlyDaytime', 'it is daytime', false], ['SpecifiedDay', 'it is day N', true], ['RematchVsGame', 'it is a Dandori Battle rematch', false], ['ExploreRateNotLessThen', 'at least N % explored', true]],
    wake: [['QuestEvent', 'event N happens (sent by a quest)', true], ['TimeCourse', 'the time of day reaches N', true], ['WaterBoxFluctuation', 'the water level changes', false], ['DayEndStart', 'the day starts to end', false]] };
  WHEN.erase = WHEN.birth; WHEN.sleep = WHEN.wake;
  let then = 'birth', w = WHEN.birth[0][0], n = 1, col = 'Undef';
  const nIn = h('input', { type: 'number', value: n, style: { width: '70px' }, onchange: (e) => (n = +e.target.value) });
  const wSel = h('select', { onchange: (e) => { w = e.target.value; nIn.disabled = !WHEN[then].find((x) => x[0] === w)[2]; } });
  const fillWhen = () => { wSel.replaceChildren(...WHEN[then].map(([k, l]) => h('option', { value: k }, l))); w = WHEN[then][0][0]; nIn.disabled = !WHEN[then][0][2]; colRow.style.display = then === 'birth' || then === 'erase' ? '' : 'none'; };
  const colRow = h('div', { class: 'row' }, h('label', {}, 'Pikmin'), h('select', { onchange: (e) => (col = e.target.value) }, ['Undef', ...COLORS].map((c) => h('option', { value: c }, c === 'Undef' ? 'any' : CNAME[c] || c))));
  const body = h('div', {},
    h('div', { class: 'row' }, h('label', {}, 'Then'), h('b', {}, sel.map((e) => e.name).join(', ')), h('select', { onchange: (e) => { then = e.target.value; fillWhen(); } }, Object.entries(HOW).map(([k, l]) => h('option', { value: k }, l)))),
    h('div', { class: 'row' }, h('label', {}, 'When'), wSel, nIn), colRow,
    hint('"Appears" keeps it hidden until the condition is true; "disappears" removes it when it becomes true (the game checks these when the level loads). Wakes / sleeps react to events and the time of day.'));
  fillWhen();
  if ((await dialog('New trigger', body, [{ label: 'Cancel', value: null }, { label: 'Add', primary: true, value: 'ok' }])) !== 'ok') return;
  for (const e of sel) {
    e.props ||= {};
    const cc = JSON.parse(JSON.stringify(e.props.conds || e._condsLoaded || { birth: [], erase: [], wake: [], sleep: [] }));
    (cc[then] ||= []).push({ c: w, i: n, n: 'None', col });
    e.props.conds = cc;
  }
  markDirty('json'); emit('entity-edited'); log('trigger added to ' + sel.length + ' object(s)', 'ok'); rer();
}

// ---------------------------------------------------------------- the cave's picture on its menu card
function pictureCard(slot, key) {
  const has = !!R().picture;
  const url = has ? '/api/project/' + encodeURIComponent(S.name) + '/file/assets/cavepic.png?t=' + R().picture : V1().mapPic(slot);
  const img = url ? h('img', { src: url, onerror: (e) => e.target.remove(), style: { width: '100%', aspectRatio: '4 / 1', objectFit: 'cover', borderRadius: '6px', background: '#111' } }) : null;
  const pick = () => {
    const inp = h('input', { type: 'file', accept: 'image/*', style: { display: 'none' } });
    inp.onchange = async () => {
      const f = inp.files && inp.files[0]; if (!f) return;
      const bmp = await createImageBitmap(f).catch(() => null);
      if (!bmp) { log('that file is not a picture the browser can read', 'warn'); return; }
      // 2048 x 512 like the game's own pictures: the middle of the picture, scaled to fill (nothing stretched)
      const W = 2048, H = 512, cv = document.createElement('canvas'); cv.width = W; cv.height = H;
      const k = Math.max(W / bmp.width, H / bmp.height), w = bmp.width * k, hh = bmp.height * k;
      cv.getContext('2d').drawImage(bmp, (W - w) / 2, (H - hh) / 2, w, hh);
      const blob = await new Promise((r) => cv.toBlob(r, 'image/png'));
      await fetch('/api/project/' + encodeURIComponent(S.name) + '/file/assets/cavepic.png', { method: 'PUT', body: blob });
      setRule('picture', Date.now()); log('cave picture set (' + bmp.width + ' x ' + bmp.height + ' → 2048 x 512, middle part)', 'ok'); rer();
    };
    document.body.append(inp); inp.click(); setTimeout(() => inp.remove(), 60000);
  };
  return card(section('Picture on the cave card'), img, h('div', { class: 'row' }, button(has ? 'Another picture…' : 'Use my own picture…', pick, 'primary'), has ? button('Game picture', () => { setRule('picture', null); rer(); }, 'mini') : null),
    hint(has ? 'Your picture replaces this cave\'s pictures on its card (2048 x 512; the card shows the middle part of a wider or taller picture). The game keeps pictures per cave (' + key + '): every floor of the cave shows it.' : 'The game\'s picture of this map. Pick any picture (PNG / JPG): it is fitted to the card\'s wide shape.'));
}

// ---------------------------------------------------------------- what a spawn rule makes (DT row class list; backend datatables.set_classes)
function whatRow(s, key) {
  if (s.kind === 'Candy') return hint('Mystery balls come from the game\'s own list (not a creature): only when / how often / how many can be changed.');
  const cat = s.kind === 'Otakara' ? 'Treasure' : s.kind === 'Gensei' ? 'Enemy' : null;
  const cur = ((R().spawns || {})[key] || {}).classes || s.classes;
  const nice = (c) => ((V1() && V1().LIB && V1().LIB.byCls.get(c.cls)) || {}).name || c.name;          // 'Dwarf Bulborb', not 'GKochappy'
  const list = (S.catalog || []).filter((c) => (cat ? c.category === cat : ['Enemy', 'Treasure', 'Object'].includes(c.category)) && /^\/Game\//.test(c.cls || '')).map((c) => ({ ...c, name: nice(c) })).sort((a, b) => (a.name || '').localeCompare(b.name || ''));
  const sel = h('select', { onchange: (e) => setIn('spawns', key, 'classes', e.target.value === (s.classes[0] || '') ? null : [e.target.value]) },
    ...(cur[0] && !list.some((c) => c.cls === cur[0]) ? [h('option', { value: cur[0], selected: true }, (cur[0] === s.classes[0] && s.what) || cur[0].split('.').pop().replace(/_C$/, ''))] : []),
    ...list.map((c) => h('option', { value: c.cls, selected: c.cls === cur[0] }, c.name || c.cls.split('.').pop())));
  return h('div', {}, h('div', { class: 'row' }, h('label', {}, 'It makes'), sel),
    hint('Pick any ' + (cat === 'Treasure' ? 'treasure' : 'creature') + ' of the game. The battle loads it like its own (written into the spawn table); not tested in the game yet.'));
}

// ---------------------------------------------------------------- start Pikmin (DT_PresetStart row of this map)
function startCard(I) {
  const st = I.start, ed = R().start || {};
  const v = (where, c) => ((ed[where] || {})[c] || st[where][c] || [0, 0, 0]);
  const put = (where, c, i, n) => { const s0 = JSON.parse(JSON.stringify(R().start || {})); const w = (s0[where] ||= {}); const cur = (w[c] || st[where][c] || [0, 0, 0]).slice(); cur[i] = Math.max(0, n | 0); w[c] = cur; setRule('start', s0); };
  const cols = Object.keys(st.follow).filter((c) => c !== 'Bean');
  const rows = cols.map((c) => h('div', { class: 'row' + (((ed.follow || {})[c] || (ed.onion || {})[c]) ? ' changed' : '') },
    h('label', {}, V1().pikminPic(c === 'Photon' ? 'Photon' : c) ? h('img', { src: V1().pikminPic(c), style: { width: '16px', verticalAlign: 'middle' } }) : null, ' ' + (CNAME[c] || (c === 'Photon' ? 'Glow' : c))),
    ...['follow', 'onion'].map((w) => h('input', { type: 'number', min: 0, value: v(w, c)[0] + v(w, c)[1] + v(w, c)[2], title: (w === 'follow' ? 'with you' : 'in the Onion') + ' (leaf ' + v(w, c)[0] + ', bud ' + v(w, c)[1] + ', flower ' + v(w, c)[2] + ')', style: { width: '64px' },
      onchange: (e) => { put(w, c, 0, +e.target.value); put(w, c, 1, 0); put(w, c, 2, 0); } }))));
  return card(section('Pikmin at the start'),
    h('div', { class: 'row muted small' }, h('label', {}, ''), h('span', { style: { width: '64px' } }, 'with you'), h('span', { style: { width: '64px' } }, 'in Onion')), ...rows,
    h('div', { class: 'row' }, h('label', {}, 'Pikmin limit'), h('input', { type: 'number', min: 1, value: ed.max ?? st.max, style: { width: '70px' }, onchange: (e) => { const s0 = { ...(R().start || {}) }; s0.max = +e.target.value; setRule('start', s0); } })),
    ed.follow || ed.onion || ed.max != null ? button('game values', () => { setRule('start', null); rer(); }, 'mini') : null,
    hint('From the game\'s start preset "' + st.row + '" (a changed number is a leaf Pikmin).' + (I.startShared && I.startShared.length ? ' The game shares this preset with ' + I.startShared.length + ' other map(s) (' + I.startShared.slice(0, 6).join(', ') + (I.startShared.length > 6 ? ' …' : '') + '): they start the same way while your mod is on.' : '')));
}

// ---------------------------------------------------------------- sky drops (GActorSpawner) and numbered gates (GTriggerDoor) for When/then
const SPAWNER = '/Game/Carrot4/Placeables/Gimmicks/ActorSpawner/GActorSpawner.GActorSpawner_C';
const TRIG_SP = [['carry', 'Pikmin carry something past it', ['Triggered by carrying']], ['captain', 'the Captain walks near', ['Triggered by the Captain']],
  ['pikmin', 'Pikmin walk near', ['Triggered by Pikmin']], ['any', 'anyone comes near (Captain, Pikmin, carrying)', ['Triggered by the Captain', 'Triggered by Pikmin', 'Triggered by Captain + Pikmin', 'Triggered by carrying']]];
async function paramsOf(e) {
  return fetch('/api/project/' + encodeURIComponent(S.name) + '/params', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e }) }).then((r) => r.json());
}
export async function newSkyDrop() {
  const C = window.P4.C, sel = (S.selection || []).map((id) => S.project.entities.find((x) => x.id === id)).filter(Boolean);
  const t = C.vp.controls.target, at = sel.length === 1 ? sel[0].pos.slice() : [t.x, -t.y, C.ents.groundZ(t.x, -t.y)];
  const list = (S.catalog || []).filter((c) => ['Enemy', 'Treasure', 'Object'].includes(c.category) && /^\/Game\//.test(c.cls || '')).sort((a, b) => (a.category + a.name).localeCompare(b.category + b.name));
  let what = (list.find((c) => /GWaterOtakara/.test(c.cls)) || list[0] || {}).cls, trig = 'carry', r = 4, hgt = 4.5, total = 1, once = 1, every = 0.1, forever = false;
  const num = (label, v, f, step, help) => h('div', { class: 'row' }, h('label', {}, label), h('input', { type: 'number', step, value: v, style: { width: '80px' }, onchange: (e) => f(+e.target.value) }), help ? h('span', { class: 'muted small' }, help) : null);
  const body = h('div', {},
    h('div', { class: 'row' }, h('label', {}, 'What drops in'), h('select', { onchange: (e) => (what = e.target.value) }, ['Enemy', 'Treasure', 'Object'].map((cat) => h('optgroup', { label: cat }, list.filter((c) => c.category === cat).map((c) => h('option', { value: c.cls, selected: c.cls === what }, c.name || c.cls.split('.').pop())))))),
    h('div', { class: 'row' }, h('label', {}, 'When'), h('select', { onchange: (e) => (trig = e.target.value) }, TRIG_SP.map(([k, l]) => h('option', { value: k }, l)))),
    num('Within (m)', r, (v) => (r = v), 0.5, 'of ' + (sel.length === 1 ? sel[0].name : 'the middle of the view')),
    num('Falls from (m)', hgt, (v) => (hgt = v), 0.5, 'above that spot'),
    num('How many in all', total, (v) => (total = Math.max(1, v | 0)), 1), num('At once', once, (v) => (once = Math.max(1, v | 0)), 1), num('Every (s)', every, (v) => (every = Math.max(0.1, v)), 0.5),
    h('label', { class: 'small' }, h('input', { type: 'checkbox', onchange: (e) => (forever = e.target.checked) }), ' keep dropping (no total)'),
    hint('Uses the game\'s own drop-in object (Actor spawner): Hero\'s Hideaway drops a Hydro Dweevil 4.5 m above a spot when Pikmin carry a treasure past it. It is placed ' + (sel.length === 1 ? 'on ' + sel[0].name : 'in the middle of the view') + '; move it like any object.'));
  if ((await dialog('Something drops in', body, [{ label: 'Cancel', value: null }, { label: 'Add', primary: true, value: 'ok' }])) !== 'ok' || !what) return;
  const it = V1().findItem(SPAWNER);
  if (!it) { log('the drop-in object (GActorSpawner) is not in the object library', 'error'); return; }
  const e = V1().makeEntity(it, at[0], at[1]); e.pos = [at[0], at[1], at[2]]; e.name = 'Drops in: ' + ((V1().findItem(what) || {}).name || what.split('.').pop());
  const P = await paramsOf(e);
  const blk = (P.blocks || []).find((b) => b.sec === 'AI' && b.part === 'Static');
  if (!blk) { log('could not read the drop-in object\'s settings', 'error'); return; }
  const F = (label) => blk.fields.find((f) => f.label === label);
  const edits = [];
  const put = (label, value) => { const f = F(label); if (!f) { log('drop-in setting missing: ' + label, 'warn'); return; } edits.push({ sec: 'AI', part: 'Static', off: f.off, type: f.type, old: f.old, value }); };
  const on = new Set(TRIG_SP.find((x) => x[0] === trig)[2]);
  for (const k of ['Triggered by the Captain', 'Triggered by Pikmin', 'Triggered by Captain + Pikmin', 'Triggered by carrying', 'Triggered by enemy control']) put(k, on.has(k) ? 1 : 0);
  put('Trigger radius', r * 100); put('Trigger sphere radius', r * 100); put('Spawn location Z', hgt * 100);
  put('Spawn forever', forever ? 1 : 0); put('Spawn interval (s)', every); put('Max at once', once); put('Max total', forever ? 0 : total);
  put('Spawned object (class)', what);
  (e.props ||= {}).blobEdits = edits;
  e.props.skyDrop = { what, trig, r, hgt, total: forever ? null : total };
  C.ents.addEntities([e], 'add a sky drop'); setSelection([e.id]); markDirty('json'); emit('entity-edited');
  log(e.name + ' when ' + TRIG_SP.find((x) => x[0] === trig)[1] + ' (within ' + r + ' m)', 'ok'); rer();
}
export async function connectGate() {
  const sel = (S.selection || []).map((id) => S.project.entities.find((x) => x.id === id)).filter(Boolean);
  const gate = sel.find((x) => /\/GTriggerDoor\.GTriggerDoor_C$/.test(x.cls || ''));
  const foes = sel.filter((x) => x !== gate);
  if (!gate || !foes.length) { log('select a numbered gate and the enemies (or treasures) that open it (Shift-click), then press this again', 'warn'); return; }
  const list = await fetch('/api/numgate/countables').then((r) => r.json()).catch(() => []);
  const byCls = new Map(list.map((c) => [c.cls, c.cid]));
  const cids = [...new Set(foes.map((x) => byCls.get(x.cls)).filter(Boolean))];
  const skip = foes.filter((x) => !byCls.get(x.cls));
  if (!cids.length) { log('none of the selected things can be counted by a gate (they need a creature id)', 'warn'); return; }
  const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/numgate', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: gate, proj: S.project }) }).then((x) => x.json());
  if (!r || r.error) { log('gate: ' + ((r && r.error) || 'no answer'), 'error'); return; }
  const a = (gate.yaw || 0) * Math.PI / 180;
  const loc = (p) => { const dx = p[0] - gate.pos[0], dy = p[1] - gate.pos[1]; return [dx * Math.cos(a) + dy * Math.sin(a), -dx * Math.sin(a) + dy * Math.cos(a), p[2] - gate.pos[2]]; };
  const pts = foes.filter((x) => byCls.get(x.cls)).map((x) => loc(x.pos));
  const lo = [0, 1, 2].map((k) => Math.min(...pts.map((p) => p[k]))), hi = [0, 1, 2].map((k) => Math.max(...pts.map((p) => p[k])));
  const g = Object.assign({}, r.settings, { cids, loc: [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, 0].map((v) => +v.toFixed(1)), ext: [(hi[0] - lo[0]) / 2 + 150, (hi[1] - lo[1]) / 2 + 150, Math.max(150, (hi[2] - lo[2]) / 2 + 100)].map((v) => +v.toFixed(1)), rot: [0, 0, 0, 1], scale: [1, 1, 1] });
  gate.props ||= {}; gate.props.numGate = g; gate.props.gateFoes = foes.map((x) => x.id);
  // the gate counts by KIND inside its box: other creatures of those kinds standing in the box count too
  const want = new Set(cids.map((c) => c.toUpperCase())), chosen = new Set(foes.map((x) => x.id));
  const box = { centre: null };
  const extra = S.project.entities.filter((x) => !chosen.has(x.id) && want.has((byCls.get(x.cls) || '').toUpperCase())).filter((x) => { const p = loc(x.pos); return Math.abs(p[0] - g.loc[0]) <= g.ext[0] && Math.abs(p[1] - g.loc[1]) <= g.ext[1]; });
  markDirty('json'); emit('entity-edited'); window.P4.connections && (await import('./connections.js')).refreshConnections();
  log(gate.name + ' now opens when these are defeated: ' + foes.length + ' (' + cids.join(', ') + '); its counting box was fitted around them' + (skip.length ? '; left out (no creature id): ' + skip.map((x) => x.name).join(', ') : ''), 'ok');
  if (extra.length) log('note: ' + extra.length + ' other ' + (extra.length === 1 ? 'creature' : 'creatures') + ' of the same kind stand inside its box and count too: ' + extra.slice(0, 4).map((x) => x.name).join(', '), 'warn');
  rer();
}

// ---------------------------------------------------------------- Sage Leaf trial (DT_ExtraCaveThemeTable row of this floor)
let COUNTABLE = null, SPEAKERS = null;
function trialCard(I, noGoal) {
  const T = I.trial, ed = R().trial || {};
  const goal = noGoal ? T.goal : (ed.goal || T.goal), cids = ed.cids || T.cids, med = { ...T.medals, ...(ed.medals || {}) };
  const put = (k, v) => { const t = JSON.parse(JSON.stringify(R().trial || {})); if (v == null) delete t[k]; else t[k] = v; setRule('trial', Object.keys(t).length ? t : null); rer(); };
  if (!COUNTABLE) fetch('/api/numgate/countables').then((r) => r.json()).then((L) => { COUNTABLE = L; rer(); }).catch(() => {});
  if (!SPEAKERS) get('/api/messages/vocab').then((v) => { SPEAKERS = v.speakers; rer(); }).catch(() => { SPEAKERS = []; });
  // who says the intro (user 2026-11-19: "the level entrance triggered a sage leaf sentence instead of the programmed one"): the Sage Leaf unless picked
  const introBy = h('select', { title: 'who says it (picture in the intro window)', onchange: (e) => put('outlineBy', e.target.value === 'LeafHermit' ? null : e.target.value) },
    ...[{ id: 'LeafHermit', name: 'The Sage Leaf' }, ...(SPEAKERS || []).filter((x) => x.id !== 'LeafHermit')].map((x) => h('option', { value: x.id, selected: x.id === (ed.outlineBy || 'LeafHermit') }, x.name)));
  const list = COUNTABLE || [];
  const nameOf = (cid) => { const c = list.filter((x) => x.cid.toUpperCase() === String(cid).toUpperCase()).sort((a, b) => a.cls.length - b.cls.length)[0]; const it = c && V1().findItem(c.cls); return (it && it.name) || cid; };
  const enemyGoal = goal === 'GenseiDead', needList = ['GenseiDead', 'ActorCollect', 'GoalOtakara'].includes(goal);
  const inLevel = () => {
    const byCls = new Map(list.map((c) => [c.cls, c]));
    const found = [...new Set(S.project.entities.map((x) => byCls.get(x.cls)).filter((c) => c && (enemyGoal ? c.category === 'Enemy' : c.category !== 'Enemy')).map((c) => c.cid))];
    if (!found.length) { log('nothing of that kind is placed in your level yet', 'warn'); return; }
    put('cids', found); log('the list is now what your level has: ' + found.map(nameOf).join(', '), 'ok');
  };
  const add1 = h('select', { onchange: (e) => { const v = e.target.value; if (v && !cids.includes(v)) put('cids', [...cids, v]); } }, h('option', { value: '' }, '+ add…'),
    ...['Enemy', 'Treasure'].map((cat) => h('optgroup', { label: cat === 'Enemy' ? 'Creatures' : 'Treasures' }, ...list.filter((c) => c.category === cat).map((c) => ({ c, n: (V1().findItem(c.cls) || {}).name || c.cid })).sort((a, b) => a.n.localeCompare(b.n)).map(({ c, n }) => h('option', { value: c.cid }, n)))));
  const medal = (k, label, cls) => h('div', { class: 'row' }, h('span', { class: 'medal ' + cls }, label), h('input', { type: 'number', min: 0, step: 5, value: med[k] ?? 0, style: { width: '70px' },
    onchange: (e) => put('medals', { ...(ed.medals || {}), [k]: +e.target.value }) }), h('span', { class: 'muted small' }, 's left (game: ' + (T.medals[k] ?? '?') + ')'));
  return card(section(noGoal ? 'What counts and the medals' : 'Trial goal'),
    noGoal ? null : h('div', { class: 'chips' }, Object.entries(T.goals).map(([k, l]) => chip(l, goal === k, () => put('goal', k === T.goal ? null : k)))),
    needList ? h('div', {}, h('div', { class: 'muted small' }, enemyGoal ? 'Defeat all of:' : 'Counts:'),
      h('div', { class: 'chips' }, ...cids.map((c, i) => h('span', { class: 'chip active', title: c }, nameOf(c) + ' ', h('a', { href: '#', onclick: (ev) => { ev.preventDefault(); put('cids', cids.filter((_, j) => j !== i)); } }, '✕')))),
      h('div', { class: 'row' }, add1, button('Use what my level has', inLevel, 'mini'))) : null,
    !needList ? h('div', { class: 'row' }, h('label', {}, 'Goal radius (cm)'), h('input', { type: 'number', min: 50, step: 10, value: ed.radius ?? T.radius, style: { width: '80px' }, onchange: (e) => put('radius', +e.target.value) })) : null,
    h('div', { class: 'row' }, h('label', {}, 'Challenge name'), h('input', { type: 'text', value: ed.title || '', placeholder: 'the level\'s own name', style: { flex: '1' }, onchange: (e) => put('title', e.target.value.trim() || null) })),
    h('div', { class: 'row', style: { alignItems: 'flex-start' } }, h('label', {}, 'Said before the start'), h('textarea', { rows: 2, placeholder: 'The Sage Leaf explains the task (a short text is made for you)', style: { flex: '1', resize: 'vertical' },
      onchange: (e) => put('outline', e.target.value.trim() || null) }, ed.outline || '')),
    h('div', { class: 'row' }, h('label', {}, 'Who says it'), introBy),
    hint('Shown when the player enters the level, before the timer starts. Your Messages tab cards are separate: they show when their "When" happens.'),
    h('div', { class: 'muted small', style: { marginTop: '6px' } }, 'Medals: time left on the clock when you finish'),
    medal('Platinum', 'Platinum', 'gold'), medal('Gold', 'Gold', 'gold'), medal('Silver', 'Silver', 'silver'), medal('Copper', 'Bronze', 'bronze'),
    !(med.Platinum >= med.Gold && med.Gold >= med.Silver && med.Silver >= med.Copper) ? h('div', { class: 'lvl-warn' }, 'Platinum should need the most time left, then gold, silver, bronze.') : null,
    hint('Game row ' + T.key + '. The goal and list are what the game checks; the time limit is above.'));
}

// ---------------------------------------------------------------- Dandori Challenge: the goal (treasure hunt = medals by points; Sage Leaf goals = medals by time left)
const GOALS = [['Treasure', 'Treasure hunt (points)'], ['GenseiDead', 'Defeat all of these'], ['ActorCollect', 'Collect all of these'], ['GoalOtakara', 'Bring these treasures to the goal'],
  ['GoalShizai', 'Bring the building materials to the goal'], ['GoalGate', 'Reach the goal']];
function challengeCard(I) {
  const g = effGoal(I), KI = I.kindInfo || {};
  const pickGoal = (k) => {                 // back to the level's own challenge = no change; anything else = a challenge with that goal
    if (ownKind(I) === 'challenge' && k === ownGoal(I)) { setRule('goal', null); setRule('kind', null); } else { setRule('kind', 'challenge'); setRule('goal', k); }
    rer();
  };
  const head = card(section('Dandori Challenge goal'), h('div', { class: 'chips' }, GOALS.map(([k, l]) => chip(l, g === k, () => pickGoal(k)))),
    hint(g === 'Treasure' ? 'Bring back as much treasure as you can before time runs out; medals by points.' : 'Done when the goal is reached; medals by the time left on the clock (the Sage Leaf rules).'));
  if (g === 'Treasure') return h('div', {}, head, medalCard({ medals: { key: KI.level + '_P', ...(KI.medals || I.medals || {}) } }));
  const T = Object.assign({ key: KI.scene, goals: Object.fromEntries(GOALS.slice(1)) }, KI.trial || I.trial || {});
  return h('div', {}, head, trialCard(Object.assign({}, I, { trial: Object.assign({}, T, { goal: g }) }), true));
}

// ---------------------------------------------------------------- the spawn point's own panel (2026-12-05)
// user: "make that maybe editable on the specific object itself? Also when I spawn an extra spawn point add it to the table and a removed spawn
// point get also removed from the table. When I add a spawn point give it the first possible number"
const KIND_WORD = { Gensei: 'creature', Otakara: 'treasure', Candy: 'mystery ball', Star: 'star', SPBomb: 'bomb', Pellet: 'pellet', Spotcap: 'Spotcap', 'Happy nut': 'nut' };
export const isSpawnPoint = (e) => POP.test((e && e.cls) || '');
export function spawnPanel(e) {
  const box = h('div', { class: 'spawnpanel' }, section('What it spawns'), h('div', { class: 'muted' }, 'reading the battle\'s spawn table…'));
  const slot = slotOf();
  if (!isBattleSlot(slot)) { box.replaceChildren(section('What it spawns'), hint('Spawn points only work in a Dandori Battle arena.')); return box; }
  const fill = async () => {
    let I = cache.slot === slot && cache.info;
    if (!I) { try { I = await loadInfo(slot); cache = { slot, info: I, points: null }; } catch (err) { box.replaceChildren(section('What it spawns'), hint('Could not read the spawn table: ' + err.message)); return; } }
    const me = (I.points || []).find((p) => p.id === e.id);
    if (!me) { box.replaceChildren(section('What it spawns'), hint('Reading this spawn point…')); return; }
    const g = me.group == null ? null : +me.group, k = me.kind;
    const same = (I.points || []).filter((p) => p.kind === k && +p.group === g);
    const rows = (I.spawns || []).filter((s) => !s.dropped && s.kind === k && s.groups.map(Number).includes(g));
    const head = h('div', { class: 'hint keep' }, 'A ' + (KIND_WORD[k] || 'spawn') + ' spawn point, group ' + g + (same.length > 1 ? ' (' + same.length + ' points share this group: they all follow these rules)' : '') + '. Change what it is and its group under Parameters.');
    if (!['Gensei', 'Otakara'].includes(k)) {
      box.replaceChildren(section('What it spawns'), head, h('div', { class: 'hint keep' }, (rows.length ? rows.length + ' spawn time' + (rows.length === 1 ? '' : 's') + ' in a list that ' : 'A list that ') + 'all six battle arenas share: change it in the Rules tab (a change there changes every battle).'),
        h('div', { class: 'row' }, button('Open the Rules tab', () => window.P4.showRight && window.P4.showRight('Rules'), 'mini')));
      return;
    }
    const kids = [section('What it spawns'), head];
    if (!rows.length) kids.push(h('div', { class: 'lvl-warn' }, 'Nothing spawns here yet: group ' + g + ' has no rule.'), h('div', { class: 'row' }, button('Give it a rule', () => {
      const L = (R().spawnGroups ||= []); if (!L.some(([a, b]) => a === k && +b === g)) L.push([k, g]); markDirty('json'); stale(); }, 'mini primary')));
    rows.forEach((s, i) => kids.push(h('div', { class: 'spawnrule' }, rows.length > 1 ? h('div', { class: 'muted small' }, 'Rule ' + (i + 1) + ' of ' + rows.length + (s.added ? ' (new)' : '')) : null, ...spawnFields(s))));
    box.replaceChildren(...kids);
  };
  fill();
  shownPanel = { box, fill };
  return box;
}
let shownPanel = null;                 // the spawn point panel on screen: filled again when the spawn rules change
on('spawn-rules-changed', () => { if (shownPanel && shownPanel.box.isConnected) shownPanel.fill(); else shownPanel = null; });

// a new spawn point (placed, pasted, duplicated) gets the first free group number of its kind, so it has its own rule in the table
let seenPop = null;
on('entities-changed', () => {
  if (!S.project || !isBattleSlot(slotOf())) return;
  const pops = (S.project.entities || []).filter((e) => POP.test(e.cls || ''));
  if (!seenPop || seenPop.project !== S.project) { seenPop = { project: S.project, ids: new Set(pops.map((e) => e.id)) }; return; }
  const fresh = pops.filter((e) => !seenPop.ids.has(e.id));
  fresh.forEach((e) => seenPop.ids.add(e.id));
  if (fresh.length) setTimeout(() => numberNew(fresh), 200);
});
async function numberNew(list) {
  const slot = slotOf();
  let I; try { I = await loadInfo(slot); } catch (err) { return; }
  const pts = I.points || [];
  for (const e of list) {
    const me = pts.find((p) => p.id === e.id);
    if (!me || !['Gensei', 'Otakara'].includes(me.kind)) continue;      // mystery balls, stars, bombs: they join the shared list's group
    const used = new Set([...pts.filter((p) => p.kind === me.kind && p.id !== e.id).map((p) => +p.group), ...(I.spawns || []).filter((s) => s.kind === me.kind).flatMap((s) => s.groups.map(Number))]);
    let g = 0; while (used.has(g)) g++;
    if (+me.group === g) continue;
    const d = await fetch('/api/project/' + encodeURIComponent(S.name) + '/params', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ entity: e }) }).then((r) => r.json()).catch(() => null);
    const b = d && (d.blocks || []).find((x) => (x.fields || []).some((f) => f.label === 'Group id'));
    const f = b && b.fields.find((x) => x.label === 'Group id');
    if (!f) continue;
    e.props ||= {};
    e.props.blobEdits = (e.props.blobEdits || []).filter((x) => !(x.sec === b.sec && x.part === b.part && +x.off === f.off));
    e.props.blobEdits.push({ sec: b.sec, part: b.part, off: f.off, type: f.type, old: f.old, value: g, blen: b.size });
    me.group = g; pts.forEach((p) => { if (p.id === e.id) p.group = g; });
    log('new ' + (KIND_WORD[me.kind] || 'spawn') + ' spawn point: group ' + g + ' (its own rule in the spawn table; change it on the spawn point)', 'ok');
  }
  markDirty('json'); emit('entity-edited');
}
