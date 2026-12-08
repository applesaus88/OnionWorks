// Dialogue window (rewritten 2026-11-16, user: "Make an easier way to edit dialogue ... easier to understand instead of the complicated way pikmin does
// it"): the game's lines as speech bubbles grouped into conversations; who talks and how they look are dropdowns; each box (page) of a line is edited
// on its own; one search box finds a line in ALL of the game's dialogue; "My changes" lists every line you changed. The game's control tags
// (speaker picture, gestures, pauses, colours, voice) stay in the line untouched - only the words are edited. English US + UK.
import { S, markDirty } from './state.js';
import { h, log } from './util.js';
import { openWorkspace } from './workspace.js';

const get = (u) => fetch(u).then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
const split = (t) => t.split(/(\[[^\]]*\])/).filter((x) => x !== '');
const isTag = (x) => /^\[.*\]$/.test(x);
const PAGE = '[System:PageBreak ]';
const HIDE = /UE:Meta|Npc:Icon|Npc:Motion|LookAt|ResetMotion|DemoCamera/;
const TAGNAME = { 'etc:Wait': 'pause', 'System:Color': 'colour', 'Npc:EmphasisStart': 'loud', 'Npc:EmphasisEnd': 'end loud', 'Replace:ReplaceName': 'name', 'PictureFont:IconData': 'button',
  'Carrot:LocalizeLanguage': 'word', 'Carrot:DogName': "Oatchi's name", 'Carrot:PartnerName': "partner's name" };
let LABELS = {}, SPEAK = {}, MOODS = [], cur = null, mode = 'table', query = '';
const T = () => (S.project.texts ||= []);
const ov = (table, key) => T().find((t) => t.table === table && t.key === key);
function setText(table, key, orig, nt) {
  S.project.texts = T().filter((t) => !(t.table === table && t.key === key));
  if (nt !== orig) S.project.texts.push({ table, key, text: nt });
  markDirty('json');
}

export async function dialogueWindow(table) {
  if (!S.project) { log('open a project first', 'warn'); return; }
  const sp = await get('/api/dialogue/speakers'); LABELS = Object.fromEntries(sp.map((x) => [x.table, x.label]));
  try { const v = await get('/api/messages/vocab'); SPEAK = Object.fromEntries(v.speakers.map((x) => [x.id, x.name])); MOODS = v.moods; } catch (e) { /* names stay ids */ }
  openWorkspace('Dialogue & texts', { sub: 'what everyone says · English (US + UK)', list: (listEl, body) => {
    const draw = () => {
      const groups = [...new Set(sp.map((x) => x.group))];
      const search = h('input', { type: 'search', placeholder: 'find a line in all dialogue… (Enter)', value: query, style: { width: '100%', boxSizing: 'border-box', marginBottom: '6px' },
        onkeydown: (e) => { if (e.key === 'Enter') { query = e.target.value.trim(); mode = 'search'; draw(); show(body); } } });
      listEl.replaceChildren(search,
        h('div', { class: 'item' + (mode === 'changes' ? ' sel' : ''), onclick: () => { mode = 'changes'; draw(); show(body); } }, h('b', {}, 'My changes'), h('span', { class: 'sub' }, T().length + ' line' + (T().length === 1 ? '' : 's'))),
        ...groups.map((g) => h('div', {}, h('div', { class: 'subsec' }, g), h('div', { class: 'ws-items' }, sp.filter((x) => x.group === g).map((x) => h('div', {
          class: 'item' + (mode === 'table' && cur === x.table ? ' sel' : '') + (T().some((t) => t.table === x.table) ? ' edited' : ''), onclick: () => { cur = x.table; mode = 'table'; draw(); show(body); } }, x.label, x.label !== x.table ? h('span', { class: 'sub' }, x.table) : null))))));
    };
    draw();
    if (table) { cur = table; mode = 'table'; draw(); show(body); }
  } });
}

// a conversation = the lines whose keys differ only in their last number (..._Intro_00, ..._Intro_01)
const convOf = (key) => key.replace(/(_P?\d+)+$/, '');
const nice = (k) => k.replace(/^[A-Z]{2}\d{3}_/, '').replace(/_/g, ' ');

async function show(body) {
  body.replaceChildren(h('div', { class: 'muted' }, 'loading…'));
  let lines, title, sub;
  if (mode === 'search') {
    lines = await get('/api/dialogue/search?q=' + encodeURIComponent(query)).catch(() => []);
    title = 'Lines with "' + query + '"'; sub = lines.length + (lines.length >= 400 ? '+' : '') + ' found';
  } else if (mode === 'changes') {
    const byT = {};
    for (const t of T()) (byT[t.table] ||= []).push(t.key);
    lines = [];
    for (const [tb, keys] of Object.entries(byT)) {
      const all = await get('/api/dialogue/lines?table=' + encodeURIComponent(tb)).catch(() => []);
      for (const k of keys) { const l = all.find((x) => x.key === k); lines.push({ table: tb, key: k, text: l ? l.text : '' }); }
    }
    title = 'My changes'; sub = lines.length + ' line(s) you changed';
  } else {
    lines = (await get('/api/dialogue/lines?table=' + encodeURIComponent(cur))).map((l) => ({ ...l, table: cur }));
    title = LABELS[cur] || cur; sub = lines.length + ' lines';
  }
  const list = h('div', { class: 'dlg-list' });
  const groups = [];
  for (const l of lines.slice(0, 600)) { const c = l.table + ' · ' + convOf(l.key); const g = groups.find((x) => x.c === c); if (g) g.lines.push(l); else groups.push({ c, lines: [l] }); }
  list.replaceChildren(...groups.map((g) => h('div', { class: 'dlg-conv' }, h('div', { class: 'dlg-conv-title' }, (mode !== 'table' ? (LABELS[g.lines[0].table] || g.lines[0].table) + ' · ' : '') + nice(convOf(g.lines[0].key))),
    ...g.lines.map((l) => bubble(l)))));
  if (!lines.length) list.append(h('div', { class: 'muted' }, mode === 'search' ? 'Nothing found. Try fewer or other words.' : 'Nothing here yet.'));
  body.replaceChildren(h('div', { class: 'qhead' }, h('div', {}, h('div', { class: 'insname' }, title), h('div', { class: 'muted' }, sub))),
    h('div', { class: 'hint' }, 'Click the words and type. Who talks and how they look are the dropdowns. Grey chips (pause, colour, name …) are the game\'s own effects: they stay where they are.'), list);
}

