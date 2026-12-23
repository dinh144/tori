import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { runnerImport } from "vite";

test("explains an empty section instead of leaving it blank", async () => {
  // The same "@/" paths as in vite.config.ts, which this import does not read.
  const { module } = await runnerImport("./src/launch.tsx", { resolve: { tsconfigPaths: true } });
  for (const [section, explanation] of [["products", /Chưa có sản phẩm nào/], ["builds", /Chưa có xe nào/]]) {
    const html = renderToStaticMarkup(createElement(module.LaunchCards, { section, items: [], locale: "vi" }));
    assert.match(html, explanation);
  }
});
