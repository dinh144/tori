import type { Locale } from "./api";

export type Choosable = { sku: string; options: Record<string, string>; purchasable: boolean; available: number };
export type Choice = { key: string; values: string[] };

export const sizeLetters = ["XXS", "2XS", "XS", "S", "S/M", "M", "ML", "M/L", "L", "XL", "XXL", "2XL", "XXXL", "3XL"];
// Makers write one size in two ways; the shop shows one name for both.
const sameSize: Record<string, string> = { XXS: "2XS", ML: "M/L", XXL: "2XL", XXXL: "3XL" };

const finishNamesVi = new Map([["Green", "Xanh lá"], ["Purple", "Tím"]]);

/** The name to show for a finish. Selection still uses its original value. */
export function finishName(value: string, locale: Locale) {
  return locale === "vi" ? finishNamesVi.get(value) ?? value : value;
}

/** Smallest first; sizes without a known order keep the shop's. */
export function sortSizes(sizes: string[]) {
  const names = ["Low", "Small", "Mid", "Medium", "High", "Large"];
  const plain = (size: string) => size.replace(/ handlebar$/, "");
  for (const order of [sizeLetters, names]) {
    if (sizes.every((size) => order.includes(plain(size)))) return sizes.toSorted((a, b) => order.indexOf(plain(a)) - order.indexOf(plain(b)));
  }
  return sizes.every((size) => parseFloat(size) > 0) ? sizes.toSorted((a, b) => parseFloat(a) - parseFloat(b)) : sizes;
}

/** The options a buyer chooses one after the other: the colour first, the size last. */
export function variantChoices(variants: Pick<Choosable, "options">[]): Choice[] {
  const keys = [...new Set(variants.flatMap(({ options }) => Object.keys(options)))];
  const rank = (key: string) => key === "finish" ? 0 : key === "size" ? 2 : 1;
  return keys.sort((a, b) => rank(a) - rank(b)).map((key) => {
    const values = [...new Set(variants.flatMap(({ options }) => options[key] && options[key] !== "standard" ? [options[key]] : []))];
    return { key, values: key === "size" ? sortSizes(values) : values };
  }).filter(({ values }) => values.length);
}

/** The variant with this value and everything else as chosen now; undefined when the shop has no such pair. */
export function pairedVariant<V extends Choosable>(variants: V[], current: V, key: string, value: string) {
  const wanted = { ...current.options, [key]: value };
  return variants.find(({ options }) => Object.keys({ ...wanted, ...options }).every((name) => options[name] === wanted[name]));
}

/** The variant to show after choosing this value: the same pair when it exists, or else one that can be bought. */
export function chooseVariant<V extends Choosable>(variants: V[], current: V, key: string, value: string) {
  const having = variants.filter(({ options }) => options[key] === value);
  return pairedVariant(variants, current, key, value) ?? having.find(({ purchasable }) => purchasable) ?? having[0] ?? current;
}

const sizeNames: Record<string, [string, string]> = {
  Low: ["Thấp", "Low"], Mid: ["Vừa", "Mid"], High: ["Cao", "High"], Small: ["S", "S"], Medium: ["M", "M"], Large: ["L", "L"],
};

/** A size as the shop writes it. Brompton sizes are handlebar heights. */
export function sizeName(size: string, locale: Locale) {
  return sameSize[size] ?? sizeNames[size.replace(/ handlebar$/, "")]?.[locale === "vi" ? 0 : 1] ?? size;
}

/** False for what makers write when a product has one size: "OSFM", "Unisize", a colour name. */
export const isRealSize = (size: string) => size.replace(/ handlebar$/, "") in sizeNames || /^[^(]*\d[^(]*$|^(ML|Regular|(X{0,3}[SL]|M)(\/(X{0,3}[SL]|M))?( \(.*)?)$/.test(size);
const isHandlebar = (size: string) => /^(Low|Mid|High)( handlebar)?$/.test(size);
const isWidth = (value: string) => /^\d+\s*mm$/.test(value);

export function choiceName(key: string, values: string[], locale: Locale) {
  const vi = locale === "vi";
  if (key === "size") return values.some(isHandlebar) ? (vi ? "Tay lái" : "Handlebar") : (vi ? "Cỡ" : "Size");
  if (key === "finish") return values.every(isWidth) ? (vi ? "Bề rộng" : "Width") : (vi ? "Màu" : "Colour");
  return key;
}

const finishNames = new Map([
  ["lava", "Đỏ dung nham"], ["purple", "Tím"], ["green", "Xanh lá"],
  ["black", "Đen"], ["blue", "Xanh dương"], ["orange", "Cam"],
]);

export const finishName = (value: string, locale: Locale) =>
  locale === "vi" ? finishNames.get(value.toLowerCase()) ?? value : value;

/** The options of one bought variant in a line: "Cỡ M, Bronze". */
export function optionText(options: Record<string, string>, locale: Locale) {
  return variantChoices([{ options }]).toReversed().map(({ key, values: [value] }) =>
    key === "size" && !isRealSize(value) ? (locale === "vi" ? "Một cỡ" : "One size") : key === "finish" && !isWidth(value) ? finishName(value, locale) : `${choiceName(key, [value], locale)} ${sizeName(value, locale)}`).join(", ");
}

/** The sizes of a list as filter buttons: letters, then numbers, then handlebar heights. One-size marks are left out. */
export function filterSizes(sizes: string[], locale: Locale) {
  const found = new Map<string, string[]>();
  for (const value of new Set(sizes)) {
    if (!sizeLetters.includes(value) && !/^\d+$/.test(value) && !(value.replace(/ handlebar$/, "") in sizeNames)) continue;
    const label = sizeName(value, locale);
    found.set(label, [...found.get(label) ?? [], value]);
  }
  const rank = (label: string) => sizeLetters.includes(label) ? sizeLetters.indexOf(label) : Number(label) || 1000 + ["Low", "Thấp", "Mid", "Vừa", "High", "Cao"].indexOf(label);
  return [...found].map(([label, values]) => ({ label, values })).sort((a, b) => rank(a.label) - rank(b.label));
}

/** The sizes of one product in a few words. */
export function sizeRange(sizes: string[], locale: Locale) {
  const vi = locale === "vi";
  const names = [...new Set(sortSizes(sizes).map((size) => sizeName(size, locale)))];
  if (names.length < 2) return names.length && isRealSize(sizes[0]) ? `${choiceName("size", sizes, locale)} ${names[0]}` : vi ? "Một cỡ" : "One size";
  if (sizes.some(isHandlebar)) return `${choiceName("size", sizes, locale)}: ${names.join(", ")}`;
  if (sortSizes(sizes) === sizes) return vi ? `${names.length} cỡ` : `${names.length} sizes`;
  return vi ? `Cỡ ${names[0]} đến ${names.at(-1)}` : `Sizes ${names[0]} to ${names.at(-1)}`;
}
