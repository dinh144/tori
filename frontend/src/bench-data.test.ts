import { expect, test } from "vitest";

import { specText } from "./bench-data";

test("the bench names what it measured instead of the raw key", () => {
  expect(specText("handlebar_clamp_mm: 22.2-31.8", "vi")).toBe("Ngàm kẹp ghi đông (mm): 22.2-31.8");
  expect(specText("handlebar_clamp_mm: 22.2-31.8", "en")).toBe("Handlebar clamp (mm): 22.2-31.8");
  expect(specText("new_key_mm: 30", "en")).toBe("30");
});
