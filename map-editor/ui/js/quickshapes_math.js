// Quick shapes (S99, user 2026-10-24: "for the terrain can you let me place some basic shapes and stuff to quick and easy build things or maybe a
// smooth maker? Now only the AI can do this fast but not humans"). The maths only - no imports but cliffline.js (maths too), so
// tests/test_quickshapes.mjs can run it in node.
import { faceCorner, unfoldMoves } from './cliffline.js';
//
// T = { n, cell, origin: [x, y], h: Float32Array(n * n), water?: Uint8Array(n * n) }; height point [i, j] is at world
// (origin.x + j * cell, origin.y + i * cell); all sizes in Unreal cm (100 = 1 m).
//
// Three kinds of shape:
//   point shapes (one click):  hill, plateau, pit, crater, pad, terraced, pond, dunes
//   line shapes (two clicks):  ramp, path, ridge, trench
//   areas (click the corners): area + action plateau / pit / flat / pond / water / smooth / walkable
//   stamp (S105): a copied area (copyArea) pasted where you click - turned, mirrored, scaled, raised
// 'Set' shapes (plateau, pit, pad, pond, ramp, path, areas) give their top one height and blend their sides into the ground around them;
// 'add' shapes (hill, crater, terraced, dunes, ridge, trench) add their profile on top of the ground that is there.
// Sides: 'walkable' (as steep as Pikmin can walk, never steeper), 'steep' (a cliff one height point wide), 'soft' (a smooth slope spec.soft wide).

const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const sstep = (t) => { t = clamp(t, 0, 1); return t * t * (3 - 2 * t); };
const RAD = Math.PI / 180;
function hash2(i, j, seed) { let h = (i * 374761393 + j * 668265263 + seed * 144665) | 0; h = (h ^ (h >>> 13)) * 1274126177; h ^= h >>> 16; return ((h >>> 0) % 100000) / 100000; }
function vnoise(x, y, seed) {
  const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi, u = sstep(xf), v = sstep(yf);
  const a = hash2(xi, yi, seed), b = hash2(xi + 1, yi, seed), c = hash2(xi, yi + 1, seed), d = hash2(xi + 1, yi + 1, seed);
  return (a * (1 - u) + b * u) * (1 - v) + (c * (1 - u) + d * u) * v;
}

export const POINT_SHAPES = ['hill', 'plateau', 'pit', 'crater', 'pad', 'terraced', 'pond', 'dunes', 'spiral', 'mesa'];
export const LINE_SHAPES = ['ramp', 'path', 'ridge', 'trench', 'stairs', 'ledge'];
export const AREA_ACTIONS = ['plateau', 'pit', 'flat', 'pond', 'water', 'smooth', 'walkable', 'raise', 'lower', 'rough', 'layer', 'restore', 'wall'];
export const SET_SHAPES = ['plateau', 'pit', 'pad', 'pond', 'ramp', 'path', 'stairs', 'spiral', 'mesa'];
export const shapeClass = (kind) => (kind === 'area' ? 'area' : LINE_SHAPES.includes(kind) ? 'line' : 'point');

export function groundAt(T, x, y) {
  const n = T.n, fi = clamp((y - T.origin[1]) / T.cell, 0, n - 1), fj = clamp((x - T.origin[0]) / T.cell, 0, n - 1);
  const i0 = Math.min(Math.floor(fi), n - 2), j0 = Math.min(Math.floor(fj), n - 2), a = fi - i0, b = fj - j0, h = T.h;
  return h[i0 * n + j0] * (1 - a) * (1 - b) + h[i0 * n + j0 + 1] * (1 - a) * b + h[(i0 + 1) * n + j0] * a * (1 - b) + h[(i0 + 1) * n + j0 + 1] * a * b;
}
const worldX = (T, j) => T.origin[0] + j * T.cell, worldY = (T, i) => T.origin[1] + i * T.cell;

