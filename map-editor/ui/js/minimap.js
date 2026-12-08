import * as THREE from 'three';
// Top-down mini-map (hill-shaded height + entities + camera); click to jump the camera
import { S, on, entityById } from './state.js';
import { CAT_STYLE } from './entities.js';
import { WALK_COLORS } from './terrainview.js';

// the entrance and the exits, drawn as labelled circles (S = start / base, E = cave exit, N = hole to the next floor)
const KEY = [[/\/G(Pod|PodCampCave\w*)\./, 'S', '#2e9d4f'], [/\/GDungeonExit\./, 'E', '#d9534f'], [/\/GDownPortal\./, 'N', '#3b78c9'], [/\/GExtraCavePortal\./, 'N', '#3b78c9']];
const KEY_START = [null, 'S', '#2e9d4f'];
export class Minimap {
  constructor(canvas, vp, tv) {
    this.c = canvas; this.ctx = canvas.getContext('2d'); this.vp = vp; this.tv = tv; this.bg = document.createElement('canvas'); this.bg.width = canvas.width; this.bg.height = canvas.height;
    this.stale = true; this.last = 0;
    const jump = (e) => {
      const F = this.frame();
      if (!F || e.buttons !== 1) return;
      const r = canvas.getBoundingClientRect();
      const fx = (e.clientX - r.left) / r.width, fy = (e.clientY - r.top) / r.height;
      const x = F.x0 + fx * F.w, y = F.y0 + fy * F.h;
      const t = vp.controls.target; const dx = x - t.x, dy = -y - t.y;
      vp.camera.position.x += dx; vp.camera.position.y += dy; t.x += dx; t.y += dy;
    };
    // a click (no drag) puts the camera down near the ground there (user 2026-10-19: "when i press on the minimap my camera gets set to the ground")
    let down = null;
    const toGround = (e) => {
      const F = this.frame(); if (!F) return;
      const r = canvas.getBoundingClientRect();
      const x = F.x0 + (e.clientX - r.left) / r.width * F.w, y = F.y0 + (e.clientY - r.top) / r.height * F.h;      // game x, y
      const P = window.P4 && window.P4.C, gz = P && P.ents ? P.ents.groundZ(x, y) : 0, z = isFinite(gz) && gz !== null ? gz : 0;
      vp.setMode('orbit');
      const f = new THREE.Vector3(); vp.camera.getWorldDirection(f); f.z = 0; if (f.lengthSq() < 1e-6) f.set(1, 0, 0); f.normalize();
      vp.controls.target.set(x, -y, z + 60);
      vp.camera.position.set(x - f.x * 800, -y - f.y * 800, z + 420);
      vp.camera.lookAt(vp.controls.target);
    };
    canvas.addEventListener('pointerdown', (e) => { down = { x: e.clientX, y: e.clientY }; });
    canvas.addEventListener('pointermove', (e) => { if (down && Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) { down.moved = true; jump(e); } });
    canvas.addEventListener('pointerup', (e) => { if (down && !down.moved) toGround(e); down = null; });
    canvas.addEventListener('pointerleave', () => { down = null; });
    on('overlay', () => (this.stale = true)); on('project-opened', () => { this.stale = true; this.loadRadar(); }); on('dirty', (w) => { if (w === 'height' || w === 'splat') this.stale = true; });
    on('analysis', () => (this.stale = true));
    vp.onFrame.push(() => this.draw());
  }
  // a game map: the game's own radar map (DT_UIRadarTextureParameter: a CaptureSize square around PositionOffset; picture across = world Y, down = -world X)
  async loadRadar() {
    this.radar = null;
    const id = S.project && S.project.baseMap;
    if (!id) return;
    const ri = await fetch('/api/radar-info?level=' + encodeURIComponent(id.split('/').pop())).then((r) => r.json()).catch(() => null);
    if (!ri || !ri.size || (S.project && S.project.baseMap) !== id) return;
    const img = new Image();
    img.onload = () => { if ((S.project && S.project.baseMap) === id) this.radar = { ...ri, img }; };
    img.src = '/api/map-pic/' + encodeURIComponent(ri.level) + '.jpg?kind=radar';
  }
  // the world square the minimap shows: the radar square on a game map, else the own terrain
  frame() {
    const st = S.project && S.project.settings;
    if (st && st.caveBuilder) {               // Cave builder (2026-11-17): no map edge - the overview frames the tiles, the base and the exits (+ 10 m)
      const pts = S.project.entities.filter((e) => e.pos && (e.kind === 'module' || KEY.some(([re]) => re.test(e.cls || '')) || e.marker === 'player_start')).map((e) => e.pos);
      if (!pts.length) return { x0: -2000, y0: -2000, w: 4000, h: 4000 };
      const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]), x0 = Math.min(...xs) - 1000, x1 = Math.max(...xs) + 1000, y0 = Math.min(...ys) - 1000, y1 = Math.max(...ys) + 1000;
      const sz = Math.max(x1 - x0, y1 - y0, 3000), cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      return { x0: cx - sz / 2, y0: cy - sz / 2, w: sz, h: sz };
    }
    if (this.radar) { const R = this.radar; return { x0: R.off[0] - R.size / 2, y0: R.off[1] - R.size / 2, w: R.size, h: R.size }; }
    const T = S.terrain; if (!T) return null;
    return { x0: T.origin[0], y0: T.origin[1], w: (T.n - 1) * T.cell, h: (T.n - 1) * T.cell };
  }
  bake() {
    const T = S.terrain; if (!T) return;
    const W = this.bg.width, H = this.bg.height, g = this.bg.getContext('2d'), img = g.createImageData(W, H);
    let lo = 1e9, hi = -1e9; for (let i = 0; i < T.h.length; i += 7) { lo = Math.min(lo, T.h[i]); hi = Math.max(hi, T.h[i]); }
    const n = T.n, sx = (n - 1) / W, sy = (n - 1) / H;
    const walk = S.overlay === 'walk' && S.analysis && S.analysis.cls.length === n * n;
    const hexc = (s) => [parseInt(s.slice(1, 3), 16), parseInt(s.slice(3, 5), 16), parseInt(s.slice(5, 7), 16)];
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const i = Math.min(n - 2, Math.floor(y * sy)), j = Math.min(n - 2, Math.floor(x * sx)), id = i * n + j, z = T.h[id];
      const t = (z - lo) / Math.max(hi - lo, 1);
      const shade = 0.75 + 0.25 * Math.max(-1, Math.min(1, (T.h[id] - T.h[id + n + 1]) / (T.cell * 1.2)));
      let r = 60 + t * 140, gg = 110 + t * 90, b = 70 + t * 50;
      if (T.water[id]) { r = 50; gg = 110; b = 190; }
      if (walk) { const c = hexc(WALK_COLORS[S.analysis.cls[id]] || '#ffffff'); r = c[0]; gg = c[1]; b = c[2]; }
      const k = (y * W + x) * 4; img.data[k] = r * shade; img.data[k + 1] = gg * shade; img.data[k + 2] = b * shade; img.data[k + 3] = 255;
    }
    g.putImageData(img, 0, 0); this.stale = false;
  }
  draw() {
    const now = performance.now(); if (now - this.last < 100) return; this.last = now;
    const T = S.terrain, ctx = this.ctx, W = this.c.width, H = this.c.height;
    ctx.clearRect(0, 0, W, H);
    const F = this.frame();
    if (!F || !S.project) return;
    if (this.radar) {                          // picture pixel (u, v) -> minimap (W - v, u): turned a quarter so it lines up with the dots
      const R = this.radar, iw = R.img.naturalWidth, ih = R.img.naturalHeight;
      ctx.fillStyle = '#1d2228'; ctx.fillRect(0, 0, W, H);
      ctx.save(); ctx.setTransform(0, H / iw, -W / ih, 0, W, 0); ctx.drawImage(R.img, 0, 0); ctx.restore();
    } else if ((S.project.terrain && S.project.terrain.hidden) || (S.project.settings && S.project.settings.caveBuilder)) { ctx.fillStyle = '#1d2228'; ctx.fillRect(0, 0, W, H); }   // game map edit / Cave builder: no own terrain
    else if (T) { if (this.stale) this.bake(); ctx.drawImage(this.bg, 0, 0); }
    const toX = (x) => ((x - F.x0) / F.w) * W, toY = (y) => ((y - F.y0) / F.h) * H;
    // cave tiles: their footprints (turned), the room floors light, corridors a little darker
    for (const e of S.project.entities) {
      const t = e.kind === 'module' && e.props && e.props.tile; if (!t || !(t.W || t.bbox)) continue;
      const a = (e.yaw || 0) * Math.PI / 180, c = Math.cos(a), sn = Math.sin(a);
      const pts = (t.bbox ? [[t.bbox[0], t.bbox[2]], [t.bbox[1], t.bbox[2]], [t.bbox[1], t.bbox[3]], [t.bbox[0], t.bbox[3]]] : [[0, 0], [t.W * 275, 0], [t.W * 275, -t.H * 275], [0, -t.H * 275]]).map(([x, y]) => [toX(e.pos[0] + x * c - y * sn), toY(e.pos[1] + x * sn + y * c)]);
      ctx.fillStyle = t.kind === 'RM' || t.kind === 'RF' ? '#8f7f62' : t.kind === 'RX' ? 'rgba(0,0,0,0)' : '#6f6a5c'; ctx.strokeStyle = '#0008'; ctx.lineWidth = 1;
      ctx.beginPath(); pts.forEach(([x, y], k) => (k ? ctx.lineTo(x, y) : ctx.moveTo(x, y))); ctx.closePath(); ctx.fill(); ctx.stroke();
    }
    for (const e of S.project.entities) {
      if (e.kind === 'module' || (e.props && e.props.tile)) continue;      // tiles drawn above; their decorations are no dots
      ctx.fillStyle = (CAT_STYLE[e.marker ? 'Marker' : e.category] || CAT_STYLE.Other).c; const s = S.selection.includes(e.id) ? 5 : 3; ctx.fillRect(toX(e.pos[0]) - s / 2, toY(e.pos[1]) - s / 2, s, s); }
    // the way in and the ways out stay easy to find: the start / base, the cave exit, the hole to the next floor
    ctx.font = 'bold 10px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    const seen = [];
    for (const e of S.project.entities) {
      const k = e.marker === 'player_start' ? (S.project.entities.some((q) => /\/GPod\./.test(q.cls || '')) ? null : KEY_START) : KEY.find(([re]) => re.test(e.cls || '')); if (!k || !e.pos) continue;
      const x = toX(e.pos[0]), y = toY(e.pos[1]);
      if (seen.some((q) => q[2] === k[1] && Math.hypot(q[0] - x, q[1] - y) < 10)) continue; seen.push([x, y, k[1]]);
      const off = seen.filter((q) => Math.hypot(q[0] - x, q[1] - y) < 16).length - 1;      // the pod and the exit of one base stand on one spot: side by side
      const X = x + off * 15, Y = y;
      ctx.fillStyle = k[2]; ctx.strokeStyle = '#000'; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(X, Y, 7, 0, 7); ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#fff'; ctx.fillText(k[1], X, Y + 0.5);
    }
    const p = this.vp.camera.position, d = new this.vp.camera.position.constructor(); this.vp.camera.getWorldDirection(d);
    const cx = toX(p.x), cy = toY(-p.y);
    ctx.strokeStyle = '#fff'; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(cx, cy, 4, 0, 7); ctx.moveTo(cx, cy); ctx.lineTo(cx + d.x * 22, cy - d.y * 22); ctx.stroke();
    ctx.strokeStyle = '#fff6'; ctx.strokeRect(0.5, 0.5, W - 1, H - 1);
  }
}
