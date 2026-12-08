// Hover card + right-click menu in the 3D view (user 2026-10-19: "a lot of QOL are missing ... easy to use for a regular human").
// Hover an object: a small card with its picture, name and what it does. Right-click (without dragging): the things you can do with it.
import { S, setSelection, entityById } from './state.js';
import { h, log } from './util.js';
import { focusEntity } from './panels_left.js';
import * as VU from './volumes_ui.js';

let C = null, V1 = null;
const describeCache = new Map();
export async function describe(cls) {
  if (!cls) return null;
  if (!describeCache.has(cls)) describeCache.set(cls, fetch('/api/describe?cls=' + encodeURIComponent(cls)).then((r) => r.json()).catch(() => null));
  return describeCache.get(cls);
}

function closeMenu() { document.querySelectorAll('.qmenu').forEach((m) => m.remove()); }

export function initQuickMenu(ctx, v1) {
  C = ctx; V1 = v1;
  const el = C.vp.renderer.domElement;
  const card = h('div', { class: 'hovercard' }); card.style.display = 'none'; document.body.append(card);
  let last = 0, shownId = null, timer = 0;
  const hide = () => { card.style.display = 'none'; shownId = null; };
  el.addEventListener('pointermove', (e) => {
    if (e.buttons || !S.project || document.querySelector('.qmenu') || S.tool === 'waypoint') { hide(); return; }     // Pikmin paths mode: only paths react
    const now = performance.now(); if (now - last < 90) return; last = now;
    const id = C.ents.entityAt(e);
    if (!id) {
      // S151 a box (water, sound ...): a card too, after a longer rest and only with nothing selected (big sound boxes cover whole maps)
      const vid = S.tool === 'select' && !S.selection.length ? VU.volumeAt(e) : null;
      if (!vid) { hide(); clearTimeout(timer); return; }
      card.style.left = Math.min(e.clientX + 16, innerWidth - 300) + 'px'; card.style.top = Math.min(e.clientY + 16, innerHeight - 120) + 'px';
      if (shownId === 'box:' + vid) return;
      hide(); clearTimeout(timer);
      timer = setTimeout(() => {
        const v = S.project.volumes.find((q) => q.id === vid); if (!v) return;
        const info = VU.VOL_INFO[v.type] || ['Box', '']; shownId = 'box:' + vid;
        card.replaceChildren(h('span', { class: 'hc-glyph' }, '▣'), h('div', {}, h('b', {}, VU.volName(v)), h('div', { class: 'muted' }, 'box · ' + v.size.map((q) => (q / 100).toFixed(1)).join(' x ') + ' m'),
          info[1] ? h('div', { class: 'hc-help' }, info[1]) : null, h('div', { class: 'hc-keys' }, 'click: move / turn / size · right-click: more')));
        card.style.display = '';
      }, 700);
      return;
    }
    card.style.left = Math.min(e.clientX + 16, innerWidth - 300) + 'px'; card.style.top = Math.min(e.clientY + 16, innerHeight - 120) + 'px';
    if (id === shownId) return;
    clearTimeout(timer);
    timer = setTimeout(async () => {                                  // a short pause first: no flicker while the mouse travels
      const en = entityById(id); if (!en) return;
      shownId = id;
      const it = V1.libItem(en.cls), url = it ? V1.iconUrl(it) : null;
      const d = en.cls ? await describe(en.cls) : null;
      if (shownId !== id) return;
      const where = en.props && en.props._source ? 'from the game' : en.kind === 'marker' ? 'marker' : 'yours';
      card.replaceChildren(
        url ? h('img', { src: url, alt: '' }) : it ? V1.picture(it, 44) : h('span', { class: 'hc-glyph' }, '▫'),      // a drawn symbol is [sign, colour]: drawn, never printed as text
        h('div', {}, h('b', {}, en.name || (d && d.name) || 'object'), h('div', { class: 'muted' }, ((d && d.group) || en.category || '') + ' · ' + where),
          d && d.help ? h('div', { class: 'hc-help' }, d.help) : null,
          h('div', { class: 'hc-keys' }, 'click: select · right-click: more')));
      card.style.display = '';
    }, 250);
  });
  el.addEventListener('pointerleave', hide);

  // right-click without dragging (dragging with the right button still turns the camera)
  let down = null;
  el.addEventListener('pointerdown', (e) => { if (e.button === 2) down = { x: e.clientX, y: e.clientY }; closeMenu(); hide(); });
  el.addEventListener('pointerup', (e) => {
    if (e.button !== 2 || !down || !S.project || S.tool === 'waypoint') return;
    const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y); down = null;
    if (moved > 5) return;
    const id = C.ents.entityAt(e);
    if (id && !S.selection.includes(id)) setSelection([id]);
    openMenu(e.clientX, e.clientY, id, id ? null : VU.volumeAt(e));      // S150 a box (water, sound ...) has its own menu
  });
  addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMenu(); });
  addEventListener('mousedown', (e) => { if (!e.target.closest('.qmenu')) closeMenu(); }, true);
}