// ---- distances to the shape's outline (cm; negative inside) -------------------------------------------------------------------
function localOf(spec, x, y) {
  const a = (spec.turn || 0) * RAD, c = Math.cos(a), s = Math.sin(a), dx = x - spec.at[0], dy = y - spec.at[1];
  return [dx * c + dy * s, -dx * s + dy * c];
}
const radii = (spec) => [Math.max(spec.width, 1) / 2, Math.max(spec.length || spec.width, 1) / 2];
function sdPoint(spec, x, y) {
  const [lx, ly] = localOf(spec, x, y), [rx, ry] = radii(spec);
  if (spec.outline === 'square') {
    const qx = Math.abs(lx) - rx, qy = Math.abs(ly) - ry;
    return Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0);
  }
  return (Math.hypot(lx / rx, ly / ry) - 1) * Math.min(rx, ry);
}
// normalised radius (0 at the centre, 1 at the outline) for the profile shapes
function kPoint(spec, x, y) {
  const [lx, ly] = localOf(spec, x, y), [rx, ry] = radii(spec);
  if (spec.outline === 'square') return Math.max(Math.abs(lx) / rx, Math.abs(ly) / ry);
  return Math.hypot(lx / rx, ly / ry);
}
function segInfo(a, b, x, y) {
  const dx = b[0] - a[0], dy = b[1] - a[1], L2 = dx * dx + dy * dy || 1;
  const t = clamp(((x - a[0]) * dx + (y - a[1]) * dy) / L2, 0, 1);
  return { t, d: Math.hypot(x - (a[0] + dx * t), y - (a[1] + dy * t)) };
}
// ---- S109 curvy lines: spec.pts = the clicked points [[x, y, z?], ...] (3 or more); a smooth curve (Catmull-Rom) through them ---------
const curveCache = new WeakMap();
function curveOf(spec) {
  let c = curveCache.get(spec.pts); if (c) return c;
  const Q = spec.pts, P = [], ctrl = [0];
  const cr = (a, b, c2, d, u) => 0.5 * (2 * b + (-a + c2) * u + (2 * a - 5 * b + 4 * c2 - d) * u * u + (-a + 3 * b - 3 * c2 + d) * u * u * u);
  for (let k = 0; k < Q.length - 1; k++) {
    const p0 = Q[Math.max(k - 1, 0)], p1 = Q[k], p2 = Q[k + 1], p3 = Q[Math.min(k + 2, Q.length - 1)];
    const m = Math.max(2, Math.ceil(Math.hypot(p2[0] - p1[0], p2[1] - p1[1]) / 40));
    for (let i = 0; i < m; i++) { const u = i / m; P.push([cr(p0[0], p1[0], p2[0], p3[0], u), cr(p0[1], p1[1], p2[1], p3[1], u)]); }
    ctrl.push(P.length);
  }
  P.push([Q[Q.length - 1][0], Q[Q.length - 1][1]]);
  const cum = [0]; for (let i = 1; i < P.length; i++) cum.push(cum[i - 1] + Math.hypot(P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]));
  const L = cum[cum.length - 1] || 1;
  c = { P, cum, L, ctrlT: ctrl.map((i) => cum[Math.min(i, P.length - 1)] / L) };
  curveCache.set(spec.pts, c);
  return c;
}
// distance to the line (straight a-b, or the curve) and how far along it (0..1) the nearest point is
function lineInfo(spec, x, y) {
  if (!spec.pts || spec.pts.length < 3) return segInfo(spec.a, spec.b, x, y);
  const { P, cum, L } = curveOf(spec);
  let best = Infinity, bt = 0;
  for (let i = 0; i < P.length - 1; i++) {
    const a = P[i], b = P[i + 1], sl = cum[i + 1] - cum[i];
    if (Math.abs(x - a[0]) > best + sl || Math.abs(y - a[1]) > best + sl) continue;    // far from this piece
    const g = segInfo(a, b, x, y);
    if (g.d < best) { best = g.d; bt = (cum[i] + g.t * sl) / L; }
  }
  return { d: best, t: bt };
}
// distance + fraction along for every grid point of rect r, only near the curve (R cm from its middle line; further = Infinity): each curve
// piece fills the points around it - fast for long curves (a 600 m river on a 256 m map in well under a second)
function curveField(T, spec, r, R) {
  const { P, cum, L } = curveOf(spec), cols = r[3] - r[2] + 1, rows = r[1] - r[0] + 1, n = rows * cols, c = T.cell;
  const d = new Float32Array(n).fill(Infinity), tt = new Float32Array(n);
  for (let i = 0; i < P.length - 1; i++) {
    const a = P[i], b = P[i + 1], sl = cum[i + 1] - cum[i];
    const i0 = Math.max(r[0], Math.floor((Math.min(a[1], b[1]) - R - T.origin[1]) / c)), i1 = Math.min(r[1], Math.ceil((Math.max(a[1], b[1]) + R - T.origin[1]) / c));
    const j0 = Math.max(r[2], Math.floor((Math.min(a[0], b[0]) - R - T.origin[0]) / c)), j1 = Math.min(r[3], Math.ceil((Math.max(a[0], b[0]) + R - T.origin[0]) / c));
    for (let gi = i0; gi <= i1; gi++) for (let gj = j0; gj <= j1; gj++) {
      const g = segInfo(a, b, worldX(T, gj), worldY(T, gi)), k = (gi - r[0]) * cols + (gj - r[2]);
      if (g.d < d[k]) { d[k] = g.d; tt[k] = (cum[i] + g.t * sl) / L; }
    }
  }
  return { d, t: tt, cols };
}
// the world point at a fraction t (0..1) along the line
function pointAt(spec, t) {
  t = clamp(t, 0, 1);
  if (!spec.pts || spec.pts.length < 3) return [spec.a[0] + (spec.b[0] - spec.a[0]) * t, spec.a[1] + (spec.b[1] - spec.a[1]) * t];
  const { P, cum, L } = curveOf(spec), s = t * L;
  let i = 0; while (i < P.length - 2 && cum[i + 1] < s) i++;
  const f = (s - cum[i]) / ((cum[i + 1] - cum[i]) || 1);
  return [P[i][0] + (P[i + 1][0] - P[i][0]) * f, P[i][1] + (P[i + 1][1] - P[i][1]) * f];
}
// a ramp's height at t: straight between zA and zB, or (curve) through the height of every clicked point
function rampAt(T, spec) {
  const za = spec.zA ?? groundAt(T, ...spec.a), zb = spec.zB ?? groundAt(T, ...spec.b);
  if (!spec.pts || spec.pts.length < 3) return (t) => za + (zb - za) * t;
  const { ctrlT } = curveOf(spec), zs = spec.pts.map((p, k) => (k === 0 ? za : k === spec.pts.length - 1 ? zb : p[2] ?? groundAt(T, p[0], p[1])));
  return (t) => { t = clamp(t, 0, 1); let k = 0; while (k < ctrlT.length - 2 && ctrlT[k + 1] < t) k++; const f = (t - ctrlT[k]) / ((ctrlT[k + 1] - ctrlT[k]) || 1); return zs[k] + (zs[k + 1] - zs[k]) * clamp(f, 0, 1); };
}
// the line's length (cm)
export function lineLength(spec) { return spec.pts && spec.pts.length >= 3 ? curveOf(spec).L : Math.hypot(spec.b[0] - spec.a[0], spec.b[1] - spec.a[1]); }

export function insidePoly(poly, x, y) {
  let inside = false;
  for (let k = 0, m = poly.length - 1; k < poly.length; m = k++) {
    const [xi, yi] = poly[k], [xj, yj] = poly[m];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi || 1e-9) + xi) inside = !inside;
  }
  return inside;
}
function sdPoly(poly, x, y) {
  let d = Infinity;
  for (let k = 0, m = poly.length - 1; k < poly.length; m = k++) d = Math.min(d, segInfo(poly[m], poly[k], x, y).d);
  return insidePoly(poly, x, y) ? -d : d;
}

