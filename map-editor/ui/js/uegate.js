// Unreal Engine 4.26 gate (user 2026-12-02: "have a popup that when you try to bake a level or try to edit the terrain: hey you have to connect
// unreal engine 4.26 to make the ground"): own ground is made into game files by Unreal; placing objects and editing game maps work without it
import { S } from './state.js';
import { h, dialog } from './util.js';

export const ueReady = () => !!(S.info && S.info.ue);
// a map whose build makes ground (own terrain): not an edited / added-to game map, not a data-only mod, ground not skipped
export function makesGround(P = S.project) {
  const sl = (P && P.slot) || {};
  if (P && sl.edit && P.groundOwn) return true;          // a game map whose ground was made moldable (groundconvert.py): Unreal builds that ground
  return !!(P && sl.map && !sl.edit && !sl.append && !sl.dataOnly && !P.baseMap && !(P.build && P.build.skipGeometry));
}
let shownTerrain = false;
// what: 'build' (a level with its own ground) or 'terrain' (the Terrain tool). Resolves true = go on anyway, false = stop
export async function askForUE(what) {
  if (ueReady()) return true;
  if (what === 'terrain' && shownTerrain) return true;            // once per session for the tool: sculpting itself works without Unreal
  if (what === 'terrain') shownTerrain = true;
  const body = h('div', {},
    h('p', {}, what === 'build'
      ? 'This level has its own ground. To make the ground for the game, connect Unreal Engine 4.26 first.'
      : 'To make the ground you shape here for the game, you need Unreal Engine 4.26. You can shape it now, but building the level needs Unreal connected.'),
    h('p', { class: 'muted' }, 'Install Unreal Engine 4.26.2 from the Epic Games Launcher, then choose its folder (UE_4.26) in the setup. Placing objects and editing the game\'s own maps work without it.'));
  const r = await dialog('Unreal Engine 4.26 needed', body, [
    { label: 'Connect Unreal Engine 4.26…', primary: true, value: 'connect' },
    { label: what === 'build' ? 'Cancel' : 'Not now', value: 'later' }]);
  if (r === 'connect') { const { setupScreen } = await import('./setup.js'); setupScreen(); return false; }
  return what === 'terrain';
}
// a build's log said it needs Unreal (a mod with several maps, or anything the check above did not catch)
export function watchUE(lines) {
  if (!ueReady() && (lines || []).some((l) => /needs Unreal Engine 4\.26/.test(l))) askForUE('build');
}
