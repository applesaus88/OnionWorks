// 3D viewport: scene, lights, camera modes (orbit / fly / walk), picking, measuring, bookmarks, screenshots.
// Game space is Unreal (X fwd, Y right, Z up, left-handed, cm). The scene is Z-up with Y negated (U2V) so maps look as in the game.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { S, bus, emit, on } from './state.js';
import { clamp } from './util.js';

export const U2V = (x, y, z) => new THREE.Vector3(x, -y, z);
export const V2U = (v) => [v.x, -v.y, v.z];

// a ray hit counts only when the object, all its parents and the material face it hit are visible
export function shown(hit) {
  for (let o = hit.object; o; o = o.parent) if (!o.visible) return false;
  const m = hit.object.material, mat = Array.isArray(m) ? m[hit.face && hit.face.materialIndex != null ? hit.face.materialIndex : 0] : m;
  return !mat || mat.visible !== false;
}
export class Viewport {
  constructor(container) {
    this.el = container;
    try {
      this.renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    } catch (err) {
      // 2026-12-10: no 3D graphics at all (Windows in UTM, broken driver): the window stayed empty with no menus and no reason - say why
      const b = document.createElement('div');
      b.id = 'nogl';
      b.style.cssText = 'position:fixed;left:50%;top:40%;transform:translate(-50%,-50%);max-width:560px;padding:18px 22px;background:#2b2f36;color:#e8eaed;border:1px solid #c96;border-radius:8px;font:15px/1.5 system-ui,sans-serif;z-index:99999';
      b.innerHTML = '<b>The 3D view could not start.</b><br>This computer gives OnionWorks no 3D graphics (WebGL). Update your graphics driver, '
        + 'or in a virtual machine turn on 3D acceleration, then start OnionWorks again.<br><span style="opacity:.7">The details are in the log: OnionWorks menu &gt; Open log folder.</span>';
      document.body.append(b);
      console.error('[3d] the 3D view could not start (WebGL): ' + (err && err.message));
      throw err;
    }
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.el.append(this.renderer.domElement);
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color('#9ec8ff');
    this.scene.fog = new THREE.FogExp2('#c8d8e8', 0.00002);
    this.camera = new THREE.PerspectiveCamera(60, 1, 5, 600000);
    this.camera.up.set(0, 0, 1);
    this.camera.position.set(6000, -6000, 5000);
    this.camera.lookAt(0, 0, 0);
    this.mode = 'orbit';       // orbit | fly | walk | captain | drone
    this.captain = { pos: new THREE.Vector3(), yaw: 0, vz: 0, yawCam: 0, pitchCam: -0.35, proxy: null, limit: 50 };
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.mouseButtons = { LEFT: null, MIDDLE: THREE.MOUSE.PAN, RIGHT: THREE.MOUSE.ROTATE };
    this.controls.enableDamping = false;
    this.controls.zoomSpeed = zoomSpeedSetting();          // View ▸ Zoom speed… (remembered); zooms towards the mouse pointer
    this.controls.zoomToCursor = true;
    this.controls.minDistance = 12;                       // closer than this the wheel moves forward instead (see the wheel listener)
    this.controls.target.set(0, 0, 0);

    this.sun = new THREE.DirectionalLight('#fff2d6', 3);
    this.scene.add(this.sun, this.sun.target);
    this.hemi = new THREE.HemisphereLight('#9ec8ff', '#5a5040', 0.9);
    this.scene.add(this.hemi);
    this.world = new THREE.Group(); this.scene.add(this.world);       // terrain, entities, overlays
    this.helpers = new THREE.Group(); this.scene.add(this.helpers);   // grid, bounds, gizmo helpers
    this.grid = null;
    this.keys = new Set();
    this.raycaster = new THREE.Raycaster();
    this.pointer = new THREE.Vector2();
    this.pickables = [];                         // meshes that picking tests against
    this.bookmarks = {};
    this.measure = { on: false, pts: [], line: null };
    this.refs = [];                              // scale reference models
    this.fps = { t: performance.now(), n: 0, v: 0 };
    this.onFrame = [];

    new ResizeObserver(() => this.resize()).observe(this.el);
    this.resize();
    // stuck WASD (user 2026-10-20: "sometimes WASD gets stuck and I can't move"): a lost keyup leaves a key 'held' - a held Ctrl / ⌘ blocks moving, a held S
    // cancels W. So: modifiers are checked against every key / mouse event (they carry the real state), a letter that stops repeating is let go after
    // 2.5 s (a held key repeats its keydown many times a second), and a changed field gives the keyboard back
    this.keyTime = new Map();
    const MODS = { ctrlKey: ['ControlLeft', 'ControlRight'], metaKey: ['MetaLeft', 'MetaRight'], shiftKey: ['ShiftLeft', 'ShiftRight'], altKey: ['AltLeft', 'AltRight'] };
    const syncMods = (e) => { for (const [flag, codes] of Object.entries(MODS)) if (!e[flag]) for (const c of codes) this.keys.delete(c); };
    addEventListener('pointermove', syncMods, true); addEventListener('pointerdown', syncMods, true);
    addEventListener('keydown', (e) => { if (e.repeat) this.repeats = true; this.keys.add(e.code); this.keyTime.set(e.code, performance.now()); syncMods(e); if (e.shiftKey && !this.keys.has('ShiftRight')) this.keys.add('ShiftLeft'); });
    document.addEventListener('change', (e) => { const t = e.target; if (t && t.matches && t.matches('select, input[type=number], input[type=range], input[type=checkbox], input[type=color]')) t.blur(); }, true);
    // macOS sends no keyup for other keys while ⌘ is held, and none at all when the window loses focus: forget everything then,
    // otherwise a 'stuck' ⌘ / letter blocks WASD until a restart
    addEventListener('keyup', (e) => { this.keys.delete(e.code); syncMods(e); if (e.key === 'Meta' || e.key === 'Control') this.keys.clear(); });
    addEventListener('blur', () => this.keys.clear());
    document.addEventListener('visibilitychange', () => this.keys.clear());
    // clicking the 3D view takes the keyboard away from a search box / field, so WASD works right away
    this.renderer.domElement.addEventListener('pointerdown', () => { const a = document.activeElement; if (a && a.matches && a.matches('input,textarea,select')) a.blur(); }, true);
    // zooming in close keeps going: near the pivot the camera and the pivot move forward together (down to the Captain's eye level and closer)
    this.renderer.domElement.addEventListener('wheel', (e) => {
      if (this.mode !== 'orbit' || e.deltaY >= 0) return;
      const d = this.camera.position.distanceTo(this.controls.target);
      if (d > 140) return;
      const f = new THREE.Vector3(); this.camera.getWorldDirection(f);
      const step = Math.min(Math.abs(e.deltaY), 120) / 100 * Math.max(6, d * 0.35) * (this.controls.zoomSpeed / 3.5);
      this.camera.position.addScaledVector(f, step); this.controls.target.addScaledVector(f, step);
    }, { passive: true });
    this.renderer.domElement.addEventListener('contextmenu', (e) => e.preventDefault());
    this.renderer.domElement.addEventListener('pointerdown', (e) => this._pd(e));
    addEventListener('pointerup', () => { this.looking = false; if (document.pointerLockElement) document.exitPointerLock(); });
    addEventListener('mousemove', (e) => { if (this.looking && this.mode !== 'orbit') this._look(e.movementX, e.movementY); });
    this.yaw = 0; this.pitch = 0;
    this._loop = this._loop.bind(this);
    requestAnimationFrame(this._loop);
    on('lighting', () => this.applyLighting());
  }