// ---- what a shape does ------------------------------------------------------------------------------------------------------------
const maxTan = (spec) => Math.tan(clamp((spec.maxSlopeDeg || 30) * 0.9, 5, 80) * RAD);
// how far a shape reaches past its top outline (cm)
function sideReach(T, spec, diff) {
  if (spec.sides === 'steep') return T.cell * 1.01;
  if (spec.sides === 'soft') return Math.max(spec.soft || 300, T.cell);
  return clamp(Math.abs(diff) / maxTan(spec), T.cell, 6000) + T.cell;
}
// footprint box (world cm) of the top outline
function topBox(spec) {
  const cls = shapeClass(spec.kind);
  if (spec.kind === 'mesa') { const r = Math.hypot(...radii(spec)) + mesaRamp(spec).L; return [spec.at[0] - r, spec.at[0] + r, spec.at[1] - r, spec.at[1] + r]; }
  if (spec.kind === 'stamp') { const P = spec.clip.poly.map((p) => stampWorld(spec, p[0], p[1])), xs = P.map((p) => p[0]), ys = P.map((p) => p[1]); return [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]; }
  if (cls === 'point') { const [rx, ry] = radii(spec), r = spec.outline === 'square' ? Math.hypot(rx, ry) : Math.max(rx, ry); return [spec.at[0] - r, spec.at[0] + r, spec.at[1] - r, spec.at[1] + r]; }
  if (cls === 'line' && spec.pts && spec.pts.length >= 3) { const w = spec.width / 2, P = curveOf(spec).P, xs = P.map((p) => p[0]), ys = P.map((p) => p[1]); return [Math.min(...xs) - w, Math.max(...xs) + w, Math.min(...ys) - w, Math.max(...ys) + w]; }
  if (cls === 'line') { const w = spec.width / 2; return [Math.min(spec.a[0], spec.b[0]) - w, Math.max(spec.a[0], spec.b[0]) + w, Math.min(spec.a[1], spec.b[1]) - w, Math.max(spec.a[1], spec.b[1]) + w]; }
  const xs = spec.poly.map((p) => p[0]), ys = spec.poly.map((p) => p[1]);
  return [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
}
const boxToRect = (T, b, m) => {
  const n = T.n, c = T.cell;
  return [clamp(Math.floor((b[2] - m - T.origin[1]) / c), 0, n - 1), clamp(Math.ceil((b[3] + m - T.origin[1]) / c), 0, n - 1),
          clamp(Math.floor((b[0] - m - T.origin[0]) / c), 0, n - 1), clamp(Math.ceil((b[1] + m - T.origin[0]) / c), 0, n - 1)];
};
const isSet = (spec) => SET_SHAPES.includes(spec.kind) || (spec.kind === 'area' && ['plateau', 'pit', 'flat', 'pond'].includes(spec.action));

// the height the top of a 'set' shape gets (null = it follows a line: ramp / path)
export function topHeight(T, spec) {
  if (spec.absTop != null && isSet(spec) && !['ramp', 'path', 'stairs', 'spiral'].includes(spec.kind)) return spec.absTop;     // 'exactly at' a height
  const base = spec.baseZ ?? groundAt(T, ...(spec.at || (spec.poly && spec.poly[0]) || spec.a));
  const H = spec.height || 0;
  switch (spec.kind === 'area' ? spec.action : spec.kind) {
    case 'plateau': case 'spiral': case 'mesa': return base + Math.abs(H);
    case 'pit': case 'pond': return base - Math.abs(H);
    case 'pad': case 'flat': return base;
    default: return null;
  }
}

// a path's height along its line: the ground under it, smoothed so the path has no bumps (sampled every height point)
function pathProfile(T, spec) {
  const L = lineLength(spec), m = Math.max(2, Math.ceil(L / T.cell));
  const raw = [];
  for (let k = 0; k <= m; k++) raw.push(groundAt(T, ...pointAt(spec, k / m)));
  const win = Math.max(1, Math.round(Math.max(spec.width, 300) / T.cell));
  let p = raw;
  for (let pass = 0; pass < 3; pass++) {
    const q = p.map((_, k) => { let s = 0, c = 0; for (let d = -win; d <= win; d++) { const kk = k + d; if (kk >= 0 && kk <= m) { s += p[kk]; c++; } } return s / c; });
    q[0] = raw[0]; q[m] = raw[m];         // the ends stay on the ground where you clicked
    p = q;
  }
  return (t) => { const f = clamp(t, 0, 1) * m, k = Math.min(Math.floor(f), m - 1); return p[k] + (p[k + 1] - p[k]) * (f - k); };
}

// the grid rectangle a shape changes: [i0, i1, j0, j1] (save it for undo before applyShape)
const ledgeFrameLite = (spec) => { const dx = spec.b[0] - spec.a[0], dy = spec.b[1] - spec.a[1], L = Math.hypot(dx, dy) || 1, ux = dx / L, uy = dy / L, k = spec.flip ? -1 : 1;
  return { L, ux, uy, nx: -uy * k, ny: ux * k, lowW: spec.low ?? 400, topW: spec.flatTop === false ? 0 : (spec.topW ?? 320) }; };
export function shapeRect(T, spec) {
  if (spec.kind === 'ledge') { const f = ledgeFrameLite(spec), m = Math.max(spec.blend ?? 100, 1) + 2 * T.cell, cs = ledgeCorners(spec, f, 0);
    return boxToRect(T, [Math.min(...cs.map((p) => p[0])), Math.max(...cs.map((p) => p[0])), Math.min(...cs.map((p) => p[1])), Math.max(...cs.map((p) => p[1]))], m); }
  const box = topBox(spec);
  if (spec.kind === 'stamp') return boxToRect(T, box, T.cell);
  let diff = Math.abs(spec.height || 0);
  if (isSet(spec) && spec.sides !== 'steep' && spec.sides !== 'soft') {
    // a set shape on uneven ground: its sides reach as far as the biggest height difference around it needs
    const top = topHeight(T, spec), r = boxToRect(T, box, 2000);
    let lo = Infinity, hi = -Infinity;
    for (let i = r[0]; i <= r[1]; i += 2) for (let j = r[2]; j <= r[3]; j += 2) { const v = T.h[i * T.n + j]; if (v < lo) lo = v; if (v > hi) hi = v; }
    const ref = top ?? (['ramp', 'path', 'stairs'].includes(spec.kind) ? (groundAt(T, ...spec.a) + groundAt(T, ...spec.b)) / 2 : 0);
    diff = Math.max(diff, Math.abs(hi - ref), Math.abs(ref - lo));
  }
  let reach = sideReach(T, spec, diff);
  if (['hill', 'crater', 'terraced', 'dunes'].includes(spec.kind)) reach = spec.kind === 'crater' ? Math.max(radii(spec)[0], radii(spec)[1]) * 0.3 : T.cell;
  if (spec.kind === 'area' && spec.action === 'smooth') reach = Math.max(spec.soft || 300, 200);
  if (spec.kind === 'area' && (spec.action === 'water' || spec.action === 'walkable' || spec.action === 'rough' || spec.action === 'layer')) reach = T.cell;
  if (spec.kind === 'area' && (spec.action === 'raise' || spec.action === 'lower' || spec.action === 'restore')) reach = Math.max(spec.soft || 300, T.cell);
  if (spec.kind === 'area' && spec.action === 'wall') reach = (spec.width || 200) / 2 + sideReach(T, spec, Math.abs(spec.height || 0));
  return boxToRect(T, box, reach + T.cell);
}

// distance (cm) of a world point to the shape's top outline (negative inside) - S102 paints tops / sides by it
// ---- bag ledge (user 2026-10-27: "a tool that can cut a steep horizontal slope ... to carve out for a bag"): the clicked line is the edge. The ground
// on one side (to the right going from the start to the end; Flip for the other side) becomes a flat floor `drop` below the edge, `low` deep, with a
// steep straight face on the line (about 50 cm wide, so it does not zig-zag on the grid); the top behind the edge is flattened `topW` deep for the bag
// (a paper bag stands 2.8 m behind the edge). Its ends and far sides blend into the ground around it over `blend`.
export function ledgeFrame(T, spec) {
  const dx = spec.b[0] - spec.a[0], dy = spec.b[1] - spec.a[1], L = Math.hypot(dx, dy) || 1, ux = dx / L, uy = dy / L;
  let nx = -uy, ny = ux; if (spec.flip) { nx = -nx; ny = -ny; }
  let zs = 0; for (let k = 0; k <= 8; k++) zs += groundAt(T, spec.a[0] + dx * k / 8 - nx * 60, spec.a[1] + dy * k / 8 - ny * 60);
  const top = zs / 9, drop = spec.drop ?? 61;
  return { L, ux, uy, nx, ny, top, low: top - drop, drop, lowW: spec.low ?? 400, topW: spec.flatTop === false ? 0 : (spec.topW ?? 320), blend: Math.max(spec.blend ?? 100, 1), face: spec.face ?? (drop <= 80 ? T.cell * 0.5 : Math.min(50, Math.max(T.cell, drop * 0.3))) };   // narrower on a low ledge (one cell): it stays a cliff Pikmin can not walk up
}
const ledgeLocal = (f, spec, x, y) => { const px = x - spec.a[0], py = y - spec.a[1]; return [px * f.ux + py * f.uy, px * f.nx + py * f.ny]; };
export function ledgeCorners(spec, f, grow = 0) {                   // the cut floor and the flattened top, as one outline (for the preview)
  const P = (s, d) => [spec.a[0] + f.ux * s + f.nx * d, spec.a[1] + f.uy * s + f.ny * d];
  return [P(-grow, -f.topW - grow), P(f.L + grow, -f.topW - grow), P(f.L + grow, f.lowW + grow), P(-grow, f.lowW + grow)];
}
function applyLedge(T, spec, r) {
  const f = ledgeFrame(T, spec), n = T.n, h = T.h;
  for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) {
    const [s, d] = ledgeLocal(f, spec, worldX(T, j), worldY(T, i));
    if (d < 0 && f.topW === 0) continue;                                        // the top is left as it is
    const outS = s < 0 ? -s : s > f.L ? s - f.L : 0, outD = d > f.lowW ? d - f.lowW : d < -f.topW ? -f.topW - d : 0;
    const w = 1 - sstep(Math.max(outS, outD) / f.blend); if (w <= 0) continue;
    // top behind the edge, the cut floor in front, the face between. A low ledge (80 cm or less) is a hard one-cell step: any point given a middle
    // height splits the drop into two half steps a Pikmin could walk (a heightfield can not hold a vertical face)
    const t = f.drop <= 80 ? (d > 0 ? 1 : 0) : sstep(d / f.face + 0.5), target = f.top + (f.low - f.top) * t;
    h[i * n + j] += (target - h[i * n + j]) * w;
  }
  // a hard step at an angle to the grid is a staircase seen from above (user 2026-10-28 screenshot next to the bag: big teeth); the corners of the
  // face (cliffline.faceCorner, like Straight wall) slide sideways onto the edge - the top side just behind, the floor side just in front; heights stay.
  // Other points near the edge lose an old move (their ground is flat now)
  if (f.drop <= 80 && T.offx) {
    const cls = (i, j) => { const [s, d] = ledgeLocal(f, spec, worldX(T, j), worldY(T, i)); return s < -T.cell || s > f.L + T.cell ? null : d <= 0; };
    for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) {
      const [s, d] = ledgeLocal(f, spec, worldX(T, j), worldY(T, i));
      if (s < -T.cell || s > f.L + T.cell || Math.abs(d) > 1.5 * T.cell) continue;
      if (d < 0 && f.topW === 0) continue;
      const top = faceCorner(n, i, j, cls, h), id = i * n + j;
      if (top == null) { T.offx[id] = 0; T.offy[id] = 0; continue; }
      const want = top ? -0.02 * T.cell : 0.06 * T.cell, mv = want - d;
      T.offx[id] = mv * f.nx; T.offy[id] = mv * f.ny;
    }
    unfoldMoves(T, r[0], r[1], r[2], r[3]);                                     // the ledge's ends: no corner slides past a point it left alone
  }
  return r;
}
export function shapeDistance(spec, x, y) {
  const cls = shapeClass(spec.kind);
  if (spec.kind === 'ledge') { const f = { ...ledgeFrameLite(spec) }, [s, d] = ledgeLocal(f, spec, x, y); return Math.max(s < 0 ? -s : s > f.L ? s - f.L : -Math.min(s, f.L - s), d > f.lowW ? d - f.lowW : d < -f.topW ? -f.topW - d : -Math.min(d + f.topW, f.lowW - d)); }
  if (spec.kind === 'stamp') { const [lx, ly] = stampLocal(spec, x, y); return sdPoly(spec.clip.poly, lx, ly) * (spec.scale || 1); }
  if (cls === 'point') return sdPoint(spec, x, y);
  if (cls === 'line') return lineInfo(spec, x, y).d - spec.width / 2;
  return sdPoly(spec.poly, x, y);
}
// blend a 'set' height into the ground by the sides rule; s = distance outside the top outline (<= 0 inside)
function setBlend(T, spec, old, target, s) {
  if (s <= 0) return target;
  if (spec.sides === 'steep' || spec.sides === 'soft') { const w = sideReach(T, spec, 0); return s >= w ? old : old + (target - old) * (1 - sstep(s / w)); }
  const allow = s * maxTan(spec);                     // walkable: never steeper than Pikmin can walk, ground that already fits stays
  return clamp(old, target - allow, target + allow);
}
function addFactor(T, spec, s) {
  if (s <= 0) return 1;
  const w = spec.sides === 'steep' || spec.sides === 'soft' ? sideReach(T, spec, 0) : Math.max(Math.abs(spec.height || 0) / maxTan(spec), T.cell);
  return s >= w ? 0 : 1 - sstep(s / w);
}

