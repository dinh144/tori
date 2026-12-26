import { expect, test } from "vitest";

import { bikeParts } from "./bike-facts";

const tyres = (specs: Record<string, string>) => bikeParts.find(({ label }) => label.en === "Tyres")!.value(specs, "en");

test("the tyre row shows tyres, not the rims of the same line", () => {
  expect(tyres({ "Wheels & Tires": "Rims Alloy, 28h Spokes DT Swiss, 14g Front Tire Ground Control, 29x2.35 Rear Tire Fast Trak, 29x2.35 Inner Tubes Schrader" }))
    .toBe("Ground Control, 29x2.35 / Fast Trak, 29x2.35");
  expect(tyres({ "Wheels & Tires": "Front Tire Turbo, 700x30 Front Wheel DT Swiss R470 rim, 24h Rear Tire Turbo, 700x30 Rear Wheel DT Swiss R470 rim, 24h" })).toBe("Turbo, 700x30");
  expect(tyres({ Tyres: "Continental Contact Urban" })).toBe("Continental Contact Urban");
});
