import type { Locale } from "./api";
import { readPrice } from "./typed-numbers";

export type Sku = {
  id: number; sku: string; size: string; colour: string; price_vnd: number | null; weight_grams: number | null;
  archived: boolean; revision: number; fixed: "sold" | "imported" | "pre_owned" | null;
};
export type SkuValues = Pick<Sku, "sku" | "size" | "colour" | "price_vnd" | "weight_grams">;
export type SkuField = keyof SkuValues;
/** The form as text, so that what was typed is never lost to a value it cannot be read as. */
export type TypedSku = Record<SkuField, string>;

export const skuFields: SkuField[] = ["sku", "size", "colour", "price_vnd", "weight_grams"];
export const emptySku: TypedSku = { sku: "", size: "", colour: "", price_vnd: "", weight_grams: "" };

export const typedSku = (row: SkuValues, locale: Locale): TypedSku => ({
  sku: row.sku, size: row.size, colour: row.colour,
  price_vnd: row.price_vnd?.toLocaleString(locale) ?? "", weight_grams: row.weight_grams?.toLocaleString(locale) ?? "",
});

type Wrong = Partial<Record<SkuField, "code" | "price" | "priceRange" | "weight" | "empty">>;

/** The limits are those of the server. `kept` is the stored SKU: its price and weight can change but not go away again. */
export function readSku(typed: TypedSku, kept?: SkuValues): { values: SkuValues; wrong: Wrong } {
  const wrong: Wrong = {};
  const sku = typed.sku.trim().toUpperCase();
  if (sku.length < 2 || !/^[A-Z0-9]+(?:[._-][A-Z0-9]+)*$/.test(sku)) wrong.sku = "code";
  const price = readPrice(typed.price_vnd);
  if (price === undefined) wrong.price_vnd = "price";
  else if (price && (Number(price) < 1_000 || Number(price) > 1_000_000_000)) wrong.price_vnd = "priceRange";
  else if (!price && kept?.price_vnd != null) wrong.price_vnd = "empty";
  const weight = typed.weight_grams.replace(/\s/g, "").replace(/^(\d{1,3})[.,](\d{3})$/, "$1$2");
  if (weight && !(/^\d+$/.test(weight) && Number(weight) >= 1 && Number(weight) <= 300_000)) wrong.weight_grams = "weight";
  else if (!weight && kept?.weight_grams != null) wrong.weight_grams = "empty";
  return {
    values: { sku, size: typed.size.trim(), colour: typed.colour.trim(), price_vnd: price ? Number(price) : null, weight_grams: weight ? Number(weight) : null },
    wrong,
  };
}

/** Only what differs is sent, so a field nobody touched never puts an old value back. */
export function skuChanges(before: SkuValues, after: SkuValues): Partial<SkuValues> {
  return Object.fromEntries(skuFields
    .filter((field) => field === "sku" ? before.sku.toUpperCase() !== after.sku : before[field] !== after[field])
    .map((field) => [field, after[field]]));
}

/** Someone else saved first: fields that were typed in stay, the others take the value stored now. */
export function keepTyped(typed: TypedSku, before: TypedSku, now: TypedSku): TypedSku {
  return Object.fromEntries(skuFields.map((field) => [field, typed[field] === before[field] ? now[field] : typed[field]])) as TypedSku;
}

/** The server asks the same: a change of more than half of the old price may be a slip of the finger. */
export const bigPriceChange = (before: number | null, after: number | null | undefined) =>
  !!before && after != null && 2 * Math.abs(after - before) > before;

/** A page address from a name: "Đèn trước 200 lm" is den-truoc-200-lm. */
export const slugFrom = (name: string) => name.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replaceAll("đ", "d")
  .replace(/[^a-z0-9]+/g, "-").slice(0, 100).replace(/^-|-$/g, "");
