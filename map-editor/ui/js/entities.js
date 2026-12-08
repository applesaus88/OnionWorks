// Entities in the 3D scene: proxies, selection, gizmo, placement, scatter, volumes, routes, nav links.
import * as THREE from 'three';
import { revealHidden } from './reveal.js';
import { TransformControls } from 'three/addons/controls/TransformControls.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
import { S, on, emit, markDirty, pushUndo, entityById, setSelection } from './state.js';
import { U2V, V2U } from './viewport.js';
import { clamp, log } from './util.js';
import { api } from './api.js';
import { findItem, iconTexture, drawWaypoints, isPathObject, isPlatform, CARRY_ROUTE, CARRY_ROUTE_BIG } from './v1.js';

// model downloads: at most 8 at a time, a failed one tried again twice (user 2026-11-12: a Pikmin 3 map with its rocks and plants as own objects
// asked for ~1,500 models at once; Chromium dropped 185 of them with "Failed to fetch" and they were drawn as empty spots)
let meshBusy = 0;
const meshWaiting = [];
async function meshGate(get) {
  if (meshBusy >= 8) await new Promise((ok) => meshWaiting.push(ok));
  meshBusy++;
  try {
    for (let k = 0; ; k++) {
      try { return await get(); } catch (err) { if (k >= 2) throw err; await new Promise((ok) => setTimeout(ok, 300 * (k + 1))); }
    }
  } finally { meshBusy--; const next = meshWaiting.shift(); if (next) next(); }
}

// S189 box-shaped game objects (water / swamp / deep water, invisible walls, camera zones, path blockers, quest areas): View > Show boxes hides them
const BOX_OBJ = /\/G(WaterBox\w*|SwampBox\w*|AirWallBox\w*|NarrowSpaceBox\w*|NavMeshTrigger\w*|QuestAreaBox\w*|QuestAreaSphere\w*)\./;
export const INVISIBLE_HELPER = /\/G(OjamaBlockAir\w*|AirWall\w*|InvisibleWall\w*|NarrowSpaceBox\w*|FormationAlignBox|NavModifierVolume\w*|WaterBoxNav|DemoArea\w*|LookTrigger|DecoSpawner\w*)\./;   // incl. OjamaBlockAir_Camera / _PhotoCamera_Wall

export const WATER_OBJ = /\/G(WaterBox|SwampBox)\w*\./;
// models drawn somewhere else than their point, in the editor only (user 2026-12-05: "this is just the in editor model and not change the in game
// transformation"): the long legs (Baldy, Groovy, Man-at-Legs and creatures made from them) stand with the underside of their model on the ground
// (their unposed model hung into it); Skeeterskate, Muckerskate and Bogswallow sit on the water or mud surface. Chosen by the model, so own creatures
// made from them follow. The object's position (what the game gets) is never changed by this
const VIS_LEGS = /\/SK_chr_\w*Damagumo\w*/, VIS_SURFACE = /\/SK_chr_(Amembo|Dorombo|NumaSuitori)\w*/;
// enemy paths & points (the object list's group, backend/library.py): path anchors and wait / jump points - hidden with the top bar's Hide paths
const PATH_POINT = /^GSpline|Perch|RestPoint|JumpPoint|TargetPoint|CapturePoint|CaptureThrowPoint|DemoWarpPoint|HideArea/;
const shortCls = (e) => ((e.cls || '').split('/').pop() || '').split('.')[0];
// a path anchor or point, not a creature: path objects (GSpline*) are only the line an enemy walks - no model in the game, none here (2026-12-05)
const isPathPoint = (e) => PATH_POINT.test(shortCls(e)) && !(((findItem(e.cls) || {}).model || {}).mesh);
// the top bar's Hide triggers (user 2026-12-03): boxes that start something when the Captain / Pikmin enter (warps, path blockers' triggers, quest areas,
// narrow-space camera boxes, vehicle boxes, cutscene areas)
export const TRIGGER_OBJ = /\/G(NavMeshTrigger\w*|WarpTrigger\w*|QuestArea\w*|NarrowSpaceBox\w*|VehicleBox\w*|DemoAreaBox\w*|LookTrigger\w*|FormationAlignBox)\./;
// dig spots (GExcavation*): the game draws them as a soil mound it makes itself (HeightMapComponent), so there is no model to show. The editor draws a mound
// of the size the Pikmin dig: radius = ExcavationParam.WorkedRadius, height = GoalDepth (the blueprints of 1.1.1; user 2026-10-21 "look how buried things
// look in the game vs the editor"). A buried treasure's point sits on top of that mound (placefx DIG dz), so it shows in the mound like in the game.
export const DIG_RE = /\/GExcavation\w*\./;
// (game HeightMap of each dig blueprint: radius = Extent / 2 x MeshScale 1.4, height = BuryZ; user 2026-10-21 "they aren't editor accurate")
const DIG_MOUND = { S: [70, 10], M: [140, 20], L: [210, 30], Under: [140, 4], UnderS: [70, 4], Onyon: [140, 10], OnyonTutorial: [140, 10], Panmodoki: [87.5, 12.5] };
// the mound exactly as the game draws it (user 2026-10-30: 'it looks like a flat disc'): the dig spot's HeightMap is one warper (radius, height; blueprints
// 1.1.1, GExcavationM inherits GExcavationBase), drawn (HeightMapComponent circle mesh, 0x1bcc720) at x MeshScale 1.4 sideways AND up, lowered by BuryZ,
// everything at or under CircleCutHeight cut off: a medium mound stands 50 cm over its point (was drawn 20), its rim 17 cm under it
const DIG_HM = { S: [50, 25, 10, -9], M: [100, 50, 20, -17], L: [150, 75, 30, -26], Onyon: [75, 25, 10, -10], OnyonTutorial: [75, 25, 10, -10], Panmodoki: [62.5, 31.25, 12.5, -12.5] };   // warper radius, height, BuryZ, CircleCutHeight
const MESH_SCALE = 1.4;
const warpProfile = (t) => (t >= 1 ? 0 : t < 0.5 ? 1 - 2 * t * t : 2 * (1 - t) ** 2);      // the warper's height curve (0 centre .. 1 rim)
const digKind = (cls) => ((cls || '').match(/GExcavation(\w*?)(?:Soil[SM]|ZukanSoil[SM])?_C$/) || [])[1] || ((cls || '').match(/GExcavation(\w*)\./) || [])[1] || 'M';
function digShape(cls) { const k = digKind(cls); return DIG_HM[k] || DIG_HM[k.replace(/Zukan$/, '')] || null; }
export function digMound(cls) {           // [radius seen over its point, top over its point] (cm)
  const hm = digShape(cls), k = digKind(cls);
  if (!hm) return DIG_MOUND[k] || DIG_MOUND[k.replace(/Zukan$/, '')] || DIG_MOUND.M;
  const [R, H, bury, cut] = hm; let t = 1;
  for (let q = 0; q <= 200; q++) { const tt = q / 200; if (MESH_SCALE * H * warpProfile(tt) - bury <= cut) { t = tt; break; } }
  return [MESH_SCALE * R * t, MESH_SCALE * H - bury];
}
// how far under the floor the build puts a buried thing's dig spot (backend placements._expand_buried: the game's own median per size)
export const DIG_UNDER = { S: -6.0, M: -5.0, L: -7.6, Under: -7.8, UnderS: -5.7, Onyon: -5.3 };
const BURY_DZ = { S: 13.0, M: 30.6, L: 56.4, Under: -50.8, UnderS: -13.7, Onyon: 25.25 };       // backend/placefx.py DIG: the treasure's point above (below) the dig spot's
// besides treasures the game buries these (backend/placefx.py BURYABLE, measured over all game maps): [class pattern, default dig size, own height over it]
const BURYABLE = [[/\/GOnyonCarry/, 'Onyon', 25.25], [/\/GMadoriRuins/, 'M', 3.0], [/\/GDownPortal/, 'M', 9.0], [/\/GSurvivor/, 'S', 15.0], [/\/GMizunuki/, 'M', 1.0]];
// lying on its side (tilted more than 45 deg): Nintendo's lying Tasty Shoots on medium dig spots sit 6 and 10 cm over them (Area004, Cave029), the
// upright buried treasures 30.6 - a lying one at the upright height lay on top of the mound (user 2026-10-29)
export const LYING_DZ_M = 8.0;
export function lyingDown(e) {
  const t = e && e.tilt; if (!t) return false;
  const r = Math.PI / 180; return Math.abs(Math.cos((+t[0] || 0) * r) * Math.cos((+t[1] || 0) * r)) < Math.SQRT1_2;
}
export function buryInfo(e) {             // {size, dz} when this thing can be buried, else null
  const b = e && e.cls && BURYABLE.find(([rx]) => rx.test(e.cls));
  if (b) return { size: b[1], dz: b[2] };
  return e && e.category === 'Treasure' ? { size: 'M', dz: null } : null;
}
let _moundMat = null;
function moundMesh(r, hgt, cls) {
  const hm = cls && digShape(cls), pts = [];
  if (hm) {                                   // the game's own shape (DIG_HM): from the top down to the cut rim
    const [R, H, bury, cut] = hm;
    for (let i = 0; i <= 40; i++) { const t = i / 40, z = MESH_SCALE * H * warpProfile(t) - bury; if (z <= cut) { pts.push(new THREE.Vector2(MESH_SCALE * R * t, cut)); break; } pts.push(new THREE.Vector2(MESH_SCALE * R * t, z)); }
  } else for (let i = 0; i <= 12; i++) { const t = i / 12; pts.push(new THREE.Vector2(r * t, Math.max(hgt, 2) * 0.5 * (1 + Math.cos(Math.PI * t)))); }
  _moundMat ||= new THREE.MeshStandardMaterial({ color: '#6e5136', roughness: 1, metalness: 0 });
  const m = new THREE.Mesh(new THREE.LatheGeometry(pts.reverse(), 40), _moundMat); m.rotation.x = Math.PI / 2; m.userData.mound = true;
  return m;
}
export const WATER_GEO = /WaterBox|WaterPlane|WaterSurface/i;
// a gate with another length: its segments (added by the blueprint, 25 cm per unit, 5-unit pieces first, then 2s, then a 1 - like the game's
// own gates: 11 = 5+5+1, 7 = 5+2) are laid again from where they start; everything past the old end (end piece, pillar, air wall) moves along
export function resizeGate(parts, n) {
  // the wall sections a gate's construction script adds (cs). Switch doors / numbered gates have every section twice, in two looks (_01WH and _04WH):
  // counted once, every look resized alike (2026-11-17: counting both put a switch door's far post twice as far - it looked too wide and off centre)
  const seg = (p) => p.cs && /Inside0\d_/.test(p.mesh);
  const segs = (parts || []).filter(seg); if (!segs.length) return null;
  const len = (p) => +p.mesh.match(/Inside0(\d)_/)[1], x = (p) => p.m[3], look = (p) => p.mesh.replace(/^.*Inside0\d_/, '');
  const looks = new Map(); for (const p of segs) { if (!looks.has(look(p))) looks.set(look(p), []); looks.get(look(p)).push(p); }
  const one = [...looks.values()][0];
  const start = Math.min(...one.map((p) => x(p) - 12.5 * len(p))), n0 = one.reduce((a, p) => a + len(p), 0), end0 = start + 25 * n0;
  if (!n || n === n0) return { parts, n0 };
  const out = [];
  for (const p of parts) { if (seg(p)) continue; if (x(p) > end0 - 1) { const m = p.m.slice(); m[3] += 25 * (n - n0); out.push({ ...p, m }); } else out.push(p); }
  let r = n; const sizes = []; while (r >= 5) { sizes.push(5); r -= 5; } while (r >= 2) { sizes.push(2); r -= 2; } if (r) sizes.push(1);
  for (const L0 of looks.values()) {
    const tpl = L0.find((p) => len(p) === 5) || L0[0]; let at = start;
    for (const L of sizes) { const m = tpl.m.slice(); m[3] = at + 12.5 * L; out.push({ ...tpl, mesh: tpl.mesh.replace(/Inside0\d_/, 'Inside0' + L + '_'), m }); at += 25 * L; }
  }
  return { parts: out, n0 };
}

// a clay bridge with another length (user 2026-10-20: "when I stretch it I want the model stretched too, to see where the bridge ends"): its stored model is
// the unbuilt bridge - a clay pad at each end, the far one at sections x 40 cm (game: length = NeedColumnNum x 40). Everything at the far end moves
// the ends where the game puts them (user 2026-10-21: "I need the ends to be completely the same"; game screenshot: the end on a post lies LEVEL):
// GBridge_From at the bridge's point; GBridge_To moved by the game (0x1903390) to the bridge's point + 40 cm x sections along the bridge's own (tilted)
// Y axis; both ends lie level - only the bridge's turn (yaw), the far one turned 180 more (every game bridge's level data: pad Z axis straight up also
// on the sloped ones, e.g. Serene Shores -2.4 deg).
function padM(t, n) {                               // t = { pitch, yaw, roll }, n = 0: the start, else the far end of n sections
  const q = viewQuat(t.pitch || 0, t.yaw || 0, t.roll || 0).invert().multiply(viewQuat(0, (t.yaw || 0) + (n ? 180 : 0), 0));
  const F = new THREE.Matrix4().makeScale(1, -1, 1), M = F.clone().multiply(new THREE.Matrix4().makeRotationFromQuaternion(q)).multiply(F);
  const m = M.transpose().elements.slice(); m[7] = 40 * n; return m.map((v) => +v.toFixed(6));
}
export function resizeBridge(parts, n, t = {}) {
  const pads = (parts || []).filter((p) => /Bridge_BaseArea/.test(p.mesh)); if (pads.length < 2) return null;
  const far = Math.max(...pads.map((p) => p.m[7])); if (!(far > 40)) return null;
  const n0 = Math.round(far / 40), nn = n || n0;
  const d = 40 * (nn - n0);
  return { parts: parts.map((p) => {
    const toSide = p.m[7] > far - 60;
    if (/Bridge_BaseArea/.test(p.mesh)) return { ...p, m: padM(t, toSide ? nn : 0) };
    if (!toSide || !d) return p;
    const m = p.m.slice(); m[7] += d; return { ...p, m };
  }), n0 };
}

// the clay bridge as the Pikmin BUILD it (user 2026-10-21: "the editor showed the unbuilt bridge end but I want the built bridge end"; "I need the
// bridges to be on the millimeter correct in the editor"): exactly what the game's code does (1.1.1, 0x1907250 spawns the columns, 0x19019c0 the ends):
// - both ends: BridgeFlexibleAI.BridgeBaseMesh SM_stg_Bridge_BaseAreaAF in place of the map's BF pads (GBridge_From / GBridge_To), same transform
// - the column parent (GBridgeFlexible ColumnParent, relative Z 15) gets the relative location R * (0, 0, 15) (R = the bridge's own turn, so turned
//   twice in the world); column i = the column template's world location + i * 40 cm (DefaultColumnOffset / 0x801c524) along the bridge's Y axis
// - the columns hang on the column parent; once built its turn is none (0x1905270: the build wobble from Curve_BridgeTilt_Vector ends at 0, a bridge loaded
//   already built is set to 0), so the row runs straight along the bridge to the far end (only a bridge with roll > 0 that you watch being built keeps a
//   level row until the area is loaded again; the game's own sloped bridges all have roll <= 0)
// - the column's mesh SM_stg_Bridge_Line sits at Y 20 inside it (BP_Bridge_Column01); its top 23.95 cm up = flush with the AF ends' top (38.95)
const BRIDGE_DIR = '/Game/Carrot4/Objects/WorkObjects/Bridge/Meshes/';
// a hidden (deep) dig spot: nothing shows in the game, so the editor marks it clearly (user 2026-10-22: "the hidden object should be a lot clearer
// otherwise people will miss it"): a bright ring + see-through disc on the ground (seen through it) and a short pole with a diamond on top
const HID = '#ffd23f';
function hiddenSpot(r) {
  const g = new THREE.Group(); g.userData.hiddenSpot = true;
  const top = { depthTest: false, transparent: true };
  const ring = new THREE.Mesh(new THREE.RingGeometry(r - 6, r, 48), new THREE.MeshBasicMaterial({ color: HID, side: THREE.DoubleSide, opacity: 0.95, ...top }));
  const disc = new THREE.Mesh(new THREE.CircleGeometry(r - 6, 48), new THREE.MeshBasicMaterial({ color: HID, side: THREE.DoubleSide, opacity: 0.22, ...top }));
  ring.position.z = disc.position.z = 3; ring.renderOrder = disc.renderOrder = 9;
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(2.5, 2.5, 120, 6), new THREE.MeshBasicMaterial({ color: HID }));
  pole.rotation.x = Math.PI / 2; pole.position.z = 60;
  const tip = new THREE.Mesh(new THREE.OctahedronGeometry(14), new THREE.MeshBasicMaterial({ color: HID }));
  tip.position.z = 130;
  g.add(disc, ring, pole, tip);
  return g;
}

export function builtBridge(parts, n, pitch = 0, yaw = 0, roll = 0) {
  const pads = (parts || []).filter((p) => /Bridge_BaseAreaBF$/.test(p.mesh) && p.kind === 'visual'); if (pads.length < 2 || !n) return null;
  const out = parts.filter((p) => !(p.kind === 'visual' && (/Bridge_BaseAreaBF$|Shizai/.test(p.mesh))));
  const far = Math.max(...pads.map((p) => p.m[7]));
  for (const p of pads) out.push({ ...p, mesh: BRIDGE_DIR + 'stg_Bridge_BaseAreaAF/SM_stg_Bridge_BaseAreaAF', built: true, m: padM({ pitch, yaw, roll }, p.m[7] > far - 60 ? n : 0) });
  const d2r = THREE.MathUtils.degToRad, r = d2r(+roll || 0), p = d2r(+pitch || 0), y = d2r(+yaw || 0);
  const SR = Math.sin(r), CR = Math.cos(r), SP = Math.sin(p), CP = Math.cos(p), SY = Math.sin(y), CY = Math.cos(y);
  const px = -15 * (CR * SP * CY + SR * SY), py = 15 * (CY * SR - CR * SP * SY), pz = 15 * CR * CP;   // R * (0, 0, 15) (FRotationMatrix Z axis)
  for (let i = 0; i < n; i++) out.push({ kind: 'visual', built: true, mesh: BRIDGE_DIR + 'stg_Bridge_Line/SM_stg_Bridge_Line',
    m: [1, 0, 0, px, 0, 1, 0, py + 40 * i + 20, 0, 0, 1, pz, 0, 0, 0, 1] });
  return out;
}

