// Pikmin settings (user 2026-10-19: "an extra pikmin screen where i can change settings like speed, strength, throw height, immunities, hazard death
// time, stun, rock throw, and all the other stuff that a pikmin can do"). Plain names over the game's own values; the edits are the same project.dataEdits
// the expert Game data tab writes (one place, both screens agree). Values the game does not store show "game default": typing one adds it to that type only.
import { S, markDirty } from './state.js';
import { api } from './api.js';
import { h, log, section } from './util.js';
import { openWorkspace } from './workspace.js';

const PIKMIN_TABLE = 'Carrot4/Core/GActor/DT_PikminProperty';
const PIC = { GPikminRed: 'Red', GPikminYellow: 'Yellow', GPikminBlue: 'Blue', GPikminPurple: 'Purple', GPikminWhite: 'White', GPikminRock: 'Rock', GPikminWing: 'Wing', GPikminIce: 'Ice', GPikminPhoton: 'Photon' };
// the game's field -> [plain name, unit / hint]
const MAIN = {
  AttackPower: ['Attack strength', 'damage per hit'], DokuPower: ['Poison strength', 'when eaten (White)'],
  CarryPower: ['Carry strength', 'counts as this many Pikmin'], Weight: ['Weight', 'when it is carried itself'],
  WorkPower: ['Work strength', 'pushing, building bridges and walls'], DigPower: ['Dig strength', 'digging up treasure'],
  ThrowHeight: ['Throw height', 'cm'], CarrySpeedFactor: ['Carry speed', '× normal'], PickSpeedFactor: ['Pluck speed', '× normal'],
  WallMoveSpeedRate: ['Climbing speed', '× walking speed'], ColdTime: ['Cold: seconds until frozen', 's in freezing places'],
  NoColdTime: ['Cold: safe seconds after warming up', 's'], FloatingTimeInWater: ['Water: seconds afloat before drowning', 's (if not water-proof)'],
  ShibireFlickGetupTime: ['Stun: seconds to get up', 's after a shock / flick'], FlashbangRate: ['Flash stun', '× (Flash Pikmin light)'],
};
const RESIST = { bFireResist: ['', 'Fire'], bWaterResist: ['', 'Water'], bDenkiResist: ['', 'Electricity'], bDokuResist: ['', 'Poison'], bFreezeResist: ['', 'Freezing'], bShibireThunderResist: ['', 'Shock stun'], bInkResist: ['', 'Ink'] };
const SPEED = { LeafSpeed: 'Walking speed (leaf)', BudSpeed: 'Walking speed (bud)', FlowerSpeed: 'Walking speed (flower)', DopeSpeed: 'Walking speed (spicy spray)' };
const SPECIAL = { GPikminRed: ['RedParameter', 'Fire'], GPikminPurple: ['PurpleParameter', 'Ground pound'], GPikminRock: ['RockParameter', 'Rock throw'],
  GPikminIce: ['IceParameter', 'Ice'], GPikminPhoton: ['PhotonParameter', 'Glow'] };
const nice = (n) => n.replace(/^b/, '').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/Mag\b/, 'strength').replace(/XY\b/, 'sideways').replace(/\bZ\b/, 'up').toLowerCase().replace(/^./, (c) => c.toUpperCase());

const same = (a, b) => a.asset === b.asset && (a.export || '') === (b.export || '') && (a.row || '') === (b.row || '') && a.prop === b.prop;
const edits = () => (S.project.dataEdits ||= []);
const findEdit = (k) => edits().find((e) => same(e, k));
function setEdit(key, value, vanilla, extra) {
  S.project.dataEdits = edits().filter((e) => !same(e, key));
  if (value !== null && (vanilla === null || vanilla === undefined || value !== vanilla)) S.project.dataEdits.push({ ...key, ...extra, value, was: vanilla ?? null });
  markDirty('json');
}
function numRow(label, hint, f, key, extra) {
  const cur = findEdit(key), van = f.value;
  const inp = h('input', { type: 'number', step: 'any', value: cur ? cur.value : (van ?? ''), placeholder: 'default', style: { width: '110px' } });
  const row = h('div', { class: 'pk-row' + (cur ? ' changed' : ''), title: 'game name: ' + (f.path || f.prop) + (van === null || van === undefined ? ' (not stored: the game uses its built-in default)' : ' · game: ' + van) },
    h('div', { class: 'pk-l' }, h('b', {}, label), h('div', { class: 'muted small' }, hint)), inp,
    h('span', { class: 'pk-reset', title: 'back to the game value', onclick: () => { setEdit(key, null, van, extra); inp.value = van ?? ''; row.classList.remove('changed'); } }, '↺'));
  inp.addEventListener('change', () => {
    if (inp.value === '') { setEdit(key, null, van, extra); row.classList.remove('changed'); return; }
    let v = parseFloat(inp.value); if (f.type === 'Int') v = Math.round(v);
    setEdit(key, v, van, extra); row.classList.toggle('changed', !!findEdit(key));
  });
  return row;
}

