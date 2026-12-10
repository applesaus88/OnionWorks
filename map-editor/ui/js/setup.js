// First-start setup (ROADMAP_V3 P2 + P6, user 2026-10-21 "make it shareable"): the editor ships without any game files, so a new user points it
// at THEIR OWN Pikmin 4 dump once; the editor unpacks it into its work folder. Shown instead of the start screen while the game data is missing,
// and from Help ▸ Setup.
import { revealHidden } from './reveal.js';
import { h, log, dialog } from './util.js';

const J = (url, body) => fetch(url, body ? { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) } : undefined)
  .then((r) => r.json()).then((x) => { if (x && x.error) throw new Error(x.error); return x; });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

export async function setupStatus() { return J('/api/setup/status').catch(() => null); }

// how to get the game files (P6): only from your own copy; no links
export function dumpHelp() {
  return h('details', { class: 'su-help' }, h('summary', {}, 'How do I get my game files?'),
    h('p', {}, 'The editor needs the files of YOUR OWN Pikmin 4, version 1.1.1 (the game with its 1.1.1 update). The editor never comes with game files and never sends them anywhere.'),
    h('b', {}, 'From your own Switch'),
    h('ol', {}, h('li', {}, 'Dump your own game card or download (with update 1.1.1) using a homebrew dump tool on your Switch.'),
      h('li', {}, 'Extract its RomFS on your computer and choose that folder in step 1.')),
    h('p', { class: 'muted' }, 'Only use a game you own. Do not share the game files or your OnionWorks folder with other people (it holds unpacked game files).'));
}