// changes T.h (and T.water for ponds / water) inside shapeRect(T, spec); returns the rectangle
export function applyShape(T, spec) {
  const r = shapeRect(T, spec), n = T.n, h = T.h, H = spec.height || 0;
  const cls = shapeClass(spec.kind), act = spec.kind === 'area' ? spec.action : spec.kind;
  if (spec.kind === 'area' && (act === 'smooth' || act === 'walkable')) {
    const mask = new Float32Array(n * n), feather = act === 'smooth' ? Math.max(spec.soft || 300, 1) : 1;
    for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) { const s = sdPoly(spec.poly, worldX(T, j), worldY(T, i)); mask[i * n + j] = s <= 0 ? 1 : 1 - sstep(s / feather); }
    if (act === 'smooth') smoothMap(T, { radius: spec.blur || 150, strength: spec.strength ?? 1, mask, rect: r });
    else walkableMap(T, { maxSlopeDeg: spec.maxSlopeDeg, mask, rect: r });
    return r;
  }
  if (act === 'stamp') return applyStamp(T, spec, r);
  if (act === 'ledge') return applyLedge(T, spec, r);
  const top = isSet(spec) ? topHeight(T, spec) : null;
  const along = act === 'ramp' || act === 'stairs' ? rampAt(T, spec) : act === 'path' ? pathProfile(T, spec) : null;
  const wave = Math.max(spec.width / 6, 400);
  let field = null;
  if (cls === 'line' && spec.pts && spec.pts.length >= 3) {          // S109: how far the rectangle reaches past the line = how far the field must go
    const box = topBox(spec), m = Math.max(box[0] - worldX(T, r[2]), worldX(T, r[3]) - box[1], box[2] - worldY(T, r[0]), worldY(T, r[1]) - box[3], T.cell);
    field = curveField(T, spec, r, spec.width / 2 + m + T.cell);
  }
  for (let i = r[0]; i <= r[1]; i++) {
    const y = worldY(T, i);
    for (let j = r[2]; j <= r[3]; j++) {
      const x = worldX(T, j), id = i * n + j, old = h[id];
      let s, t = 0;
      if (cls === 'point') s = sdPoint(spec, x, y);
      else if (field) { const k = (i - r[0]) * field.cols + (j - r[2]); s = field.d[k] - spec.width / 2; t = field.t[k]; if (!isFinite(s)) continue; }
      else if (cls === 'line') { const g = lineInfo(spec, x, y); s = g.d - spec.width / 2; t = g.t; }
      else s = sdPoly(spec.poly, x, y);
      switch (act) {
        case 'mesa': {                                    // S132: a plateau + a ramp down from its edge in the 'turn' direction
          const [lx, ly] = localOf(spec, x, y), [rx] = radii(spec), R = mesaRamp(spec), up = Math.abs(H);
          const along = lx - rx, sr = Math.max(Math.abs(ly) - R.w / 2, along > R.L ? along - R.L : 0, along < -rx ? -rx - along : 0);   // distance outside the ramp strip
          const rampZ = top - up * clamp(along / R.L, 0, 1);
          h[id] = Math.max(setBlend(T, spec, old, top, s), along > -rx ? setBlend(T, spec, old, rampZ, sr) : -Infinity);
          break;
        }
        case 'plateau': case 'pit': case 'pad': case 'flat': case 'pond':
          h[id] = setBlend(T, spec, old, top, s);
          if (act === 'pond' && s <= 0 && T.water) T.water[id] = 1;
          break;
        case 'water': if (s <= 0 && T.water) T.water[id] = 1; break;
        case 'raise': case 'lower': {                     // S111: the whole area up / down (its bumps stay), the edge fading out over 'soft'
          const w = s <= 0 ? 1 : 1 - sstep(s / Math.max(spec.soft || 300, 1)); if (w > 0) h[id] = old + (act === 'raise' ? 1 : -1) * Math.abs(H) * w; break;
        }
        case 'wall': {                                    // S127: a wall along the outline (both sides of the line), 'width' thick
          if (spec.gap > 0) {                             // a way in: no wall in the middle of the first side (first corner -> second)
            const g = segInfo(spec.poly[0], spec.poly[1], x, y), L = Math.hypot(spec.poly[1][0] - spec.poly[0][0], spec.poly[1][1] - spec.poly[0][1]);
            if (Math.abs(g.d - Math.abs(s)) < 1 && Math.abs(g.t * L - L / 2) < spec.gap / 2) break;
          }
          const se = Math.abs(s) - (spec.width || 200) / 2, f = addFactor(T, spec, se); h[id] = old + Math.abs(H) * f;
          if (f > 0.5 && T.water) T.water[id] = 0;              // S167 a wall is not water (a river running into the map's rim stops at it)
          break;
        }
        case 'restore': {                                 // S124: back to how the ground was when the map was opened (spec.orig), fading out over 'soft'
          const O = spec.orig; if (!O) break;
          const w = s <= 0 ? 1 : 1 - sstep(s / Math.max(spec.soft || 300, 1)); if (w <= 0) break;
          h[id] = old + (O.h[id] - old) * w;
          if (T.water && O.water && w >= 0.5) T.water[id] = O.water[id];
          if (T.splat && O.s0) for (let c = 0; c < 4; c++) { T.splat[0][id * 4 + c] = Math.round(T.splat[0][id * 4 + c] + (O.s0[id * 4 + c] - T.splat[0][id * 4 + c]) * w); T.splat[1][id * 4 + c] = Math.round(T.splat[1][id * 4 + c] + (O.s1[id * 4 + c] - T.splat[1][id * 4 + c]) * w); }
          break;
        }
        case 'rough': {                                   // S111: natural bumps (3 sizes of noise) inside the outline, fading in from its edge
          if (s >= 0) break;
          const z = Math.max(spec.bumpSize || 300, 50), amp = spec.bumpHeight ?? 50, w = sstep(-s / Math.max(spec.soft || 300, 1));
          const nz = 0.6 * vnoise(x / z, y / z, 11) + 0.3 * vnoise(x * 2 / z, y * 2 / z, 12) + 0.1 * vnoise(x * 4 / z, y * 4 / z, 13);
          h[id] = old + amp * (nz - 0.5) * 2 * w; break;
        }
        case 'ramp': case 'path': h[id] = setBlend(T, spec, old, along(t), s); break;
        case 'stairs': {                                  // S107: flat steps, the first at the start's height, the last at the end's
          const ns = clamp(Math.round(spec.steps || 6), 2, 40), k = Math.min(ns - 1, Math.floor(clamp(t, 0, 1) * ns));
          h[id] = setBlend(T, spec, old, along(k / (ns - 1)), s); break;
        }
        case 'spiral': {                                  // S107: a tower; its ramp winds up round it counter-clockwise from the 'turn' direction
          const [lx, ly] = localOf(spec, x, y), R = Math.max(spec.width, 1) / 2, rw = Math.min(spec.rampWidth || 250, R * 0.8), f = spiralAt(spec, lx, ly);
          h[id] = setBlend(T, spec, old, Math.hypot(lx, ly) <= R - rw || f > 1 ? top : top - Math.abs(H) * (1 - f), s); break;
        }
        case 'ridge': h[id] = old + Math.abs(H) * addFactor(T, spec, s); break;
        case 'trench': h[id] = old - Math.abs(H) * addFactor(T, spec, s); if (spec.water && s <= 0 && T.water) T.water[id] = 1; break;
        case 'hill': { const k = kPoint(spec, x, y); if (k < 1) h[id] = old + H * (Math.cos(Math.PI * k) + 1) / 2; break; }
        case 'crater': {
          const k = kPoint(spec, x, y); if (k > 1.35) break;
          const rim = Math.exp(-(((k - 0.8) / 0.17) ** 2)), bowl = k < 0.8 ? sstep(1 - k / 0.8) : 0;
          h[id] = old + Math.abs(H) * (0.7 * rim - 1.1 * bowl); break;
        }
        case 'terraced': {
          const k = kPoint(spec, x, y); if (k >= 1) break;
          const steps = clamp(Math.round(spec.steps || 4), 1, 20), sc = (1 - k) * steps, fl = Math.floor(sc), fr = sc - fl, riser = spec.sides === 'steep' ? 0.08 : spec.sides === 'soft' ? 0.6 : 0.3;
          h[id] = old + H * (fl + sstep((fr - (1 - riser)) / riser)) / steps; break;
        }
        case 'dunes': {
          const k = kPoint(spec, x, y); if (k >= 1) break;
          const [lx] = localOf(spec, x, y), nz = vnoise(x / (wave * 1.7), y / (wave * 1.7), spec.seed || 3);
          h[id] = old + H * (0.5 - 0.5 * Math.cos(2 * Math.PI * lx / wave + 2.2 * nz)) * (0.55 + 0.9 * nz) * sstep((1 - k) / 0.35); break;
        }
      }
    }
  }
  return r;
}

