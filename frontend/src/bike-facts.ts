import type { Locale } from "./api";
import { specName, specWords } from "./spec-words";

// Makers name the same part in many ways. The first name a bike has wins.
// `within`: some makers list many parts in one line; without a line of its own the part is read from there.
const parts: { vi: string; en: string; names: RegExp[]; within?: [line: RegExp, part: RegExp] }[] = [
  { vi: "Khung", en: "Frame", names: [/^frame$/i, /^khung( xe)?$/i, /khung\/frame$/i, /^main frame$/i, /^frameset$/i, /^material$/i] },
  { vi: "Phuộc", en: "Fork", names: [/^fork$/i, /^phuộc( trước)?$/i, /^phuộc\/fork$/i, /^suspension fork$/i, /^suspension$/i] },
  { vi: "Bộ đề", en: "Gears", names: [/^rear derailleur$/i, /^(củ )?đề sau$/i, /\/rear derailleur$/i, /^drivetrain$/i, /^gạt líp sau$/i, /^derailleur$/i, /^speed$/i] },
  { vi: "Líp", en: "Cassette", names: [/^cassette$/i, /^(ổ )?líp$/i, /\/cassette$/i, /^sprockets(_teeth)?$/i],
    within: [/^drivetrain$/i, /\bCassette (.+?)(?= (?:Chain|Crankset|Chainrings|Bottom Bracket)\b|$)/] },
  { vi: "Phanh", en: "Brakes", names: [/^brakes$/i, /^phanh$/i, /^bộ thắng$/i, /^thắng xe$/i, /^hệ thống thắng$/i, /\/brakes$/i, /^disc brake$/i, /^shift-\/ brake lever$/i] },
  { vi: "Vành", en: "Rims", names: [/^rims$/i, /^vành( xe)?$/i, /\/rims$/i, /^front wheel$/i, /^bánh trước$/i],
    within: [/^wheels & tires$/i, /\b(?:Rims|Front Wheel) (.+?)(?= (?:Front|Rear) (?:Hub|Tire|Wheel)\b| Spokes\b| Inner Tubes\b|$)/] },
  { vi: "Lốp", en: "Tyres", names: [/^ty?i?res?$/i, /^lốp( xe)?$/i, /\/tires$/i, /^wheels & tires$/i, /^bánh xe$/i] },
  { vi: "Yên", en: "Saddle", names: [/^saddle$/i, /^yên( xe)?$/i, /\/saddle$/i],
    within: [/^cockpit$/i, /\bSaddle (.+?)(?= Seat ?(?:post|binder)\b|$)/i] },
];

export function specValue(value: unknown, locale: Locale): string | undefined {
  if (typeof value === "string") {
    if (locale === "vi" && value.trim() === "Polycarbonate and EPS") return "Nhựa polycarbonate và xốp EPS";
    return specWords(value.trim(), locale) || undefined;
  }
  if (typeof value === "number") return new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US").format(value);
  if (typeof value === "boolean") return value ? (locale === "vi" ? "Có" : "Yes") : (locale === "vi" ? "Không" : "No");
  if (Array.isArray(value) && value.length) {
    const members = value.map((item) => specValue(item, locale));
    if (members.every((item) => item !== undefined)) return members.join(", ");
  }
}

/** Every line of the maker under the page's names; lines of one part stand together. */
export function namedSpecs(specs: Record<string, unknown> | null | undefined, locale: Locale) {
  const lines = new Map<string, string>();
  for (const [key, raw] of Object.entries(specs ?? {})) {
    const value = specValue(raw, locale);
    const name = specName(key, locale);
    if (value) lines.set(name, lines.has(name) ? `${lines.get(name)}, ${value}` : value);
  }
  return lines;
}

/** Some makers list the rims, hubs and tyres of both wheels in one line; only its tyres are the tyres. */
function tyresOnly(value: string) {
  const tyres = [...value.matchAll(/\b(?:Front|Rear) Tire (.+?)(?= (?:Front|Rear) (?:Tire|Wheel|Hub|Rim)\b| Inner Tubes\b|$)/g)].map(([, tyre]) => tyre.trim());
  return [...new Set(tyres)].join(" / ") || value;
}

/** Canyon writes the kind, the brand and the disc of the brakes on lines of their own. */
function brakeLines(specs: Record<string, unknown> | null | undefined, locale: Locale) {
  const [type, brand, rotor] = ["Brake Type", "Brake Brand", "Brake Rotor"].map((key) => specValue(specs?.[key], locale));
  return [type, brand, rotor && `${specName("Brake Rotor", locale)}: ${rotor}`].filter(Boolean).join(", ") || undefined;
}

/** The parts every buyer compares, under one name whatever the maker calls them. */
export const bikeParts = parts.map(({ names, within, ...label }) => ({
  label,
  value(specs: Record<string, unknown> | null | undefined, locale: Locale) {
    const keys = Object.keys(specs ?? {});
    for (const name of names) {
      const key = keys.find((item) => name.test(item.trim()));
      const value = key && specValue(specs?.[key], locale);
      if (value) return label.en === "Tyres" ? tyresOnly(value) : value;
    }
    if (label.en === "Brakes") return brakeLines(specs, locale);
    const line = within && specs?.[keys.find((item) => within[0].test(item.trim())) ?? ""];
    return typeof line === "string" ? specValue(within?.[1].exec(line)?.[1], locale) : undefined;
  },
}));