  resize() {
    const w = this.el.clientWidth, h = this.el.clientHeight;
    this.renderer.setSize(w, h);
    this.camera.aspect = w / Math.max(h, 1);
    this.camera.updateProjectionMatrix();
  }

  // ---- lighting / sky / fog from project.lighting ------------------------------------------------
  applyLighting() {
    const L = S.project?.lighting; if (!L) return;
    const yaw = THREE.MathUtils.degToRad(L.sunYaw), pit = THREE.MathUtils.degToRad(-L.sunPitch);
    const d = new THREE.Vector3(Math.cos(pit) * Math.cos(yaw), -Math.cos(pit) * Math.sin(yaw), Math.sin(pit));
    const night = L.time === 'night';
    this.sun.position.copy(d.multiplyScalar(60000));
    this.sun.color.set(night ? '#7f98ff' : L.sunColor);
    this.sun.intensity = night ? 0.5 : L.sunIntensity;
    this.hemi.intensity = (night ? 0.35 : 0.9) * (0.5 + L.ambient);
    this.hemi.color.set(night ? '#1a2a55' : L.skyColor);
    this.scene.background.set(night ? '#0b1030' : L.skyColor);
    this.scene.fog.color.set(night ? '#101838' : L.fogColor);
    this.scene.fog.density = L.fogDensity;
  }

