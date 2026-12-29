import { expect, test } from "vitest";
import {
  gradeLabels,
  inspectionParts,
  inspectionRatings,
  preOwnedFailure,
  preOwnedTag,
  warrantyLabel,
} from "./pre-owned-words";

const vietnamese = /[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]/i;
const snakeCode = /\b[a-z]+(?:_[a-z]+)+\b/;

test("grade, inspection part, and rating labels are cleanly translated in both languages", () => {
  const pairs: [string, string][] = [
    ...Object.values(gradeLabels).map(({ vi, en }) => [vi, en] as [string, string]),
    ...inspectionParts.map(({ vi, en }) => [vi, en] as [string, string]),
    ...Object.values(inspectionRatings).map(({ vi, en }) => [vi, en] as [string, string]),
  ];
  for (const [vi, en] of pairs) {
    expect(vi.trim()).not.toBe("");
    expect(en.trim()).not.toBe("");
    expect(vi).not.toBe(en);
    expect(en).not.toMatch(vietnamese);
    expect(vi).not.toMatch(snakeCode);
    expect(en).not.toMatch(snakeCode);
  }
});

test("warranty, tag, and failure messages keep each language clean", () => {
  for (const months of [0, 6, 12]) {
    const vi = warrantyLabel(months, "vi");
    const en = warrantyLabel(months, "en");
    expect(vi).not.toBe(en);
    expect(en).not.toMatch(vietnamese);
    expect(vi).not.toMatch(snakeCode);
    expect(en).not.toMatch(snakeCode);
  }
  expect(preOwnedTag("TI-26-ABC123", "vi")).toBe("Xe cũ đã kiểm tra · TI-26-ABC123");
  expect(preOwnedTag("TI-26-ABC123", "en")).toBe("Inspected pre-owned · TI-26-ABC123");

  for (const code of [
    "sku_taken",
    "trade_in_not_received",
    "trade_in_wrong_store",
    "trade_in_already_listed",
    "pre_owned_changed",
    "pre_owned_sold",
    "pre_owned_single_unit",
    "category_retired",
    "brand_retired",
    "unknown_store",
    undefined,
  ]) {
    const vi = preOwnedFailure(code, "vi");
    const en = preOwnedFailure(code, "en");
    expect(vi).not.toBe(en);
    expect(en).not.toMatch(vietnamese);
    expect(vi).not.toMatch(snakeCode);
    expect(en).not.toMatch(snakeCode);
  }
});
