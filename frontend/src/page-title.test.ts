import { expect, it } from "vitest";
import { pathTitle } from "./page-title";
import { policyLinks } from "./policy-links";

it("names the tab of every policy page", () => {
  for (const [slug, label] of policyLinks) {
    expect(pathTitle(`/${slug}`, "vi"), slug).toBe(label.vi);
    expect(pathTitle(`/${slug}`, "en"), slug).toBe(label.en);
  }
});
