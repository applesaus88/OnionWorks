// OnionWorks (was "P4 Map Editor") - Electron shell: starts the Python backend, opens the editor window.
// usage:  electron app/                       (normal)
//         electron app/ --test script.js out/ (headless test: runs script.js in the page, writes screenshots to out/)
const { app, BrowserWindow, Menu, dialog, shell } = require('electron');
const { spawn } = require('child_process');
const path = require('path');
const fs = require('fs');
const http = require('http');

const EDITOR = path.resolve(__dirname, '..');
let PORT = parseInt(process.env.P4_PORT || '8765', 10);              // moves up when another program holds it (startBackend)
const args = process.argv.slice(1);          // from 1: the shared app (P4 Map Editor.app) has no app-folder argument; --test is looked up by name
const testIdx = args.indexOf('--test');
const TEST = testIdx >= 0 ? { script: args[testIdx + 1], out: args[testIdx + 2] || '/tmp' } : null;
let backend = null, win = null;
// one log file per start (2026-11-10, Windows test: no console there): backend output, build jobs, page errors -> <user folder>/logs/editor-<time>.log
const logDir = () => path.join(app.getPath('userData'), 'logs');     // read at first write: P4_USERDATA (tests) is set further down
let logFile = null;
function flog(s) {
  try {
    if (!logFile) {
      const LOGDIR = logDir();
      fs.mkdirSync(LOGDIR, { recursive: true });
      for (const f of fs.readdirSync(LOGDIR).filter((n) => n.startsWith('editor-')).sort().slice(0, -9)) fs.unlinkSync(path.join(LOGDIR, f));   // keep the last 10
      logFile = fs.createWriteStream(path.join(LOGDIR, 'editor-' + new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19) + '.log'));
      logFile.write('OnionWorks ' + app.getVersion() + ' on ' + process.platform + ' ' + process.arch + ' ' + require('os').release() + ', Electron ' + process.versions.electron + '\n');
    }
    logFile.write(String(s).replace(/\n?$/, '\n'));
  } catch (e) { /* no log file: the editor still runs */ }
}

