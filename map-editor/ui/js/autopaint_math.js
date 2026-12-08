// Auto-paint the ground (S102, user 2026-10-24: "make the edit a lot better ... easier to edit things and create better levels"): one click
// paints the whole map (or a drawn area) by rules - flat ground, slopes, cliffs, high ground, low ground, shores near water - each with one of
// the map's ground layers and a soft border. The maths only - no imports (tests/test_autopaint.mjs runs it in node).
//
// T = { n, cell, h: Float32Array, water?: Uint8Array, splat: [Uint8Array(n*n*4), Uint8Array(n*n*4)] } (8 layer weights per point, sum 255).
// rules = { flat: {layer}, slope: {on, layer, deg}, cliff: {on, layer, deg}, high: {on, layer, m}, low: {on, layer, m}, shore: {on, layer, m} }
// Priority (later wins): flat < low < high < shore < slope < cliff.

const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const sstep = (t) => { t = clamp(t, 0, 1); return t * t * (3 - 2 * t); };
const RAD = Math.PI / 180;
export const ORDER = ['low', 'high', 'shore', 'slope', 'cliff'];

// distance (cm) from every point to the nearest water point (two chamfer sweeps); Infinity everywhere without water
export function waterDistance(T) {
  const n = T.n, d = new Float32Array(n * n).fill(Infinity), c = T.cell, cd = c * Math.SQRT2;
  if (!T.water) return d;
  let any = false;
  for (let k = 0; k < n * n; k++) if (T.water[k]) { d[k] = 0; any = true; }
  if (!any) return d;
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const k = i * n + j; let v = d[k];
    if (j > 0) v = Math.min(v, d[k - 1] + c);
    if (i > 0) { v = Math.min(v, d[k - n] + c); if (j > 0) v = Math.min(v, d[k - n - 1] + cd); if (j < n - 1) v = Math.min(v, d[k - n + 1] + cd); }
    d[k] = v;
  }
  for (let i = n - 1; i >= 0; i--) for (let j = n - 1; j >= 0; j--) {
    const k = i * n + j; let v = d[k];
    if (j < n - 1) v = Math.min(v, d[k + 1] + c);
    if (i < n - 1) { v = Math.min(v, d[k + n] + c); if (j < n - 1) v = Math.min(v, d[k + n + 1] + cd); if (j > 0) v = Math.min(v, d[k + n - 1] + cd); }
    d[k] = v;
  }
  return d;
}

export function slopeDeg(T, i, j) {
  const n = T.n, h = T.h, c = T.cell;
  const gx = (h[i * n + Math.min(j + 1, n - 1)] - h[i * n + Math.max(j - 1, 0)]) / (2 * c), gy = (h[Math.min(i + 1, n - 1) * n + j] - h[Math.max(i - 1, 0) * n + j]) / (2 * c);
  return Math.atan(Math.hypot(gx, gy)) / RAD;
}

// how much each rule applies at a point (0..1, soft over 'blend'): slopes +-4 deg, heights +-0.5 m, shores +-1 m (blend scales them)
function memberships(T, rules, i, j, wd, blend) {
  const id = i * T.n + j, s = slopeDeg(T, i, j), z = T.h[id], b = Math.max(blend, 0.05), out = {};
  const up = (v, at, w) => sstep((v - at) / (w * b) + 0.5);
  if (rules.slope && rules.slope.on) out.slope = up(s, rules.slope.deg, 8);
  if (rules.cliff && rules.cliff.on) out.cliff = up(s, rules.cliff.deg, 8);
  if (rules.high && rules.high.on) out.high = up(z, rules.high.m * 100, 100);
  if (rules.low && rules.low.on) out.low = 1 - up(z, rules.low.m * 100, 100);
  if (rules.shore && rules.shore.on) out.shore = wd ? 1 - up(wd[id], rules.shore.m * 100, 200) : 0;
  return out;
}

// paints T.splat; opt.mask (Float32Array n*n, 0..1) = only there, blended; opt.rect = [i0, i1, j0, j1]; returns the number of points changed
export function autoPaint(T, rules, opt = {}) {
  const n = T.n, r = opt.rect || [0, n - 1, 0, n - 1], blend = opt.blend ?? 1, mask = opt.mask;
  const needWater = rules.shore && rules.shore.on;
  const wd = needWater ? waterDistance(T) : null;
  const w = new Float32Array(8);
  let changed = 0;
  for (let i = r[0]; i <= r[1]; i++) for (let j = r[2]; j <= r[3]; j++) {
    const id = i * n + j, mk = mask ? mask[id] : 1; if (mk <= 0) continue;
    w.fill(0); w[clamp(rules.flat ? rules.flat.layer : 0, 0, 7)] = 1;
    const mem = memberships(T, rules, i, j, wd, blend);
    for (const k of ORDER) {
      const v = mem[k]; if (!v) continue;
      const L = clamp(rules[k].layer, 0, 7);
      for (let l = 0; l < 8; l++) w[l] *= 1 - v;
      w[L] += v;
    }
    if (T.water && T.water[id] && rules.underwater && rules.underwater.on) { w.fill(0); w[clamp(rules.underwater.layer, 0, 7)] = 1; }
    // blend with what is there by the mask, then whole numbers that add up to 255
    let tot = 0; const out = new Array(8);
    for (let l = 0; l < 8; l++) {
      const old = (l < 4 ? T.splat[0] : T.splat[1])[id * 4 + (l & 3)] / 255;
      out[l] = old + (w[l] - old) * mk; tot += out[l];
    }
    let sum = 0, big = 0;
    for (let l = 0; l < 8; l++) { out[l] = Math.round(out[l] / (tot || 1) * 255); sum += out[l]; if (out[l] > out[big]) big = l; }
    out[big] += 255 - sum;
    for (let l = 0; l < 8; l++) {
      const arr = l < 4 ? T.splat[0] : T.splat[1], k = id * 4 + (l & 3);
      if (arr[k] !== out[l]) { arr[k] = out[l]; changed++; }
    }
  }
  return changed;
}

// the layer that wins at a point (for the tests and the readout)
export function topLayer(T, id) { let best = 0, bw = -1; for (let l = 0; l < 8; l++) { const v = (l < 4 ? T.splat[0] : T.splat[1])[id * 4 + (l & 3)]; if (v > bw) { bw = v; best = l; } } return best; }

// sensible first rules from the map's layer names / surface tags: cliffs = a rock / stone layer, shores = a wet / mud / beach layer
export function guessRules(layers) {
  const find = (re, not = -1) => { const k = layers.findIndex((l, i) => i !== not && re.test((l.name || '') + ' ' + (l.tag || ''))); return k; };
  const rock = find(/rock|stone|cliff|boulder/i), wet = find(/wet|mud|shore|beach|dark/i), grass = find(/grass|moss|leaf/i);
  const flat = 0, slope = find(/light|dirt|soil|path|gravel/i, flat);
  return {
    flat: { layer: flat },
    slope: { on: slope >= 0, layer: Math.max(slope, 0), deg: 18 },
    cliff: { on: rock >= 0, layer: Math.max(rock, 0), deg: 35 },
    high: { on: grass >= 0 && grass !== flat, layer: Math.max(grass, 0), m: 6 },
    low: { on: false, layer: 0, m: -1 },
    shore: { on: wet >= 0, layer: Math.max(wet, 0), m: 2 },
    underwater: { on: false, layer: Math.max(find(/sea|bed|under|deep/i), 0) },
  };
}