// S132: the ramp of a 'mesa' (plateau + ramp): as long as the walkable slope needs, rampWidth wide
function mesaRamp(spec) { return { L: Math.max(Math.abs(spec.height || 0) / Math.tan(clamp((spec.maxSlopeDeg || 30) * 0.8, 5, 60) * RAD), 100), w: Math.max(spec.rampWidth || 250, 100) }; }
// how far up the spiral ramp a local point is (0 = the bottom, 1 = the top, > 1 = the landing past the end)
function spiralAt(spec, lx, ly) {
  let phi = Math.atan2(ly, lx); if (phi < 0) phi += 2 * Math.PI;
  return phi / (2 * Math.PI * clamp(spec.spiralTurns ?? 0.85, 0.25, 1));
}
// the spiral ramp's slope (degrees) along the middle of the ramp
export function spiralSlope(spec) {
  const R = Math.max(spec.width, 1) / 2, rw = Math.min(spec.rampWidth || 250, R * 0.8), L = 2 * Math.PI * (R - rw / 2) * clamp(spec.spiralTurns ?? 0.85, 0.25, 1);
  return Math.atan(Math.abs(spec.height || 0) / Math.max(L, 1)) / RAD;
}

// ---- outlines for the preview (world points [x, y]) ------------------------------------------------------------------------------
export function outlinePoints(spec, grow = 0) {
  const cls = shapeClass(spec.kind), out = [];
  if (spec.kind === 'stamp') return spec.clip.poly.map((p) => stampWorld(spec, p[0], p[1]));
  if (cls === 'point') {
    const [rx, ry] = radii(spec), a = (spec.turn || 0) * RAD, c = Math.cos(a), s = Math.sin(a);
    const P = (lx, ly) => [spec.at[0] + lx * c - ly * s, spec.at[1] + lx * s + ly * c];
    if (spec.outline === 'square') {
      const X = rx + grow, Y = ry + grow, m = 12;
      for (const [x0, y0, x1, y1] of [[-X, -Y, X, -Y], [X, -Y, X, Y], [X, Y, -X, Y], [-X, Y, -X, -Y]]) for (let k = 0; k < m; k++) out.push(P(x0 + (x1 - x0) * k / m, y0 + (y1 - y0) * k / m));
    } else for (let k = 0; k < 64; k++) { const t = k / 64 * Math.PI * 2; out.push(P(Math.cos(t) * (rx + grow), Math.sin(t) * (ry + grow))); }
    return out;
  }
  if (spec.kind === 'ledge') return ledgeCorners(spec, ledgeFrameLite(spec), grow);
  if (cls === 'line' && spec.pts && spec.pts.length >= 3) {          // both sides of the curve, round ends
    const P = curveOf(spec).P, w = spec.width / 2 + grow, nrm = (i) => { const a = P[Math.max(i - 1, 0)], b = P[Math.min(i + 1, P.length - 1)], d = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1; return [-(b[1] - a[1]) / d, (b[0] - a[0]) / d]; };
    const st = Math.max(1, Math.floor(P.length / 120));
    for (let i = 0; i < P.length; i += st) { const n = nrm(i); out.push([P[i][0] + n[0] * w, P[i][1] + n[1] * w]); }
    const e = nrm(P.length - 1), ea = Math.atan2(e[1], e[0]);
    for (let k = 0; k <= 8; k++) { const t = ea - k / 8 * Math.PI; out.push([P[P.length - 1][0] + Math.cos(t) * w, P[P.length - 1][1] + Math.sin(t) * w]); }
    for (let i = P.length - 1; i >= 0; i -= st) { const n = nrm(i); out.push([P[i][0] - n[0] * w, P[i][1] - n[1] * w]); }
    const b0 = nrm(0), ba = Math.atan2(-b0[1], -b0[0]);
    for (let k = 0; k <= 8; k++) { const t = ba - k / 8 * Math.PI; out.push([P[0][0] + Math.cos(t) * w, P[0][1] + Math.sin(t) * w]); }
    return out;
  }
  if (cls === 'line') {
    const dx = spec.b[0] - spec.a[0], dy = spec.b[1] - spec.a[1], L = Math.hypot(dx, dy) || 1, ux = dx / L, uy = dy / L, w = spec.width / 2 + grow;
    const ang = Math.atan2(uy, ux);
    for (let k = 0; k <= 16; k++) { const t = ang + Math.PI / 2 + k / 16 * Math.PI; out.push([spec.a[0] + Math.cos(t) * w, spec.a[1] + Math.sin(t) * w]); }
    for (let k = 0; k <= 16; k++) { const t = ang - Math.PI / 2 + k / 16 * Math.PI; out.push([spec.b[0] + Math.cos(t) * w, spec.b[1] + Math.sin(t) * w]); }
    return out;
  }
  return spec.poly.map((p) => [p[0], p[1]]);
}
// how far the sides reach (cm) for the second preview outline (0 = no second line)
export function previewReach(T, spec) {
  if (spec.kind === 'stamp') return 0;
  if (['hill', 'terraced', 'dunes'].includes(spec.kind)) return 0;
  if (spec.kind === 'crater') return 0;
  if (spec.kind === 'area' && ['water', 'walkable', 'rough', 'layer'].includes(spec.action)) return 0;
  if (spec.kind === 'area' && ['raise', 'lower', 'restore'].includes(spec.action)) return Math.max(spec.soft || 300, 0);
  if (spec.kind === 'area' && spec.action === 'smooth') return Math.max(spec.soft || 300, 0);
  if (spec.sides === 'steep') return 0;
  if (spec.sides === 'soft') return spec.soft || 300;
  return Math.max(Math.abs(spec.height || 0), 50) / maxTan(spec);
}

