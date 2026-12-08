// "Can it be played?" (user 2026-11-30: "make the check ... intuitive. So players can easily see how it works but dont talk down to them"):
// the same eight lines every time, each a light (green / orange / red / grey = only information) with one sentence and a Show / Fix button.
// It uses the editor's own checks: the way out (v1 realWayOut), the carry simulation (/api/carry), the link check (/api/project/<n>/logiccheck),
// the open edge and gates that can be walked around (quickshapes), and the ground under every object (entities.groundZ).
import { S, emit, setSelection } from './state.js';
import { h, button, log } from './util.js';
import { api } from './api.js';
import * as TM from './treasuremarks.js';

let C = null, V1 = null;
export function initPlayCheck(ctx, v1) { C = ctx; V1 = v1; }

const EXIT = /\/G(DungeonExit|DownPortal|ExtraCavePortal|MadoriRuins|Pod|PodCamp\w*|OnyonCamp\w*)\./;
const TREASURE = (e) => e.kind === 'game' && (e.category === 'Treasure' || /\/GOta[A-Z]/.test(e.cls || ''));
// which Pikmin a hazard asks for (only to tell; the check does not count Pikmin)
const NEEDS = [[/\/G(Hiba|FireFloor\w*|Burning)\./, 'Red', 'fire'], [/\/G(HibaDenki|VarGateDenki\w*|ElecMushi)\./, 'Yellow', 'electricity'],
  [/\/G(HibaWater|WaterBox\w*)\./, 'Blue', 'water'], [/\/G(HibaPoison|Sticky\w*Poison\w*|PoisonKomush\w*)\./, 'White', 'poison'],
  [/\/G(HibaIce|VarGateIce\w*)\./, 'Ice', 'ice'], [/\/GHibaBubble\./, 'Blue', 'bubbles']];
const battleMap = () => { const P = S.project || {}; return /(^|\/)(Madori\/Ddb\/|DDB_)/.test((P.slot && P.slot.map) || P.baseMap || ''); };   // a Dandori Battle arena
const own = () => S.project && !(V1 && V1.isEditMap && V1.isEditMap());
const nameOf = (e) => e.name || (e.cls || '').split('.').pop().replace(/_C$/, '');
const pick = (ids) => { if (!ids.length) return; setSelection(ids.slice(0, 50)); if (C.focusSelection) C.focusSelection(); else if (C.ents && C.ents.focusSelected) C.ents.focusSelected(); };

