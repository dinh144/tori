import type { Locale } from "./api";
import { readPrice } from "./typed-numbers";

export type CounterItem = { slug?: string; sku: string; name_vi: string | null; name_en: string | null; options: Record<string, string>; unit_vnd: number; available: number; exact?: boolean };
export type CounterCart = {
  /** Names this one sale to the server, so it is recorded once however often it is sent. */
  key: string;
  lines: (CounterItem & { quantity: number })[];
  codes: string[];
  /** The sale was sent and its answer has not come: nothing may change until the server is asked. */
  sent: boolean;
  /** The items that were scanned and did not fit any more. */
  over?: string[];
};

// The limits of the web cart, see checkout.py.
export const maxLines = 10;
export const maxQuantity = 10;

export const emptyCart = (): CounterCart => ({ key: crypto.randomUUID(), lines: [], codes: [], sent: false });

type SaleDraft = { cart: CounterCart; received: string; contact: { name: string; email: string; phone: string } };

export function withSaleCart(draft: SaleDraft | undefined, cart: CounterCart): SaleDraft {
  if (draft?.cart.key === cart.key && cart.lines.length && !cart.sent) return { ...draft, cart };
  return { cart, received: "", contact: { name: "", email: "", phone: "" } };
}

/** The cart this clerk left at this store. It holds goods only, never the customer's contact. */
export function loadCart(place: string): CounterCart {
  try {
    const cart = JSON.parse(localStorage.getItem(place) ?? "null") as CounterCart | null;
    if (cart && typeof cart.key === "string" && Array.isArray(cart.lines) && Array.isArray(cart.codes)) return cart;
  } catch { /* unreadable: start again */ }
  return emptyCart();
}

export function saveCart(place: string, cart: CounterCart) {
  try {
    localStorage.setItem(place, JSON.stringify(cart));
  } catch { /* a full or closed storage: the cart lives as long as the page */ }
}

/** One more of this item. Scanning again counts up; the server has the last word on the stock. */
export function withItem(cart: CounterCart, { exact: _, ...item }: CounterItem): CounterCart {
  const line = cart.lines.find((row) => row.sku === item.sku);
  if (line ? line.quantity >= maxQuantity : cart.lines.length >= maxLines) return { ...cart, over: [...new Set([...cart.over ?? [], item.sku])] };
  const lines = line ? cart.lines.map((row) => row === line ? { ...row, ...item, quantity: row.quantity + 1 } : row) : [...cart.lines, { ...item, quantity: 1 }];
  return { ...cart, lines };
}

/** The digits of a typed amount, at most eleven: a bar code scanned into the field is not an amount. */
export const cashDigits = (text: string) => {
  const digits = readPrice(text) ?? "";
  return digits.length > 11 ? "" : digits;
};

export const groupDigits = (digits: string, locale: Locale) => digits && Number(digits).toLocaleString(locale === "vi" ? "vi-VN" : "en-US");

/** What an amount field shows after a key: plain digits are grouped, "500k" and a started "1,5 triệu" stay as typed. */
export const cashText = (text: string, shown: string, locale: Locale) =>
  /[^\d.,]/.test(text) || text.length > shown.length && /^\d+[.,]\d{0,2}$/.test(text) ? text : groupDigits(cashDigits(text.replace(/\D/g, "")), locale);
