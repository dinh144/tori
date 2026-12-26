import { readFileSync } from "node:fs";
import { expect, test } from "vitest";

import { bikeParts, measureName, namedSpecs, sizeTable, specValue } from "./bike-facts";
import { specName } from "./spec-words";

const vietnamese = /[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]/i;
const bikes = JSON.parse(readFileSync(new URL("../../backend/data/catalogue-real.json", import.meta.url), "utf8")).filter(({ department }) => department === "bikes");

test("an English page names and describes no part in Vietnamese", () => {
  expect(bikes.length).toBeGreaterThan(20);
  const left = bikes.flatMap(({ name, specs }) => Object.entries(specs ?? {})
    .flatMap(([key, value]) => [specName(key, "en"), specValue(value, "en") ?? ""]).filter((text) => vietnamese.test(text) || /\bvan\b|[a-z]_[a-z]/.test(text)).map((text) => `${name}: ${text}`));
  expect(left).toEqual([]);
});

test("every part of a bike has its own name in both languages", () => {
  const unknown = new Set(bikes.flatMap(({ specs }) => Object.keys(specs ?? {})).filter((key) => /[A-Z]/.test(key) && specName(key, "vi") === specName(key, "en")));
  expect([...unknown]).toEqual([]);
  expect(specName("Yên/Saddle", "vi")).toBe("Yên");
  expect(specName("Yên/Saddle", "en")).toBe("Saddle");
  expect(specName("Something new", "vi")).toBe("Something new");
});

test("the short list of parts still finds them under the maker's own names", () => {
  const trek = bikes.find(({ name }) => name.includes("Marlin 6"));
  const value = (label, locale) => bikeParts.find((part) => part.label.en === label).value(trek.specs, locale);
  expect(value("Brakes", "en")).toBe("Shimano MT200 hydraulic disc.");
  expect(value("Brakes", "vi")).toBe("Đĩa thủy lực Shimano MT200.");
});

test("two lines of one part keep both values", () => {
  expect([...namedSpecs({ Khung: "A", Frame: "B", Notes: "" }, "vi")]).toEqual([["Khung", "A, B"]]);
});

test("the short list says a part is missing only when the maker's data has none", () => {
  const short = (name, locale = "en") => {
    const { specs } = bikes.find((bike) => bike.name === name);
    return Object.fromEntries(bikeParts.map(({ label, value }) => [label.en, value(specs, locale)]));
  };
  const missing = Object.fromEntries(bikes.map(({ name }) => [name, Object.entries(short(name)).filter(([, value]) => !value).map(([part]) => part)]).filter(([, left]) => left.length));
  expect(missing).toEqual({ "C Line - 4-speed": ["Fork", "Brakes", "Rims", "Saddle"], "G Line with Roller Frame - 8-speed": ["Cassette"] });

  expect(short("C Line - 4-speed").Cassette).toBe("11, 13, 15, 18");
  expect(short("Precede:ON Comfort 5").Brakes).toBe("Disc brake, Shimano, Brake Rotor: Shimano RT30");
  expect(short("Domane AL 2 Gen 4").Tyres).toBe("Bontrager R1 Hard-Case Lite, wire bead, 60 tpi, 700x32mm");
  expect(short("Marlin 6 Gen 3").Gears).toBe("Shimano CUES U6000 GS.");
  // Specialized writes one line for many parts: only the words of the part itself, as the maker wrote them.
  const listed = bikes.filter(({ specs }) => specs["Wheels & Tires"]).map(({ name }) => [name.split(/\s/)[0], short(name).Cassette, short(name).Rims, short(name, "vi").Saddle]);
  expect(listed).toEqual([
    ["Chisel", "SRAM PG-1230 Eagle, 11-50t", "Specialized Alloy, Tubeless ready, 27mm inner width, disc, 28h", "Body Geometry Power Sport, steel rails"],
    ["Diverge", "SRAM RED XPLR E1, 13-speed, 10-46t",
      "Roval Terra CLX II, 25mm internal width, Tubeless Ready, 32mm depth, 21h, Roval LF13 hub with ceramic SINC bearings, Centerlock disc, DT Swiss Aerolite spokes", "S-Works Power with Mirror"],
    ["P.4", "13T", 'Specialized P.Series, 27.5", 32h, 26mm ID, Disc Brake Only', "Specialized P.series, Steel Rails"],
    ["Sirrus", "MicroSHIFT, 8-Speed, 12-42t", "700C disc, double-wall alloy, 22mm depth, 21mm internal width, 32h", "Bridge Sport, Steel rails, 155/143mm"],
    ["Tarmac", "Shimano 105 CS-R7100, 12-speed, 11-34t",
      "DT Swiss R470 rim, 20mm internal width, tubeless ready, 24h, Specialized full sealed bearing thru axle hub, centerlock disc, DT Swiss Champion 14G stainless steel spokes, DT Swiss brass nipples.",
      "Body Geometry Power Comp, chrome alloy rails"],
  ]);
});

test("every measurement of a bike has a name in both languages, and only four Treks have no table", () => {
  const raw = bikes.flatMap(({ geometry }) => [...Object.keys(geometry?.measurements ?? {}), ...(geometry?.rows_as_published?.[0] ?? [])]);
  expect(raw.length).toBeGreaterThan(200);
  expect(raw.filter((name) => !measureName(name, "vi") || !measureName(name, "en"))).toEqual([]);
  for (const locale of ["vi", "en"]) for (const bike of bikes) {
    const names = sizeTable(bike, locale)?.rows.map(([name]) => name) ?? [];
    expect(names, `${bike.name} ${locale}`).toEqual([...new Set(names)]);
  }
  expect(bikes.filter((bike) => !sizeTable(bike, "vi")).map(({ name }) => name)).toEqual(["Checkpoint ALR 5 Gen 3", "Domane AL 2 Gen 4", "FX 2 Gen 4", "Marlin 6 Gen 3"]);
});
