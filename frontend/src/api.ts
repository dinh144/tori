import type { BenchItem, BuildExplanation } from "./bench-data";
import { ask } from "./early";
export type Locale = "vi" | "en";
export type Currency = "VND" | "USD";
export type Display = { locale: Locale; currency: Currency };

export interface UsdRate {
  source: string;
  effective_on: string;
  /** The exact decimal the server converts with; missing from a server older than this page. */
  vnd_per_usd?: string;
}

export type PreOwnedGrade = "like_new" | "good" | "fair";
export type InspectionStatus = "excellent" | "good" | "fair" | "replaced";

export interface PreOwnedCard {
  unit_code: string;
  condition_grade: PreOwnedGrade;
  store_id: number;
  warranty_months: number;
}

export interface PreOwnedDetail extends PreOwnedCard {
  condition: string;
  inspection_checks: Record<"frame" | "brakes" | "drivetrain" | "wheels" | "tyres", InspectionStatus>;
  frame_serial: string | null;
  inspected_at: string;
}

export interface BikeCard {
  poster_path?: string | null;
  slug: string;
  category: string;
  category_name?: string;
  name: string;
  brand?: string | null;
  demo: boolean;
  from_price_vnd: number | null;
  from_price_usd_minor: number | null;
  /** True when the price is converted from the maker's price abroad; the shop marks it with ≈. */
  price_converted: boolean;
  sizes: string[];
  /** The filter's plain colours, not the maker's names; missing from a server older than this page. */
  colours?: string[];
  /** With a colour filter: the maker's names of the finishes it found; missing from a server older than this page. */
  finishes?: string[];
  usd_rate: UsdRate | null;
  available: number;
  /** How well a search found it, 0 is best; null without a search. */
  search_rank?: number | null;
  pre_owned?: PreOwnedCard | null;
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
  /** Where the camera stands to see the model as the photo does; only the shop's own models have it. */
  orbit?: string;
}

export interface OfficialVideo {
  provider: "self" | "youtube" | "vimeo";
  embed_url: string;
  source_url: string;
  title: string;
  poster_path?: string | null;
  rights_record: string;
}

type MakerSource = { source_url: string; accessed_on: string };
export type MakerNote = MakerSource & Record<Locale, string>;
type PublicMakerNote = MakerSource & { text: string };

export interface BikeDetail {
  recall?: { title: string; text: string; check: string; inquiry: string; source: string } | null;
  provenance: { photos?: { url: string; source_url: string; color?: string }[]; price?: { converted?: boolean } | null; brand?: string; geometry?: unknown; sources?: unknown };
  slug: string;
  name: string;
  brand?: string | null;
  description: string;
  box_contents?: PublicMakerNote | null;
  assembly?: PublicMakerNote | null;
  category: string;
  category_name?: string;
  photos?: { url: string; alt: string }[];
  video?: OfficialVideo | null;
  specs: Record<string, unknown>;
  revision: number;
  media: BikeMedia | null;
  demo: boolean;
  usd_rate: UsdRate | null;
  /** The most one card payment takes; an order above it needs a deposit. */
  card_limit_vnd: number;
  pre_owned?: PreOwnedDetail | null;
  variants: {
    revision: number;
    sku: string;
    options: Record<string, string>;
    size: string | null;
    finish: string | null;
    paint_hex: string | null;
    media: BikeMedia | null;
    price_vnd: number | null;
    purchasable: boolean;
    price_usd_minor: number | null;
    available: number;
    pickup_only: boolean;
    estimated_weight?: { grams: number; source_name: string; source_url: string; accessed_on: string } | null;
  }[];
}

export type GearDetail = BikeDetail & { kind: GearKind | "bike" };

