import { expect, test } from "vitest";

import { buildFitLabel, buildPriceAmount, buildWeightLabel, explanationTip, formatWeight, formatWeightNote, specText, type BuildSummary } from "./bench-data";

function makeSummary(overrides: Partial<BuildSummary> = {}): BuildSummary {
  return {
    bike_slug: "trek-fx-2-gen-4",
    bike_name: "Trek FX 2 Gen 4",
    bike_price_vnd: 19_900_000,
    bike_price_varies: false,
    bike_weight_grams: 11_810,
    bike_weight_note: null,
    total_price_vnd: 19_900_000,
    total_weight_grams: 11_810,
    known_weight_grams: null,
    weight_approximate: false,
    missing_price_items: [],
    missing_weight_items: [],
    fit_status: "no_items",
    items: [],
    ...overrides,
  };
}

test("the bench names what it measured instead of the raw key", () => {
  expect(specText("handlebar_clamp_mm: 22.2-31.8", "vi")).toBe("Ngàm kẹp ghi đông (mm): 22.2-31.8");
  expect(specText("handlebar_clamp_mm: 22.2-31.8", "en")).toBe("Handlebar clamp (mm): 22.2-31.8");
  expect(specText("new_key_mm: 30", "en")).toBe("30");
});

test("formatWeight formats grams and kilograms cleanly per locale", () => {
  expect(formatWeight(680, "vi")).toBe("680 g");
  expect(formatWeight(680, "en")).toBe("680 g");
  expect(formatWeight(12_490, "vi")).toBe("12,49 kg");
  expect(formatWeight(12_490, "en")).toBe("12.49 kg");
  expect(formatWeight(12_037, "vi")).toBe("12,037 kg");
  expect(formatWeight(12_037, "en")).toBe("12.037 kg");
  expect(formatWeight(15_000, "vi")).toBe("15 kg");
  expect(formatWeight(10_900, "en")).toBe("10.9 kg");
});

test("buildWeightLabel handles exact, approximate, missing, and unresolved weights", () => {
  expect(buildWeightLabel(makeSummary({ total_weight_grams: 12_490, weight_approximate: false }), "vi")).toBe("12,49 kg");
  expect(buildWeightLabel(makeSummary({ total_weight_grams: 12_490, weight_approximate: true }), "vi")).toBe(
    "~ 12,49 kg (số liệu tham khảo)",
  );
  expect(buildWeightLabel(makeSummary({ total_weight_grams: 12_490, weight_approximate: true }), "en")).toBe(
    "~ 12.49 kg (maker reference)",
  );
  expect(
    buildWeightLabel(
      makeSummary({
        total_weight_grams: null,
        bike_weight_grams: null,
        missing_weight_items: ["Giant Escape Disc 2"],
      }),
      "vi",
    ),
  ).toBe("Chưa biết (thiếu số liệu Giant Escape Disc 2)");
  expect(
    buildWeightLabel(
      makeSummary({
        total_weight_grams: null,
        bike_weight_grams: null,
        bike_weight_note: "from 11.3 kg",
        missing_weight_items: ["Brompton C Line 4-speed"],
      }),
      "en",
    ),
  ).toBe("Unknown (maker reference: from 11.3 kg; missing exact weight for Brompton C Line 4-speed)");
  expect(
    buildWeightLabel(
      makeSummary({
        total_weight_grams: null,
        bike_weight_grams: null,
        bike_weight_note: "from 11.3 kg",
        missing_weight_items: ["Brompton C Line 4-speed"],
      }),
      "vi",
    ),
  ).toBe("Chưa biết (hãng ghi từ 11,3 kg; thiếu số liệu Brompton C Line 4-speed)");
  expect(formatWeightNote("11.2–11.8 kg", "vi")).toBe("11,2–11,8 kg");
  expect(formatWeightNote("from 11.3 kg", "en")).toBe("from 11.3 kg");
  expect(
    buildWeightLabel(
      makeSummary({
        total_weight_grams: null,
        bike_weight_grams: 11_810,
        bike_weight_note: null,
        known_weight_grams: 11_810,
        weight_approximate: true,
        missing_weight_items: ["Giant Escape Fender Set"],
      }),
      "vi",
    ),
  ).toBe("Chưa biết (thiếu số liệu Giant Escape Fender Set)");
});

test("the build price adds rounded line prices and refuses unknown prices", () => {
  expect(buildPriceAmount(19_900_000, [{ price_vnd: 499_000 }], "26000")).toBe(78_457);
  expect(buildPriceAmount(19_900_000, [{ price_vnd: 499_000 }])).toBe(20_399_000);
  expect(buildPriceAmount(19_900_000, [{ price_vnd: null }], "26000")).toBeNull();
  expect(buildPriceAmount(null, [{ price_vnd: 499_000 }], "26000")).toBeNull();
});

test("buildFitLabel returns localized status labels", () => {
  expect(buildFitLabel("no_items", "vi")).toBe("Chưa chọn phụ kiện");
  expect(buildFitLabel("fits", "en")).toBe("Fits");
  expect(buildFitLabel("check_at_store", "vi")).toBe("Hợp thông số, cửa hàng kiểm tra khi lắp");
  expect(buildFitLabel("unknown", "en")).toBe("Some items have unknown fit");
  expect(buildFitLabel("incompatible", "vi")).toBe("Có món không vừa");
});

test("explanationTip returns localized label only when a non-empty tip is present", () => {
  expect(
    explanationTip({ tip: "Baga sau giúp bạn chở đồ đi làm hằng ngày gọn gàng hơn." }, "vi"),
  ).toEqual({
    label: "Gợi ý từ cửa hàng",
    text: "Baga sau giúp bạn chở đồ đi làm hằng ngày gọn gàng hơn.",
  });
  expect(
    explanationTip({ tip: "A rear rack makes daily commuting and carrying work bags easier." }, "en"),
  ).toEqual({
    label: "Shop riding tip",
    text: "A rear rack makes daily commuting and carrying work bags easier.",
  });
  expect(explanationTip({ tip: null }, "vi")).toBeNull();
  expect(explanationTip({ tip: undefined }, "en")).toBeNull();
  expect(explanationTip({ tip: "   " }, "en")).toBeNull();
});
