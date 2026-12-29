import { Box3, Mesh, Vector3, type Object3D } from "three";

/** Where the camera stands around a model: angles in radians, distance in metres or, left out, far enough to see all of it. */
export type Orbit = { theta: number; phi: number; distance?: number };

/** Reads "0deg 90deg 3.86m" or "42deg 76deg auto". */
export function parseOrbit(orbit: string): Orbit {
  const [theta, phi, distance] = orbit.split(" ");
  return { theta: parseFloat(theta) * Math.PI / 180, phi: parseFloat(phi) * Math.PI / 180, distance: distance === "auto" ? undefined : parseFloat(distance) };
}

/** The same direction as `theta`, in whole turns as near to `goal` as can be: the way from it to the goal is at most half a turn. */
export const nearestTurn = (theta: number, goal: number) => theta + 2 * Math.PI * Math.round((goal - theta) / (2 * Math.PI));

/** `aspect` is the narrowest stage, width by height, that shows the whole model from every side. */
export type Framing = { centre: Vector3; foot: Vector3; reach: number; distance: number; aspect: number; orbitBounds?: { width: number; height: number } };

/** Measures a centred camera at this vertical FOV, optionally bounding every yaw over the given polar angles in degrees. */
export function frame(model: Object3D, fov: number, pitchRange?: readonly [number, number]): Framing {
  model.updateMatrixWorld(true);
  const box = new Box3().setFromObject(model, true);
  const centre = box.getCenter(new Vector3());
  const vertex = new Vector3();
  const each = (visit: () => void) => model.traverse((part) => {
    if (!(part instanceof Mesh)) return;
    const { position } = part.geometry.attributes;
    for (let index = 0; index < position.count; index++) {
      vertex.fromBufferAttribute(position, index).applyMatrix4(part.matrixWorld).sub(centre);
      visit();
    }
  });
  let reach = 0;
  each(() => { reach = Math.max(reach, vertex.length()); });
  const half = fov * Math.PI / 360;
  const distance = 1.05 * reach / Math.sin(half);
  let wide = 0;
  const orbitBounds = pitchRange && { width: 0, height: 0 };
  const low = pitchRange ? (90 - pitchRange[1]) * Math.PI / 180 : 0;
  const high = pitchRange ? (90 - pitchRange[0]) * Math.PI / 180 : 0;
  const sinLow = Math.sin(low);
  const sinHigh = Math.sin(high);
  each(() => {
    const radial = Math.hypot(vertex.x, vertex.z);
    const height = vertex.y;
    wide = Math.max(wide, radial / (distance - Math.abs(height)));
    if (!orbitBounds) return;
    const radiusSquared = radial ** 2 + height ** 2;
    if (!radiusSquared) return;
    const sine = Math.max(sinLow, Math.min(sinHigh, distance * height / radiusSquared));
    orbitBounds.width = Math.max(orbitBounds.width,
      radial / Math.sqrt((distance - height * sine) ** 2 - radial ** 2 * (1 - sine ** 2)));
    const radius = Math.sqrt(radiusSquared);
    const tangent = Math.acos(radius / distance);
    for (const depth of [radial, -radial]) {
      const angle = Math.atan2(height, depth);
      const start = angle - high;
      const end = angle - low;
      for (const tilt of [start, end, Math.max(start, Math.min(end, -tangent)), Math.max(start, Math.min(end, tangent))]) {
        orbitBounds.height = Math.max(orbitBounds.height, Math.abs(radius * Math.sin(tilt)) / (distance - radius * Math.cos(tilt)));
      }
    }
  });
  return { centre, foot: new Vector3(centre.x, box.min.y, centre.z), reach, distance, aspect: wide / Math.tan(half), orbitBounds };
}

/** One step of a critically damped move from `value` to `goal`: the new value and speed. `decay` is in milliseconds; 0 jumps. */
export function settle(value: number, goal: number, speed: number, seconds: number, decay: number): [value: number, speed: number] {
  if (!decay) return [goal, 0];
  const rate = 1000 / decay;
  const away = value - goal;
  const push = speed + rate * away;
  const fade = Math.exp(-rate * seconds);
  const next = (away + push * seconds) * fade;
  const nextSpeed = (speed - rate * push * seconds) * fade;
  return Math.abs(next) < 1e-4 && Math.abs(nextSpeed) < 1e-3 ? [goal, 0] : [goal + next, nextSpeed];
}