// ---- S135 round corners: a closed smooth curve (Catmull-Rom) through the clicked corners, a point every ~step cm ----------------------
export function smoothPoly(poly, step = 100) {
  if (poly.length < 3) return poly.slice();
  const out = [], n = poly.length, cr = (a, b, c, d, u) => 0.5 * (2 * b + (-a + c) * u + (2 * a - 5 * b + 4 * c - d) * u * u + (-a + 3 * b - 3 * c + d) * u * u * u);
  for (let k = 0; k < n; k++) {
    const p0 = poly[(k - 1 + n) % n], p1 = poly[k], p2 = poly[(k + 1) % n], p3 = poly[(k + 2) % n];
    const m = Math.max(2, Math.ceil(Math.hypot(p2[0] - p1[0], p2[1] - p1[1]) / step));
    for (let i = 0; i < m; i++) { const u = i / m; out.push([cr(p0[0], p1[0], p2[0], p3[0], u), cr(p0[1], p1[1], p2[1], p3[1], u)]); }
  }
  return out;
}

// ---- S105 copy and paste ground -----------------------------------------------------------------------------------------------
// copyArea: the ground inside an outline - heights relative to the average ground along its outline, water, the 8 paint weights - sampled every
// height point in a grid around its middle (local cm). A stamp spec { kind: 'stamp', clip, at, baseZ, turn, mirror, scale, raise,
// heightScale, keepHeight, border, paint, water } pastes it: the middle lands at 'at', its ground level on the ground there (or at the copied
// height with keepHeight), raised by 'raise'; 'border' cm inside the outline fade into the ground that is there.
export function copyArea(T, poly) {
  const xs = poly.map((p) => p[0]), ys = poly.map((p) => p[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, c = T.cell, n = T.n;
  const nj = Math.max(2, Math.ceil((x1 - x0) / c) + 1), ni = Math.max(2, Math.ceil((y1 - y0) / c) + 1);
  // the ground level around it = the average ground along the outline (a copied hill stands on the ground where it is pasted)
  let bs = 0, bc = 0;
  for (let k = 0, m = poly.length - 1; k < poly.length; m = k++) {
    const L = Math.hypot(poly[k][0] - poly[m][0], poly[k][1] - poly[m][1]), st = Math.max(1, Math.ceil(L / c));
    for (let t = 0; t < st; t++) { bs += groundAt(T, poly[m][0] + (poly[k][0] - poly[m][0]) * t / st, poly[m][1] + (poly[k][1] - poly[m][1]) * t / st); bc++; }
  }
  const base = bs / Math.max(bc, 1);
  const dz = new Float32Array(ni * nj), water = T.water ? new Uint8Array(ni * nj) : null, splat = T.splat ? new Uint8Array(ni * nj * 8) : null;
  let inside = 0;
  for (let i = 0; i < ni; i++) for (let j = 0; j < nj; j++) {
    const x = x0 + j * c, y = y0 + i * c, k = i * nj + j;
    dz[k] = groundAt(T, x, y) - base;
    const gi = clamp(Math.round((y - T.origin[1]) / c), 0, n - 1), gj = clamp(Math.round((x - T.origin[0]) / c), 0, n - 1), id = gi * n + gj;
    if (water) water[k] = T.water[id] ? 1 : 0;
    if (splat) for (let l = 0; l < 8; l++) splat[k * 8 + l] = (l < 4 ? T.splat[0] : T.splat[1])[id * 4 + (l & 3)];
    if (insidePoly(poly, x, y)) inside++;
  }
  return { poly: poly.map((p) => [p[0] - cx, p[1] - cy]), x0: x0 - cx, y0: y0 - cy, cell: c, ni, nj, dz, water, splat, base, size: [x1 - x0, y1 - y0], from: [cx, cy], points: inside,
    id: Math.random().toString(36).slice(2, 8) };
}
function stampLocal(spec, x, y) {
  const a = (spec.turn || 0) * RAD, c = Math.cos(a), s = Math.sin(a), k = spec.scale || 1, dx = x - spec.at[0], dy = y - spec.at[1];
  const lx = (dx * c + dy * s) / k, ly = (-dx * s + dy * c) / k;
  return [spec.mirror ? -lx : lx, ly];
}
function stampWorld(spec, lx, ly) {
  const a = (spec.turn || 0) * RAD, c = Math.cos(a), s = Math.sin(a), k = spec.scale || 1;
  if (spec.mirror) lx = -lx;
  lx *= k; ly *= k;
  return [spec.at[0] + lx * c - ly * s, spec.at[1] + lx * s + ly * c];
}
// bilinear height + the nearest grid point of the clip at local (lx, ly); null outside the grid
function sampleClip(C, lx, ly) {
  const fj = (lx - C.x0) / C.cell, fi = (ly - C.y0) / C.cell;
  if (fj < 0 || fi < 0 || fj > C.nj - 1 || fi > C.ni - 1) return null;
  const i0 = Math.min(Math.floor(fi), C.ni - 2), j0 = Math.min(Math.floor(fj), C.nj - 2), a = fi - i0, b = fj - j0, d = C.dz, w = C.nj;
  const dz = d[i0 * w + j0] * (1 - a) * (1 - b) + d[i0 * w + j0 + 1] * (1 - a) * b + d[(i0 + 1) * w + j0] * a * (1 - b) + d[(i0 + 1) * w + j0 + 1] * a * b;
  return { dz, near: Math.round(fi) * w + Math.round(fj) };
}
// where a point of the copy (local cm from its middle) lands for this paste
export function stampPoint(spec, lx, ly) { return stampWorld(spec, lx, ly); }
// the height the stamp's middle gets (before 'raise')
export function stampBase(T, spec) { return spec.keepHeight ? spec.clip.base : (spec.baseZ ?? groundAt(T, ...spec.at)); }
function applyStamp(T, spec, r) {
  const C = spec.clip, n = T.n, h = T.h, base = stampBase(T, spec) + (spec.raise || 0), bw = Math.max(spec.border ?? 100, 0), k = spec.scale || 1, hs = spec.heightScale ?? 1;
  const doW = spec.water !== false && T.water && C.water, doP = spec.paint && T.splat && C.splat, w8 = new Float32Array(8);
  for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) {
    const [lx, ly] = stampLocal(spec, worldX(T, j), worldY(T, i)), s = sdPoly(C.poly, lx, ly) * k;
    if (s >= 0) continue;
    const g = sampleClip(C, lx, ly); if (!g) continue;
    const id = i * n + j, w = bw > 0 ? sstep(-s / bw) : 1;
    h[id] += (base + g.dz * hs - h[id]) * w;
    if (doW && w >= 0.5) T.water[id] = C.water[g.near];
    if (doP) {
      let tot = 0;
      for (let l = 0; l < 8; l++) { const o = (l < 4 ? T.splat[0] : T.splat[1])[id * 4 + (l & 3)]; w8[l] = o + (C.splat[g.near * 8 + l] - o) * w; tot += w8[l]; }
      let sum = 0, big = 0;
      for (let l = 0; l < 8; l++) { w8[l] = Math.round(w8[l] / (tot || 1) * 255); sum += w8[l]; if (w8[l] > w8[big]) big = l; }
      w8[big] += 255 - sum;
      for (let l = 0; l < 8; l++) (l < 4 ? T.splat[0] : T.splat[1])[id * 4 + (l & 3)] = w8[l];
    }
  }
  return r;
}

// ---- the smooth maker: whole map or a masked part ---------------------------------------------------------------------------------
// box blur (two passes ~ gaussian) of the rectangle r with a margin; returns the blurred rectangle (rows x cols) and its first row/column
function blurRect(T, r, k) {
  const n = T.n, i0 = Math.max(0, r[0] - k), i1 = Math.min(n - 1, r[1] + k), j0 = Math.max(0, r[2] - k), j1 = Math.min(n - 1, r[3] + k);
  const rows = i1 - i0 + 1, cols = j1 - j0 + 1;
  let a = new Float32Array(rows * cols);
  for (let i = 0; i < rows; i++) for (let j = 0; j < cols; j++) a[i * cols + j] = T.h[(i0 + i) * n + j0 + j];
  const tmp = new Float32Array(rows * cols);
  for (let pass = 0; pass < 2; pass++) {
    for (let i = 0; i < rows; i++) {                     // rows: running sum
      let s = 0, c = 0; const base = i * cols;
      for (let j = 0; j < Math.min(k, cols); j++) { s += a[base + j]; c++; }
      for (let j = 0; j < cols; j++) {
        if (j + k < cols) { s += a[base + j + k]; c++; }
        if (j - k - 1 >= 0) { s -= a[base + j - k - 1]; c--; }
        tmp[base + j] = s / c;
      }
    }
    for (let j = 0; j < cols; j++) {                     // columns
      let s = 0, c = 0;
      for (let i = 0; i < Math.min(k, rows); i++) { s += tmp[i * cols + j]; c++; }
      for (let i = 0; i < rows; i++) {
        if (i + k < rows) { s += tmp[(i + k) * cols + j]; c++; }
        if (i - k - 1 >= 0) { s -= tmp[(i - k - 1) * cols + j]; c--; }
        a[i * cols + j] = s / c;
      }
    }
  }
  return { a, i0, j0, cols };
}
const fullRect = (T) => [0, T.n - 1, 0, T.n - 1];

// smooth: radius (cm), strength 0..1, optional mask (Float32Array n*n, 0..1), optional rect; onlySteep (degrees) = only near slopes at least
// that steep (soften cliff edges: the ground within the radius of a steep slope is smoothed, flat ground further away stays as it is)
export function smoothMap(T, opt = {}) {
  const passes = opt.onlySteep ? (opt.passes || 3) : (opt.passes || 1);
  let changed = 0;
  for (let p = 0; p < passes; p++) changed = Math.max(changed, smoothOnce(T, opt));
  return changed;
}
function smoothOnce(T, opt) {
  const n = T.n, r = opt.rect || fullRect(T), k = clamp(Math.round((opt.radius || 150) / T.cell), 1, 64), st = clamp(opt.strength ?? 1, 0, 1);
  const B = blurRect(T, r, k), h = T.h, rows = r[1] - r[0] + 1, cols = r[3] - r[2] + 1;
  let near = null;
  if (opt.onlySteep) {
    // steepness of every point, then the steepest within k points (a max filter, rows then columns)
    const t0 = Math.tan(opt.onlySteep * RAD), t1 = Math.tan(Math.min(opt.onlySteep + 15, 85) * RAD);
    const sl = new Float32Array(rows * cols);
    for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) {
      const gx = (h[i * n + Math.min(j + 1, n - 1)] - h[i * n + Math.max(j - 1, 0)]) / (2 * T.cell), gy = (h[Math.min(i + 1, n - 1) * n + j] - h[Math.max(i - 1, 0) * n + j]) / (2 * T.cell);
      sl[(i - r[0]) * cols + j - r[2]] = sstep((Math.hypot(gx, gy) - t0) / (t1 - t0));
    }
    const tmp = new Float32Array(rows * cols); near = new Float32Array(rows * cols);
    for (let i = 0; i < rows; i++) for (let j = 0; j < cols; j++) { let m = 0; for (let d = -k; d <= k; d++) { const jj = j + d; if (jj >= 0 && jj < cols && sl[i * cols + jj] > m) m = sl[i * cols + jj]; } tmp[i * cols + j] = m; }
    for (let i = 0; i < rows; i++) for (let j = 0; j < cols; j++) { let m = 0; for (let d = -k; d <= k; d++) { const ii = i + d; if (ii >= 0 && ii < rows && tmp[ii * cols + j] > m) m = tmp[ii * cols + j]; } near[i * cols + j] = m; }
  }
  let changed = 0;
  for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) {
    const q = (i - r[0]) * cols + j - r[2], w = st * (opt.mask ? opt.mask[i * n + j] : 1) * (near ? near[q] : 1); if (w <= 0) continue;
    const id = i * n + j, v = B.a[(i - B.i0) * B.cols + (j - B.j0)], nv = h[id] + (v - h[id]) * w;
    if (Math.abs(nv - h[id]) > 0.5) changed++;
    h[id] = nv;
  }
  return changed;
}

