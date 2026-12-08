// Cliff lines (user 2026-10-28: 'Can you also make it so the wall itself cant zigzag ever?'): a cliff that does not run along the grid is a staircase seen
// from above. The Smooth cliff line step (one line fitted through the rim points around a point, rim / foot slide onto it, heights stay) is used by the
// brush AND - automatically, on every cliff - by the 3D view (autoCliffs) and the build (geometry.auto_cliff_offsets, the same math).
// the grid's triangles: every cell is cut along (i, j+1)-(i+1, j) (terrainview._index, geometry.build_chunks), so a point's triangle neighbours are its
// 4 axis neighbours and (i-1, j+1), (i+1, j-1). The long diagonal joins points up to 1.41 grid steps apart across a line.
export const TRI_NB = [[-1, 0], [1, 0], [0, -1], [0, 1], [-1, 1], [1, -1]];
// the cut of cell (i, j) (meshio.best_diagonal, the same rule): true = along (i, j)-(i+1, j+1), whose ends differ less in height than the usual
// (i, j+1)-(i+1, j) by more than 1 cm - the fold follows the slope's level lines (user 2026-10-28: a 4 m wall full of fins; the fixed cut folded
// steep ramps at 45 deg into ridges). Triangles then (a, c, d), (a, d, b) instead of (a, c, b), (b, c, d), the same winding
export const DIAG_EPS = 1;
export function altCut(h, n, i, j) { const a = i * n + j; return Math.abs(h[a] - h[a + n + 1]) + DIAG_EPS < Math.abs(h[a + 1] - h[a + n]); }
// a corner of the wall face (user 2026-10-28: 'Straight wall still gives me texture traingles and normal shape traingles'): a point with a triangle
// neighbour on the other side of the step. cls(i, j): true = top, false = foot, null = neither. Straight wall / Bag ledge moved every point within 1.05
// grid steps of the line instead: corners joined by the long diagonal stayed up to 27 cm off it (teeth, 5-85 deg lines) and at 95-175 deg too many
// points went onto the line and folded 2-30 triangles (bad shading). Moving exactly the corners: 0 cm / 0 folded at every angle (sim, 36 angles)
export function faceCorner(n, i, j, cls, h = null) {
  const c = cls(i, j); if (c == null) return null;
  for (const [a, b] of triNeighbours(n, i, j, h)) { const ii = i + a, jj = j + b; const o = cls(ii, jj); if (o != null && o !== c) return c; }
  return null;
}
// the neighbours point (i, j) really shares a triangle edge with: the 4 axis ones, and each diagonal one whose cell is cut that way (altCut; without
// heights h the usual cut). Assuming the usual cut everywhere moved points that were not joined across a step (ground doctor 2026-10-29)
export function triNeighbours(n, i, j, h = null) {
  const out = [];
  for (const [a, b] of [[-1, 0], [1, 0], [0, -1], [0, 1]]) { const ii = i + a, jj = j + b; if (ii >= 0 && jj >= 0 && ii < n && jj < n) out.push([a, b]); }
  const cut = (ci, cj) => ci >= 0 && cj >= 0 && ci < n - 1 && cj < n - 1 && (h ? altCut(h, n, ci, cj) : false);
  const inside = (ci, cj) => ci >= 0 && cj >= 0 && ci < n - 1 && cj < n - 1;
  if (inside(i - 1, j) && !cut(i - 1, j)) out.push([-1, 1]);              // cell (i-1, j): its usual diagonal (i-1, j+1)-(i, j)
  if (inside(i, j - 1) && !cut(i, j - 1)) out.push([1, -1]);              // cell (i, j-1): (i, j)-(i+1, j-1)
  if (h && inside(i, j) && cut(i, j)) out.push([1, 1]);                   // cell (i, j) cut the other way: (i, j)-(i+1, j+1)
  if (h && inside(i - 1, j - 1) && cut(i - 1, j - 1)) out.push([-1, -1]); // cell (i-1, j-1): (i-1, j-1)-(i, j)
  return out;
}
// the most a point may move (grid steps), geometry.CLIFF_CAP: a face corner joined by the long diagonal is up to 1.41 steps off (0.9 left 22 cm teeth)
export const CAP = 1.45;
// Smooth cliff line, one step around grid point (ci, cj) with radius R: a line is fitted through the cliff's rim points there and the rim / foot
// points slide towards it by k (times the brush weight wOf(distance)); heights stay. Averaging the neighbours pulled cliffs inwards (29 -> 37 cm off
// in the test), this keeps them in place. Used by the brush and by 'Smooth every cliff'. Returns the changed box [i0, i1, j0, j1] or null.
export function cliffSmoothStep(T, ci, cj, R, k, wOf = () => 1, save = () => {}) {
  const n = T.n, h = T.h, cell = T.cell, lim = 0.9 * cell, cap = CAP * cell;
  if (!T.offx) { T.offx = new Float32Array(n * n); T.offy = new Float32Array(n * n); }
  const i0 = Math.max(0, Math.floor(ci - R)), i1 = Math.min(n - 1, Math.ceil(ci + R)), j0 = Math.max(0, Math.floor(cj - R)), j1 = Math.min(n - 1, Math.ceil(cj + R));
  const pts = [];
  for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
    const d = Math.hypot(i - ci, j - cj); if (d > R) continue;
    const w = wOf(d); if (w <= 0.01) continue;
    const id = i * n + j; let lo = 0, hi = 0;
    for (const [a, b] of TRI_NB) { const ii = i + a, jj = j + b; if (ii < 0 || jj < 0 || ii >= n || jj >= n) continue; const dz = h[ii * n + jj] - h[id]; lo = Math.min(lo, dz); hi = Math.max(hi, dz); }
    // a rim: a big drop on one side and much flatter on the other; a foot the other way round. An even steep slope has no staircase and is left
    // alone (the old rule took every 42+ deg slope for a cliff and folded 4628 triangles on the Allotment, user 2026-10-28)
    if (-lo > lim && hi <= -lo * 0.5) pts.push([id, i, j, w, true]); else if (hi > lim && -lo <= hi * 0.5) pts.push([id, i, j, w, false]);
  }
  const tops = pts.filter((p) => p[4]); if (tops.length < 3) return null;
  let mi = 0, mj = 0; for (const [id, i, j] of tops) { mi += i + T.offy[id] / cell; mj += j + T.offx[id] / cell; } mi /= tops.length; mj /= tops.length;
  let sii = 0, sjj = 0, sij = 0; for (const [id, i, j] of tops) { const a = i + T.offy[id] / cell - mi, b = j + T.offx[id] / cell - mj; sii += a * a; sjj += b * b; sij += a * b; }
  const ang = 0.5 * Math.atan2(2 * sij, sii - sjj), ui = Math.cos(ang), uj = Math.sin(ang);
  let hs = 0; for (const [id, i, j] of pts) hs += ((i - mi) * uj - (j - mj) * ui) * (h[id] - h[tops[0][0]] + 1);
  const hp = hs >= 0 ? -1 : 1;
  for (const [id, i, j, w, top] of pts) {
    const pi = i + T.offy[id] / cell, pj = j + T.offx[id] / cell, side = ((pi - mi) * uj - (pj - mj) * ui) * hp;
    if (Math.abs(side) > CAP + 0.3) continue;
    const want = top ? 0.02 : -0.06, mv = (want - side) * hp * k * w;
    const x = T.offx[id] - mv * ui * cell, y = T.offy[id] + mv * uj * cell, r = Math.hypot(x, y), f = r > cap ? cap / r : 1;
    save(i, j); T.offx[id] = x * f; T.offy[id] = y * f;
  }
  return [i0, i1, j0, j1];
}