async function request<T>(path: string, locale: Locale, signal: AbortSignal, filters?: Record<string, string>): Promise<T> {
  const query = new URLSearchParams({ ...filters, locale });
  const response = await ask(`/api${path}?${query}`, {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) throw new Response(null, { status: response.status });
  return response.json() as Promise<T>;
}

/** Every card. `first` gets the first page when more follow, so a page can show it at once. */
async function allCards<Card>(path: string, locale: Locale, signal: AbortSignal, filters?: Record<string, string>, first?: (cards: Card[]) => void) {
  const cards = await request<Card[]>(path, locale, signal, { ...filters, limit: "100" });
  if (cards.length < 100) return cards;
  first?.([...cards]);
  let page: Card[];
  // The server adds up the stock of the whole shop for each page, so the rest comes in few, large ones.
  do {
    page = await request<Card[]>(path, locale, signal, { ...filters, limit: "500", offset: String(cards.length) });
    cards.push(...page);
  } while (page.length === 500);
  return cards;
}

export const getBikes = (locale: Locale, signal: AbortSignal, filters?: Record<string, string>, first?: (cards: ProductCard[]) => void) =>
  allCards("/bikes", locale, signal, filters, first);

export const getBench = (bike: string, locale: Locale, signal: AbortSignal) =>
  request<BenchItem[]>("/bench/" + encodeURIComponent(bike), locale, signal);

export async function explainBench(bike: string, items: Pick<BenchItem, "slug" | "sku">[], locale: Locale, signal?: AbortSignal): Promise<BuildExplanation> {
  const response = await fetch(`/api/bench/${encodeURIComponent(bike)}/explanation`, {
    method: "POST",
    credentials: "same-origin",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify({ items, locale }),
    signal,
  });
  if (!response.ok) throw new Response(null, { status: response.status });
  return response.json() as Promise<BuildExplanation>;
}

export const getBikeCategories = (locale: Locale, signal: AbortSignal) =>
  request<{ code: string; name: string }[]>("/catalogue/categories", locale, signal, { kind: "bike" });

export const getBike = (slug: string, locale: Locale, signal: AbortSignal) =>
  request<BikeDetail>(`/bikes/${encodeURIComponent(slug)}`, locale, signal);

export const getGear = (kind: GearKind, locale: Locale, signal: AbortSignal, filters: Record<string, string>, first?: (cards: GearCard[]) => void) =>
  allCards("/products", locale, signal, { ...filters, kind }, first);

/** Every product of every kind, page by page. */
export async function getProducts(locale: Locale, signal: AbortSignal, filters?: Record<string, string>, first?: (cards: ProductCard[]) => void) {
  return allCards("/products", locale, signal, filters, first);
}

export const getGearDetail = (slug: string, locale: Locale, signal: AbortSignal) =>
  request<GearDetail>(`/products/${encodeURIComponent(slug)}`, locale, signal);

/** Tells the shop that a product page was opened, for the popular sort. No cookie goes along. */
export const countView = (slug: string) =>
  void fetch(`/api/products/${encodeURIComponent(slug)}/view`, { method: "POST", credentials: "omit" }).catch(() => {});

/** A search came back empty. The shop checks the words itself and keeps them without saying who asked. */
export const countMiss = (q: string) =>
  void fetch("/api/search-misses", { method: "POST", credentials: "omit", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ q }) }).catch(() => {});

export const getSimilarProducts = (slug: string, locale: Locale, signal: AbortSignal, limit = 4) =>
  request<ProductCard[]>(`/products/${encodeURIComponent(slug)}/similar`, locale, signal, { limit: String(limit) });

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
  /** Null when no usable weight is recorded: the item can only be picked up. */
  weight_grams: number | null;
  includes_bike: boolean;
  stock: { store_id: number; available: number }[];
}

export interface Cart {
  checkout_id: string;
  pending_order_id?: string | null;
  revision: number;
  usd_rate: UsdRate | null;
  card_limit_vnd: number;
  lines: CartLine[];
  services: { id: string; service: string; store_id: number; starts_at: string }[];
}

export class ShopApiError extends Error {
  constructor(readonly status: number, readonly code?: string, readonly order?: { id: string; state: string }, readonly sku?: string, readonly fields: string[] = [], readonly limit?: { value: number; currency?: Currency }, readonly reason?: string, readonly discountCodes: string[] = []) {
    super(code ?? `HTTP ${status}`);
  }
}

export async function shopRequest<T>(path: string, method = "GET", body?: unknown, headers?: Record<string, string>, signal?: AbortSignal): Promise<T> {
  const response = await ask(`/api${path}`, {
    method,
    signal,
    credentials: "same-origin",
    headers: { Accept: "application/json", ...(body === undefined ? {} : { "Content-Type": "application/json" }), ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    const detail = error?.detail;
    throw new ShopApiError(response.status, typeof detail?.code === "string" ? detail.code : undefined,
      typeof detail?.order_id === "string" && typeof detail?.state === "string" ? { id: detail.order_id, state: detail.state } : undefined,
      typeof detail?.sku === "string" ? detail.sku : undefined,
      Array.isArray(detail) ? detail.map((item) => String(item?.loc?.[1])) : [],
      typeof detail?.limit === "number" ? { value: detail.limit, currency: detail.currency } : undefined,
      typeof detail?.reason === "string" ? detail.reason : undefined,
      Array.isArray(detail?.discount_codes) ? detail.discount_codes.filter((code: unknown) => typeof code === "string") : []);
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

/** The order code people say and type: the staff search finds it. */
export const orderCode = (id: string) => id.slice(0, 8).toUpperCase();

/** The demo history has no tracking numbers and says so in their place, in Vietnamese. */
export const trackingText = (tracking: string, locale: Locale) => locale === "en" && tracking === "Dữ liệu demo" ? "Demo data" : tracking;

/** The time of day in Vietnam, where the shop is, whatever clock the browser has. */
export const shopTime = (moment: string, locale: Locale) =>
  new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(moment));

/** A catalogue price in the buyer's currency, with ≈ when it is converted, or the reason why there is none. */
export function priceText(vnd: number | null, usdMinor: number | null, converted: boolean | undefined, { locale, currency }: Display) {
  const amount = currency === "VND" ? vnd : usdMinor;
  if (amount !== null) return `${converted ? "≈\u00a0" : ""}${formatPrice(amount, locale, currency)}`;
  if (vnd === null) return locale === "vi" ? "Giá chưa xác minh" : "Price unverified";
  return locale === "vi" ? "Chưa có giá USD." : "USD pricing is unavailable.";
}

export function rewardNumber(value: number, locale: Locale) {
  return new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US").format(value);
}