  // ---- picking ---------------------------------------------------------------------------------------------
  setPointer(e) {
    const r = this.renderer.domElement.getBoundingClientRect();
    this.pointer.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  }
  pick(e, objects = this.pickables) {
    this.setPointer(e);
    this.raycaster.setFromCamera(this.pointer, this.camera);
    const hits = this.raycaster.intersectObjects(objects, true);
    return hits.find((h) => shown(h) && !(this.clipZ != null && h.point.z > this.clipZ)) || null;          // three.js also hits hidden things: skip them (a hidden camera wall in front of an enemy took the click); W1 and what 'hide above' cuts away
  }
  ray(e) { this.setPointer(e); this.raycaster.setFromCamera(this.pointer, this.camera); return this.raycaster.ray; }

  // ---- camera modes --------------------------------------------------------------------------------------
  setMode(mode) {
    if (mode === this.mode) return;
    const prev = this.mode;
    this.mode = mode;
    this.controls.enabled = mode === 'orbit';
    if (mode !== 'orbit') {
      const d = new THREE.Vector3(); this.camera.getWorldDirection(d);
      this.yaw = Math.atan2(d.y, d.x); this.pitch = Math.asin(clamp(d.z, -1, 1));
    } else {
      const d = new THREE.Vector3(); this.camera.getWorldDirection(d);
      this.controls.target.copy(this.camera.position).addScaledVector(d, 3000);
    }
    if (mode === 'drone') { this.pitch = -0.6; this.droneH = this.droneH ?? 700; this._applyLook(); }
    emit('camera-mode', mode);
  }
  _pd(e) {
    if (this.mode !== 'orbit' && e.button === 2) {
      this.looking = true;
      this.renderer.domElement.requestPointerLock?.();
    }
    if (e.button === 0 && e.altKey && this.mode === 'orbit') {
      // Maya style alt+LMB orbit
      this.controls.mouseButtons.LEFT = THREE.MOUSE.ROTATE;
      const up = () => { this.controls.mouseButtons.LEFT = null; removeEventListener('pointerup', up); };
      addEventListener('pointerup', up);
    }
  }
  _look(dx, dy) {
    this.yaw -= dx * 0.0025; this.pitch = clamp(this.pitch - dy * 0.0025, -1.5, 1.5);
    this._applyLook();
  }
  _applyLook() {
    const c = Math.cos(this.pitch);
    const d = new THREE.Vector3(c * Math.cos(this.yaw), c * Math.sin(this.yaw), Math.sin(this.pitch));
    this.camera.lookAt(this.camera.position.clone().add(d));
  }
  heightAtView(x, y) { return this.terrainHeightAt ? this.terrainHeightAt(x, -y) : 0; }

