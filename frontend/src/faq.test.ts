import { expect, test } from "vitest";
import { faq } from "./faq";
import { pathTitle } from "./page-title";
import { policyLinks } from "./policy-links";

test("both languages answer the same questions with the same links", () => {
  const [vi, en] = [faq("vi"), faq("en")];
  expect(vi.map(({ links }) => links.map(([path]) => path))).toEqual(en.map(({ links }) => links.map(([path]) => path)));
  for (const { question, answer, links } of [...vi, ...en]) {
    expect(question).toMatch(/\?$/);
    expect(answer).toMatch(/\.$/);
    for (const [path] of links) expect(pathTitle(path, "vi"), path).toBeTruthy();
  }
  // Each policy page is one of the ways on.
  const paths = vi.flatMap(({ links }) => links.map(([path]) => path));
  for (const [slug] of policyLinks) expect(paths).toContain(`/${slug}`);
});

test("only questions in the selected topic are shown in either language", () => {
  for (const locale of ["vi", "en"] as const) {
    expect(faq(locale, "shipping").map(({ links }) => links[0][0])).toEqual(["/shipping", "/stores"]);
    expect(faq(locale, "account").map(({ links }) => links[0][0])).toEqual(["/privacy"]);
    expect(faq(locale, "unknown")).toEqual(faq(locale));
  }
});
