import { expect, test } from "vitest";

import { formatSavedAddress, mergeServedProvinces } from "./saved-addresses";

test("formatSavedAddress formats Vietnamese and English provinces with and without wards", () => {
  const provinces = [
    { code: "ho-chi-minh", name_vi: "Thành phố Hồ Chí Minh", name_en: "Ho Chi Minh City", wards: ["Phường Sài Gòn"] },
    { code: "custom-zone", name_vi: "Khu vực thử", name_en: "Test zone", wards: [] },
  ];

  expect(
    formatSavedAddress({ locality: "ho-chi-minh", ward: "Phường Sài Gòn", street: "12 Lê Lợi" }, provinces, "vi"),
  ).toBe("12 Lê Lợi, Phường Sài Gòn, Thành phố Hồ Chí Minh");

  expect(
    formatSavedAddress({ locality: "ho-chi-minh", ward: "Phường Sài Gòn", street: "12 Lê Lợi" }, provinces, "en"),
  ).toBe("12 Lê Lợi, Phường Sài Gòn, Ho Chi Minh City");

  expect(
    formatSavedAddress({ locality: "custom-zone", ward: null, street: "99 Đường Thử" }, provinces, "vi"),
  ).toBe("99 Đường Thử, Khu vực thử");

  expect(
    formatSavedAddress({ locality: "unknown-code", ward: null, street: "1 Test St" }, provinces, "en"),
  ).toBe("1 Test St, unknown-code");

  expect(
    formatSavedAddress({ locality: "da-nang", ward: "Phường Hải Châu", street: "55 Bạch Đằng" }, provinces, "vi"),
  ).toBe("55 Bạch Đằng, Phường Hải Châu, Thành phố Đà Nẵng");
});

test("mergeServedProvinces keeps served known provinces and extra named zones", () => {
  const merged = mergeServedProvinces([
    { locality: "ha-noi", name_vi: "Thành phố Hà Nội", name_en: "Hanoi City" },
    { locality: "extra-zone", name_vi: "Vùng mở rộng", name_en: "Extended zone" },
    { locality: "nameless-zone", name_vi: null, name_en: null },
  ]);

  expect(merged.map((item) => item.code)).toEqual(["ha-noi", "extra-zone"]);
  expect(merged[0].wards.length).toBeGreaterThan(0);
  expect(merged[1]).toEqual({ code: "extra-zone", name_vi: "Vùng mở rộng", name_en: "Extended zone", wards: [] });
});