  _move(dt) {
    const k = this.keys;
    if (k.size && this.repeats) {                          // a letter whose keyup was lost (only once held keys are seen repeating on this Mac): no repeat for 2.5 s = not held any more (modifiers are synced instead)
      const now = performance.now();
      for (const c of [...k]) if (!/^(Shift|Control|Meta|Alt)/.test(c) && now - (this.keyTime.get(c) || 0) > 2500) k.delete(c);
    }
    if (this.mode === 'orbit') {
      // WASD pans the orbit target on the ground plane when nothing is typed
      if (!k.size || document.activeElement?.matches('input,textarea,select')) return;
      // close up (zoomed in to the Captain's eye level the pivot is ~1 m away) it still moves at a good pace: at least 8 m/s, Shift x3
      // (user 2026-10-19: "WASD and mouse movement are so slow again" - the old floor was 1.6 m/s)
      const sp = (k.has('ShiftLeft') || k.has('ShiftRight') ? 3 : 1) * Math.max(800, this.camera.position.distanceTo(this.controls.target) * 0.9) * dt;
      const f = new THREE.Vector3(); this.camera.getWorldDirection(f); f.z = 0; f.normalize();
      const r = new THREE.Vector3().crossVectors(f, new THREE.Vector3(0, 0, 1)).normalize();
      const mv = new THREE.Vector3();
      if (k.has('KeyW')) mv.add(f); if (k.has('KeyS')) mv.sub(f); if (k.has('KeyD')) mv.add(r); if (k.has('KeyA')) mv.sub(r);
      if (k.has('KeyE')) mv.z += 1; if (k.has('KeyQ')) mv.z -= 1;
      if (mv.lengthSq() && !(k.has('ControlLeft') || k.has('MetaLeft'))) { mv.normalize().multiplyScalar(sp); this.camera.position.add(mv); this.controls.target.add(mv); }
      return;
    }
    if (document.activeElement?.matches('input,textarea,select')) return;
    if (this.mode === 'captain') return this._captainMove(dt);
    if (this.mode === 'drone') return this._droneMove(dt);
    const base = this.mode === 'walk' ? 450 : 4000;
    const sp = base * (k.has('ShiftLeft') ? 3 : 1) * dt;
    const f = new THREE.Vector3(); this.camera.getWorldDirection(f);
    if (this.mode === 'walk') { f.z = 0; f.normalize(); }
    const r = new THREE.Vector3().crossVectors(f, new THREE.Vector3(0, 0, 1)).normalize();
    const mv = new THREE.Vector3();
    if (k.has('KeyW')) mv.add(f); if (k.has('KeyS')) mv.sub(f); if (k.has('KeyD')) mv.add(r); if (k.has('KeyA')) mv.sub(r);
    if (this.mode === 'fly') { if (k.has('KeyE')) mv.z += 1; if (k.has('KeyQ')) mv.z -= 1; }
    if (mv.lengthSq()) this.camera.position.addScaledVector(mv.normalize(), sp);
    if (this.mode === 'walk') {
      const eye = 130;   // captain eye height in cm
      const g = this.heightAtView(this.camera.position.x, this.camera.position.y);
      this.camera.position.z += (g + eye - this.camera.position.z) * Math.min(1, dt * 12);
    }
    this._applyLook();
  }