let cur = 'GPikminRed';
export async function pikminWindow() {
  if (!S.project) { log('open a map first', 'warn'); return; }
  const list = await api.gdPikmin();
  const det = {};
  openWorkspace('Pikmin', { sub: 'what each Pikmin type can do', list: (listEl, body) => {
    const draw = () => listEl.replaceChildren(...list.map((p) => h('div', { class: 'item pk-item' + (p.id === cur ? ' sel' : '') + (edits().some((e) => e.asset === p.asset) ? ' edited' : ''), onclick: () => { cur = p.id; draw(); show(body, p); } },
      PIC[p.id] ? h('img', { src: '/api/icon/' + p.id + '.png', class: 'pk-pic' }) : h('span', { class: 'pk-pic' }, '•'), p.label)));
    draw();
    show(body, list.find((p) => p.id === cur) || list[0]);
  } });
  async function show(body, p) {
    body.replaceChildren(h('div', { class: 'muted' }, 'loading…'));
    const d = det[p.id] || (det[p.id] = await api.gdPikminDetail(p.id));
    const key = (f) => ({ asset: d.asset, export: d.export, prop: f.path });
    const extra = (f) => ({ type: f.kind, ...(f.enumName ? { enum: f.enumName } : {}) });
    // immunities as big toggles
    const chips = h('div', { class: 'pk-chips' }, ...d.resist.filter((f) => RESIST[f.path]).map((f) => {
      const k = key(f), c = findEdit(k), on = c ? !!c.value : !!f.value;
      const chip = h('span', { class: 'pk-chip' + (on ? ' on' : '') + (c ? ' changed' : ''), title: 'game: ' + (f.value === null ? 'built-in default' : f.value ? 'immune' : 'not immune') },
        RESIST[f.path][0] + ' ' + RESIST[f.path][1]);
      chip.onclick = () => { const now = !chip.classList.contains('on'); setEdit(k, now, f.value, extra(f)); chip.classList.toggle('on', now); chip.classList.toggle('changed', !!findEdit(k)); };
      return chip;
    }));
    const speeds = Object.entries(d.speeds.rows).flatMap(([rn, vals]) => Object.entries(SPEED).filter(([k]) => typeof vals[k] === 'number')
      .map(([k, label]) => numRow(label, 'cm/s', { path: 'DT_PikminProperty ' + rn + '.' + k, value: vals[k], type: 'Float' }, { asset: PIKMIN_TABLE, row: rn, prop: k }, {})));
    const HAZ = ['ColdTime', 'NoColdTime', 'FloatingTimeInWater', 'ShibireFlickGetupTime', 'FlashbangRate'];
    const row = (f) => numRow(MAIN[f.name][0], MAIN[f.name][1], f, key(f), extra(f));
    const main = d.main.filter((f) => MAIN[f.name] && !HAZ.includes(f.name)).map(row), haz = d.main.filter((f) => MAIN[f.name] && HAZ.includes(f.name)).map(row);
    const sp = SPECIAL[p.id];
    const special = sp ? d.advanced.filter((f) => f.group === sp[0] && f.type !== 'Bool').map((f) => numRow(nice(f.name), sp[1], f, key(f), extra(f))) : [];
    body.replaceChildren(
      h('div', { class: 'qhead' }, PIC[p.id] ? h('img', { src: '/api/icon/' + p.id + '.png', class: 'pk-big' }) : null, h('div', {}, h('div', { class: 'insname' }, p.label + ' Pikmin'),
        h('div', { class: 'muted' }, 'Changes go into your mod. ↺ = back to the game value. Empty = the game\'s built-in default.'))),
      Object.assign(section('Immune to'), { title: 'click to switch' }), chips,
      section('Speed'), ...speeds,
      section('Strength, throw and work'), ...main,
      section('Hazards and stun'), ...haz,
      special.length ? section('Special: ' + sp[1]) : null, ...special,
      h('div', { class: 'hint' }, 'Every value here is GAME-untested until you try it. The expert view (Game ▸ Pikmin, data tables, save) shows the same values with the game\'s own names plus ' + d.advanced.length + ' more.'));
  }
}
