import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "vitest";

import { theme } from "./theme.ts";

const stylesheet = readFileSync(new URL("./tokens.css", import.meta.url), "utf8");
const palettes = stylesheet.matchAll(/color-scheme: (light|dark);([^}]+)/g);

function luminance(hex) {
  assert.match(hex, /^#[0-9a-f]{6}$/i);
  const [red, green, blue] = hex.slice(1).match(/../g).map((pair) => {
    const channel = parseInt(pair, 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

const byMode = new Map(Array.from(palettes, ([, mode, css]) => [
  mode, new Map(Array.from(css.matchAll(/--([\w-]+): (#[\da-f]+|var\(--[\w-]+\));/gi), ([, name, value]) => [name, value])),
]));
/** The colour of a token; dark keeps the light value of what it does not set. */
function colour(mode, name) {
  const value = byMode.get(mode).get(name) ?? byMode.get("light").get(name);
  const alias = value?.match(/^var\(--([\w-]+)\)$/)?.[1];
  const [, light, dark] = theme.tokens[`--${alias}`]?.match(/^light-dark\((#[\da-f]+), (#[\da-f]+)\)$/i) ?? [];
  if (light) return mode === "dark" ? dark : light;
  return alias ? colour(mode, alias) : value;
}

test("home sky colours keep their text readable", () => {
  const home = readFileSync(new URL("./home.css", import.meta.url), "utf8");
  const [light, dark] = Array.from(home.matchAll(/\.home \{ (--sky-road[^}]+)\}/g), ([, css]) => Array.from(css.matchAll(/#[\da-f]{6}/gi), ([hex]) => hex));
  for (const [mode, skies] of [["light", light], ["dark", dark]]) {
    assert.equal(skies.length, 5);
    for (const sky of skies) for (const ink of ["text", "muted"]) {
      const [a, b] = [luminance(colour(mode, ink)), luminance(sky)];
      const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      assert.ok(ratio >= 4.5, `${mode} ${ink} / ${sky}: ${ratio.toFixed(2)}:1`);
    }
  }
});

for (const mode of ["light", "dark"]) {
  test(`${mode} palette meets text and control contrast`, () => {
    assert.ok(byMode.has(mode));
    const surfaces = ["surface", "panel", "header"];
    const text = [
      ...surfaces.flatMap((background) => ["text", "muted", "inverse"].map((ink) => [ink, background])),
      ["text", "stage"],
      ["on-inverse", "inverse"],
      ["on-wheel", "wheel"],
      ["on-wheel-soft", "wheel"],
      ["rim", "wheel"],
      ["on-rim", "rim"],
      ["on-chosen", "chosen"],
      ["destructive", "panel"],
      ["destructive", "surface"],
    ];
    const controls = [
      ...surfaces.flatMap((background) => ["border", "inverse"].map((ink) => [ink, background])),
      ["inverse", "stage"],
      ["text", "panel"],
    ];

    for (const [pairs, minimum] of [[text, 4.5], [controls, 3]]) {
      let lowest = Infinity;
      for (const [foreground, background] of pairs) {
        const a = luminance(colour(mode, foreground));
        const b = luminance(colour(mode, background));
        const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
        assert.ok(ratio >= minimum, `${mode} ${foreground} / ${background}: ${ratio.toFixed(2)}:1 < ${minimum}:1`);
        lowest = Math.min(lowest, ratio);
      }
      console.log(`${pairs.length} pairs at ${minimum}:1 minimum, lowest ${lowest.toFixed(2)}:1`);
    }
  });
}

test("the shared controls use the responsive target and a distinct danger palette", () => {
  assert.match(stylesheet, /--control-height: 44px/);
  assert.match(stylesheet, /--control-height: 48px/);
  const source = readFileSync(new URL("./theme.ts", import.meta.url), "utf8");
  assert.match(source, /minHeight: "var\(--control-height\)"/);
  assert.match(source, /"variant:destructive": \{[^}]*backgroundColor: "var\(--destructive\)"/);
  assert.match(source, /"variant:ghost": \{[^}]*borderColor: "transparent"/);
});
