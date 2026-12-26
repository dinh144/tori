import { describe, expect, it, test } from "vitest";
import { bigPriceChange, emptySku, keepTyped, readSku, skuChanges, slugFrom, typedSku } from "./sku-form";

const stored = { sku: "DEN-200", size: "", colour: "Đen", price_vnd: 200_000, weight_grams: 1_200 };

describe("the question about a big change", () => {
  test.each([
    [200_000, 300_000, false], [200_000, 300_001, true], [200_000, 100_000, false], [200_000, 99_999, true],
    [200_000, 2_000_000, true], [200_000, 200_000, false], [null, 5_000_000, false], [200_000, null, false], [200_000, undefined, false],
  ])("from %j to %j asks: %j", (before, after, asks) => expect(bigPriceChange(before, after)).toBe(asks));
});

describe("the price field", () => {
  test.each([["500k", 500_000], ["1,5tr", 1_500_000], ["1.250.000 ₫", 1_250_000], ["1000", 1_000], ["1 tỷ", undefined], ["", null]])("reads %j as %j", (text, price) => {
    const { values, wrong } = readSku({ ...emptySku, sku: "AB", price_vnd: text });
    if (price === undefined) expect(wrong.price_vnd).toBe("price");
    else expect([values.price_vnd, wrong.price_vnd]).toEqual([price, undefined]);
  });
  test.each(["999", "0", "1000tr1", "1001tr"])("refuses %j", (text) => expect(readSku({ ...emptySku, sku: "AB", price_vnd: text }).wrong.price_vnd).toBeDefined());
  it("cannot be emptied again", () => expect(readSku({ ...typedSku(stored, "vi"), price_vnd: " " }, stored).wrong).toEqual({ price_vnd: "empty" }));
});

test.each(["vi", "en"] as const)("a stored SKU shown in %s reads back as itself", (locale) => {
  const { values, wrong } = readSku(typedSku(stored, locale), stored);
  expect(wrong).toEqual({});
  expect(skuChanges(stored, values)).toEqual({});
});

test("codes and weights the server would refuse are found first", () => {
  expect(readSku({ ...emptySku, sku: "a b", weight_grams: "8,5" }).wrong).toEqual({ sku: "code", weight_grams: "weight" });
  expect(readSku({ ...emptySku, sku: " den-1 ", weight_grams: "12.500" })).toMatchObject({ values: { sku: "DEN-1", weight_grams: 12_500 }, wrong: {} });
});

test("after someone else saved, only the typed fields keep their text and are sent", () => {
  const now = { ...stored, price_vnd: 250_000, colour: "Đỏ" };
  const typed = keepTyped({ ...typedSku(stored, "vi"), price_vnd: "260k" }, typedSku(stored, "vi"), typedSku(now, "vi"));
  expect(typed).toMatchObject({ price_vnd: "260k", colour: "Đỏ" });
  expect(skuChanges(now, readSku(typed, now).values)).toEqual({ price_vnd: 260_000 });
});

test("a page address comes from the name", () => {
  expect(slugFrom(" Đèn trước, 200 lm! ")).toBe("den-truoc-200-lm");
  expect(slugFrom("???")).toBe("");
});
