// Sculpt / paint brushes with symmetry and chunk-based undo.
import { S, markDirty, pushUndo } from './state.js';
import { clamp } from './util.js';

const smooth01 = (t) => { t = clamp(t, 0, 1); return t * t * (3 - 2 * t); };
function hash2(i, j, seed = 1) { let h = (i * 374761393 + j * 668265263 + seed * 144665) | 0; h = (h ^ (h >>> 13)) * 1274126177; h ^= h >>> 16; return ((h >>> 0) % 100000) / 100000; }
function vnoise(x, y, seed) {
  const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
  const a = hash2(xi, yi, seed), b = hash2(xi + 1, yi, seed), c = hash2(xi, yi + 1, seed), d = hash2(xi + 1, yi + 1, seed);
  const u = smooth01(xf), v = smooth01(yf);
  return (a * (1 - u) + b * u) * (1 - v) + (c * (1 - u) + d * u) * v;
}

export const HEIGHT_OPS = ['raise', 'lower', 'smooth', 'flatten', 'noise', 'terrace', 'cliff', 'stamp', 'level', 'walkable', 'edge', 'wall', 'cliffline', 'cliffsmooth'];
export const PAINT_OPS = ['layer', 'erase-layer', 'soften', 'tag', 'hole', 'unhole', 'water', 'unwater', 'fixtex', 'unfixtex', 'nonav', 'yesnav', 'paintedge', 'unpaintedge'];
// how the brush fades to its edge (S81): smooth (default), linear, round (a dome), sharp (a point), flat (full strength to the edge)
export const CURVES = { smooth: (t) => smooth01(t), linear: (t) => clamp(t, 0, 1), round: (t) => Math.sqrt(clamp(1 - (1 - t) * (1 - t), 0, 1)), sharp: (t) => Math.pow(clamp(t, 0, 1), 2.5), flat: (t) => (t > 0 ? 1 : 0) };
export const STAMPS = ['hill', 'crater', 'mesa', 'ridge', 'dune', 'pit'];

export { cliffSmoothStep } from './cliffline.js';
import { cliffSmoothStep, faceCorner, TRI_NB, unfoldMoves } from './cliffline.js';

export class BrushEngine {
  constructor(tv) { this.tv = tv; this.stroke = null; }

  arraysFor(kind) {
    const T = S.terrain;
    if (kind === 'uvfix' && !T.uvfix) T.uvfix = new Uint8Array(T.n * T.n);
    if (kind === 'nonav' && !T.nonav) T.nonav = new Uint8Array(T.n * T.n);
    if (kind === 'edgez' && !T.edgez) T.edgez = new Float32Array(T.n * T.n).fill(NaN);
    if (kind === 'height' && !T.offx) { T.offx = new Float32Array(T.n * T.n); T.offy = new Float32Array(T.n * T.n); }      // sideways moves (cliff lines)
    return { height: { h: T.h, offx: T.offx, offy: T.offy }, splat: { s0: T.splat[0], s1: T.splat[1] }, tags: { tags: T.tags }, holes: { holes: T.holes }, water: { water: T.water }, uvfix: { uvfix: T.uvfix }, nonav: { nonav: T.nonav }, edgez: { edgez: T.edgez } }[kind];
  }
  kindOf(op) {
    if (HEIGHT_OPS.includes(op)) return 'height';
    return { layer: 'splat', 'erase-layer': 'splat', soften: 'splat', tag: 'tags', hole: 'holes', unhole: 'holes', water: 'water', unwater: 'water', fixtex: 'uvfix', unfixtex: 'uvfix', nonav: 'nonav', yesnav: 'nonav', paintedge: 'edgez', unpaintedge: 'edgez' }[op];
  }

  begin(op) {
    const kind = this.kindOf(op);
    this.stroke = { op, kind, arrays: this.arraysFor(kind), saved: new Map(), rect: [1e9, -1, 1e9, -1], target: null, t0: performance.now() };
    if (op === 'flatten' || op === 'level') this.stroke.target = null;
    if (kind === 'height' && S.brush.keepObjects && maskFn) this.stroke.mask = maskFn();      // W3 'leave objects alone': the ground under them stays
  }

