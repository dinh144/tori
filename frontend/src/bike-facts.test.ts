import { expect, test } from "vitest";

import { bikeParts, sameSizeName, sizeTable } from "./bike-facts";

const tyres = (specs: Record<string, string>) => bikeParts.find(({ label }) => label.en === "Tyres")!.value(specs, "en");

test("the tyre row shows tyres, not the rims of the same line", () => {
  expect(tyres({ "Wheels & Tires": "Rims Alloy, 28h Spokes DT Swiss, 14g Front Tire Ground Control, 29x2.35 Rear Tire Fast Trak, 29x2.35 Inner Tubes Schrader" }))
    .toBe("Ground Control, 29x2.35 / Fast Trak, 29x2.35");
  expect(tyres({ "Wheels & Tires": "Front Tire Turbo, 700x30 Front Wheel DT Swiss R470 rim, 24h Rear Tire Turbo, 700x30 Rear Wheel DT Swiss R470 rim, 24h" })).toBe("Turbo, 700x30");
  expect(tyres({ Tyres: "Continental Contact Urban" })).toBe("Continental Contact Urban");
});

test("a size table has one column a size and the values as published", () => {
  const sources = { geometry: { url: "https://www.specialized.com/p" } };
  const geometry = {
    sizes: ["S", "M"],
    measurements: { "": ["SHORT | LONG", "SHORT | LONG"], "I Chain Stay Length (mm) (inch)": ["430 16.9 | 440 17.3", "430 16.9 | 440 17.3"], "BB Height (low)": ["326mm", "336mm"], "Stem Length": ["60mm"], "h Wheel Base in mm": ["1.006", "1.010"] },
  };
  expect(sizeTable({ geometry, sources }, "vi")).toEqual({
    sizes: ["S", "M"], source: "https://www.specialized.com/p",
    rows: [
      ["Vị trí bánh sau", ["SHORT | LONG", "SHORT | LONG"]], ["Khoảng cách hai trục bánh (mm)", ["1.006", "1.010"]],
      ["Dài càng sau (mm, inch)", ["430 mm / 16.9 in | 440 mm / 17.3 in", "430 mm / 16.9 in | 440 mm / 17.3 in"]], ["Chiều cao trục giữa, thấp", ["326mm", "336mm"]],
    ],
  });
});

test("folded bikes and rows as published have their own shapes; an unknown one has no table", () => {
  expect(sizeTable({ geometry: { folded_inches: { height: 25.3, width: 23, depth: 10.6 }, saddle_width_mm: 147 } }, "en"))
    .toEqual({ sizes: [], rows: [["Folded size (height x width x depth)", ["25.3 x 23 x 10.6 inch"]]], source: undefined });
  expect(sizeTable({ geometry: { folded_inches: { height: 25.3, width: 23, depth: 10.6 } } }, "vi")?.rows[0][1]).toEqual(["25,3 x 23 x 10,6 inch"]);
  expect(sizeTable({ geometry: { folded_size_as_published: "585 (L) x 565 (H) x 270 (W)" } }, "en")?.rows).toEqual([["Folded size", ["585 (L) x 565 (H) x 270 (W)"]]]);
  expect(sizeTable({ geometry: { rows_as_published: [["Frame size", "B — Seat tube angle"], ["20", "72.0°"]] } }, "en")).toMatchObject({ sizes: ["20"], rows: [["Seat tube angle", ["72.0°"]]] });
  for (const geometry of [undefined, null, "S", [], { sizes: ["S"] }, { sizes: ["S"], measurements: { Stack: "602mm" } }, { rows_as_published: [["Frame size", "Stack"], ["20"]] }, { published_table_or_sizing_image: { url: "https://x.test/a.png" }, local_file: "a.png" }])
    expect(sizeTable({ geometry }, "vi")).toBeUndefined();
  expect(sizeTable({ geometry: { folded_size_as_published: "1" }, sources: { geometry: { url: "javascript:alert(1)" } } }, "en")?.source).toBeUndefined();
});

test("the chosen size is found under the maker's other spelling", () => {
  expect(sameSizeName("ML", "M/L")).toBe(true);
  expect(sameSizeName('S (29")', "S")).toBe(true);
  expect(sameSizeName("XS", "S")).toBe(false);
});
