import assert from "node:assert/strict";
import { test } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { EmptySection } from "./launch-empty";

test("explains an empty section and offers the next step", () => {
  for (const [section, explanation, destination] of [
    ["products", /Chưa có sản phẩm để bình chọn/, "/launch?section=builds"],
    ["builds", /Chưa có xe được duyệt/, "/bench"],
  ]) {
    const html = renderToStaticMarkup(createElement(MemoryRouter, null, createElement(EmptySection, { section, locale: "vi" })));
    assert.match(html, explanation);
    assert.ok(html.includes(`href="${destination}"`));
  }
});