export async function runPlayCheck() {
  const P = S.project; if (!P) return null;
  const E = P.entities || [], rows = [];
  const row = (key, title, state, text, actions = []) => rows.push({ key, title, state, text, actions });
  // 1 where the Captain starts
  if (own()) {
    const st = E.filter((e) => e.marker === 'player_start');
    if (!st.length) row('start', 'Start', 'bad', 'There is no Captain start yet.', [['Place one', () => placeOne('marker:player_start')]]);
    else if (st.length > 1) row('start', 'Start', 'warn', st.length + ' Captain starts: the game uses only one.', [['Show them', () => pick(st.map((e) => e.id))]]);
    else row('start', 'Start', 'ok', 'OK', [['Show', () => pick([st[0].id])]]);
  } else row('start', 'Start', 'ok', 'The game\'s own');
  // 2 a way out / home (ship, cave exit, landing spots)
  const outs = E.filter((e) => EXIT.test(e.cls || ''));
  if (outs.length || !own()) row('home', 'Way back', 'ok', outs.length ? nameOf(outs[0]).replace(/ \(.*\)$/, '') + (outs.length > 1 ? ' + ' + (outs.length - 1) + ' more' : '') : 'The game\'s own', outs.length ? [['Show', () => pick([outs[0].id])]] : []);
  else row('home', 'Way back', 'bad', 'No ship, cave exit or base: the level cannot be left (and treasures have nowhere to go).', [['Place a base', () => V1.addBase()]]);
  // 3 can every treasure be carried home? (not in a Dandori Battle: user 2026-12-05 "Treasure ... should never be checked in the dandori battles")
  const tr = E.filter(TREASURE);
  // user 2026-12-08 ("The no treasures check should also check if enemies hold a treasure"): treasures in drop lists / contents count too
  let held = [];
  if (!battleMap()) { try { await C.saveProject(); held = await TM.fetchHolders(); } catch (err) { held = []; } }
  const showHeld = ['Show them', async () => { await TM.setShown(true); pick(held.map((x) => x.id)); }];
  if (battleMap()) { /* battles: treasures go to either team's Onion, nothing to check */ }
  else if (!tr.length && held.length) row('treasure', 'Treasures', 'ok', held.length + ' held by enemies or objects', [showHeld]);
  else if (!tr.length) row('treasure', 'Treasures', 'warn', 'No treasures yet.', [['Pick one', () => { V1.setLibGroup('Treasures'); if (C.showLeft) C.showLeft('Objects'); }]]);
  else {
    try {
      await C.saveProject();
      const r = await api.carry({ project: S.name, agent: P.settings && P.settings.agent, params: P.settings && P.settings.agentParams });
      S.carry = r; if (C.ents.buildRoutes) C.ents.buildRoutes();
      const bad = (r.results || []).filter((x) => !x.reachable);
      if (!r.goals) row('treasure', 'Treasures', 'bad', tr.length + ' treasure' + (tr.length > 1 ? 's' : '') + ', but nowhere to carry them to (no Onion or ship).', [['Place a base', () => V1.addBase()]]);
      else if (bad.length) row('treasure', 'Treasures', 'bad', bad.length + ' of ' + (r.results || []).length + ' cannot be carried home: the way is blocked or too narrow.', [['Show ' + (bad.length > 1 ? 'them' : 'it'), () => pick(bad.map((b) => b.id))]]);
      else row('treasure', 'Treasures', 'ok', (r.results || []).length + ' can be carried home' + (held.length ? ', ' + held.length + ' more held by enemies or objects' : ''), held.length ? [showHeld] : []);
    } catch (err) { row('treasure', 'Treasures', 'skip', 'Could not check the way home: ' + err.message); }
  }
  // 4 which Pikmin the hazards ask for
  const need = new Map();
  for (const e of E) for (const [rx, type, what] of NEEDS) if (rx.test(e.cls || '')) { if (!need.has(type)) need.set(type, new Set()); need.get(type).add(what); }
  row('pikmin', 'Pikmin types', 'info', need.size ? 'Needed here: ' + [...need].map(([t, w]) => t + ' (' + [...w].join(', ') + ')').join(', ') + '.' : 'Any Pikmin will do: nothing here needs a special type.');
  // 5 nothing floating in the air or sunk into the ground
  // every object against the Pikmin floor (the game map's navmesh) + the height the game gives its kind over it (2026-12-02: "do the place on navmesh
  // for every object in the game"); the Captain start too
  const off = [];
  for (const e of E) {
    if (!e.pos || !(e.marker === 'player_start' || (C.ents.followsGround && C.ents.followsGround(e)))) continue;
    if (/WallFlexible/.test(e.cls || '')) continue;                       // climbing walls: never on the ground (user 2026-12-07: no ground check for them)
    const o = e.props && e.props._source && e.props._orig;                // the game's own object where the game put it: right by definition (ledges, half in a burrow ...)
    if (o && o.pos && Math.hypot(e.pos[0] - o.pos[0], e.pos[1] - o.pos[1], e.pos[2] - o.pos[2]) < 0.5) continue;
    const want = C.ents.standZ ? C.ents.standZ(e) : C.ents.groundZ(e.pos[0], e.pos[1], e.pos[2]);
    if (want == null || !isFinite(want)) continue;
    if (Math.abs(e.pos[2] - want) > 25) off.push(e);
  }
  if (off.length) row('ground', 'On the ground', 'warn', off.length + ' object' + (off.length > 1 ? 's are' : ' is') + ' not on the Pikmin floor (floating or sunk).', [['Show', () => pick(off.map((e) => e.id))], ['Put them on the Pikmin floor', () => { setSelection(off.map((e) => e.id)); C.ents.dropToGround(); log(off.length + ' object(s) put on the Pikmin floor', 'ok'); }]]);
  else row('ground', 'On the ground', 'ok', 'OK');
  // 6 the edge of your own map
  if (own() && C.edgeOpen) {
    const eo = C.edgeOpen();
    if (eo && eo.open) row('edge', 'Edges', 'warn', 'About ' + eo.metres + ' m of the edge can be walked off.', [['Put a wall around', () => C.wallAroundMap()]]);
    else row('edge', 'Edges', 'ok', 'OK');
  }
  // (the 'Gates and walls' row was removed 2026-12-05 at the user's request: "remove the gates and walls check everywhere")
  // 8 buttons, gates, tunnels ... that need a partner
  try {
    const r = await fetch('/api/project/' + encodeURIComponent(S.name) + '/logiccheck', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ proj: P }) }).then((x) => x.json());
    const probs = (Array.isArray(r) ? r : []).filter((m) => m.level === 'error' || m.level === 'warn');
    if (probs.length) {
      const { fixProblem, FIX_LABEL } = await import('./connections.js');
      const m = probs[0];
      row('links', 'Connections', probs.some((x) => x.level === 'error') ? 'bad' : 'warn', m.text + (probs.length > 1 ? ' (+' + (probs.length - 1) + ' more below)' : ''),
        [m.entity ? ['Show', () => fixProblem({ entity: m.entity, fix: 'select' })] : null, m.fix && m.fix !== 'select' ? [FIX_LABEL[m.fix] || 'Fix it', () => fixProblem(m)] : null].filter(Boolean));
    } else row('links', 'Connections', 'ok', 'OK');
  } catch (err) { row('links', 'Connections', 'skip', 'Could not check: ' + err.message); }
  const todo = rows.filter((r) => r.state === 'bad' || r.state === 'warn').length;
  S.playcheck = { at: Date.now(), name: S.name, todo, bad: rows.filter((r) => r.state === 'bad').length, rows };
  emit('playcheck', S.playcheck);
  return S.playcheck;
}
function placeOne(cls) {
  const it = V1.findItem(cls); if (!it) return;
  S.placeClass = cls; emit('place-class', it); C.setTool('place'); S.placeOnce = true;
  log('click on the ground to place the ' + it.name + ' (Esc = stop)', 'ok');
}

