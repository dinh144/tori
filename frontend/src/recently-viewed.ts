import { useEffect, useState } from "react";
import type { BikeDetail, Locale, ProductCard } from "./api";

export const RECENTLY_VIEWED_KEY = "tori-recently-viewed";
export const RECENTLY_VIEWED_LIMIT = 8;

const validKinds = new Set<ProductCard["kind"]>([
  "bike",
  "accessory",
  "helmet",
  "part",
  "tool",
  "wear",
  "electronics",
]);

export interface ViewedProduct {
  slug: string;
  kind: ProductCard["kind"];
  name: string;
  names: Partial<Record<Locale, string>>;
  brand: string | null;
  category: string;
  category_name: string;
  categories: Partial<Record<Locale, string>>;
  poster_path: string | null;
  viewed_at: number;
}

let memoryItems: ViewedProduct[] = [];
const listeners = new Set<() => void>();

function notify() {
  for (const listener of listeners) listener();
}

function asLocaleMap(value: unknown): Partial<Record<Locale, string>> {
  if (!value || typeof value !== "object") return {};
  const record = value as Record<string, unknown>;
  const result: Partial<Record<Locale, string>> = {};
  if (typeof record.vi === "string" && record.vi) result.vi = record.vi;
  if (typeof record.en === "string" && record.en) result.en = record.en;
  return result;
}

function normalize(raw: unknown): ViewedProduct | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  if (typeof item.slug !== "string" || !item.slug.trim()) return null;
  if (typeof item.kind !== "string" || !validKinds.has(item.kind as ProductCard["kind"])) return null;
  if (typeof item.name !== "string" || !item.name.trim()) return null;
  if (typeof item.category !== "string" || !item.category.trim()) return null;
  const categoryName = typeof item.category_name === "string" && item.category_name.trim()
    ? item.category_name
    : item.category;
  return {
    slug: item.slug,
    kind: item.kind as ProductCard["kind"],
    name: item.name,
    names: asLocaleMap(item.names),
    brand: typeof item.brand === "string" ? item.brand : null,
    category: item.category,
    category_name: categoryName,
    categories: asLocaleMap(item.categories),
    poster_path: typeof item.poster_path === "string" ? item.poster_path : null,
    viewed_at: typeof item.viewed_at === "number" && Number.isFinite(item.viewed_at) ? item.viewed_at : 0,
  };
}

export function readRecentlyViewed(): ViewedProduct[] {
  try {
    const raw = window.localStorage.getItem(RECENTLY_VIEWED_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const deduped = new Map<string, ViewedProduct>();
    for (const entry of parsed) {
      const normalized = normalize(entry);
      if (normalized && !deduped.has(normalized.slug)) {
        deduped.set(normalized.slug, normalized);
      }
    }
    const items = [...deduped.values()].slice(0, RECENTLY_VIEWED_LIMIT);
    memoryItems = items;
    return items;
  } catch {
    return memoryItems.slice(0, RECENTLY_VIEWED_LIMIT);
  }
}

function writeRecentlyViewed(items: ViewedProduct[]) {
  const next = items.slice(0, RECENTLY_VIEWED_LIMIT);
  memoryItems = next;
  try {
    window.localStorage.setItem(RECENTLY_VIEWED_KEY, JSON.stringify(next));
  } catch {
    // localStorage may be blocked or full; keep the in-memory copy for this session.
  }
  notify();
}

export function toViewedProduct(
  product: BikeDetail,
  kind: ProductCard["kind"],
  locale: Locale,
  posterPath: string | null = null,
): ViewedProduct {
  const categoryName = product.category_name ?? product.category;
  // The same source as the product page, so a renamed or retired brand reads the same on the shelf.
  const brand = product.brand !== undefined ? product.brand : product.provenance.brand;
  return {
    slug: product.slug,
    kind,
    name: product.name,
    names: { [locale]: product.name },
    brand: typeof brand === "string" ? brand : null,
    category: product.category,
    category_name: categoryName,
    categories: { [locale]: categoryName },
    poster_path: posterPath,
    viewed_at: Date.now(),
  };
}

export function recordRecentlyViewed(item: ViewedProduct): ViewedProduct[] {
  const current = readRecentlyViewed();
  const previous = current.find((entry) => entry.slug === item.slug);
  const merged: ViewedProduct = {
    ...item,
    names: { ...previous?.names, ...item.names },
    categories: { ...previous?.categories, ...item.categories },
    poster_path: item.poster_path ?? previous?.poster_path ?? null,
    viewed_at: item.viewed_at || Date.now(),
  };
  const next = [merged, ...current.filter((entry) => entry.slug !== item.slug)].slice(0, RECENTLY_VIEWED_LIMIT);
  writeRecentlyViewed(next);
  return next;
}

export function removeRecentlyViewed(slug: string): ViewedProduct[] {
  const next = readRecentlyViewed().filter((entry) => entry.slug !== slug);
  writeRecentlyViewed(next);
  return next;
}

export function clearRecentlyViewed(): void {
  memoryItems = [];
  try {
    window.localStorage.removeItem(RECENTLY_VIEWED_KEY);
  } catch {
    // Ignore storage removal errors when localStorage is blocked.
  }
  notify();
}

export function resetRecentlyViewedMemory(): void {
  memoryItems = [];
}

export function useRecentlyViewed(): ViewedProduct[] {
  const [items, setItems] = useState<ViewedProduct[]>(() => readRecentlyViewed());
  useEffect(() => {
    const sync = () => setItems(readRecentlyViewed());
    listeners.add(sync);
    const onStorage = (event: StorageEvent) => {
      if (event.key === null || event.key === RECENTLY_VIEWED_KEY) sync();
    };
    window.addEventListener("storage", onStorage);
    return () => {
      listeners.delete(sync);
      window.removeEventListener("storage", onStorage);
    };
  }, []);
  return items;
}
