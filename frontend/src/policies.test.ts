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

test("privacy page keeps five sections and names every external recipient in both languages", () => {
  expect(privacyText.vi.sections.length).toBe(5);
  expect(privacyText.en.sections.length).toBe(5);
  for (const locale of ["vi", "en"] as const) {
    const recipients = privacyText[locale].sections[2][1].join(" ");
    for (const name of ["Stripe", "SePay", "Mailtrap", "Google", "Facebook", "Anthropic", "AI"]) {
      expect(recipients).toContain(name);
    }
  }
});

test("privacy names the contact taken for a test ride, how it is counted and when it goes", () => {
  for (const [locale, word] of [["vi", "thử xe"], ["en", "test ride"]] as const) {
    const lines = privacyText[locale].sections.flatMap(([, items]) => [...items]).filter((line) => line.includes(word));
    expect(lines.length, locale).toBe(3);
  }
});
