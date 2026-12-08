// S146 hover texts for the panel buttons, chips and tabs that had none (user 2026-10-25 "show what it does when hover"; a scan of the
// panels found ~70 without one). One list by the button's text; a watcher gives every such button its text as soon as a panel draws it.
// A button with its own title keeps it.

const T = {
  // tabs
  Inspector: 'What you selected and its settings. With nothing selected: the checklist of your level.',
  Terrain: 'Shape the ground, paint it, add rocks and plants, ready landscapes and pieces.',
  Check: 'Is your level OK? Can the Pikmin walk everywhere and carry every treasure home?',
  World: 'Light and sky, boxes (water, hazards, sound ...), links between objects, Pikmin waypoints, size helpers.',
  Build: 'Turn your map into a mod and put it in your emulator or folder.',
  Objects: 'Everything you can place: treasures, enemies, objects ... Drag a picture onto the map.',
  Outliner: 'A list of everything in the map; click a row to select it.',
  'Game maps': 'Open one of the game\'s own maps to change it.',
  // Inspector checklist and top of the map card
  '▶ Test this level': 'Build only this level and put it where you play: on the title screen the main button takes you to it.',
  '▶ Test': 'Build the mod and play it in your emulator to try your level.',
  '⇪ Export mod': 'Make a zip file of your mod that other people can install.',
  'Add one': 'Put one in the middle of the view; then move it where you like.',
  Landscapes: 'Start from a ready landscape: a valley with a river, a battle arena, hills or an island.',
  'Pikmin paths': 'Waypoints: show the Pikmin a jump down a ledge, a flight over a gap or an Oatchi jump.',
  // Terrain tab
  Shape: 'Raise, lower, flatten and smooth the ground with a brush.',
  'Quick shapes': 'Hills, ponds, ramps, walls, rivers ... in one click; ready landscapes and pieces.',
  Ground: 'Paint the ground: grass, sand, rock ... (also automatically by rules).',
  Props: 'Paint rocks, plants and shells onto the ground, or scatter them automatically.',
  'Change the map size': 'Make the map bigger or smaller.',
  // Check tab
  'Check again': 'Check it again after a change.',
  'Check the ground': 'Colour the ground: where the Pikmin can walk (green), where it is too steep, what they cannot reach.',
  'Analyse walkability': 'Colour the ground: where the Pikmin can walk (green), where it is too steep, what they cannot reach.',
  'Hide colours': 'Back to the normal ground colours.', 'Hide overlay': 'Back to the normal ground colours.',
  material: 'Colour the ground by its paint - the normal look.', slope: 'Colour the ground by how steep it is: green = flat, red = very steep.',
  tags: 'Colour the ground by its ground type (sound and footprints in the game).',
  height: 'Colour the ground by how high it is: blue = low, red = high.', collision: 'Colour the ground by what the game walks on: green = floor, red = wall.',
  nav: 'Colour the ground by the Pikmin floor: blue = Pikmin can go there.', lod: 'Colour the ground by its distance from the Captain start (detail rings).',
  'Simulate carrying': 'Work out the way the Pikmin carry each treasure home and draw it as lines; a treasure that cannot get home is told.',
  'Clear paths': 'Remove the carry lines.',
  'Run checklist': 'Check everything a level needs: a start, a way out, treasures, paths ...',
  Estimate: 'Guess if the map is too heavy for a Switch (too many objects or triangles).',
  // World tab
  'Pair two selected objects': 'Link two objects that belong together (like a pair of enemies). Select the two first.',
  'Trigger link (first → last)': 'Make a switch work something (a gate, a door ...): select the switch first, then what it works.',
  '+ water': 'A box of water: only Blue Pikmin are safe in it.',
  '+ lava': 'Fire vents in this box: only Red Pikmin are safe.', '+ fire': 'Burning floor tiles in this box: only Red Pikmin are safe.',
  '+ poison': 'Poison vents in this box: only White Pikmin are safe.', '+ electric': 'Electric vents in this box: only Yellow Pikmin are safe.',
  '+ gas': 'Bubble vents in this box.', '+ airwall': 'An invisible wall nobody can walk through - for the edge of the map.',
  '+ killplane': 'Deep water: whoever falls in is out of the map and put back.', '+ camera': 'A camera zone: the game camera moves closer in this narrow space.',
  '+ navmodifier': 'A path blocker: the Pikmin do not walk here until it opens (with a trigger).', '+ drone': 'A wall only for the drone (the flying camera of the game).',
  '+ sound': 'Background sound in this place (wind, water, birds ...).',
  '+ Pikmin path': 'Draw a path the Pikmin cannot find by themselves, like a jump down a ledge.', '+ Winged Pikmin flight': 'A flight over a gap for Winged Pikmin.',
  '+ Oatchi jump': 'A place where Oatchi jumps up or down.', '+ Carry path': 'A shortcut the Pikmin take when they carry something home.',
  '+ Captain + workers': 'A path for the Captain and the Pikmin that follow.',
  '+ captain': 'A see-through Captain to compare sizes (only in the editor).', '+ pikmin': 'A see-through Pikmin to compare sizes (only in the editor).',
  '+ oatchi': 'A see-through Oatchi to compare sizes (only in the editor).', '+ treasure': 'A see-through treasure to compare sizes (only in the editor).',
  '+ enemy': 'A see-through enemy to compare sizes (only in the editor).', '+ onion': 'A see-through Onion to compare sizes (only in the editor).',
  clear: 'Remove the size helpers.',
  orbit: 'Turn around a point with the right mouse button, zoom with the wheel.', fly: 'Fly with W A S D; look with the right mouse button.',
  walk: 'Walk over the ground at the Captain\'s eye height.',
  // S174 buttons added on 2026-10-25
  'Show where': 'Move the camera to the first place where the map\'s edge can be walked off.',
  'Put a wall around': 'A 5 m wall just inside the edge of the map, so nobody walks off it (one Undo step).',
  'Place it': 'Pick it, then click on the ground to place one (then you are back in Select).',
  'Place a base': 'The ship and its landing spot (and the cave exit in a cave) as one piece: click on the ground to place it.',
  'Copy it': 'A copy of this box right next to it.', 'Put on the ground': 'Move it down (or up) so it stands on the ground.',
  'Delete box': 'Remove this box (Undo brings it back).',
  Pick: 'Pick this box in the view: move, turn or size it with the handles.', numbers: 'Type the box\'s position and size as numbers.',
  '✕': 'Remove it.',
  'Make it': 'Make it now (Undo takes it back).', 'Add a level to play: start, ship, treasures, enemies, a puzzle': 'Puts a Captain start, a Base (the ship), 5 treasures, 4 enemies and a Treasure pen (a dirt-wall door the Pikmin break) on dry, flat ground the Pikmin can reach (one Undo step).',
  // Build tab
  'Build mod': 'Turn your map into a mod (this takes a few minutes); when Install is ticked it goes straight into your emulator (Help > Setup: where you play).',
  'Take this mod out of Ryujinx': 'Take this mod out of the emulator so the game is normal again.',
};
// 'walk' is both an overlay chip (Check tab) and a camera chip (World tab): the camera one sits next to orbit / fly
const SAME_ROW = { walk: (el) => (el.parentElement && /orbit/.test(el.parentElement.textContent) ? T.walk : 'Colour the ground by where Pikmin can walk.') };

export function tipFor(el) {
  const t = (el.textContent || '').trim();
  return SAME_ROW[t] ? SAME_ROW[t](el) : T[t] || null;
}
function apply(root) {
  if (!root.querySelectorAll) return;
  const els = root.matches && root.matches('button, .chip, .tab') ? [root] : [];
  els.push(...root.querySelectorAll('button, .chip, .tab'));
  for (const el of els) { if (el.title) continue; const t = tipFor(el); if (t) el.title = t; }
}
export function startTips() {
  apply(document.body);
  new MutationObserver((list) => { for (const m of list) for (const n of m.addedNodes) if (n.nodeType === 1) apply(n); }).observe(document.body, { childList: true, subtree: true });
}
