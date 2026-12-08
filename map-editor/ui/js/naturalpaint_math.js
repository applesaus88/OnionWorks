// Paint like Nintendo (user 2026-12-06: "a procedural way to make the ground look more interesting like nintendo ground? with colours and stuff"):
// the 8 layers hold one area's own ground materials in fixed roles (backend/naturalpaint.py palette):
//   0 soil, 1 soil 2, 2 soil 3, 3 grass, 4 damp, 5 path, 6 pebbles, 7 cliff
// and every point is painted by its shape + seeded noise: big soft patches of the soil tones, grass on open flat ground, damp soil in hollows
// and near water, pebbles at the foot of cliffs, worn paths from the base to the treasures / gates / exits, cliff material on steep faces.
// At most two materials meet at a point (like Nintendo's two-texture ground materials). The maths only - no imports (tests/test_naturalpaint.mjs).
//
// T = { n, cell, origin: [x0, y0], h: Float32Array, holes?: Uint8Array, water?: Uint8Array, splat: [Uint8Array(n*n*4) x 2] }, id = i * n + j,
// i = row (y), j = column (x).
// opt = { seed, patch (m, size of the soil patches), grass (0..1), paths (0..1), damp (0..1), starts: [[x, y]], targets: [[x, y]],
//         mask?: Float32Array (0..1, only there, blended), rect?: [i0, i1, j0, j1] }

const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const sstep = (t) => { t = clamp(t, 0, 1); return t * t * (3 - 2 * t); };
export const ROLES = ['soil', 'soil 2', 'soil 3', 'grass', 'damp', 'path', 'pebbles', 'cliff'];

// seeded value noise (smooth, 0..1) and its octaves
function hash(ix, iy, s) {
  let h = Math.imul(ix, 374761393) ^ Math.imul(iy, 668265263) ^ Math.imul(s, 1274126177);
  h = Math.imul(h ^ (h >>> 13), 1103515245); h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}
function vnoise(x, y, s) {
  const ix = Math.floor(x), iy = Math.floor(y), fx = x - ix, fy = y - iy, u = fx * fx * (3 - 2 * fx), v = fy * fy * (3 - 2 * fy);
  const a = hash(ix, iy, s), b = hash(ix + 1, iy, s), c = hash(ix, iy + 1, s), d = hash(ix + 1, iy + 1, s);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}
export function fbm(x, y, scale, s, oct = 4) {
  let t = 0, amp = 0.5, f = 1 / scale, tot = 0;
  for (let o = 0; o < oct; o++) { t += amp * vnoise(x * f, y * f, s + o * 7919); tot += amp; amp *= 0.5; f *= 2.03; }
  return t / tot;
}

// mean of h over a (2r+1)^2 square (integral image)
export function boxBlur(h, n, r) {
  const S = new Float64Array((n + 1) * (n + 1)), out = new Float32Array(n * n);
  for (let i = 0; i < n; i++) { let row = 0; for (let j = 0; j < n; j++) { row += h[i * n + j]; S[(i + 1) * (n + 1) + j + 1] = S[i * (n + 1) + j + 1] + row; } }
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const a = Math.max(0, i - r), b = Math.min(n - 1, i + r), c = Math.max(0, j - r), d = Math.min(n - 1, j + r);
    const s = S[(b + 1) * (n + 1) + d + 1] - S[a * (n + 1) + d + 1] - S[(b + 1) * (n + 1) + c] + S[a * (n + 1) + c];
    out[i * n + j] = s / ((b - a + 1) * (d - c + 1));
  }
  return out;
}

// distance (cm) from every point to the nearest marked point (two chamfer sweeps)
export function distanceFrom(mark, n, cell) {
  const d = new Float32Array(n * n).fill(Infinity), cd = cell * Math.SQRT2;
  for (let k = 0; k < n * n; k++) if (mark[k]) d[k] = 0;
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const k = i * n + j; let v = d[k];
    if (j > 0) v = Math.min(v, d[k - 1] + cell);
    if (i > 0) { v = Math.min(v, d[k - n] + cell); if (j > 0) v = Math.min(v, d[k - n - 1] + cd); if (j < n - 1) v = Math.min(v, d[k - n + 1] + cd); }
    d[k] = v;
  }
  for (let i = n - 1; i >= 0; i--) for (let j = n - 1; j >= 0; j--) {
    const k = i * n + j; let v = d[k];
    if (j < n - 1) v = Math.min(v, d[k + 1] + cell);
    if (i < n - 1) { v = Math.min(v, d[k + n] + cell); if (j < n - 1) v = Math.min(v, d[k + n + 1] + cd); if (j > 0) v = Math.min(v, d[k + n - 1] + cd); }
    d[k] = v;
  }
  return d;
}