function bubble(l) {
  const o = ov(l.table, l.key);
  let full = o ? o.text : l.text;
  const chara = (full.match(/chara="([^"]+)"/) || [])[1];
  const root = h('div', { class: 'dlg-line' + (o ? ' changed' : '') });
  const warn = h('span', { class: 'dlg-warn' });
  const pages = () => full.split(PAGE);
  const fit = () => {                                 // the game's box: 2 lines of about 44 letters (the longest game line has 48)
    const vis = pages().map((p) => p.replace(/\[[^\]]*\]/g, '').split('\n'));
    const maxL = /^Wave/.test(l.table) ? 2 : 3;      // radio messages (Wave*): 2 lines a box; talking windows: 3 (the game's own lines, measured)
    warn.textContent = vis.some((p) => p.some((x) => x.length > 48)) ? 'a line is longer than the box (48 letters)' : vis.some((p) => p.length > maxL) ? 'a box has more than ' + maxL + ' lines' : '';
  };
  const commit = (nt) => { full = nt; setText(l.table, l.key, l.text, nt); root.classList.toggle('changed', nt !== l.text); fit(); };
  const setPage = (i, np) => { const p = pages(); p[i] = np; commit(p.join(PAGE)); };
  const who = chara ? h('select', { class: 'dlg-who', title: 'who talks', onchange: (e) => commit(full.replace(/chara="[^"]+"/g, 'chara="' + e.target.value + '"')) },
    ...[...new Set([chara, ...Object.keys(SPEAK)])].map((c) => h('option', { value: c, selected: c === chara }, SPEAK[c] || c))) : h('span', { class: 'muted small' }, 'no speaker picture');
  const boxes = pages().map((p, i) => {
    const mood = (p.match(/Npc:Motion name="([^"]+)"/) || [])[1] || '';
    const moodSel = MOODS.length && chara ? h('select', { class: 'dlg-mood', title: 'how they look in this box', onchange: (e) => {
      const v = e.target.value; let np = p.replace(/\[Npc:Motion name="[^"]*"\/\]/, '');
      if (v) { const m = np.match(/^((?:\[(?:Npc:Icon|UE:Meta)[^\]]*\])*)/); np = (m ? m[1] : '') + '[Npc:Motion name="' + v + '"/]' + np.slice(m ? m[1].length : 0); }
      setPage(i, np); } }, ...[...new Set([mood, ...MOODS.map((x) => x.id)])].map((v) => h('option', { value: v, selected: v === mood }, (MOODS.find((x) => x.id === v) || {}).name || v || 'normal'))) : null;
    const parts = split(p);
    const ed = h('div', { class: 'dtext' }, parts.map((x, k) => isTag(x) ? (HIDE.test(x) ? null : h('span', { class: 'dtag', title: x }, TAGNAME[x.replace(/^\[|[\s/\]].*$/g, '')] || x.replace(/^\[|\]$/g, '').split(' ')[0]))
      : h('span', { class: 'drun', contentEditable: 'true', spellcheck: true, onblur: (ev) => { if (ev.target.innerText === x) return; const np = parts.slice(); np[k] = ev.target.innerText; setPage(i, np.join('')); } }, x)));
    return h('div', { class: 'dlg-box' }, h('div', { class: 'row' }, h('span', { class: 'muted small' }, pages().length > 1 ? 'box ' + (i + 1) + ' / ' + pages().length : ''), h('span', { class: 'grow' }), moodSel), ed);
  });
  fit();
  root.append(h('div', { class: 'row dlg-head' }, who, h('span', { class: 'grow' }), warn,
    o ? h('span', { class: 'freset', title: 'back to the game text', onclick: () => { S.project.texts = T().filter((t) => t !== ov(l.table, l.key)); markDirty('json'); root.replaceWith(bubble(l)); } }, '↺ game text') : null,
    h('span', { class: 'muted small', title: l.table + ' · ' + l.key }, ' ' + l.key.slice(-12))), ...boxes);
  return root;
}

// a line with its tags kept: visible runs are editable, tags shown as chips. onChange(newFullText)   (used by the quest editor)
export function taggedEditor(full, onChange) {
  const parts = split(full);
  return h('div', { class: 'dtext tagged' }, parts.map((p, i) => isTag(p) ? (/UE:Meta|Npc:Icon|LookAt|ResetMotion|DemoCamera/.test(p) ? null : h('span', { class: 'dtag', title: p }, p.replace(/^\[|\]$/g, '').split(' ')[0]))
    : h('span', { class: 'drun', contentEditable: 'true', onblur: (ev) => { if (ev.target.textContent === parts[i]) return; parts[i] = ev.target.textContent; onChange(parts.join('')); } }, p)));
}
