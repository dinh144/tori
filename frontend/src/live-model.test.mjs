import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { validateBytes } from "gltf-validator";
import { Box3, Matrix4, Quaternion, Vector3 } from "three";
import { test, vi } from "vitest";
import { askedModel, askForModel, modelPath, models, sideInView, unlessQuiet } from "./live-model.ts";

test.each([
  ["jett-alloy-rear-kickstand", false],
  ["jett-rear-40mm-2-bolt-kickstand", true],
  ["jett-gear-cable", false],
  ["jett-road-brake-cable", false],
  ["muc-off-wet-weather-lube-50ml", false],
])("%s has a storefront model and only offers AR at a known scale", (name, sized) => {
  assert.ok(Object.hasOwn(models, name), `No model registered for ${name}`);
  assert.equal(!models[name].endsWith(" unsized"), sized);
});

test("every model in the map is a valid glTF binary file under 2.5 MB and 60,000 triangles", async () => {
  for (const name of Object.keys(models)) {
    const file = readFileSync(new URL(`../public${modelPath(name)}`, import.meta.url));
    assert.equal(file.toString("latin1", 0, 4), "glTF", name);
    assert.ok(file.length <= 2_500_000, `${name} is over 2.5 MB`);
    const { info, issues } = await validateBytes(new Uint8Array(file));
    assert.equal(issues.numErrors, 0, `${name}: ${issues.messages[0]?.message}`);
    assert.ok(info.totalTriangleCount <= 60_000, `${name} has ${info.totalTriangleCount} triangles`);
  }
});

test("the Draco decoder the models need is served from /draco/", () => {
  for (const file of ["draco_decoder.wasm", "draco_wasm_wrapper.js"])
    assert.ok(existsSync(new URL(`../public/draco/${file}`, import.meta.url)), file);
});

/** Width, height and depth in metres, from the measures that a glTF file keeps for each mesh. */
function modelSize(name) {
  const file = readFileSync(new URL(`../public${modelPath(name)}`, import.meta.url));
  const { accessors, meshes, nodes, scene = 0, scenes } = JSON.parse(file.toString("utf8", 20, 20 + file.readUInt32LE(12)));
  const box = new Box3();
  const visit = (parent) => (index) => {
    const { matrix, translation = [0, 0, 0], rotation = [0, 0, 0, 1], scale = [1, 1, 1], mesh, children = [] } = nodes[index];
    const own = matrix ? new Matrix4().fromArray(matrix) : new Matrix4().compose(new Vector3(...translation), new Quaternion(...rotation), new Vector3(...scale));
    const world = parent.clone().multiply(own);
    for (const { attributes } of meshes[mesh]?.primitives ?? []) {
      const { min, max } = accessors[attributes.POSITION];
      box.union(new Box3(new Vector3(...min), new Vector3(...max)).applyMatrix4(world));
    }
    children.forEach(visit(world));
  };
  scenes[scene].nodes.forEach(visit(new Matrix4()));
  return box.getSize(new Vector3()).toArray();
}

/** The longest side of a product of each catalogue category, in metres: least and most. */
const longest = {
  // The shortest e-bike is a folding one.
  city: [1.6, 2], mtb: [1.6, 2], road: [1.6, 1.8], gravel: [1.6, 1.85], "e-bike": [1.4, 2], kids: [1.1, 1.6], folding: [1.3, 1.7],
  adult: [.24, .4], gloves: [.15, .35], jersey: [.5, .9], socks: [.15, .45], bag: [.12, .45],
  saddle: [.2, .32], "bar-tape": [.05, .25], pedals: [.07, .15], tyre: [.6, .8], chain: [.15, 1.6],
  "front-light": [.04, .15], "rear-light": [.03, .12], "light-set": [.05, .2], "gps-computer": [.05, .15], "cadence-sensor": [.02, .08],
  bottle: [.15, .3], "bottle-cage": [.1, .25], "bottle-cage-mount": [.03, .15], fender: [.3, 1], lock: [.12, .45],
  "mini-pump": [.1, .4], "floor-pump": [.5, .85], "tyre-lever": [.08, .2], "tyre-tool": [.1, .35], "multi-tool": [.05, .15],
  kickstand: [.3, .48],
};

test("a model that AR may show has the size of a real product of its kind", () => {
  const catalogue = JSON.parse(readFileSync(new URL("../../backend/data/catalogue-real.json", import.meta.url), "utf8"));
  const wrong = Object.entries(models).filter(([, orbit]) => !orbit.endsWith(" unsized")).flatMap(([name]) => {
    const kind = catalogue.find(({ id }) => id === name)?.category;
    const size = Math.max(...modelSize(name));
    const [least, most] = longest[kind] ?? [];
    return size >= least && size <= most ? [] : [`${name} (${kind}): ${size.toFixed(3)} m, expected ${least} to ${most}`];
  });
  assert.deepEqual(wrong, []);
});

test("a turn is told by the side in view, in both languages", () => {
  const { PI } = Math;
  const names = (ownBike) => [0, PI / 2, PI, -PI / 2, 9 * PI].map((theta) => sideInView(theta, PI / 2, false, ownBike));
  // Our bikes are photographed from their right side.
  assert.deepEqual(names(true), ["right", "front", "left", "back", "left"].map((side) => `View from the ${side}`));
  assert.deepEqual(names(false), ["front", "right", "back", "left", "back"].map((side) => `View from the ${side}`));
  assert.equal(sideInView(PI, .3, true, true), "Nhìn từ bên trái, từ trên xuống");
  assert.equal(sideInView(0, 2.5, true, false), "Nhìn từ phía trước, từ dưới lên");
});

test("a slow load goes on while bytes arrive, and fails after half a minute without any", async () => {
  vi.useFakeTimers();
  try {
    let bytes, state = "loading";
    unlessQuiet((heard) => { bytes = heard; return new Promise(() => {}); }).catch(() => { state = "failed"; });
    for (let part = 0; part < 5; part++) { await vi.advanceTimersByTimeAsync(29_000); bytes(); }
    assert.equal(state, "loading");
    await vi.advanceTimersByTimeAsync(30_000);
    assert.equal(state, "failed");
    assert.equal(await unlessQuiet(async () => "model"), "model");
    await vi.advanceTimersByTimeAsync(0);
    assert.equal(vi.getTimerCount(), 0);
  } finally {
    vi.useRealTimers();
  }
});

test("a model asked for early tells of its bytes, is handed over once, and stops with the page", async () => {
  let send;
  const signals = [];
  vi.stubGlobal("fetch", async (_, { signal }) => {
    signals.push(signal);
    return new Response(new ReadableStream({ start(body) { send = body; signal.addEventListener("abort", () => body.error(signal.reason)); } }));
  });
  try {
    const heard = vi.fn();
    askForModel("/one.glb");
    const file = askedModel("/one.glb", heard, new AbortController().signal);
    for (const part of ["gl", "TF"]) {
      await vi.waitFor(() => assert.ok(send));
      send.enqueue(new TextEncoder().encode(part));
    }
    await vi.waitFor(() => assert.equal(heard.mock.calls.length, 2));
    send.close();
    assert.equal(new TextDecoder().decode(await file), "glTF");
    assert.equal(await askedModel("/one.glb", heard, new AbortController().signal), undefined);

    const page = new AbortController();
    askForModel("/two.glb");
    const left = askedModel("/two.glb", heard, page.signal);
    page.abort();
    assert.equal(await left, undefined);
    assert.ok(signals[1].aborted);
  } finally {
    vi.unstubAllGlobals();
  }
});
