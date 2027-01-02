import assert from "node:assert/strict";
import { test } from "vitest";
import { chooseVariant, filterSizes, finishName, isRealSize, optionText, pairedVariant, sizeName, sizeRange, sortSizes, variantChoices } from "./variant-choices.ts";

test("plain finish labels are translated without changing manufacturer finishes", () => {
  assert.equal(finishName("Purple", "vi"), "Tím");
  assert.equal(finishName("Green", "vi"), "Xanh lá");
  assert.equal(finishName("Purple", "en"), "Purple");
  assert.equal(finishName("Racing Green", "vi"), "Racing Green");
});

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

test("tells a size from the mark of a product with one size", () => {
  for (const size of ["S/M", "L/XL", "M/L", "ML", "M (54)", "S/M (51-57)", "L (29\")", "Regular", "XXXL", "56", "M/L 53-61CM", "Small", "Low handlebar"]) assert.equal(isRealSize(size), true, size);
  for (const size of ["OSFM", "Unisize", "One Size", "Black", "Black/Red", "UY (50", "S/", "Matte Black (M)", ""]) assert.equal(isRealSize(size), false, size);
  assert.equal(optionText({ size: "S/M", finish: "Red" }, "en"), "Size S/M, Red");
  assert.equal(optionText({ size: "M (54)" }, "vi"), "Cỡ M (54)");
  assert.equal(sizeRange(["S/M"], "vi"), "Cỡ S/M");
});

test("turns the sizes of a list into filter buttons", () => {
  assert.deepEqual(filterSizes(["XL", "Small", "56", "S", "OSFM", "High handlebar", "Low", "49", "UY (50", "High"], "vi").map(({ label }) => label), ["S", "XL", "49", "56", "Thấp", "Cao"]);
  assert.deepEqual(filterSizes(["Small", "S", "High", "High handlebar"], "en").map(({ values }) => values), [["Small", "S"], ["High", "High handlebar"]]);
});

test("keeps unfamiliar bike sizes selectable without changing the gear size list", () => {
  const sizes = ["M", "High handlebar", "27.5″", "Unisize"];
  assert.deepEqual(filterSizes(sizes, "vi", true).map(({ label }) => label), ["M", "27.5″", "Unisize", "Cao"]);
  assert.deepEqual(filterSizes(sizes, "en").map(({ label }) => label), ["M", "High"]);
});

test("gives one filter button to a size written in two ways, up to 3XL", () => {
  assert.deepEqual(filterSizes(["3XL", "XXL", "ML", "XXS", "2XL", "L", "M/L", "2XS", "XS"], "en"), [
    { label: "2XS", values: ["XXS", "2XS"] }, { label: "XS", values: ["XS"] }, { label: "M/L", values: ["ML", "M/L"] },
    { label: "L", values: ["L"] }, { label: "2XL", values: ["XXL", "2XL"] }, { label: "3XL", values: ["3XL"] },
  ]);
  assert.deepEqual(sortSizes(["2XL", "3XL", "S", "2XS", "XL"]), ["2XS", "S", "XL", "2XL", "3XL"]);
});

test("writes a size on cards and product pages as the filter does", () => {
  assert.deepEqual(["XXS", "ML", "XXL", "XXXL", "2XL", "M"].map((size) => sizeName(size, "vi")), ["2XS", "M/L", "2XL", "3XL", "2XL", "M"]);
  assert.equal(sizeRange(["XXL", "XS", "M"], "en"), "Sizes XS to 2XL");
  assert.equal(optionText({ size: "ML", finish: "Red" }, "en"), "Size M/L, Red");
  // The stored value stays as the maker writes it.
  assert.deepEqual(variantChoices([variant("ML", "Red")])[1], { key: "size", values: ["ML"] });
});

test("sums up the sizes of a product", () => {
  assert.equal(sizeRange(["XL", "S", "M"], "vi"), "Cỡ S đến XL");
  assert.equal(sizeRange(["Low handlebar", "High handlebar", "Mid handlebar"], "vi"), "Tay lái: Thấp, Vừa, Cao");
  assert.equal(sizeRange(["OSFM"], "en"), "One size");
  assert.equal(sizeRange(["M", "M/L 53-61CM"], "en"), "2 sizes");
});
