import type { Locale } from "./api";

// Makers name the same part in many ways. The first name a bike has wins.
const parts: { vi: string; en: string; names: RegExp[] }[] = [
  { vi: "Khung", en: "Frame", names: [/^frame$/i, /^khung( xe)?$/i, /khung\/frame$/i, /^main frame$/i, /^frameset$/i, /^material$/i] },
  { vi: "Phuộc", en: "Fork", names: [/^fork$/i, /^phuộc( trước)?$/i, /^phuộc\/fork$/i, /^suspension fork$/i, /^suspension$/i] },
  { vi: "Bộ đề", en: "Gears", names: [/^rear derailleur$/i, /^(củ )?đề sau$/i, /\/rear derailleur$/i, /^drivetrain$/i, /^derailleur$/i, /^speed$/i] },
  { vi: "Líp", en: "Cassette", names: [/^cassette$/i, /^(ổ )?líp$/i, /\/cassette$/i, /^sprockets$/i] },
  { vi: "Phanh", en: "Brakes", names: [/^brakes$/i, /^phanh$/i, /^bộ thắng$/i, /^thắng xe$/i, /^hệ thống thắng$/i, /\/brakes$/i, /^disc brake$/i, /^shift-\/ brake lever$/i] },
  { vi: "Vành", en: "Rims", names: [/^rims$/i, /^vành( xe)?$/i, /\/rims$/i, /^front wheel$/i, /^bánh (xe|trước)$/i] },
  { vi: "Lốp", en: "Tyres", names: [/^ty?i?res?$/i, /^lốp( xe)?$/i, /\/tires$/i, /^wheels & tires$/i] },
  { vi: "Yên", en: "Saddle", names: [/^saddle$/i, /^yên( xe)?$/i, /\/saddle$/i] },
];

export function specValue(value: unknown, locale: Locale): string | undefined {
  if (typeof value === "string") return value.trim() || undefined;
  if (typeof value === "number") return new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US").format(value);
  if (typeof value === "boolean") return value ? (locale === "vi" ? "Có" : "Yes") : (locale === "vi" ? "Không" : "No");
  if (Array.isArray(value) && value.length) {
    const members = value.map((item) => specValue(item, locale));
    if (members.every((item) => item !== undefined)) return members.join(", ");
  }
}

/** The parts every buyer compares, under one name whatever the maker calls them. */
export const bikeParts = parts.map(({ names, ...label }) => ({
  label,
  value(specs: Record<string, unknown> | null | undefined, locale: Locale) {
    const keys = Object.keys(specs ?? {});
    for (const name of names) {
      const key = keys.find((item) => name.test(item.trim()));
      const value = key && specValue(specs?.[key], locale);
      if (value) return value;
    }
  },
}));
