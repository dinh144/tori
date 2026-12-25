export type CounterItem = { sku: string; name_vi: string | null; name_en: string | null; options: Record<string, string>; unit_vnd: number; available: number; exact?: boolean };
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
  const digits = text.replace(/\D/g, "").replace(/^0+(?=\d)/, "");
  return digits.length > 11 ? "" : digits;
};
