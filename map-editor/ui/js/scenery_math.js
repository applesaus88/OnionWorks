// W4 scenery sets (user 2026-10-26: "AI isnt using enough props to make things an frequently falls back on just using walls"): the maths of
// prop mixes - a weighted choice, a size for each prop, spacing by the props' real footprints (a 6 m rock keeps more room than a 0.5 m shell)
// and spots along a drawn line (a boundary of rocks / roots / fence pieces instead of a wall). Pure functions: tests/test_scenery_math.mjs.

// a random number generator from a seed (the same seed gives the same props)
export function rng(seed = 1) { let s = (seed >>> 0) || 1; return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; }; }

// one of the picks by its weight w (picks without w count 1)
export function weightedPick(picks, rnd = Math.random) {
  if (!picks.length) return null;
  const tot = picks.reduce((a, p) => a + (p.w ?? 1), 0); let r = rnd() * tot;
  for (const p of picks) { r -= p.w ?? 1; if (r < 0) return p; }
  return picks[picks.length - 1];
}
// the scale of one prop: its own range (a set part's size [min %, max %]) or the brush's Smallest / Biggest
export function pickScale(pick, rnd = Math.random, min = 80, max = 120) {
  const [a, b] = pick.size || [min, max];
  return (a + rnd() * (b - a)) / 100;
}
// the footprint radius in cm of a prop at scale sc (wm = its width in m, from the model); 0 when the width is unknown
export const radiusCm = (pick, sc = 1) => (pick.wm ? pick.wm * 100 * sc / 2 : 0);

// does a prop of radius r at (x, y) keep room from the others ([{x, y, r}])? Props may overlap a little (40 % of their radii), like the game's
// own clusters; gap = the brush's 'Space between' (cm) as a minimum between any two centres
export function fits(x, y, r, others, gap = 0) {
  for (const o of others) { const d = Math.hypot(o.x - x, o.y - y); if (d < gap || d < (r + o.r) * 0.6) return false; }
  return true;
}

// spots along a polyline [[x, y], ...] (cm): each prop takes its own length along the line (its footprint) plus the gap (cm), wiggles sideways
// up to 'wiggle' cm and turns along the line ('along': its long side, ax 'x' / 'y', follows the line) or randomly. choose() returns {pick, sc} for the next prop.
// Returns [{x, y, yaw, pick, sc}] (yaw in degrees, Unreal: 0 = +x, counter-clockwise seen from above as in the editor's map)
export function lineSpots(poly, choose, opt = {}) {
  const rnd = opt.rnd || Math.random, gap = opt.gap ?? 30, wiggle = opt.wiggle ?? 50, out = [];
  if (!poly || poly.length < 2) return out;
  const segs = []; let total = 0;
  for (let k = 1; k < poly.length; k++) { const [x0, y0] = poly[k - 1], [x1, y1] = poly[k], L = Math.hypot(x1 - x0, y1 - y0); if (L > 0) { segs.push({ x0, y0, dx: (x1 - x0) / L, dy: (y1 - y0) / L, s: total, L }); total += L; } }
  if (!segs.length) return out;
  const at = (s) => { let g = segs[segs.length - 1]; for (const q of segs) if (s <= q.s + q.L) { g = q; break; } const t = Math.min(g.L, Math.max(0, s - g.s)); return { x: g.x0 + g.dx * t, y: g.y0 + g.dy * t, dx: g.dx, dy: g.dy }; };
  let s = 0;
  for (let n = 0; n < (opt.max ?? 400); n++) {
    const c = choose(); if (!c) break;
    const r = Math.max(radiusCm(c.pick, c.sc), 15);
    s += r; if (s > total + r * 0.5) break;
    const p = at(Math.min(s, total)), side = (rnd() * 2 - 1) * wiggle;
    const ang = Math.atan2(p.dy, p.dx) * 180 / Math.PI;
    const yaw = c.pick.turn === 'along' ? Math.round(ang + (c.pick.ax === 'y' ? 90 : 0) + (rnd() < 0.5 ? 0 : 180) + (rnd() * 2 - 1) * 8) : Math.round(rnd() * 360);
    out.push({ x: p.x - p.dy * side, y: p.y + p.dx * side, yaw: ((yaw % 360) + 360) % 360, pick: c.pick, sc: c.sc });
    s += r + gap;
  }
  return out;
}

// where to put a prop's pivot so its mesh lands at (x, y): 1261 game models were built in place in their level and their mesh sits 10 - 60 m
// from the pivot (off = [x, y] cm at scale 1, turned by yaw like the game turns the model)
export function pivotFor(x, y, off, yaw = 0, sc = 1) {
  if (!off) return [x, y];
  const a = yaw * Math.PI / 180, ox = off[0] * sc, oy = off[1] * sc;
  return [x - (ox * Math.cos(a) - oy * Math.sin(a)), y - (ox * Math.sin(a) + oy * Math.cos(a))];
}
// the picks of a scenery set: every prop of every part, weighted so each part gets its share (part w) whatever its number of props
export function setPicks(set) {
  const out = [];
  for (const pt of set.parts || []) for (const it of pt.items) out.push({ pkg: it.pkg, name: it.label, pose: it.pose || null, w: (pt.w ?? 1) / pt.items.length, size: pt.size || null, wm: it.w || 0, ax: it.ax || 'x', off: it.off || null, turn: pt.turn || null, part: pt.label });
  return out;
}
