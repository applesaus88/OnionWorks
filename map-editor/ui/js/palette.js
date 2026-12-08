// ⌘K palette: one search box for everything (objects to place, quests, creatures, caves, maps, dialogue, commands).
import { S } from './state.js';
import { h } from './util.js';
import * as V1 from './v1.js';

let cache = null;
async function sources() {
  if (cache) return cache;
  const j = (u) => fetch(u).then((r) => r.json()).catch(() => []);
  const [quests, creatures, caves, speakers, nights] = await Promise.all([j('/api/quests'), j('/api/enemies'), j('/api/caves'), j('/api/dialogue/speakers'), j('/api/night')]);
  cache = { quests: Array.isArray(quests) ? quests : [], creatures: Array.isArray(creatures) ? creatures : [], caves: Array.isArray(caves) ? caves : [], speakers: Array.isArray(speakers) ? speakers : [], nights: Array.isArray(nights) ? nights : [] };
  return cache;
}
export async function openPalette(commands) {
  const src = await sources();
  const P = window.P4;
  const all = [
    ...commands.map((c) => ({ kind: 'Command', label: c.label, run: c.run })),
    ...V1.LIB.items.map((it) => ({ kind: 'Place', label: it.name, sub: it.group, pic: it, run: () => { S.placeClass = it.cls; P.setTool('place'); } })),
    ...src.creatures.map((c) => ({ kind: c.kind || 'Enemy', label: c.name, sub: 'settings', pic: c, run: () => P.enemiesWindow(c.cls) })),
    ...src.quests.map((q) => ({ kind: 'Quest', label: q.title || q.key, sub: q.key, run: () => P.questsWindow(q.key) })),
    ...src.caves.map((c) => ({ kind: 'Cave', label: c.name, sub: c.id, run: () => P.cavesWindow(c.id) })),
    ...src.nights.map((a) => ({ kind: 'Night', label: a.name + ' at night', sub: a.patterns.length + ' night patterns', run: () => P.nightWindow(a.map) })),
    ...S.maps.filter((m) => ['area', 'cave', 'ddb', 'special'].includes(m.kind)).map((m) => ({ kind: 'Edit map', label: V1.mapName(m.id), sub: m.id.split('/').pop(), run: () => V1.openGameMapDialog(m.id) })),
    ...src.speakers.map((s) => ({ kind: 'Dialogue', label: s.label, sub: s.table, run: () => P.dialogueWindow(s.table) })),
  ];
  const back = h('div', { class: 'dialog-back pal-back' });
  let sel = 0, shown = [];
  const list = h('div', { class: 'pal-list' });
  const close = () => back.remove();
  const go = (it) => { close(); it.run(); };
  const draw = (q) => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    shown = (words.length ? all.filter((it) => words.every((w) => (it.label + ' ' + (it.sub || '') + ' ' + it.kind).toLowerCase().includes(w))) : all.filter((it) => it.kind === 'Command')).slice(0, 60);
    sel = Math.min(sel, Math.max(0, shown.length - 1));
    list.replaceChildren(...shown.map((it, i) => h('div', { class: 'pal-item' + (i === sel ? ' sel' : ''), onmousedown: (e) => { e.preventDefault(); go(it); } },
      it.pic ? V1.picture(it.pic, 22) : h('span', { class: 'pal-dot' }), h('span', {}, it.label), h('span', { class: 'sub' }, it.sub || ''), h('span', { class: 'pal-kind' }, it.kind))));
  };
  const inp = h('input', { type: 'search', placeholder: 'Search everything: objects, quests, enemies, Pikmin, treasures, caves, maps, dialogue, commands…', oninput: (e) => { sel = 0; draw(e.target.value); },
    onkeydown: (e) => {
      if (e.key === 'Escape') close();
      else if (e.key === 'ArrowDown') { sel = Math.min(sel + 1, shown.length - 1); draw(inp.value); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { sel = Math.max(sel - 1, 0); draw(inp.value); e.preventDefault(); }
      else if (e.key === 'Enter' && shown[sel]) go(shown[sel]);
    } });
  back.append(h('div', { class: 'pal' }, inp, list));
  back.addEventListener('mousedown', (e) => { if (e.target === back) close(); });
  document.body.append(back);
  draw(''); inp.focus();
}
