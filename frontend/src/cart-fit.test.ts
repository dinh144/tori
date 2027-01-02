import { expect, test } from "vitest";
import type { BenchItem, FitResult } from "./bench-data";
import { misfits } from "./cart-fit";

const item = (slug: string, result: FitResult, reason = "speed_mismatch"): BenchItem => ({
  slug, sku: slug, name: slug, finish: null, price_vnd: 1, poster_path: null, place: "drivetrain", visible: false, fit: { result, reason, host_spec: null, attachment_spec: null },
});
const bench = (slug: string, ...items: BenchItem[]) => ({ slug, name: `Bike ${slug}`, items });

test("names only the parts that the bench says do not fit", () => {
  const found = misfits([bench("a", item("chain", "does_not_fit"), item("rack", "unknown"), item("tube", "fits"), item("lamp", "fits_by_specification"))], "en");
  expect([...found]).toEqual([["chain", { bike: "a", text: "Does not fit Bike a: the number of speeds does not match." }]]);
  expect(misfits([bench("a", item("chain", "does_not_fit", "hydraulic_brakes"))], "vi").get("chain")?.text)
    .toBe("Không vừa với Bike a: xe dùng phanh dầu, không dùng dây phanh.");
});

test("with two bikes, a part that fits one of them, or may fit it, is no problem", () => {
  const first = bench("a", item("chain", "does_not_fit"), item("tyre", "does_not_fit"), item("tube", "does_not_fit"));
  const second = bench("b", item("chain", "does_not_fit", "electronic_shifting"), item("tyre", "fits"), item("tube", "unknown"));
  const found = misfits([first, second], "en");
  expect([...found.keys()]).toEqual(["chain"]);
  expect(found.get("chain")).toEqual({ bike: "a", text: "Does not fit Bike a: the number of speeds does not match. Does not fit Bike b: the bike shifts electronically, with no gear cable." });
  expect(misfits([], "en").size).toBe(0);
});