  _chunkKey(i, j) { return Math.floor(i / 64) + ',' + Math.floor(j / 64); }
  _save(i, j) {
    const st = this.stroke, key = this._chunkKey(i, j);
    if (st.saved.has(key)) return;
    const n = S.terrain.n, ci = Math.floor(i / 64) * 64, cj = Math.floor(j / 64) * 64;
    const ie = Math.min(ci + 64, n - 1), je = Math.min(cj + 64, n - 1);
    const rec = { ci, cj, ie, je, old: {} };
    for (const [name, arr] of Object.entries(st.arrays)) rec.old[name] = this._cut(arr, name, ci, cj, ie, je);
    st.saved.set(key, rec);
  }
  _stride(name) { return (name === 's0' || name === 's1') ? 4 : 1; }
  _cut(arr, name, ci, cj, ie, je) {
    const n = S.terrain.n, s = this._stride(name), rows = ie - ci + 1, cols = je - cj + 1;
    const out = new arr.constructor(rows * cols * s);
    for (let i = 0; i < rows; i++) for (let k = 0; k < cols * s; k++) out[i * cols * s + k] = arr[((ci + i) * n + cj) * s + k];
    return out;
  }
  _paste(arr, name, rec, data) {
    const n = S.terrain.n, s = this._stride(name), rows = rec.ie - rec.ci + 1, cols = rec.je - rec.cj + 1;
    for (let i = 0; i < rows; i++) for (let k = 0; k < cols * s; k++) arr[((rec.ci + i) * n + rec.cj) * s + k] = data[i * cols * s + k];
  }

  centers(ci, cj) {
    const T = S.terrain, c = (T.n - 1) / 2, sym = S.brush.sym, out = [[ci, cj]];
    const mx = (i, j) => [i, 2 * c - j], my = (i, j) => [2 * c - i, j];
    if (sym === 'x') out.push(mx(ci, cj));
    else if (sym === 'y') out.push(my(ci, cj));
    else if (sym === 'xy') out.push(mx(ci, cj), my(ci, cj), mx(...my(ci, cj)));
    else if (sym === 'rad4') { let [i, j] = [ci - c, cj - c]; for (let k = 0; k < 3; k++) { [i, j] = [-j, i]; out.push([c + i, c + j]); } }
    else if (sym === 'rad8') {
      let [i, j] = [ci - c, cj - c]; const rot = (a) => [i * Math.cos(a) - j * Math.sin(a), i * Math.sin(a) + j * Math.cos(a)];
      for (let k = 1; k < 8; k++) { const [a, b] = rot(k * Math.PI / 4); out.push([c + a, c + b]); }
    }
    return out;
  }

  // apply at world position (Unreal cm) for dt seconds; a fast drag is filled in with dabs every quarter brush (S81: no gaps or bumps)
  apply(ux, uy, dt = 0.016) {
    if (!this.stroke) return;
    const [fi, fj] = this.tv.cellAt(ux, uy), st = this.stroke;
    const last = st.lastCell, gap = Math.max(0.5, S.brush.radius * (S.brush.spacing || 0.25));
    const steps = last && st.op !== 'stamp' ? Math.min(64, Math.ceil(Math.hypot(fi - last[0], fj - last[1]) / gap)) : 1;
    for (let k = 1; k <= steps; k++) {
      const t = k / steps, ci = last && steps > 1 ? last[0] + (fi - last[0]) * t : fi, cj = last && steps > 1 ? last[1] + (fj - last[1]) * t : fj;
      for (const [a, b] of this.centers(ci, cj)) this._dab(a, b, dt / steps);
    }
    st.lastCell = [fi, fj];
  }