function get(url) {
  return new Promise((res, rej) => http.get(url, (r) => { r.resume(); r.on('end', () => res(r.statusCode)); }).on('error', rej));
}
// who answers on a port: 'ours' (an OnionWorks backend), 'other' (another program - 2026-12-02: a different local app on 8790 was opened as
// the editor's page), 'free' (nothing)
function whoIs(port) {
  return new Promise((res) => {
    const rq = http.get(`http://127.0.0.1:${port}/api/info`, (r) => {
      let body = ''; r.setEncoding('utf8'); r.on('data', (c) => { if (body.length < 4096) body += c; });
      r.on('end', () => { try { const j = JSON.parse(body); res(r.statusCode === 200 && ['OnionWorks', 'Onionworks', 'P4 Map Editor'].includes(j.app) ? 'ours' : 'other'); } catch (e) { res('other'); } });
    });
    rq.on('error', () => res('free')); rq.setTimeout(3000, () => { rq.destroy(); res('other'); });
  });
}
async function waitBackend(ms = 30000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { if ((await whoIs(PORT)) === 'ours') return true; await new Promise((r) => setTimeout(r, 300)); }
  return false;
}
let backendErr = '';
// The editor can be started under Rosetta (Finder / open): then child processes inherit x86_64 and the arm64-only numpy / scipy fail to load.
// On Apple Silicon always run python natively.
function pyCmd(py, args) {
  let arm = false;
  if (process.platform !== 'darwin') return { cmd: py, args };
  try { arm = require('child_process').spawnSync('/usr/sbin/sysctl', ['-n', 'hw.optional.arm64'], { encoding: 'utf8' }).stdout.trim() === '1'; } catch (e) { /* not a Mac */ }
  return arm ? { cmd: '/usr/bin/arch', args: ['-arm64', py, ...args] } : { cmd: py, args };
}
async function startBackend() {
  for (let k = 0; k < 30; k++) {                       // an OnionWorks backend already there: use it; another program on the port: the next one
    const w = await whoIs(PORT);
    if (w === 'ours') return true;
    if (w === 'free') break;
    console.log('[app] port ' + PORT + ' is used by another program - trying ' + (PORT + 1)); PORT++;
  }
  const { spawnSync } = require('child_process');
  // a shared copy brings its own Python (P4MapEditor/runtime/python, ROADMAP_V3 P4); a downloaded copy is "quarantined" by macOS, which would stop
  // the bundled Python and tools from starting - the user already chose to open the app, so the mark is taken off its own folder once
  const WIN = process.platform === 'win32';
  const bundled = WIN ? path.join(EDITOR, '..', 'runtime', 'python', 'python.exe') : path.join(EDITOR, '..', 'runtime', 'python', 'bin', 'python3');
  if (process.platform === 'darwin' && fs.existsSync(bundled)) {
    try { spawnSync('/usr/bin/xattr', ['-dr', 'com.apple.quarantine', path.resolve(EDITOR, '..')], { timeout: 120000 }); } catch (e) { /* not quarantined */ }
  }
  const cands = (WIN ? [process.env.P4_PYTHON, bundled] : [process.env.P4_PYTHON, bundled, '/Library/Frameworks/Python.framework/Versions/3.12/bin/python3',
    '/Library/Frameworks/Python.framework/Versions/Current/bin/python3', '/opt/homebrew/bin/python3', '/usr/local/bin/python3', '/usr/bin/python3']).filter((c) => c && fs.existsSync(c));
  // UTF-8 mode: Windows Python reads / writes text as cp1252 by default, the game data has Japanese names (2026-11-10 Windows build)
  const pyEnv = { ...process.env, PYTHONDONTWRITEBYTECODE: '1', PYTHONUTF8: '1' };
  // the check runs from '/' (not from the project drive: a 1-2 s drop-out of the drive broke it) and is retried; the last error line is reported
  let py = null, lastErr = '';
  for (let attempt = 0; attempt < 6 && !py; attempt++) {
    if (attempt) await new Promise((r) => setTimeout(r, 1500));
    const all = [...new Set(cands.map((c) => { try { return fs.realpathSync(c); } catch (e) { return c; } }))];
    for (const c of all) {
      const pc = pyCmd(c, ['-c', 'import numpy, scipy, aiohttp']);
      const r = spawnSync(pc.cmd, pc.args, { cwd: WIN ? path.parse(process.cwd()).root : '/', encoding: 'utf8', timeout: 60000, env: pyEnv });
      if (r.status === 0) { py = c; break; }
      lastErr = ((r.stderr || '') + (r.error ? String(r.error) : '')).trim().split('\n').slice(-1)[0] || ('exit ' + r.status);
      console.error('[python check] ' + c + ': ' + lastErr + ' (attempt ' + attempt + ')'); flog('[python check] ' + c + ': ' + lastErr + ' (attempt ' + attempt + ')');
    }
  }
  if (!py) { backendErr = 'No python3 with numpy, scipy and aiohttp found. Tried: ' + cands.join(', ') + '\nLast error: ' + lastErr; flog(backendErr); return false; }
  flog('[app] python: ' + py + '  editor: ' + EDITOR);
  const argv = ['-m', 'backend.server', '--port', String(PORT)];
  const bc = pyCmd(py, argv);
  // where the game data + the user's files are (written by the first-start setup, ROADMAP_V3 P1/P2); map-editor/settings.json wins when it exists
  const env = { ...process.env, PYTHONUTF8: '1', P4_APP_VERSION: app.getVersion(), P4_LOGDIR: logDir() };      // P4_LOGDIR: Report a problem zips these logs      // the About box / start log show the version
  if (!env.P4_SETTINGS && !fs.existsSync(path.join(EDITOR, 'settings.json'))) env.P4_SETTINGS = path.join(app.getPath('userData'), 'settings.json');
  const launch = () => {
    backend = spawn(bc.cmd, bc.args, { cwd: EDITOR, env, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true });
    backend.stdout.on('data', (d) => { process.stdout.write('[backend] ' + d); flog(d); });
    backend.stderr.on('data', (d) => { backendErr += d; process.stderr.write('[backend] ' + d); flog('[backend] ' + d); });
    // exit code 75 = the backend asks to be started again (backend/setupdata.py RESTART_CODE: on Windows, after the setup saved new paths)
    backend.on('exit', (code) => { flog('[app] backend ended with code ' + code); if (code === 75) { console.log('[backend] restarting (new settings)'); launch(); } });
  };
  launch();
  return waitBackend();
}
function stopBackend() { if (backend) { try { backend.kill('SIGTERM'); } catch (e) { /* already gone */ } backend = null; } }
process.on('exit', stopBackend);
['SIGINT', 'SIGTERM', 'SIGHUP'].forEach((sg) => process.on(sg, () => { stopBackend(); process.exit(0); }));

