import { existsSync } from "node:fs";
import { expect, test } from "vitest";
import { bikeCutout, cutouts } from "./cutouts.ts";

test("every bike cut-out has the smaller copies that the pages offer", () => {
  const files = Object.keys(cutouts).filter(bikeCutout).flatMap((key) => ["", "-280", "-440", "-600"].map((size) => `${key}${size}.webp`));
  expect(files.length).toBeGreaterThan(100);
  expect(files.filter((file) => !existsSync(new URL(`../public/cutouts/${file}`, import.meta.url)))).toEqual([]);
});