  _dab(ci, cj, dt) {
    const T = S.terrain, B = S.brush, st = this.stroke, n = T.n;
    // a brush smaller than the ground grid (S81, user: 'the size of a dwarf bulborb', ~30 cm) changes the one nearest grid point at full strength
    const tiny = B.radius < 0.71;
    if (tiny) { ci = Math.round(ci); cj = Math.round(cj); }
    const R = tiny ? 0.5 : B.radius, inner = tiny ? R : R * (1 - B.falloff), curve = CURVES[B.curve] || CURVES.smooth;
    const i0 = Math.max(0, Math.floor(ci - R)), i1 = Math.min(n - 1, Math.ceil(ci + R));
    const j0 = Math.max(0, Math.floor(cj - R)), j1 = Math.min(n - 1, Math.ceil(cj + R));
    if (i1 < i0 || j1 < j0) return;
    const op = st.op, h = T.h, s = B.strength, cell = T.cell;
    if (op === 'wall' || op === 'cliffline') { this._wallDab(ci, cj, R, inner, curve); return; }
    if (op === 'cliffsmooth') { this._cliffsmoothApply(ci, cj, R, inner, curve, dt); return; }
    // flatten/level target
    if ((op === 'flatten') && st.target == null) st.target = h[clamp(Math.round(ci), 0, n - 1) * n + clamp(Math.round(cj), 0, n - 1)];
    if (op === 'level') st.target = B.target ?? 0;
    // smooth needs a copy of the neighbourhood
    let src = null;
    // Make an edge (user 2026-10-27: "an unwalkable setting that makes it more like an edge"): the highest and lowest ground under the first dab of the
    // stroke are kept for the whole stroke; every point goes to the top or the foot, whichever it is nearer, so a slope Pikmin walk becomes a flat top,
    // a flat foot and one sharp step between them (drag along the slope to draw the edge)
    if (op === 'edge' && st.edgeLo == null) {
      let lo = Infinity, hi = -Infinity;
      for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) { if (Math.hypot(i - ci, j - cj) > R) continue; const v = h[i * n + j]; if (v < lo) lo = v; if (v > hi) hi = v; }
      if (hi - lo < 45) { const mid = (hi + lo) / 2; lo = mid - 22.5; hi = mid + 22.5; }   // at least a 45 cm step (a Pikmin steps up 25 cm): on a gentle slope it cuts and fills
      st.edgeLo = lo; st.edgeHi = hi;
    }
    if (op === 'smooth' || op === 'terrace' || op === 'cliff' || op === 'walkable' || op === 'edge') {
      const rows = i1 - i0 + 3, cols = j1 - j0 + 3; src = new Float32Array(rows * cols);
      for (let i = 0; i < rows; i++) for (let j = 0; j < cols; j++) src[i * cols + j] = h[clamp(i0 - 1 + i, 0, n - 1) * n + clamp(j0 - 1 + j, 0, n - 1)];
      src.cols = cols;
    }
    // smooth: a blur as wide as a quarter of the brush (S81: the 3 x 3 average only rounded single bumps), from a copy with that margin
    let blur = null, bk = 0, bc = 0;
    if (op === 'smooth') {
      bk = clamp(Math.round(R * (B.blur ?? 0.25)), 1, 12); const rows = i1 - i0 + 1 + 2 * bk, cols = j1 - j0 + 1 + 2 * bk; bc = cols;
      let a = new Float32Array(rows * cols);
      for (let i = 0; i < rows; i++) for (let j = 0; j < cols; j++) a[i * cols + j] = h[clamp(i0 - bk + i, 0, n - 1) * n + clamp(j0 - bk + j, 0, n - 1)];
      for (let pass = 0; pass < 2; pass++) {                      // two box blurs (rows, then columns) ~ a soft gaussian
        const b = new Float32Array(rows * cols);
        for (let i = 0; i < rows; i++) for (let j = 0; j < cols; j++) { let sum = 0, c = 0; for (let k = -bk; k <= bk; k++) { const jj = j + k; if (jj >= 0 && jj < cols) { sum += a[i * cols + jj]; c++; } } b[i * cols + j] = sum / c; }
        const d = new Float32Array(rows * cols);
        for (let i = 0; i < rows; i++) for (let j = 0; j < cols; j++) { let sum = 0, c = 0; for (let k = -bk; k <= bk; k++) { const ii = i + k; if (ii >= 0 && ii < rows) { sum += b[ii * cols + j]; c++; } } d[i * cols + j] = sum / c; }
        a = d;
      }
      blur = a;
    }
    // soften (paint): the layer weights blended with their neighbours (soft borders between ground layers)
    let ssrc = null;
    if (op === 'soften') { ssrc = [T.splat[0].slice(), T.splat[1].slice()]; }
    const maxRise = Math.tan(((S.project && S.project.settings && S.project.settings.agentParams && S.project.settings.agentParams.max_slope_deg) || 30) * Math.PI / 180) * cell * 0.95;
    for (let i = i0; i <= i1; i++) {
      for (let j = j0; j <= j1; j++) {
        const d = Math.hypot(i - ci, j - cj);
        if (d > R) continue;
        const w = d <= inner ? 1 : curve(1 - (d - inner) / Math.max(R - inner, 1e-6));
        if (w <= 0.001) continue;
        const id = i * n + j;
        if (st.mask && st.mask[id]) continue;      // W3 under an object: left alone
        this._save(i, j);
        switch (op) {
          case 'raise': h[id] += s * 900 * dt * w; break;
          case 'lower': h[id] -= s * 900 * dt * w; break;
          case 'level': h[id] += (st.target - h[id]) * Math.min(1, s * 8 * dt * w + (s > 0.95 ? w : 0)); break;
          case 'flatten': h[id] += (st.target - h[id]) * Math.min(1, s * 8 * dt * w); break;
          case 'noise': h[id] += (vnoise(j / B.noiseScale, i / B.noiseScale, 7) - 0.5) * s * 1600 * dt * w; break;
          case 'smooth': {
            const avg = blur[(i - i0 + bk) * bc + (j - j0 + bk)];
            h[id] += (avg - h[id]) * Math.min(1, s * 10 * dt * w); break;
          }
          case 'walkable': break;               // done below: ground moves from the high to the low side of every too-steep step
          case 'edge': {
            const c = src.cols, v0 = src[(i - i0 + 1) * c + (j - j0 + 1)], mid = (st.edgeLo + st.edgeHi) / 2, target = v0 > mid ? st.edgeHi : st.edgeLo;
            h[id] += (target - h[id]) * Math.min(1, s * 6 * dt * w + (s > 0.95 ? w : 0)); break;
          }
          case 'terrace': { const step = B.terraceStep || (80 + B.noiseScale * 20); const q = Math.round(h[id] / step) * step; h[id] += (q - h[id]) * Math.min(1, s * 6 * dt * w); break; }
          case 'cliff': {
            // steepen: push heights away from the local average (contrast), making sharp edges
            const c = src.cols, si = i - i0 + 1, sj = j - j0 + 1;
            const avg = (src[(si - 1) * c + sj] + src[(si + 1) * c + sj] + src[si * c + sj - 1] + src[si * c + sj + 1]) / 4;
            h[id] += (h[id] - avg) * s * 4 * dt * w; break;
          }
          case 'stamp': {
            const t = d / R, amp = s * 1400;
            let v = 0;
            switch (B.stamp) {
              case 'hill': v = amp * smooth01(1 - t); break;
              case 'pit': v = -amp * smooth01(1 - t); break;
              case 'crater': v = amp * (smooth01(1 - Math.abs(t - 0.78) * 4.5) - 0.7 * smooth01(1 - t * 1.3)); break;
              case 'mesa': v = amp * (t < 0.65 ? 1 : smooth01(1 - (t - 0.65) / 0.35)); break;
              case 'ridge': v = amp * smooth01(1 - Math.abs((j - cj)) / (R * 0.4)) * smooth01(1 - Math.abs(i - ci) / R); break;
              case 'dune': v = amp * 0.5 * (1 - t) * (0.6 + 0.4 * Math.sin(t * 14)); break;
            }
            h[id] += v * w;   // stamps are applied once per click (the editor calls apply() a single time)
            break;
          }
          case 'layer': case 'erase-layer': {
            const L = B.layer, add = (op === 'layer' ? 1 : -1) * s * 3 * dt * w * 255;
            const arrs = [T.splat[0], T.splat[1]];
            const get = (l) => arrs[l >> 2][id * 4 + (l & 3)];
            const set = (l, v) => { arrs[l >> 2][id * 4 + (l & 3)] = v; };
            let v = clamp(get(L) + add, 0, 255); set(L, v);
            // renormalise the other layers so the sum stays 255
            let others = 0; for (let l = 0; l < 8; l++) if (l !== L) others += get(l);
            const target = 255 - v;
            if (others > 0) { const f = target / others; for (let l = 0; l < 8; l++) if (l !== L) set(l, Math.round(get(l) * f)); }
            else if (target > 0) set(L === 0 ? 1 : 0, target);
            break;
          }
          case 'soften': {
            const k = Math.min(1, s * 6 * dt * w);
            for (const [arr, sa] of [[T.splat[0], ssrc[0]], [T.splat[1], ssrc[1]]]) for (let l = 0; l < 4; l++) {
              let sum = 0, c = 0;
              for (let di = -1; di <= 1; di++) for (let dj = -1; dj <= 1; dj++) { const ii = clamp(i + di, 0, n - 1), jj = clamp(j + dj, 0, n - 1); sum += sa[(ii * n + jj) * 4 + l]; c++; }
              arr[id * 4 + l] = Math.round(arr[id * 4 + l] + (sum / c - arr[id * 4 + l]) * k);
            }
            break;
          }
          case 'tag': if (w > 0.4) T.tags[id] = B.tag; break;
          case 'hole': if (w > 0.4) T.holes[id] = 1; break;
          case 'unhole': if (w > 0.4) T.holes[id] = 0; break;
          case 'water': if (w > 0.4) T.water[id] = 1; break;
          case 'unwater': if (w > 0.4) T.water[id] = 0; break;
          // the Fix stretched texture brush (user 2026-10-27): its soft edge fades the fix in, so the texture does not jump at the brush's rim
          case 'fixtex': T.uvfix[id] = Math.max(T.uvfix[id], Math.round(255 * w)); break;
          case 'unfixtex': T.uvfix[id] = Math.min(T.uvfix[id], Math.round(255 * (1 - w))); break;
          // the No navmesh paint (user 2026-10-27): the Pikmin floor does not go here (the build puts path blockers nothing opens over it)
          case 'nonav': if (w > 0.4) T.nonav[id] = 1; break;
          case 'yesnav': if (w > 0.4) T.nonav[id] = 0; break;
          // Level paint edge (user 2026-10-28: the paint border on cliffs came out as triangle teeth): the border here is cut along one line at a
          // height - the stroke's start height (Level: straight / following the wall's curve) or the height pointed at (Follow the cursor)
          case 'paintedge': if (w > 0.3) { if (st.edgeZ == null) st.edgeZ = S.brush.cursorZ; T.edgez[id] = B.edgeMode === 'follow' ? S.brush.cursorZ : st.edgeZ; } break;
          case 'unpaintedge': if (w > 0.3) T.edgez[id] = NaN; break;
        }
      }
    }
    if (op === 'walkable') {                  // a few passes over the brush: each step higher than Pikmin can walk gives half its extra height to the lower side
      const rate = Math.min(1, s * 20 * dt);
      for (let pass = 0; pass < 4; pass++) for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
        const d = Math.hypot(i - ci, j - cj); if (d > R) continue;
        const w = d <= inner ? 1 : curve(1 - (d - inner) / Math.max(R - inner, 1e-6)); if (w <= 0.001) continue;
        const id = i * n + j;
        for (const [ni, nj] of [[i + 1, j], [i - 1, j], [i, j + 1], [i, j - 1]]) {
          if (ni < i0 || nj < j0 || ni > i1 || nj > j1) continue;
          const nid = ni * n + nj, ex = h[id] - h[nid] - maxRise;
          if (ex <= 0) continue;
          this._save(i, j); this._save(ni, nj);
          const mv = ex / 2 * w * rate; h[id] -= mv; h[nid] += mv;
        }
      }
    }
    const r = st.rect; r[0] = Math.min(r[0], i0); r[1] = Math.max(r[1], i1); r[2] = Math.min(r[2], j0); r[3] = Math.max(r[3], j1);
    this.tv.updateRect(i0, i1, j0, j1, op === 'hole' || op === 'unhole' || st.kind === 'splat');     // paint re-cuts the layer borders (S82)
  }

  // Straight wall (user 2026-10-27 screenshot of a zig-zag cliff face: "I want this as a steep ledge ... a flatten function horizontally"): the stroke's
  // start and the way it is dragged make ONE straight line; under the brush every point on the high side of the line goes to the top height, every
  // point on the low side to the foot height (the highest / lowest ground under the first dab, at least 45 cm apart), so the cliff becomes one flat
  // wall face along the line, with a flat top and a flat foot. Nothing changes until the brush has moved ~1 m (it needs the direction).
  _wallDab(ci, cj, R, inner, curve) {
    const T = S.terrain, st = this.stroke, n = T.n, h = T.h;
    if (!st.wallA) {
      let lo = Infinity, hi = -Infinity;
      for (let i = Math.max(0, Math.floor(ci - R)); i <= Math.min(n - 1, Math.ceil(ci + R)); i++) for (let j = Math.max(0, Math.floor(cj - R)); j <= Math.min(n - 1, Math.ceil(cj + R)); j++) {
        if (Math.hypot(i - ci, j - cj) > R) continue; const v = h[i * n + j]; if (v < lo) lo = v; if (v > hi) hi = v; }
      if (hi - lo < 45) { const mid = (hi + lo) / 2; lo = mid - 22.5; hi = mid + 22.5; }
      st.wallA = [ci, cj]; st.wallLo = lo; st.wallHi = hi; st.wallDabs = [[ci, cj]]; return;
    }
    if (!st.wallDir) {
      st.wallDabs.push([ci, cj]);
      const di = ci - st.wallA[0], dj = cj - st.wallA[1], L = Math.hypot(di, dj);
      if (L < Math.max(5, R * 0.5)) return;
      st.wallDir = [di / L, dj / L];
      // which side is the top: the higher mean ground under the first dab
      let sp = 0, np_ = 0, sm = 0, nm = 0; const [ai, aj] = st.wallA;
      for (let i = Math.max(0, Math.floor(ai - R)); i <= Math.min(n - 1, Math.ceil(ai + R)); i++) for (let j = Math.max(0, Math.floor(aj - R)); j <= Math.min(n - 1, Math.ceil(aj + R)); j++) {
        if (Math.hypot(i - ai, j - aj) > R) continue; const side = (i - ai) * st.wallDir[1] - (j - aj) * st.wallDir[0];
        if (side > 0.5) { sp += h[i * n + j]; np_++; } else if (side < -0.5) { sm += h[i * n + j]; nm++; } }
      st.wallHighPos = (np_ ? sp / np_ : 0) >= (nm ? sm / nm : 0);
      const dabs = st.wallDabs; st.wallDabs = null;
      for (const [a, b] of dabs) this._dabApply(a, b, R, inner, curve);
      return;
    }
    this._dabApply(ci, cj, R, inner, curve);
  }
  _dabApply(ci, cj, R, inner, curve) { if (this.stroke.op === 'cliffline') this._clifflineApply(ci, cj, R, inner, curve); else this._wallApply(ci, cj, R, inner, curve); }
  // the grid points next to the line slide sideways ONTO it (user 2026-10-28: 'straight wall has the same problems' - the heights alone make a
  // staircase wherever the line does not follow the grid): the corners of the wall face (cliffline.faceCorner: a triangle neighbour on the other
  // side) on the top side go onto the line, on the foot side to just in front of it; along the line nothing moves. topOf(i, j, sideSigned) says if a
  // point belongs to the top (else the foot), or null = neither. reset: other points near the line lose an old move (their ground was made flat)
  _lineOffsets(ci, cj, R, inner, curve, topOf, reset = false) {
    const T = S.terrain, st = this.stroke, n = T.n, [ai, aj] = st.wallA, [ui, uj] = st.wallDir, hp = st.wallHighPos ? 1 : -1;
    const sideAt = (i, j) => ((i - ai) * uj - (j - aj) * ui) * hp;                // grid steps, > 0: the top side
    const cls = (i, j) => topOf(i, j, sideAt(i, j));
    const i0 = Math.max(0, Math.floor(ci - R)), i1 = Math.min(n - 1, Math.ceil(ci + R)), j0 = Math.max(0, Math.floor(cj - R)), j1 = Math.min(n - 1, Math.ceil(cj + R));
    for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
      const d = Math.hypot(i - ci, j - cj); if (d > R) continue;
      const w = d <= inner ? 1 : curve(1 - (d - inner) / Math.max(R - inner, 1e-6)); if (w <= 0.3) continue;
      const id = i * n + j, side = sideAt(i, j);
      if (Math.abs(side) > 1.5) continue;                                          // a face corner is at most 1.41 grid steps from the line
      const top = faceCorner(n, i, j, cls, T.h);                                 // the real neighbours (each cell's cut by the heights)
      if (top == null) { if (reset && (T.offx[id] || T.offy[id])) { this._save(i, j); T.offx[id] = 0; T.offy[id] = 0; } continue; }
      const want = top ? 0.02 : -0.06, mv = (want - side) * hp;                    // along the line's normal (uj, -ui), in grid steps
      this._save(i, j);
      T.offy[id] = mv * uj * T.cell; T.offx[id] = -mv * ui * T.cell;
    }
    unfoldMoves(T, i0, i1, j0, j1, () => true, (i, j) => this._save(i, j));      // the stroke's ends: no corner slides past a point it left alone
  }
  _wallApply(ci, cj, R, inner, curve) {
    const T = S.terrain, st = this.stroke, n = T.n, h = T.h, s = S.brush.strength, [ai, aj] = st.wallA, [ui, uj] = st.wallDir;
    const i0 = Math.max(0, Math.floor(ci - R)), i1 = Math.min(n - 1, Math.ceil(ci + R)), j0 = Math.max(0, Math.floor(cj - R)), j1 = Math.min(n - 1, Math.ceil(cj + R));
    const drop = st.wallHi - st.wallLo, aa = 0;            // a hard step: the points next to the line slide onto it (_lineOffsets), so the face is one straight wall
    for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
      const d = Math.hypot(i - ci, j - cj); if (d > R) continue;
      const w = d <= inner ? 1 : curve(1 - (d - inner) / Math.max(R - inner, 1e-6)); if (w <= 0.001) continue;
      const side = ((i - ai) * uj - (j - aj) * ui) * (st.wallHighPos ? 1 : -1);    // > 0: the top side (cells)
      const t = aa ? clamp(side / aa * 0.5 + 0.5, 0, 1) : (side >= 0 ? 1 : 0);
      const target = st.wallLo + drop * t, id = i * n + j;
      this._save(i, j);
      h[id] += (target - h[id]) * Math.min(1, s * 0.5 + w * s);                   // strong: one pass makes the wall
    }
    this._lineOffsets(ci, cj, R, inner, curve, (i, j, side) => side >= 0, true);
    const r = st.rect; r[0] = Math.min(r[0], i0); r[1] = Math.max(r[1], i1); r[2] = Math.min(r[2], j0); r[3] = Math.max(r[3], j1);
    this.tv.updateRect(i0, i1, j0, j1, false);
  }
  // Straighten cliff line: an existing cliff's rim and foot points slide onto the dragged line, heights stay (top = it has a much lower neighbour,
  // foot = a much higher one)
  _clifflineApply(ci, cj, R, inner, curve) {
    const T = S.terrain, st = this.stroke, n = T.n, h = T.h, lim = 0.9 * T.cell;
    const steps = (i, j) => { const id = i * n + j; let lo = 0, hi = 0;          // over the triangle neighbours (the points the face really joins)
      for (const [a, b] of TRI_NB) { const ii = i + a, jj = j + b; if (ii < 0 || jj < 0 || ii >= n || jj >= n) continue;
        const dz = h[ii * n + jj] - h[id]; if (dz < lo) lo = dz; if (dz > hi) hi = dz; } return [lo, hi]; };
    this._lineOffsets(ci, cj, R, inner, curve, (i, j) => { const [lo, hi] = steps(i, j); if (-lo > lim && -lo >= hi) return true; if (hi > lim) return false; return null; });
    const i0 = Math.max(0, Math.floor(ci - R)), i1 = Math.min(n - 1, Math.ceil(ci + R)), j0 = Math.max(0, Math.floor(cj - R)), j1 = Math.min(n - 1, Math.ceil(cj + R));
    const r = st.rect; r[0] = Math.min(r[0], i0); r[1] = Math.max(r[1], i1); r[2] = Math.min(r[2], j0); r[3] = Math.max(r[3], j1);
    this.tv.updateRect(i0, i1, j0, j1, false);
  }
  // Smooth cliff line: under the brush a line is fitted through the cliff's rim points and the rim / foot points slide gently towards it (a small
  // brush follows a curve). Averaging the neighbours pulled the cliff inwards (tested: 29 -> 37 cm off its own line); this keeps it in place
  _cliffsmoothApply(ci, cj, R, inner, curve, dt) {
    const st = this.stroke, n = S.terrain.n;
    const k = Math.min(1, S.brush.strength * 6 * dt);
    const box = cliffSmoothStep(S.terrain, ci, cj, R, k, (d) => (d <= inner ? 1 : curve(1 - (d - inner) / Math.max(R - inner, 1e-6))), (i, j) => this._save(i, j));
    if (!box) return;
    const [i0, i1, j0, j1] = box, r = st.rect; r[0] = Math.min(r[0], i0); r[1] = Math.max(r[1], i1); r[2] = Math.min(r[2], j0); r[3] = Math.max(r[3], j1);
    this.tv.updateRect(i0, i1, j0, j1, false);
  }

  end() {
    const st = this.stroke; this.stroke = null;
    if (!st || !st.saved.size) return;
    const kind = st.kind, arrays = st.arrays, recs = [...st.saved.values()];
    for (const rec of recs) { rec.new = {}; for (const [name, arr] of Object.entries(arrays)) rec.new[name] = this._cut(arr, name, rec.ci, rec.cj, rec.ie, rec.je); }
    const tv = this.tv, rect = st.rect.slice(), self = this;
    const apply = (which) => {
      for (const rec of recs) for (const [name, arr] of Object.entries(self.arraysFor(kind))) self._paste(arr, name, rec, rec[which][name]);
      tv.updateRect(rect[0], rect[1], rect[2], rect[3], kind === 'holes' || kind === 'splat');
      markDirty(kind === 'height' ? 'height' : kind);
    };
    pushUndo({ label: st.op + ' stroke', undo: () => apply('old'), redo: () => apply('new') });
    markDirty(kind);
  }
}

