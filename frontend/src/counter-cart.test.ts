import { expect, test } from "vitest";
import { cashDigits, emptyCart, maxLines, maxQuantity, withItem } from "./counter-cart";

const item = (sku: string) => ({ sku, name_vi: sku, name_en: sku, options: {}, unit_vnd: 10_000, available: 20, exact: true });

test("scanning counts up one line and stops at the limits of an order", () => {
  let cart = emptyCart();
  for (let scan = 0; scan < maxQuantity + 2; scan++) cart = withItem(cart, item("A"));
  expect(cart.lines.map(({ sku, quantity }) => [sku, quantity])).toEqual([["A", maxQuantity]]);
  expect(cart.over).toEqual(["A"]);
  for (let number = 0; number < maxLines + 2; number++) cart = withItem(cart, item(`B${number}`));
  expect(cart.lines).toHaveLength(maxLines);
  // Every item that did not fit is named, also after a later one that did.
  expect(withItem(cart, item("B0")).over).toEqual(["A", `B${maxLines - 1}`, `B${maxLines}`, `B${maxLines + 1}`]);
});

test("an amount keeps its digits, and a scanned bar code is no amount", () => {
  expect(cashDigits("1.250.000 ₫")).toBe("1250000");
  expect(cashDigits("0")).toBe("0");
  expect(cashDigits("007")).toBe("7");
  expect(cashDigits("4006381333931")).toBe("");
});
