// Arrange objects (S106, user 2026-10-24: "make the edit a lot better ... easier to edit things and create better levels"): copies along a
// line, spread a selection evenly, put it in a circle or a grid, give it a natural look (random turn / size). The maths only - no imports
// (tests/test_arrange.mjs runs it in node). Points are [x, y] in Unreal cm; yaw in degrees, 0 = facing +x, 90 = facing +y.

const DEG = 180 / Math.PI;
// a small seeded random (the same seed gives the same 'random' look, so a test can check it)
export function rng(seed = 1) { let s = (seed >>> 0) || 1; return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; }; }

// copies from a to b: every 'spacing' cm (the first copy one spacing after a, the last on b when it fits); yaw along the line
export function along(a, b, spacing) {
  const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy), sp = Math.max(spacing, 10);
  const n = Math.max(1, Math.round(L / sp)), out = [], yaw = Math.atan2(dy, dx) * DEG;
  for (let k = 1; k <= n; k++) out.push({ x: a[0] + dx * k / n, y: a[1] + dy * k / n, yaw });
  return out;
}

// the two points furthest apart: [index A, index B]
function ends(pts) {
  let best = -1, ia = 0, ib = 0;
  for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) { const d = Math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]); if (d > best) { best = d; ia = i; ib = j; } }
  return [ia, ib];
}
// spread evenly on the straight line between the two outermost points, keeping their order along it; returns [x, y] per point
export function spread(pts) {
  if (pts.length < 3) return pts.map((p) => [p[0], p[1]]);
  const [ia, ib] = ends(pts), a = pts[ia], b = pts[ib], dx = b[0] - a[0], dy = b[1] - a[1], L2 = dx * dx + dy * dy || 1;
  const order = pts.map((p, i) => ({ i, t: ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2 })).sort((u, v) => u.t - v.t);
  const out = new Array(pts.length);
  order.forEach((o, k) => { const t = k / (pts.length - 1); out[o.i] = [a[0] + dx * t, a[1] + dy * t]; });
  return out;
}

const centre = (pts) => [pts.reduce((s, p) => s + p[0], 0) / pts.length, pts.reduce((s, p) => s + p[1], 0) / pts.length];
// a circle around their middle (radius = their average distance from it, at least 1 m, or 'radius'), in the order they go round now,
// evenly spaced; yaw faces out ('out'), in ('in') or stays (null)
export function ring(pts, radius = 0, face = 'out') {
  const c = centre(pts), ang = pts.map((p) => Math.atan2(p[1] - c[1], p[0] - c[0]));
  const R = radius > 0 ? radius : Math.max(100, pts.reduce((s, p) => s + Math.hypot(p[0] - c[0], p[1] - c[1]), 0) / pts.length);
  const order = pts.map((p, i) => i).sort((i, j) => ang[i] - ang[j]), a0 = ang[order[0]], out = new Array(pts.length);
  order.forEach((i, k) => {
    const a = a0 + k * 2 * Math.PI / pts.length;
    out[i] = { x: c[0] + Math.cos(a) * R, y: c[1] + Math.sin(a) * R, yaw: face === 'out' ? a * DEG : face === 'in' ? a * DEG + 180 : null };
  });
  return { centre: c, radius: R, pos: out };
}

// a grid of rows (as square as it gets) around their middle, 'spacing' cm apart, filled row by row in their current order (front row first)
export function grid(pts, spacing) {
  const n = pts.length, cols = Math.ceil(Math.sqrt(n)), rows = Math.ceil(n / cols), c = centre(pts), out = new Array(n);
  const order = pts.map((p, i) => i).sort((i, j) => (Math.abs(pts[i][1] - pts[j][1]) > spacing / 2 ? pts[i][1] - pts[j][1] : pts[i][0] - pts[j][0]));
  order.forEach((i, k) => { const r = Math.floor(k / cols), q = k % cols; out[i] = [c[0] + (q - (cols - 1) / 2) * spacing, c[1] + (r - (rows - 1) / 2) * spacing]; });
  return out;
}

// a natural look: a random turn (any direction) and / or a random size (+- 'size', e.g. 0.2 = 80 % .. 120 %) per object
export function natural(n, opt = {}) {
  const r = rng(opt.seed || 7), out = [];
  for (let k = 0; k < n; k++) out.push({ yaw: opt.turn ? Math.round(r() * 3600) / 10 : null, scale: opt.size ? +(1 + (r() * 2 - 1) * opt.size).toFixed(3) : null });
  return out;
}

// S112 fill an area: up to 'count' points inside the outline, at least 'spacing' cm apart (random darts; fewer when they do not fit)
export function insidePoly(poly, x, y) {
  let inside = false;
  for (let k = 0, m = poly.length - 1; k < poly.length; m = k++) {
    const [xi, yi] = poly[k], [xj, yj] = poly[m];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi || 1e-9) + xi) inside = !inside;
  }
  return inside;
}
export function fillPoly(poly, count, spacing, seed = 5) {
  const r = rng(seed), xs = poly.map((p) => p[0]), ys = poly.map((p) => p[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys), out = [];
  for (let tries = 0; tries < count * 60 && out.length < count; tries++) {
    const x = x0 + r() * (x1 - x0), y = y0 + r() * (y1 - y0);
    if (!insidePoly(poly, x, y)) continue;
    if (out.some((p) => Math.hypot(p[0] - x, p[1] - y) < spacing)) continue;
    out.push([x, y]);
  }
  return out;
}
