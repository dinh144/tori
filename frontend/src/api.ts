export type Locale = "vi" | "en";
export type Currency = "VND" | "USD";

export interface UsdRate {
  source: string;
  effective_on: string;
}

export interface BikeCard {
  poster_path?: string | null;
  slug: string;
  category: string;
  category_name?: string;
  name: string;
  demo: boolean;
  from_price_vnd: number | null;
  from_price_usd_minor: number | null;
  usd_rate: UsdRate | null;
  available: number;
}

export type GearKind = "accessory" | "helmet" | "part" | "tool" | "wear" | "electronics";
export type GearCard = BikeCard & { kind: GearKind };
export type ProductCard = BikeCard & { kind: GearKind | "bike" };

export interface BikeMedia {
  id?: number;
  version?: string;
  glb_path: string | null;
  poster_path: string;
  angle_paths: string[];
  reference_size: string | null;
  photo_alts?: string[];
}

export interface BikeDetail {
  provenance: { photos?: { url: string; color?: string }[]; price?: { converted?: boolean } | null };
  slug: string;
  name: string;
  description: string;
  category: string;
  category_name?: string;
  photos?: { url: string; alt: string }[];
  specs: Record<string, unknown>;
  media: BikeMedia | null;
  demo: boolean;
  usd_rate: UsdRate | null;
  variants: {
    sku: string;
    size: string | null;
    finish: string | null;
    paint_hex: string | null;
    media: BikeMedia | null;
    price_vnd: number | null;
    purchasable: boolean;
    price_usd_minor: number | null;
    available: number;
  }[];
}

export type GearDetail = Omit<BikeDetail, "variants"> & {
  kind: GearKind | "bike";
  variants: (BikeDetail["variants"][number] & { options: Record<string, string> })[];
};

async function request<T>(path: string, locale: Locale, signal: AbortSignal, filters?: Record<string, string>): Promise<T> {
  const query = new URLSearchParams({ ...filters, locale });
  const response = await fetch(`/api${path}?${query}`, {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) throw new Response(null, { status: response.status });
  return response.json() as Promise<T>;
}

export const getBikes = (locale: Locale, signal: AbortSignal, filters?: Record<string, string>) =>
  request<BikeCard[]>("/bikes", locale, signal, { limit: "100", ...filters });

export const getBikeCategories = (locale: Locale, signal: AbortSignal) =>
  request<{ code: string; name: string }[]>("/catalogue/categories", locale, signal, { kind: "bike" });

export const getBike = (slug: string, locale: Locale, signal: AbortSignal) =>
  request<BikeDetail>(`/bikes/${encodeURIComponent(slug)}`, locale, signal);

export const getGear = (kind: GearKind, locale: Locale, signal: AbortSignal, filters: Record<string, string>) =>
  request<GearCard[]>("/products", locale, signal, { kind, limit: "100", ...filters });

/** Every product of every kind, page by page. */
export async function getProducts(locale: Locale, signal: AbortSignal) {
  const products: ProductCard[] = [];
  let page: ProductCard[];
  do {
    page = await request<ProductCard[]>("/products", locale, signal, { limit: "100", offset: String(products.length) });
    products.push(...page);
  } while (page.length === 100);
  return products;
}

export const getGearDetail = (slug: string, locale: Locale, signal: AbortSignal) =>
  request<GearDetail>(`/products/${encodeURIComponent(slug)}`, locale, signal);

export interface CartLine {
  bike_unit_id: string | null;
  sku: string;
  product_slug: string | null;
  name_vi: string | null;
  name_en: string | null;
  options: Record<string, string>;
  quantity: number;
  unit_vnd: number | null;
  unit_usd_minor: number | null;
  includes_bike: boolean;
  stock: { store_id: number; available: number }[];
}

export interface Cart {
  checkout_id: string;
  revision: number;
  usd_rate: UsdRate | null;
  lines: CartLine[];
  services: { id: string; service: string; store_id: number; starts_at: string }[];
}

export class ShopApiError extends Error {
  constructor(readonly status: number, readonly code?: string, readonly order?: { id: string; state: string; payment_method?: string }, readonly detail?: unknown) {
    super(code ?? `HTTP ${status}`);
  }
}

export async function shopRequest<T>(path: string, method = "GET", body?: unknown, headers?: Record<string, string>): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    credentials: "same-origin",
    headers: { Accept: "application/json", ...(body === undefined ? {} : { "Content-Type": "application/json" }), ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    const detail = error?.detail;
    throw new ShopApiError(response.status, typeof detail?.code === "string" ? detail.code : undefined,
      typeof detail?.order_id === "string" && typeof detail?.state === "string" ? { id: detail.order_id, state: detail.state, payment_method: detail.payment_method } : undefined, detail);
  }
  return response.json() as Promise<T>;
}

export const getCart = () => shopRequest<Cart>("/cart");

export function changeCartLine(checkout_id: string, revision: number, sku: string, quantity: number) {
  const path = `/cart/lines/${encodeURIComponent(sku)}`;
  return quantity === 0
    ? shopRequest<Cart>(`${path}?${new URLSearchParams({ checkout_id, revision: String(revision) })}`, "DELETE")
    : shopRequest<Cart>(path, "PUT", { checkout_id, revision, quantity });
}

export const removeCartService = (checkout_id: string, revision: number, id: string) =>
  shopRequest<Cart>(`/cart/services/${encodeURIComponent(id)}`, "DELETE", { checkout_id, revision });

export function formatPrice(minorUnits: number, locale: Locale, currency: Currency) {
  const units = currency === "USD" ? minorUnits / 100 : minorUnits;
  return new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US", {
    style: "currency",
    currency,
  }).format(units);
}
