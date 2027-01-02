import { useCallback } from "react";
import { getProducts } from "./api";
import type { Display, GearKind, ProductCard } from "./api";
import { copy, names, onWheel } from "./gear";
import { pathTitle } from "./page-title";
import { ProductList } from "./product-list";

const kindNames = { bike: { vi: "Xe đạp", en: "Bikes" }, ...names };

/** Bikes and gear in one list. The words of the search are in the address, like the filters. */
export function SearchPage({ locale, currency }: Display) {
  const text = copy[locale];
  const load = useCallback((group: string | undefined, filters: Record<string, string>, signal: AbortSignal, first?: (cards: ProductCard[]) => void) =>
    getProducts(locale, signal, { ...filters, ...(group ? { kind: group } : {}) }, first), [locale]);
  return <ProductList title={pathTitle("/search", locale)!} groupBy="kind" sizesPerGroup load={load} locale={locale} currency={currency}
    groups={Object.entries(kindNames).map(([key, name]) => ({ key, cutout: key === "bike" ? "trek-fx-2-gen-4" : onWheel[key as GearKind], name: name[locale] }))}
    stockLabel={text.filter} count={(count, cards) => cards.every(({ kind }) => kind === "bike")
      ? locale === "vi" ? `${count} xe` : `${count} ${count === 1 ? "bike" : "bikes"}`
      : text.count(count)}
    stock={(count, card) => card.kind === "bike" && locale === "vi" ? `Còn ${count} xe` : text.stock(count)} show={text.show}
    path={({ kind, slug }) => `/${kind === "bike" ? "bikes" : "gear"}/${encodeURIComponent(slug)}`} tag={({ kind, category_name }) => kind === "bike" ? category_name ?? kindNames.bike[locale] : kindNames[kind][locale]} />;
}
