import * as THREE from 'three';

const EYE_HEIGHT = 1.58;
const PLAYER_RADIUS = 0.24;

/** Build static 2D wall/furniture segments & circles in Blender XY coordinates. */
export function buildColliders(spec) {
  const boxes = [
    // Exterior & perimeter walls (x0, y0, x1, y1)
    [0.0, 0.0, 0.30, 11.79],         // west gable
    [0.0, 0.0, 13.84, 0.22],         // front NE ribbon window wall
    [0.0, 11.42, 13.00, 11.79],      // rear SW cobogó wall
    [13.64, 0.0, 13.84, 3.63],       // office east gable
    [10.65, 3.46, 13.84, 3.66],      // office north wall

    // Interior walls (with open doorway gaps!)
    [3.30, 0.18, 3.50, 5.36],        // Guest 07 / Living 01 projection wall
    [0.21, 5.18, 2.52, 5.38],        // Guest 07 / Bath 09 wall (gap at X=2.52..3.32)
    [2.32, 5.36, 2.52, 7.72],        // Bath 09 east wall
    [0.21, 7.70, 1.15, 7.88],        // Bath 09 north wall west (pocket gap X=1.15..1.85)
    [1.85, 7.70, 2.52, 7.88],        // Bath 09 north wall east
    [3.28, 7.34, 6.66, 7.52],        // Master Suite south wall (gap at X=2.52..3.28)
    [4.35, 5.18, 6.66, 5.34],        // Bath 06 south wall
    [6.36, 5.32, 6.68, 7.36],        // Bath 06 east wet shaft
    [4.33, 5.32, 4.49, 6.08],        // Bath 06 west wall south (door gap Y=6.08..6.76)
    [4.33, 6.76, 4.49, 7.36],        // Bath 06 west wall north
    [6.66, 5.18, 6.94, 11.79],       // Central structural pier Suite/Kitchen
    [6.92, 9.08, 9.15, 9.32],        // Fluted dark concrete Kitchen/Laundry divider

    // Major solid furniture obstacles (leaves clear walking paths >= 0.80m!)
    [3.48, 0.18, 10.50, 0.60],       // Living low bookshelf
    [4.55, 4.78, 9.10, 5.20],       // Floating concrete bar (clears Bath 06 south wall)
    [5.15, 2.35, 7.45, 3.85],        // Living modular sofa
    [6.92, 5.42, 7.59, 9.15],        // Kitchen west counter run
    [11.16, 5.20, 12.60, 10.50],     // Orthogonal tall kitchen cabinetry wedge
    [6.92, 9.36, 7.56, 11.34],       // Laundry counter & washer
    [8.86, 6.33, 10.04, 8.37],       // Oval dining table
    [0.21, 10.86, 6.66, 11.44],      // Master window-seat cabinet
    [4.55, 8.20, 6.62, 9.90],        // Master queen bed
    [1.98, 7.86, 2.48, 10.18],       // Master closet divider
    [0.28, 4.55, 2.35, 5.18],        // Guest wardrobe
    [0.30, 1.45, 1.32, 3.45],        // Guest daybed
    [11.82, 1.55, 13.52, 2.25],      // Office twin desks
  ];

  // Slanted east wall line segment: (11.67, 3.63) -> (12.98, 11.79) (with tall cabinetry margin ~0.5m inside kitchen)
  const slantedWalls = [
    { x0: 11.67, y0: 3.63, x1: 12.98, y1: 11.79, r: 0.25 },
  ];

  // Circular obstacles: exposed concrete column + swivel chairs
  const circles = [
    { x: spec.column.center[0], y: spec.column.center[1], r: spec.column.radius },
    { x: 8.18, y: 1.50, r: 0.42 },
    { x: 9.45, y: 1.50, r: 0.42 },
    { x: 8.82, y: 2.75, r: 0.44 },
  ];

  return { boxes, slantedWalls, circles };
}

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function resolveCircleVsBox(px, py, r, b) {
  const cx = clamp(px, b[0], b[2]);
  const cy = clamp(py, b[1], b[3]);
  let dx = px - cx;
  let dy = py - cy;
  const d2 = dx * dx + dy * dy;
  if (d2 >= r * r) return [px, py];
  if (d2 > 1e-8) {
    const d = Math.sqrt(d2);
    const push = r - d;
    return [px + (dx / d) * push, py + (dy / d) * push];
  }
  // Inside box — push out shortest axis
  const dl = px - b[0], dr = b[2] - px, db = py - b[1], dt = b[3] - py;
  const m = Math.min(dl, dr, db, dt);
  if (m === dl) return [b[0] - r, py];
  if (m === dr) return [b[2] + r, py];
  if (m === db) return [px, b[1] - r];
  return [px, b[3] + r];
}

