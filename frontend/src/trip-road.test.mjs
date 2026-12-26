import assert from "node:assert/strict";
import { test } from "vitest";
import { along } from "./trip-road.ts";

test("the courier covers the road by distance, not by corner", () => {
  const line = [[105, 21], [105, 21.01], [105, 21.02], [105, 21.04]];
  assert.deepEqual(along(line, 0).here, [105, 21]);
  assert.deepEqual(along(line, 1), { here: [105, 21.04], ridden: line });
  const { here, ridden } = along(line, 0.75);
  assert.ok(Math.abs(here[1] - 21.03) < 1e-9);
  assert.deepEqual(ridden, [...line.slice(0, 3), here]);
});
