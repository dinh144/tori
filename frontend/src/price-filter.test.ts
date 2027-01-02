import { expect, test } from "vitest";
import { priceRangeChanges } from "./price-filter";

test("a USD handle cannot cross the exact dong bound behind the other handle", () => {
  expect(priceRangeChanges("", "24990000", 8000, [0, 1000], [1000, 1000], "25000"))
    .toEqual({ min_price_vnd: "24990000" });
  expect(priceRangeChanges("25010000", "", 8000, [1000, 8000], [1000, 1000], "25000"))
    .toEqual({ max_price_vnd: "25010000" });
});

test("moving a handle in dong preserves the other bound and the endpoints clear a filter", () => {
  expect(priceRangeChanges("1200001", "5000000", 8000000, [1200001, 5000000], [1200001, 4000000]))
    .toEqual({ max_price_vnd: "4000000" });
  expect(priceRangeChanges("1200001", "5000000", 8000000, [1200001, 5000000], [0, 8000000]))
    .toEqual({ min_price_vnd: "", max_price_vnd: "" });
});
