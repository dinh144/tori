import { useMemo, useSyncExternalStore } from "react";
import type { BikeDetail, CartLine, Currency } from "./api";

const key = "tori-saved-for-later";
/** The most that one cart line holds, as the server has it. */
export const maxQuantity = 10;

/** What the cart line said when it was put aside. Price and stock of today are asked for again. */
export type SavedLine = Pick<CartLine, "sku" | "name_vi" | "name_en" | "options" | "quantity" | "unit_vnd" | "unit_usd_minor" | "includes_bike"> & { product_slug: string };

const amount = (value: unknown) => value === null || Number.isInteger(value);
const isSaved = (item: SavedLine | null) => !!item && typeof item.sku === "string" && typeof item.product_slug === "string" && !!item.options && typeof item.options === "object"
  && Number.isInteger(item.quantity) && item.quantity > 0 && amount(item.unit_vnd) && amount(item.unit_usd_minor);

function stored() {
  try {
    return localStorage.getItem(key) ?? "";
  } catch {
    return "";
  }
}

function parse(text: string): SavedLine[] {
  try {
    const found: unknown = JSON.parse(text);
    return Array.isArray(found) ? found.filter(isSaved) : [];
  } catch {
    return [];
  }
}

export const readSaved = () => parse(stored());

/** False when the browser keeps nothing. */
function write(lines: SavedLine[]) {
  try {
    if (lines.length) localStorage.setItem(key, JSON.stringify(lines));
    else localStorage.removeItem(key);
  } catch {
    return false;
  }
  // The browser tells only the other tabs.
  window.dispatchEvent(new Event("storage"));
  return true;
}

/** Puts a line aside; the same version again adds to the quantity and takes the newer price. */
export function keepForLater({ sku, product_slug, name_vi, name_en, options, quantity, unit_vnd, unit_usd_minor, includes_bike }: CartLine) {
  const lines = readSaved();
  const before = lines.find((line) => line.sku === sku)?.quantity ?? 0;
  return write([{ sku, product_slug: product_slug!, name_vi, name_en, options, quantity: before + quantity, unit_vnd, unit_usd_minor, includes_bike }, ...lines.filter((line) => line.sku !== sku)]);
}

export const takeSaved = (sku: string, quantity: number) =>
  write(readSaved().map((line) => line.sku === sku ? { ...line, quantity: line.quantity - quantity } : line).filter((line) => line.quantity > 0));

export const clearSaved = () => write([]);

function subscribe(changed: () => void) {
  window.addEventListener("storage", changed);
  return () => window.removeEventListener("storage", changed);
}

export function useSaved() {
  const text = useSyncExternalStore(subscribe, stored);
  return useMemo(() => parse(text), [text]);
}

/** The saved line as the shop sells it now, beside the quantity of that version in the cart. Without a variant it is no longer sold. */
export function savedNow(line: Pick<SavedLine, "sku" | "quantity" | "unit_vnd" | "unit_usd_minor">, product: Pick<BikeDetail, "variants"> | undefined, inCart: number, currency: Currency) {
  const variant = product?.variants.find(({ sku }) => sku === line.sku);
  const [before, now] = currency === "VND" ? [line.unit_vnd, variant?.price_vnd ?? null] : [line.unit_usd_minor, variant?.price_usd_minor ?? null];
  return {
    variant,
    movable: !variant || variant.price_vnd === null ? 0 : Math.max(0, Math.min(line.quantity, Math.min(variant.available, maxQuantity) - inCart)),
    repriced: before !== null && now !== null && before !== now,
  };
}
