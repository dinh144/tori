import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test, vi } from "vitest";
import type { BikeDetail } from "./api";
import { ProductFacts } from "./product-stage";

vi.hoisted(() => vi.stubGlobal("matchMedia", () => ({ matches: false })));

const product: BikeDetail = {
  slug: "giant-escape-disc-2", name: "Giant Escape Disc 2", description: "",
  provenance: {}, category: "city", specs: {}, revision: 1, media: null,
  demo: false, usd_rate: null, card_limit_vnd: 0, variants: [],
};
const estimate = {
  grams: 12_991, source_name: "Trek FX 2 Gen 4",
  source_url: "https://www.trekbikes.com/", accessed_on: "2026-12-16",
};

test.each([
  ["vi", "Cân nặng ước tính"],
  ["en", "Estimated weight"],
] as const)("shows the estimated weight with its comparison item in %s", (locale, label) => {
  const render = (estimatedWeight?: typeof estimate) =>
    renderToStaticMarkup(createElement(ProductFacts, { product, locale, estimatedWeight }));
  const shown = render(estimate);
  expect(shown).toContain(label);
  expect(shown).toContain(`${estimate.grams.toLocaleString(locale)} g`);
  expect(shown).toContain(`href="${estimate.source_url}"`);
  expect(shown).toContain(estimate.source_name);
  expect(render()).not.toContain(label);
});