  // ---- captain walk test: the Captain walks on the terrain (slope limit, water, holes block), camera follows like the game's
  startCaptain(startView) {
    const c = this.captain;
    c.pos.copy(startView); c.pos.z = this.heightAtView(startView.x, startView.y); c.yaw = 0; c.yawCam = 0; c.pitchCam = -0.35; c.vz = 0;
    if (!c.proxy) {
      const g = new THREE.Group();
      const body = new THREE.Mesh(new THREE.CapsuleGeometry(30, 70, 4, 10), new THREE.MeshStandardMaterial({ color: '#3d7cd1' })); body.rotation.x = Math.PI / 2; body.position.z = 65;
      const nose = new THREE.Mesh(new THREE.ConeGeometry(14, 30, 8), new THREE.MeshStandardMaterial({ color: '#ffffff' })); nose.rotation.z = -Math.PI / 2; nose.position.set(36, 0, 90);
      g.add(body, nose); this.helpers.add(g); c.proxy = g;
    }
    c.proxy.visible = true;
    this.setMode('captain');
  }
  _blocked(vx, vy) {
    const h0 = this.heightAtView(vx, vy);
    return this.blockedAt ? this.blockedAt(vx, -vy, h0) : false;
  }
  _captainMove(dt) {
    const k = this.keys, c = this.captain;
    if (k.has('ArrowLeft')) c.yawCam += 1.8 * dt; if (k.has('ArrowRight')) c.yawCam -= 1.8 * dt;
    if (k.has('ArrowUp')) c.pitchCam = Math.min(0.2, c.pitchCam + dt); if (k.has('ArrowDown')) c.pitchCam = Math.max(-1.2, c.pitchCam - dt);
    const f = new THREE.Vector3(Math.cos(c.yawCam), Math.sin(c.yawCam), 0), r = new THREE.Vector3(Math.sin(c.yawCam), -Math.cos(c.yawCam), 0);
    const mv = new THREE.Vector3();
    if (k.has('KeyW')) mv.add(f); if (k.has('KeyS')) mv.sub(f); if (k.has('KeyD')) mv.add(r); if (k.has('KeyA')) mv.sub(r);
    const speed = (k.has('ShiftLeft') ? 1000 : 520) * dt;   // roughly the Captain's run speed in cm/s
    if (mv.lengthSq()) {
      mv.normalize(); c.yaw = Math.atan2(mv.y, mv.x);
      const nx = c.pos.x + mv.x * speed, ny = c.pos.y + mv.y * speed;
      if (!this._blocked(nx, ny)) { c.pos.x = nx; c.pos.y = ny; }
      else if (!this._blocked(nx, c.pos.y)) c.pos.x = nx;
      else if (!this._blocked(c.pos.x, ny)) c.pos.y = ny;
    }
    const g = this.heightAtView(c.pos.x, c.pos.y);
    c.pos.z += (g - c.pos.z) * Math.min(1, dt * 20);
    c.proxy.position.copy(c.pos); c.proxy.rotation.z = c.yaw;
    const dist = 330, hgt = 130;
    const cp = new THREE.Vector3(c.pos.x - Math.cos(c.yawCam) * dist * Math.cos(c.pitchCam), c.pos.y - Math.sin(c.yawCam) * dist * Math.cos(c.pitchCam), c.pos.z + hgt - Math.sin(c.pitchCam) * dist);
    this.camera.position.lerp(cp, Math.min(1, dt * 8)); this.camera.lookAt(c.pos.x, c.pos.y, c.pos.z + 90);
    const hud = document.getElementById('hud'); if (hud) hud.textContent = 'Captain walk test   WASD move · ←→↑↓ camera · Shift run · Tab/Esc exit';
  }
  // ---- drone preview: the game's look-over camera - fixed-ish pitch, flies at a height above the ground
  _droneMove(dt) {
    const k = this.keys;
    this.yaw += ((k.has('ArrowLeft') ? 1 : 0) - (k.has('ArrowRight') ? 1 : 0)) * 1.2 * dt;
    this.pitch = clamp(this.pitch + ((k.has('ArrowUp') ? 1 : 0) - (k.has('ArrowDown') ? 1 : 0)) * 0.8 * dt, -0.95, -0.3);
    this.droneH = clamp((this.droneH ?? 700) + ((k.has('KeyE') ? 1 : 0) - (k.has('KeyQ') ? 1 : 0)) * 600 * dt, 150, 1500);
    const f = new THREE.Vector3(Math.cos(this.yaw), Math.sin(this.yaw), 0), r = new THREE.Vector3(Math.sin(this.yaw), -Math.cos(this.yaw), 0);
    const mv = new THREE.Vector3();
    if (k.has('KeyW')) mv.add(f); if (k.has('KeyS')) mv.sub(f); if (k.has('KeyD')) mv.add(r); if (k.has('KeyA')) mv.sub(r);
    if (mv.lengthSq()) this.camera.position.addScaledVector(mv.normalize(), 480 * (1 + this.droneH / 700) * (k.has('ShiftLeft') ? 2 : 1) * dt);
    const g = this.heightAtView(this.camera.position.x, this.camera.position.y);
    this.camera.position.z += (g + this.droneH - this.camera.position.z) * Math.min(1, dt * 5);
    this._applyLook();
    const hud = document.getElementById('hud'); if (hud) hud.textContent = 'Drone preview   WASD fly · ←→ turn · ↑↓ tilt · Q/E height (' + Math.round(this.droneH) + ' cm above ground) · Tab/Esc exit';
  }
  exitSpecial() { if (this.captain.proxy) this.captain.proxy.visible = false; const hud = document.getElementById('hud'); if (hud) hud.textContent = ''; this.setMode('orbit'); }