function resolveCircleVsSegment(px, py, r, seg) {
  const vx = seg.x1 - seg.x0;
  const vy = seg.y1 - seg.y0;
  const l2 = vx * vx + vy * vy;
  if (l2 < 1e-6) return [px, py];
  const t = clamp(((px - seg.x0) * vx + (py - seg.y0) * vy) / l2, 0, 1);
  const cx = seg.x0 + t * vx;
  const cy = seg.y0 + t * vy;
  const dx = px - cx;
  const dy = py - cy;
  const d2 = dx * dx + dy * dy;
  const minR = r + seg.r;
  if (d2 >= minR * minR) return [px, py];
  const d = Math.sqrt(Math.max(1e-8, d2));
  return [cx + (dx / d) * minR, cy + (dy / d) * minR];
}

export class WalkControls {
  constructor(camera, domElement, colliders, doorManager, opts = {}) {
    this.camera = camera;
    this.dom = domElement;
    this.colliders = colliders;
    this.doorManager = doorManager;
    this.onTap = opts.onTap || null;
    this.onPinchZoom = opts.onPinchZoom || null;
    this.enabled = true;
    this.locked = false;
    this.dragging = false;
    this.lastX = 0;
    this.lastY = 0;
    this.mouseDownPos = null;
    this.yaw = 0;
    this.pitch = 0;
    this.keys = new Set();
    this.moveInput = { x: 0, y: 0 };
    this.lookInput = { x: 0, y: 0 };
    this.activeTouches = new Map();
    this.pinchDist = 0;
    this.wasPinching = false;

    camera.rotation.order = 'YXZ';
    this._bindEvents();
  }

  setMoveInput(x, y) {
    const mag = Math.hypot(x, y);
    if (mag > 1) {
      x /= mag;
      y /= mag;
    }
    this.moveInput.x = x;
    this.moveInput.y = y;
  }

  setLookInput(x, y) {
    const mag = Math.hypot(x, y);
    if (mag > 1) {
      x /= mag;
      y /= mag;
    }
    this.lookInput.x = x;
    this.lookInput.y = y;
  }

  _bindEvents() {
    window.addEventListener('keydown', (e) => {
      this.keys.add(e.code);
    });
    window.addEventListener('keyup', (e) => {
      this.keys.delete(e.code);
    });
    document.addEventListener('pointerlockchange', () => {
      this.locked = document.pointerLockElement === this.dom;
    });
    this.dom.addEventListener('mousedown', (e) => {
      if (e.button === 0) {
        this.dragging = true;
        this.lastX = e.clientX;
        this.lastY = e.clientY;
        this.mouseDownPos = { x: e.clientX, y: e.clientY };
        if (!this.locked && this.dom.requestPointerLock) {
          try { this.dom.requestPointerLock(); } catch {}
        }
      }
    });
    window.addEventListener('mouseup', (e) => {
      if (this.dragging && !this.locked && this.mouseDownPos && this.onTap) {
        const dist = Math.hypot(e.clientX - this.mouseDownPos.x, e.clientY - this.mouseDownPos.y);
        if (dist < 6) this.onTap(e.clientX, e.clientY);
      }
      this.dragging = false;
      this.mouseDownPos = null;
    });
    window.addEventListener('mousemove', (e) => {
      if (!this.enabled) return;
      const sens = 0.0022;
      if (this.locked) {
        this.yaw -= e.movementX * sens;
        this.pitch = clamp(this.pitch - e.movementY * sens, -1.25, 1.25);
        this.camera.rotation.set(this.pitch, this.yaw, 0);
      } else if (this.dragging) {
        const dx = e.clientX - this.lastX;
        const dy = e.clientY - this.lastY;
        this.lastX = e.clientX;
        this.lastY = e.clientY;
        this.yaw -= dx * sens * 1.4;
        this.pitch = clamp(this.pitch - dy * sens * 1.4, -1.25, 1.25);
        this.camera.rotation.set(this.pitch, this.yaw, 0);
      }
    });

    // Touch viewport handlers (tap doors, optional fallback drag look, pinch zoom)
    this.dom.addEventListener('touchstart', (e) => {
      e.preventDefault();
      for (const t of e.changedTouches) {
        this.activeTouches.set(t.identifier, {
          id: t.identifier,
          startX: t.clientX,
          startY: t.clientY,
          lastX: t.clientX,
          lastY: t.clientY,
          moved: 0,
          startTime: performance.now(),
        });
      }
      if (this.activeTouches.size >= 2) {
        const [a, b] = this.activeTouches.values();
        this.pinchDist = Math.hypot(b.lastX - a.lastX, b.lastY - a.lastY);
        this.wasPinching = true;
      } else if (this.activeTouches.size === 1) {
        this.wasPinching = false;
      }
    }, { passive: false });

    this.dom.addEventListener('touchmove', (e) => {
      e.preventDefault();
      if (!this.enabled) return;
      for (const t of e.changedTouches) {
        const st = this.activeTouches.get(t.identifier);
        if (!st) continue;
        const dx = t.clientX - st.lastX;
        const dy = t.clientY - st.lastY;
        st.moved += Math.hypot(dx, dy);
        st.lastX = t.clientX;
        st.lastY = t.clientY;
        if (this.activeTouches.size === 1) {
          const touchSens = 0.0040;
          this.yaw += dx * touchSens;
          this.pitch = clamp(this.pitch + dy * touchSens, -1.25, 1.25);
          this.camera.rotation.set(this.pitch, this.yaw, 0);
        }
      }
      if (this.activeTouches.size >= 2) {
        const [a, b] = this.activeTouches.values();
        const d = Math.hypot(b.lastX - a.lastX, b.lastY - a.lastY);
        if (this.pinchDist > 0 && this.onPinchZoom) {
          this.onPinchZoom(-(d - this.pinchDist) * 0.085);
        }
        this.pinchDist = d;
        this.wasPinching = true;
      }
    }, { passive: false });

    const onTouchFinish = (e, isCancel) => {
      for (const t of e.changedTouches) {
        const st = this.activeTouches.get(t.identifier);
        this.activeTouches.delete(t.identifier);
        if (!isCancel && st && !this.wasPinching && this.activeTouches.size === 0
            && st.moved < 12 && (performance.now() - st.startTime) < 350 && this.onTap) {
          this.onTap(t.clientX, t.clientY);
        }
      }
      if (this.activeTouches.size < 2) this.pinchDist = 0;
      if (this.activeTouches.size === 0) this.wasPinching = false;
    };
    this.dom.addEventListener('touchend', (e) => onTouchFinish(e, false), { passive: false });
    this.dom.addEventListener('touchcancel', (e) => onTouchFinish(e, true), { passive: false });
  }

