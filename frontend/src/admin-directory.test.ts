import { expect, test } from "vitest";

import { hasUnsaved } from "./admin-directory";

const item = { code: "rain-cape", name_vi: "Áo mưa", name_en: "Rain cape", votes: 3, reason_vi: null };

test("only typed words that the entry does not have yet are unsaved", () => {
  expect(hasUnsaved(["", "  "], item)).toBe(false);
  expect(hasUnsaved(["Áo mưa", "Rain cape "], item)).toBe(false);
  expect(hasUnsaved(["Áo mưa dài", "Rain cape"], item)).toBe(true);
  expect(hasUnsaved(["Hết hàng ở nhà cung cấp", ""], item)).toBe(true);
  expect(hasUnsaved(["", ""])).toBe(false);
  expect(hasUnsaved(["ao-mua", ""])).toBe(true);
});
