import { beforeEach, expect, test, vi } from "vitest";
import type { BikeDetail, CartLine } from "./api";
import { clearSaved, keepForLater, readSaved, savedNow, takeSaved } from "./saved-for-later";

const line = (sku: string, quantity = 1, more: Partial<CartLine> = {}): CartLine => ({
  bike_unit_id: null, sku, product_slug: "helmet", name_vi: "Mũ", name_en: "Helmet", options: { size: "M" }, quantity, unit_vnd: 500_000,
  unit_usd_minor: 2000, weight_grams: 300, includes_bike: false, stock: [{ store_id: 1, available: 9 }], ...more,
});
const product = (more: Partial<BikeDetail["variants"][number]> = {}) => ({
  variants: [{ sku: "a", price_vnd: 500_000, price_usd_minor: 2000, available: 9, ...more }],
}) as BikeDetail;

let store: Map<string, string>;
beforeEach(() => {
  store = new Map();
  vi.stubGlobal("window", { dispatchEvent: () => true });
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => { store.set(key, value); },
    removeItem: (key: string) => { store.delete(key); },
  });
});

test("keeps lines, adds up the same version and gives a part of it back", () => {
  expect(keepForLater(line("a", 2))).toBe(true);
  expect(keepForLater(line("b"))).toBe(true);
  expect(keepForLater(line("a", 3, { unit_vnd: 600_000 }))).toBe(true);
  expect(readSaved().map(({ sku, quantity, unit_vnd }) => [sku, quantity, unit_vnd])).toEqual([["a", 5, 600_000], ["b", 1, 500_000]]);
  // Stock is asked for again, never kept.
  expect(readSaved()[0]).not.toHaveProperty("stock");
  takeSaved("a", 4);
  expect(readSaved().map(({ sku, quantity }) => [sku, quantity])).toEqual([["a", 1], ["b", 1]]);
  takeSaved("a", 1);
  expect(readSaved().map(({ sku }) => sku)).toEqual(["b"]);
  clearSaved();
  expect(readSaved()).toEqual([]);
});

test("says when the browser keeps nothing, so that the line stays in the cart", () => {
  vi.stubGlobal("localStorage", { getItem: () => { throw new Error("off"); }, setItem: () => { throw new Error("full"); }, removeItem: () => { throw new Error("off"); } });
  expect(keepForLater(line("a"))).toBe(false);
  expect(readSaved()).toEqual([]);
  expect(clearSaved).not.toThrow();
});

test("leaves out what is no saved line", () => {
  for (const broken of ["{", "{}", "null", JSON.stringify([null, 1, { sku: "a" }, { ...line("a"), quantity: 0 }, { ...line("a"), quantity: "2" }, { ...line("a"), options: null }, { ...line("a"), unit_vnd: "1" }])]) {
    store.set("tori-saved-for-later", broken);
    expect(readSaved(), broken).toEqual([]);
  }
});

test("moves no more than the shop has and one line may hold", () => {
  const movable = (quantity: number, inCart: number, more = {}) => savedNow(line("a", quantity), product(more), inCart, "VND").movable;
  expect(movable(3, 0)).toBe(3);
  expect(movable(3, 0, { available: 2 })).toBe(2);
  expect(movable(3, 1, { available: 2 })).toBe(1);
  expect(movable(3, 9, { available: 40 })).toBe(1);
  expect(movable(3, 10, { available: 40 })).toBe(0);
  expect(movable(3, 5, { available: 2 })).toBe(0);
  expect(movable(1, 0, { available: 0 })).toBe(0);
  expect(movable(1, 0, { price_vnd: null })).toBe(0);
});

test("tells a changed price in the shown currency and a version that is gone", () => {
  const now = (more: object, currency: "VND" | "USD" = "VND", saved = line("a")) => savedNow(saved, product(more), 0, currency).repriced;
  expect(now({})).toBe(false);
  expect(now({ price_vnd: 450_000 })).toBe(true);
  expect(now({ price_vnd: 450_000 }, "USD")).toBe(false);
  expect(now({ price_usd_minor: 1900 }, "USD")).toBe(true);
  // Without one of the two prices there is nothing to compare.
  expect(now({ price_vnd: null })).toBe(false);
  expect(now({}, "VND", line("a", 1, { unit_vnd: null }))).toBe(false);
  expect(savedNow(line("gone"), product(), 0, "VND")).toEqual({ variant: undefined, movable: 0, repriced: false });
  expect(savedNow(line("a"), undefined, 0, "VND").variant).toBeUndefined();
});