const gearSpecs: Record<string, [string, string, string?]> = {
  vents: ["Lỗ thông gió", "Vents"], shell: ["Vỏ", "Shell"], adjustment: ["Chỉnh cỡ", "Adjustment"], material: ["Chất liệu", "Material"],
  capacity_ml: ["Dung tích", "Capacity", "ml"], capacity_l: ["Dung tích", "Capacity", "l"], quantity: ["Số lượng", "Quantity"], functions: ["Chức năng", "Functions"],
  display: ["Màn hình", "Display"], storage_gb: ["Bộ nhớ", "Storage", "GB"], battery_life_hours_max: ["Pin dùng tối đa", "Battery life up to", "h"], battery: ["Pin", "Battery"], connectivity: ["Kết nối", "Connection"],
};

/** What buyers look at first, as names and values. */
export function mainFacts(specs: Record<string, unknown> | null | undefined, gear: boolean, locale: Locale): [string, string][] {
  const facts = gear
    ? Object.entries(gearSpecs).map(([key, [vi, en, unit]]) => {
      const value = specValue(specs?.[key], locale);
      return [locale === "vi" ? vi : en, value && unit ? `${value} ${unit}` : value];
    })
    : bikeParts.map(({ label, value }) => [label[locale], value(specs, locale)]);
  return facts.filter((fact): fact is [string, string] => !!fact[1]);
}

// What makers call the measurements, without the letter of their drawing and the unit: Vietnamese, English. The table keeps this order.
const measures: Record<string, [string, string]> = {
  "": ["Vị trí bánh sau", "Rear wheel position"], // Liv: two values a size, SHORT | LONG
  "body height": ["Chiều cao người đi", "Rider height"], "seat height": ["Chiều cao yên", "Saddle height"], "saddle width": ["Rộng yên", "Saddle width"],
  "frame size": ["Cỡ khung", "Frame size"], "wheel size": ["Cỡ bánh", "Wheel size"],
  "seat tube length": ["Dài ống yên", "Seat tube length"], "seat tube": ["Dài ống yên", "Seat tube length"], "seat tube angle": ["Góc ống yên", "Seat tube angle"],
  "seat post insertion depth": ["Phần cọc yên cắm vào khung", "Seatpost insertion depth"], "seatpost length": ["Dài cọc yên", "Seatpost length"],
  "top tube length": ["Dài ống ngang", "Top tube length"], "top tube length horizontal": ["Dài ống ngang, đo theo phương ngang", "Top tube length, horizontal"],
  "effective top of line management": ["Dài ống ngang, đo theo phương ngang", "Top tube length, horizontal"],
  "head tube length": ["Dài ống đầu", "Head tube length"], "head tube angle": ["Góc ống đầu", "Head tube angle"], "head horns": ["Góc ống đầu", "Head tube angle"],
  "fork rake": ["Độ chồm phuộc", "Fork offset"], "fork rake/offset": ["Độ chồm phuộc", "Fork offset"], offset: ["Độ chồm phuộc", "Fork offset"], "fork length full": ["Dài phuộc", "Fork length"],
  trail: ["Độ kéo lê bánh trước (trail)", "Trail"], "trailing distance": ["Độ kéo lê bánh trước (trail)", "Trail"],
  wheelbase: ["Khoảng cách hai trục bánh", "Wheelbase"], "wheel base": ["Khoảng cách hai trục bánh", "Wheelbase"], "front center": ["Trục giữa đến trục bánh trước", "Front centre"],
  "chainstay length": ["Dài càng sau", "Chainstay length"], "chain stay length": ["Dài càng sau", "Chainstay length"], "length of rear undercut": ["Dài càng sau", "Chainstay length"],
  "bb drop": ["Độ hạ trục giữa", "Bottom bracket drop"], "bottom bracket drop": ["Độ hạ trục giữa", "Bottom bracket drop"], "central axis elevation difference": ["Độ hạ trục giữa", "Bottom bracket drop"],
  "bottom bracket offset": ["Độ lệch trục giữa", "Bottom bracket offset"], "bb height": ["Chiều cao trục giữa", "Bottom bracket height"], "central axis height": ["Chiều cao trục giữa", "Bottom bracket height"],
  stack: ["Độ cao khung (stack)", "Stack"], "frame stack": ["Độ cao khung (stack)", "Stack"], "height of stack": ["Độ cao khung (stack)", "Stack"],
  reach: ["Độ vươn khung (reach)", "Reach"], "frame reach": ["Độ vươn khung (reach)", "Reach"], "forward extension": ["Độ vươn khung (reach)", "Reach"],
  "stack to stem": ["Độ cao đến pô tăng", "Stack to stem"], "reach to stem": ["Độ vươn đến pô tăng", "Reach to stem"],
  "effective stack": ["Độ cao đến chỗ đặt tay", "Stack to the hands"], "effective reach": ["Độ vươn đến chỗ đặt tay", "Reach to the hands"],
  "stand over height": ["Chiều cao đứng qua khung", "Standover height"], "bike stand over height": ["Chiều cao đứng qua khung", "Standover height"], "bike standover height": ["Chiều cao đứng qua khung", "Standover height"], "span height": ["Chiều cao đứng qua khung", "Standover height"],
  "handlebar width": ["Rộng ghi đông", "Handlebar width"], "stem length": ["Dài pô tăng", "Stem length"], "crank length": ["Dài giò đĩa", "Crank length"],
};
const settings: Record<string, [string, string]> = { low: ["thấp", "low"], high: ["cao", "high"] };

