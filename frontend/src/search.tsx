import { useCallback } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { getProducts } from "./api";
import type { Display, Locale, ProductCard } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { copy, names } from "./gear";
import { pathTitle } from "./page-title";
import { ProductList } from "./product-list";
import { gearEntries, searchAddress } from "./shop-menu";
import { PageHeader } from "./states";
import "./search.css";

const kindNames = { bike: { vi: "Xe đạp", en: "Bikes" }, ...names };

function QueryForm({ locale, query, again }: { locale: Locale; query: string; again: boolean }) {
  const vi = locale === "vi";
  const navigate = useNavigate();
  return <form className="search-query" role="search" aria-label={vi ? "Sửa từ khóa" : "Edit search"}
    onSubmit={(event) => {
      event.preventDefault();
      const q = String(new FormData(event.currentTarget).get("q") ?? "").trim();
      const next = searchAddress(q);
      if (next !== location.pathname + location.search) void navigate(next);
    }}>
    <Input name="q" defaultValue={query} maxLength={80} autoComplete="off" enterKeyHint="search"
      aria-label={vi ? "Tên, hãng hoặc mã hàng (SKU)" : "Name, brand or SKU"} placeholder={vi ? "Tên, hãng hoặc mã hàng" : "Name, brand or SKU"} />
    <Button type="submit">{again ? vi ? "Tìm lại" : "Search again" : vi ? "Tìm" : "Search"}</Button>
  </form>;
}

/** Bikes and gear in one list. The words of the search are in the address, like the filters. */
export function SearchPage({ locale, currency }: Display) {
  const text = copy[locale];
  const vi = locale === "vi";
  const [params] = useSearchParams();
  const query = (params.get("q") ?? "").trim().slice(0, 80);
  const load = useCallback((group: string | undefined, filters: Record<string, string>, signal: AbortSignal, first?: (cards: ProductCard[]) => void) =>
    getProducts(locale, signal, { ...filters, ...(group ? { kind: group } : {}) }, first), [locale]);
  return <ProductList title={pathTitle("/search", locale)!} groupBy="kind" sizesPerGroup load={load} locale={locale} currency={currency}
    groups={Object.entries(kindNames).map(([key, name]) => ({ key, cutout: "", name: name[locale] }))}
    stockLabel={text.filter} count={(count) => vi ? `${count} kết quả` : `${count} ${count === 1 ? "result" : "results"}`}
    stock={(count, card) => card.kind === "bike" && vi ? `Còn ${count} xe` : text.stock(count)} show={text.show}
    path={({ kind, slug }) => `/${kind === "bike" ? "bikes" : "gear"}/${encodeURIComponent(slug)}`} tag={({ kind }) => kindNames[kind][locale]}
    search={{
      header: ({ empty, filtered }) => <PageHeader
        title={query ? vi ? "Kết quả tìm kiếm" : "Search results" : vi ? "Tất cả sản phẩm" : "All products"}
        action={<QueryForm key={query} locale={locale} query={query} again={empty && !filtered} />} />,
      departments: <>
        <p>{vi ? "Thử tên hãng hoặc mã hàng." : "Try a brand or SKU."}</p>
        <div className="toolbar search-departments">
          <Link className="link" to="/bikes">{kindNames.bike[locale]}</Link>
          {gearEntries.map(([path, name]) => <Link className="link" key={path} to={`/${path}`}>{name[locale]}</Link>)}
        </div>
      </>,
    }} />;
}