  // ---- bookmarks, focus, screenshot ----------------------------------------------------------------------
  saveBookmark(i) { this.bookmarks[i] = { p: this.camera.position.toArray(), t: this.controls.target.toArray(), mode: this.mode }; return this.bookmarks[i]; }
  loadBookmark(i) {
    const b = this.bookmarks[i]; if (!b) return false;
    this.setMode('orbit');
    this.camera.position.fromArray(b.p); this.controls.target.fromArray(b.t); this.camera.lookAt(this.controls.target);
    return true;
  }
  // look from the Captain's eyes (37 cm tall) at the centre of the view: camera 32 cm above the ground there, looking ahead
  // pressing C again goes back to the view you had before (user 2026-10-22: "when I press C while in Captain's eye I should be set back to normal view")
  captainEye(groundZ) {
    if (this._eyeBack) { const b = this._eyeBack; this._eyeBack = null; this.setMode('orbit'); this.camera.position.fromArray(b.p); this.controls.target.fromArray(b.t); this.camera.lookAt(this.controls.target); return 'back'; }
    this.setMode('orbit');
    this._eyeBack = { p: this.camera.position.toArray(), t: this.controls.target.toArray() };
    const t = this.controls.target.clone();
    const z = (groundZ ? groundZ(t.x, -t.y) : t.z) || 0;
    const f = new THREE.Vector3(); this.camera.getWorldDirection(f); f.z = 0;
    if (f.lengthSq() < 1e-6) f.set(1, 0, 0);
    f.normalize();
    this.camera.position.set(t.x, t.y, z + 32);
    this.controls.target.set(t.x + f.x * 40, t.y + f.y * 40, z + 30);
    this.camera.lookAt(this.controls.target);
    return 'eye';
  }
  focusOn(box) {
    if (!box || box.isEmpty()) return;
    this._eyeBack = null;
    const c = box.getCenter(new THREE.Vector3()); const s = box.getSize(new THREE.Vector3()).length();
    this.setMode('orbit');
    const dir = this.camera.position.clone().sub(this.controls.target).normalize();
    this.controls.target.copy(c);
    this.camera.position.copy(c).addScaledVector(dir, Math.max(s * 1.6, 120));
  }
  screenshot() {
    this.renderer.render(this.scene, this.camera);
    return new Promise((res) => this.renderer.domElement.toBlob(res, 'image/png'));
  }

