import * as THREE from 'three';

/** Convert Blender Z-up (bx, by, bz) to Three.js glTF Y-up (bx, bz, -by). */
export function b2t(bx, by, bz = 0) {
  return new THREE.Vector3(bx, bz, -by);
}

/** Convert Three.js Y-up position back to Blender plan XY (bx, by). */
export function t2bXY(vec3) {
  return { x: vec3.x, y: -vec3.z };
}

/** Room lookup in Blender XY coordinates. */
export function getRoomAt(bx, by, rooms) {
  for (const r of rooms) {
    const [x0, y0, x1, y1] = r.bounds;
    if (bx >= x0 && bx <= x1 && by >= y0 && by <= y1) {
      return r;
    }
  }
  return { id: '01', name: 'Sala de estar' };
}

/**
 * True Brasília compass bearing from Three.js camera forward vector.
 * In local coords: front ribbon window (-Y in Blender = +Z in Three.js) faces NE 44.63°!
 * Moving right (+X in Blender = +X in Three.js) faces NW 314.63° (CCW from NE!).
 */
export function getCompassLabel(camera) {
  const dir = new THREE.Vector3();
  camera.getWorldDirection(dir);
  // In Blender plan XY: fx = dir.x, fy = -dir.z
  // When facing (fx=0, fy=-1) -> 44.63° (NE). When facing (fx=0, fy=+1) -> 224.63° (SW).
  // When facing (fx=+1, fy=0) -> 314.63° (NW). When facing (fx=-1, fy=0) -> 134.63° (SE).
  const fx = dir.x;
  const fy = -dir.z;
  const angFromFront = Math.atan2(fx, -fy); // +X = left(-90°) when looking NE? Wait: CCW from NE is NW!
  let bearing = (44.63 - THREE.MathUtils.radToDeg(angFromFront)) % 360;
  if (bearing < 0) bearing += 360;
  const dirs = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
  const idx = Math.round(bearing / 45) % 8;
  return `${dirs[idx]} ${Math.round(bearing)}°`;
}
