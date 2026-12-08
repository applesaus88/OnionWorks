// Chunked heightfield renderer with overlay modes. Terrain arrays live in S.terrain (row = Y, col = X, Unreal cm).
import * as THREE from 'three';
import { S, on } from './state.js';
import { clamp } from './util.js';
import { autoCliffs, altCut } from './cliffline.js';

export const TAG_NAMES = ['None', 'Grass', 'Soil', 'Stone', 'Sand', 'Wood', 'Metal', 'Ice', 'Water', 'Mud', 'Carpet', 'Leaf', 'Snow', 'Lava'];
export const TAG_COLORS = ['#777777', '#5d8a3a', '#7a5c3b', '#8d8d8d', '#d8c78a', '#9a7040', '#7f8a99', '#bfe3f2', '#3b78c9', '#5a4630', '#a23b52', '#9fbf2a', '#f4f8ff', '#e8541a'];
export const WALK_COLORS = ['#3fbf4a', '#e5604f', '#e08a2d', '#e0d23a', '#3b78c9', '#202020', '#b074d8'];   // walkable, steep, step, narrow, water, hole, unreachable

const hex = (s) => { const c = new THREE.Color(s); return [c.r, c.g, c.b]; };

// S82: smooth, slightly random borders between ground layers - the same blur, noise and cut as the build (backend/terrainedge.py)
function ehash(ix, iy, seed) {
  let h = (Math.imul(ix, 374761393) + Math.imul(iy, 668265263) + (seed * 144665 + 1013904223)) >>> 0;
  h = (h ^ (h >>> 13)) >>> 0; h = Math.imul(h, 1274126177) >>> 0; h = (h ^ (h >>> 16)) >>> 0;
  return h / 4294967296;
}
export function edgeNoise(x, y, seed) {
  let out = 0;
  for (const [period, amp, s] of [[150, 0.7, 0], [60, 0.3, 17]]) {
    const fx = x / period, fy = y / period, ix = Math.floor(fx), iy = Math.floor(fy);
    let tx = fx - ix, ty = fy - iy; tx = tx * tx * (3 - 2 * tx); ty = ty * ty * (3 - 2 * ty);
    const a = ehash(ix, iy, seed + s), b = ehash(ix + 1, iy, seed + s), c = ehash(ix, iy + 1, seed + s), d = ehash(ix + 1, iy + 1, seed + s);
    out += amp * ((a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty);
  }
  return out * 2 - 1;
}
// the ground's texture on slopes (user 2026-10-30): 'seamless' (backend/terrainuv.py - every point its own texture coordinates, asked from the backend so
// the view shows what the build makes; no top / side switch lines) or 'box' (the old mapping: from above, steep faces from the side)
export const seamlessUV = () => ((((S.project && S.project.settings) || {}).terrainUV || {}).mode || 'seamless') !== 'box';
export const edgeSettings = () => Object.assign({ blur: 1.0, rough: 0.5, rim: 1.0 }, ((S.project && S.project.settings) || {}).terrainEdge || {});
// S85: round cliff edges - the same as backend/terrainedge.rim_offsets: rim points slide sideways along the rim (heights stay), at most 0.35 of a
// grid step, triangles that would turn over keep their points. Returns {dx, dy} (cm) for the points [i0..i1] x [j0..j1]
// shading from the real shape where cliff points were moved (no staircase stripes): every triangle's normal is turned to the side of the ground's own
// slope there (grid normals `ref`); the view mirrors y and folded triangles where points were pulled together faced the other way - half the
// piece went black (user 2026-10-28, twice); a point with no usable direction keeps its grid normal (no NaN)
// steep faces take the texture from the side, like the build (geometry.box_uv_steep, 2026-10-28): per triangle, by its own face (screen-space
// derivatives = the flat face normal), a face whose normal is under 0.7 up is mapped on y-z (facing x) or x-z (facing y) in Unreal units / the
// texture size; flatter faces keep their uv. Without it the editor showed streaked walls the game no longer has (ground doctor 2026-10-29)
// sharp edges lit like the game (meshio.crease_split, 55 deg): where a pixel's smooth corner normal is more than 55 deg off its own triangle, the
// triangle's own normal lights it - a flat top stays a lit top and a wall a wall instead of the dark rims of shared normals (ground doctor 2026-10-29)
const WALL_ONLY = false;         // geometry.WALL_ONLY (tried 2026-10-29, worse overall: kept off)
const CREASE_GLSL = `
  { vec3 gdFn = normalize(cross(dFdx(vViewPosition), dFdy(vViewPosition)));
    if (dot(gdFn, normal) < 0.0) gdFn = -gdFn;
    if (dot(gdFn, normal) < 0.5736) normal = gdFn; }`;
function creaseLit(sh) {
  sh.fragmentShader = sh.fragmentShader.replace('#include <normal_fragment_begin>', '#include <normal_fragment_begin>' + CREASE_GLSL);
}
export function creaseShaded(mat) {
  const prev = mat.onBeforeCompile;
  mat.onBeforeCompile = (sh, r) => { if (prev) prev(sh, r); creaseLit(sh); };
  mat.needsUpdate = true;
  return mat;
}
export function boxMapped(mat) {
  mat.onBeforeCompile = (sh) => {
    const tuv = (S.project && S.project.settings && S.project.settings.terrainUV) || {};
    sh.uniforms.uGdCm = { value: +tuv.cm || 1000 }; sh.uniforms.uGdBox = { value: tuv.box === false || seamlessUV() ? 0 : 1 };
    mat.userData.shader = sh;
    creaseLit(sh);
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vGdWorld;')
      .replace('#include <project_vertex>', '#include <project_vertex>\nvGdWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vGdWorld;\nuniform float uGdCm;\nuniform float uGdBox;')
      .replace('#include <map_fragment>', `
        vec2 gdUv = vMapUv;
        vec3 gdN = normalize(cross(dFdx(vGdWorld), dFdy(vGdWorld)));
        if (uGdBox > 0.5 && abs(gdN.z) < 0.7) {
          // view space is Unreal with y mirrored: Unreal (x, y, z) = (wx, -wy, wz)
          gdUv = abs(gdN.x) > abs(gdN.y) ? vec2(-vGdWorld.y, -vGdWorld.z) / uGdCm : vec2(vGdWorld.x, -vGdWorld.z) / uGdCm;
        }
        vec4 sampledDiffuseColor = texture2D(map, gdUv);
        diffuseColor *= sampledDiffuseColor;`);
  };
  mat.needsUpdate = true;
  return mat;
}
// Nintendo's ground blend (backend/groundblend.py, user 2026-10-29: 'replace our thing with the exact nintendo blend method'): every triangle shows
// its two strongest paints mixed by the paint blurred over the blend width - nothing cut. These are the editor's copy of the build's numbers
export function groundBlend() {
  const g = (S.project && S.project.settings && S.project.settings.groundBlend) || {};
  return { on: g.on !== false, width: +g.width || 0.8 };
}
// the paint blurred so a hard border mixes over about `width` m (groundblend.blend_weights: Gaussian, sigma = width / 2.56), every point summing
// to 1, into T.blendW (n * n * 8) for rows i0..i1 / columns j0..j1 (read from a margin around them)
export function blendWeights(T, i0 = 0, i1 = T.n - 1, j0 = 0, j1 = T.n - 1) {
  const n = T.n, sig = groundBlend().width * 100 / 2.56 / T.cell, r = Math.max(0, Math.ceil(4 * sig));     // 4 sigma, like scipy's gaussian_filter
  if (!T.blendW || T.blendW.length !== n * n * 8) { T.blendW = new Float32Array(n * n * 8); i0 = 0; i1 = n - 1; j0 = 0; j1 = n - 1; }
  const k = []; let ks = 0; for (let d = -r; d <= r; d++) { const w = sig > 0.2 ? Math.exp(-d * d / (2 * sig * sig)) : (d === 0 ? 1 : 0); k.push(w); ks += w; }
  for (let d = 0; d < k.length; d++) k[d] /= ks;
  const a0 = Math.max(0, i0), a1 = Math.min(n - 1, i1), b0 = Math.max(0, j0), b1 = Math.min(n - 1, j1);
  const ra0 = Math.max(0, a0 - r), ra1 = Math.min(n - 1, a1 + r), W = b1 - b0 + 1, H = ra1 - ra0 + 1;
  const tmp = new Float32Array(H * W * 8), cl = (x) => (x < 0 ? 0 : x > n - 1 ? n - 1 : x);
  const raw = (id, l) => (l < 4 ? T.splat[0][id * 4 + l] : T.splat[1][id * 4 + l - 4]);
  for (let i = ra0; i <= ra1; i++) for (let j = b0; j <= b1; j++) {           // along the rows
    const o = ((i - ra0) * W + (j - b0)) * 8;
    for (let d = -r; d <= r; d++) { const id = i * n + cl(j + d), w = k[d + r]; if (!w) continue; for (let l = 0; l < 8; l++) tmp[o + l] += w * raw(id, l); }
  }
  for (let i = a0; i <= a1; i++) for (let j = b0; j <= b1; j++) {             // down the columns, then every point to a sum of 1
    const o = (i * n + j) * 8; let sm = 0; const acc = [0, 0, 0, 0, 0, 0, 0, 0];
    for (let d = -r; d <= r; d++) { const ii = cl(i + d) - ra0; if (ii < 0 || ii >= H) continue; const w = k[d + r], q = (ii * W + (j - b0)) * 8; for (let l = 0; l < 8; l++) acc[l] += w * tmp[q + l]; }
    for (let l = 0; l < 8; l++) sm += acc[l];
    for (let l = 0; l < 8; l++) T.blendW[o + l] = sm > 0 ? acc[l] / sm : 0;
  }
  return r;
}
// a triangle's pair (groundblend.face_pairs): its two strongest paints by the corners' weights, b = -1 when b has under 2 % at every corner
function facePair(T, va, vb, vc) {
  const W = T.blendW; let a = 0, b = -1, ta = -1, tb = -1;
  for (let l = 0; l < 8; l++) { const t = W[va * 8 + l] + W[vb * 8 + l] + W[vc * 8 + l]; if (t > ta) { tb = ta; b = a; ta = t; a = l; } else if (t > tb) { tb = t; b = l; } }
  if (b >= 0) { let mx = 0; for (const v of [va, vb, vc]) { const wa = W[v * 8 + a], wb = W[v * 8 + b]; mx = Math.max(mx, wb / Math.max(wa + wb, 1e-9)); } if (mx < 0.02) b = -1; }
  return [a, b];
}
// what every point SHOWS, the same in each triangle around it (groundblend.shown_weights): only the paints all its triangles' pairs have; none in
// common: the strongest. Into T.blendShown for rows i0..i1 / columns j0..j1
export function shownWeights(T, i0 = 0, i1 = T.n - 1, j0 = 0, j1 = T.n - 1) {
  const n = T.n;
  if (!T.blendShown || T.blendShown.length !== n * n * 8) { T.blendShown = new Float32Array(n * n * 8); i0 = 0; i1 = n - 1; j0 = 0; j1 = n - 1; }
  i0 = Math.max(0, i0); j0 = Math.max(0, j0); i1 = Math.min(n - 1, i1); j1 = Math.min(n - 1, j1);
  const R = i1 - i0 + 1, Cn = j1 - j0 + 1, allow = new Uint8Array(R * Cn).fill(255), touched = new Uint8Array(R * Cn);
  const mark = (v, bits) => { const i = Math.floor(v / n), j = v % n; if (i < i0 || i > i1 || j < j0 || j > j1) return; const k = (i - i0) * Cn + (j - j0); allow[k] &= bits; touched[k] = 1; };
  for (let i = Math.max(0, i0 - 1); i <= Math.min(n - 2, i1); i++) for (let j = Math.max(0, j0 - 1); j <= Math.min(n - 2, j1); j++) {
    if (T.holes[i * n + j]) continue;
    const a = i * n + j, b = a + 1, c = a + n, d = c + 1;
    for (const [x, y, z] of (altCut(T.h, n, i, j) ? [[a, c, d], [a, d, b]] : [[a, c, b], [b, c, d]])) {
      const [pa, pb] = facePair(T, x, y, z), bits = (1 << pa) | (pb >= 0 ? 1 << pb : 0);
      mark(x, bits); mark(y, bits); mark(z, bits);
    }
  }
  for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
    const k = (i - i0) * Cn + (j - j0), o = (i * n + j) * 8, al = touched[k] ? allow[k] : 255;
    let sm = 0; for (let l = 0; l < 8; l++) sm += (al >> l) & 1 ? T.blendW[o + l] : 0;
    if (sm <= 1e-9) { let bl = 0, bw = -1; for (let l = 0; l < 8; l++) if (T.blendW[o + l] > bw) { bw = T.blendW[o + l]; bl = l; } for (let l = 0; l < 8; l++) T.blendShown[o + l] = l === bl ? 1 : 0; continue; }
    for (let l = 0; l < 8; l++) T.blendShown[o + l] = (al >> l) & 1 ? T.blendW[o + l] / sm : 0;
  }
}
// a pair material: texture of paint a mixed with paint b's by b's share of the two blurred weights (vertex attributes gw0 / gw1 = the 8 weights);
// side mapping on steep faces and the edge lighting like boxMapped
function pairMaterial(base, texB, la, lb) {
  const mat = new THREE.MeshStandardMaterial({ map: base.map, roughness: 0.9 });
  mat.onBeforeCompile = (sh) => {
    const tuv = (S.project && S.project.settings && S.project.settings.terrainUV) || {};
    sh.uniforms.uGdCm = { value: +tuv.cm || 1000 }; sh.uniforms.uGdBox = { value: tuv.box === false || seamlessUV() ? 0 : 1 };
    sh.uniforms.uTexB = { value: texB }; sh.uniforms.uLA = { value: la }; sh.uniforms.uLB = { value: lb };
    mat.userData.shader = sh;
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vGdWorld;\nattribute vec4 gw0;\nattribute vec4 gw1;\nvarying vec4 vGw0;\nvarying vec4 vGw1;')
      .replace('#include <project_vertex>', '#include <project_vertex>\nvGdWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;\nvGw0 = gw0; vGw1 = gw1;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vGdWorld;\nuniform float uGdCm;\nuniform float uGdBox;\nuniform sampler2D uTexB;\nuniform float uLA;\nuniform float uLB;\nvarying vec4 vGw0;\nvarying vec4 vGw1;\nfloat gdW(float l) { return l < 3.5 ? (l < 0.5 ? vGw0.x : l < 1.5 ? vGw0.y : l < 2.5 ? vGw0.z : vGw0.w) : (l < 4.5 ? vGw1.x : l < 5.5 ? vGw1.y : l < 6.5 ? vGw1.z : vGw1.w); }')
      .replace('#include <map_fragment>', `
        vec2 gdUv = vMapUv;
        vec3 gdN = normalize(cross(dFdx(vGdWorld), dFdy(vGdWorld)));
        if (uGdBox > 0.5 && abs(gdN.z) < 0.7) gdUv = abs(gdN.x) > abs(gdN.y) ? vec2(-vGdWorld.y, -vGdWorld.z) / uGdCm : vec2(vGdWorld.x, -vGdWorld.z) / uGdCm;
        float gdA = gdW(uLA), gdB = gdW(uLB), gdT = gdB / max(gdA + gdB, 1e-5);
        vec4 sampledDiffuseColor = mix(texture2D(map, gdUv), texture2D(uTexB, gdUv), gdT);
        diffuseColor *= sampledDiffuseColor;`);
    creaseLit(sh);
  };
  return mat;
}
export function shapeNormals(geo, ref) {
  const P = geo.attributes.position.array, idx = geo.index ? geo.index.array : null, nv = P.length / 3, acc = new Float64Array(nv * 3);
  const nt = idx ? idx.length / 3 : nv / 3;
  for (let t = 0; t < nt; t++) {
    const a = idx ? idx[t * 3] : t * 3, b = idx ? idx[t * 3 + 1] : t * 3 + 1, c = idx ? idx[t * 3 + 2] : t * 3 + 2;
    const ux = P[b * 3] - P[a * 3], uy = P[b * 3 + 1] - P[a * 3 + 1], uz = P[b * 3 + 2] - P[a * 3 + 2];
    const vx = P[c * 3] - P[a * 3], vy = P[c * 3 + 1] - P[a * 3 + 1], vz = P[c * 3 + 2] - P[a * 3 + 2];
    let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    const rx = ref[a * 3] + ref[b * 3] + ref[c * 3], ry = ref[a * 3 + 1] + ref[b * 3 + 1] + ref[c * 3 + 1], rz = ref[a * 3 + 2] + ref[b * 3 + 2] + ref[c * 3 + 2];
    if (nx * rx + ny * ry + nz * rz < 0) { nx = -nx; ny = -ny; nz = -nz; }
    for (const k of [a, b, c]) { acc[k * 3] += nx; acc[k * 3 + 1] += ny; acc[k * 3 + 2] += nz; }
  }
  const N = geo.attributes.normal.array;
  for (let k = 0; k < nv; k++) {
    const x = acc[k * 3], y = acc[k * 3 + 1], z = acc[k * 3 + 2], l = Math.hypot(x, y, z);
    if (l > 1e-9 && isFinite(l)) { N[k * 3] = x / l; N[k * 3 + 1] = y / l; N[k * 3 + 2] = z / l; }
    else { N[k * 3] = ref[k * 3]; N[k * 3 + 1] = ref[k * 3 + 1]; N[k * 3 + 2] = ref[k * 3 + 2]; }
  }
  return true;
}
export function rimOffsets(T, i0, i1, j0, j1, strength) {
  // the automatic cliff lines (cliffline.autoCliffs, kept for the whole map in T.aox / T.aoy) - replaced the old S85 rim rounding, which only moved
  // rim points a third of a grid step and pulled cliffs inwards (user 2026-10-28: the wall must never zigzag)
  const rows = i1 - i0 + 1, cols = j1 - j0 + 1, out = { dx: new Float32Array(rows * cols), dy: new Float32Array(rows * cols) };
  if (!T.aox || T.aox.length !== T.n * T.n) autoCliffs(T);      // always (the old rim switch turned it off on the Allotment: walls kept zigzagging)
  for (let i = i0, k = 0; i <= i1; i++) for (let j = j0; j <= j1; j++, k++) { out.dx[k] = T.aox[i * T.n + j]; out.dy[k] = T.aoy[i * T.n + j]; }
  return out;
}
// pieces of one triangle: [[layer, [[cornerA, cornerB, t] x 3]]] (a point = cornerA + t (cornerB - cornerA)), like terrainedge.split_triangle
export function splitTriangle(sc) {
  const win = [0, 1, 2].map((k) => { let b = 0, bw = -Infinity; for (let l = 0; l < 8; l++) if (sc[k][l] > bw) { bw = sc[k][l]; b = l; } return b; });
  const tot = [0, 0, 0, 0, 0, 0, 0, 0]; for (let k = 0; k < 3; k++) for (let l = 0; l < 8; l++) tot[l] += sc[k][l];
  if (win[0] === win[1] && win[1] === win[2]) return [[win[0], [[0, 0, 0], [1, 1, 0], [2, 2, 0]]]];
  const cand = [...new Set(win)].sort((a, b) => a - b).sort((a, b) => tot[b] - tot[a]);
  const A = cand[0], B = cand[1], f = [0, 1, 2].map((k) => sc[k][A] - sc[k][B]);
  const pos = [0, 1, 2].filter((k) => f[k] >= 0), neg = [0, 1, 2].filter((k) => f[k] < 0);
  const [one, L1, L2] = pos.length === 1 ? [pos, A, B] : [neg, B, A];
  const o = one[0], [p, q] = [0, 1, 2].filter((k) => k !== o);
  const P = [o, p, f[o] / (f[o] - f[p])], Q = [o, q, f[o] / (f[o] - f[q])];
  if (((p - o) % 3 + 3) % 3 === 1) return [[L1, [[o, o, 0], P, Q]], [L2, [P, [p, p, 0], [q, q, 0]]], [L2, [P, [q, q, 0], Q]]];
  return [[L1, [[o, o, 0], Q, P]], [L2, [Q, [q, q, 0], [p, p, 0]]], [L2, [Q, [p, p, 0], P]]];
}

