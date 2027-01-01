import * as THREE from 'three';

/** Manages all 11 interactive doors (pivot muxarabi, swing doors, sliding doors). */
export class DoorManager {
  constructor(spec, rootObject) {
    this.doors = [];
    this.raycaster = new THREE.Raycaster();
    this.center = new THREE.Vector2(0, 0);
    this.hoveredDoor = null;

    const byName = new Map();
    rootObject.traverse((obj) => {
      if (obj.name && obj.name.startsWith('Door_')) {
        byName.set(obj.name, obj);
      }
    });

    for (const d of spec.doors) {
      const obj = byName.get(d.name);
      if (!obj) continue;
      const isOpen = Boolean(d.default_open);
      const entry = {
        spec: d,
        obj,
        isOpen,
        t: isOpen ? 1.0 : 0.0,
        targetT: isOpen ? 1.0 : 0.0,
        basePos: obj.position.clone(),
        // Compute true closed base position for slide doors so t=0 is closed, t=1 is open!
        closedPos: d.type === 'slide'
          ? new THREE.Vector3(d.origin[0], d.origin[2], -d.origin[1])
          : obj.position.clone(),
        slideOffset: d.type === 'slide'
          ? new THREE.Vector3(d.slide_vec[0], d.slide_vec[2], -d.slide_vec[1])
          : null,
      };
      this.doors.push(entry);
      this._applyPose(entry);
    }
  }

  _applyPose(d) {
    const e = d.t * d.t * (3 - 2 * d.t); // smoothstep
    if (d.spec.type === 'pivot' || d.spec.type === 'swing') {
      const yawDeg = THREE.MathUtils.lerp(d.spec.closed_yaw_deg, d.spec.open_yaw_deg, e);
      // Blender Z-up rotation maps to Three.js Y-up rotation.y directly!
      d.obj.rotation.set(0, THREE.MathUtils.degToRad(yawDeg), 0);
    } else if (d.spec.type === 'slide') {
      d.obj.position.copy(d.closedPos).addScaledVector(d.slideOffset, e);
    }
  }

  toggle(door) {
    door.isOpen = !door.isOpen;
    door.targetT = door.isOpen ? 1.0 : 0.0;
  }

  toggleMuxarabiAll() {
    const mux = this.doors.filter((d) => d.spec.name.startsWith('Door_Muxarabi_'));
    if (!mux.length) return;
    const anyClosed = mux.some((d) => !d.isOpen);
    for (const d of mux) {
      d.isOpen = anyClosed;
      d.targetT = anyClosed ? 1.0 : 0.0;
    }
  }

  update(dt, camera) {
    for (const d of this.doors) {
      if (Math.abs(d.targetT - d.t) > 0.001) {
        const speed = d.spec.type === 'pivot' ? 2.1 : 2.6;
        d.t = d.t < d.targetT
          ? Math.min(d.targetT, d.t + dt * speed)
          : Math.max(d.targetT, d.t - dt * speed);
        this._applyPose(d);
      }
    }
    // Raycast from camera center for interactive door hover prompt
    this.raycaster.setFromCamera(this.center, camera);
    const meshes = this.doors.map((d) => d.obj);
    const hits = this.raycaster.intersectObjects(meshes, true);
    this.hoveredDoor = null;
    if (hits.length && hits[0].distance < 3.6) {
      let cur = hits[0].object;
      while (cur) {
        const found = this.doors.find((d) => d.obj === cur);
        if (found) {
          this.hoveredDoor = found;
          break;
        }
        cur = cur.parent;
      }
    }
  }

  pickDoorAtNdc(ndcX, ndcY, camera, maxDistance = 4.8) {
    this.raycaster.setFromCamera(new THREE.Vector2(ndcX, ndcY), camera);
    const meshes = this.doors.map((d) => d.obj);
    const hits = this.raycaster.intersectObjects(meshes, true);
    if (!hits.length || hits[0].distance > maxDistance) return null;
    let cur = hits[0].object;
    while (cur) {
      const found = this.doors.find((d) => d.obj === cur);
      if (found) return found;
      cur = cur.parent;
    }
    return null;
  }

  getClosedColliderSegments() {
    const segs = [];
    for (const d of this.doors) {
      if (d.t > 0.55) continue; // passable when open
      const s = d.spec;
      if (s.name.startsWith('Door_Muxarabi_') && d.t > 0.35) continue;
      if (s.type === 'swing' || s.type === 'pivot') {
        const rad = THREE.MathUtils.degToRad(s.closed_yaw_deg);
        const x0 = s.hinge[0], y0 = s.hinge[1];
        segs.push({
          x0, y0,
          x1: x0 + Math.cos(rad) * s.width,
          y1: y0 + Math.sin(rad) * s.width,
          r: 0.04,
        });
      } else if (s.type === 'slide') {
        const x0 = s.origin[0], y0 = s.origin[1];
        if (s.name === 'Door_Laundry_Slide') {
          segs.push({ x0, y0, x1: x0, y1: y0 + s.width, r: 0.03 });
        } else {
          segs.push({ x0, y0, x1: x0 + s.width, y1: y0, r: 0.03 });
        }
      }
    }
    return segs;
  }
}