export function slopes(T) {
  const n = T.n, h = T.h, c = T.cell, s = new Float32Array(n * n);
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const gx = (h[i * n + Math.min(j + 1, n - 1)] - h[i * n + Math.max(j - 1, 0)]) / ((Math.min(j + 1, n - 1) - Math.max(j - 1, 0)) * c);
    const gy = (h[Math.min(i + 1, n - 1) * n + j] - h[Math.max(i - 1, 0) * n + j]) / ((Math.min(i + 1, n - 1) - Math.max(i - 1, 0)) * c);
    s[i * n + j] = Math.atan(Math.hypot(gx, gy)) * 180 / Math.PI;
  }
  return s;
}

// the walk a Captain would take from the base to each target: cheapest route over the grid (steep ground costs more, cliffs / holes are walls,
// water costs 4x) -> Uint8Array path cells
export function walkPaths(T, slope, starts, targets) {
  const n = T.n, N = n * n, dist = new Float32Array(N).fill(Infinity), prev = new Int32Array(N).fill(-1), done = new Uint8Array(N);
  const cell = T.cell, at = ([x, y]) => { const j = Math.round((x - T.origin[0]) / cell), i = Math.round((y - T.origin[1]) / cell); return i >= 0 && i < n && j >= 0 && j < n ? i * n + j : -1; };
  const heap = [], push = (k, d) => { heap.push([d, k]); let c = heap.length - 1; while (c > 0) { const p = (c - 1) >> 1; if (heap[p][0] <= heap[c][0]) break; [heap[p], heap[c]] = [heap[c], heap[p]]; c = p; } };
  const pop = () => { const top = heap[0], last = heap.pop(); if (heap.length) { heap[0] = last; let c = 0; for (;;) { const l = 2 * c + 1, r = l + 1; let m = c; if (l < heap.length && heap[l][0] < heap[m][0]) m = l; if (r < heap.length && heap[r][0] < heap[m][0]) m = r; if (m === c) break; [heap[m], heap[c]] = [heap[c], heap[m]]; c = m; } } return top; };
  for (const s of starts) { const k = at(s); if (k >= 0) { dist[k] = 0; push(k, 0); } }
  const want = targets.map(at).filter((k) => k >= 0), left = new Set(want);
  const D8 = [[-1, -1], [-1, 0], [-1, 1], [0, -1], [0, 1], [1, -1], [1, 0], [1, 1]];
  while (heap.length && left.size) {
    const [d, k] = pop(); if (done[k]) continue; done[k] = 1; left.delete(k);
    const i = (k / n) | 0, j = k - i * n;
    for (const [di, dj] of D8) {
      const a = i + di, b = j + dj; if (a < 0 || b < 0 || a >= n || b >= n) continue;
      const q = a * n + b; if (done[q] || (T.holes && T.holes[q])) continue;
      const s = slope[q]; if (s > 40) continue;
      const c = cell * (di && dj ? Math.SQRT2 : 1) * (1 + 4 * Math.max(0, (s - 15) / 25)) * (T.water && T.water[q] ? 4 : 1);
      if (d + c < dist[q]) { dist[q] = d + c; prev[q] = k; push(q, d + c); }
    }
  }
  const out = new Uint8Array(N); let found = 0;
  for (const k of want) { if (!isFinite(dist[k])) continue; found++; for (let q = k; q >= 0; q = prev[q]) out[q] = 1; }
  return { cells: out, found, wanted: want.length };
}