const DOT = { ok: '#3fb950', warn: '#e3a008', bad: '#f85149', info: '#58a6ff', skip: '#888' };
export function headline(pc) {
  if (!pc) return { text: 'Not checked yet', state: 'skip' };
  if (!pc.todo) return { text: 'Ready to play', state: 'ok' };
  return { text: pc.todo + (pc.todo === 1 ? ' thing to fix' : ' things to fix'), state: pc.bad ? 'bad' : 'warn' };
}
export function rowsView(pc, compact = false) {
  return h('div', { class: 'pc-rows' }, ...pc.rows.filter((r) => !compact || r.state !== 'ok').map((r) => h('div', { class: 'pc-row pc-' + r.state },
    h('span', { class: 'pc-dot', style: { background: DOT[r.state] } }),
    h('div', { class: 'pc-body' }, h('b', {}, r.title), h('span', {}, ' ' + r.text),
      r.actions.length ? h('div', { class: 'pc-acts' }, ...r.actions.map(([l, fn]) => button(l, () => { document.querySelectorAll('#dialogs .dialog-back').forEach((d) => d.remove()); fn(); }, 'mini' + (r.state === 'ok' ? '' : ' primary')))) : null))));
}
// the Check tab's top: the headline, the eight lines, Check again
export function playCheckPanel() {
  const box = h('div', { class: 'pc-panel' });
  const draw = (pc, busy) => {
    const hd = headline(pc);
    box.replaceChildren(h('div', { class: 'pc-head pc-' + hd.state }, h('span', { class: 'pc-dot big', style: { background: DOT[hd.state] } }), h('b', {}, busy ? 'Checking your level…' : hd.text),
      busy ? null : button(pc ? 'Check again' : 'Check my level', go, 'mini' + (pc ? '' : ' primary'))), pc ? rowsView(pc) : h('div', { class: 'hint' }, 'Eight quick checks: start, way back, treasures, Pikmin types, ground, edges, gates, connections.'));
  };
  const go = async () => { draw(S.playcheck && S.playcheck.name === S.name ? S.playcheck : null, true); try { draw(await runPlayCheck()); } catch (err) { log('check failed: ' + err.message, 'error'); draw(null); } };
  draw(S.playcheck && S.playcheck.name === S.name ? S.playcheck : null);
  if (!(S.playcheck && S.playcheck.name === S.name)) go();
  return box;
}
// the small light in the top bar: click = the Check tab
export function statusPill(showCheck) {
  const pc = S.playcheck && S.playcheck.name === S.name ? S.playcheck : null, hd = headline(pc);
  return h('button', { class: 'tbtn pc-pill', id: 'pc-pill', title: 'Can your level be played? Click to see the eight checks (Check tab).', onclick: () => showCheck() },
    h('span', { class: 'pc-dot', style: { background: DOT[hd.state] } }), ' ' + (pc ? hd.text : 'Check level'));
}
