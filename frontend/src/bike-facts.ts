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
  if (typeof value === "string") return specWords(value.trim(), locale) || undefined;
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
