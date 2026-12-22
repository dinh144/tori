import assert from "node:assert/strict";
import test from "node:test";
import { chooseVariant, filterSizes, optionText, pairedVariant, sizeRange, sortSizes, variantChoices } from "./variant-choices.ts";

const variant = (size, finish, available = 1) => ({ sku: `${size}-${finish}`, options: { size, finish }, available, purchasable: available > 0 });
const variants = [variant("S", "Red"), variant("M", "Red"), variant("M", "Blue", 0), variant("L", "Blue")];

test("asks for the colour first and the size last", () => {
  assert.deepEqual(variantChoices(variants), [
    { key: "finish", values: ["Red", "Blue"] },
    { key: "size", values: ["S", "M", "L"] },
  ]);
  assert.deepEqual(variantChoices([variant("M", "standard")]), [{ key: "size", values: ["M"] }]);
  assert.deepEqual(variantChoices([{ ...variant("", ""), options: {} }]), []);
});

test("tells an impossible pair from one that is out of stock", () => {
  const [smallRed, mediumRed, mediumBlue] = variants;
  assert.equal(pairedVariant(variants, smallRed, "finish", "Blue"), undefined);
  assert.equal(pairedVariant(variants, mediumRed, "finish", "Blue"), mediumBlue);
});

test("keeps the size with the new colour, or moves to one that can be bought", () => {
  const [smallRed, mediumRed, mediumBlue, largeBlue] = variants;
  assert.equal(chooseVariant(variants, mediumRed, "finish", "Blue"), mediumBlue);
  assert.equal(chooseVariant(variants, smallRed, "finish", "Blue"), largeBlue);
});

test("puts sizes in order and leaves unknown ones alone", () => {
  assert.deepEqual(sortSizes(["XS", "L", "XL", "S", "M", "M/L"]), ["XS", "S", "M", "M/L", "L", "XL"]);
  assert.deepEqual(sortSizes(["High", "Low", "Mid"]), ["Low", "Mid", "High"]);
  assert.deepEqual(sortSizes(["56", "49", "100"]), ["49", "56", "100"]);
  assert.deepEqual(sortSizes(["OSFM", "M/L 53-61CM"]), ["OSFM", "M/L 53-61CM"]);
});

test("names the options of a cart line", () => {
  assert.equal(optionText({ size: "M", finish: "Bronze" }, "vi"), "Cỡ M, Bronze");
  assert.equal(optionText({ size: "Mid handlebar", finish: "standard" }, "vi"), "Tay lái Vừa");
  assert.equal(optionText({ size: "OSFM", finish: "150mm" }, "en"), "One size, Width 150mm");
  assert.equal(optionText({ size: "Small" }, "vi"), "Cỡ S");
  assert.equal(optionText({}, "vi"), "");
});

test("turns the sizes of a list into filter buttons", () => {
  assert.deepEqual(filterSizes(["XL", "Small", "56", "S", "OSFM", "High handlebar", "Low", "49", "UY (50", "High"], "vi").map(({ label }) => label), ["S", "XL", "49", "56", "Thấp", "Cao"]);
  assert.deepEqual(filterSizes(["Small", "S", "High", "High handlebar"], "en").map(({ values }) => values), [["Small", "S"], ["High", "High handlebar"]]);
});

test("sums up the sizes of a product", () => {
  assert.equal(sizeRange(["XL", "S", "M"], "vi"), "Cỡ S đến XL");
  assert.equal(sizeRange(["Low handlebar", "High handlebar", "Mid handlebar"], "vi"), "Tay lái: Thấp, Vừa, Cao");
  assert.equal(sizeRange(["OSFM"], "en"), "One size");
  assert.equal(sizeRange(["M", "M/L 53-61CM"], "en"), "2 sizes");
});