// the automatic smoothing of every cliff in rows i0..i1 / columns j0..j1 (+ a margin): T.aox / T.aoy (cm, the whole map), 4 passes like 'Smooth every
// cliff'; points outside keep their values, so neighbouring terrain pieces share the same points (no cracks)
export const AUTO = { R: 3, k: 0.35, passes: 4, margin: 26, extra: 24 };      // margin: a hard step's line looks 25 grid steps along it (straightSteps); extra: 20+ gave the whole map's result exactly (test 2026-10-30)
// a part of the map (user 2026-10-30: a stroke moved cliff shapes metres away): worked out on a window `extra` steps wider and only the inner part kept -
// the window's own border comes out unlike the whole map's (steps cut off there, rims outside not smoothed), so it stays as it was
export function autoCliffs(T, i0 = 0, i1 = T.n - 1, j0 = 0, j1 = T.n - 1) {
  const n = T.n, M = AUTO.margin, E = AUTO.extra;
  if (!T.aox || T.aox.length !== n * n || (i0 <= 0 && j0 <= 0 && i1 >= n - 1 && j1 >= n - 1)) return autoCliffsIn(T, i0, i1, j0, j1);
  const ox = T.aox.slice(), oy = T.aoy.slice(), r = autoCliffsIn(T, i0 - E, i1 + E, j0 - E, j1 + E);
  const W = E + M + AUTO.R + 1;                     // the smoothing of a rim at the window's edge also reaches R steps past it
  const a0 = Math.max(0, i0 - W), a1 = Math.min(n - 1, i1 + W), b0 = Math.max(0, j0 - W), b1 = Math.min(n - 1, j1 + W);
  for (let i = a0; i <= a1; i++) for (let j = b0; j <= b1; j++) {
    if (i >= i0 - M && i <= i1 + M && j >= j0 - M && j <= j1 + M) continue;
    const id = i * n + j; T.aox[id] = ox[id]; T.aoy[id] = oy[id];
  }
  return r;
}
function autoCliffsIn(T, i0, i1, j0, j1) {
  const n = T.n, h = T.h, lim = 0.9 * T.cell;
  if (!T.aox || T.aox.length !== n * n) { T.aox = new Float32Array(n * n); T.aoy = new Float32Array(n * n); i0 = 0; i1 = n - 1; j0 = 0; j1 = n - 1; }
  const a0 = Math.max(1, i0 - AUTO.margin), a1 = Math.min(n - 2, i1 + AUTO.margin), b0 = Math.max(1, j0 - AUTO.margin), b1 = Math.min(n - 2, j1 + AUTO.margin);
  for (let i = a0; i <= a1; i++) for (let j = b0; j <= b1; j++) { T.aox[i * n + j] = 0; T.aoy[i * n + j] = 0; }
  const rims = [];
  for (let i = a0; i <= a1; i++) for (let j = b0; j <= b1; j++) {
    const id = i * n + j, z = h[id] - lim;
    if (h[id - 1] < z || h[id + 1] < z || h[id - n] < z || h[id + n] < z || h[id - n + 1] < z || h[id + n - 1] < z) rims.push([i, j]);
  }
  const cls = rimClasses(T, a0 - AUTO.R, a1 + AUTO.R, b0 - AUTO.R, b1 + AUTO.R);
  for (let pass = 0; pass < AUTO.passes; pass++) for (const [i, j] of rims) smoothStepFast(T, cls, i, j);
  straightSteps(T, a0, a1, b0, b1);                         // hard steps: their corners exactly on the step's line (replaces the creep there)
  unfoldCliffs(T, a0, a1, b0, b1, false);
  if (T.offx) unfoldCliffs(T, a0, a1, b0, b1, true);
  return rims.length;
}
// cliffSmoothStep for the automatic cliff lines, the same numbers in the same order (2026-10-30: a sculpt dab took 37 ms, most of it here - every step
// rebuilt its point lists and classified the same points again from heights that do not change while the lines are worked out): each point's
// rim / foot class is worked out once (rimClasses), the disk around a rim is a fixed list of steps, nothing is allocated per step
const rimCache = { n: 0, cls: null };
function rimClasses(T, i0, i1, j0, j1) {
  const n = T.n, h = T.h, lim = 0.9 * T.cell;
  if (rimCache.n !== n) { rimCache.n = n; rimCache.cls = new Int8Array(n * n); }
  const cls = rimCache.cls;
  for (let i = Math.max(0, i0); i <= Math.min(n - 1, i1); i++) for (let j = Math.max(0, j0); j <= Math.min(n - 1, j1); j++) {
    const id = i * n + j; let lo = 0, hi = 0;
    for (let q = 0; q < 6; q++) { const ii = i + TRI_NB[q][0], jj = j + TRI_NB[q][1]; if (ii < 0 || jj < 0 || ii >= n || jj >= n) continue; const dz = h[ii * n + jj] - h[id]; if (dz < lo) lo = dz; if (dz > hi) hi = dz; }
    cls[id] = (-lo > lim && hi <= -lo * 0.5) ? 1 : (hi > lim && -lo <= hi * 0.5) ? 2 : 0;      // 1 rim, 2 foot (cliffSmoothStep's rule)
  }
  return cls;
}
const DISK = []; for (let a = -3; a <= 3; a++) for (let b = -3; b <= 3; b++) if (Math.hypot(a, b) <= 3) DISK.push([a, b]);       // AUTO.R = 3, row by row
const SP = { id: new Int32Array(64), i: new Int32Array(64), j: new Int32Array(64), top: new Uint8Array(64) };
function smoothStepFast(T, cls, ci, cj) {
  const n = T.n, h = T.h, cell = T.cell, cap = CAP * cell, ox = T.aox, oy = T.aoy, k = AUTO.k;
  let m = 0, nt = 0, t0 = -1;
  for (const [a, b] of DISK) {
    const i = ci + a, j = cj + b; if (i < 0 || j < 0 || i >= n || j >= n) continue;
    const id = i * n + j, c = cls[id]; if (!c) continue;
    SP.id[m] = id; SP.i[m] = i; SP.j[m] = j; SP.top[m] = c === 1 ? 1 : 0; m++;
    if (c === 1) { nt++; if (t0 < 0) t0 = id; }
  }
  if (nt < 3) return;
  let mi = 0, mj = 0; for (let q = 0; q < m; q++) if (SP.top[q]) { const id = SP.id[q]; mi += SP.i[q] + oy[id] / cell; mj += SP.j[q] + ox[id] / cell; } mi /= nt; mj /= nt;
  let sii = 0, sjj = 0, sij = 0; for (let q = 0; q < m; q++) if (SP.top[q]) { const id = SP.id[q], a = SP.i[q] + oy[id] / cell - mi, b = SP.j[q] + ox[id] / cell - mj; sii += a * a; sjj += b * b; sij += a * b; }
  const ang = 0.5 * Math.atan2(2 * sij, sii - sjj), ui = Math.cos(ang), uj = Math.sin(ang);
  let hs = 0; for (let q = 0; q < m; q++) hs += ((SP.i[q] - mi) * uj - (SP.j[q] - mj) * ui) * (h[SP.id[q]] - h[t0] + 1);
  const hp = hs >= 0 ? -1 : 1;
  for (let q = 0; q < m; q++) {
    const id = SP.id[q], pi = SP.i[q] + oy[id] / cell, pj = SP.j[q] + ox[id] / cell, side = ((pi - mi) * uj - (pj - mj) * ui) * hp;
    if (Math.abs(side) > CAP + 0.3) continue;
    const want = SP.top[q] ? 0.02 : -0.06, mv = (want - side) * hp * k;
    const x = ox[id] - mv * ui * cell, y = oy[id] + mv * uj * cell, r = Math.hypot(x, y), f = r > cap ? cap / r : 1;
    ox[id] = x * f; oy[id] = y * f;
  }
}
// the same guard for the brush moves themselves (Straight wall / Bag ledge / cliff line brushes) in rows i0..i1 / columns j0..j1: at a stroke's end a
// face corner can slide past a point the stroke did not move (1-2 folded triangles there in the test); may(id) = this point's move may give way
export function unfoldMoves(T, i0, i1, j0, j1, may = () => true, save = () => {}) {
  const n = T.n, cell = T.cell, ox = T.offx, oy = T.offy, lim = -FOLD * cell * cell;
  const X = (id) => (id % n) * cell + ox[id], Y = (id) => Math.floor(id / n) * cell + oy[id];
  const ar = (p, q, r) => (X(q) - X(p)) * (Y(r) - Y(p)) - (Y(q) - Y(p)) * (X(r) - X(p));
  const c0 = Math.max(0, i0 - 1), c1 = Math.min(n - 2, i1), d0 = Math.max(0, j0 - 1), d1 = Math.min(n - 2, j1);
  for (let round = 0; round < 12; round++) {
    const m = new Set();
    for (let i = c0; i <= c1; i++) for (let j = d0; j <= d1; j++) {
      const a = i * n + j, b = a + 1, c = a + n, d = c + 1, alt = altCut(T.h, n, i, j);   // (a, c, b) + (b, c, d), or (a, c, d) + (a, d, b); unmoved: -cell^2
      if (alt ? ar(a, c, d) >= lim || ar(a, d, b) >= lim : ar(a, c, b) >= lim || ar(b, c, d) >= lim) { m.add(a); m.add(b); m.add(c); m.add(d); }
    }
    let any = false;
    for (const id of m) { if (!(ox[id] || oy[id]) || !may(id)) continue; save(Math.floor(id / n), id % n); ox[id] *= 0.5; oy[id] *= 0.5; any = true; }
    if (!any) return;
  }
}
// fold guard: a triangle squeezed below 0.5 % of its area counts as folded (geometry.FOLD; 2 % also caught real wall faces: 12 cm teeth)
export const FOLD = 0.005;
// automatic Straight wall on every hard step (geometry.straight_steps, the same math; user 2026-10-28: 'I want a global fix, that it automatically
// does it'): the middles of the triangle edges from a step's top to its foot lie on the step's line. Per corner the biggest patch (4..25 grid steps)
// whose middles stay within 0.72 of one line gives that line (a long straight wall: ONE line, no wobble); on a curve or near a corner a weighted
// local line (5 steps); a corner (no line) stays. Top corners go +0.02, foot corners -0.06 grid steps from it. Writes T.aox / T.aoy of the hard
// corners in rows a0..a1 / columns b0..b1. Test grids: straight steps 0.6 cm teeth (the creep left 14.6), round 8-9 (17), turned boxes 4 (16)
const GROW = [4, 6, 9, 13, 18, 25], LONG = 9, TOL = 0.8, LTOL = 0.72, FLAT = 0.12;
export function straightSteps(T, a0, a1, b0, b1) {
  const n = T.n, h = T.h, cell = T.cell, lim = 0.9 * cell, Rm = GROW[GROW.length - 1];
  const w0 = Math.max(0, a0 - Rm - 2), w1 = Math.min(n - 1, a1 + Rm + 2), v0 = Math.max(0, b0 - Rm - 2), v1 = Math.min(n - 1, b1 + Rm + 2);
  const W = v1 - v0 + 1, cls = new Int8Array((w1 - w0 + 1) * W);          // 1 top, -1 foot (a big drop on one side, much flatter on the other)
  for (let i = w0; i <= w1; i++) for (let j = v0; j <= v1; j++) {
    let lo = 0, hi = 0; const z = h[i * n + j];
    for (const [a, b] of TRI_NB) { const ii = i + a, jj = j + b; if (ii < 0 || jj < 0 || ii >= n || jj >= n) continue; const d = h[ii * n + jj] - z; if (d < lo) lo = d; if (d > hi) hi = d; }
    cls[(i - w0) * W + j - v0] = -lo > lim && hi <= -lo * 0.5 ? 1 : hi > lim && -lo <= hi * 0.5 ? -1 : 0;
  }
  const C = (i, j) => (i < w0 || i > w1 || j < v0 || j > v1) ? 0 : cls[(i - w0) * W + j - v0];
  const mids = [], hard = new Set(), B = 8, buck = new Map();
  for (const [a, b] of [[0, 1], [1, 0], [1, -1], [1, 1]]) for (let i = w0; i <= w1; i++) for (let j = v0; j <= v1; j++) {
    const ii = i + a, jj = j + b; if (ii > w1 || jj < v0 || jj > v1) continue;
    if (a === 1 && b === -1 && (j < 1 || i > n - 2 || altCut(h, n, i, j - 1))) continue;     // the real cut (geometry.straight_steps)
    if (a === 1 && b === 1 && (i > n - 2 || j > n - 2 || !altCut(h, n, i, j))) continue;
    const p = C(i, j), q = C(ii, jj); if (!p || !q || p === q || Math.abs(h[i * n + j] - h[ii * n + jj]) <= lim) continue;
    const sg = p === 1 ? -1 : 1, k = mids.length / 4; mids.push(i + a / 2, j + b / 2, sg * a, sg * b);
    hard.add(i * n + j); hard.add(ii * n + jj);
    const key = Math.floor((i + a / 2) / B) * 100000 + Math.floor((j + b / 2) / B); if (!buck.has(key)) buck.set(key, []); buck.get(key).push(k);
  }
  const moved = new Set();
  for (const id of hard) {
    const i = Math.floor(id / n), j = id % n; if (i < a0 || i > a1 || j < b0 || j > b1 || i === 0 || j === 0 || i === n - 1 || j === n - 1) continue;   // the map's outer edge stays
    const ks = [], d2 = [];
    for (let bi = Math.floor((i - Rm) / B); bi <= Math.floor((i + Rm) / B); bi++) for (let bj = Math.floor((j - Rm) / B); bj <= Math.floor((j + Rm) / B); bj++)
      for (const k of buck.get(bi * 100000 + bj) || []) { const dd = (mids[k * 4] - i) ** 2 + (mids[k * 4 + 1] - j) ** 2; if (dd <= Rm * Rm) { ks.push(k); d2.push(dd); } }
    // a weighted line through the middles with d2 <= R2: [ci, cj, ni, nj, flatness, max distance]
    const fit = (R2, wt) => {
      let sw = 0, mi = 0, mj = 0, cnt = 0;
      for (let t = 0; t < ks.length; t++) if (d2[t] <= R2) { const w = wt ? Math.exp(-d2[t] / 8) : 1; sw += w; mi += w * mids[ks[t] * 4]; mj += w * mids[ks[t] * 4 + 1]; cnt++; }
      if (cnt < 3) return null; mi /= sw; mj /= sw;
      let sii = 0, sjj = 0, sij = 0;
      for (let t = 0; t < ks.length; t++) if (d2[t] <= R2) { const w = wt ? Math.exp(-d2[t] / 8) : 1, a = mids[ks[t] * 4] - mi, b = mids[ks[t] * 4 + 1] - mj; sii += w * a * a; sjj += w * b * b; sij += w * a * b; }
      const m = (sii + sjj) / 2, r = Math.hypot((sii - sjj) / 2, sij), l1 = m + r, l0 = m - r, ang = 0.5 * Math.atan2(2 * sij, sii - sjj), ui = Math.cos(ang), uj = Math.sin(ang);
      let ni = uj, nj = -ui, far = 0, dir = 0;
      for (let t = 0; t < ks.length; t++) if (d2[t] <= R2) { const k = ks[t], w = wt ? Math.exp(-d2[t] / 8) : 1; far = Math.max(far, Math.abs((mids[k * 4] - mi) * ni + (mids[k * 4 + 1] - mj) * nj)); dir += w * (mids[k * 4 + 2] * ni + mids[k * 4 + 3] * nj); }
      if (dir < 0) { ni = -ni; nj = -nj; }                                    // towards the top
      return [mi, mj, ni, nj, l0 / Math.max(l1, 1e-9), far];
    };
    let line = null, Rok = 0;
    for (const R of GROW) { const f = fit(R * R, false); if (!f) continue; if (f[4] > FLAT || f[5] > (R >= LONG ? LTOL : TOL)) break; line = f; Rok = R; }
    if (Rok < LONG) { line = fit(25, true); if (!line || line[4] > FLAT) continue; }   // a curve or near a corner: the weighted local line; a corner stays
    const top = C(i, j) === 1, mv = (top ? 0.02 : -0.06) - ((i - line[0]) * line[2] + (j - line[1]) * line[3]);
    if (Math.abs(mv) > 1.6) continue;
    T.aoy[id] = mv * line[2] * cell; T.aox[id] = mv * line[3] * cell; moved.add(id);
  }
  // next to a straightened step only its own corners move (geometry.auto_cliff_offsets: the creep moved points the real cut does not join across
  // the step - teeth); the 3 x 3 around every hard corner
  for (const id of moved) {
    const i = Math.floor(id / n), j = id % n;
    for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) { const ii = i + a, jj = j + b; if (ii < a0 || ii > a1 || jj < b0 || jj > b1) continue; const q = ii * n + jj; if (!moved.has(q)) { T.aox[q] = 0; T.aoy[q] = 0; } }
  }
}
// fold guard (geometry.unfold_offsets): a triangle the moves turned over or squeezed to (almost) nothing shows as a shading / texture triangle (user
// 2026-10-28); the automatic moves of its corners in rows a0..a1 / columns b0..b1 are halved until none is left. withOwn: the points the cliff line
// brushes moved (T.offx / T.offy) stand where those put them and do not give way
export function unfoldCliffs(T, a0, a1, b0, b1, withOwn) {
  const n = T.n, cell = T.cell, ox = T.aox, oy = T.aoy, OX = withOwn ? T.offx : null, OY = withOwn ? T.offy : null, lim = -FOLD * cell * cell;
  const own = (id) => OX && (OX[id] || OY[id]);
  const X = (id) => (id % n) * cell + (own(id) ? OX[id] : ox[id]), Y = (id) => Math.floor(id / n) * cell + (own(id) ? OY[id] : oy[id]);
  const ar = (p, q, r) => (X(q) - X(p)) * (Y(r) - Y(p)) - (Y(q) - Y(p)) * (X(r) - X(p));
  const c0 = Math.max(0, a0 - 1), c1 = Math.min(n - 2, a1), d0 = Math.max(0, b0 - 1), d1 = Math.min(n - 2, b1);
  // the first round looks at every cell; after it only the cells touching a point just halved can change (a bad cell left alone had no point that may
  // give way, so it adds nothing) - the same result as scanning everything each round, much faster on a brush dab (2026-10-30)
  const W = d1 - d0 + 1, seen = new Uint8Array(Math.max(0, (c1 - c0 + 1) * W));
  let cells = null;
  for (let round = 0; round < 12; round++) {
    const m = new Set();
    const look = (i, j) => {
      const a = i * n + j, b = a + 1, c = a + n, d = c + 1, alt = altCut(T.h, n, i, j);   // (a, c, b) + (b, c, d), or (a, c, d) + (a, d, b); unmoved: -cell^2
      if (alt ? ar(a, c, d) >= lim || ar(a, d, b) >= lim : ar(a, c, b) >= lim || ar(b, c, d) >= lim) { m.add(a); m.add(b); m.add(c); m.add(d); }
    };
    if (!cells) { for (let i = c0; i <= c1; i++) for (let j = d0; j <= d1; j++) look(i, j); }
    else { for (const k of cells) look(c0 + Math.floor(k / W), d0 + k % W); }
    const changed = [];
    for (const id of m) { const i = Math.floor(id / n), j = id % n; if (i < a0 || i > a1 || j < b0 || j > b1 || own(id)) continue; ox[id] *= 0.5; oy[id] *= 0.5; changed.push(id); }
    if (!changed.length) return;
    seen.fill(0); cells = [];
    for (const id of changed) {
      const pi = Math.floor(id / n), pj = id % n;
      for (let i = pi - 1; i <= pi; i++) for (let j = pj - 1; j <= pj; j++) {
        if (i < c0 || i > c1 || j < d0 || j > d1) continue;
        const k = (i - c0) * W + (j - d0); if (!seen[k]) { seen[k] = 1; cells.push(k); }
      }
    }
  }
}
