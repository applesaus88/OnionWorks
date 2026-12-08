// Enemies from installed mods (user 2026-10-19): they appear in the object library ("from mod X") and their basic stats can be changed here.
// The stats live in the mod's own copy of the enemy table; the build starts from that copy and numbers the hack above the mod. The mod's model, sounds
// and code are untouched: the mod stays enabled in Ryujinx.
import { S, emit, markDirty, pushUndo } from './state.js';
import { h, log, section } from './util.js';
import { LIB } from './v1.js';

const NICE = { MaxLife: 'Life', PlayerDamage: 'Damage to the Captain', OtherDamage: 'Damage to others', CarryWeightMin: 'Pikmin needed to carry', CarryWeightMax: 'Most carriers',
  Poko: 'Value (Pokos)', Kira: 'Sparklium', CarryIncPikmins: 'Extra carriers', VsScore: 'Dandori Battle score', DropStationPieceNum: 'Pieces it drops',
  BombHit: 'Bomb damage ×', PoisonHit: 'Poison (White) damage ×', PurpleDirectHit: 'Purple hit damage', FreezeHit: 'Freeze build-up', StoneDamage: 'Rock Pikmin damage',
  ThunderStopTime: 'Stunned by electricity (s)', CrushStopTime: 'Stunned by a crush (s)', FlashbangRate: 'Flash stun ×' };
const MAIN = ['MaxLife', 'PlayerDamage', 'OtherDamage', 'CarryWeightMin', 'CarryWeightMax', 'Poko', 'Kira'];
export let MODITEMS = [];

// add the mods' placeable objects that the library does not have yet (Apex creatures are there already, with their models)
export async function loadModItems() {
  try {
    const list = await fetch('/api/mod-items').then((r) => r.json());
    if (!Array.isArray(list)) return;
    MODITEMS = list;
    let n = 0;
    for (const m of list) {
      const have = LIB.byCls.get(m.cls);
      if (have) { have.fromMod = m.mod; continue; }
      if (!m.host) continue;                                   // nothing to place it from
      const it = { cls: m.cls, short: m.short, name: m.name, category: m.category, group: m.category === 'Enemy' ? 'Enemies' : 'Custom', color: '#39d98a', glyph: 'M',
        mesh: null, model: null, icon: null, requires: m.mod, fromMod: m.mod, count: 0, maps: [], desc: 'From the installed mod "' + m.mod + '". Keep that mod enabled in ' + ((window.P4 && window.P4.S.info && window.P4.S.info.install && window.P4.S.info.install.kind === 'emulator') ? window.P4.S.info.install.name : 'the emulator') + ' (its model, sounds and behaviour are in it).' };
      LIB.items.push(it); LIB.byCls.set(m.cls, it); n++;
    }
    if (n) { log(n + (n === 1 ? ' object' : ' objects') + ' from your installed mods added to the library'); emit('library-loaded'); }
  } catch (e) { /* no mods */ }
}

// inspector: the basic stats of an enemy from a mod
export function modStatsPanel(e) {
  const m = MODITEMS.find((x) => x.cls === e.cls);
  if (!m || !m.statsRow) return null;
  const root = h('div', { class: 'modstats' }, section('Stats (enemy from mod ' + m.mod + ')'), h('div', { class: 'muted' }, 'loading…'));
  fetch('/api/mod-enemy/stats?cls=' + encodeURIComponent(e.cls)).then((r) => r.json()).then((st) => {
    if (!st || st.error) { root.replaceChildren(); return; }
    const key = (prop) => ({ asset: st.asset, row: st.row, prop });
    const edits = () => (S.project.dataEdits ||= []);
    const find = (k) => edits().find((x) => x.asset === k.asset && x.row === k.row && x.prop === k.prop);
    const row = (prop) => {
      const van = st.values[prop], k = key(prop), cur = find(k);
      const inp = h('input', { type: 'number', step: 'any', value: cur ? cur.value : van, style: { width: '100px' } });
      const el = h('div', { class: 'pk-row' + (cur ? ' changed' : '') }, h('div', { class: 'pk-l' }, h('b', {}, NICE[prop] || prop), h('div', { class: 'muted small' }, 'mod: ' + van)), inp,
        h('span', { class: 'pk-reset', title: 'back to the mod value', onclick: () => set(van) }, '↺'));
      const set = (v) => {
        const before = JSON.stringify(edits());
        S.project.dataEdits = edits().filter((x) => !(x.asset === k.asset && x.row === k.row && x.prop === k.prop));
        if (v !== van) S.project.dataEdits.push({ ...k, value: v, was: van, type: st.types[prop] || 'FloatProperty' });
        const after = JSON.stringify(S.project.dataEdits);
        pushUndo({ label: m.name + ' ' + (NICE[prop] || prop), undo: () => { S.project.dataEdits = JSON.parse(before); markDirty('json'); }, redo: () => { S.project.dataEdits = JSON.parse(after); markDirty('json'); } });
        inp.value = v; el.classList.toggle('changed', v !== van); markDirty('json');
      };
      inp.addEventListener('change', () => { let v = parseFloat(inp.value); if (!isFinite(v)) v = van; if (/Int/.test(st.types[prop] || '')) v = Math.round(v); set(v); });
      return el;
    };
    const nums = Object.keys(st.values).filter((p) => typeof st.values[p] === 'number');
    root.replaceChildren(section('Stats of ' + st.name + ' (from mod ' + st.mod + ')'),
      ...MAIN.filter((p) => nums.includes(p)).map(row),
      h('details', {}, h('summary', {}, 'More (' + (nums.length - MAIN.filter((p) => nums.includes(p)).length) + ')'), ...nums.filter((p) => !MAIN.includes(p)).map(row)),
      blueprintRows(e, m),
      h('div', { class: 'hint' }, 'Changes every ' + st.name + ' (it is one row of the mod\'s enemy table). Your mod is built on top of mod ' + st.mod + ' - keep it enabled in ' + ((window.P4 && window.P4.S.info && window.P4.S.info.install && window.P4.S.info.install.kind === 'emulator') ? window.P4.S.info.install.name : 'the emulator') + '; its behaviour (code) stays as it is.'));
  }).catch(() => root.replaceChildren());
  return root;
}

