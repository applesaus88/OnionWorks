// Shortcut labels for Windows / Linux (2026-11-10 Windows build): the texts are written the Mac way (⌘Z, ⇧⌘Z, ⌥⌘Z); the keys themselves already
// work with Ctrl (main.js: e.metaKey || e.ctrlKey). Off a Mac every text and hover text is shown as Ctrl+Z, Ctrl+Shift+Z, Ctrl+Alt+Z.
// On a Mac nothing changes.
export const IS_MAC = /Mac/i.test(navigator.platform || navigator.userAgent || '');

export function keyLabel(s) {
  if (IS_MAC || !s || s.indexOf('⌘') < 0) return s;
  return s.replace(/([⇧⌥]*)⌘/g, (m, mods) => 'Ctrl+' + (mods.includes('⌥') ? 'Alt+' : '') + (mods.includes('⇧') ? 'Shift+' : ''));
}

function fix(node) {
  if (node.nodeType === 3) {
    const t = keyLabel(node.nodeValue);
    if (t !== node.nodeValue) node.nodeValue = t;
    return;
  }
  if (node.nodeType !== 1) return;
  if (node.title && node.title.indexOf('⌘') >= 0) node.title = keyLabel(node.title);
  const w = document.createTreeWalker(node, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = w.nextNode(); n; n = w.nextNode()) {
    if (n.nodeType === 3) { if (n.nodeValue.indexOf('⌘') >= 0) n.nodeValue = keyLabel(n.nodeValue); } else if (n.title && n.title.indexOf('⌘') >= 0) n.title = keyLabel(n.title);
  }
}

export function startKeyLabels() {
  if (IS_MAC) return;
  fix(document.body);
  new MutationObserver((list) => {
    for (const m of list) {
      if (m.type === 'characterData') fix(m.target);
      else if (m.type === 'attributes') { if (m.target.title && m.target.title.indexOf('⌘') >= 0) m.target.title = keyLabel(m.target.title); } else for (const n of m.addedNodes) fix(n);
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['title'] });
}
