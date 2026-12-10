// Update notice + Report a problem (user 2026-12-08: "Make the update notice and a report a problem that gives me the log zip").
// The notice: a small card at the bottom right a few seconds after the start when GitHub has a newer release; 'Later' hides that version
// until an even newer one comes out. Report a problem: one zip in Downloads (backend/support.py) + a button that shows it.
import { S } from './state.js';
import { h, dialog, log } from './util.js';

const SKIP = 'onionworks-skip-update';
const J = (u, b) => fetch(u, b ? { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(b) } : undefined).then((r) => r.json());
const DISCORD = 'https://discord.gg/B3C9xsSHeC';

export function initUpdateCheck() {
  if (new URLSearchParams(location.search).has('test')) return;      // the UI tests never get a card over their screens
  setTimeout(async () => {
    const r = await J('/api/update-check').catch(() => null);
    if (!r || !r.newer || localStorage.getItem(SKIP) === r.latest) return;
    showCard(r);
  }, 4000);
}

// how to update (user 2026-12-10, option A + the version in the folder name): unzip next to this one, bring the files along in the setup
const UPDATE_HOW = 'Unzip it next to this one. In its setup, choose this OnionWorks folder to bring your mods, maps and the unpacked game along.';

export function showCard(r) {      // (exported for the test only)
  document.getElementById('updatecard')?.remove();
  const card = h('div', { id: 'updatecard' },
    h('b', {}, (r.name || ('OnionWorks ' + r.latest)) + ' is out'),
    h('div', { class: 'muted small' }, 'You have ' + r.current),
    h('div', { class: 'muted small' }, UPDATE_HOW),
    h('div', { class: 'btns' },
      h('button', { onclick: () => { localStorage.setItem(SKIP, r.latest); card.remove(); } }, 'Later'),
      h('button', { class: 'primary', onclick: () => { window.open(r.url); card.remove(); } }, 'Download')));
  document.body.append(card);
}

export async function checkForUpdates() {
  const r = await J('/api/update-check?force=1').catch((e) => ({ error: e.message }));
  if (r.error) { await dialog('Check for updates', h('p', {}, 'Could not reach GitHub. Try again later.'), [{ label: 'OK', primary: true }]); return; }
  if (!r.newer) { await dialog('Check for updates', h('p', {}, 'You have the newest version (' + r.current + ').'), [{ label: 'OK', primary: true }]); return; }
  localStorage.removeItem(SKIP);
  const a = await dialog((r.name || 'OnionWorks ' + r.latest) + ' is out', h('div', {}, h('p', {}, 'You have ' + r.current + '.'), h('p', { class: 'muted' }, UPDATE_HOW)),
    [{ label: 'Later', value: null }, { label: 'Download', primary: true, value: 'dl' }]);
  if (a === 'dl') window.open(r.url);
}

export async function reportProblem() {
  const note = h('textarea', { rows: 5, style: { width: '100%' }, placeholder: 'What happened? What did you do just before? (optional)' });
  const a = await dialog('Report a problem', h('div', {}, note), [{ label: 'Cancel', value: null }, { label: 'Make the zip', primary: true, value: 'ok' }]);
  if (a !== 'ok') return;
  log('making the report zip …');
  const r = await J('/api/report', { note: note.value, project: S.name || null, hack: (S.hack && S.hack.name) || null }).catch((e) => ({ error: e.message }));
  if (!r || r.error) { log('could not make the report: ' + ((r && r.error) || '?'), 'error'); return; }
  log('report saved: ' + r.name, 'ok');
  const b = await dialog('Your report is ready', h('div', {},
    h('p', {}, r.name + ' is in your ' + (r.folder.split(/[\\/]/).pop() || 'Downloads') + ' folder.'),
    h('p', { class: 'muted' }, 'Post it on the Pikmin 4 Modding Discord. Your name and folders are left out of it.')),
  [{ label: 'Close', value: null }, { label: 'Open Discord', value: 'discord' }, { label: 'Show the zip', primary: true, value: 'show' }]);
  if (b === 'show') J('/api/report/show', { folder: r.folder });
  if (b === 'discord') window.open(DISCORD);
}