const ICON = path.join(__dirname, 'icon.png');                       // the OnionWorks icon (window / taskbar / Dock)
async function createWindow() {
  win = new BrowserWindow({ width: 1560, height: 980, show: !TEST, backgroundColor: '#1d2024', title: 'OnionWorks', icon: ICON,
    webPreferences: { contextIsolation: true, nodeIntegration: false, backgroundThrottling: false } });
  if (TEST) win.webContents.session.on('will-download', (ev, item) => { console.log('[test] download not saved: ' + item.getFilename()); item.cancel(); });   // tests never save into the user's Downloads (user 2026-10-23: it asked them to approve every time)
  win.webContents.on('console-message', (e, level, msg, line, src) => { if (TEST || level >= 2) console.log(`[page:${level}] ${msg}  (${path.basename(src || '')}:${line})`); if (level >= 2) flog(`[page:${level}] ${msg}  (${path.basename(src || '')}:${line})`); });
  win.webContents.on('render-process-gone', (e, d) => flog('[page] render process gone: ' + d.reason));
  win.webContents.on('render-process-gone', (e, d) => console.log('[page] render process gone', d.reason));
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: 'deny' }; });
  await win.loadURL(`http://127.0.0.1:${PORT}/` + (TEST ? '?test=1' : ''));          // ?test=1: no first-run tour in headless tests
}

// --test a.js,b.js,... (or @list.txt) runs several tests in ONE editor: the backend and its caches stay, the page is reloaded between tests.
// Fast mode (default): wait(ms) ends as soon as the page is idle (no request in flight, no short timer pending, 250 ms quiet), at most ms.
// P4_SLOW=1: every wait(ms) is the full fixed pause (the old way; use it when a test fails in fast mode).
async function runTest() {
  const SLOW = process.env.P4_SLOW === '1';
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const page = (js) => win.webContents.executeJavaScript(js, true);
  const wait = async (ms, fixed) => {                   // wait(ms, 'fixed'): a real duration (a key held down), never shortened
    if (SLOW || fixed) return sleep(ms);
    const t0 = Date.now();
    await sleep(Math.min(ms, 120));                       // let what the last step started get going
    while (Date.now() - t0 < ms) {
      let idle = false;
      try { idle = await page('window.__p4idle ? window.__p4idle() : true'); } catch (e) { /* page reloading */ }
      if (idle) return;
      await sleep(60);
    }
  };
  fs.mkdirSync(TEST.out, { recursive: true });
  let list = TEST.script.startsWith('@') ? fs.readFileSync(TEST.script.slice(1), 'utf8').split(/\s+/) : TEST.script.split(/[,\s]+/);
  // full paths: the external SSD sometimes disconnects for a moment; after it is back a relative path ('tests/x.js') no longer resolves for this process
  list = list.filter(Boolean).map((s) => path.resolve(__dirname, '..', s.endsWith('.js') ? s : 'tests/' + s + '.js'));
  const readTest = async (f) => {          // the drive is gone for a moment: wait for it (up to 2 min) instead of failing every remaining test
    for (let k = 0; ; k++) {
      try { return fs.readFileSync(f, 'utf8'); } catch (err) { if (err.code !== 'ENOENT' || k >= 60) throw err; console.log('[test] waiting for the drive (' + f + ')'); await wait(2000); }
    }
  };
  const shot = async (name) => { const img = await win.webContents.capturePage(); fs.writeFileSync(path.join(TEST.out, name + '.png'), img.toPNG()); return name; };
  win.webContents.on('will-prevent-unload', (e) => e.preventDefault());   // unsaved test edits must not block the reload
  for (let i = 0; i < list.length; i++) {
    const name = path.basename(list[i], '.js'), t0 = Date.now();
    if (i) { await win.webContents.loadURL(`http://127.0.0.1:${PORT}/?test=1`); }
    await wait(2500);
    // the test script is an async function body that gets `page(js)` (evaluate in page), `shot(name)`, `wait(ms)`, `require`
    try {
      const src = await readTest(list[i]);
      const fn = new Function('page', 'shot', 'wait', 'out', 'resize', 'require', `return (async () => { ${src} })();`);      // W6 require: a test may run a build script
      win.setSize(1560, 980);                                     // every test starts at the normal size (resize(w, h) changes it)
      let to;
      const result = await Promise.race([fn(page, shot, wait, TEST.out, (w, h) => { win.setSize(w, h); return sleep(600); }, require), new Promise((_, rej) => { to = setTimeout(() => rej(new Error('timed out after 400 s')), 400000); })]);
      clearTimeout(to);
      console.log('[test] ' + (list.length > 1 ? name + ' ' : '') + 'result:', JSON.stringify(result));
    } catch (e) { console.log('[test] ' + (list.length > 1 ? name + ' ' : '') + 'ERROR', e && e.stack || e); process.exitCode = 1; }
    if (list.length > 1) console.log('[test] ' + name + ' took ' + ((Date.now() - t0) / 1000).toFixed(1) + ' s');
  }
  app.quit();
}