// a climbing wall n sections high (S88): every game level stores the top pad (BP_Wall_To) at (0, 20, 40 n + 37.5) and the climbing collision
// stretched n times; built, the BF pads become the AF ones (BuildWallFlexibleAI WallBaseList) and the columns (SM_stg_Wall_Line, 40 cm each,
// BP_Wall_Column01 from z 50) stand between them; the raw material (Shizai) is used up
const WALL_DIR = '/Game/Carrot4/Objects/WorkObjects/Wall/Meshes/';
// Bumbershroom (user 2026-12-05: "the bumbershroom pot is in the ground in the editor also the bumbershroom itself is to heigh. Make it go until the
// top reaches the red navmesh part"): the model file is the rest pose (cap top 2 m up); in the level the game's own cap collision (COL_..._Body) sits
// at its grown height - its top (+20 cm) = the red navmesh over every game Bumbershroom (Area002 107-119 cm, Area006 95-131). The cap and the stalk's top
// ring come down to it; the broken-pot pieces (only after it breaks) are hidden; the pot stands on the ground (its bottom was 10 cm under the point)
export function bumbershroomParts(parts) {
  const body = parts.find((p) => /COL_stg_OoAshibaKinoko_Body$/.test(p.mesh));
  return parts.filter((p) => !/TsuboS_hahen$/.test(p.mesh)).map((p) => {
    if (/SK_stg_OoAshibaKinoko$/.test(p.mesh) && body) return { ...p, capTop: body.m[11] + 20 };
    if (p.kind === 'visual' && /_Tsubo[BS]$/.test(p.mesh)) { const m = p.m.slice(); m[11] += 10; return { ...p, m }; }
    return p;
  });
}
const _capDown = new Map();
function capDown(geo, top) {                  // top: where the cap's top belongs (the part's own space, cm)
  const key = geo.uuid + ':' + Math.round(top); if (_capDown.has(key)) return _capDown.get(key);
  const g = geo.clone(); g.computeBoundingBox(); const dz = top - g.boundingBox.max.z, pos = g.attributes.position;
  if (Math.abs(dz) > 1) { for (let i = 0; i < pos.count; i++) if (pos.getZ(i) > 100) pos.setZ(i, pos.getZ(i) + dz); pos.needsUpdate = true; g.computeBoundingBox(); g.computeBoundingSphere(); }
  _capDown.set(key, g); return g;
}
export function resizeWall(parts, n, built) {
  const to = (parts || []).filter((p) => /Wall_Base\w+BF_To$/.test(p.mesh)); if (!to.length || !n) return null;
  const n0 = Math.round((to[0].m[11] - 37.5) / 40);
  const out = [];
  for (const p of parts) {
    if (built && p.kind === 'visual' && /Shizai/.test(p.mesh)) continue;
    let q = p;
    if (/Wall_Base\w+BF_To(_G)?$|COL_stg_Wall_Line_W$/.test(p.mesh)) { const m = p.m.slice(); m[11] = 40 * n + 37.5; q = { ...p, m }; }
    if (built && p.kind === 'visual' && /Wall_Base\w+BF_(From|To)$/.test(p.mesh)) { const nm = p.mesh.split('/').pop().replace('BF_', 'AF_'); q = { ...q, mesh: WALL_DIR + nm.replace(/^SM_/, '') + '/' + nm, built: true }; }
    out.push(q);
  }
  if (built) for (let i = 0; i < n; i++) out.push({ kind: 'visual', built: true, mesh: WALL_DIR + 'stg_Wall_Line/SM_stg_Wall_Line', m: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 50 + 40 * i, 0, 0, 0, 1] });
  return { parts: out, n0 };
}

export function timeVisible(e, f) {
  if (f === null || f === undefined) return true;
  const p = e.props || {};
  const night = (p.birthCond || []).some((c) => /Night/.test(c));
  const act = p.activity || '';
  if (f === 'day') return !night && !/Nighttime/.test(act);
  return !/Daytime/.test(act) && (!night || (p.nightMission ?? 0) === f);
}

export const CAT_STYLE = {
  Enemy: { c: '#e5604f', r: 70, hgt: 120 }, Treasure: { c: '#e0b341', r: 35, hgt: 55 }, Onion: { c: '#e88f3a', r: 170, hgt: 330 },
  Pod: { c: '#4fd0c0', r: 120, hgt: 200 }, Gimmick: { c: '#b074d8', r: 60, hgt: 80 }, Obstacle: { c: '#9aa6b2', r: 80, hgt: 140 },
  Plant: { c: '#6fbf5a', r: 40, hgt: 90 }, Pellet: { c: '#4aa3df', r: 25, hgt: 40 }, Mushroom: { c: '#e88fb0', r: 40, hgt: 60 },
  Egg: { c: '#f0e6d2', r: 50, hgt: 70 }, Camp: { c: '#a07840', r: 90, hgt: 90 }, NPC: { c: '#7fd1ff', r: 40, hgt: 100 },
  Pikmin: { c: '#ff8080', r: 14, hgt: 40 }, Item: { c: '#ffd36b', r: 30, hgt: 40 }, Sound: { c: '#80ffd4', r: 60, hgt: 30 }, Object: { c: '#c0c0c0', r: 60, hgt: 80 },
  LostItem: { c: '#d0a0ff', r: 30, hgt: 40 }, Marker: { c: '#ffffff', r: 40, hgt: 220 }, Other: { c: '#888888', r: 50, hgt: 60 }, Mesh: { c: '#d7d2c8', r: 60, hgt: 60 },
};
// S100 (user 2026-10-24: "it renders dark in the editor but has the normal texture in game"): the castle models of sandspire-bay (made by a script)
// have every triangle wound the other way than its normal - the editor then shows their back side, turns the normal inward and lights them
// from inside (grey-dark whatever the light). The game's import copes, so here: per model, the flat faces vote which one points up (the
// winding or the stored normals) and the other is corrected for every triangle that disagrees. Models that are already right stay as they are.
export function fixFacing(pos, nor, idx) {
  const nf = idx.length / 3, bad = [];
  let windUp = 0, normUp = 0, flat = 0;
  for (let f = 0; f < nf; f++) {
    const a = idx[f * 3] * 3, b = idx[f * 3 + 1] * 3, c = idx[f * 3 + 2] * 3;
    const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2], vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2];
    const cx = uy * vz - uz * vy, cy = uz * vx - ux * vz, cz = ux * vy - uy * vx, cl = Math.hypot(cx, cy, cz) || 1;
    const nx = nor[a] + nor[b] + nor[c], ny = nor[a + 1] + nor[b + 1] + nor[c + 1], nz = nor[a + 2] + nor[b + 2] + nor[c + 2];
    if (cx * nx + cy * ny + cz * nz < 0) bad.push(f);
    if (Math.abs(cz) / cl > 0.9) { flat++; if (cz > 0) windUp++; if (nz > 0) normUp++; }
  }
  if (!bad.length) return 0;
  const trustNormals = flat ? normUp >= windUp : bad.length > nf / 2;
  if (trustNormals) for (const f of bad) { const t = idx[f * 3 + 1]; idx[f * 3 + 1] = idx[f * 3 + 2]; idx[f * 3 + 2] = t; }
  else { const done = new Set(); for (const f of bad) for (let k = 0; k < 3; k++) { const v = idx[f * 3 + k]; if (done.has(v)) continue; done.add(v); nor[v * 3] = -nor[v * 3]; nor[v * 3 + 1] = -nor[v * 3 + 1]; nor[v * 3 + 2] = -nor[v * 3 + 2]; } }
  return bad.length;
}

export const VOLUME_STYLE = {
  water: '#3b78c9', lava: '#e8541a', poison: '#7a3fa8', electric: '#f2e43a', fire: '#e5604f', airwall: '#ffffff', killplane: '#ff2222',
  camera: '#4aa3df', navmodifier: '#2fbf8a', drone: '#9aa6b2', sound: '#80ffd4', gas: '#c8e86a',
};

// Unreal pitch / yaw / roll (degrees) -> the view's turn (the view mirrors Y: M_view = F * M_game * F, F = diag(1, -1, 1))
// the other way round: a view-space rotation -> the game's pitch / yaw / roll in degrees (UE FRotationMatrix axes: X = (cP cY, cP sY, sP),
// Y.z = -sR cP, Z.z = cR cP) - used by the rotate handle so its tilt rings set the tilt (user 2026-10-20)
export function ueRotOf(q) {
  const F = new THREE.Matrix4().makeScale(1, -1, 1), u = F.clone().multiply(new THREE.Matrix4().makeRotationFromQuaternion(q)).multiply(F).elements;
  const d = THREE.MathUtils.radToDeg;
  const yaw = d(Math.atan2(u[1], u[0])), pitch = d(Math.atan2(u[2], Math.hypot(u[0], u[1]))), roll = d(Math.atan2(-u[6], u[10]));
  return { pitch, yaw, roll };
}
export function viewQuat(pitch, yaw, roll) {
  const r = THREE.MathUtils.degToRad;
  const sp = Math.sin(r(pitch) / 2), cp = Math.cos(r(pitch) / 2), sy = Math.sin(r(yaw) / 2), cy = Math.cos(r(yaw) / 2), sr = Math.sin(r(roll) / 2), cr = Math.cos(r(roll) / 2);
  const q = new THREE.Quaternion(cr * sp * sy - sr * cp * cy, -cr * sp * cy - sr * cp * sy, cr * cp * sy - sr * sp * cy, cr * cp * cy + sr * sp * sy);   // FRotator::Quaternion
  const m = new THREE.Matrix4().makeRotationFromQuaternion(q), F = new THREE.Matrix4().makeScale(1, -1, 1);
  return new THREE.Quaternion().setFromRotationMatrix(F.clone().multiply(m).multiply(F));
}
// decoration / scenery: the cave tiles' little decorations (cavetiles.js) and placed scenery models (rocks, plants, pebbles ...)
// the grid (user 2026-11-30): 50 cm steps, on unless the toolbar's button says Free move (kept per computer)
export const GRID = 50;
export function snapOn() { if (S.snapOn === undefined) { try { S.snapOn = localStorage.getItem('p4me.snap') !== '0'; } catch (e) { S.snapOn = true; } } return S.snapOn; }
export function setSnapOn(v) { S.snapOn = !!v; try { localStorage.setItem('p4me.snap', v ? '1' : '0'); } catch (e) { /* not kept */ } }
export const snapXY = (x, y) => (snapOn() ? [Math.round(x / GRID) * GRID, Math.round(y / GRID) * GRID] : [x, y]);
export const isDecor = (e) => !!e && ((e.props && e.props.tile && e.props.tile.kind === 'DC') || e.kind === 'prop');
export class Entities {
  constructor(vp, tv) {
    this.vp = vp; this.tv = tv;
    // how high the game itself places gates and walls above the floor (backend class_lift: median of the game's copies) - wins over the model guess
    this._gameLift = new Map(); fetch('/api/class-lift').then((x) => x.json()).then((r) => { for (const [k, v] of Object.entries(r || {})) { this._gameLift.set(k, v); if (this._lift) this._lift.set(k, v); } }).catch(() => {});
    on('dirty', (w) => { if (w === 'height') this._camGuardGen = (this._camGuardGen || 0) + 1; });      // S95: the camera shell follows your ground
    on('saved', () => { if (this.showInvisible) this.showCameraGuard(true); });
    on('project-opened', () => { if (this._camGuard) this._camGuard.visible = false; if (this.showInvisible) setTimeout(() => this.showCameraGuard(true), 500); });
    this.group = new THREE.Group(); vp.world.add(this.group);
    this.volGroup = new THREE.Group(); vp.world.add(this.volGroup);
    this.pathGroup = new THREE.Group(); vp.world.add(this.pathGroup);
    this.hidePaths = true; this.hideTriggers = true;          // the top bar's Hide paths / Hide triggers start on (user 2026-12-03); Show navmesh (main.js) starts off
    this.ghost = new THREE.Group(); vp.world.add(this.ghost);          // read-only entities of a loaded game map
    this.proxies = new Map();
    this.pivot = new THREE.Object3D(); vp.scene.add(this.pivot);
    this.gizmo = new TransformControls(vp.camera, vp.renderer.domElement);
    this.gizmo.setSize(0.9); this.gizmo.addEventListener('dragging-changed', (e) => { vp.controls.enabled = !e.value && vp.mode === 'orbit'; this.dragging = e.value; if (e.value) this._dragStart(); else this._dragEnd(); });
    this.gizmo.addEventListener('objectChange', () => this._dragMove());
    this.setSnap();
    vp.scene.add(this.gizmo);
    this.gizmo.visible = false;
    this.labels = false;
    this.hidden = new Set(); this.locked = new Set();
    this.selBox = new THREE.Group(); vp.scene.add(this.selBox);
    this.meshCache = new Map();
    this.pictures = true;
    this._lift = new Map(); this._visSnapEnts = new Set();
    this._top = new Map();              // per object type: how far its model reaches above its point (deep dig spots put it all under the ground)             // per object type: how high its point stands above the ground (from its parts)
    this.realModels = true;            // enemies, treasures and objects drawn with their own game model (falls back to the symbol)
    this.showInvisible = false;        // invisible blocking blocks (GOjamaBlockAir) are hidden until View ▸ Show invisible blocks & walls
    this.hideSound = false; try { this.hideSound = localStorage.getItem('p4me.hidesound') === '1'; } catch (err) { /* default: shown */ }
    this.hideBoxes = false; try { this.hideBoxes = localStorage.getItem('p4me.hideboxes') === '1'; } catch (err) { /* default: shown */ }
    this._models = new Map(); this._pend = new Set(); this._pendP = null;
    this.textures = true;               // the models' own base-colour textures (View ▸ Model textures)
    this._modelInfo = new Map(); this._texCache = new Map();
    on('selection', () => this.refreshSelection());
  }

