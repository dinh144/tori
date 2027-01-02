import { describe, expect, it } from "vitest";
import {
  interfaceList,
  parseOptionalCoords,
  validateSizeRuleDrafts,
  type SizeRuleDraft,
} from "./admin-catalogue-fit-helpers";
import { findBrandLogo } from "./brand-logos";

const baseRule: SizeRuleDraft = {
  size: "S",
  min_cm: "160",
  max_cm: "170",
  source_url: "https://www.giant-bicycles.com/us/escape-disc-2",
  chart_version: "2026-v1",
  region: "US",
  model_year: "2026",
  verified_on: "2026-12-25",
};

describe("validateSizeRuleDrafts", () => {
  it("accepts contiguous ranges sorted in any order", () => {
    const result = validateSizeRuleDrafts(
      [
        { ...baseRule, size: "M", min_cm: "170", max_cm: "180" },
        baseRule,
        { ...baseRule, size: "L", min_cm: "180", max_cm: "190" },
      ],
      true,
    );
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.sorted.map((item) => item.size)).toEqual(["S", "M", "L"]);
    }
  });

  it("rejects overlapping ranges with bilingual message", () => {
    const result = validateSizeRuleDrafts(
      [baseRule, { ...baseRule, size: "M", min_cm: "168", max_cm: "180" }],
      true,
    );
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.kind).toBe("overlap");
      expect(result.sizes).toEqual(["S", "M"]);
      expect(result.message).toContain("chồng chéo");
    }
  });

  it("rejects gaps between ranges", () => {
    const result = validateSizeRuleDrafts(
      [baseRule, { ...baseRule, size: "M", min_cm: "172", max_cm: "182" }],
      false,
    );
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.kind).toBe("gap");
      expect(result.sizes).toEqual(["S", "M"]);
      expect(result.message).toContain("gap");
    }
  });

  it("rejects reversed, empty, out-of-range bounds, duplicates, and bad URLs", () => {
    expect(validateSizeRuleDrafts([{ ...baseRule, size: "  " }], true).ok).toBe(false);
    expect(validateSizeRuleDrafts([{ ...baseRule, min_cm: "170", max_cm: "170" }], true).ok).toBe(false);
    expect(validateSizeRuleDrafts([{ ...baseRule, min_cm: "40", max_cm: "160" }], true).ok).toBe(false);
    expect(validateSizeRuleDrafts([{ ...baseRule, min_cm: "160", max_cm: "260" }], true).ok).toBe(false);
    expect(validateSizeRuleDrafts([{ ...baseRule, source_url: "ftp://example.com" }], false).ok).toBe(false);
    expect(validateSizeRuleDrafts([{ ...baseRule, model_year: "1980" }], false).ok).toBe(false);
    expect(validateSizeRuleDrafts([{ ...baseRule, region: "" }], false).ok).toBe(false);
    const dup = validateSizeRuleDrafts(
      [baseRule, { ...baseRule, size: "s", min_cm: "170", max_cm: "180" }],
      true,
    );
    expect(dup.ok).toBe(false);
    if (!dup.ok) expect(dup.kind).toBe("duplicate_size");
  });

  it("rejects sizes missing from allowedSizes and normalizes casing", () => {
    const unknownVi = validateSizeRuleDrafts([{ ...baseRule, size: "XL" }], true, ["S", "M"]);
    expect(unknownVi.ok).toBe(false);
    if (!unknownVi.ok) {
      expect(unknownVi.kind).toBe("unknown_size");
      expect(unknownVi.message).toContain("không tồn tại");
    }

    const unknownEn = validateSizeRuleDrafts([{ ...baseRule, size: "XL" }], false, []);
    expect(unknownEn.ok).toBe(false);
    if (!unknownEn.ok) {
      expect(unknownEn.kind).toBe("unknown_size");
      expect(unknownEn.message).toContain("does not exist");
    }

    const normalized = validateSizeRuleDrafts([{ ...baseRule, size: "s" }], false, ["S", "M"]);
    expect(normalized.ok).toBe(true);
    if (normalized.ok) {
      expect(normalized.sorted[0].size).toBe("S");
    }
  });

  it("accepts an empty chart to clear all rules", () => {
    expect(validateSizeRuleDrafts([], true)).toEqual({ ok: true, sorted: [] });
  });
});

describe("parseOptionalCoords", () => {
  it("returns null when all coordinates are blank", () => {
    expect(parseOptionalCoords("", " ", "", true)).toEqual({ ok: true, value: null });
  });

  it("parses valid coordinates in [-10, 10]", () => {
    expect(parseOptionalCoords("0.5", "0.85", "-0.1", false)).toEqual({
      ok: true,
      value: [0.5, 0.85, -0.1],
    });
  });

  it("rejects partial or out-of-range coordinates", () => {
    expect(parseOptionalCoords("0.5", "", "0.1", true).ok).toBe(false);
    expect(parseOptionalCoords("11", "0", "0", false).ok).toBe(false);
    expect(parseOptionalCoords("abc", "0", "0", false).ok).toBe(false);
  });
});

describe("findBrandLogo", () => {
  it("matches exact, case-changed, and padded names while rejecting actual renames", () => {
    expect(findBrandLogo("Giant")?.[0]).toBe("giant.svg");
    expect(findBrandLogo("GIANT")?.[0]).toBe("giant.svg");
    expect(findBrandLogo(" Trek ")?.[0]).toBe("trek.svg");
    expect(findBrandLogo("Giant Vietnam")).toBeUndefined();
    expect(findBrandLogo("")).toBeUndefined();
    expect(findBrandLogo(null)).toBeUndefined();
  });
});

describe("interfaceList", () => {
  it("contains all 15 supported mounting interfaces", () => {
    expect(interfaceList).toHaveLength(15);
    expect(interfaceList).toContain("handlebar_clamp");
    expect(interfaceList).toContain("valve");
  });
});