  // ---- measure tool -----------------------------------------------------------------------------------------
  measureClick(pointView) {
    const m = this.measure;
    if (m.pts.length >= 2) { m.pts = []; if (m.line) { this.helpers.remove(m.line); m.line = null; } }
    m.pts.push(pointView.clone());
    // a dot where you clicked (user 2026-12-03): the first point shows before the second click
    if (m.marks) this.helpers.remove(m.marks);
    m.marks = new THREE.Group();
    for (const q of m.pts) { const d = new THREE.Mesh(new THREE.SphereGeometry(22, 14, 10), new THREE.MeshBasicMaterial({ color: '#ffee55', depthTest: false })); d.position.copy(q); d.position.z += 8; d.renderOrder = 16; m.marks.add(d); }
    this.helpers.add(m.marks);
    if (m.pts.length === 2) {
      const g = new THREE.BufferGeometry().setFromPoints(m.pts);
      m.line = new THREE.Line(g, new THREE.LineBasicMaterial({ color: '#ffee55', depthTest: false }));
      m.line.renderOrder = 10;
      this.helpers.add(m.line);
      const d = m.pts[0].distanceTo(m.pts[1]);
      const dxy = Math.hypot(m.pts[0].x - m.pts[1].x, m.pts[0].y - m.pts[1].y);
      // the length in metres above the middle of the ruler (user 2026-12-05), always the same size on screen
      const c = document.createElement('canvas'); c.width = 320; c.height = 96;
      const x = c.getContext('2d'); x.fillStyle = 'rgba(20,22,26,0.85)'; x.beginPath(); x.roundRect(4, 4, 312, 88, 18); x.fill();
      x.strokeStyle = '#ffee55'; x.lineWidth = 5; x.stroke();
      x.fillStyle = '#ffee55'; x.font = 'bold 60px sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';
      x.fillText((d / 100).toFixed(d < 1000 ? 2 : 1) + ' m', 160, 52);
      const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
      const lab = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true, sizeAttenuation: false }));
      lab.scale.set(0.14, 0.042, 1); lab.center.set(0.5, -0.4);
      lab.position.copy(m.pts[0]).lerp(m.pts[1], 0.5); lab.renderOrder = 17;
      m.marks.add(lab);
      return { dist: d, horizontal: dxy, dz: m.pts[1].z - m.pts[0].z, pikmin: d / 45, captain: d / 90 };
    }
    return null;
  }

  // ---- reference models ---------------------------------------------------------------------------------------
  addReference(kind, posView) {
    const spec = { captain: { r: 30, hgt: 90, c: '#3d7cd1' }, pikmin: { r: 14, hgt: 40, c: '#e5604f' }, oatchi: { r: 55, hgt: 110, c: '#f0e6d2' },
                   treasure: { r: 40, hgt: 60, c: '#e0b341' }, enemy: { r: 120, hgt: 150, c: '#b074d8' }, onion: { r: 170, hgt: 330, c: '#e88f3a' } }[kind];
    if (!spec) return;
    const g = new THREE.CylinderGeometry(spec.r, spec.r, spec.hgt, 20); g.rotateX(Math.PI / 2); g.translate(0, 0, spec.hgt / 2);
    const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: spec.c, transparent: true, opacity: 0.85 }));
    m.position.copy(posView); m.userData.ref = kind;
    this.helpers.add(m); this.refs.push(m);
    return m;
  }
  clearReferences() { this.refs.forEach((m) => this.helpers.remove(m)); this.refs = []; }

  _loop(now) {
    requestAnimationFrame(this._loop);
    const dt = Math.min(0.1, (now - (this._last || now)) / 1000); this._last = now;
    this._move(dt);
    if (this.mode === 'orbit') {
      // dragging pans by the distance to the pivot: close up that is almost nothing, so pan faster when the pivot is near
      const pd = this.camera.position.distanceTo(this.controls.target);
      this.controls.panSpeed = Math.min(12, Math.max(1, 600 / Math.max(1, pd)));
      this.controls.update();
    }
    // near clip follows the distance, so a close-up (Captain's eye level) is not cut open
    const nd = this.mode === 'orbit' ? this.camera.position.distanceTo(this.controls.target) : 60;
    const near = Math.min(10, Math.max(0.5, nd * 0.02));
    if (Math.abs(near - this.camera.near) / this.camera.near > 0.2) { this.camera.near = near; this.camera.updateProjectionMatrix(); }
    for (const f of this.onFrame) f(dt);
    this.renderer.render(this.scene, this.camera);
    this.fps.n++;
    if (now - this.fps.t > 1000) { this.fps.v = this.fps.n; this.fps.n = 0; this.fps.t = now; const el = document.getElementById('st-fps'); if (el) el.textContent = this.fps.v + ' fps'; }
  }
}

export function zoomSpeedSetting() { try { return +(localStorage.getItem('p4me.zoomSpeed') || 3.5); } catch (e) { return 3.5; } }
export function setZoomSpeed(vp, v) { vp.controls.zoomSpeed = v; try { localStorage.setItem('p4me.zoomSpeed', String(v)); } catch (e) { /* not remembered */ } }