// make every slope walkable: no two neighbouring height points differ more than Pikmin can walk. Exact, in a few sweeps over the map (like a
// distance transform): 'cut' = every point at most its neighbour + the allowed rise (high sides come down), 'fill' = at least its neighbour
// minus it (low sides come up), 'both' = the average of the two (also never too steep: an average of two such surfaces keeps the limit).
// mask (0..1): only those points change, blended by the mask.
function envelope(T, r, rise, lower, mask) {
  const n = T.n, h = T.h, out = h.slice(), riseD = rise * Math.SQRT2;
  const fix = (id, nid, lim) => {
    if (mask && mask[id] <= 0) return false;
    if (lower) { const c = out[nid] + lim; if (out[id] > c + 0.01) { out[id] = c; return true; } }
    else { const c = out[nid] - lim; if (out[id] < c - 0.01) { out[id] = c; return true; } }
    return false;
  };
  let sweeps = 0;
  for (; sweeps < 12; sweeps++) {
    let ch = 0;
    for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) {          // forward: neighbours above and to the left
      const id = i * n + j;
      if (j > r[2] && fix(id, id - 1, rise)) ch++;
      if (i > r[0]) { if (fix(id, id - n, rise)) ch++; if (j > r[2] && fix(id, id - n - 1, riseD)) ch++; if (j < r[3] && fix(id, id - n + 1, riseD)) ch++; }
    }
    for (let i = r[1]; i >= r[0]; i--) for (let j = r[3]; j >= r[2]; j--) {          // backward: below and to the right
      const id = i * n + j;
      if (j < r[3] && fix(id, id + 1, rise)) ch++;
      if (i < r[1]) { if (fix(id, id + n, rise)) ch++; if (j < r[3] && fix(id, id + n + 1, riseD)) ch++; if (j > r[2] && fix(id, id + n - 1, riseD)) ch++; }
    }
    if (!ch) break;
  }
  return { out, sweeps };
}
export function walkableMap(T, opt = {}) {
  const n = T.n, h = T.h, r = opt.rect || fullRect(T), mode = opt.mode || 'both', mask = opt.mask;
  const rise = Math.tan(clamp((opt.maxSlopeDeg || 30) * 0.95, 5, 80) * RAD) * T.cell;
  const cut = mode !== 'fill' ? envelope(T, r, rise, true, mask) : null, fill = mode !== 'cut' ? envelope(T, r, rise, false, mask) : null;
  for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) {
    const id = i * n + j, w = mask ? mask[id] : 1; if (w <= 0) continue;
    const target = mode === 'cut' ? cut.out[id] : mode === 'fill' ? fill.out[id] : (cut.out[id] + fill.out[id]) / 2;
    h[id] += (target - h[id]) * w;
  }
  return { passes: Math.max(cut ? cut.sweeps : 0, fill ? fill.sweeps : 0), left: 0 };
}

