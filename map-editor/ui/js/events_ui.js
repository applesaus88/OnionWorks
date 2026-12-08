// Events window: every quest event number in plain words - which quest sends it (start / end) and what happens where (objects appear,
// disappear, wake up, go to sleep). User 2026-10-19: "events are hard to follow since they have just a number".
import { S } from './state.js';
import { h, log, button, section } from './util.js';
import { openWorkspace } from './workspace.js';

let EVENTS = null, cur = null, q = '';
export async function eventsData() {
  if (!EVENTS) EVENTS = await fetch('/api/events').then((r) => r.json()).catch(() => []);
  return Array.isArray(EVENTS) ? EVENTS : [];
}
export async function eventText(n) {
  const e = (await eventsData()).find((x) => x.number === +n);
  return e ? e.text : 'Event ' + n + ': nothing in the game sends or uses it';
}

export async function eventsWindow(n) {
  if (!S.project) { log('open a project first', 'warn'); return; }
  const L = await eventsData();
  openWorkspace('Events', { sub: L.length + ' event numbers · what each one does', list: (listEl, body) => {
    const draw = () => {
      const f = q.toLowerCase();
      listEl.replaceChildren(h('input', { type: 'search', placeholder: 'search number, quest or object…', value: q, oninput: (ev) => { q = ev.target.value; draw(); } }),
        h('div', { class: 'ws-items' }, L.filter((e) => !f || (e.text + ' ' + e.number).toLowerCase().includes(f)).map((e) => h('div', { class: 'item' + (cur === e.number ? ' sel' : ''), onclick: () => { cur = e.number; draw(); show(body, e); } },
          h('b', {}, 'Event ' + e.number), h('span', { class: 'sub' }, (e.setBy[0] ? e.setBy[0].title : 'the game') + ' → ' + e.users.length + ' object' + (e.users.length === 1 ? '' : 's'))))));
    };
    draw();
    const pre = L.find((e) => e.number === +n);
    if (pre) { cur = pre.number; draw(); show(body, pre); }
  } });
}

function show(body, e) {
  const byMap = {};
  e.users.forEach((u) => (byMap[u.mapName] ||= []).push(u));
  body.replaceChildren(
    h('div', { class: 'qhead' }, h('div', {}, h('div', { class: 'insname' }, 'Event ' + e.number), h('div', { class: 'muted' }, e.text))),
    h('div', { class: 'qgrid' },
      h('div', { class: 'qsec' }, section('Sent by'),
        ...(e.setBy.length ? e.setBy.map((s) => h('div', { class: 'item', onclick: () => window.P4.questsWindow(s.key), title: 'open the quest' }, h('b', {}, s.title), h('span', { class: 'sub' }, 'when it ' + (s.when === 'waits for it' ? 'waits for it' : s.when) + ' ›'))) : [h('div', { class: 'hint' }, 'No quest sends it: the game itself does (a story step, time of day or a cutscene).')]),
        h('div', { class: 'hint' }, 'A quest sends the event when it starts or ends (Quests window ▸ "When it starts" / "When it ends": GeneratorCondition + this number).')),
      h('div', { class: 'qsec' }, section('What happens'),
        ...(Object.keys(byMap).length ? Object.entries(byMap).map(([m, us]) => h('div', {}, h('div', { class: 'subsec' }, m),
          ...us.map((u) => h('div', { class: 'item' }, h('span', {}, u.name), h('span', { class: 'sub' }, u.how))))) : [h('div', { class: 'hint' }, 'No object in the maps reacts to it (quests may still wait for it).')]),
        h('div', { class: 'hint' }, 'Objects react with their conditions (inspector ▸ conditions: QuestEvent + this number).'))));
}
