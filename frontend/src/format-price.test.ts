import { fc, test } from "@fast-check/vitest";
import { expect } from "vitest";

import { formatPrice, shopTime, trackingText } from "./api";
import { voteState, type VoteItem } from "./launch-votes";
import { dongBound, servicePrice, usdCents } from "./rate-credit";

test.prop([fc.nat(10_000_000_000), fc.constantFrom("vi" as const, "en" as const)], { seed: 1224 })(
  "a formatted price keeps every digit of the amount",
  (amount, locale) => {
    expect(formatPrice(amount, locale, "VND").replace(/\D/g, "")).toBe(String(amount));
    expect(formatPrice(amount, locale, "USD").replace(/\D/g, "")).toBe(String(amount).padStart(3, "0"));
  },
);

const rates = fc.integer({ min: 150_000_000, max: 400_000_000 }).map((tenThousandths) => (tenThousandths / 10_000).toFixed(4));

test.prop([rates, fc.integer({ min: 1, max: 20_000 })], { seed: 1225 })(
  "a dollar bound splits the prices exactly where the shown cent changes",
  (rate, dollars) => {
    const [lowest, highest] = (["from", "to"] as const).map((side) => dongBound(dollars, rate, side));
    expect([lowest - 1, lowest, highest, highest + 1].map((vnd) => usdCents(vnd, rate)))
      .toEqual([dollars * 100 - 1, dollars * 100, dollars * 100, dollars * 100 + 1]);
  },
);

// The answers are those of charge_minor in backend/tori/rates.py.
test.each([
  [6_502_500, "25500", 25_500],
  [124, "25000", 1],
  [0, "25000", 0],
  // Exactly half a cent; floating point gives 62.
  [54, "86.4", 63],
  // One dong below, on and above half a cent.
  [250_000_124, "25000", 1_000_000],
  [250_000_125, "25000", 1_000_001],
  [250_000_126, "25000", 1_000_001],
  [13_172_966, "26345.67", 50_000],
  [13_172_967, "26345.67", 50_001],
])("%i dong at %s is %i cents, as on the server", (vnd, rate, cents) => {
  expect(usdCents(vnd, rate)).toBe(cents);
});

test("the demo's words in place of a tracking number follow the language, a real number stays", () => {
  expect([trackingText("Dữ liệu demo", "en"), trackingText("Dữ liệu demo", "vi"), trackingText("VN123", "en")]).toEqual(["Demo data", "Dữ liệu demo", "VN123"]);
});

test("times are those of Vietnam, and an English date names its month", () => {
  expect([shopTime("2026-12-25T15:30:00Z", "en").replace(/\s/g, " "), shopTime("2026-12-25T15:30:00Z", "vi")]).toEqual(["10:30 PM", "22:30"]);
  const item = { state: "open", closes_at: "2027-01-05T03:00:00Z" } as VoteItem;
  expect(voteState(item, "en")).toContain("Jan 5");
  expect(voteState(item, "vi")).toContain("5/1");
});

test("a workshop price is in the page's currency, and names no dollars without a rate", () => {
  const rate = { source: "Test", effective_on: "2026-12-25", vnd_per_usd: "25000" };
  const service = { assessment: false, price_vnd: 190_000 };
  const english = { locale: "en", currency: "USD" } as const;
  const vietnamese = { locale: "vi", currency: "VND" } as const;
  expect([servicePrice(service, rate, english), servicePrice(service, null, english)]).toEqual(["$7.60", "USD pricing is unavailable."]);
  expect(servicePrice(service, rate, vietnamese).replace(/\s/g, " ")).toBe("190.000 ₫");
  expect([servicePrice({ ...service, assessment: true }, null, english), servicePrice({ ...service, assessment: true }, null, vietnamese)]).toEqual(["Free", "Miễn phí"]);
});