  // ---- proxies -----------------------------------------------------------------------------------------------
  styleOf(e) { return CAT_STYLE[e.marker ? 'Marker' : (e.kind === 'mesh' || e.kind === 'prop' || e.kind === 'module') ? 'Mesh' : e.category] || CAT_STYLE.Other; }
  makeProxy(e) {
    const st = this.styleOf(e);
    const g = new THREE.Group();
    if (DIG_RE.test(e.cls || '')) {                   // a dig spot: its soil mound, nothing else (no box, pole or picture); a deep one shows nothing in the game
      const [r, hgt] = digMound(e.cls);
      if (/GExcavationUnder/.test(e.cls)) {
        g.add(hiddenSpot(r));
        const hit = new THREE.Mesh(new THREE.CircleGeometry(r, 24), new THREE.MeshBasicMaterial({ visible: false })); g.add(hit);   // still clickable
      } else { const m = moundMesh(r, hgt, e.cls); g.add(m); this._digLook(e, m, r); }
      g.userData = { entityId: e.id }; g.traverse((o) => { o.userData.entityId = e.id; o.userData.mound = true; });
      this.applyTransform(e, g); if (this.labels) this._label(e, g);
      return g;
    }
    const hidden = INVISIBLE_HELPER.test(e.cls || '');               // invisible walls / blocks / camera blockers: translucent red when shown
    const mat = new THREE.MeshStandardMaterial({ color: hidden ? '#ff3b5c' : st.c, transparent: true, opacity: hidden ? 0.35 : 0.88, roughness: 0.6, depthWrite: !hidden });
    let body;
    if (e.marker) {
      body = new THREE.Mesh(new THREE.ConeGeometry(st.r, st.hgt, 4), mat); body.rotation.x = Math.PI / 2; body.position.z = st.hgt / 2;
      const ring = new THREE.Mesh(new THREE.TorusGeometry(st.r * 1.6, 5, 6, 24), new THREE.MeshBasicMaterial({ color: st.c })); g.add(ring);
    } else if (e.kind === 'module') {
      body = new THREE.Group(); this._loadModule(e, body);
    } else if (e.kind === 'mesh' || e.kind === 'prop') {
      body = new THREE.Group();
      this._loadMeshInto(e, body, mat).catch(() => {          // a model the game files do not have (2026-10-30: an uncaught 'mesh export failed'): said once, the object stays
        this._noModel ||= new Set(); const k = e.meshPkg || e.meshId;
        if (!this._noModel.has(k)) { this._noModel.add(k); log('model not found: ' + String(k).split('/').pop() + ' (' + (e.name || e.id) + ' stays in the level, drawn as an empty spot)', 'warn'); }
      });
    } else if (['Enemy', 'NPC', 'Pikmin', 'Treasure', 'Pellet', 'Item'].includes(e.category)) {
      body = new THREE.Mesh(new THREE.CapsuleGeometry(st.r * 0.5, Math.max(st.hgt - st.r, 1), 4, 10), mat); body.rotation.x = Math.PI / 2; body.position.z = st.hgt / 2;
    } else {
      body = new THREE.Mesh(new THREE.BoxGeometry(st.r * 1.4, st.r * 1.4, st.hgt), mat); body.position.z = st.hgt / 2;
    }
    g.add(body);
    if (/\/GSprinkler\./.test(e.cls || '')) {        // the wet ground it makes when it runs: its own decal (MI_eft_Sprinkler_Wet00, 6.5 m, 60 cm under it) - in the game every sprinkler has it
      const wet = new THREE.Mesh(new THREE.CircleGeometry(325, 48), new THREE.MeshBasicMaterial({ color: '#24323d', transparent: true, opacity: 0.45, depthWrite: false, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -3 }));
      wet.position.z = -55; wet.renderOrder = 2; wet.raycast = () => {}; wet.userData.wetDecal = true; g.add(wet);
    }
    // forward arrow (+X in game space) so the yaw is visible
    const arrow = new THREE.Mesh(new THREE.ConeGeometry(st.r * 0.28, st.r * 0.8, 8), new THREE.MeshBasicMaterial({ color: '#ffffff' }));
    arrow.rotation.z = -Math.PI / 2; arrow.position.set(st.r * 0.95, 0, Math.min(st.hgt * 0.5, 40));
    const scenery = e.kind === 'prop' || e.kind === 'mesh' || e.kind === 'module';          // rocks, plants, shells, cave tiles and their decorations: no facing arrow or pole (hundreds of them hid the level: S71; the white arrows on every cave decoration, user 2026-11-17)
    if (!hidden && !scenery) g.add(arrow);   // walls have no facing
    // pole so it can be seen from far away
    const pole = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 0, st.hgt + 250)]), new THREE.LineBasicMaterial({ color: st.c, transparent: true, opacity: 0.4 }));
    if (!hidden && !scenery) g.add(pole);
    let spr = null;
    if (this.decorate && this.pictures && e.cls && !e.marker && !hidden) {          // the object's picture floats above it (also clickable)
      const it = findItem(e.cls); const tex = it && iconTexture(it);
      if (tex) {
        spr = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true }));
        const sc = e.scale || [1, 1, 1], sz = Math.max(90, st.r * 1.8);                  // the group is scaled with the object: keep the picture its normal size
        spr.scale.set(sz / (sc[0] || 1), sz / (sc[2] || 1), 1); spr.position.z = (st.hgt + sz * 0.7) / (sc[2] || 1); spr.renderOrder = 12; g.add(spr);
      }
    }
    const model = this.realModels && e.cls && !e.marker && !['mesh', 'prop', 'module'].includes(e.kind) ? (findItem(e.cls) || {}).model : null;
    // the object's real look: all its parts (pillars, segments, bridge pieces ...) from its own copy in the game map, else from the type's copy in any
    // game map (backend/assembly.py); treasures and enemies keep their own model (user 2026-10-20)
    const asm = this.realModels && e.cls && !e.marker && !['mesh', 'prop', 'module'].includes(e.kind) && !['Treasure', 'Enemy'].includes(e.category) && !/\/Teki\//.test(e.cls)
      && !(model && model.stand);                      // paper bags: the level holds the FALLEN bag; the library model stands it up
    const look = e.kind === 'game' && e.props && e.props.look && Array.isArray(e.props.look.parts) && e.props.look.parts.length ? e.props.look : null;
    const loading = look && this.realModels ? this._attachLook(e, g, look, [body, arrow, spr])
      : asm ? this._attachAssembly(e, g, model, [body, arrow, spr])
      : model && model.mesh ? this._attachModel(e, g, model, [body, arrow, spr]) : null;
    g.userData = { entityId: e.id };
    if (loading) {                       // the loading bar (loadbar.js) counts objects whose model is still on its way: 1 = loading, 2 = finished (or failed)
      g.userData.modelLoad = 1; const ud = g.userData;
      Promise.resolve(loading).catch(() => {}).finally(() => { ud.modelLoad = 2; });
    }
    if (e.category === 'Enemy' && e.props && e.props.ambush) {        // falls from above when the Captain comes this close: the circle on the ground
      const r = +e.props.ambush.r || 600, hgt = +e.props.ambush.h || 600, pts = [];
      for (let k = 0; k <= 64; k++) { const t = k / 64 * Math.PI * 2; pts.push(new THREE.Vector3(Math.cos(t) * r, Math.sin(t) * r, 8)); }
      const ring = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: '#ff9f43' }));
      const disc = new THREE.Mesh(new THREE.CircleGeometry(r, 64), new THREE.MeshBasicMaterial({ color: '#ff9f43', transparent: true, opacity: 0.14, depthWrite: false, side: THREE.DoubleSide }));
      disc.position.z = 6;
      const drop = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 0, hgt)]), new THREE.LineDashedMaterial({ color: '#ff9f43', dashSize: 25, gapSize: 15 }));
      drop.computeLineDistances();                 // the height it falls from
      for (const o of [ring, disc, drop]) { o.raycast = () => {}; o.userData.ambush = true; g.add(o); }
    }
    const bi = e.props && e.props.buried ? buryInfo(e) : null;
    if (bi) {                                  // a thing you bury: the dig spot is made at its point at build time and the thing sits on top: drawn the same way here
      const k = e.props.digSize || bi.size, [r, hgt] = digMound('/GExcavation' + k + '.GExcavation' + k + '_C');
      const under = DIG_UNDER[k] ?? -5;            // the build puts the dig spot this far under the floor and the thing dz over the spot
      const lift = new THREE.Group(); lift.position.z = under + this.buryDz(e, k); lift.userData.buryLift = true;
      for (const c of [...g.children]) { g.remove(c); lift.add(c); }
      g.add(lift); g.userData.holder = lift;
      if (!/^Under/.test(k) && e.props.digLook !== 'none') { const m = moundMesh(r, hgt, '/GExcavation' + k + '.GExcavation' + k + '_C'); m.position.z = under; g.add(m); this._digLook(e, m, r); }
      else {                                       // deep spot: in the game the ground shows nothing (user screenshots 2026-10-21) - marked clearly here (hiddenSpot)
        const o = hiddenSpot(r); o.traverse((x) => { x.raycast = () => {}; }); g.add(o);
      }
    }
    if (e.category === 'Treasure' && e.props && ['Branch', 'Small'].includes(e.props.hung) && !e.props.buried) {   // hung from a rope: the game's rope object above
      const rn = e.props.hung === 'Branch' ? 'GRopeBranch' : 'GRopeBranchSmall';                                    // it, at the height the build puts it (placements.py)
      const rc = ((S.catalog || []).find((c) => new RegExp('/' + rn + '\\.').test(c.cls)) || {}).cls, rm = rc && (findItem(rc) || {}).model;
      if (rm && rm.mesh) { const rg = new THREE.Group(); rg.position.z = e.props.hung === 'Branch' ? 110 : 87; rg.userData.rope = true; g.add(rg); this._attachModel(e, g, rm, [], rg); }
    }
    g.traverse((o) => { o.userData.entityId = e.id; });
    this.applyTransform(e, g);
    if (this.labels) this._label(e, g);
    if (e.marker === 'note') this._note(e, g);                 // S126: a note's text is always shown
    if (e.props && e.props.apex) this._apexTag(e, g);            // user 2026-11-11: an Apex creature in its Pikmin 3 look looked like the stand-in it replaced
    if (/\/GPressFloor\./.test(e.cls || '')) this._sandArea(e, g);   // the sinking sand: its real area (the game draws it; the editor had only a dot)
    return g;
  }
  // the object's own game model in place of the symbol: converted once (batched), shared geometry, tinted by category
  modelGeo(pkg) {
    if (this._models.has(pkg)) return this._models.get(pkg);
    this._pend.add(pkg);
    if (!this._pendP) this._pendP = new Promise((res) => setTimeout(async () => {
      const list = [...this._pend]; this._pend = new Set(); this._pendP = null;
      const todo = list.filter((p) => !this.meshCache.has('g:' + p));
      for (let i = 0; i < todo.length; i += 40) { try { await api.prepareProps(todo.slice(i, i + 40)); } catch (err) { /* some cannot be converted */ } }
      if (this.textures) {
        for (let i = 0; i < list.length; i += 60) {
          try {
            const inf = await fetch('/api/model-info', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ pkgs: list.slice(i, i + 60) }) }).then((r) => r.json());
            for (const [k, v] of Object.entries(inf || {})) this._modelInfo.set(k, v);
          } catch (err) { /* no textures: tinted models */ }
        }
      }
      res();
    }, 80));
    const p = this._pendP.then(() => this.gameGeo(pkg));
    this._models.set(pkg, p);
    p.catch(() => {                       // a model that did not load (busy disk, conversion hiccup) is not remembered as missing: tried again on the next redraw
      if (this._models.get(pkg) === p) this._models.delete(pkg);
      this._retry ||= setTimeout(() => { this._retry = null; for (const e of (S.project ? S.project.entities : [])) { const g = this.proxies.get(e.id); if (g && !g.userData.hasModel && (findItem(e.cls) || {}).model) { this.remove(e.id); this.add(e); } } }, 20000);
    });
    return p;
  }
  modelMat(e) {
    const k = 'mat:' + (e.category || 'Other');
    if (!this.meshCache.has(k)) this.meshCache.set(k, new THREE.MeshStandardMaterial({ color: new THREE.Color(this.styleOf(e).c).lerp(new THREE.Color('#d8d4cc'), 0.45), roughness: 0.7, metalness: 0.05, side: THREE.DoubleSide }));
    return this.meshCache.get(k);
  }
  async gateLength(e) {            // {n0: units as placed / as the type comes, n: now} or null when it has no segments
    const parts = (this.instParts && this.instParts.get(e.id)) || await this.classAssembly(e.cls);
    const rz = parts ? resizeGate(parts, 0) : null;
    return rz ? { n0: rz.n0, n: (e.props && e.props.wallNum) || rz.n0 } : null;
  }
  refreshGates() {                  // after undo / redo: gates whose length changed are drawn again
    for (const e of (S.project ? S.project.entities : [])) {
      if (!/VarGate|TriggerDoor/.test(e.cls || '')) continue;
      const g = this.proxies.get(e.id); if (g && (g.userData.wallNum || 0) !== ((e.props && e.props.wallNum) || 0)) { this.remove(e.id); this.add(e); }
    }
    this.refreshPickables();
  }
  classAssembly(cls) {
    this._asm ||= new Map();
    if (!this._asm.has(cls)) this._asm.set(cls, fetch('/api/assembly?cls=' + encodeURIComponent(cls)).then((r) => r.json()).then((r) => (r && r.parts) || null).catch(() => null));
    return this._asm.get(cls);
  }
  async _attachWalls(e, g, walls) {          // an object that is only invisible walls (air wall boxes): its symbol stays, the walls show with 'Hidden walls'
    const F = new THREE.Matrix4().makeScale(1, -1, 1);
    const geos = await Promise.all(walls.map((p) => this.modelGeo(p.mesh).catch(() => null)));
    if (this.proxies.get(e.id) !== g) return;
    walls.forEach((p, i) => { if (!geos[i]) return; const m = new THREE.Mesh(geos[i], this._partMat('wall')); m.matrixAutoUpdate = false; m.matrix.copy(F.clone().multiply(new THREE.Matrix4().set(...p.m)).multiply(F)); m.userData.ueBase = m.matrix.clone(); m.userData.entityId = e.id; m.userData.model = true; m.userData.invisibleWall = true; m.visible = !!this.showInvisible; g.add(m); }); this._ueScale(e, g);
  }
  _partMat(k) {
    const key = 'pm:' + k;
    if (!this.meshCache.has(key)) this.meshCache.set(key, k === 'wall' ? new THREE.MeshBasicMaterial({ color: '#ff3b5c', transparent: true, opacity: 0.3, side: THREE.DoubleSide, depthWrite: false })
      : new THREE.MeshStandardMaterial({ color: '#3d86b8', roughness: 0.2, transparent: true, opacity: 0.6, side: THREE.DoubleSide, depthWrite: false }));
    return this.meshCache.get(key);
  }
  async _attachAssembly(e, g, model, placeholders) {
    const own = this.instParts && this.instParts.get(e.id);
    let parts = await (own || this.classAssembly(e.cls));          // always wait: makeProxy registers the new proxy only after it returns
    if (this.proxies.get(e.id) !== g) return;
    const rz = parts && /VarGate|TriggerDoor/.test(e.cls) ? resizeGate(parts, e.props && e.props.wallNum) : null;          // (2026-11-17 switch doors / numbered gates too)
    if (rz) { parts = rz.parts; g.userData.wallNum0 = rz.n0; }
    const rb = parts && /BridgeFlexible/.test(e.cls) ? resizeBridge(parts, e.props && e.props._bridgeN, { pitch: (e.tilt || [0, 0])[0], yaw: e.yaw || 0, roll: (e.tilt || [0, 0])[1] }) : null;
    if (rb) parts = rb.parts;
    if (rb && S.builtBridges !== false) parts = builtBridge(parts, (e.props && e.props._bridgeN) || rb.n0, (e.tilt || [0, 0])[0], e.yaw || 0, (e.tilt || [0, 0])[1]) || parts;     // shown as the Pikmin build it
    g.userData.bridgeN = (e.props && e.props._bridgeN) || 0;
    const rw = parts && /WallFlexible/.test(e.cls) ? resizeWall(parts, (e.props && e.props._wallN) || 0, S.builtBridges !== false) : null;
    if (rw) parts = rw.parts;
    g.userData.wallN = (e.props && e.props._wallN) || 0;
    if (rz && !own && e.props && !e.props.wallNum && !e.props._source) { e.props.wallNum = rz.n0; markDirty('json'); }      // not from this map: the build writes the length you see
    g.userData.wallNum = (e.props && e.props.wallNum) || 0;
    if (parts && /OoAshibaKinoko/.test(e.cls)) parts = bumbershroomParts(parts);
    const vis = (parts || []).filter((p) => p.kind === 'visual' || /AirWall/i.test(p.mesh));     // + its invisible air walls (shown with 'Hidden walls')
    if (!vis.some((p) => p.kind === 'visual')) { if (model && model.mesh) return this._attachModel(e, g, model, placeholders); if (vis.length) return this._attachWalls(e, g, vis); return; }
    const F = new THREE.Matrix4().makeScale(1, -1, 1);
    const geos = await Promise.all(vis.map((p) => this.modelGeo(p.mesh).catch(() => null)));
    if (this.proxies.get(e.id) !== g) return;
    const holder = new THREE.Group();
    vis.forEach((p, i) => {
      let geo = geos[i]; if (!geo) return;
      if (p.capTop != null) geo = capDown(geo, p.capTop - p.m[11]);
      const wall = /AirWall/i.test(p.mesh), water = !wall && WATER_GEO.test(p.mesh);
      const mat = wall ? this._partMat('wall') : water ? this._partMat('water') : (this.texturedMats(p.mesh, geo) || this.modelMat(e));
      const m = new THREE.Mesh(geo, mat);
      m.matrixAutoUpdate = false; m.matrix.copy(F.clone().multiply(new THREE.Matrix4().set(...p.m)).multiply(F)); m.userData.ueBase = m.matrix.clone();
      m.userData.entityId = e.id; m.userData.model = true; m.userData.partMesh = p.mesh;
      if (wall) { m.userData.invisibleWall = true; m.visible = !!this.showInvisible; }      // air walls: invisible in the game, shown with 'Hidden walls'
      if (water) { m.userData.water = true; m.visible = !this.hideWater; m.renderOrder = 6; }     // drawn after the Pikmin floor (3 / 4): water stays easy to see over the navmesh (user 2026-12-03)
      holder.add(m);
    });
    if (!holder.children.length) { if (model && model.mesh) return this._attachModel(e, g, model, placeholders); return; }
    holder.userData.entityId = e.id; holder.userData.assembly = own ? 'own' : 'type';
    // how far its lowest real part is anchored below its point (gate segments / pillars hang 30 cm under it; thin ground plates do not count):
    // placing / 'Drop to ground' lift it by that, so it stands on the ground like in the game (user 2026-10-20: walls sunk in)
    let minZ = Infinity;
    for (const m of holder.children) { if (m.userData.invisibleWall || m.userData.water) continue; m.geometry.computeBoundingBox(); const b = m.geometry.boundingBox.clone().applyMatrix4(m.matrix); if (b.max.z - b.min.z < 15) continue; minZ = Math.min(minZ, m.matrix.elements[14]); }   // the part's anchor (meshes reach a bit into the ground on purpose: the game's gates stand 20-30 cm up)
    const gl = this.gameLiftFor(e.cls), lift = gl !== undefined ? gl : isFinite(minZ) && minZ < -5 ? Math.round(-minZ) : 0;
    this._lift.set(e.cls, lift); g.userData.lift = lift;
    if (e.props && e.props._needLift) { delete e.props._needLift; if (lift) { e.pos[2] += lift; this.applyTransform(e, g); markDirty('json'); } }
    g.add(holder); this._ueScale(e, g);
    for (const o of placeholders) if (o) o.visible = false;
    g.userData.hasModel = true; this.modelGen = (this.modelGen || 0) + 1; this._visSnapSoon();      // L3: checks that measure models recount when more arrive
    if (S.selection && S.selection.includes(e.id)) this.refreshSelection();
  }
  // an Apex creature from a Pikmin 3 map (user 2026-11-11): drawn with its Pikmin 3 model (props.look = the project's copy of it, p3maps._nest_items);
  // the game shows the Apex mod's own model - the host enemy's model would say nothing (a Wollywog for the Meerslug)
  async _attachLook(e, g, look, placeholders) {
    const holder = new THREE.Group(), s = (+look.scale || 1) / (((e.scale || [1])[0]) || 1); holder.scale.set(s, s, s);
    const mat = this.modelMat(e);
    await Promise.all(look.parts.map((p) => this._loadMeshInto({ id: e.id, kind: 'mesh', meshId: p.mesh, props: p.material ? { material: p.material } : {} }, holder, mat).catch(() => {})));
    if (this.proxies.get(e.id) !== g || !holder.children.length) return;
    holder.traverse((o) => { o.userData.entityId = e.id; o.userData.model = true; });
    g.add(holder);
    for (const o of placeholders) if (o) o.visible = false;
    g.userData.hasModel = true; this.modelGen = (this.modelGen || 0) + 1; this._visSnapSoon();
    if (S.selection && S.selection.includes(e.id)) this.refreshSelection();
  }
  async _attachModel(e, g, model, placeholders, into = null) {
    let geo;
    try { geo = await this.modelGeo(model.mesh); } catch (err) { return; }                    // not convertible: the symbol stays
    if (this.proxies.get(e.id) !== g) return;                                                 // rebuilt meanwhile
    const holder = new THREE.Group();
    const m = new THREE.Mesh(geo, this.texturedMats(model.mesh, geo) || this.modelMat(e)); m.userData.entityId = e.id; m.userData.model = true;
    if ([].concat(m.material).some((x) => x && x.userData && x.userData.water)) m.renderOrder = 6;     // water over the Pikmin floor
    holder.add(m);
    holder.position.set(model.loc[0], -model.loc[1], model.loc[2]);                           // the mesh component's offset in the blueprint (game space, Y mirrored)
    // animated (SK_) models are built facing +Y and the game's skeletal mesh component turns them yaw -90 to the actor's +X (measured: the Bulborb's
    // eyes / the duck's beak sit on +Y); static (SM_) models already face +X. Plus the blueprint's own turn (few have one; small tilts are left out).
    // the quarter turn is the characters' (SK_chr_: creatures, NPCs, Pikmin - measured on the Bulborb and the duck). Stage objects (SK_stg_: treasures,
    // gimmicks, pellets, Onions) do not get it (2026-12-03, user: "the bright sword should be in the pile like in the real game": the cocktail
    // picks, the hairpin and the bank cards sit 30 - 45 cm off their point ALONG their own length - their tip / end is the point - which only holds
    // without the turn; with it the sword's offset went sideways and its tilt lifted it 40 cm out of the dig mound)
    const skel = /\/SK_chr_/.test(model.mesh);
    if ((model.rot[0] || 0) || (model.rot[2] || 0)) holder.quaternion.copy(viewQuat(model.rot[0] || 0, (model.rot[1] || 0) + (skel ? -90 : 0), model.rot[2] || 0));   // carry-tunnel slope: Roll -90 (stood like a wheel)
    else holder.rotation.set(0, 0, -THREE.MathUtils.degToRad((model.rot[1] || 0) + (skel ? -90 : 0)));
    if (model.stand) {                    // paper bags: the model file is the FALLEN bag; standing = the quarter turn of its collision parts (Roll 270), no offset
      holder.position.set(0, 0, 0); holder.rotation.set(THREE.MathUtils.degToRad(model.stand[2]), 0, 0);
    }
    holder.scale.set(...model.scale);
    holder.userData.entityId = e.id;
    holder.updateMatrix(); holder.userData.ueBase = holder.matrix.clone();      // sized the game's way (_ueScale)
    // how far the model reaches under its point (a ball or Onion drawn around its middle): 'Drop to ground', placing and dragging keep it that far up, so it
    // rests just on the ground (user 2026-10-21: "a lot more objects have the snap to ground that makes sure they are just above the ground")
    holder.updateMatrix(); geo.computeBoundingBox();
    const bmin = geo.boundingBox.clone().applyMatrix4(holder.matrix).min.z;
    if (!into && !this._lift.has(e.cls)) { const gl = this.gameLiftFor(e.cls); if (gl !== undefined) this._lift.set(e.cls, gl); else if (isFinite(bmin) && bmin < -3) this._lift.set(e.cls, Math.round(-bmin)); }
    const vis = !into && isFinite(bmin) ? (VIS_LEGS.test(model.mesh) ? 'legs' : VIS_SURFACE.test(model.mesh) ? 'surface' : null) : null;
    if (vis) { holder.userData.visSnap = vis; holder.userData.bmin = bmin; holder.userData.ueBase0 = holder.userData.ueBase.clone(); this._visSnapEnts.add(e.id); this._visSnap(e, g, holder); }
    if (!into) { const bmax = geo.boundingBox.clone().applyMatrix4(holder.matrix).max.z; if (isFinite(bmax) && !this._top.has(e.cls)) this._top.set(e.cls, Math.round(bmax)); }
    if (e.props && e.props._needLift) { delete e.props._needLift; const lf = this._lift.get(e.cls) || 0; if (lf && !(e.props.buried)) { e.pos[2] += lf; this.applyTransform(e, g); markDirty('json'); } }
    (into || g.userData.holder || g).add(holder); this._ueScale(e, g);
    if (!into && g.userData.holder && e.props && e.props.buried) g.userData.holder.position.z = this.buryDz(e);
    if (into) { holder.traverse((o) => { o.userData.entityId = e.id; }); return; }
    for (const o of placeholders) if (o) o.visible = false;
    g.userData.hasModel = true; this.modelGen = (this.modelGen || 0) + 1; this._visSnapSoon();      // L3: checks that measure models recount when more arrive
    if (S.selection && S.selection.includes(e.id)) this.refreshSelection();
  }
  // one material per model part, with the part's own base-colour texture (parts without one keep a neutral colour)
  _propInfo(pkg) {                  // the texture info of game props, asked for in batches (a map can have hundreds)
    (this._propWant ||= new Set()).add(pkg);
    this._propP ||= new Promise((res) => setTimeout(async () => {
      const list = [...this._propWant]; this._propWant = new Set(); this._propP = null;
      for (let i = 0; i < list.length; i += 60) {
        try {
          const inf = await fetch('/api/model-info', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ pkgs: list.slice(i, i + 60) }) }).then((r) => r.json());
          for (const [k, v] of Object.entries(inf || {})) this._modelInfo.set(k, v);
        } catch (err) { /* stays grey */ }
      }
      for (const p of list) if (!this._modelInfo.has(p)) this._modelInfo.set(p, []);
      res();
    }, 60));
    return this._propP;
  }
  texturedMats(pkg, geo) {
    const inf = this.textures && this._modelInfo.get(pkg);
    if (!inf || !inf.length || !inf.some((g) => g.tex || g.look)) return null;
    const key = 'tm:' + pkg;
    // every geometry gets the material groups, also when the materials come from the cache (2026-10-27: copies of one model that loaded at the
    // same time each made their own geometry; only the first got groups, and a material list on a geometry without groups draws nothing -
    // 7 of 8 copies of a block or brick, and nearly all repeated grass tufts, were invisible)
    if (!geo.groups.length) inf.forEach((g, i) => geo.addGroup(g.start * 3, g.count * 3, i));
    if (this.meshCache.has(key)) return this.meshCache.get(key);
    const mats = inf.map((g) => {
      if (!g.tex) {                     // no texture: the part's own look (black underside, hidden shadow / effect planes, water, the material's colour)
        if (g.look === 'shadow' || g.look === 'effect') return new THREE.MeshBasicMaterial({ visible: false });
        if (g.look === 'dark') return new THREE.MeshBasicMaterial({ color: '#000000', transparent: true, opacity: 0.35, side: THREE.DoubleSide, depthWrite: false });
        if (g.look === 'black') return new THREE.MeshStandardMaterial({ color: '#16130f', roughness: 1, side: THREE.DoubleSide });
        if (g.look === 'water') { const w = new THREE.MeshStandardMaterial({ color: '#3d86b8', roughness: 0.2, transparent: true, opacity: 0.6, side: THREE.DoubleSide, depthWrite: false }); w.userData.water = true; return w; }
        if (Array.isArray(g.look)) return new THREE.MeshStandardMaterial({ color: new THREE.Color(...g.look), roughness: 0.7, side: THREE.DoubleSide });
        return new THREE.MeshStandardMaterial({ color: '#c8c2b6', roughness: 0.6, side: THREE.DoubleSide });
      }
      let t = this._texCache.get(g.tex);
      if (!t) {
        t = new THREE.TextureLoader().load('/api/model-tex/' + encodeURIComponent(g.tex) + '.png');
        t.flipY = false; t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 4;
        this._texCache.set(g.tex, t);
      }
      return new THREE.MeshStandardMaterial({ map: t, roughness: 0.75, metalness: 0.0, side: THREE.DoubleSide });
    });
    this.meshCache.set(key, mats);
    return mats;
  }
  // invisible game helpers (walls, blocking blocks, camera zones, navigation volumes): nothing you see in the game, hidden until View ▸ Show invisible helpers.
  // Things you edit on purpose (path blockers, quest areas, warps, water) stay visible.
  // game dig spots (user 2026-10-20: "why is there a dig spot over things instead of an option on the object"): the game buries a treasure / Onion /
  // cave entrance with a separate dig-spot object right on it (all game pairs within 35 cm). In the editor the dig spot belongs to that thing: it is not
  // drawn, it moves / turns / is copied / deleted with it, and the thing's Inspector says "Buried". Pairs: nearest non-dig object within 45 cm, 80 cm up / down.
  _digPairs() {
    const E = S.project ? S.project.entities : [], key = E.length + '|' + (S.name || '');
    if (this._dig && this._dig.key === key) return this._dig;
    const own = new Map(), dig = new Map(), DIG = /\/GExcavation\w*\./;
    const others = E.filter((o) => o.cls && !DIG.test(o.cls) && o.category !== 'Enemy' && !INVISIBLE_HELPER.test(o.cls));
    for (const d of E) {
      if (!d.cls || !DIG.test(d.cls)) continue;
      let best = null, bd = 45;
      for (const o of others) {
        const dd = Math.hypot(o.pos[0] - d.pos[0], o.pos[1] - d.pos[1]);
        if (dd < bd && Math.abs(o.pos[2] - d.pos[2]) < 80 && !own.has(o.id)) { bd = dd; best = o; }
      }
      if (best) { own.set(best.id, d.id); dig.set(d.id, best.id); }
    }
    return (this._dig = { key, own, dig });
  }
  digOf(id) { const d = this._digPairs().own.get(id); return d ? entityById(d) : null; }       // the dig spot burying this object
  isOwnedDig(id) { return this._digPairs().dig.has(id); }
  _followDig(e) {
    if (!S.project || !this._digPairs().own.has(e.id)) return;
    this._digPose ||= new Map();
    const last = this._digPose.get(e.id), yaw = +(e.yaw || 0);
    if (last && (last.pos.some((v, k) => v !== e.pos[k]) || last.yaw !== yaw)) {
      const d = this.digOf(e.id);
      if (d) {
        const a = THREE.MathUtils.degToRad(yaw - last.yaw), c = Math.cos(a), sn = Math.sin(a), x = d.pos[0] - last.pos[0], y = d.pos[1] - last.pos[1];
        d.pos = [+(e.pos[0] + x * c - y * sn).toFixed(1), +(e.pos[1] + x * sn + y * c).toFixed(1), +(d.pos[2] - last.pos[2] + e.pos[2]).toFixed(1)];
        d.yaw = +((+(d.yaw || 0)) + yaw - last.yaw).toFixed(3);
        const g = this.proxies.get(d.id); if (g) this.applyTransform(d, g);
      }
    }
    this._digPose.set(e.id, { pos: e.pos.slice(), yaw });
  }
  autoHidden(e) {
    if (!e) return false;
    // cutscene-only points (the game keeps them in the normal Day lists): shown only in a "Cutscene objects" map, written back unchanged (user 2026-10-19)
    if (/\/GDemo[A-Za-z]*\./.test(e.cls || '') && !(S.project && S.project.slot && S.project.slot.mode === 'demo') && !this.showInvisible) return true;
    return (!this.showInvisible && INVISIBLE_HELPER.test(e.cls || '')) || (this.hideWater && WATER_OBJ.test(e.cls || '')) || (this.hideSound && (e.category === 'Sound' || this.groupOf(e) === 'Sound'))
      || (this.hideBoxes && (BOX_OBJ.test(e.cls || '') || e.category === 'Sound'))
      || (this.hideTriggers && TRIGGER_OBJ.test(e.cls || ''))      // the top bar's Hide triggers (2026-12-03)
      || (this.hidePaths && S.tool !== 'waypoint' && isPathPoint(e))     // path anchors (the Armored Cannon Larva's boulder path hangs 10 m up): with Hide paths
      || (this.hideDecor && isDecor(e));      // the Decorations button next to Water (user 2026-11-17: "a button next to water to hide environmental stuff all together")      // S189 View > Show boxes: the game's box objects too (sandspire-bay's 119 water boxes are game objects)
  }
  // S144 View > Show sound objects (user 2026-10-25 "where can I hide the sound view"): the map's background-sound objects and sound boxes only hidden here, remembered
  // S189 View > Show boxes: every box (water, hazards, sound, invisible walls ...) hidden in the editor only, remembered
  setHideBoxes(v) {
    this.hideBoxes = v;
    try { localStorage.setItem('p4me.hideboxes', v ? '1' : '0'); } catch (err) { /* not kept */ }
    for (const e of S.project.entities) { const g = this.proxies.get(e.id); if (g) g.visible = !this.hidden.has(e.id) && !this.autoHidden(e); }
    this.buildVolumes();
  }
  setHideSound(v) {
    this.hideSound = v;
    try { localStorage.setItem('p4me.hidesound', v ? '1' : '0'); } catch (err) { /* not kept */ }
    for (const e of S.project.entities) { const g = this.proxies.get(e.id); if (g) g.visible = !this.hidden.has(e.id) && !this.autoHidden(e); }
    this.buildVolumes();        // the sound boxes too (one rule for every box: buildVolumes; it also keeps a picked box's handles right)
  }
  // Water: hide water / swamp volumes and the map's water surfaces, so what is under them can be clicked and moved
  setHideDecor(v) {
    this.hideDecor = v;
    for (const e of S.project.entities) { const g = this.proxies.get(e.id); if (g) g.visible = !this.hidden.has(e.id) && !this.autoHidden(e); }
  }
  setHideTriggers(v) {             // the top bar's Hide triggers (user 2026-12-03: on at start)
    this.hideTriggers = v;
    emit('hide-changed', 'triggers');
    for (const e of S.project.entities) { const g = this.proxies.get(e.id); if (g) g.visible = !this.hidden.has(e.id) && !this.autoHidden(e); }
    if (v && S.selection.some((id) => TRIGGER_OBJ.test((entityById(id) || {}).cls || ''))) setSelection(S.selection.filter((id) => !TRIGGER_OBJ.test((entityById(id) || {}).cls || '')));
    this.refreshPickables && this.refreshPickables();
  }
  // the top bar's Hide paths (user 2026-12-03, on at start): every line / dot of the paths layer except the Pikmin floor (navmesh) pieces. In the Pikmin paths tool its paths always show (that is where you edit them).
  applyPathVis() {
    const editing = S.tool === 'waypoint';
    if (S.project) for (const e of S.project.entities) {                // enemy path anchors follow Hide paths too
      if (!isPathPoint(e)) continue;
      const g = this.proxies.get(e.id); if (g) g.visible = !this.hidden.has(e.id) && !this.autoHidden(e);
    }
    for (const o of this.pathGroup.children) {
      const floor = o.userData.wpFloor || o.userData.deckFloor || o.userData.objFloor;
      o.visible = floor ? true : (editing || !this.hidePaths);          // the floor: the top bar's Show navmesh (main.js navButton) decides if it is drawn
    }
  }
  setHidePaths(v) { this.hidePaths = v; this.applyPathVis(); }
  setHideWater(v) {
    this.hideWater = v;
    for (const e of S.project.entities) { const g = this.proxies.get(e.id); if (g) g.visible = !this.hidden.has(e.id) && !this.autoHidden(e); }
    this.ghost.traverse((o) => { if (o.userData.water) o.visible = !v; });
    this.group.traverse((o) => { if (o.userData.water && o.userData.model) o.visible = !v; });
    this.buildVolumes();     // S153 your own water boxes too (one rule for every box: buildVolumes)
    this.vp.helpers.traverse((o) => { if (o.userData && o.userData.iceFor) o.visible = !v; });     // the Ice Pikmin counters over water / mud (user 2026-12-05)
  }
  // S95: the camera shell over your own ground (it keeps the game's camera out of the ground; built with the map), shown with Hidden walls
  async showCameraGuard(v) {
    if (this._camGuard) this._camGuard.visible = !!v;
    if (!v || !S.project || S.project.baseMap || (S.project.settings || {}).cameraGuard !== true) { if (this._camGuard) this._camGuard.visible = false; return; }
    const key = S.name + ':' + (this._camGuardGen || 0);
    if (this._camGuard && this._camGuard.userData.key === key) return;
    const buf = await fetch('/api/project/' + encodeURIComponent(S.name) + '/camera-guard.mesh').then((r) => r.arrayBuffer()).catch(() => null);
    if (!buf || buf.byteLength < 8 || !this.showInvisible) return;
    const [nv, nf] = new Uint32Array(buf, 0, 2), V = new Float32Array(buf, 8, nv * 3), Fc = new Uint32Array(buf, 8 + nv * 12, nf * 3);
    const pos = new Float32Array(nv * 3);
    for (let i = 0; i < nv; i++) { const q = U2V(V[3 * i], V[3 * i + 1], V[3 * i + 2]); pos[3 * i] = q.x; pos[3 * i + 1] = q.y; pos[3 * i + 2] = q.z; }
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setIndex(new THREE.BufferAttribute(Fc, 1));
    if (this._camGuard) { this.vp.helpers.remove(this._camGuard); this._camGuard.geometry.dispose(); }
    const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: '#4fc3f7', transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false }));
    m.add(new THREE.LineSegments(new THREE.WireframeGeometry(g), new THREE.LineBasicMaterial({ color: '#4fc3f7', transparent: true, opacity: 0.25 })));
    m.userData = { key, cameraGuard: true }; m.renderOrder = 5; this._camGuard = m; this.vp.helpers.add(m);
  }
  setShowInvisible(v) {
    this.showInvisible = v;
    this.showCameraGuard(v);
    for (const e of S.project.entities) { const g = this.proxies.get(e.id); if (g) g.visible = !this.hidden.has(e.id) && !this.autoHidden(e); }
    this.ghost.traverse((o) => { if (o.userData.invisibleWall) o.visible = v && o.userData.geoOn !== false; });
    this.group.traverse((o) => { if (o.userData.invisibleWall && o.userData.model) o.visible = v; });
    if (S.selection && S.selection.length) this.refreshSelection();      // the selection box counts shown walls only
  }
  async _loadModule(e, holder) {
    const F = new THREE.Matrix4().makeScale(1, -1, 1);
    const mat = new THREE.MeshStandardMaterial({ color: '#cfc7b4', roughness: 0.9, side: THREE.DoubleSide });
    const seen = (e.parts || []).some((p) => p.kind === 'visual');      // a Blocks ground has no look of its own (the game lays floor tiles on it): its floor, see-through
    const ghostMat = seen ? null : new THREE.MeshBasicMaterial({ color: '#7fd3ff', transparent: true, opacity: 0.18, depthWrite: false, side: THREE.DoubleSide });
    for (const p of (e.parts || [])) {
      if (seen ? p.kind !== 'visual' : !/_G$/.test(p.mesh)) continue;
      try {
        // 2026-11-17 cave tiles: the game's own textures (like the map's pieces), grey only when it has none
        const geo = await this.modelGeo(p.mesh); const m = new THREE.Mesh(geo, ghostMat || this.texturedMats(p.mesh, geo) || mat);
        m.matrixAutoUpdate = false; m.matrix.copy(F.clone().multiply(new THREE.Matrix4().set(...p.m)).multiply(F)); m.userData.ueBase = m.matrix.clone(); m.userData.entityId = e.id; holder.add(m);
      } catch (err) { /* mesh not convertible */ }
    }
    { const pg = this.proxies.get(e.id); if (pg) this._ueScale(e, pg); }
    for (const c of (e.props && e.props.tile ? [] : (e.connectors || []))) {      // cave tiles: their doors are drawn by cavetiles.js (green = joined, red = open)
      const cone = new THREE.Mesh(new THREE.ConeGeometry(30, 90, 8), new THREE.MeshBasicMaterial({ color: '#ffcc33' }));
      cone.rotation.z = -Math.PI / 2; cone.position.set(c.loc[0], -c.loc[1], c.loc[2] + 60); const g = new THREE.Group(); g.add(cone); g.position.copy(cone.position); cone.position.set(0, 0, 0); g.rotation.z = -THREE.MathUtils.degToRad(c.yaw); holder.add(g);
    }
  }
  _ownMeshMat(mat) {
    this._ownMats ||= new Map();
    if (!this._ownMats.has(mat) && mat.startsWith('custom:')) {
      // your own material (a game material with your picture, textures.py): its colour picture straight from the project; uvs as the game reads them
      const cm = ((S.project && S.project.materials) || []).find((m) => m.id === mat.slice(7));
      const tid = cm && Object.entries(cm.params || {}).find(([k]) => !/Normal|Mask/i.test(k));
      const tx = tid && ((S.project && S.project.textures) || []).find((t) => t.id === tid[1]);
      if (!tx) return Promise.resolve(null);
      const t = new THREE.TextureLoader().load('/api/project/' + encodeURIComponent(S.name) + '/file/' + tx.file);
      t.flipY = false; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
      this._ownMats.set(mat, Promise.resolve(new THREE.MeshStandardMaterial({ map: t, roughness: 0.8, side: THREE.DoubleSide, alphaTest: tx.alpha ? 0.4 : 0 })));
    }
    if (!this._ownMats.has(mat)) {
      this._ownMats.set(mat, fetch('/api/material-tex?mat=' + encodeURIComponent(mat)).then((x) => x.json()).then((r) => {
        if (!r.tex) return null;
        const t = new THREE.TextureLoader().load('/api/model-tex/' + encodeURIComponent(r.tex) + '.png');
        t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
        return new THREE.MeshStandardMaterial({ map: t, roughness: 0.9, side: THREE.DoubleSide });
      }).catch(() => null));
    }
    return this._ownMats.get(mat);
  }
  async gameGeo(pkg) {
    const id = 'g:' + pkg; let geo = this.meshCache.get(id);
    if (geo) return geo;
    const buf = await api.getPropMesh(pkg); const dv = new DataView(buf);
    const nv = dv.getUint32(0, true), nf = dv.getUint32(4, true);
    const pos = new Float32Array(buf.slice(8, 8 + nv * 12)); const nor = new Float32Array(buf.slice(8 + nv * 12, 8 + nv * 24));
    const uv = new Float32Array(buf.slice(8 + nv * 24, 8 + nv * 32));
    const idx = new Uint32Array(buf.slice(8 + nv * 32, 8 + nv * 32 + nf * 12));
    for (let i = 0; i < nv; i++) { pos[i * 3 + 1] = -pos[i * 3 + 1]; nor[i * 3 + 1] = -nor[i * 3 + 1]; }
    for (let i = 0; i < nf; i++) { const t = idx[i * 3 + 1]; idx[i * 3 + 1] = idx[i * 3 + 2]; idx[i * 3 + 2] = t; }
    geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.BufferAttribute(pos, 3)); geo.setAttribute('normal', new THREE.BufferAttribute(nor, 3)); geo.setIndex(new THREE.BufferAttribute(idx, 1));
    geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    this.meshCache.set(id, geo); return geo;
  }
  async _loadMeshInto(e, holder, mat) {
    const id = e.kind === 'prop' ? 'g:' + e.meshPkg : e.meshId; if (!id || id === 'g:undefined') return;
    let geo = this.meshCache.get(id);
    // one request per model, shared by its copies (2026-10-27: a map with 2,700 grass tufts sent 2,700 requests for the same 30 models; the
    // backend was swamped and the ground and model textures came late or never - black ground, white models)
    this._geoLoad ||= new Map();
    if (!geo && this._geoLoad.has(id)) { try { geo = await this._geoLoad.get(id); } catch (err) { return; } }
    if (!geo) {
      let done; this._geoLoad.set(id, new Promise((ok, no) => { done = { ok, no }; }));
      this._geoLoad.get(id).catch(() => {});
      let buf;
      try { buf = await meshGate(() => (e.kind === 'prop' ? api.getPropMesh(e.meshPkg) : api.getMesh(S.name, id))); } catch (err) { this._geoLoad.delete(id); done.no(err); throw err; }
      const dv = new DataView(buf);
      const nv = dv.getUint32(0, true), nf = dv.getUint32(4, true);
      const pos = new Float32Array(buf.slice(8, 8 + nv * 12)); const nor = new Float32Array(buf.slice(8 + nv * 12, 8 + nv * 24));
      const idx = new Uint32Array(buf.slice(8 + nv * 32, 8 + nv * 32 + nf * 12));
      // game space (Y mirrored): flip Y and the triangle winding
      for (let i = 0; i < nv; i++) { pos[i * 3 + 1] = -pos[i * 3 + 1]; nor[i * 3 + 1] = -nor[i * 3 + 1]; }
      for (let i = 0; i < nf; i++) { const t = idx[i * 3 + 1]; idx[i * 3 + 1] = idx[i * 3 + 2]; idx[i * 3 + 2] = t; }
      if (e.kind === 'mesh') fixFacing(pos, nor, idx);       // S100: an own model whose triangles face the other way than its normals rendered dark
      geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.BufferAttribute(pos, 3)); geo.setAttribute('normal', new THREE.BufferAttribute(nor, 3)); geo.setIndex(new THREE.BufferAttribute(idx, 1));
      geo.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(buf.slice(8 + nv * 24, 8 + nv * 32)), 2));
      geo.computeBoundingBox(); this.meshCache.set(id, geo);
      done.ok(geo); this._geoLoad.delete(id);
    }
    const hidden = e.kind === 'mesh' && e.props && e.props.hidden;     // collision only in the game: a faint see-through shape here
    // a game prop (palm, rock, shell ...) with its own game textures like the map's pieces (2026-10-22 round: they were all plain grey)
    let tex = null;
    if (e.kind === 'prop' && this.textures) {
      if (!this._modelInfo.has(e.meshPkg)) await this._propInfo(e.meshPkg);
      tex = this.texturedMats(e.meshPkg, geo);
    }
    // an own mesh wears its game material's texture too (user 2026-10-23: the castle's own meshes all looked flat dark grey); its UVs are world
    // metres / 3, so the texture repeats like on the terrain
    if (!tex && !hidden && e.kind === 'mesh' && e.props && e.props.material) tex = await this._ownMeshMat(e.props.material);
    const m = new THREE.Mesh(geo, hidden ? new THREE.MeshBasicMaterial({ color: '#c43cff', transparent: true, opacity: 0.45, depthWrite: false, side: THREE.DoubleSide })      // bright purple: not drawn in the game (user 2026-10-29)
      : tex || new THREE.MeshStandardMaterial({ color: '#d7d2c8', roughness: 0.9, side: THREE.DoubleSide }));
    m.userData.entityId = e.id; holder.add(m);
  }
  // S126: a note (editor only, never built) - a yellow sticky label with its text, up to 4 lines
  _note(e, g) {
    const text = String((e.props && e.props.text) || 'note'), words = text.split(/\s+/), lines = [];
    for (const w of words) { const l = lines.length ? lines[lines.length - 1] : null; if (l !== null && (l + ' ' + w).length <= 22) lines[lines.length - 1] = l + ' ' + w; else lines.push(w); }
    const L = lines.slice(0, 4); if (lines.length > 4) L[3] = L[3].slice(0, 19) + '...';
    const c = document.createElement('canvas'); c.width = 320; c.height = 40 + 34 * L.length; const x = c.getContext('2d');
    x.fillStyle = '#ffe066'; x.fillRect(0, 0, c.width, c.height); x.strokeStyle = '#8a6a00'; x.lineWidth = 4; x.strokeRect(2, 2, c.width - 4, c.height - 4);
    x.fillStyle = '#222'; x.font = 'bold 26px sans-serif'; x.textAlign = 'center'; L.forEach((l, k) => x.fillText(l, 160, 44 + k * 34 - 8));
    // the same size on the screen from near and far (readable from across the map)
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false, sizeAttenuation: false })); s.scale.set(0.3, 0.3 * c.height / 320, 1); s.center.set(0.5, 0); s.position.z = this.styleOf(e).hgt + 250; s.renderOrder = 21;
    s.userData.entityId = e.id; g.add(s);
  }
  // a small green 'Apex' tag over a creature of Piook's Apex creatures mod (same size on the screen, like the portal tags)
  _apexTag(e, g) {
    const c = document.createElement('canvas'); c.width = 96; c.height = 36; const x = c.getContext('2d');
    x.fillStyle = '#2f9e5ad9'; x.fillRect(0, 0, 96, 36); x.strokeStyle = '#155c31'; x.lineWidth = 3; x.strokeRect(1.5, 1.5, 93, 33);
    x.fillStyle = '#fff'; x.font = 'bold 22px sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText('Apex', 48, 19);
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false, sizeAttenuation: false })); s.scale.set(0.04, 0.04 * 36 / 96, 1); s.center.set(0.5, 0);
    const sc = (e.scale || [1, 1, 1])[2] || 1; s.position.z = (this.styleOf(e).hgt + 120) / sc; s.renderOrder = 21; s.userData.entityId = e.id; g.add(s);
  }
  // a press floor (sinking sand): the area of its height map (blob edits 584 / 588 = size x / y, Cave011's own 1700) as see-through sand, at the
  // height the sand starts (7 cm over its point: p3maps.meerslug_sand)
  _sandArea(e, g) {
    const ed = (e.props && e.props.blobEdits) || [], val = (off, d) => { const x = ed.find((q) => +q.off === off); return x ? +x.value : d; };
    const sx = val(584, 1700), sy = val(588, 1700);
    const m = new THREE.Mesh(new THREE.PlaneGeometry(sx, sy), new THREE.MeshBasicMaterial({ color: '#d8c38a', transparent: true, opacity: 0.45, depthWrite: false, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2 }));
    m.position.z = 7; m.renderOrder = 3; m.userData.entityId = e.id; m.userData.sandArea = true; g.add(m);
    const pts = [[-1, -1], [1, -1], [1, 1], [-1, 1], [-1, -1]].map(([a, b]) => new THREE.Vector3(a * sx / 2, b * sy / 2, 8));
    const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: '#8a6a1f' })); l.raycast = () => {}; g.add(l);
  }
  _label(e, g) {
    const c = document.createElement('canvas'); c.width = 256; c.height = 48; const x = c.getContext('2d');
    x.fillStyle = '#000a'; x.fillRect(0, 0, 256, 48); x.fillStyle = '#fff'; x.font = '24px sans-serif'; x.textAlign = 'center'; x.fillText((e.name || e.cls || e.marker || '').slice(0, 20), 128, 32);
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false })); s.scale.set(240, 45, 1); s.position.z = this.styleOf(e).hgt + 300; s.renderOrder = 20; g.add(s);
  }
  // a path object's route goes along when it is moved or turned (the game keeps it relative to the object); a platform's route starts at the
  // platform itself (user 2026-10-20: "lock the platform to the first point")
  _followPath(e) {
    if (!isPathObject(e)) return;
    this._lastPose ||= new Map();
    const last = this._lastPose.get(e.id), yaw = +(e.yaw || 0);
    const own = e.props && e.props.path, game = S.paths && S.paths[e.id] && S.paths[e.id].points;
    const pts = own || game;
    if (!last) {                                   // first time: a platform route that does not start at the platform is shifted onto it
      if (own && isPlatform(e) && own.length && Math.hypot(own[0][0] - e.pos[0], own[0][1] - e.pos[1], own[0][2] - e.pos[2]) > 1) {
        const d = [0, 1, 2].map((k) => e.pos[k] - own[0][k]); e.props.path = own.map((q) => q.map((v, k) => +(v + d[k]).toFixed(1)));
      }
    } else if (pts && (last.pos.some((v, k) => v !== e.pos[k]) || last.yaw !== yaw)) {
      const a = THREE.MathUtils.degToRad(yaw - last.yaw), c = Math.cos(a), s = Math.sin(a);
      const moved = pts.map((q) => { const x = q[0] - last.pos[0], y = q[1] - last.pos[1]; return [+(e.pos[0] + x * c - y * s).toFixed(1), +(e.pos[1] + x * s + y * c).toFixed(1), +(q[2] - last.pos[2] + e.pos[2]).toFixed(1)]; });
      if (own) e.props.path = moved; else S.paths[e.id].points = moved;
      clearTimeout(this._pathT); this._pathT = setTimeout(() => this.buildRoutes(), 30);
    }
    this._lastPose.set(e.id, { pos: e.pos.slice(), yaw });
  }
  // the editor-only height of a model (VIS_LEGS / VIS_SURFACE): its underside on the ground / on the water or mud under the object's point
  _visSnap(e, g, holder = null) {
    holder ||= g.children.find((o) => o.userData && o.userData.visSnap);
    if (!holder || !holder.userData.ueBase0) return;
    const sz = ((e.scale || [1, 1, 1])[2]) || 1, z = e.pos[2];
    let W = null;
    if (holder.userData.visSnap === 'surface') W = this.waterTopAt(e.pos[0], e.pos[1], z + 300);
    else {
      const gz = this.groundZ(e.pos[0], e.pos[1], z + 50);
      W = gz != null && isFinite(gz) && gz > z - 400 ? gz : z - (this._lift.get(e.cls) ?? this.gameLiftFor(e.cls) ?? 0);
    }
    const dz = W == null ? 0 : (W - z) / sz - holder.userData.bmin;
    holder.userData.ueBase = new THREE.Matrix4().makeTranslation(0, 0, dz).multiply(holder.userData.ueBase0);
    holder.userData.visDz = dz;
  }
  // water / mud (or its model) arrived or moved: the surface creatures look again
  _visSnapSoon() {
    if (!this._visSnapEnts.size || this._visSnapT) return;
    this._visSnapT = setTimeout(() => {
      this._visSnapT = null;
      for (const id of this._visSnapEnts) { const e = entityById(id), g = this.proxies.get(id); if (!e || !g) { this._visSnapEnts.delete(id); continue; } this._visSnap(e, g); this._ueScale(e, g); }
    }, 300);
  }
  applyTransform(e, g) {
    this._followPath(e); this._followDig(e);
    g.position.copy(U2V(e.pos[0], e.pos[1], e.pos[2]));
    if (S.tidePreview === 'low' && (/\/GWaterBoxFluctuation/.test(e.cls || '') || (this._tideDist && this._tideDist.get(e.id)))) g.position.z -= (this._tideDist && this._tideDist.get(e.id)) ?? (/Deep/.test(e.cls) ? 15 : 50);      // tide water, and water you gave a tide (2026-12-03)   // the toolbar's Low tide (v1.setTidePreview)
    // a buried thing (user 2026-10-29 screenshots: its mound stood up like a blade): the build gives the dig spot only the turn and puts the thing straight
    // above it with its tilt - so here only the thing's own part (the lift group) leans; the mound stays flat and the height goes straight up
    const lift = e.props && e.props.buried && g.userData.holder && g.userData.holder.userData.buryLift ? g.userData.holder : null;
    if (e.tilt && (e.tilt[0] || e.tilt[1])) {
      const full = viewQuat(e.tilt[0], e.yaw || 0, e.tilt[1]);     // tilted in the game (a pin on a bag, a fan)
      if (lift) { g.rotation.set(0, 0, -THREE.MathUtils.degToRad(e.yaw || 0)); g.updateMatrix(); lift.quaternion.copy(g.quaternion.clone().invert().multiply(full)); }
      else g.quaternion.copy(full);
    } else { g.rotation.set(0, 0, -THREE.MathUtils.degToRad(e.yaw || 0)); if (lift) lift.quaternion.identity(); }
    const s = e.scale || [1, 1, 1];
    g.scale.set(s[0], s[1], s[2]);
    if (this._visSnapEnts.has(e.id)) this._visSnap(e, g);
    else if (WATER_OBJ.test(e.cls || '')) this._visSnapSoon();
    this._ueScale(e, g);
  }
  // an uneven size the way the game draws it (user 2026-10-29: an Empress Bulblax at size 4.5 x 1 x 1 was long in the editor, wide in the game):
  // Unreal never slants a part - each part keeps its own turn and gets the actor's size along ITS OWN axes (FTransform: scale x scale per axis,
  // place = actor turn of (actor size x part offset)). The skeletal models sit turned 90 deg in their actor, so X stretched them sideways in the game.
  // Every model part keeps its own transform in userData.ueBase; under the group (which is scaled by S) it gets Trans(offset) Diag(1/S) Rot Diag(size x S).
  _ueScale(e, g) {
    const s = e.scale || [1, 1, 1], even = Math.abs(s[0] - s[1]) < 1e-6 && Math.abs(s[1] - s[2]) < 1e-6;
    g.traverse((o) => {
      const base = o.userData.ueBase; if (!base) return;
      o.matrixAutoUpdate = false;
      if (even) { o.matrix.copy(base); o.matrixWorldNeedsUpdate = true; return; }
      const t = new THREE.Vector3(), q = new THREE.Quaternion(), sc = new THREE.Vector3(); base.decompose(t, q, sc);
      o.matrix.makeTranslation(t.x, t.y, t.z).multiply(new THREE.Matrix4().makeScale(1 / s[0], 1 / s[1], 1 / s[2]))
        .multiply(new THREE.Matrix4().makeRotationFromQuaternion(q)).multiply(new THREE.Matrix4().makeScale(sc.x * s[0], sc.y * s[1], sc.z * s[2]));
      o.matrixWorldNeedsUpdate = true;
    });
  }
  rebuildAll() {
    for (const g of this.proxies.values()) this.group.remove(g);
    this.proxies.clear();
    for (const e of S.project.entities) this.add(e);
    this.buildVolumes(); this.buildRoutes();
    this.vp.pickables = this.vp.pickables.filter((o) => o.userData.kind === 'terrain');
    this.refreshPickables();
    this.refreshSelection();
    emit('entities-changed');
  }
  add(e) {
    const g = this.makeProxy(e);
    g.visible = !this.hidden.has(e.id) && !this.autoHidden(e);
    this.group.add(g); this.proxies.set(e.id, g);
  }
  remove(id) { const g = this.proxies.get(id); if (g) { this.group.remove(g); this.proxies.delete(id); } }
  // how far a buried thing's point sits over (+) / under (-) its dig spot: its own (Onion, cave entrance ...), the size table, and for the deep spots
  // all of it under the ground (user 2026-10-21: "the deep small still pops the item above"): its model's top 5 cm under the dig spot
  buryDz(e, k) {
    const bi = buryInfo(e) || { size: 'M', dz: null }; k = k || (e.props && e.props.digSize) || bi.size;
    if (k === 'Under' || k === 'UnderS') return Math.min(BURY_DZ[k], -((this._top.get(e.cls) ?? 30) + 5));
    const own = e.props && e.props.digDz;                    // your own height over the dig spot (Inspector)
    if (own != null && isFinite(+own)) return +own;
    if (k === 'M' && lyingDown(e)) return LYING_DZ_M;          // lying on its side sinks into the mound (backend/placements.py the same)
    return (k === bi.size && bi.dz != null) ? bi.dz : (BURY_DZ[k] ?? 30.6);
  }
  // a buried thing's point is its dig spot: always on the ground (user 2026-10-21: "the small totally buried isn't totally buried" - its point was 30 cm up)
  snapBuried() {
    if (!S.project) return 0;
    let n = 0;
    for (const e of S.project.entities) {
      if (!(e.props && e.props.buried) || !buryInfo(e)) continue;
      const gz = this.groundZ(e.pos[0], e.pos[1], e.pos[2] + 60);
      if (gz == null || !isFinite(gz) || Math.abs(gz - e.pos[2]) < 2) continue;
      e.pos[2] = +gz.toFixed(1); const g = this.proxies.get(e.id); if (g) this.applyTransform(e, g); n++;
    }
    if (n) { markDirty('json'); log(n + ' buried thing' + (n > 1 ? 's' : '') + ' put on the ground (its dig spot)'); }
    return n;
  }
  // a dig mound with the game's own look: the texture of the dig spot's material (Sun-Speckled Terrace: the area's ground, so it blends in)
  _digLook(e, mesh, rad = 140) {
    if (!S.name) return;
    this._digTex ||= new Map();
    const ground = e.props && e.props.digLook === 'ground' && !e.props._source;      // like the ground under it: the paint at its point (backend placefx.ground_mound)
    const body = JSON.stringify({ entity: { id: e.id, cls: e.cls, pos: ground ? e.pos : undefined, props: { _source: e.props && e.props._source, digSize: e.props && e.props.digSize, digLook: e.props && e.props.digLook } } });
    const key = (e.props && e.props._source ? JSON.stringify(e.props._source) : 'own:' + ((e.props && e.props.digSize) || 'M') + ':' + ((e.props && e.props.digLook) || '')
      + (ground ? ':' + e.pos.slice(0, 2).map((v) => Math.round(v / 50)).join(',') : ''));
    const p = this._digTex.get(key) || fetch('/api/project/' + encodeURIComponent(S.name) + '/dig-look', { method: 'POST', headers: { 'content-type': 'application/json' }, body }).then((r) => r.json()).catch(() => ({}));
    this._digTex.set(key, p);
    p.then((r) => {
      if (!r || !r.tex) return;
      const tex = new THREE.TextureLoader().load('/api/model-tex/' + encodeURIComponent(r.tex) + '.png');
      tex.wrapS = tex.wrapT = THREE.RepeatWrapping; tex.colorSpace = THREE.SRGBColorSpace;
      // laid flat from above, in map space (user 2026-10-29 screenshot: the lathe's own mapping swirled the ground texture round the mound): 'like the
      // ground under it' at the ground's own tile size (settings.terrainUV.cm, the same u = x / cm, v = y / cm as the ground), so it carries the pattern on;
      // the other looks once over the mound's width (their ModuleSize)
      const tile = r.ground ? (+(((S.project || {}).settings || {}).terrainUV || {}).cm || 1000) : 2 * rad;
      const mt = new THREE.MeshStandardMaterial({ map: tex, roughness: 1, metalness: 0 });
      mt.onBeforeCompile = (sh) => {
        sh.uniforms.uMoundCm = { value: tile };
        sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nuniform float uMoundCm;')
          .replace('#include <uv_vertex>', '#include <uv_vertex>\n#ifdef USE_MAP\n{ vec4 mwp = modelMatrix * vec4(position, 1.0); vMapUv = vec2(mwp.x, -mwp.y) / uMoundCm; }\n#endif');
      };
      mesh.material = mt;
    });
  }
  // how far a buried thing's highest point stands over its mound's top, as drawn (= as the game has it, tilt included): {over, mound} cm, or null
  // while the model is still loading (2026-10-30: the user expected the whole kendama to show; the game's 50 cm mound hides most of it)
  pokesOut(e) {
    const g = this.proxies.get(e.id); const holder = g && g.userData.holder; if (!holder) return null;
    g.updateMatrixWorld(true);
    const item = new THREE.Box3(), mound = new THREE.Box3();
    holder.traverse((o) => { if (o.isMesh && o.visible && !o.userData.mound) item.expandByObject(o); });
    g.traverse((o) => { if (o.isMesh && o.userData.mound && o.geometry && o.geometry.type === 'LatheGeometry') mound.expandByObject(o); });
    if (item.isEmpty() || mound.isEmpty()) return null;
    return { over: item.max.z - mound.max.z, mound: mound.max.z - e.pos[2] };
  }
  remake(e) { if (!this.proxies.has(e.id)) return; this.remove(e.id); this.add(e); this.refreshSelection(); }      // its look depends on a setting (buried, dig size ...)
  refreshPickables() {
    this.vp.pickables = this.vp.pickables.filter((o) => o.userData.kind === 'terrain');
    this.vp.pickables.push(this.group);
  }
  setLabels(v) { this.labels = v; this.rebuildAll(); }
  setHidden(id, v) { v ? this.hidden.add(id) : this.hidden.delete(id); const g = this.proxies.get(id); if (g) g.visible = !v && !this.autoHidden(entityById(id)); }
  setCategoryHidden(cat, v) { for (const e of S.project.entities) if (e.category === cat) this.setHidden(e.id, v); }
  isolate(ids) { const keep = new Set(ids); for (const e of S.project.entities) this.setHidden(e.id, !keep.has(e.id)); }
  showAll() { this.nightFilter = null; this.kindFilter = null; for (const e of S.project.entities) this.setHidden(e.id, false); }
  // S128: show only one kind of object (Enemies, Treasures, ...), together with the day / night filter; null = every kind
  groupOf(e) { return e.marker ? 'Markers' : e.kind === 'mesh' || e.kind === 'prop' ? 'Meshes' : e.kind === 'module' ? 'Cave pieces' : (findItem(e.cls) || {}).group || e.category || 'Other'; }
  showOnly(group) { this.kindFilter = group || null; this._applyFilters(); }
  _applyFilters() { for (const e of S.project.entities) this.setHidden(e.id, !timeVisible(e, this.nightFilter) || (!!this.kindFilter && this.groupOf(e) !== this.kindFilter)); emit('entities-changed'); }
  // show only what the game spawns at a time of day: null = everything, 'day', or a night pattern 0 / 1 / 2 (BirthCond NightAdventurePattern)
  showTime(f) {
    this.nightFilter = f;
    this._applyFilters();
  }

  // ---- create / edit ------------------------------------------------------------------------------------------
  newEntity(partial) {
    const e = Object.assign({ id: Math.random().toString(36).slice(2, 12), kind: 'game', cls: '', name: '', category: 'Other', pos: [0, 0, 0], yaw: 0, scale: [1, 1, 1],
      props: { num: 1, radius: 300, activity: 'EActivityTime::Allday', rebirth: 'ERebirthType::NoRebirth', birthCond: [], notes: '' } }, partial);
    // day / night project of an area: a new object only appears at that time (the game loads day and night together and filters by these)
    const mode = S.project && S.project.slot && S.project.slot.mode;
    const p = e.props || {};
    if (e.kind === 'game' && (mode === 'day' || mode === 'night') && (!p.activity || p.activity === 'EActivityTime::Allday') && !(p.birthCond || []).length) {
      e.props = { ...p, activity: mode === 'day' ? 'EActivityTime::Daytime' : 'EActivityTime::Nighttime' };
      if (mode === 'night') Object.assign(e.props, { birthCond: ['NightAdventurePattern'], nightMission: typeof this.nightFilter === 'number' ? this.nightFilter : 0 });
    }
    return e;
  }
  // how high the game itself puts this kind of object over its Pikmin floor (median of its copies in the game's maps, /api/class-lift); your own
  // treasures / creatures use the game kind they are made from (2026-12-02: "do the place on navmesh for every object in the game")
  gameLiftFor(cls) {
    if (!this._gameLift || !cls) return undefined;
    if (this._gameLift.has(cls)) return this._gameLift.get(cls);
    const b = this.baseOf && this.baseOf(cls);
    return b && this._gameLift.has(b) ? this._gameLift.get(b) : undefined;
  }
  // the top of the water or mud under a point (user 2026-12-03: "Place the skeeterskate always on top of the water or the mud"): the game's water /
  // swamp boxes and water surfaces, the ones you placed, and your own water boxes; the highest surface not above fromZ + 30 m. null = none there
  waterTopAt(x, y, fromZ = 1e5) {
    let best = null;
    const keep = (z) => { if (isFinite(z) && z <= fromZ + 3000 && (best === null || z > best)) best = z; };
    for (const v of (S.project && S.project.volumes) || []) {              // your own water / swamp boxes: their top
      if (!/water|swamp|mud/i.test(v.type || '')) continue;
      const a = THREE.MathUtils.degToRad(-(v.yaw || 0)), dx = x - v.center[0], dy = y - v.center[1];
      const lx = dx * Math.cos(a) - dy * Math.sin(a), ly = dx * Math.sin(a) + dy * Math.cos(a);
      if (Math.abs(lx) <= v.size[0] / 2 && Math.abs(ly) <= v.size[1] / 2) keep(v.center[2] + v.size[2]);
    }
    const objs = [];
    const take = (root) => root && root.traverse((o) => {
      if (!o.isMesh) return;
      const ent = o.userData.entityId && entityById(o.userData.entityId);
      if (o.userData.water || (ent && WATER_OBJ.test(ent.cls || ''))) objs.push(o);
    });
    take(this.group); take(this.ghost);
    if (objs.length) {
      const rc = new THREE.Raycaster(U2V(x, y, Math.min(fromZ + 3000, 1e5)), new THREE.Vector3(0, 0, -1), 0, 2e5);
      for (const h of rc.intersectObjects(objs, false)) keep(V2U(h.point)[2]);
    }
    return best;
  }
  // a climbing wall placed by hand (user 2026-12-03: "the face of the climbing wall never climbs into the object so maybe you have to rotate it"):
  // it looks round itself (16 directions, up to 4 m) for the nearest rise of 60 cm or more - a cliff, a wall, a solid object - squares itself to
  // that face (two more looks 22.5 deg to each side give its line) and stands with its back (local +Y 20, like the game's walls) against it.
  // Returns a short text of what it did, or null when there is nothing to lean on
  faceCliff(e) {
    const [x, y] = e.pos, base = this.groundZ(x, y, e.pos[2] + 60); if (base == null || !isFinite(base)) return null;
    const hit = (deg) => {
      const a = THREE.MathUtils.degToRad(deg), dx = Math.cos(a), dy = Math.sin(a);
      for (let t = 20; t <= 400; t += 10) { const z = this.groundZ(x + dx * t, y + dy * t, base + 800); if (z != null && isFinite(z) && z - base >= 60) return t; }
      return null;
    };
    let best = null;
    for (let k = 0; k < 16; k++) { const t = hit(k * 22.5); if (t != null && (!best || t < best.t)) best = { deg: k * 22.5, t }; }
    if (!best) return null;
    let deg = best.deg;
    const P = (d, t) => [x + Math.cos(THREE.MathUtils.degToRad(d)) * t, y + Math.sin(THREE.MathUtils.degToRad(d)) * t];
    const tl = hit(best.deg + 22.5), tr = hit(best.deg - 22.5);
    if (tl != null && tr != null) {                       // the face's line through the two side hits: face straight at it
      const [ax, ay] = P(best.deg + 22.5, tl), [bx, by] = P(best.deg - 22.5, tr);
      let nx = -(by - ay), ny = bx - ax; const L = Math.hypot(nx, ny);
      if (L > 1) { nx /= L; ny /= L; const c = Math.cos(THREE.MathUtils.degToRad(best.deg)), s0 = Math.sin(THREE.MathUtils.degToRad(best.deg)); if (nx * c + ny * s0 < 0) { nx = -nx; ny = -ny; }
        if (nx * c + ny * s0 > Math.cos(THREE.MathUtils.degToRad(40))) deg = THREE.MathUtils.radToDeg(Math.atan2(ny, nx)); }
    }
    const fd = hit(deg) ?? best.t, a = THREE.MathUtils.degToRad(deg);
    const ox = x + Math.cos(a) * (fd - 20), oy = y + Math.sin(a) * (fd - 20);     // its back (local +Y 20) on the face
    const fz = this.groundZ(ox - Math.cos(a) * 60, oy - Math.sin(a) * 60, base + 60);
    e.pos = [+ox.toFixed(1), +oy.toFixed(1), +(((fz != null && isFinite(fz)) ? fz : base) - 10).toFixed(1)];     // origin 10 cm under the floor in front (game median)
    e.yaw = +(deg - 90).toFixed(1);                        // the wall climbs along its +Y = (-sin yaw, cos yaw) -> towards the face
    const top = this.groundZ(ox + Math.cos(a) * 100, oy + Math.sin(a) * 100, base + 800);
    if (top != null && isFinite(top)) { (e.props ||= {})._wallN = Math.max(1, Math.ceil((top - e.pos[2] - 50) / 40)); }
    return 'turned to face the cliff ' + (fd / 100).toFixed(1) + ' m away, back against it' + (e.props && e.props._wallN ? ', ' + e.props._wallN + ' sections high' : '');
  }
  // where an object belongs: its Pikmin floor + its kind's height over it (null: no floor found)
  standZ(e, fromZ) {
    const up = e.marker ? 0 : (this._lift.get(e.cls) ?? this.gameLiftFor(e.cls) ?? 0);
    const g = this.groundZ(e.pos[0], e.pos[1], fromZ ?? e.pos[2] - Math.max(0, up));      // looked for from its foot, not from its point (a tall lift saw a ledge above)
    if (g == null || !isFinite(g)) return null;
    return g + up;
  }
  groundZ(x, y, fromZ, noProps = false) {
    // a game map: its Pikmin floor (navmesh, v1.floorZ); then, like on your own ground, your models / solid game props / cave tiles on it count too
    // (2026-12-02: on a game map the floor answer was returned at once, so things placed on a brick you added went into it)
    let t = null;
    if (this.floorZ && S.project && S.project.baseMap) { const z = this.floorZ(x, y, fromZ); if (z !== null && z !== undefined) t = z; }
    if (t === null) t = this.tv.heightAt(x, y);
    // own ground: your own meshes with collision (counters, plinths, platforms, ramps) are ground too (2026-10-22 round: casino chips on The Golden
    // Reserve's counters were called "floating", and "Put them on the ground" would have dropped them through) - the first one under a point
    // just above the object (fromZ), else the highest
    let solids = this._solidMeshes();
    if (!solids.length) return t;
    // S136: only the models whose box (seen from above) holds this point - a ray through the box of a long castle wall tests every triangle
    // what is being moved / dropped is never its own floor (a brick dropped again climbed onto its own top)
    const moving = new Set(S.selection || []);
    const vy = -y, boxes = this._solidBoxes; if (boxes) solids = solids.filter((o, k) => { const b = boxes[k]; return !moving.has(o.userData.entityId) && !(noProps && o.userData.solidProp) && x >= b.min.x && x <= b.max.x && vy >= b.min.y && vy <= b.max.y; });
    if (!solids.length) return t;
    const top = fromZ != null && isFinite(fromZ) ? fromZ + 60 : 1e5;
    this._gzRay ||= new THREE.Raycaster();
    this._gzRay.set(U2V(x, y, top), new THREE.Vector3(0, 0, -1)); this._gzRay.far = top - (t ?? -1e5) + 1;
    const hit = this._gzRay.intersectObjects(solids, false).find((h) => h.face && h.face.normal && Math.abs(h.face.normal.z) > 0.5);
    return hit && (t == null || hit.point.z > t) ? hit.point.z : t;
  }
  _solidMeshes() {                // the drawn meshes of own mesh entities that have collision (cached for a second: models load later)
    const now = performance.now();
    if (this._solids && now - (this._solidsAt || 0) < 1000) return this._solids;
    const out = [];
    for (const e of (S.project ? S.project.entities : [])) {
      const tile = e.kind === 'module' && e.props && e.props.tile && e.props.tile.kind !== 'DC';      // cave tiles (cavetiles.js) are ground: objects stand on their floors
      // game models placed as scenery (bricks, rocks, crates) that are solid in the game (quickshapes.propSolid: the build's own collision plan) are floor too
      const prop = e.kind === 'prop' && this.propSolid && this.propSolid(e);
      if (!tile && !prop && (e.kind !== 'mesh' || ((e.props || {}).collision || 'complex') === 'none')) continue;
      const g = this.proxies.get(e.id); if (!g) continue;
      g.updateMatrixWorld(true); g.traverseVisible((o) => { if (o.isMesh && o.userData.entityId === e.id && o.geometry && o.geometry.attributes.position && o.geometry.attributes.position.count > 3) { o.userData.solidProp = !!prop; out.push(o); } });
    }
    this._solids = out; this._solidsAt = now;
    this._solidBoxes = out.map((o) => { const g = o.geometry; if (!g.boundingBox) g.computeBoundingBox(); return g.boundingBox.clone().applyMatrix4(o.matrixWorld); });
    return out;
  }
  addEntities(list, label = 'add') {
    const P = S.project;
    for (const e of list) { P.entities.push(e); this.add(e); }
    if (this.hideTriggers && list.some((e) => TRIGGER_OBJ.test(e.cls || ''))) this.setHideTriggers(false);
    markDirty('json'); emit('entities-changed');
    pushUndo({ label, undo: () => { for (const e of list) { P.entities.splice(P.entities.indexOf(e), 1); this.remove(e.id); } setSelection(S.selection.filter((i) => !list.find((e) => e.id === i))); markDirty('json'); emit('entities-changed'); },
               redo: () => { for (const e of list) { P.entities.push(e); this.add(e); } markDirty('json'); emit('entities-changed'); } });
  }
  // S101: remove some objects and add others as ONE undo step (split a model into its pieces)
  swapEntities(oldIds, newList, label = 'replace', meshesAdd = []) {
    const P = S.project, gone = oldIds.map(entityById).filter(Boolean), idx = gone.map((e) => P.entities.indexOf(e));
    const doIt = () => { for (const e of gone) { P.entities.splice(P.entities.indexOf(e), 1); this.remove(e.id); } for (const e of newList) { P.entities.push(e); this.add(e); }
      for (const m of meshesAdd) if (!P.meshes.some((x) => x.id === m.id)) P.meshes.push(m); setSelection(S.selection.filter((i) => !oldIds.includes(i))); markDirty('json'); emit('entities-changed'); };
    const undoIt = () => { for (const e of newList) { P.entities.splice(P.entities.indexOf(e), 1); this.remove(e.id); } gone.forEach((e, k) => { P.entities.splice(Math.min(idx[k], P.entities.length), 0, e); this.add(e); });
      P.meshes = P.meshes.filter((m) => !meshesAdd.some((x) => x.id === m.id)); setSelection(S.selection.filter((i) => !newList.some((e) => e.id === i))); markDirty('json'); emit('entities-changed'); };
    doIt();
    pushUndo({ label, undo: undoIt, redo: doIt });
  }
  deleteEntities(ids, label = 'delete') {          // S81: the Props eraser (one undo step for the whole dab)
    const P = S.project, list = ids.map(entityById).filter(Boolean);
    if (!list.length) return;
    const idx = list.map((e) => P.entities.indexOf(e));
    for (const e of list) { P.entities.splice(P.entities.indexOf(e), 1); this.remove(e.id); }
    setSelection(S.selection.filter((i) => !ids.includes(i))); markDirty('json'); emit('entities-changed');
    pushUndo({ label, undo: () => { list.forEach((e, k) => { P.entities.splice(Math.min(idx[k], P.entities.length), 0, e); this.add(e); }); markDirty('json'); emit('entities-changed'); },
               redo: () => { for (const e of list) { P.entities.splice(P.entities.indexOf(e), 1); this.remove(e.id); } markDirty('json'); emit('entities-changed'); } });
  }
  deleteSelected() {
    const P = S.project, sel = S.selection.map(entityById).filter(Boolean);
    const list = [...sel, ...sel.map((e) => this.digOf(e.id)).filter((d) => d && !sel.includes(d))];      // a buried thing goes with its dig spot
    if (!list.length) return;
    const idx = list.map((e) => P.entities.indexOf(e));
    for (const e of list) { P.entities.splice(P.entities.indexOf(e), 1); this.remove(e.id); }
    setSelection([]); markDirty('json'); emit('entities-changed');
    pushUndo({ label: 'delete', undo: () => { list.forEach((e, k) => { P.entities.splice(Math.min(idx[k], P.entities.length), 0, e); this.add(e); }); markDirty('json'); emit('entities-changed'); },
               redo: () => { for (const e of list) { P.entities.splice(P.entities.indexOf(e), 1); this.remove(e.id); } setSelection([]); markDirty('json'); emit('entities-changed'); } });
  }
  duplicateSelected(offset = [200, 0]) {
    const copies = [];
    for (const e of S.selection.map(entityById).filter(Boolean)) {
      const c = JSON.parse(JSON.stringify(e)); c.id = Math.random().toString(36).slice(2, 12); c.pos[0] += offset[0]; c.pos[1] += offset[1];
      const d = this.digOf(e.id), gz = this.groundZ(c.pos[0], c.pos[1]);
      if (d) {                                       // a buried thing is copied buried: its dig spot goes along, on the ground, the thing at the same height above / below it
        const dc = JSON.parse(JSON.stringify(d)); dc.id = Math.random().toString(36).slice(2, 12); dc.pos = [d.pos[0] + offset[0], d.pos[1] + offset[1], isFinite(gz) ? gz : d.pos[2]];
        c.pos[2] = dc.pos[2] + (e.pos[2] - d.pos[2]); copies.push(c, dc);       // the thing first: the dig spot is then hidden as its part when added
      } else { c.pos[2] = gz; copies.push(c); }
    }
    if (!copies.length) return;
    this.addEntities(copies, 'duplicate'); setSelection(copies.filter((c) => !this.isOwnedDig(c.id)).map((c) => c.id));
  }
  mirrorSelected(axis = 'x') {
    const T = S.terrain, cx = T.origin[0] + (T.n - 1) * T.cell / 2, cy = T.origin[1] + (T.n - 1) * T.cell / 2;
    const copies = S.selection.map(entityById).filter(Boolean).map((e) => {
      const c = JSON.parse(JSON.stringify(e)); c.id = Math.random().toString(36).slice(2, 12);
      if (axis === 'x') { c.pos[0] = 2 * cx - c.pos[0]; c.yaw = 180 - (c.yaw || 0); } else { c.pos[1] = 2 * cy - c.pos[1]; c.yaw = -(c.yaw || 0); }
      c.pos[2] = this.groundZ(c.pos[0], c.pos[1]); return c;
    });
    if (copies.length) { this.addEntities(copies, 'mirror'); setSelection(copies.map((c) => c.id)); }
  }
  arraySelected(count, dx, dy, dz = 0) {
    const out = [];
    for (const e of S.selection.map(entityById).filter(Boolean)) for (let k = 1; k <= count; k++) {
      const c = JSON.parse(JSON.stringify(e)); c.id = Math.random().toString(36).slice(2, 12); c.pos = [e.pos[0] + dx * k, e.pos[1] + dy * k, e.pos[2] + dz * k]; out.push(c);
    }
    if (out.length) { this.addEntities(out, 'array'); setSelection(out.map((c) => c.id)); }
  }
  // the floor a buried thing's dig spot goes on (user 2026-10-29: "make the ground button also set them at the good height if they are in a pot or
  // something"): the highest solid surface under it - the soil of a pot or planter, a crate, a rock (terrain_ui.surfaceZ, the props tool's own
  // 'solid' list; plants and flowers do not count) - looked for from 4 m over it or over the ground, else the ground
  isBuryable(e) { return !!buryInfo(e); }
  buriedFloorZ(x, y, z) {
    const g = this.groundZ(x, y, z + 30), top = Math.max(z, isFinite(g) ? g : z) + 400;
    const s = this.surfaceZ ? this.surfaceZ(x, y, top) : null;
    return s != null && isFinite(s) ? s : g;
  }
  dropToGround() {
    const sel = S.selection.map(entityById).filter(Boolean); if (!sel.length) return;
    const cd = window.P4 && window.P4.connections ? window.P4.connections() : null;      // a clay bridge: 23 cm under the Pikmin floor, like every game bridge
    this._transformCommand(sel, (e) => { const br = cd && /BridgeFlexible/.test(e.cls || '') ? (cd.bridges || {})[e.id] : null;
      // every object: its Pikmin floor + the height the game gives its kind over it (standZ); no floor under it at all: it stays where it is
      const z = br && br.floor !== null && br.floor !== undefined ? br.floor - 23 : (e.props && e.props.buried && buryInfo(e)) ? this.buriedFloorZ(e.pos[0], e.pos[1], e.pos[2]) : this.standZ(e);
      if (z != null && isFinite(z)) e.pos[2] = +z.toFixed(1); }, 'drop to ground');      // the floor right under it, not a ledge above
  }
  // S106: new places (x, y) and / or turns / sizes for the selected objects from fn(list) -> [{x, y, yaw, scale} | [x, y]]; what stands on
  // the ground stays on it; one undo step. 'scale' multiplies the selection's average size (pressing Random size again stays around it)
  arrangeSelected(fn, label) {
    const sel = S.selection.map(entityById).filter((e) => e && !this.locked.has(e.id)); if (!sel.length) return;
    const so = sel.map((e) => (this.followsGround(e) ? this._standOff(e) : null)), avg = sel.reduce((s, e) => s + e.scale[0], 0) / sel.length, res = fn(sel);
    this._transformCommand(sel, (e) => {
      const k = sel.indexOf(e), r = res[k]; if (!r) return;
      const x = Array.isArray(r) ? r[0] : r.x, y = Array.isArray(r) ? r[1] : r.y;
      if (x != null && y != null) { e.pos[0] = +x.toFixed(1); e.pos[1] = +y.toFixed(1); if (so[k] != null) e.pos[2] = +(this.groundZ(x, y, e.pos[2] + 200) + so[k]).toFixed(1); }
      if (r.yaw != null) e.yaw = +((((r.yaw + 180) % 360) + 360) % 360 - 180).toFixed(1);
      if (r.scale != null) { const f = e.scale[0] ? avg * r.scale / e.scale[0] : 1; e.scale = e.scale.map((v) => +(v * f).toFixed(3)); }
    }, label);
  }
  // S120: tilt the selected objects so they lean with the ground under them (their up = the ground's normal, their turn kept); 'amount' 0..1.
  // Unreal FRotator: up = (-(cR sP cY + sR sY), cY sR - cR sP sY, cR cP) -> in the object's turned frame: forward part = -cR sP, right part = sR
  leanWithGround(amount = 1, label = 'lean with the ground') {
    const sel = S.selection.map(entityById).filter((e) => e && !this.locked.has(e.id) && this.followsGround(e)); if (!sel.length) return 0;
    const d = 50, deg = 180 / Math.PI;
    this._transformCommand(sel, (e) => {
      const [x, y] = e.pos, z0 = e.pos[2] + 100;
      const gx = (this.groundZ(x + d, y, z0) - this.groundZ(x - d, y, z0)) / (2 * d), gy = (this.groundZ(x, y + d, z0) - this.groundZ(x, y - d, z0)) / (2 * d);
      const L = Math.hypot(gx, gy, 1), nx = -gx / L, ny = -gy / L, nz = 1 / L, yw = (e.yaw || 0) / deg;
      const nf = nx * Math.cos(yw) + ny * Math.sin(yw), nr = -nx * Math.sin(yw) + ny * Math.cos(yw);
      const pitch = Math.atan2(-nf, nz) * deg, roll = Math.atan2(nr, Math.hypot(nf, nz)) * deg;
      e.tilt = [+(pitch * amount).toFixed(1), +(roll * amount).toFixed(1)];
    }, label);
    return sel.length;
  }
  // S106: copies of e at the given places [{x, y, yaw, scale}] (yaw / scale null = like e), standing on the ground like e does
  copiesAt(e, places, label = 'copies along a line') {
    const so = this.followsGround(e) ? this._standOff(e) : null;
    const out = places.map((pl) => {
      const c = JSON.parse(JSON.stringify(e)); c.id = Math.random().toString(36).slice(2, 12);
      c.pos = [+pl.x.toFixed(1), +pl.y.toFixed(1), so != null ? +(this.groundZ(pl.x, pl.y) + so).toFixed(1) : e.pos[2]];
      if (pl.yaw != null) c.yaw = +((((pl.yaw + 180) % 360) + 360) % 360 - 180).toFixed(1);
      if (pl.scale != null) c.scale = e.scale.map((v) => +(v * pl.scale).toFixed(3));
      return c;
    });
    if (out.length) { this.addEntities(out, label); setSelection([e.id, ...out.map((c) => c.id)]); }
    return out;
  }
  alignSelected(axis, mode) {
    const sel = S.selection.map(entityById).filter(Boolean); if (sel.length < 2) return;
    const k = { x: 0, y: 1, z: 2 }[axis]; const vals = sel.map((e) => e.pos[k]);
    const t = mode === 'min' ? Math.min(...vals) : mode === 'max' ? Math.max(...vals) : vals.reduce((a, b) => a + b, 0) / vals.length;
    this._transformCommand(sel, (e) => { e.pos[k] = t; }, 'align');
  }
  _transformCommand(list, fn, label) {
    const before = list.map((e) => ({ pos: e.pos.slice(), yaw: e.yaw, scale: e.scale.slice(), tilt: e.tilt ? e.tilt.slice() : e.tilt }));
    list.forEach(fn);
    const after = list.map((e) => ({ pos: e.pos.slice(), yaw: e.yaw, scale: e.scale.slice(), tilt: e.tilt ? e.tilt.slice() : e.tilt }));
    const set = (st) => { list.forEach((e, i) => { e.pos = st[i].pos.slice(); e.yaw = st[i].yaw; e.scale = st[i].scale.slice(); if (st[i].tilt === undefined) delete e.tilt; else e.tilt = st[i].tilt && st[i].tilt.slice(); const g = this.proxies.get(e.id); if (g) this.applyTransform(e, g); }); this.refreshSelection(); markDirty('json'); emit('entity-edited'); };
    set(after);
    pushUndo({ label, undo: () => set(before), redo: () => set(after) });
  }
  setPose(list, patchFn, label) { this._transformCommand(list, patchFn, label); }

  // ---- gizmo ---------------------------------------------------------------------------------------------------
  setGizmoMode(m) { this.gizmo.setMode(m); }
  // user 2026-11-30 "do 3 the grid. that it snaps to the ground or with a simple button you get the free move again" (it was switched off 2026-10-21):
  // the toolbar's Snap to grid / Free move button; snapped: moves in GRID steps (the move itself, so a group keeps its layout), turns in 15 degree steps
  setSnap() {
    const on = snapOn();
    this.gizmo.setTranslationSnap(null); this.gizmo.setRotationSnap(on ? THREE.MathUtils.degToRad(15) : null); this.gizmo.setScaleSnap(null);
  }
  // the yellow selection box (user 2026-12-03: a wall's box was far bigger than the wall): only what is shown counts - the game's invisible air
  // walls, hidden stand-in symbols and hidden helpers inside the object were measured too - and the box turns with the object instead of
  // growing to the world axes. With View > Hidden walls on, the walls are shown and counted.
  _selBoxFor(g) {
    g.updateMatrixWorld(true);
    const inv = new THREE.Matrix4().copy(g.matrixWorld).invert(), m = new THREE.Matrix4();
    const box = new THREE.Box3(), part = new THREE.Box3();
    const shown = (o) => { for (let p = o; p && p !== g.parent; p = p.parent) if (!p.visible) return false; return true; };
    const drawn = (mt) => (Array.isArray(mt) ? mt.some((x) => x && x.visible !== false) : !mt || mt.visible !== false);
    g.traverse((o) => {
      if (!o.isMesh || !o.geometry || !shown(o) || !drawn(o.material)) return;
      if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
      part.copy(o.geometry.boundingBox).applyMatrix4(m.multiplyMatrices(inv, o.matrixWorld));
      box.union(part);
    });
    if (box.isEmpty()) return new THREE.BoxHelper(g, '#ffee55');
    const holder = new THREE.Group(); holder.matrixAutoUpdate = false; holder.matrix.copy(g.matrixWorld);
    holder.add(new THREE.Box3Helper(box, '#ffee55'));
    return holder;
  }
  refreshSelection() {
    this.selBox.clear();
    const sel = S.selection.map(entityById).filter((e) => e && !this.locked.has(e.id));
    for (const id of S.selection) { const g = this.proxies.get(id); if (g) this.selBox.add(this._selBoxFor(g)); }
    const propTool = S.tool === 'terrain' && S.terra && S.terra.mode === 'props' && sel.length && sel.every((e) => e.kind === 'prop');   // props panel: move / turn / size the picked prop
    if (!sel.length || (S.tool !== 'select' && !propTool)) { this.gizmo.detach(); this.gizmo.visible = false; return; }
    const c = new THREE.Vector3(); sel.forEach((e) => c.add(this._handlePoint(e))); c.divideScalar(sel.length);
    this.pivot.position.copy(c); this.pivot.rotation.set(0, 0, sel.length === 1 ? -THREE.MathUtils.degToRad(sel[0].yaw || 0) : 0); this.pivot.scale.set(1, 1, 1);
    if (sel.length === 1 && sel[0].tilt && (sel[0].tilt[0] || sel[0].tilt[1])) this.pivot.quaternion.copy(viewQuat(sel[0].tilt[0], sel[0].yaw || 0, sel[0].tilt[1]));   // the handle starts at its tilt
    this.pivot.updateMatrixWorld(true);
    this.gizmo.attach(this.pivot); this.gizmo.visible = true;
    this.gizmo.setSpace(sel.length === 1 && this.gizmo.mode !== 'translate' ? 'local' : 'world');
  }
  // where the move handle sits for one object (view coords): its pivot, unless the pivot lies outside its own model - game meshes built in place
  // in their level have the pivot metres away (user 2026-10-28: 'why do some props still have their move so far from their body?') - then the
  // bottom middle of the model
  _handlePoint(e) {
    const p = U2V(...e.pos), g = this.proxies.get(e.id);
    if (!g) return p;
    const box = new THREE.Box3().setFromObject(g);
    if (box.isEmpty() || box.clone().expandByScalar(50).containsPoint(p)) return p;
    const c = box.getCenter(new THREE.Vector3()); c.z = box.min.z;
    return c;
  }
  _dragStart() {
    if (!this.dragging) return;
    this.drag = { sel: S.selection.map(entityById).filter((e) => e && !this.locked.has(e.id)) };
    this.drag.before = this.drag.sel.map((e) => ({ pos: e.pos.slice(), yaw: e.yaw, scale: e.scale.slice(), tilt: e.tilt ? e.tilt.slice() : e.tilt }));
    this.drag.p0 = this.pivot.position.clone(); this.drag.q0 = this.pivot.quaternion.clone(); this.drag.s0 = this.pivot.scale.clone();
    this.drag.rz0 = this.pivot.rotation.z;
    // what stands on the ground keeps standing on it while it is moved sideways (user 2026-10-21): its height above the floor under it at the start
    this.drag.ground = this.drag.sel.map((e) => this.followsGround(e) ? this._standOff(e) : null);
  }
  // things that stay on the ground when moved: not volumes / hidden helpers / water, clay bridges (their own height rule), rope-hung or flying things
  followsGround(e) {
    if (!e || e.marker || e.kind === 'module' || e.kind === 'mesh' || INVISIBLE_HELPER.test(e.cls || '') || WATER_OBJ.test(e.cls || '') || /BridgeFlexible|NavMeshTrigger|QuestArea|Sound|Spline|Camera/.test(e.cls || '')) return false;
    return !(e.props && e.props.hung) && !this._digPairs().dig.has(e.id);
  }
  _standOff(e) {               // its height above the floor right under it, when it stands on it (-15 .. +60 cm over ground + lift), else null (it floats on purpose)
    const gz = this.groundZ(e.pos[0], e.pos[1], e.pos[2] + 60);
    if (gz == null || !isFinite(gz)) return null;
    const off = e.pos[2] - gz, lift = this._lift.get(e.cls) || 0;
    return off - lift > -15 && off - lift < 60 ? Math.max(off, lift) : null;
  }
  _dragMove() {
    const d = this.drag; if (!d || !d.sel.length) return;
    const dp = this.pivot.position.clone().sub(d.p0);
    const rz = this.pivot.rotation.z - d.rz0;
    d.sel.forEach((e, i) => {
      const b = d.before[i];
      let rel = new THREE.Vector3(b.pos[0], -b.pos[1], b.pos[2]).sub(d.p0);
      if (this.gizmo.mode === 'rotate') { const c = Math.cos(rz), s = Math.sin(rz); rel = new THREE.Vector3(rel.x * c - rel.y * s, rel.x * s + rel.y * c, rel.z); }
      if (this.gizmo.mode === 'scale') rel.multiply(this.pivot.scale);
      const np = d.p0.clone().add(rel).add(this.gizmo.mode === 'translate' ? dp : new THREE.Vector3());
      if (this.gizmo.mode === 'translate') { const g = snapOn() ? GRID : 0, sd = g ? new THREE.Vector3(Math.round(dp.x / g) * g, Math.round(dp.y / g) * g, dp.z) : dp; np.copy(new THREE.Vector3(b.pos[0], -b.pos[1], b.pos[2]).add(sd)); }
      e.pos = [np.x, -np.y, np.z];
      const stand = d.ground ? (d.ground[i] != null ? d.ground[i] : snapOn() && this.followsGround(e) ? 0 : null) : null;     // snapped: things that stand go onto the ground
      if (this.gizmo.mode === 'translate' && Math.abs(dp.z) < 0.01 && stand != null && d.sel.length <= 40) {   // moved sideways: stays on the ground
        const gz = this.groundZ(e.pos[0], e.pos[1], b.pos[2] + 150); if (gz != null && isFinite(gz)) e.pos[2] = +(gz + stand).toFixed(1);
      }
      if (this.gizmo.mode === 'rotate' && d.sel.length === 1) {         // one object: all three rings (turn + tilt forward / back + tilt sideways)
        const r = ueRotOf(this.pivot.quaternion), k = (v) => Math.round(v * 10) / 10;
        e.yaw = k(r.yaw); e.tilt = Math.abs(r.pitch) < 0.05 && Math.abs(r.roll) < 0.05 ? (b.tilt ? [0, 0] : b.tilt) : [k(r.pitch), k(r.roll)];
        e.pos = b.pos.slice();
        const bp = new THREE.Vector3(b.pos[0], -b.pos[1], b.pos[2]);
        if (bp.distanceTo(d.p0) > 1) {                 // the handle is not on its pivot (a model built away from it): turn it around the handle
          const a = -THREE.MathUtils.degToRad(e.yaw - (b.yaw || 0)), cs = Math.cos(a), sn = Math.sin(a), rx = bp.x - d.p0.x, ry = bp.y - d.p0.y;
          e.pos = [d.p0.x + rx * cs - ry * sn, -(d.p0.y + rx * sn + ry * cs), b.pos[2]];
        }
      } else if (this.gizmo.mode === 'rotate') e.yaw = b.yaw - THREE.MathUtils.radToDeg(rz);
      if (this.gizmo.mode === 'scale') e.scale = [b.scale[0] * this.pivot.scale.x, b.scale[1] * this.pivot.scale.y, b.scale[2] * this.pivot.scale.z];
      const g = this.proxies.get(e.id); if (g) this.applyTransform(e, g);
    });
    emit('entity-edited');
  }
  _dragEnd() {
    const d = this.drag; this.drag = null; if (!d || !d.sel.length) return;
    const after = d.sel.map((e) => ({ pos: e.pos.slice(), yaw: e.yaw, scale: e.scale.slice(), tilt: e.tilt ? e.tilt.slice() : e.tilt }));
    if (JSON.stringify(after) === JSON.stringify(d.before)) return;
    const list = d.sel, before = d.before;
    const set = (st) => { list.forEach((e, i) => { e.pos = st[i].pos.slice(); e.yaw = st[i].yaw; e.scale = st[i].scale.slice(); if (st[i].tilt === undefined) delete e.tilt; else e.tilt = st[i].tilt && st[i].tilt.slice(); const g = this.proxies.get(e.id); if (g) this.applyTransform(e, g); }); this.refreshSelection(); markDirty('json'); emit('entity-edited'); };
    markDirty('json'); pushUndo({ label: 'transform', undo: () => set(before), redo: () => set(after) });
    this.refreshSelection();
    if (list.some((e) => /\/G(OnyonCamp|PodCamp)\w*\./.test(e.cls || '')) && list.some((e, i) => Math.hypot(e.pos[0] - before[i].pos[0], e.pos[1] - before[i].pos[1], e.pos[2] - before[i].pos[2]) > 1)) emit('bases-moved', list);   // basepad.js
    setTimeout(() => emit('entity-edited'));          // the Inspector shows the new position / turn / tilt (it waits while the handle is dragged)
  }

  // ---- picking -------------------------------------------------------------------------------------------------------
  entityAt(e) {
    const hit = this.vp.pick(e, [this.group]);
    if (!hit) return null;
    let o = hit.object; while (o && !o.userData.entityId) o = o.parent;
    const id = o ? o.userData.entityId : null;
    return id && this._digPairs().dig.has(id) ? this._digPairs().dig.get(id) : id;      // a game dig spot's mound: the thing it buries
  }
  entitiesInRect(x0, y0, x1, y1) {
    const r = this.vp.renderer.domElement.getBoundingClientRect(); const out = [];
    const [ax, bx] = [Math.min(x0, x1), Math.max(x0, x1)], [ay, by] = [Math.min(y0, y1), Math.max(y0, y1)];
    for (const [id, g] of this.proxies) {
      if (!g.visible || this.locked.has(id) || this._digPairs().dig.has(id)) continue;      // a dig spot goes with the thing it buries
      const v = g.position.clone().project(this.vp.camera);
      const sx = r.left + (v.x + 1) / 2 * r.width, sy = r.top + (1 - v.y) / 2 * r.height;
      if (v.z < 1 && sx >= ax && sx <= bx && sy >= ay && sy <= by) out.push(id);
    }
    return out;
  }

  // ---- volumes (water, lava, air walls, camera blockers, nav modifiers, drone collision ...) -----------------------
  buildVolumes() {
    this.volGroup.clear();
    for (const v of S.project.volumes) {
      const col = VOLUME_STYLE[v.type] || '#ffffff';
      const g = new THREE.Group();
      const geo = new THREE.BoxGeometry(1, 1, 1);
      const m = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: v.type === 'airwall' ? 0.12 : 0.28, depthWrite: false }));
      const e = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: col }));
      g.add(m, e);
      g.position.copy(U2V(v.center[0], v.center[1], v.center[2] + v.size[2] / 2));
      g.rotation.z = -THREE.MathUtils.degToRad(v.yaw || 0);
      g.scale.set(v.size[0], v.size[1], v.size[2]);
      g.userData.volumeId = v.id; g.userData.volType = v.type; g.userData.col = col;
      g.visible = !this.hideBoxes && !(this.hideSound && v.type === 'sound') && !(this.hideWater && (v.type === 'water' || v.type === 'killplane'));   // S144 sound boxes / S153 water boxes hidden with their switch
      this.volGroup.add(g);
    }
    if (this.onVolumes) this.onVolumes();          // S147: the picked box keeps its handles
  }
  addVolume(v) { S.project.volumes.push(v); this.buildVolumes(); markDirty('json'); emit('entities-changed'); pushUndo({ label: 'add volume', undo: () => { S.project.volumes.pop(); this.buildVolumes(); markDirty('json'); emit('entities-changed'); }, redo: () => { S.project.volumes.push(v); this.buildVolumes(); markDirty('json'); emit('entities-changed'); } }); }

  // ---- routes / nav links ---------------------------------------------------------------------------------------------
  buildRoutes() {
    this.pathGroup.clear();
    const mk = (pts, color, dashed = false) => {
      const geo = new THREE.BufferGeometry().setFromPoints(pts.map((p) => U2V(p[0], p[1], p[2] + 20)));
      const l = new THREE.Line(geo, dashed ? new THREE.LineDashedMaterial({ color, dashSize: 60, gapSize: 40, depthTest: false }) : new THREE.LineBasicMaterial({ color, depthTest: false }));
      if (dashed) l.computeLineDistances(); l.renderOrder = 8; return l;
    };
    const dot = (p, color, r = 18) => { const s = new THREE.Mesh(new THREE.SphereGeometry(r, 10, 8), new THREE.MeshBasicMaterial({ color, depthTest: false })); s.position.copy(U2V(p[0], p[1], p[2] + 20)); s.renderOrder = 9; return s; };
    for (const l of (S.project.links || [])) {
      const a = S.project.entities.find((x) => x.id === l.from), b = S.project.entities.find((x) => x.id === l.to);
      if (a && b) this.pathGroup.add(mk([[a.pos[0], a.pos[1], a.pos[2] + 120], [b.pos[0], b.pos[1], b.pos[2] + 120]], '#ff77dd', true));
    }
    for (const r of S.project.routes) {
      const col = { carry: '#4aa3df', patrol: '#e0b341', walk: '#6fbf5a' }[r.type] || '#fff';
      this.pathGroup.add(mk(r.closed ? [...r.points, r.points[0]] : r.points, col));
      r.points.forEach((p, i) => this.pathGroup.add(dot(p, i === 0 ? '#ffffff' : col)));
    }
    drawWaypoints(this.pathGroup, mk, dot);
    // (user 2026-12-05 "When you click on an enemy or object that has a path connected light up the path nodes"): the paths the selected objects
    // follow (connections.js litPaths: their 'Path name to follow') are drawn like a selected path - yellow, big nodes - without the drag handles
    let lit = new Set(); try { lit = (this.litPaths && this.litPaths()) || lit; } catch (err) { /* no connection data yet */ }
    for (const [id, pth] of Object.entries(S.paths || {})) {                 // enemy paths (Waterwraith, Bulbear, Smoky Progg routes ...)
      const en = S.project.entities.find((x) => x.id === id); if (!en) continue;
      const pts = (en.props && en.props.path) || pth.points; if (!pts || pts.length < 1) continue;
      const own = S.selection.includes(id), sel = own || lit.has(id);
      const pl = mk(pts.length > 1 ? pts : [pts[0], pts[0]], sel ? '#ffd54f' : '#e88fb0', !sel); pl.userData.pathId = id; this.pathGroup.add(pl);
      if (Math.hypot(en.pos[0] - pts[0][0], en.pos[1] - pts[0][1], en.pos[2] - pts[0][2]) > 250) { const an = mk([[en.pos[0], en.pos[1], en.pos[2] - 20], pts[0]], '#e88fb0', true); an.material.transparent = true; an.material.opacity = 0.6; this.pathGroup.add(an); }   // the anchor (it can hang high above, the game's own placement) to where its path starts   // clickable to link an enemy (connections.pathAt)
      const plat = isPlatform(en);
      pts.forEach((q, i) => { if (plat && i === 0) return; const d = dot(q, i === 0 ? '#ffffff' : sel ? '#ffd54f' : '#e88fb0', sel ? 45 : 26); d.userData.pathId = id; if (own) d.userData.handle = { kind: 'path', id, i }; this.pathGroup.add(d); });   // a platform's point 1 is the platform itself: move the platform
    }
    // the carry check's routes: only with Help > Debug: show hidden options (user 2026-12-06 "Hide the check paths by default only enabled when debug is on")
    if (S.carry && S.tool !== 'waypoint' && revealHidden()) for (const c of S.carry.results) if (c.reachable) this.pathGroup.add(mk(c.path, c.size === 'big' ? CARRY_ROUTE_BIG : CARRY_ROUTE, true));     // own colour: white is the selection
    else { const e = entityById(c.id); if (e) this.pathGroup.add(dot(e.pos, '#ff2222', 40)); }

    this.applyPathVis();
  }

  // ---- scatter -------------------------------------------------------------------------------------------------------
  scatter(centerXY, radius, classes, count, opts) {
    const out = [];
    const minD = opts.minSpacing || 0;
    const existing = S.project.entities.filter((e) => e.scatter).map((e) => e.pos);
    for (let k = 0; k < count; k++) {
      const a = Math.random() * Math.PI * 2, r = Math.sqrt(Math.random()) * radius;
      const x = centerXY[0] + Math.cos(a) * r, y = centerXY[1] + Math.sin(a) * r;
      const T = S.terrain; if (x < T.origin[0] || y < T.origin[1] || x > T.origin[0] + (T.n - 1) * T.cell || y > T.origin[1] + (T.n - 1) * T.cell) continue;
      const z = this.groundZ(x, y);
      if (opts.maxSlope != null) { const dz = Math.max(Math.abs(this.groundZ(x + 100, y) - z), Math.abs(this.groundZ(x, y + 100) - z)); if (Math.atan(dz / 100) * 57.3 > opts.maxSlope) continue; }
      if (minD && (existing.concat(out.map((o) => o.pos))).some((p) => Math.hypot(p[0] - x, p[1] - y) < minD)) continue;
      const cls = classes[Math.floor(Math.random() * classes.length)];
      const s = 1 + (Math.random() - 0.5) * 2 * (opts.scaleVar || 0);
      out.push(this.newEntity({ cls: cls.cls, name: cls.name, category: cls.category, pos: [x, y, z], yaw: opts.randYaw === false ? 0 : Math.random() * 360, scale: [s, s, s], scatter: true,
        props: { num: 1, radius: 0, activity: 'EActivityTime::Allday', rebirth: 'ERebirthType::NoRebirth', birthCond: [], notes: '' } }));
    }
    if (out.length) this.addEntities(out, 'scatter ' + out.length);
    return out.length;
  }
}