const plainMeasure = (raw: string) => raw.replace(/:.*$/, "").replace(/ in (mm|cm)$/, "").replace(/\((mm|inch|degrees|low|high)\)/g, "")
  .replace(/^[A-Za-z]1?\s+(—\s*)?/, "").replace(/^B-B\b/, "BB").replace(/[-,()]+/g, " ").replace(/\s+/g, " ").trim().toLowerCase();
const place = Object.keys(measures);
// The database does not keep the maker's order. Names the shop does not know come last.
const inOrder = <T,>(rows: [name: string, values: T][]) => {
  const at = ([name]: [string, T]) => place.indexOf(plainMeasure(name)) + 1 || Infinity;
  return rows.toSorted((a, b) => at(a) === at(b) ? 0 : at(a) - at(b));
};

/** undefined: a name the shop does not know. */
export function measureName(raw: string, locale: Locale) {
  const pick = ([vi, en]: [string, string]) => locale === "vi" ? vi : en;
  const units = [...raw.matchAll(/\((mm|inch)\)| in (mm|cm)$/g)].map((match) => match[1] ?? match[2]).join(", ");
  const setting = settings[/\((low|high)\)$/.exec(raw)?.[1] ?? ""];
  const plain = plainMeasure(raw);
  const name = Object.hasOwn(measures, plain) ? pick(measures[plain]) : undefined;
  return name && [name, setting && `, ${pick(setting)}`, units && ` (${units})`].filter(Boolean).join("");
}

export type SizeTable = { sizes: string[]; rows: [name: string, values: string[]][]; source?: string };

const texts = (value: unknown): value is string[] => Array.isArray(value) && value.every((item) => typeof item === "string");
const record = (value: unknown) => value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};

/** The maker's measurements with one column a size, as published; undefined when they came in a shape the shop does not know. */
export function sizeTable(provenance: { geometry?: unknown; sources?: unknown }, locale: Locale): SizeTable | undefined {
  const vi = locale === "vi";
  const geometry = record(provenance.geometry);
  const named = (raw: string) => measureName(raw, locale) ?? raw;
  let sizes: string[] = [];
  let rows: SizeTable["rows"] = [];
  if (texts(geometry.sizes)) {
    sizes = geometry.sizes;
    // A row with fewer values does not say which sizes they belong to.
    rows = inOrder(Object.entries(record(geometry.measurements))).flatMap(([name, values]) => {
      if (!texts(values) || values.length !== sizes.length) return [];
      const dual = name.endsWith("(mm) (inch)");
      return [[named(name), dual ? values.map((value) => value.split(" | ").map((pair) =>
        pair.replace(/^(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)$/, "$1 mm / $2 in")).join(" | ")) : values]];
    });
  } else if (Array.isArray(geometry.rows_as_published) && geometry.rows_as_published.every(texts)) {
    const [names, ...columns] = geometry.rows_as_published;
    if (names && columns.length && columns.every(({ length }) => length === names.length)) {
      sizes = columns.map(([size]) => size);
      rows = names.slice(1).map((name, index) => [named(name), columns.map((column) => column[index + 1])]);
    }
  } else if (typeof geometry.folded_size_as_published === "string") {
    rows = [[vi ? "Kích thước khi gập (L: dài, W: rộng, H: cao, D: sâu)" : "Folded size", [geometry.folded_size_as_published]]];
  } else {
    const { height, width, depth } = record(geometry.folded_inches);
    if ([height, width, depth].every((side) => typeof side === "number")) rows = [[vi ? "Kích thước khi gập (cao x rộng x sâu)" : "Folded size (height x width x depth)", [`${[height, width, depth].map((side) => specValue(side, locale)).join(" x ")} inch`]]];
  }
  const source = record(record(provenance.sources).geometry).url;
  return rows.length ? { sizes, rows, source: typeof source === "string" && source.startsWith("https://") ? source : undefined } : undefined;
}

/** Makers write one size in more than one way: "M/L" and "ML", "S" and "S (29")". */
export const sameSizeName = (one: string, other: string) => {
  const plain = (size: string) => size.replace(/ \(.*$/, "").replace("/", "").toLowerCase();
  return plain(one) === plain(other);
};
