// Saved shaders of imported mods (user 2026-11-10: "Can we save the shaders somewhere when it got imported into the editor?").
// backend/shaderstore.py keeps them in <work folder>/shaders/<mod>: the mod's shader library, its materials and their textures.
import { h, log, dialog, confirmBox, button } from './util.js';

const J = async (url, body) => {
  const r = await fetch(url, body === undefined ? {} : { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  const d = await r.json();
  if (d && d.error) throw new Error(d.error);
  return d;
};
const mb = (n) => (n / 1048576).toFixed(1) + ' MB';

export async function savedShadersWindow() {
  const box = h('div', { class: 'shaderstore' });
  const fill = async () => {
    let list = [];
    try { list = await J('/api/shader-store'); } catch (e) { box.replaceChildren(h('div', { class: 'lvl-error' }, e.message)); return; }
    if (!list.length) {
      box.replaceChildren(h('p', {}, 'No saved shaders yet.'),
        h('div', { class: 'hint' }, 'When you import a mod that brings its own materials and shaders (for example a tsuchi / Kadan map), the editor keeps a copy here: its shader library, its materials and their textures. Builds of that mod use them.'));
      return;
    }
    box.replaceChildren(...list.map((s) => {
      const own = (s.materials || []).filter((m) => m.class === 'Material');
      const maps = (s.libraries || []).reduce((a, l) => a + (l.shaderMaps || 0), 0);
      return h('div', { class: 'card' },
        h('div', {}, h('b', {}, s.name || s.mod), s.version ? h('span', { class: 'muted' }, '  v' + s.version) : null),
        h('div', { class: 'hint keep' }, maps + ' shader set' + (maps === 1 ? '' : 's') + ' · ' + own.length + ' own base material' + (own.length === 1 ? '' : 's') + ' · ' +
          ((s.materials || []).length - own.length) + ' material instances · ' + s.textures + ' textures · ' + mb(s.size || 0)),
        own.length ? h('div', { class: 'hint keep' }, 'Base materials: ' + own.map((m) => m.path.split(/[\\/]/).pop()).join(', ')) : null,
        h('div', { class: 'hint keep' }, 'Saved ' + s.imported + ' from the mod ' + s.mod),
        h('div', { class: 'row' },
          button('Show folder', () => J('/api/shader-store/' + encodeURIComponent(s.mod) + '/open', {}).catch((e) => log(e.message, 'error')), 'mini'),
          button('Remove', async () => {
            if (!(await confirmBox('Remove saved shaders', 'Remove the saved shaders of "' + (s.name || s.mod) + '"? Projects that still hold their own copy keep working; importing the mod again saves them again.', 'Remove'))) return;
            await J('/api/shader-store/' + encodeURIComponent(s.mod) + '/remove', {}).catch((e) => log(e.message, 'error'));
            fill();
          }, 'mini')));
    }));
  };
  await fill();
  return dialog('Saved shaders', box);
}
