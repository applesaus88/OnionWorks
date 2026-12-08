// Decorate automatically (S136, user 2026-10-24: "make the edit a lot better ... create better levels"): where to scatter props over the
// whole map or inside an outline - on flat ground, on slopes, along the water's edge or everywhere (never in water), so many per 100 m2,
// at least 'spacing' apart (also from the props already there). The maths only - no imports (tests/test_decorate.mjs runs it in node).
// T = { n, cell, origin: [x, y], h: Float32Array, water?: Uint8Array }; positions in Unreal cm.

const RAD = Math.PI / 180;
export const RULES = ['flat', 'slope', 'shore', 'all'];
function rng(seed) { let s = (seed >>> 0) || 1; return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; }; }
export function slopeAt(T, i, j) {
  const n = T.n, h = T.h, c = T.cell, i0 = Math.max(i - 1, 0), i1 = Math.min(i + 1, n - 1), j0 = Math.max(j - 1, 0), j1 = Math.min(j + 1, n - 1);
  const gx = (h[i * n + j1] - h[i * n + j0]) / ((j1 - j0) * c || 1), gy = (h[i1 * n + j] - h[i0 * n + j]) / ((i1 - i0) * c || 1);
  return Math.atan(Math.hypot(gx, gy)) / RAD;
}
function insidePoly(poly, x, y) {
  let inside = false;
  for (let k = 0, m = poly.length - 1; k < poly.length; m = k++) {
    const [xi, yi] = poly[k], [xj, yj] = poly[m];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi || 1e-9) + xi) inside = !inside;
  }
  return inside;
}
// distance (cm) from every point to the nearest water (two chamfer sweeps, like Auto paint); Infinity without water
export function waterDist(T) {
  const n = T.n, d = new Float32Array(n * n).fill(Infinity), c = T.cell, cd = c * Math.SQRT2;
  if (!T.water) return d;
  for (let k = 0; k < n * n; k++) if (T.water[k]) d[k] = 0;
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) { const k = i * n + j; let v = d[k];
    if (j > 0) v = Math.min(v, d[k - 1] + c); if (i > 0) { v = Math.min(v, d[k - n] + c); if (j > 0) v = Math.min(v, d[k - n - 1] + cd); if (j < n - 1) v = Math.min(v, d[k - n + 1] + cd); } d[k] = v; }
  for (let i = n - 1; i >= 0; i--) for (let j = n - 1; j >= 0; j--) { const k = i * n + j; let v = d[k];
    if (j < n - 1) v = Math.min(v, d[k + 1] + c); if (i < n - 1) { v = Math.min(v, d[k + n] + c); if (j < n - 1) v = Math.min(v, d[k + n + 1] + cd); if (j > 0) v = Math.min(v, d[k + n - 1] + cd); } d[k] = v; }
  return d;
}
// does the rule allow a prop at grid point (i, j)?
export function allowed(T, rule, i, j, opt = {}, wd = null) {
  const id = i * T.n + j;
  if (T.water && T.water[id]) return false;                                    // never in water
  const s = slopeAt(T, i, j), flat = opt.flatDeg ?? 15, steep = opt.steepDeg ?? 45;
  if (rule === 'flat') return s <= flat;
  if (rule === 'slope') return s > flat && s <= steep;
  if (rule === 'shore') return (wd || waterDist(T))[id] <= (opt.shoreM ?? 3) * 100;
  return s <= steep;                                                            // 'all': anywhere a prop can stand
}
// the places: about perArea props per 100 m2 of allowed ground (inside opt.poly when given), at least opt.spacing cm apart (also from opt.near)
export function decorate(T, rule, opt = {}) {
  const n = T.n, c = T.cell, x0 = T.origin[0], y0 = T.origin[1], spacing = Math.max(opt.spacing ?? 150, 10), r = rng(opt.seed || 9), wt = rule === 'shore' ? waterDist(T) : null;
  let bi0 = 0, bi1 = n - 1, bj0 = 0, bj1 = n - 1;
  if (opt.poly) {
    const xs = opt.poly.map((p) => p[0]), ys = opt.poly.map((p) => p[1]);
    bj0 = Math.max(0, Math.floor((Math.min(...xs) - x0) / c)); bj1 = Math.min(n - 1, Math.ceil((Math.max(...xs) - x0) / c));
    bi0 = Math.max(0, Math.floor((Math.min(...ys) - y0) / c)); bi1 = Math.min(n - 1, Math.ceil((Math.max(...ys) - y0) / c));
  }
  // every grid point the rule allows (the props are thrown only among these: a thin shore gets its share too)
  const okList = [];
  for (let i = bi0; i <= bi1; i++) for (let j = bj0; j <= bj1; j++) if ((!opt.poly || insidePoly(opt.poly, x0 + j * c, y0 + i * c)) && allowed(T, rule, i, j, opt, wt)) okList.push(i * n + j);
  const area = okList.length * c * c / 10000;                                   // m2
  const want = Math.min(Math.round(area / 100 * (opt.perArea ?? 2)), opt.max ?? 3000);
  // spacing grid: one bucket per spacing x spacing square
  const B = new Map(), key = (x, y) => Math.floor(x / spacing) + ',' + Math.floor(y / spacing);
  const addB = (x, y) => { const k = key(x, y); (B.get(k) || B.set(k, []).get(k)).push([x, y]); };
  const free = (x, y) => { const gx = Math.floor(x / spacing), gy = Math.floor(y / spacing);
    for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) for (const p of B.get((gx + a) + ',' + (gy + b)) || []) if (Math.hypot(p[0] - x, p[1] - y) < spacing) return false; return true; };
  for (const p of opt.near || []) addB(p[0], p[1]);
  const out = [];
  for (let tries = 0; tries < want * 30 && out.length < want && okList.length; tries++) {
    const id = okList[Math.floor(r() * okList.length)], fi = Math.floor(id / n) + (r() - 0.5) * 0.9, fj = (id % n) + (r() - 0.5) * 0.9, x = x0 + fj * c, y = y0 + fi * c;   // within its own grid square
    if (opt.poly && !insidePoly(opt.poly, x, y)) continue;
    if (!free(x, y)) continue;
    out.push([x, y]); addB(x, y);
  }
  return { pos: out, want, area: Math.round(area) };
}
