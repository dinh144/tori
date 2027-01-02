import { expect, test } from "vitest";
import { cashDigits, cashText, emptyCart, maxLines, maxQuantity, withItem, withSaleCart } from "./counter-cart";

const item = (sku: string) => ({ sku, name_vi: sku, name_en: sku, options: {}, unit_vnd: 10_000, available: 20, exact: true });

test("customer details and cash belong only to the current unsent basket", () => {
  const cart = withItem(emptyCart(), item("A"));
  const contact = { name: "Customer A", email: "first@example.test", phone: "0123456789" };
  const draft = { cart, contact, received: "10000" };
  expect(withSaleCart(draft, withItem(cart, item("B")))).toMatchObject({ contact, received: "10000" });
  for (const next of [emptyCart(), { ...cart, lines: [] }, withItem(emptyCart(), item("A")), { ...cart, sent: true }]) {
    const cleared = withSaleCart(draft, next);
    expect(cleared).toEqual({ cart: next, contact: { name: "", email: "", phone: "" }, received: "" });
    expect(withSaleCart(cleared, { ...cart, sent: false }).contact.email).toBe("");
  }
});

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

test("an amount can be typed as in the price filter, and plain digits are grouped as they come", () => {
  const typed = (text: string, locale: "vi" | "en" = "vi") => [...text].reduce((shown, key) => cashText(shown + key, shown, locale), "");
  expect(typed("5000000")).toBe("5.000.000");
  expect(typed("5000000", "en")).toBe("5,000,000");
  expect(cashText("4006381333931", "", "vi")).toBe("");
  for (const text of ["500k", "1,5tr", "1.5 triệu", "2tr"]) expect(typed(text)).toBe(text);
  expect(["500k", "1,5tr", "1.5 triệu", "2tr"].map(cashDigits)).toEqual(["500000", "1500000", "1500000", "2000000"]);
  // Half a number is no amount, not ten times one.
  expect(cashDigits(typed("1,5"))).toBe("");
  // Taking a digit away groups the rest again.
  expect(cashText("1.25", "1.250", "vi")).toBe("125");
});