function openMenu(x, y, id, vid) {
  closeMenu();
  const en = id ? entityById(id) : null;
  const n = S.selection.length;
  const E = C.ents;
  const item = (label, run, cls = '') => h('div', { class: 'qitem ' + cls, onclick: () => { closeMenu(); run(); } }, label);
  const items = [];
  if (en) {
    items.push(h('div', { class: 'qhead' }, n > 1 ? n + ' objects' : en.name));
    items.push(item(' Look at it', () => focusEntity(en.id)));
    items.push(item('⧉  Duplicate', () => E.duplicateSelected()));
    items.push(item('⤓  Put on the ground', () => E.dropToGround()));
    if (S.terrain) items.push(item('  Flatten the ground under it', () => C.flattenUnder(S.selection.map(entityById).filter(Boolean))));
    if (S.terrain) items.push(item('  Ground meets it', () => C.groundMeets(S.selection.map(entityById).filter(Boolean))));      // W3
    if (en.group) { const gl = S.project.entities.filter((x) => x.group === en.group); items.push(item('  Select its group "' + en.group + '" (' + gl.length + ')', () => setSelection(gl.map((x) => x.id)))); }      // W2
    items.push(item('↻  Turn 90°', () => E._transformCommand(S.selection.map(entityById).filter(Boolean), (q) => { q.yaw = ((q.yaw || 0) + 90) % 360; }, 'turn 90°')));
    items.push(item(' Hide for now', () => { S.selection.forEach((i) => E.setHidden(i, true)); setSelection([]); log('hidden - right-click empty ground ▸ Show hidden objects (or Alt+H) brings it back'); }));
    items.push(item(' Lock (can not be clicked)', () => { S.selection.forEach((i) => E.locked.add(i)); setSelection([]); log('locked - right-click empty ground ▸ Unlock everything brings it back'); }));
    if (n === 1 && en.cls) items.push(item(' What is this?', () => whatIsThis(en)));
    if (en.cls) items.push(item('  Select all like this (' + V1.likeThis(en).length + ')', () => V1.selectAllLike(en)));
    if (en.kind === 'game' && en.cls) items.push(item('  Swap for another object…', () => V1.swapDialog(S.selection.map(entityById).filter(Boolean))));
    items.push(h('div', { class: 'qsep' }));
    items.push(item(' Delete', () => E.deleteSelected(), 'danger'));
  } else if (vid) {
    const v = S.project.volumes.find((q) => q.id === vid), info = VU.VOL_INFO[v.type] || [v.type, ''];
    items.push(h('div', { class: 'qhead' }, 'Box: ' + VU.volName(v)));
    items.push(item(' Move, turn or size it', () => VU.selectVolume(vid)));
    items.push(item('⧉  Copy it', () => VU.duplicateVolume(vid)));
    items.push(item('⤓  Put on the ground', () => VU.groundVolume(vid)));
    if (v.type === 'sound') items.push(item(' Hide all sound boxes', () => { C.ents.setHideSound(true); log('sound boxes and objects hidden (View > Show sound objects brings them back)'); }));
    items.push(item(' What is this?', () => log(info[0] + ': ' + info[1], 'info')));
    items.push(h('div', { class: 'qsep' }));
    items.push(item(' Delete box', () => VU.deleteVolume(vid), 'danger'));
  } else {
    items.push(h('div', { class: 'qhead' }, 'Here'));
    if (n) items.push(item(' Move the selected here', () => moveSelectedHere(x, y)));
    items.push(item(' Look from here like the Captain', () => C.vp.captainEye((a, b) => E.groundZ(a, b))));
    items.push(item(' Place an object…', () => C.setTool('place')));
    items.push(item(' Put a note here…', () => noteHere(x, y)));
    items.push(item(' Show hidden objects', () => E.showAll()));
    if (E.locked.size) items.push(item(' Unlock everything (' + E.locked.size + ')', () => { E.locked.clear(); log('everything can be clicked again', 'ok'); }));
  }
  const m = h('div', { class: 'qmenu' }, ...items);
  document.body.append(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.min(x, innerWidth - r.width - 8) + 'px'; m.style.top = Math.min(y, innerHeight - r.height - 8) + 'px';
}

// S126: an editor-only sticky note at the clicked ground
async function noteHere(x, y) {
  const p = V1.surfacePick ? V1.surfacePick({ clientX: x, clientY: y }) : null;
  if (!p) { log('no ground there', 'warn'); return; }
  const { promptBox } = await import('./util.js');
  const text = await promptBox('Put a note here', 'Note', ''); if (!text) return;
  const it = V1.MARKER_ITEMS.find((m) => m.marker === 'note'), en = V1.makeEntity(it, p[0], p[1]); en.pos[2] = p[2]; en.props.text = text;
  C.ents.addEntities([en], 'put a note'); log('note added (only in the editor, never in the game)', 'ok');
}
function moveSelectedHere(x, y) {
  const p = V1.surfacePick ? V1.surfacePick({ clientX: x, clientY: y }) : null;
  if (!p) { log('no ground there', 'warn'); return; }
  const sel = S.selection.map(entityById).filter(Boolean); if (!sel.length) return;
  const cx = sel.reduce((a, e) => a + e.pos[0], 0) / sel.length, cy = sel.reduce((a, e) => a + e.pos[1], 0) / sel.length;
  C.ents._transformCommand(sel, (e) => { e.pos[0] += p[0] - cx; e.pos[1] += p[1] - cy; const g = C.ents.groundZ(e.pos[0], e.pos[1], p[2] + 200); if (g != null && isFinite(g)) e.pos[2] = g; }, 'move here');
}

export async function whatIsThis(en) {
  const d = await describe(en.cls);
  const it = V1.libItem(en.cls), url = it ? V1.iconUrl(it) : null;
  const { dialog } = await import('./util.js');
  dialog(en.name || (d && d.name) || 'What is this?', h('div', { class: 'whatis' },
    url ? h('img', { src: url, alt: '' }) : null,
    h('div', {}, d && d.group ? h('div', { class: 'muted' }, d.group) : null, d && d.help ? h('p', {}, d.help) : null,
      d && d.note ? h('blockquote', {}, d.note, h('div', { class: 'muted small' }, '- ' + d.noteFrom + ' (from the game)')) : null)));
}
