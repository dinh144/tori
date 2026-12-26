import { expect, test } from "vitest";

import { policyCopy } from "./policies";
import { policyLinks } from "./policy-links";
import { privacyText } from "./privacy";

test("policyLinks exposes all four routes with bilingual labels", () => {
  expect(policyLinks.map(([path]) => path)).toEqual(["terms", "shipping", "returns", "privacy"]);
  for (const [, label] of policyLinks) {
    expect(label.vi.trim().length).toBeGreaterThan(0);
    expect(label.en.trim().length).toBeGreaterThan(0);
  }
});

test("terms, shipping, and returns copy match between Vietnamese and English", () => {
  for (const slug of ["terms", "shipping", "returns"] as const) {
    const { vi, en } = policyCopy[slug];
    expect(vi.title.trim().length).toBeGreaterThan(0);
    expect(en.title.trim().length).toBeGreaterThan(0);
    expect(vi.intro.trim().length).toBeGreaterThan(0);
    expect(en.intro.trim().length).toBeGreaterThan(0);
    expect(vi.sections.length).toBe(en.sections.length);
    for (let i = 0; i < vi.sections.length; i++) {
      expect(vi.sections[i][0].trim().length).toBeGreaterThan(0);
      expect(en.sections[i][0].trim().length).toBeGreaterThan(0);
      expect(vi.sections[i][1].length).toBe(en.sections[i][1].length);
    }
  }
});

test("privacy page keeps four sections and names every external recipient in both languages", () => {
  expect(privacyText.vi.sections.length).toBe(4);
  expect(privacyText.en.sections.length).toBe(4);
  for (const locale of ["vi", "en"] as const) {
    const recipients = privacyText[locale].sections[1][1].join(" ");
    for (const name of ["Stripe", "Mailtrap", "Google", "Facebook", "Anthropic", "AI", "YouTube", "Vimeo"]) {
      expect(recipients).toContain(name);
    }
  }
  expect(privacyText.vi.sections[0][1].join(" ")).toContain("Mục vừa xem");
  expect(privacyText.en.sections[0][1].join(" ")).toContain("Recently viewed");
  expect(privacyText.vi.sections[0][1].join(" ")).toContain("Sổ địa chỉ");
  expect(privacyText.en.sections[0][1].join(" ")).toContain("Address book");
});

test("privacy names the contact taken for a test ride, how it is counted and when it goes", () => {
  for (const [locale, word] of [["vi", "thử xe"], ["en", "test ride"]] as const) {
    const lines = privacyText[locale].sections.flatMap(([, items]) => [...items]).filter((line) => line.includes(word));
    expect(lines.length, locale).toBe(3);
  }
});