export async function setupScreen(opts = {}) {
  let st = await setupStatus();
  if (!st) { await dialog('Setup', h('div', {}, 'The editor\'s helper program is not running.')); return; }
  const game = { path: st.steps[0].ok ? st.game_paks : '', check: st.steps[0].ok ? { ok: true } : null };
  // the editor's files always go in its own folder (user 2026-12-03: "remove the option to change this because the games count on it being there")
  const root = h('div', { class: 'start su' });
  let force = false;
  const exefs = { path: '', check: null };
  const ue = { path: '', check: null };
  const apx = { path: '', check: null };          // Piook's Apex creatures mod (user 2026-11-11)

  const msg = (c) => !c ? null : h('div', { class: c.ok ? (c.warn ? 'lvl-warn' : 'lvl-ok') : 'lvl-error' },
    c.ok ? (c.warn ? '' + c.warn : '✓ ' + (c.version ? 'Pikmin 4 version ' + c.version + ' found' : c.free_gb != null ? c.free_gb + ' GB free' : 'OK')) : '✕ ' + c.problem);
  async function check(which) {
    const r = await J('/api/setup/check', { [which]: game.path }).catch((e) => ({ [which]: { ok: false, problem: e.message } }));
    game.check = r[which];
    if (which === 'game' && r.game.paks) game.paks = r.game.paks;
    draw();
  }
  async function saveExefs() {
    try { const r = await J('/api/setup/exefs', { exefs: exefs.path }); exefs.check = { ok: true }; st = (await setupStatus()) || st; log('setup: ExeFS saved: ' + r.exefs, 'ok'); }
    catch (e) { exefs.check = { ok: false, problem: e.message }; }
    draw();
  }
  // where builds go (user 2026-11-10: not only Ryujinx): Ryujinx, an emulator found here, any folder, or a Switch SD card
  async function saveInstall(kind, dir, name) {
    try {
      await J('/api/setup/install', { kind, dir, name }); log('setup: mods now go to ' + (name || kind) + ', restarting the helper program …', 'ok');
      await J('/api/setup/restart', {}).catch(() => null); await wait(1500);
      for (let i = 0; i < 40; i++) { const s = await setupStatus(); if (s) { st = s; break; } await wait(500); }
      setTimeout(() => location.reload(), 300);         // the Test buttons and menus take the new name
    } catch (e) { log(e.message, 'error'); await dialog('Setup', h('div', { class: 'lvl-error' }, e.message)); }
    draw();
  }
  async function pickInstall(kind) {
    const r = await J('/api/setup/pick', { prompt: kind === 'sdcard' ? 'Choose your Switch SD card (the drive with the atmosphere folder)' : 'Choose your mod folder' }).catch(() => ({ path: '' }));
    if (r.path) await saveInstall(kind, r.path, kind === 'sdcard' ? 'the SD card' : null);
  }
  // user 2026-12-02: ONE choice - the folder where the editor's mods end up ("make the only option choose my mod folder. And dont have ryujinx eden or
  // switch sd card"); what that folder belongs to (an emulator's mod folder, an SD card) is recognised behind the scenes (install.recognize)
  function installBox(num = '+') {
    const ins = st.install || {};
    return stepBox(num, !!ins.ok, 'Your mod folder',
      h('div', { class: ins.ok ? 'lvl-ok' : 'hint' }, ins.ok && ins.dir ? '✓ ' + ins.dir : 'Not chosen yet'),
      h('div', { class: 'row' }, h('button', { class: 'mini primary', title: 'The folder your mods go to. Each build goes in as its own folder.', onclick: () => pickInstall('folder') }, 'Choose my mod folder…')),
      h('div', { class: 'hint' }, 'The folder where the editor puts your mods. Every build goes in as its own folder.'));
  }
  async function saveUe() {
    try {
      await J('/api/setup/ue', { ue: ue.path }); ue.check = { ok: true }; log('setup: Unreal Engine folder saved, restarting the helper program …', 'ok');
      await J('/api/setup/restart', {}).catch(() => null); await wait(1500);
      for (let i = 0; i < 40; i++) { const s = await setupStatus(); if (s) { st = s; break; } await wait(500); }
    } catch (e) { ue.check = { ok: false, problem: e.message }; }
    draw();
  }
  async function saveApex(path) {
    try { const r = await J('/api/setup/apex', { apex: path }); apx.check = path ? { ok: true } : null; st = (await setupStatus()) || st; log(path ? 'setup: Apex creatures found: ' + (r.creatures || []).join(', ') : 'setup: Apex creatures mod removed', 'ok'); }
    catch (e) { apx.check = { ok: false, problem: e.message }; }
    draw();
  }
  async function pick(which) {
    if (which === 'apex') {
      const r = await J('/api/setup/pick', { prompt: "Choose Piook's Apex creatures mod (the mod folder, or a folder of mods)" }).catch(() => ({ path: '' }));
      if (r.path) { apx.path = r.path; await saveApex(r.path); }
      return;
    }
    if (which === 'ue') {
      const r = await J('/api/setup/pick', { prompt: 'Choose the Unreal Engine 4.26 folder (UE_4.26)' }).catch(() => ({ path: '' }));
      if (r.path) { ue.path = r.path; await saveUe(); }
      return;
    }
    if (which === 'exefs') {
      const r = await J('/api/setup/pick', { prompt: 'Choose your Pikmin 4 ExeFS folder (with main.npdm)' }).catch(() => ({ path: '' }));
      if (r.path) { exefs.path = r.path; await saveExefs(); }
      return;
    }
    const r = await J('/api/setup/pick', { prompt: 'Choose your Pikmin 4 game files (the extracted RomFS folder)' }).catch(() => ({ path: '' }));
    if (!r.path) return;
    game.path = r.path;
    await check(which);
  }
  const field = (which, o, ph) => h('div', { class: 'row su-row' },
    h('input', { type: 'text', class: 'su-path su-' + which, value: o.path, placeholder: ph, oninput: (e) => { o.path = e.target.value; o.check = null; }, onchange: () => (which === 'exefs' ? saveExefs() : which === 'ue' ? saveUe() : which === 'apex' ? saveApex(o.path) : check(which)) }),
    h('button', { onclick: () => pick(which) }, 'Choose…'));
  // update option A (user 2026-12-10, "Can players easily update onionworks?" - "do A"): bring the mods, maps, settings and the unpacked game of an
  // older OnionWorks into this one (moved, not unpacked again)
  const old = { folder: '', check: null, job: null };
  async function pickOld() {
    const r = await J('/api/setup/pick', { prompt: 'Choose the folder of your older OnionWorks' }).catch(() => ({ path: '' }));
    if (!r.path) return;
    old.folder = r.path; old.job = null;
    old.check = await J('/api/setup/old-check', { folder: r.path }).catch((e) => ({ ok: false, problem: e.message }));
    draw();
  }
  async function bringOld() {
    try {
      old.job = await J('/api/setup/old-start', { folder: old.folder }); draw();
      while (old.job.running) { await wait(700); old.job = await J('/api/setup/old-job'); draw(); }
      if (old.job.error) { draw(); return; }
      log('setup: brought along from ' + old.folder + ': ' + old.job.moved.join(', '), 'ok');
      await J('/api/setup/restart', {}).catch(() => null); await wait(1500);
      for (let i = 0; i < 40; i++) { const s = await setupStatus(); if (s) { st = s; break; } await wait(500); }
      if (st.steps[0].ok) { game.path = st.game_paks; game.check = { ok: true }; }
      draw();
    } catch (e) { old.job = { error: e.message }; draw(); }
  }
  function oldBox() {
    const c = old.check, jb = old.job;
    const what = c && c.ok ? [c.mods.length ? c.mods.length + (c.mods.length === 1 ? ' mod' : ' mods') : '', c.maps ? c.maps + (c.maps === 1 ? ' map' : ' maps') : '',
      c.gameFull && !c.gameHere ? 'the unpacked game (no unpacking again)' : '', c.settings ? 'your settings' : ''].filter(Boolean).join(', ') : '';
    const kids = [
      h('div', { class: 'hint' }, 'Got a new version? Bring your mods, maps, settings and the unpacked game over from your older OnionWorks folder, so there is nothing to unpack again. Your mod folder you choose again below. Close the older OnionWorks first.'),
      jb && jb.running ? h('div', {}, h('div', { class: 'su-what' }, 'Bringing your files over … ' + (jb.total ? jb.done.toLocaleString() + ' / ' + jb.total.toLocaleString() : '')),
        h('div', { class: 'progress su-bar' }, h('div', { style: { width: (jb.total ? Math.min(100, Math.round(100 * jb.done / jb.total)) : 0) + '%' } })))
        : jb && jb.finished ? h('div', {}, h('div', { class: 'lvl-ok' }, '✓ Brought over: ' + jb.moved.map((m) => ({ game: 'the unpacked game', hacks: 'mods', projects: 'maps', builds: 'built mods', release: 'finished mods', trash: 'the bin' })[m] || m).join(', ') + '.'), ...(jb.notes || []).map((n) => h('div', { class: 'lvl-warn' }, n)))
        : h('div', {}, h('button', { class: 'mini', onclick: pickOld }, 'Choose the old OnionWorks folder …'),
          c && c.ok ? h('div', {}, h('div', { class: 'lvl-ok' }, '✓ OnionWorks ' + c.version + ': ' + what),
            c.sameDrive ? null : h('div', { class: 'hint' }, 'It is on another drive: it is copied, which can take a while for the unpacked game.'),
            c.game && !c.gameFull && !c.gameHere ? h('div', { class: 'lvl-warn' }, 'Its unpacked game is not complete: it stays behind, and Set up unpacks the game again.') : null,
            c.broken && c.broken.length ? h('div', { class: 'lvl-error' }, 'Damaged, the editor can not open: ' + c.broken.join(', ') + '. They are brought over into the folder "damaged-from-update" (map-editor) so nothing is lost, but they do not show in the editor.') : null,
            h('div', { class: 'hint' }, 'Everything is checked on the way: an unpacked game that is not complete and damaged saved pictures stay behind and are made again; damaged mods and maps are put aside.'),
            c.stays && c.stays.length ? h('div', { class: 'lvl-warn' }, 'These are inside the old OnionWorks folder and stay there: ' + c.stays.join(', ') + '. Do not throw that folder away, or move them first.') : null,
            h('button', { class: 'primary', onclick: bringOld }, 'Bring them over')) : null,
          c && !c.ok ? h('div', { class: 'lvl-error' }, '✕ ' + c.problem) : null),
      jb && jb.error ? h('div', { class: 'lvl-error' }, '✕ ' + jb.error) : null];
    return st.ready && !(jb && jb.finished) ? h('details', { class: 'su-more su-old' }, h('summary', {}, 'Bring mods and maps from an older OnionWorks'), ...kids)
      : h('div', { class: 'su-step su-old' + (jb && jb.finished ? ' done' : '') }, h('div', { class: 'su-num' }, jb && jb.finished ? '✓' : '↥'),
        h('div', { class: 'su-body' }, h('b', {}, 'Updating from an older OnionWorks?'), ...kids));
  }

  const stepBox = (n, done, title, ...kids) => h('div', { class: 'su-step' + (done ? ' done' : '') }, h('div', { class: 'su-num' }, done ? '✓' : String(n)), h('div', { class: 'su-body' }, h('b', {}, title), ...kids));

  async function savePaths() {
    try {
      const r = await J('/api/setup/paths', { game: game.paks || game.path, force });
      if (!r.saved && r.warn) { force = true; game.check = { ok: true, warn: r.warn }; draw(); return; }
      log('setup: folders saved, restarting the helper program …', 'ok');
      await J('/api/setup/restart', {}).catch(() => null);
      await wait(1500);
      for (let i = 0; i < 40; i++) { const s = await setupStatus(); if (s) { st = s; break; } await wait(500); }
      draw();
    } catch (e) { log(e.message, 'error'); await dialog('Setup', h('div', { class: 'lvl-error' }, e.message)); }
  }
  async function unpack() {
    await J('/api/setup/unpack', {}).catch((e) => log(e.message, 'error'));
    while (true) {
      const s = await setupStatus(); if (!s) { await wait(2000); continue; }
      st = s; draw();
      if (!s.job.running) break;
      await wait(2000);
    }
  }

  // user 2026-11-30 ("one guided setup screen: point to your game, done"): two questions - your Pikmin 4, where you play - and ONE button that saves,
  // takes the default folder for the editor's files and unpacks; the work folder and the optional parts are folded away
  let busy = false;
  const pathsSavedNow = () => st.steps[0].ok && (!game.path || game.path === st.game_paks || game.paks === st.game_paks);
  async function oneGo() {
    if (busy) return; busy = true; draw();
    try {
      if (!pathsSavedNow()) {
        await savePaths();
        if (!pathsSavedNow()) { busy = false; draw(); return; }
      }
      busy = false;
      if (!st.ready) await unpack();
    } finally { busy = false; draw(); }
  }
  function draw() {
    const pathsSaved = pathsSavedNow();
    const j = st.job, pct = j.total ? Math.min(100, Math.round(100 * j.done / j.total)) : 0;
    const gameOk = (game.check && game.check.ok) || st.steps[0].ok;
    // 2026-12-02: no ExeFS step (the Switch main.npdm comes with the editor: extras/switch-main.npdm) and the Apex creatures step hidden (user:
    // "Hide the piook apex creatures mod"); both come back with Help > Debug: show hidden options (reveal.js)
    const extras = !revealHidden() ? [] : [
      stepBox('+', !!(st.exefs && st.exefs.ok), 'Your ExeFS folder (debug: the editor brings its own main.npdm)',
        st.exefs && st.exefs.ok ? h('div', { class: 'lvl-ok' }, '✓ ' + st.exefs.text) : field('exefs', exefs, 'the folder with main.npdm (Extract Data ▸ ExeFS)'), msg(exefs.check)),
      stepBox('+', !!(st.apex && st.apex.ok), "Piook's Apex creatures mod (its creatures in the object list)",
        st.apex && st.apex.ok ? h('div', {}, h('div', { class: 'lvl-ok' }, '✓ ' + st.apex.path + ': ' + st.apex.creatures.join(', ')), h('button', { class: 'mini', onclick: () => saveApex('') }, 'Remove'))
          : field('apex', apx, 'the mod folder (the one with romfs inside), or a folder of mods'), msg(apx.check))];
    // user 2026-12-02: "make the unreal engine 4.26 visible and say that you need it if you want to edit terrain"
    const ueStep = stepBox(3, !!(st.ue && st.ue.ok), 'Unreal Engine 4.26.2 (recommended, needed to edit terrain)',      // user 2026-12-09: say it is recommended, with the version number
      st.ue && st.ue.ok ? h('div', { class: 'lvl-ok' }, '✓ found: ' + st.ue.path) : field('ue', ue, 'the UE_4.26 folder (Epic Games Launcher install)'),
      msg(ue.check), h('div', { class: 'hint' }, 'Recommended: Unreal Engine 4.26.2 (free, from the Epic Games Launcher). You can use the editor without it, but you cannot change terrain without it (your own ground shapes, textures and models). '
        + 'Placing objects and editing the game\'s own maps work without it. Installed in its usual folder, it is found by itself.'));
    root.replaceChildren(...[
      h('p', {}, 'Point the editor to your Pikmin 4 once. It unpacks what it needs; after that you only make levels.'),
      oldBox(),
      stepBox(1, gameOk && !(game.check && game.check.warn), 'Your Pikmin 4', field('game', game, 'the folder with your game\'s files (RomFS)'), msg(game.check), dumpHelp(),
        h('div', { class: 'hint' }, 'Your levels, mods and the unpacked game are kept in the editor\'s own folder (about 20 GB): keep OnionWorks on a drive with room for it.'),
        pathsSaved || !st.ready ? null : h('button', { class: 'mini su-save', disabled: !(game.check && game.check.ok), onclick: savePaths }, force ? 'Use this game anyway' : 'Use this game')),
      installBox(2),
      ueStep,
      st.ready && !j.running ? null : h('div', { class: 'su-one' },      // j.running while ready: the map pictures step after unpacking (2026-12-10)
        j.running || (j.step && j.step !== 'done') ? h('div', {}, h('div', { class: 'su-what' }, j.step === 'unpack' ? 'Unpacking your game …' : j.step === 'decode' ? 'Reading the game data …' : j.step === 'pictures' ? 'Getting the map pictures …' : 'Starting …',
          j.total ? ' ' + j.done.toLocaleString() + (j.step === 'pictures' ? ' / ' + j.total.toLocaleString() + ' pictures' : ' / ~' + j.total.toLocaleString() + ' files') : ''), h('div', { class: 'progress su-bar' }, h('div', { style: { width: pct + '%' } })),
          h('div', { class: 'hint' }, 'This takes 10 to 60 minutes, once. You can leave the editor open.'))
          : h('button', { class: 'primary su-go', disabled: !gameOk || busy, onclick: oneGo }, busy ? 'Setting up …' : j.error ? '↻ Try again' : force ? 'Set up anyway' : 'Set up'),
        j.error ? h('div', { class: 'lvl-error' }, '✕ ' + j.error) : null,
        !gameOk ? h('div', { class: 'hint' }, 'First choose your Pikmin 4 above.') : null),
      st.ready && !j.running ? h('div', { class: 'su-one' }, h('div', { class: 'lvl-ok' }, '✓ All set.'), h('button', { class: 'primary su-start', onclick: async (ev) => {
        // a clean helper program first: whatever it was asked while the game was unpacking it must not keep (2026-12-02: empty object list)
        ev.currentTarget.disabled = true; ev.currentTarget.textContent = 'Starting …';
        await J('/api/setup/restart', {}).catch(() => null); await wait(1500);
        for (let i = 0; i < 40; i++) { if (await setupStatus()) break; await wait(500); }
        location.reload(); } }, 'Start making levels'),
        h('div', { class: 'hint' }, 'The first time, the editor draws the object pictures (a few minutes).')) : null,
      extras.length ? h('details', { class: 'su-more' }, h('summary', {}, 'Hidden options (debug)'), ...extras) : null].filter(Boolean));   // no 'null' text for the hidden parts
  }
  draw();
  return dialog(opts.title || 'Set up OnionWorks', root, opts.locked ? [] : [{ label: 'Close' }], { locked: !!opts.locked });
}