// S130: objects that stand on the ground follow whole-terrain changes too (set by main.js: begin() notes their height above the floor, end() keeps it)
let follow = null;
export function setFollowHook(f) { follow = f; }
// W3 the cells under objects and models (set by main.js: quickshapes.objectMask)
let maskFn = null;
export function setMaskHook(f) { maskFn = f; }
// whole-terrain replacement with undo (used by generators, erosion, imports)
export function replaceHeight(tv, newH, label = 'terrain change') {
  const T = S.terrain, old = T.h.slice();
  if (follow) follow.begin();
  T.h.set(newH);
  tv.updateRect(0, T.n - 1, 0, T.n - 1);
  markDirty('height');
  pushUndo({ label, undo: () => { T.h.set(old); tv.updateRect(0, T.n - 1, 0, T.n - 1); markDirty('height'); },
             redo: () => { T.h.set(newH); tv.updateRect(0, T.n - 1, 0, T.n - 1); markDirty('height'); } });
  if (follow) follow.end(label);
}

// ramp / path between two world points: linear height between the endpoints with smooth shoulders
export function rampBetween(tv, a, b, width, shoulder, label = 'ramp') {
  const T = S.terrain, n = T.n, old = T.h.slice();
  const [ai, aj] = tv.cellAt(a[0], a[1]), [bi, bj] = tv.cellAt(b[0], b[1]);
  const ha = tv.heightAt(a[0], a[1]), hb = tv.heightAt(b[0], b[1]);
  const wc = width / T.cell / 2, sc = Math.max(shoulder / T.cell, 0.5);
  const dx = bj - aj, dy = bi - ai, len2 = dx * dx + dy * dy || 1;
  const i0 = Math.max(0, Math.floor(Math.min(ai, bi) - wc - sc)), i1 = Math.min(n - 1, Math.ceil(Math.max(ai, bi) + wc + sc));
  const j0 = Math.max(0, Math.floor(Math.min(aj, bj) - wc - sc)), j1 = Math.min(n - 1, Math.ceil(Math.max(aj, bj) + wc + sc));
  for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
    const t = clamp(((j - aj) * dx + (i - ai) * dy) / len2, 0, 1);
    const pj = aj + dx * t, pi = ai + dy * t, d = Math.hypot(j - pj, i - pi);
    if (d > wc + sc) continue;
    const w = d <= wc ? 1 : smooth01(1 - (d - wc) / sc);
    const target = ha + (hb - ha) * t;
    T.h[i * n + j] += (target - T.h[i * n + j]) * w;
  }
  const nw = T.h.slice();
  tv.updateRect(i0, i1, j0, j1); markDirty('height');
  pushUndo({ label, undo: () => { T.h.set(old); tv.updateRect(0, n - 1, 0, n - 1); markDirty('height'); }, redo: () => { T.h.set(nw); tv.updateRect(0, n - 1, 0, n - 1); markDirty('height'); } });
}
