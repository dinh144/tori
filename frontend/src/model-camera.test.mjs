import assert from "node:assert/strict";
import { BoxGeometry, Mesh, PerspectiveCamera, Vector3 } from "three";
import { test } from "vitest";
import { frame, nearestTurn, parseOrbit, settle } from "./model-camera.ts";
import { models } from "./live-model.ts";
import { comparePitchRange } from "./use-shared-orbit.ts";

test("every camera position in the map can be read", () => {
  for (const [name, orbit] of Object.entries(models)) {
    const { theta, phi, distance } = parseOrbit(orbit);
    assert.ok(Number.isFinite(theta) && phi > 0 && phi < Math.PI, name);
    assert.ok(distance === undefined ? orbit.split(" ")[2] === "auto" : distance > 0, name);
  }
});

test("a model is measured where it stands, and the camera sees all of it", () => {
  const bike = new Mesh(new BoxGeometry(2, 1, 0));
  bike.position.set(3, .5, 0);
  const { centre, foot, reach, distance, aspect } = frame(bike, 24);
  assert.deepEqual([centre.toArray(), foot.toArray()], [[3, .5, 0], [3, 0, 0]]);
  assert.ok(Math.abs(reach - Math.hypot(1, .5)) < 1e-6);
  assert.ok(distance * Math.sin(12 * Math.PI / 180) >= reach);
  // At that distance the ends of the bike are inside a stage of this shape.
  assert.ok(aspect * Math.tan(12 * Math.PI / 180) * distance >= 1);
});

test("the comparison leaves 5% per edge without zooming through its orbit", () => {
  const [minPitch, maxPitch] = comparePitchRange;
  for (const [width, height, depth] of [[2, 1, .45], [1.8, .95, .65]]) {
    const bike = new Mesh(new BoxGeometry(width, height, depth));
    bike.position.set(3, .5, -2);
    const { centre, distance, orbitBounds } = frame(bike, 30, comparePitchRange);
    const positions = bike.geometry.attributes.position;
    const point = new Vector3();
    for (const aspect of [16 / 9, 4 / 3]) {
      const halfHeight = Math.max(orbitBounds.width / aspect, orbitBounds.height) / .9;
      const camera = new PerspectiveCamera(2 * Math.atan(halfHeight) * 180 / Math.PI, aspect);
      let largest = 0;
      for (let pitch = minPitch; pitch <= maxPitch; pitch++) {
        for (let yaw = -180; yaw < 180; yaw += 2) {
          camera.position.setFromSphericalCoords(distance, pitch * Math.PI / 180, yaw * Math.PI / 180).add(centre);
          camera.lookAt(centre);
          camera.updateMatrixWorld();
          for (let index = 0; index < positions.count; index++) {
            point.fromBufferAttribute(positions, index).applyMatrix4(bike.matrixWorld).project(camera);
            largest = Math.max(largest, Math.abs(point.x), Math.abs(point.y));
          }
        }
      }
      assert.ok(largest <= .900001 && largest >= .895, `Projected extent ${largest} at aspect ${aspect}`);
    }
  }
});

test("after several turns by hand the camera goes the short way", () => {
  const turn = 2 * Math.PI;
  for (const [theta, goal, start] of [[3 * turn + .5, 1, .5], [-2 * turn - .5, 1, -.5], [.2, turn - .2, turn + .2], [1, 1 + Math.PI * .9, 1], [0, 0, 0]])
    assert.ok(Math.abs(nearestTurn(theta, goal) - start) < 1e-9, `${theta} to ${goal}`);
  for (let theta = -30; theta < 30; theta += .7) assert.ok(Math.abs(nearestTurn(theta, .8) - .8) <= Math.PI + 1e-9);
});

test("the camera arrives without passing its goal, and jumps when motion is reduced", () => {
  let [value, speed] = [0, 0];
  for (let step = 0; step < 300; step++) {
    [value, speed] = settle(value, 1, speed, 1 / 60, 200);
    assert.ok(value <= 1);
  }
  assert.deepEqual([value, speed], [1, 0]);
  assert.deepEqual(settle(0, 1, 5, 1 / 60, 0), [1, 0]);
});