// remove spikes: a height point far above / below all its neighbours (a stray click) takes their middle value
export function despikeMap(T, opt = {}) {
  const n = T.n, h = T.h, r = opt.rect || fullRect(T), lim = opt.limit || 60, src = h.slice();
  let fixed = 0;
  for (let i = Math.max(1, r[0]); i <= Math.min(n - 2, r[1]); i++) for (let j = Math.max(1, r[2]); j <= Math.min(n - 2, r[3]); j++) {
    const v = [];
    for (let di = -1; di <= 1; di++) for (let dj = -1; dj <= 1; dj++) if (di || dj) v.push(src[(i + di) * n + j + dj]);
    v.sort((a, b) => a - b);
    const lo = v[0], hi = v[7], c = src[i * n + j];
    if (c > hi + lim || c < lo - lim) { h[i * n + j] = (v[3] + v[4]) / 2; fixed++; }
  }
  return fixed;
}

// steepest slope (degrees) in a rectangle - for the tests and the 'too steep' readout
export function steepest(T, r = fullRect(T)) {
  const n = T.n, h = T.h; let m = 0;
  for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j < r[3]; j++) m = Math.max(m, Math.abs(h[i * n + j + 1] - h[i * n + j]));
  for (let i = r[0]; i < r[1]; i++) for (let j = r[2]; j <= r[3]; j++) m = Math.max(m, Math.abs(h[(i + 1) * n + j] - h[i * n + j]));
  return Math.atan(m / T.cell) / RAD;
}