  setPose(posVec3, targetVec3) {
    this.camera.position.copy(posVec3);
    this.camera.lookAt(targetVec3);
    const euler = new THREE.Euler().setFromQuaternion(this.camera.quaternion, 'YXZ');
    this.yaw = euler.y;
    this.pitch = euler.x;
  }

  update(dt) {
    if (!this.enabled) return;
    const stepDt = Math.min(dt, 0.05);

    // Right joystick continuous camera look (runs before movement)
    const lx = this.lookInput.x;
    const ly = this.lookInput.y;
    if (Math.abs(lx) > 0.03 || Math.abs(ly) > 0.03) {
      const curve = (v) => Math.sign(v) * Math.pow(Math.abs(v), 1.45);
      const yawSpeed = 1.95;
      const pitchSpeed = 1.35;
      this.yaw -= curve(lx) * yawSpeed * stepDt;
      this.pitch = clamp(this.pitch + curve(ly) * pitchSpeed * stepDt, -1.25, 1.25);
      this.camera.rotation.set(this.pitch, this.yaw, 0);
    }

    let kf = 0, kr = 0;
    if (this.keys.has('KeyW') || this.keys.has('ArrowUp')) kf += 1;
    if (this.keys.has('KeyS') || this.keys.has('ArrowDown')) kf -= 1;
    if (this.keys.has('KeyD') || this.keys.has('ArrowRight')) kr += 1;
    if (this.keys.has('KeyA') || this.keys.has('ArrowLeft')) kr -= 1;

    const f = kf + this.moveInput.y;
    const r = kr + this.moveInput.x;
    const rawMag = Math.hypot(f, r);
    if (rawMag < 0.04) return;

    const hasKey = kf !== 0 || kr !== 0;
    const mag = hasKey ? 1.0 : Math.min(1.0, rawMag);
    const isSprint = this.keys.has('ShiftLeft') || this.keys.has('ShiftRight');
    const baseSpeed = isSprint ? 3.8 : (!hasKey && mag > 0.85 ? 2.9 : 2.3);
    const speed = baseSpeed * mag;

    const forward = new THREE.Vector3(-Math.sin(this.yaw), 0, -Math.cos(this.yaw));
    const right = new THREE.Vector3(Math.cos(this.yaw), 0, -Math.sin(this.yaw));
    const move = forward.multiplyScalar(f).add(right.multiplyScalar(r));
    if (move.lengthSq() > 0) move.normalize().multiplyScalar(speed * stepDt);

    // Convert to Blender plan XY for exact collision math
    let bx = this.camera.position.x + move.x;
    let by = -(this.camera.position.z + move.z);

    // 2 iterations for crisp corner sliding
    for (let it = 0; it < 2; it++) {
      for (const b of this.colliders.boxes) {
        [bx, by] = resolveCircleVsBox(bx, by, PLAYER_RADIUS, b);
      }
      for (const seg of this.colliders.slantedWalls) {
        [bx, by] = resolveCircleVsSegment(bx, by, PLAYER_RADIUS, seg);
      }
      for (const c of this.colliders.circles) {
        const dx = bx - c.x, dy = by - c.y;
        const d2 = dx * dx + dy * dy;
        const minR = PLAYER_RADIUS + c.r;
        if (d2 < minR * minR) {
          const d = Math.sqrt(Math.max(1e-8, d2));
          bx = c.x + (dx / d) * minR;
          by = c.y + (dy / d) * minR;
        }
      }
      // Dynamic closed-door collision!
      if (this.doorManager) {
        for (const seg of this.doorManager.getClosedColliderSegments()) {
          [bx, by] = resolveCircleVsSegment(bx, by, PLAYER_RADIUS, seg);
        }
      }
    }

    this.camera.position.x = bx;
    this.camera.position.z = -by;
    this.camera.position.y = EYE_HEIGHT;
  }
}