if (process.env.P4_USERDATA) app.setPath('userData', process.env.P4_USERDATA);     // own browser profile: several editors (parallel tests) at once
else {                                    // renamed to OnionWorks (2026-12-02): keep the settings folder of the old name (work folder, setup, logs), so nobody sets up again
  const appData = app.getPath('appData'), now = app.getPath('userData');
  const old = ['P4 Map Editor', 'p4-map-editor'].map((n) => path.join(appData, n)).find((d) => d !== now && fs.existsSync(path.join(d, 'settings.json')));
  if (old && !fs.existsSync(path.join(now, 'settings.json'))) app.setPath('userData', old);
}
function menuEdit(kind, native) {
  return (item, win) => {
    if (!win) return;
    win.webContents.executeJavaScript('window.P4 && P4.menuEdit ? P4.menuEdit(' + JSON.stringify(kind) + ') : "native"').then((r) => { if (r !== 'done') native(win.webContents); }).catch(() => native(win.webContents));
  };
}
// GPU switches: Chrome reads them only BEFORE the app is ready (2026-12-10: both were set inside whenReady, so they never worked).
// ignore-gpu-blocklist: use the GPU even when Chrome distrusts its driver. enable-unsafe-swiftshader (Windows in UTM, no graphics card:
// an empty window, no menus): without a usable GPU, WebGL falls back to Chrome's own software renderer; with a working GPU nothing changes.
app.commandLine.appendSwitch('ignore-gpu-blocklist');
app.commandLine.appendSwitch('enable-unsafe-swiftshader');
app.whenReady().then(async () => {
  if (process.platform === 'darwin' && app.dock) { try { app.dock.setIcon(ICON); } catch (e) {} }   // OnionWorks icon in the Dock (user 2026-12-05), also when run from a plain Electron
  const ok = await startBackend();
  if (!ok) { dialog.showErrorBox('OnionWorks', 'The backend did not start.\n\n' + backendErr.slice(-800)); app.quit(); return; }
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: 'OnionWorks', submenu: [{ role: 'about' }, { label: 'Open log folder', click: () => { fs.mkdirSync(logDir(), { recursive: true }); shell.openPath(logDir()); } }, { type: 'separator' }, { role: 'quit' }] },
    // S138: Copy / Paste / Select All ask the page first: in a text field they work on the text, otherwise on the map's objects (P4.menuEdit)
    { label: 'Edit', submenu: [{ role: 'cut' }, { label: 'Copy', accelerator: 'CmdOrCtrl+C', click: menuEdit('copy', (w) => w.copy()) },
      { label: 'Paste', accelerator: 'CmdOrCtrl+V', click: menuEdit('paste', (w) => w.paste()) }, { label: 'Select All', accelerator: 'CmdOrCtrl+A', click: menuEdit('selectAll', (w) => w.selectAll()) }] },
    { label: 'View', submenu: [{ role: 'zoomIn', label: 'Bigger interface', accelerator: 'CmdOrCtrl+=' }, { role: 'zoomOut', label: 'Smaller interface' }, { role: 'resetZoom', label: 'Normal interface size' }, { type: 'separator' },
      { role: 'reload' }, { role: 'toggleDevTools' }, { role: 'togglefullscreen' }] },
  ]));
  await createWindow();
  if (TEST) { try { await runTest(); } catch (e) { console.log("[test] ERROR", e && e.stack || e); process.exitCode = 1; app.quit(); } }
});
app.on('window-all-closed', () => { stopBackend(); app.quit(); });
app.on('before-quit', stopBackend);
app.on('will-quit', stopBackend);