// values inside the mod's own class file (J5): life, movement, AI numbers - written into a copy of that file, loaded above the mod
const BP_NICE = { MaxLife: 'Life (its own part)', Life: 'Life it starts with', HappyNumHitCounts: 'Hits Oatchi needs', 'CarrotMoveParameter · MaxSpeed': 'Top speed', 'CarrotMoveParameter · FlyHeight': 'Flying height (cm)',
  'CarrotMoveParameter · EscapeMoveSpeed': 'Speed when it runs away', 'CarrotMoveParameter · CausionParameter · MaxSpeed': 'Speed when alert' };
function blueprintRows(e, m) {
  const box = h('details', {}, h('summary', {}, 'From its blueprint (loading…)'));
  fetch('/api/mod-enemy/blueprint?cls=' + encodeURIComponent(e.cls)).then((r) => r.json()).then((list) => {
    if (!Array.isArray(list) || !list.length) { box.remove(); return; }
    const edits = () => (S.project.modClassEdits ||= []);
    const same = (x, f) => x.cls === e.cls && x.export === f.export && x.path.join('.') === f.path.join('.');
    const row = (f) => {
      const cur = edits().find((x) => same(x, f)), bool = f.type === 'BoolProperty';
      const inp = bool ? h('input', { type: 'checkbox', checked: !!(cur ? cur.value : f.value) }) : h('input', { type: 'number', step: 'any', value: cur ? cur.value : +(+f.value).toFixed(4), style: { width: '90px' } });
      const el = h('div', { class: 'pk-row' + (cur ? ' changed' : ''), title: f.export + ' · ' + f.label }, h('div', { class: 'pk-l' }, h('b', {}, BP_NICE[f.label] || f.label.split(' · ').pop()), h('div', { class: 'muted small' }, (f.label.includes(' · ') ? f.label.split(' · ').slice(0, -1).join(' · ').replace('Parameter', '') + ' · ' : '') + 'mod: ' + (bool ? (f.value ? 'on' : 'off') : +(+f.value).toFixed(3)))), inp);
      inp.addEventListener('change', () => {
        let v = bool ? inp.checked : parseFloat(inp.value); if (!bool && !isFinite(v)) v = f.value; if (f.type === 'IntProperty') v = Math.round(v);
        const before = JSON.stringify(edits());
        S.project.modClassEdits = edits().filter((x) => !same(x, f));
        if (v !== f.value) S.project.modClassEdits.push({ cls: e.cls, export: f.export, path: f.path, value: v });
        const after = JSON.stringify(S.project.modClassEdits);
        pushUndo({ label: m.name + ' ' + (BP_NICE[f.label] || f.label), undo: () => { S.project.modClassEdits = JSON.parse(before); markDirty('json'); }, redo: () => { S.project.modClassEdits = JSON.parse(after); markDirty('json'); } });
        el.classList.toggle('changed', v !== f.value); markDirty('json');
      });
      return el;
    };
    const first = list.filter((f) => BP_NICE[f.label]), rest = list.filter((f) => !BP_NICE[f.label]);
    box.replaceChildren(h('summary', {}, 'From its blueprint (' + list.length + ': life, speed, AI)'), ...first.map(row), h('details', {}, h('summary', {}, 'All ' + rest.length + ' other values'), ...rest.map(row)));
  }).catch(() => box.remove());
  return box;
}
