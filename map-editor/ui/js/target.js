// Where builds are installed (user 2026-11-10: "Can others that dont use ryujinx also do that? that You can give another folder where it puts the mod").
// backend/install.py: Ryujinx (default), another emulator (Eden, Citron, Sudachi, Suyu, yuzu), any folder, or a Switch SD card. S.info.install comes
// from /api/info at start. With Ryujinx every text stays as it was.
import { S } from './state.js';

export function target() { return (S.info && S.info.install) || { kind: 'ryujinx', name: 'the emulator', how: 'Enable it in the emulator (right-click Pikmin 4 > Manage Mods) and start the game.', savesReset: true }; }
export function isRyujinx() { return target().kind === 'ryujinx'; }
// the Test button / menu item
export function testLabel() { return 'Test this level'; }        // 2026-11-30: one name for every emulator / SD card / folder (the dialog says where)
// "installs it into ..." in the Test dialog
export function intoText() {
  const t = target();
  return t.kind === 'folder' ? 'puts it in your mods folder (' + t.dir + ')' : t.kind === 'sdcard' ? 'puts it on the SD card' : 'installs it into ' + t.name;
}
// after a build: where it went and what to do next
export function installedText(mod, where) {
  const t = target();
  return '✓ Installed ' + (t.kind === 'sdcard' ? 'onto the SD card' : 'into ' + t.name) + ' as "' + mod + '"' + (where ? ' (' + where + ')' : '') + '. ' + t.how;
}
// the File menu is made before the backend answered: rename its Test item once the target is known
export function relabelMenus() {
  if (isRyujinx()) return;
  document.querySelectorAll('#menus .menu *').forEach((el) => {
    if (el.childNodes.length === 1 && el.firstChild.nodeType === 3 && el.textContent === 'Test this level…') el.textContent = testLabel() + '…';
  });
}