// paints T.splat (layers in ROLES order); returns { changed, paths, targets }
export function naturalPaint(T, opt = {}) {
  const n = T.n, cell = T.cell, x0 = T.origin[0], y0 = T.origin[1], r = opt.rect || [0, n - 1, 0, n - 1], mask = opt.mask;
  const seed = (opt.seed | 0) || 1, patch = Math.max(1, opt.patch ?? 6) * 100, grass = opt.grass ?? 0.5, pathAmt = opt.paths ?? 0.6, damp = opt.damp ?? 0.6;
  const slope = slopes(T);
  const near = boxBlur(T.h, n, Math.max(1, Math.round(120 / cell))), wide = boxBlur(T.h, n, Math.max(2, Math.round(500 / cell)));
  const cliffMark = new Uint8Array(n * n); for (let k = 0; k < n * n; k++) cliffMark[k] = slope[k] > 50 ? 1 : 0;
  const cd = distanceFrom(cliffMark, n, cell);
  const wd = T.water ? distanceFrom(T.water, n, cell) : null;
  let pathD = null, P = { found: 0, wanted: 0 };
  if (pathAmt > 0 && (opt.starts || []).length && (opt.targets || []).length) {
    P = walkPaths(T, slope, opt.starts, opt.targets);
    pathD = distanceFrom(P.cells, n, cell);
  }
  const w = new Float32Array(8);
  let changed = 0;
  for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) {
    const id = i * n + j, mk = mask ? mask[id] : 1; if (mk <= 0) continue;
    const x = x0 + j * cell, y = y0 + i * cell, s = slope[id];
    const n1 = fbm(x, y, patch, seed), n2 = fbm(x, y, patch * 0.45, seed + 101), n3 = fbm(x, y, patch * 1.7, seed + 202), n4 = fbm(x, y, 90, seed + 303, 2);
    const hollow = near[id] < T.h[id] ? 0 : wide[id] - T.h[id];                      // cm below the ground round it
    const wet = wd ? 1 - sstep((wd[id] - 60) / 220) : 0;
    const cliff = sstep((s - 38) / 17);
    const flat = 1 - sstep((s - 12) / 12);
    const onPath = pathD ? (1 - sstep((pathD[id] - (45 + 55 * n4) * (0.6 + 0.6 * pathAmt)) / 60)) * clamp(pathAmt * 1.4, 0, 1) : 0;
    const a = {
      1: sstep((n1 - 0.52) / 0.1),
      2: sstep((n2 - 0.64) / 0.07) * 0.9,
      3: sstep((n3 + (grass - 0.5) * 0.7 - 0.5) / 0.12) * flat * (1 - wet) * clamp(grass * 2, 0, 1),
      4: Math.max(sstep((hollow - 6) / 30), wet) * damp,
      6: Math.max((1 - sstep((cd[id] - 40) / 140)) * (1 - cliff) * (hollow > -15 ? 1 : 0.3), sstep((n4 - 0.78) / 0.08) * 0.5 * (1 - flat * 0.5)),
      5: onPath * (1 - cliff),
      7: cliff,
    };
    w.fill(0); w[0] = 1;
    for (const L of [1, 2, 3, 4, 6, 5, 7]) { const v = a[L]; if (!(v > 0.001)) continue; for (let l = 0; l < 8; l++) w[l] *= 1 - v; w[L] += v; }
    // at most two materials at a point, like Nintendo's two-texture ground
    let b1 = 0, b2 = -1; for (let l = 1; l < 8; l++) { if (w[l] > w[b1]) { b2 = b1; b1 = l; } else if (b2 < 0 || w[l] > w[b2]) b2 = l; }
    const keep2 = b2 >= 0 && w[b2] > 0.15 * w[b1];
    for (let l = 0; l < 8; l++) if (l !== b1 && !(keep2 && l === b2)) w[l] = 0;
    let tot = 0; const out = new Array(8);
    for (let l = 0; l < 8; l++) { const old = (l < 4 ? T.splat[0] : T.splat[1])[id * 4 + (l & 3)] / 255; out[l] = old + (w[l] - old) * mk; tot += out[l]; }
    let sum = 0, big = 0;
    for (let l = 0; l < 8; l++) { out[l] = Math.round(out[l] / (tot || 1) * 255); sum += out[l]; if (out[l] > out[big]) big = l; }
    out[big] += 255 - sum;
    for (let l = 0; l < 8; l++) { const arr = l < 4 ? T.splat[0] : T.splat[1], k = id * 4 + (l & 3); if (arr[k] !== out[l]) { arr[k] = out[l]; changed++; } }
  }
  return { changed, paths: P.found, targets: P.wanted };
}
