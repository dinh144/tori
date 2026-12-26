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
export type Framing = { centre: Vector3; foot: Vector3; reach: number; distance: number; aspect: number };

/** Measures a model for a camera that looks at its middle with this vertical angle in degrees. */
export function frame(model: Object3D, fov: number): Framing {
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
  each(() => { wide = Math.max(wide, Math.hypot(vertex.x, vertex.z) / (distance - Math.abs(vertex.y))); });
  return { centre, foot: new Vector3(centre.x, box.min.y, centre.z), reach, distance, aspect: wide / Math.tan(half) };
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
