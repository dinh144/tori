import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearRecentlyViewed,
  readRecentlyViewed,
  RECENTLY_VIEWED_KEY,
  RECENTLY_VIEWED_LIMIT,
  recordRecentlyViewed,
  removeRecentlyViewed,
  resetRecentlyViewedMemory,
  toViewedProduct,
  type ViewedProduct,
} from "./recently-viewed";
import type { BikeDetail } from "./api";

function makeStorage() {
  const store = new Map<string, string>();
  return {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => { store.set(key, value); },
    removeItem: (key: string) => { store.delete(key); },
    clear: () => { store.clear(); },
  };
}

function makeItem(slug: string, overrides: Partial<ViewedProduct> = {}): ViewedProduct {
  return {
    slug,
    kind: "bike",
    name: `Bike ${slug}`,
    names: { vi: `Xe ${slug}` },
    brand: "Giant",
    category: "city",
    category_name: "Thành phố",
    categories: { vi: "Thành phố" },
    poster_path: null,
    viewed_at: 100,
    ...overrides,
  };
}

describe("recently-viewed", () => {
  const storage = makeStorage();

  beforeEach(() => {
    storage.clear();
    resetRecentlyViewedMemory();
    vi.stubGlobal("window", {
      localStorage: storage,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("records, deduplicates, merges bilingual fields, and keeps newest first", () => {
    recordRecentlyViewed(makeItem("a", { viewed_at: 1 }));
    recordRecentlyViewed(makeItem("b", { viewed_at: 2 }));
    recordRecentlyViewed(
      makeItem("a", {
        name: "Bike A EN",
        names: { en: "Bike A EN" },
        category_name: "City",
        categories: { en: "City" },
        viewed_at: 3,
      }),
    );

    const items = readRecentlyViewed();
    expect(items.map((item) => item.slug)).toEqual(["a", "b"]);
    expect(items[0].names).toEqual({ vi: "Xe a", en: "Bike A EN" });
    expect(items[0].categories).toEqual({ vi: "Thành phố", en: "City" });
  });

  it("caps stored items at RECENTLY_VIEWED_LIMIT", () => {
    for (let i = 0; i < RECENTLY_VIEWED_LIMIT + 3; i += 1) {
      recordRecentlyViewed(makeItem(`slug-${i}`, { viewed_at: i }));
    }
    const items = readRecentlyViewed();
    expect(items).toHaveLength(RECENTLY_VIEWED_LIMIT);
    expect(items[0].slug).toBe(`slug-${RECENTLY_VIEWED_LIMIT + 2}`);
  });

  it("removes a single item and clears all items", () => {
    recordRecentlyViewed(makeItem("a"));
    recordRecentlyViewed(makeItem("b"));
    removeRecentlyViewed("a");
    expect(readRecentlyViewed().map((item) => item.slug)).toEqual(["b"]);
    clearRecentlyViewed();
    expect(readRecentlyViewed()).toEqual([]);
  });

  it("ignores corrupt JSON, invalid entries, and legacy price/stock fields", () => {
    storage.setItem(RECENTLY_VIEWED_KEY, "{not-json");
    expect(readRecentlyViewed()).toEqual([]);
    storage.setItem(
      RECENTLY_VIEWED_KEY,
      JSON.stringify([
        null,
        { slug: "", kind: "bike", name: "Bad", category: "city" },
        { slug: "ok", kind: "unknown", name: "Bad", category: "city" },
        {
          ...makeItem("valid"),
          from_price_vnd: 9_999_000,
          from_price_usd_minor: 40000,
          price_converted: true,
          available: 99,
        },
      ]),
    );
    const items = readRecentlyViewed();
    expect(items.map((item) => item.slug)).toEqual(["valid"]);
    expect(items[0]).not.toHaveProperty("from_price_vnd");
    expect(items[0]).not.toHaveProperty("from_price_usd_minor");
    expect(items[0]).not.toHaveProperty("price_converted");
    expect(items[0]).not.toHaveProperty("available");
  });

  it("falls back safely in memory when localStorage throws", () => {
    vi.stubGlobal("window", {
      localStorage: {
        getItem: () => { throw new Error("SecurityError"); },
        setItem: () => { throw new Error("QuotaExceededError"); },
        removeItem: () => { throw new Error("SecurityError"); },
      },
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    });
    expect(readRecentlyViewed()).toEqual([]);
    recordRecentlyViewed(makeItem("mem-1"));
    expect(readRecentlyViewed().map((item) => item.slug)).toEqual(["mem-1"]);
    removeRecentlyViewed("mem-1");
    expect(readRecentlyViewed()).toEqual([]);
    recordRecentlyViewed(makeItem("mem-2"));
    clearRecentlyViewed();
    expect(readRecentlyViewed()).toEqual([]);
  });

  it("converts BikeDetail into a viewed record without stale price or stock", () => {
    const detail: BikeDetail = {
      provenance: { brand: "Trek", price: { converted: true } },
      slug: "trek-fx-2",
      name: "Trek FX 2",
      description: "",
      category: "city",
      category_name: "City",
      specs: {},
      revision: 1,
      media: null,
      demo: false,
      usd_rate: null,
      card_limit_vnd: 99_999_999,
      variants: [
        { revision: 1, sku: "1", options: {}, size: "L", finish: null, paint_hex: null, media: null, price_vnd: 15_000_000, purchasable: true, price_usd_minor: 60000, available: 2, pickup_only: false },
      ],
    };
    const viewed = toViewedProduct(detail, "bike", "en", "/cutouts/trek-fx-2.webp");
    expect(viewed.slug).toBe("trek-fx-2");
    expect(viewed.brand).toBe("Trek");
    expect(toViewedProduct({ ...detail, brand: "Trek Vietnam" }, "bike", "en").brand).toBe("Trek Vietnam");
    expect(toViewedProduct({ ...detail, brand: null }, "bike", "en").brand).toBeNull();
    expect(viewed.names).toEqual({ en: "Trek FX 2" });
    expect(viewed.categories).toEqual({ en: "City" });
    expect(viewed).not.toHaveProperty("from_price_vnd");
    expect(viewed).not.toHaveProperty("available");
  });
});
