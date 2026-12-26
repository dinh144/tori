// File in public/brands, then width and height in CSS pixels, chosen so the marks look one size.
// A brand that is not listed shows its name. Sources and dates: THIRD_PARTY.md.
export const brandLogos: Record<string, [string, number, number]> = {
  Brompton: ["brompton.svg", 129, 32],
  CamelBak: ["camelbak.png", 111, 30],
  Canyon: ["canyon.svg", 128, 18],
  Fizik: ["fizik.svg", 100, 28],
  Giant: ["giant.svg", 127, 24],
  Liv: ["liv.svg", 68, 26],
  Maxxis: ["maxxis.svg", 131, 21],
  Shimano: ["shimano.svg", 142, 19],
  Specialized: ["specialized.svg", 154, 16],
  SRAM: ["sram.svg", 139, 18],
  Topeak: ["topeak.svg", 51, 44],
  Trek: ["trek.svg", 135, 16],
  Wahoo: ["wahoo.png", 129, 32],
};

const brandLogosByLower = new Map(
  Object.entries(brandLogos).map(([key, value]) => [key.toLowerCase(), value]),
);

/** Case-insensitive logo lookup; actual renames show the new name instead of a stale wordmark. */
export function findBrandLogo(brand?: string | null): [string, number, number] | undefined {
  const key = brand?.trim().toLowerCase();
  return key ? brandLogosByLower.get(key) : undefined;
}