export class TerrainView {
  constructor(vp) {
    this.vp = vp;
    this.group = new THREE.Group();
    vp.world.add(this.group);
    this.cc = 64;                 // cells per chunk
    this.chunks = new Map();
    this.material = creaseShaded(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.95, metalness: 0, side: THREE.FrontSide }));
    this.wire = false;
    vp.terrainHeightAt = (vx, uy) => this.heightAt(vx, uy);
    on('overlay', () => { this.recolorAll(); this._applyLook(); });
    this.layerRGB = [];
    this.layerMats = [];          // S70: one material per paint layer with the game texture of its game material (what the build puts in the game)
  }

  get T() { return S.terrain; }

  dispose() {
    for (const m of this.chunks.values()) { m.geometry.dispose(); this.group.remove(m); if (m.userData.edge) { m.userData.edge.geometry.dispose(); this.group.remove(m.userData.edge); } }
    this.chunks.clear();
    this.vp.pickables = this.vp.pickables.filter((o) => o.userData.kind !== 'terrain');
  }

  build() {
    this.dispose();
    const T = this.T; if (!T) return;
    this.layerRGB = S.project.layers.map((l) => hex(l.color));
    this._loadLayerTextures();
    this._uvAsk(0);
    const nc = Math.ceil((T.n - 1) / this.cc);
    for (let ci = 0; ci < nc; ci++) for (let cj = 0; cj < nc; cj++) this._make(ci, cj);
    this.setWire(this.wire);
    this.drawBounds();
  }

  _make(ci, cj) {
    const T = this.T, cc = this.cc;
    const i0 = ci * cc, j0 = cj * cc;
    const i1 = Math.min(i0 + cc, T.n - 1), j1 = Math.min(j0 + cc, T.n - 1);
    const rows = i1 - i0 + 1, cols = j1 - j0 + 1;
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(rows * cols * 3), 3));
    geo.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(rows * cols * 3), 3));
    geo.setAttribute('color', new THREE.BufferAttribute(new Float32Array(rows * cols * 3), 3));
    geo.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(rows * cols * 2), 2));
    const mesh = new THREE.Mesh(geo, this.material);
    mesh.userData = { kind: 'terrain', ci, cj, i0, j0, i1, j1, rows, cols };
    mesh.frustumCulled = true;
    this.group.add(mesh);
    this.chunks.set(ci + ',' + cj, mesh);
    this.vp.pickables.push(mesh);
    this._fill(mesh, true);
    return mesh;
  }

  // steep faces: the sideways texture shift, the same as the build (backend/meshio.cliff_offsets, 2026-10-27: a sculpted face showed chevrons - the
  // old shift used the face direction x the absolute height, and the direction flipped from cell to cell). Direction averaged over ~0.5 m by
  // steepness, height from the middle of the face, fading in from 20 to 45 deg. Worked out on the chunk plus a 24-cell margin.
  _cliffOffsets(i0, i1, j0, j1) {
    const T = this.T, n = T.n, h = T.h, cell = T.cell, M = 24, S0 = 20, S1 = 45, DS = 2.5, MS = 15, MG = 4.0;
    const a0 = Math.max(0, i0 - M), a1 = Math.min(n - 1, i1 + M), b0 = Math.max(0, j0 - M), b1 = Math.min(n - 1, j1 + M), R = a1 - a0 + 1, C = b1 - b0 + 1, N = R * C;
    const H = new Float64Array(N), W = new Float64Array(N), WA = new Float64Array(N), WB = new Float64Array(N);
    for (let i = a0; i <= a1; i++) for (let j = b0; j <= b1; j++) {
      const k = (i - a0) * C + (j - b0), jl = Math.max(j - 1, 0), jr = Math.min(j + 1, n - 1), iu = Math.max(i - 1, 0), id = Math.min(i + 1, n - 1);
      const gx = (h[i * n + jr] - h[i * n + jl]) / (cell * (jr - jl)), gy = (h[id * n + j] - h[iu * n + j]) / (cell * (id - iu)), nz = 1 / Math.sqrt(gx * gx + gy * gy + 1);
      const sd = Math.atan(Math.hypot(gx, gy)) * 57.29577951308232, t = Math.min(1, Math.max(0, (sd - S0) / (S1 - S0))), w = t * t * (3 - 2 * t);
      H[k] = h[i * n + j]; W[k] = w; WA[k] = w * gx * nz; WB[k] = w * gy * nz;
    }
    const gauss = (src, sg) => {                    // scipy gaussian_filter (truncate 4, mode nearest), separable
      const r = Math.floor(4 * sg + 0.5), ker = []; let sum = 0;
      for (let x = -r; x <= r; x++) { const v = Math.exp(-0.5 * x * x / (sg * sg)); ker.push(v); sum += v; }
      for (let q = 0; q < ker.length; q++) ker[q] /= sum;
      const tmp = new Float64Array(N), out = new Float64Array(N);
      for (let i = 0; i < R; i++) for (let j = 0; j < C; j++) { let acc = 0; for (let x = -r; x <= r; x++) acc += ker[x + r] * src[i * C + Math.min(C - 1, Math.max(0, j + x))]; tmp[i * C + j] = acc; }
      for (let i = 0; i < R; i++) for (let j = 0; j < C; j++) { let acc = 0; for (let x = -r; x <= r; x++) acc += ker[x + r] * tmp[Math.min(R - 1, Math.max(0, i + x)) * C + j]; out[i * C + j] = acc; }
      return out;
    };
    const ext = (src, mx) => {                      // scipy minimum / maximum_filter (size 15, mode nearest), separable
      const r = (MS - 1) >> 1, tmp = new Float64Array(N), out = new Float64Array(N), f = mx ? Math.max : Math.min;
      for (let i = 0; i < R; i++) for (let j = 0; j < C; j++) { let v = src[i * C + j]; for (let x = -r; x <= r; x++) v = f(v, src[i * C + Math.min(C - 1, Math.max(0, j + x))]); tmp[i * C + j] = v; }
      for (let i = 0; i < R; i++) for (let j = 0; j < C; j++) { let v = tmp[i * C + j]; for (let x = -r; x <= r; x++) v = f(v, tmp[Math.min(R - 1, Math.max(0, i + x)) * C + j]); out[i * C + j] = v; }
      return out;
    };
    const gw = gauss(W, DS), A = gauss(WA, DS), B = gauss(WB, DS), lo = ext(H, false), hi = ext(H, true), md = new Float64Array(N);
    for (let k = 0; k < N; k++) md[k] = (lo[k] + hi[k]) / 2;
    const mid = gauss(md, MG), cols = j1 - j0 + 1, ox = new Float32Array((i1 - i0 + 1) * cols), oy = new Float32Array((i1 - i0 + 1) * cols);
    for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
      const k = (i - a0) * C + (j - b0), g = Math.max(gw[k], 1e-6), kk = gw[k] * (H[k] - mid[k]), o = (i - i0) * cols + (j - j0);
      ox[o] = A[k] / g * kk; oy[o] = B[k] / g * kk;
    }
    return { ox, oy, cols };
  }

  _fill(mesh, withIndex) {
    const T = this.T, { i0, j0, i1, j1, rows, cols } = mesh.userData;
    const pos = mesh.geometry.attributes.position.array, nor = mesh.geometry.attributes.normal.array, col = mesh.geometry.attributes.color.array;
    const uv = mesh.geometry.attributes.uv.array, tuv = (S.project.settings || {}).terrainUV || {}, cm = +tuv.cm || 1000, cliff = !!tuv.cliff;
    const x0 = T.origin[0], y0 = T.origin[1], cell = T.cell, n = T.n, h = T.h;
    const rim = rimOffsets(T, i0, i1, j0, j1, edgeSettings().rim ?? 1);            // S85: rounded cliff edges, like the build
    // the 'Fix stretched texture' brush (T.uvfix 0..255): the smooth mapping where it painted, the project's own mapping elsewhere (as the build)
    const SU = seamlessUV() && T.uvU && T.uvU.length === n * n ? T.uvU : null, SV = SU ? T.uvV : null;      // the seamless mapping (asked from the backend)
    let anyFix = false; const FX = SU ? null : T.uvfix;
    if (FX) for (let i = i0; i <= i1 && !anyFix; i++) for (let j = j0; j <= j1; j++) if (FX[i * n + j]) { anyFix = true; break; }
    const CO = anyFix ? this._cliffOffsets(i0, i1, j0, j1) : null;
    let k = 0, anyOff = false;
    for (let i = i0; i <= i1; i++) {
      for (let j = j0; j <= j1; j++, k++) {
        const z = h[i * n + j];
        const OX = T.offx ? T.offx[i * n + j] : 0, OY = T.offy ? T.offy[i * n + j] : 0, own = OX || OY;      // cliff line brushes: their move replaces the automatic rim rounding
        if (own || rim.dx[k] || rim.dy[k]) anyOff = true;
        pos[k * 3] = x0 + j * cell + (own ? OX : rim.dx[k]); pos[k * 3 + 1] = -(y0 + i * cell + (own ? OY : rim.dy[k])); pos[k * 3 + 2] = z;
        const hl = h[i * n + Math.max(j - 1, 0)], hr = h[i * n + Math.min(j + 1, n - 1)];
        const hu = h[Math.max(i - 1, 0) * n + j], hd = h[Math.min(i + 1, n - 1) * n + j];
        const gx = (hr - hl) / (cell * (Math.min(j + 1, n - 1) - Math.max(j - 1, 0)));
        const gy = (hd - hu) / (cell * (Math.min(i + 1, n - 1) - Math.max(i - 1, 0)));
        const inv = 1 / Math.sqrt(gx * gx + gy * gy + 1);
        nor[k * 3] = -gx * inv; nor[k * 3 + 1] = gy * inv; nor[k * 3 + 2] = inv;
        // texture coordinates exactly like the build (meshio.terrain_chunks, Unreal space): steep faces take the height sideways when 'cliff' is on
        const ux = x0 + j * cell, uy = y0 + i * cell;
        let ou = cliff ? (gx * inv) * z : 0, ov = cliff ? (gy * inv) * z : 0;          // the old mapping: ux - (-gx * inv) * z
        if (CO) { const f = FX[i * n + j] / 255; if (f) { const co = (i - i0) * CO.cols + (j - j0); ou = (1 - f) * ou + f * CO.ox[co]; ov = (1 - f) * ov + f * CO.oy[co]; } }
        if (SU) { uv[k * 2] = SU[i * n + j] / cm; uv[k * 2 + 1] = SV[i * n + j] / cm; } else { uv[k * 2] = (ux + ou) / cm; uv[k * 2 + 1] = (uy + ov) / cm; }
        this._color(i, j, col, k * 3, gx, gy);
      }
    }
    mesh.geometry.attributes.position.needsUpdate = true;
    mesh.geometry.attributes.normal.needsUpdate = true;
    mesh.geometry.attributes.color.needsUpdate = true;
    mesh.geometry.attributes.uv.needsUpdate = true;
    if (withIndex) this._index(mesh); else this._fillEdge(mesh);
    // moved points: shading from the real shape (no staircase stripes) - AFTER the triangle list is made: on the old / missing list the normals came out
    // sideways and the piece went black (user 2026-10-28, a third time)
    if (anyOff && mesh.geometry.index) { shapeNormals(mesh.geometry, nor); this._fillEdge(mesh); }      // the border pieces copy the new shading too (they kept the
                                                                       // staircase normals: dark vertical bands on walls, user 2026-10-28)
    mesh.geometry.computeBoundingSphere(); mesh.geometry.computeBoundingBox();
  }

  // layer scores of a chunk's points: the paint blurred over 'edge blur' (two box blurs, like the build) plus each layer's noise x 'edge randomness'
  _scores(i0, j0, rows, cols) {
    const T = this.T, n = T.n, E = edgeSettings(), r = Math.round(E.blur * 100 / T.cell / 2), m = 2 * r;
    const R = rows + 2 * m, Cc = cols + 2 * m, s0 = T.splat[0], s1 = T.splat[1];
    let a = new Float32Array(R * Cc * 8);
    for (let i = 0; i < R; i++) for (let j = 0; j < Cc; j++) {
      const gi = clamp(i0 - m + i, 0, n - 1), gj = clamp(j0 - m + j, 0, n - 1), id = gi * n + gj, o = (i * Cc + j) * 8;
      for (let l = 0; l < 4; l++) { a[o + l] = s0[id * 4 + l]; a[o + 4 + l] = s1[id * 4 + l]; }
    }
    if (r >= 1) for (let pass = 0; pass < 2; pass++) {
      const b = new Float32Array(a.length);
      for (let i = 0; i < R; i++) for (let j = 0; j < Cc; j++) for (let l = 0; l < 8; l++) {
        let sum = 0; for (let k = -r; k <= r; k++) sum += a[(i * Cc + clamp(j + k, 0, Cc - 1)) * 8 + l]; b[(i * Cc + j) * 8 + l] = sum / (2 * r + 1);
      }
      const c = new Float32Array(a.length);
      for (let i = 0; i < R; i++) for (let j = 0; j < Cc; j++) for (let l = 0; l < 8; l++) {
        let sum = 0; for (let k = -r; k <= r; k++) sum += b[(clamp(i + k, 0, R - 1) * Cc + j) * 8 + l]; c[(i * Cc + j) * 8 + l] = sum / (2 * r + 1);
      }
      a = c;
    }
    const out = new Float32Array(rows * cols * 8), used = new Array(8).fill(false);
    for (let k = 0; k < n * n && !used.every(Boolean); k += 7) for (let l = 0; l < 8; l++) if ((l < 4 ? s0[k * 4 + l] : s1[k * 4 + l - 4]) > 0) used[l] = true;
    for (let i = 0; i < rows; i++) for (let j = 0; j < cols; j++) {
      const x = T.origin[0] + (j0 + j) * T.cell, y = T.origin[1] + (i0 + i) * T.cell, o = (i * cols + j) * 8, oa = ((i + m) * Cc + (j + m)) * 8;
      for (let l = 0; l < 8; l++) out[o + l] = a[oa + l] + (E.rough > 0 && used[l] ? E.rough * 90 * edgeNoise(x, y, 7 + l) : 0);
    }
    return out;
  }

  // triangles grouped by ground layer; where two layers meet, the triangle is cut along the smooth line where their scores are equal (S82) -
  // those pieces live in a small extra mesh per chunk ('edge') whose points follow the ground (they are interpolated from the chunk's points)
  _index(mesh) {
    if (groundBlend().on) { this._indexBlend(mesh); return; }
    const T = this.T, { i0, j0, rows, cols } = mesh.userData, n = T.n;
    const S8 = this._scores(i0, j0, rows, cols);
    const sc = (v) => S8.subarray(v * 8, v * 8 + 8);
    const win = new Uint8Array(rows * cols);
    for (let v = 0; v < rows * cols; v++) { let b = 0, bw = -Infinity; for (let l = 0; l < 8; l++) if (S8[v * 8 + l] > bw) { bw = S8[v * 8 + l]; b = l; } win[v] = b; }
    const byLayer = [[], [], [], [], [], [], [], []], eLayer = [[], [], [], [], [], [], [], []], recs = [], keyOf = new Map();
    const pt = (va, vb, t) => {
      if (t <= 1e-6 || va === vb) { vb = va; t = 0; } else if (t >= 1 - 1e-6) { va = vb; t = 0; }
      const k = va < vb ? va + ',' + vb + ',' + t.toFixed(5) : vb + ',' + va + ',' + (1 - t).toFixed(5);
      let e = keyOf.get(k); if (e === undefined) { e = recs.length / 6; keyOf.set(k, e); recs.push(va, vb, vb, 1 - t, t, 0); }
      return e;
    };
    const ptIn = (f, w) => {                          // a point inside a triangle (weights of its corners), shared by its pieces
      const k = 'i' + f[0] + ',' + f[1] + ',' + f[2] + ',' + w[0].toFixed(5) + ',' + w[1].toFixed(5);
      let e = keyOf.get(k); if (e === undefined) { e = recs.length / 6; keyOf.set(k, e); recs.push(f[0], f[1], f[2], w[0], w[1], w[2]); }
      return e;
    };
    // the build's paint borders on walls (geometry._auto_edge_heights / _level_cut, user 2026-10-28: 'where is the triangle fix?' - the view still
    // slid them to a corner of each triangle, the old S85 rule, and showed the teeth the game no longer has): a Level paint edge height (T.edgez) or
    // the automatic one - where the paints cross on each edge of a steep triangle, averaged over 120 cm along the wall
    const P0 = mesh.geometry.attributes.position.array, EZ = T.edgez;
    const Ev = new Float32Array(rows * cols).fill(NaN);
    if (EZ) for (let v = 0; v < rows * cols; v++) { const g = EZ[(i0 + Math.floor(v / cols)) * n + j0 + v % cols]; if (g === g) Ev[v] = g; }
    const isSteep = (va, vb, vc) => { const ux = P0[vb * 3] - P0[va * 3], uy = P0[vb * 3 + 1] - P0[va * 3 + 1], uz = P0[vb * 3 + 2] - P0[va * 3 + 2], wx = P0[vc * 3] - P0[va * 3], wy = P0[vc * 3 + 1] - P0[va * 3 + 1], wz = P0[vc * 3 + 2] - P0[va * 3 + 2];
      const nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx; return Math.abs(nz) < 0.6 * Math.hypot(nx, ny, nz); };
    // the build's wall borders (geometry._wall_scores / _argmax_pieces, user 2026-10-28 'Nothing has fixed?'): on slopes each paint pair that meets
    // gets a smooth line (where their scores cross, averaged over 120 cm, per pair) and corners there are scored by height against those lines
    // (a top paint rises with height, a bottom paint falls, a band paint stays level); every triangle is then split where its paints' scores are
    // equal - exact clipping, so no teeth, bands run through or end inside a triangle, and neighbours cut shared edges at the same points
    const S2 = Float64Array.from(S8);
    {
      // the walls' paint lines like the build (geometry.wall_scores_global, ground doctor 2026-10-29): worked out on a window 13 grid steps bigger
      // than this chunk from the whole map's points, so a line near a chunk's edge is the same on both sides; which paint of a pair is on top is
      // voted by the crossings NEAR each point (geometry._line_top) - one vote per chunk / map turned the paint upside down where a pair is the
      // other way round (wedges of bed soil in a paved top). The lines come from the paint as painted (T.splat), not the blurred scores
      const M = 13, wi0 = Math.max(0, i0 - M), wj0 = Math.max(0, j0 - M), wi1 = Math.min(n - 1, i0 + rows - 1 + M), wj1 = Math.min(n - 1, j0 + cols - 1 + M);
      const WR = wi1 - wi0 + 1, WC = wj1 - wj0 + 1, NW = WR * WC;
      const SW = this._scores(wi0, wj0, WR, WC);
      const PW = new Float64Array(NW * 3), W8 = new Float32Array(NW * 8), winr = new Uint8Array(NW), winw = new Uint8Array(NW), EW = new Float32Array(NW).fill(NaN);
      if (!T.aox || T.aox.length !== n * n) autoCliffs(T);
      for (let wi = 0; wi < WR; wi++) for (let wj = 0; wj < WC; wj++) {
        const v = wi * WC + wj, gi = wi0 + wi, gj = wj0 + wj, id = gi * n + gj;
        const OX = T.offx ? T.offx[id] : 0, OY = T.offy ? T.offy[id] : 0, own = OX || OY;
        PW[v * 3] = T.origin[0] + gj * T.cell + (own ? OX : T.aox[id]); PW[v * 3 + 1] = -(T.origin[1] + gi * T.cell + (own ? OY : T.aoy[id])); PW[v * 3 + 2] = T.h[id];
        let b = 0, bw = -1, b2 = 0, bw2 = -Infinity;
        for (let l = 0; l < 8; l++) { const w = l < 4 ? T.splat[0][id * 4 + l] : T.splat[1][id * 4 + l - 4]; W8[v * 8 + l] = w; if (w > bw) { bw = w; b = l; } if (SW[v * 8 + l] > bw2) { bw2 = SW[v * 8 + l]; b2 = l; } }
        winr[v] = b; winw[v] = b2;
        if (EZ) { const g = EZ[id]; if (g === g) EW[v] = g; }
      }
      const RAD = 120, lines = new Map(), votes = new Map(), seen = new Set(), sloped = new Set();
      const autoSteep = (va, vb, vc) => { const ux = PW[vb * 3] - PW[va * 3], uy = PW[vb * 3 + 1] - PW[va * 3 + 1], uz = PW[vb * 3 + 2] - PW[va * 3 + 2], wx = PW[vc * 3] - PW[va * 3], wy = PW[vc * 3 + 1] - PW[va * 3 + 1], wz = PW[vc * 3 + 2] - PW[va * 3 + 2];
        const nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx, l = Math.hypot(nx, ny, nz); return l > 1e-9 && Math.abs(nz) < 0.85 * l; };
      const visit = (va, vb, vc) => {
        if (winr[va] === winr[vb] && winr[vb] === winr[vc] && winw[va] === winw[vb] && winw[vb] === winw[vc]) return;
        if (EW[va] === EW[va] || EW[vb] === EW[vb] || EW[vc] === EW[vc] || !autoSteep(va, vb, vc)) return;
        sloped.add(va); sloped.add(vb); sloped.add(vc);
        for (const [a, b] of [[va, vb], [vb, vc], [vc, va]]) {
          if (winr[a] === winr[b]) continue; const key = a < b ? a * 1e7 + b : b * 1e7 + a; if (seen.has(key)) continue; seen.add(key);
          const la = winr[a], lb = winr[b], da = W8[a * 8 + la] - W8[a * 8 + lb], db = W8[b * 8 + la] - W8[b * 8 + lb];
          const t = da === db ? 0.5 : Math.min(1, Math.max(0, da / (da - db)));
          const x = PW[a * 3] + (PW[b * 3] - PW[a * 3]) * t, y = PW[a * 3 + 1] + (PW[b * 3 + 1] - PW[a * 3 + 1]) * t, z = PW[a * 3 + 2] + (PW[b * 3 + 2] - PW[a * 3 + 2]) * t;
          const pair = Math.min(la, lb) * 8 + Math.max(la, lb), gk = pair + ':' + Math.floor(x / RAD) + ',' + Math.floor(y / RAD);
          const hi = PW[a * 3 + 2] >= PW[b * 3 + 2] ? la : lb;
          if (!lines.has(gk)) lines.set(gk, []); lines.get(gk).push([x, y, z, hi]);
          if (!votes.has(pair)) votes.set(pair, new Map()); const vm = votes.get(pair); vm.set(hi, (vm.get(hi) || 0) + 1);
        }
      };
      for (let wi = 0; wi < WR - 1; wi++) for (let wj = 0; wj < WC - 1; wj++) {
        if (T.holes[(wi0 + wi) * n + (wj0 + wj)]) continue;
        const a = wi * WC + wj, b = a + 1, c = a + WC, d = c + 1; if (altCut(T.h, n, wi0 + wi, wj0 + wj)) { visit(a, c, d); visit(a, d, b); } else { visit(a, c, b); visit(b, c, d); }
      }
      // the mean height of a pair's crossings near (x, y) and the paint most of them have on top (geometry._line_z / _line_top)
      const near = (pair, x, y) => {
        const gx = Math.floor(x / RAD), gy = Math.floor(y / RAD);
        for (const [reach, cells] of [[RAD, 1], [2 * RAD, 2]]) {
          let sm = 0, c = 0; const cnt = new Map();
          for (let dx = -cells; dx <= cells; dx++) for (let dy = -cells; dy <= cells; dy++) for (const p of lines.get(pair + ':' + (gx + dx) + ',' + (gy + dy)) || [])
            if ((p[0] - x) ** 2 + (p[1] - y) ** 2 <= reach * reach) { sm += p[2]; c++; cnt.set(p[3], (cnt.get(p[3]) || 0) + 1); }
          if (c) { let tp = -1, best = -1; for (const [k, m] of cnt) if (m > best) { best = m; tp = k; } return [sm / c, tp]; }
        }
        return null;
      };
      const pairs = [...votes.keys()];
      for (let v = 0; v < rows * cols; v++) {
        const wv = (i0 - wi0 + Math.floor(v / cols)) * WC + (j0 - wj0 + v % cols);
        if (!sloped.has(wv)) continue;
        const x = PW[wv * 3], y = PW[wv * 3 + 1], z = PW[wv * 3 + 2], cons = new Map();
        for (const pair of pairs) {
          const r = near(pair, x, y); if (r === null) continue;
          const [zl, tp] = r, pa = Math.floor(pair / 8), pb = pair % 8, lp = tp === pa ? pb : pa;
          if (!cons.has(tp)) cons.set(tp, [[], []]); if (!cons.has(lp)) cons.set(lp, [[], []]);
          cons.get(tp)[0].push(z - zl); cons.get(lp)[1].push(zl - z);
        }
        if (!cons.size) continue;
        for (let l = 0; l < 8; l++) S2[v * 8 + l] = Math.min(S2[v * 8 + l], 0) - 1;
        for (const [p, [ups, downs]] of cons) S2[v * 8 + p] = ups.length && downs.length ? 0.5 : 0.5 + (ups.length ? Math.min(...ups) : Math.min(...downs)) / 100;
      }
    }
    // the Level paint edge as paint scores (geometry._level_edge_scores, ground doctor 2026-10-29: its own cut did not meet the score cut of the
    // triangle next to it - holes): at a marked point the paint of the highest of it and its triangle neighbours wins above the mark's height,
    // the lowest's below it; the other paints step back. Neighbours and paint come from the whole map, like the build
    if (EZ) {
      const NB = [[-1, 0], [1, 0], [0, -1], [0, 1], [-1, 1], [1, -1]];
      const winAt = (id) => { let b = 0, bw = -1; for (let l = 0; l < 8; l++) { const w = l < 4 ? T.splat[0][id * 4 + l] : T.splat[1][id * 4 + l - 4]; if (w > bw) { bw = w; b = l; } } return b; };
      for (let v = 0; v < rows * cols; v++) {
        if (!(Ev[v] === Ev[v])) continue;
        const gi = i0 + Math.floor(v / cols), gj = j0 + v % cols, gid = gi * n + gj; let hiZ = T.h[gid], hiW = winAt(gid), loZ = hiZ, loW = hiW;
        for (const [a, b] of NB) { const ii = gi + a, jj = gj + b; if (ii < 0 || jj < 0 || ii >= n || jj >= n) continue; const q = ii * n + jj;
          if (T.h[q] > hiZ) { hiZ = T.h[q]; hiW = winAt(q); } if (T.h[q] < loZ) { loZ = T.h[q]; loW = winAt(q); } }
        if (hiW === loW) continue;
        const z = T.h[gid], ez = Ev[v];
        for (let l = 0; l < 8; l++) S2[v * 8 + l] = Math.min(S2[v * 8 + l], 0) - 1;
        S2[v * 8 + hiW] = 0.5 + (z - ez) / 100; S2[v * 8 + loW] = 0.5 + (ez - z) / 100;
      }
    }
    // the pieces of one triangle: each paint where its interpolated score is the highest (the triangle clipped by S_p >= S_q for every other paint)
    const argmaxPieces = (vs) => {
      const Sc = vs.map((v) => S2.subarray(v * 8, v * 8 + 8));
      const C = []; for (let p = 0; p < 8; p++) { let beaten = false; for (let q = 0; q < 8 && !beaten; q++) if (q !== p && Sc[0][q] > Sc[0][p] && Sc[1][q] > Sc[1][p] && Sc[2][q] > Sc[2][p]) beaten = true; if (!beaten) C.push(p); }
      for (const p of C) {
        let poly = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
        for (const q of C) {
          if (q === p) continue;
          const g = (w) => w[0] * (Sc[0][p] - Sc[0][q]) + w[1] * (Sc[1][p] - Sc[1][q]) + w[2] * (Sc[2][p] - Sc[2][q]);
          const ins = p < q ? (x) => x >= 0 : (x) => x > 0;             // an exact tie goes to the lower paint number (geometry._argmax_pieces)
          const res = [];
          for (let k = 0; k < poly.length; k++) {
            const A = poly[k], B = poly[(k + 1) % poly.length], ga = g(A), gb = g(B);
            if (ins(ga)) res.push(A);
            if (ins(ga) !== ins(gb)) { const s = ga / (ga - gb); res.push([A[0] + (B[0] - A[0]) * s, A[1] + (B[1] - A[1]) * s, A[2] + (B[2] - A[2]) * s]); }
          }
          poly = res; if (poly.length < 3) break;
        }
        if (poly.length < 3) continue;
        const ids = poly.map((w0) => {
          let w = w0.map((x) => (Math.abs(x) < 1e-6 ? 0 : x)); const sw = w[0] + w[1] + w[2]; w = w.map((x) => x / sw);
          const nz = [0, 1, 2].filter((k) => w[k] > 0);
          if (nz.length === 1) return pt(vs[nz[0]], vs[nz[0]], 0);
          if (nz.length === 2) { const [a, b] = nz; return pt(vs[a], vs[b], w[b] / (w[a] + w[b])); }
          return ptIn(vs, w);
        }).filter((x, k, arr) => x !== arr[(k + arr.length - 1) % arr.length]);   // a point twice in a row dropped first (geometry._argmax_pieces: holes)
        for (let k = 1; k < ids.length - 1; k++) if (new Set([ids[0], ids[k], ids[k + 1]]).size === 3) eLayer[p].push(ids[0], ids[k], ids[k + 1]);
      }
    };
    // cut a triangle along heights E (per corner, NaN = none): above it the paint of its highest corner, below the lowest's; each edge uses the mean
    // of its two corners' heights, so neighbours share the cut point (geometry._level_cut)
    const levelCut = (vs, E) => {
      const z = vs.map((v) => P0[v * 3 + 2]), fin = vs.map((v) => E[v] === E[v]), m = vs.filter((v, k) => fin[k]).reduce((p, v) => p + E[v], 0) / Math.max(1, fin.filter(Boolean).length);
      const zv = vs.map((v, k) => (fin[k] ? E[v] : m));
      const hiK = z.indexOf(Math.max(...z)), loK = z.indexOf(Math.min(...z)), top = win[vs[hiK]], low = win[vs[loK]];
      const up = z.map((zz, k) => zz >= zv[k]);
      if (top === low || up.every(Boolean)) { byLayer[top].push(...vs); return; }
      if (!up.some(Boolean)) { byLayer[low].push(...vs); return; }
      const above = [], below = [];
      for (let k = 0; k < 3; k++) {
        const a = k, b = (k + 1) % 3; (up[a] ? above : below).push(pt(vs[a], vs[a], 0));
        if (up[a] !== up[b]) { const ze = (zv[a] + zv[b]) / 2, t = Math.abs(z[b] - z[a]) < 1e-6 ? 0.5 : Math.min(1, Math.max(0, (ze - z[a]) / (z[b] - z[a]))); const q = pt(vs[a], vs[b], t); above.push(q); below.push(q); }
      }
      for (const [L, poly] of [[top, above], [low, below]]) for (let k = 1; k < poly.length - 1; k++) if (new Set([poly[0], poly[k], poly[k + 1]]).size === 3) eLayer[L].push(poly[0], poly[k], poly[k + 1]);
    };
    const win2 = new Uint8Array(rows * cols);          // the winners by the new scores (Level paint edge corners keep theirs), the same as the cutting
    for (let v = 0; v < rows * cols; v++) { let b = 0, bw = -Infinity; for (let l = 0; l < 8; l++) if (S2[v * 8 + l] > bw) { bw = S2[v * 8 + l]; b = l; } win2[v] = b; }
    const tri = (va, vb, vc) => {
      if (win2[va] === win2[vb] && win2[vb] === win2[vc]) { byLayer[win2[va]].push(va, vb, vc); return; }
      argmaxPieces([va, vb, vc]); return;
      const corners = [va, vb, vc], P = mesh.geometry.attributes.position.array;
      const ux = P[vb * 3] - P[va * 3], uy = P[vb * 3 + 1] - P[va * 3 + 1], uz = P[vb * 3 + 2] - P[va * 3 + 2], wx = P[vc * 3] - P[va * 3], wy = P[vc * 3 + 1] - P[va * 3 + 1], wz = P[vc * 3 + 2] - P[va * 3 + 2];
      const nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx, steep = Math.abs(nz) < 0.6 * Math.hypot(nx, ny, nz);     // a wall (S85)
      const zc = [P[va * 3 + 2], P[vb * 3 + 2], P[vc * 3 + 2]];
      for (const [L, pts] of splitTriangle([sc(va), sc(vb), sc(vc)])) {
        const ids = pts.map(([a, b, t]) => { if (steep && a !== b && t > 0 && t < 1) t = zc[a] <= zc[b] ? 0 : 1; return pt(corners[a], corners[b], t); });   // a wall: its border slides to the foot (S85)
        if (new Set(ids).size === 3) eLayer[L].push(...ids);
      }
    };
    for (let i = 0; i < rows - 1; i++) for (let j = 0; j < cols - 1; j++) {
      if (T.holes[(i0 + i) * n + (j0 + j)]) continue;
      const a = i * cols + j, b = a + 1, c = a + cols, d = c + 1;
      if (altCut(T.h, n, i0 + i, j0 + j)) { tri(a, c, d); tri(a, d, b); } else { tri(a, c, b); tri(b, c, d); }     // the cut that follows the slope (cliffline.altCut, like the build)
    }
    const idx = []; mesh.geometry.clearGroups();
    byLayer.forEach((L, l) => { if (L.length) { mesh.geometry.addGroup(idx.length, L.length, l); idx.push(...L); } });
    mesh.geometry.setIndex(idx);
    // the border pieces
    let e = mesh.userData.edge;
    if (!e) { e = new THREE.Mesh(new THREE.BufferGeometry(), mesh.material); e.userData = { kind: 'terrain', edgeOf: mesh }; mesh.userData.edge = e; this.group.add(e); this.vp.pickables.push(e); }
    const nv = recs.length / 6, g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(nv * 3), 3)); g.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(nv * 3), 3));
    g.setAttribute('color', new THREE.BufferAttribute(new Float32Array(nv * 3), 3)); g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(nv * 2), 2));
    const eidx = []; eLayer.forEach((L, l) => { if (L.length) { g.addGroup(eidx.length, L.length, l); eidx.push(...L); } }); g.setIndex(eidx);
    e.geometry.dispose(); e.geometry = g; e.userData.recs = recs; e.material = mesh.material;
    this._fillEdge(mesh);
  }
  // the Nintendo blend (groundblend): triangles grouped by their two strongest paints (one paint where the second has under 2 % at every corner),
  // each group a pair material mixing the two by the blurred weights - nothing cut, no border pieces
  _blendMat(a, b) {
    const L = this.layerMats || [];
    if (!this.blendMats || this.blendMats.base !== L) { this.blendMats = L.slice(); this.blendMats.base = L; this.blendKeys = new Map(); for (let l = 0; l < 8; l++) this.blendKeys.set(l + ':-1', l); }
    if (b < 0 || !L[a] || !L[b] || !L[a].map || !L[b].map) return a;
    const key = Math.min(a, b) + ':' + Math.max(a, b);
    let k = this.blendKeys.get(key);
    if (k === undefined) { const la = Math.min(a, b), lb = Math.max(a, b); k = this.blendMats.length; this.blendMats.push(pairMaterial(L[la], L[lb].map, la, lb)); this.blendKeys.set(key, k); }
    return k;
  }
  _indexBlend(mesh) {
    const T = this.T, { i0, j0, rows, cols } = mesh.userData, n = T.n;
    if (!T.blendW || T.blendW.length !== n * n * 8) { blendWeights(T); T.blendShown = null; }
    if (!T.blendShown || T.blendShown.length !== n * n * 8) shownWeights(T);
    const geo = mesh.geometry, nv = rows * cols;
    if (!geo.attributes.gw0) { geo.setAttribute('gw0', new THREE.BufferAttribute(new Float32Array(nv * 4), 4)); geo.setAttribute('gw1', new THREE.BufferAttribute(new Float32Array(nv * 4), 4)); }
    const g0 = geo.attributes.gw0.array, g1 = geo.attributes.gw1.array;
    for (let v = 0; v < nv; v++) { const o = ((i0 + Math.floor(v / cols)) * n + j0 + v % cols) * 8; for (let l = 0; l < 4; l++) { g0[v * 4 + l] = T.blendShown[o + l]; g1[v * 4 + l] = T.blendShown[o + 4 + l]; } }   // what every point shows
    geo.attributes.gw0.needsUpdate = true; geo.attributes.gw1.needsUpdate = true;
    const groups = new Map();
    const gid = (v) => (i0 + Math.floor(v / cols)) * n + j0 + v % cols;
    const tri = (va, vb, vc) => {
      const [a, b] = facePair(T, gid(va), gid(vb), gid(vc));
      const k = this._blendMat(a, b); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(va, vb, vc);
    };
    for (let i = 0; i < rows - 1; i++) for (let j = 0; j < cols - 1; j++) {
      if (T.holes[(i0 + i) * n + (j0 + j)]) continue;
      const a = i * cols + j, b = a + 1, c = a + cols, d = c + 1;
      if (altCut(T.h, n, i0 + i, j0 + j)) { tri(a, c, d); tri(a, d, b); } else { tri(a, c, b); tri(b, c, d); }
    }
    const idx = []; geo.clearGroups();
    for (const [k, L] of groups) { geo.addGroup(idx.length, L.length, k); idx.push(...L); }
    geo.setIndex(idx);
    const e = mesh.userData.edge;
    if (e) { e.geometry.dispose(); e.geometry = new THREE.BufferGeometry(); e.userData.recs = null; }
    if (this.blendMats && mesh.material !== this.material) mesh.material = this.blendMats;
  }
  _fillEdge(mesh) {
    const e = mesh.userData.edge; if (!e || !e.userData.recs) return;
    const R = e.userData.recs, A = mesh.geometry.attributes, G = e.geometry.attributes;
    for (const [name, w] of [['position', 3], ['normal', 3], ['color', 3], ['uv', 2]]) {
      const src = A[name].array, dst = G[name].array;
      for (let k = 0; k < R.length / 6; k++) { const a = R[k * 6], b = R[k * 6 + 1], c = R[k * 6 + 2], wa = R[k * 6 + 3], wb = R[k * 6 + 4], wc = R[k * 6 + 5]; for (let q = 0; q < w; q++) dst[k * w + q] = src[a * w + q] * wa + src[b * w + q] * wb + src[c * w + q] * wc; }
      G[name].needsUpdate = true;
    }
    e.geometry.computeBoundingSphere(); e.geometry.computeBoundingBox();
  }

  _color(i, j, out, o, gx, gy) {
    const T = this.T, n = T.n, id = i * n + j;
    const mode = S.overlay;
    let r, g, b;
    if (mode === 'slope') {
      const s = Math.atan(Math.hypot(gx, gy)) * 57.2958;       // degrees
      const t = clamp(s / 60, 0, 1);
      r = t < 0.5 ? t * 2 : 1; g = t < 0.5 ? 1 : 1 - (t - 0.5) * 2; b = 0.15;
    } else if (mode === 'walk' && S.analysis && S.analysis.cls.length === n * n) {
      [r, g, b] = T.nonav && T.nonav[id] ? [0.88, 0.22, 0.22] : hex(WALK_COLORS[S.analysis.cls[id]] || '#ffffff');
    } else if (mode === 'collision') {
      // ground (green) vs wall (red) collision pieces as the exporter splits them, holes show as no collision (black)
      const s = Math.atan(Math.hypot(gx, gy)) * 57.2958;
      if (T.holes[id]) { r = g = b = 0.05; } else if (s >= 55) { r = 0.9; g = 0.25; b = 0.2; } else { r = 0.25; g = 0.75; b = 0.35; }
    } else if (mode === 'nav') {
      // approximate navmesh: walkable cells shaded blue with the 100 cm grid of the runtime navmesh tiles hinted
      const ok = S.analysis && S.analysis.cls.length === n * n ? S.analysis.cls[id] === 0 : Math.atan(Math.hypot(gx, gy)) * 57.2958 < 45;
      const grid = (Math.round(i * T.cell / 100) + Math.round(j * T.cell / 100)) % 2;
      if (T.nonav && T.nonav[id]) { r = 0.88; g = 0.22 + grid * 0.05; b = 0.22; }       // the No navmesh paint (user 2026-10-27: paint it in this view)
      else if (ok) { r = 0.2; g = 0.45 + grid * 0.05; b = 0.85; } else { r = g = b = 0.12; }
    } else if (mode === 'lod') {
      // LOD rings by chunk distance from the player start (LOD0 near ... LOD3 far); chunk = 128 cells
      const st = (S.project.entities || []).find((e) => e.marker === 'player_start');
      const sx = st ? (st.pos[0] - T.origin[0]) / T.cell : n / 2, sy = st ? (st.pos[1] - T.origin[1]) / T.cell : n / 2;
      const d = Math.max(Math.abs(Math.floor(j / 128) - Math.floor(sx / 128)), Math.abs(Math.floor(i / 128) - Math.floor(sy / 128)));
      [r, g, b] = hex(['#3fbf4a', '#b7d93a', '#e0a02d', '#d9503f'][Math.min(3, d)]);
      if (i % 128 === 0 || j % 128 === 0) { r = g = b = 1; }
    } else if (mode === 'tags') {
      [r, g, b] = hex(TAG_COLORS[T.tags[id]] || '#777');
    } else if (mode === 'height') {
      const t = clamp((T.h[id] - (S.project.terrain.zmin ?? -2000)) / ((S.project.terrain.zmax ?? 6000) - (S.project.terrain.zmin ?? -2000)), 0, 1);
      r = clamp(t * 2, 0, 1); g = clamp(1 - Math.abs(t - 0.5) * 2, 0, 1) * 0.9; b = clamp(1 - t * 2, 0, 1);
    } else {
      // material: blend of the splat layers, tinted blue on water cells
      const s0 = T.splat[0], s1 = T.splat[1], o4 = id * 4;
      let tw = 0; r = g = b = 0;
      for (let l = 0; l < 8; l++) {
        const w = (l < 4 ? s0[o4 + l] : s1[o4 + l - 4]) / 255;
        if (w > 0 && this.layerRGB[l]) { r += this.layerRGB[l][0] * w; g += this.layerRGB[l][1] * w; b += this.layerRGB[l][2] * w; tw += w; }
      }
      if (tw > 0) { r /= tw; g /= tw; b /= tw; } else { r = g = b = 0.5; }
      if (T.water[id]) { r = r * 0.3 + 0.1; g = g * 0.4 + 0.25; b = b * 0.4 + 0.55; }
      if (T.nonav && T.nonav[id]) { r = r * 0.45 + 0.5; g = g * 0.45; b = b * 0.45; }      // No navmesh paint: red
      if (T.edgez && T.edgez[id] === T.edgez[id]) { r = r * 0.5; g = g * 0.5 + 0.4; b = b * 0.5 + 0.45; }      // Level paint edge: cyan
    }
    out[o] = r; out[o + 1] = g; out[o + 2] = b;
  }

  // update after an edit of cells [i0..i1] x [j0..j1] (inclusive). withIndex = holes changed
  updateRect(i0, i1, j0, j1, withIndex = false) {
    const cc = this.cc;
    // the cliff lines there follow the new ground - only when heights changed: paint and holes leave them (user 2026-10-30: painting moved shapes metres away)
    if (this.T && this.T.aox && !withIndex) autoCliffs(this.T, i0, i1, j0, j1);
    if (!withIndex) this._uvAsk(this.T && this.T.n > 700 ? 3000 : 600);      // the seamless texture follows the new shape once the changes pause (a 1025 map takes the backend ~25 s: ask less often)
    if (!withIndex) {
      // new heights change the triangles too (each cell's cut follows the slope, cliffline.altCut; the paint borders on walls go by height): once
      // the changes pause for 250 ms the touched area gets its triangles again (every dab would be too slow) - strokes, shapes, undo / redo alike
      const p = this._pend; this._pend = p ? [Math.min(p[0], i0), Math.max(p[1], i1), Math.min(p[2], j0), Math.max(p[3], j1)] : [i0, i1, j0, j1];
      clearTimeout(this._pendT);
      this._pendT = setTimeout(() => { const q = this._pend; this._pend = null; if (q && this.T) this.updateRect(q[0], q[1], q[2], q[3], true); }, 250);
    }
    if (withIndex && groundBlend().on && this.T) { const r = Math.ceil(4 * groundBlend().width * 100 / 2.56 / this.T.cell); i0 -= r; i1 += r; j0 -= r; j1 += r; blendWeights(this.T, i0, i1, j0, j1); if (this.T.blendShown) shownWeights(this.T, i0 - 1, i1 + 1, j0 - 1, j1 + 1); }   // the blend's blur reaches further
    if (withIndex) { const m = 2 * Math.round(edgeSettings().blur * 100 / this.T.cell / 2) + 1; i0 -= m; i1 += m; j0 -= m; j1 += m; }      // the blur reaches the next chunk
    const ci0 = Math.max(0, Math.floor((i0 - 1) / cc)), ci1 = Math.floor((i1 + 1) / cc);
    const cj0 = Math.max(0, Math.floor((j0 - 1) / cc)), cj1 = Math.floor((j1 + 1) / cc);
    for (let ci = ci0; ci <= ci1; ci++) for (let cj = cj0; cj <= cj1; cj++) {
      const m = this.chunks.get(ci + ',' + cj); if (m) this._fill(m, withIndex);
    }
  }
  // the seamless texture coordinates (backend terrainuv.unwrap, POST /api/terrain-uv) for the heights and sideways moves as they are now; one request
  // at a time, asked again when the ground changed meanwhile; until the answer comes the touched points keep their old coordinates
  _uvAsk(delay) {
    clearTimeout(this._uvT);
    if (!seamlessUV() || !this.T) return;
    this._uvT = setTimeout(() => this._uvSend(), delay);
  }
  async _uvSend() {
    const T = this.T; if (!T || !seamlessUV()) return;
    if (this._uvBusy) { this._uvAgain = true; return; }
    this._uvBusy = true; this._uvAgain = false;
    const n = T.n, nn = n * n, buf = new ArrayBuffer(16 + 12 * nn), dv = new DataView(buf);
    dv.setInt32(0, n, true); dv.setFloat32(4, T.cell, true); dv.setFloat32(8, T.origin[0], true); dv.setFloat32(12, T.origin[1], true);
    const H = new Float32Array(buf, 16, nn), X = new Float32Array(buf, 16 + 4 * nn, nn), Y = new Float32Array(buf, 16 + 8 * nn, nn);
    if (!T.aox || T.aox.length !== nn) autoCliffs(T);
    H.set(T.h);
    for (let id = 0; id < nn; id++) { const ox = T.offx ? T.offx[id] : 0, oy = T.offy ? T.offy[id] : 0, own = ox || oy; X[id] = own ? ox : T.aox[id]; Y[id] = own ? oy : T.aoy[id]; }
    try {
      const r = await fetch('/api/terrain-uv', { method: 'POST', headers: { 'content-type': 'application/octet-stream' }, body: buf });
      if (r.ok && this.T === T && T.n === n) {
        const a = new Float32Array(await r.arrayBuffer());
        if (a.length === 2 * nn) { T.uvU = a.slice(0, nn); T.uvV = a.slice(nn); for (const m of this.chunks.values()) this._fillUV(m); }
      }
    } catch (e) { /* backend busy or gone: the old coordinates stay */ }
    this._uvBusy = false;
    if (this._uvAgain) this._uvAsk(50);
  }
  _fillUV(mesh) {
    const T = this.T, { i0, j0, i1, j1 } = mesh.userData, n = T.n, cm = +(((S.project.settings || {}).terrainUV || {}).cm) || 1000;
    if (!T.uvU || T.uvU.length !== n * n) return;
    const uv = mesh.geometry.attributes.uv.array; let k = 0;
    for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++, k++) { uv[k * 2] = T.uvU[i * n + j] / cm; uv[k * 2 + 1] = T.uvV[i * n + j] / cm; }
    mesh.geometry.attributes.uv.needsUpdate = true;
    this._fillEdge(mesh);
  }
  // the texture mapping changed (Terrain > texture on slopes): the view's shaders and every point's coordinates again
  remap() {
    for (const mt of [...(this.layerMats || []), ...(this.blendMats || [])]) mt.needsUpdate = true;
    if (!seamlessUV()) { if (this.T) { this.T.uvU = null; this.T.uvV = null; } this.recolorAll(); this._applyLook(); return; }
    this._applyLook(); this._uvAsk(0);
  }
  recolorAll() { for (const m of this.chunks.values()) this._fill(m, false); }
  reindexAll() { for (const m of this.chunks.values()) this._fill(m, true); }      // after the edge settings change (S82)
  // S70 (user 2026-10-22: "make it so the editor loads all the textures so you can see it"): in the normal view the ground wears the game
  // textures of its layers' game materials; the overlays (slope, walk, height ...) keep the colour shading
  async _loadLayerTextures() {
    const layers = S.project.layers || [];
    const want = layers.map((l) => l.gameMaterial || null);
    // the key goes with the textures: a map without game materials left the old key, and the next textured map with the same layers trusted it
    // and stayed in plain colours (user 2026-10-30, the Allotment after its Serene Shores map)
    if (!want.some(Boolean)) { this.layerMats = []; this._layerKey = null; this._applyLook(); return; }
    const key = want.join('|'); if (this._layerKey === key) { this._applyLook(); return; }
    this._layerKey = key;
    const mats = await Promise.all(want.map(async (m, l) => {
      const fallback = creaseShaded(new THREE.MeshStandardMaterial({ color: new THREE.Color(...(this.layerRGB[l] || [0.5, 0.5, 0.5])), roughness: 0.95 }));
      if (!m) return fallback;
      try {
        const r = await fetch('/api/material-tex?mat=' + encodeURIComponent(m)).then((x) => x.json());
        if (!r.tex) return fallback;
        const t = new THREE.TextureLoader().load('/api/model-tex/' + encodeURIComponent(r.tex) + '.png');
        t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
        return boxMapped(new THREE.MeshStandardMaterial({ map: t, roughness: 0.9 }));
      } catch (e) { return fallback; }
    }));
    if (this._layerKey !== key) return;
    this.layerMats = mats; this._applyLook();
  }
  _applyLook() {
    const tuv = (S.project && S.project.settings && S.project.settings.terrainUV) || {};
    for (const mt of this.layerMats || []) { const sh = mt.userData && mt.userData.shader; if (sh) { sh.uniforms.uGdCm.value = +tuv.cm || 1000; sh.uniforms.uGdBox.value = tuv.box === false || seamlessUV() ? 0 : 1; } }
    const game = this.layerMats.length && (!S.overlay || S.overlay === 'material') && !this.wire;
    const bl = groundBlend().on;
    if (bl && game) this._blendMat(0, -1);                                  // the pair list for these layer materials
    for (const m of this.chunks.values()) { m.material = game ? (bl ? this.blendMats : this.layerMats) : this.material; if (m.userData.edge) m.userData.edge.material = m.material; }
    if (bl && game && this._blendFor !== this.layerMats) { this._blendFor = this.layerMats; this.reindexAll(); }    // new layer materials: the groups again
  }
  setWire(w) { this.wire = w; this.material.wireframe = w; this._applyLook && this._applyLook(); }

  // ---- queries --------------------------------------------------------------------------------------------
  cellAt(ux, uy) { const T = this.T; return [(uy - T.origin[1]) / T.cell, (ux - T.origin[0]) / T.cell]; }   // fractional [i, j]
  heightAt(ux, uy) {
    const T = this.T; if (!T) return 0;
    const [fi, fj] = this.cellAt(ux, uy);
    const i = clamp(Math.floor(fi), 0, T.n - 2), j = clamp(Math.floor(fj), 0, T.n - 2);
    const ti = clamp(fi - i, 0, 1), tj = clamp(fj - j, 0, 1), n = T.n, h = T.h;
    return h[i * n + j] * (1 - ti) * (1 - tj) + h[i * n + j + 1] * (1 - ti) * tj + h[(i + 1) * n + j] * ti * (1 - tj) + h[(i + 1) * n + j + 1] * ti * tj;
  }
  center() { const T = this.T; return [T.origin[0] + (T.n - 1) * T.cell / 2, T.origin[1] + (T.n - 1) * T.cell / 2]; }
  bbox() {
    const T = this.T; return new THREE.Box3(new THREE.Vector3(T.origin[0], -(T.origin[1] + (T.n - 1) * T.cell), T.h.reduce((a, b) => Math.min(a, b), 1e9)),
      new THREE.Vector3(T.origin[0] + (T.n - 1) * T.cell, -T.origin[1], T.h.reduce((a, b) => Math.max(a, b), -1e9)));
  }
  drawBounds() {
    if (this.boundsLine) { this.vp.helpers.remove(this.boundsLine); this.boundsLine.geometry.dispose(); }
    const T = this.T; if (!T) return;
    const x0 = T.origin[0], x1 = x0 + (T.n - 1) * T.cell, y0 = -T.origin[1], y1 = y0 - (T.n - 1) * T.cell;
    const zmax = (S.project.terrain.zmax ?? 6000);
    const pts = [[x0, y0, 0], [x1, y0, 0], [x1, y1, 0], [x0, y1, 0], [x0, y0, 0], [x0, y0, zmax], [x1, y0, zmax], [x1, y1, zmax], [x0, y1, zmax], [x0, y0, zmax]]
      .map((p) => new THREE.Vector3(...p));
    this.boundsLine = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: '#ffffff', transparent: true, opacity: 0.35 }));
    this.vp.helpers.add(this.boundsLine);
  }
}
