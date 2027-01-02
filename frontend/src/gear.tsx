import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router";

import { getGear, getGearDetail } from "./api";
import type { GearCard, Display, GearDetail, GearKind } from "./api";
import { Button } from "./components/ui/button";
import { finishPhotos, Viewer } from "./media";
import { ProductList } from "./product-list";
import { ProductGuides, RecentlyViewed, SimilarProducts } from "./product-extras";
import { recordRecentlyViewed, toViewedProduct } from "./recently-viewed";
import { DetailShape, firstVariant, ProductFacts, ProductStage } from "./product-stage";
import { gearEntries } from "./shop-menu";
import { ProductQuestions } from "./chat";
import { ProductWarranty } from "./warranty";
import { ProductReviews } from "./reviews";
import { ErrorState, PageHeader } from "./states";
import "./gear-detail.css";
import { Discussion } from "./discussion";
import { usePageTitle } from "./page-title";
import "./gear.css";

const sections = {
  "riding-gear": ["accessory", "helmet", "wear", "electronics"],
  "parts-tools": ["part", "tool"],
} satisfies Record<string, GearKind[]>;

export const names = {
  accessory: { vi: "Phụ kiện", en: "Accessories" },
  helmet: { vi: "Mũ bảo hiểm", en: "Helmets" },
  wear: { vi: "Trang phục", en: "Clothing" },
  electronics: { vi: "Thiết bị điện tử", en: "Electronics" },
  part: { vi: "Phụ tùng", en: "Parts" },
  tool: { vi: "Dụng cụ", en: "Tools" },
};

export const copy = {
  vi: { missing: "Không tìm thấy sản phẩm.", filter: "Chỉ hiện hàng có sẵn", stock: (count: number) => `Còn ${count} sản phẩm`, count: (count: number) => `${count} sản phẩm`, show: "Xem sản phẩm" },
  en: { missing: "Product not found.", filter: "In stock only", stock: (count: number) => `${count} in stock`, count: (count: number) => `${count} ${count === 1 ? "product" : "products"}`, show: "Show products" },
};

export function GearCatalogue({ section, title, locale, currency }: Display & { section: keyof typeof sections; title: string }) {
  const text = copy[locale];
  const vi = locale === "vi";
  const parts = section === "parts-tools";
  const [otherPath, otherName] = gearEntries[parts ? 0 : 1];
  const kinds: GearKind[] = sections[section];
  const load = useCallback(async (group: string | undefined, filters: Record<string, string>, signal: AbortSignal, first?: (cards: GearCard[]) => void) =>
    (await Promise.all((sections[section] as GearKind[]).filter((kind) => !group || kind === group).map((kind, index, { length }) =>
      // Among several kinds only the first one's cards already stand where the whole list has them.
      getGear(kind, locale, signal, filters, length === 1 || (!index && !filters.sort && !filters.q) ? first : undefined)))).flat(), [section, locale]);
  return <ProductList title={title} groupBy="kind" sizesPerGroup load={load} locale={locale} currency={currency}
    groups={kinds.map((key) => ({ key, cutout: "", name: names[key][locale] }))}
    stockLabel={text.filter} count={text.count} stock={text.stock} show={text.show}
    gear={{
      parts,
      loading: parts ? (vi ? "Đang tải sản phẩm…" : "Loading products…") : (vi ? "Đang tải đồ đi xe…" : "Loading riding gear…"),
      error: parts ? (vi ? "Không tải được sản phẩm." : "Couldn’t load products.") : (vi ? "Không tải được đồ đi xe." : "Couldn’t load riding gear."),
      empty: parts ? (vi ? "Chưa có phụ tùng hoặc dụng cụ." : "No parts or tools listed yet.") : (vi ? "Chưa có đồ đi xe." : "No riding gear listed yet."),
      otherDepartment: <Button render={<Link to={`/${otherPath}`} />}>{otherName[locale]}</Button>,
    }}
    path={({ slug }) => `/gear/${encodeURIComponent(slug)}`} tag={({ kind }) => names[kind][locale]} />;
}

export function GearPage({ locale, currency }: Display) {
  const { slug = "" } = useParams();
  const [result, setResult] = useState<{ key: string; product: GearDetail | "missing" | "error" }>();
  const [selection, setSelection] = useState<{ slug: string; sku: string }>();
  const [attempt, setAttempt] = useState(0);
  const key = `${slug}:${locale}:${attempt}`;
  const text = copy[locale];

  useEffect(() => {
    const controller = new AbortController();
    void getGearDetail(slug, locale, controller.signal).then((product) => {
      if (!controller.signal.aborted) setResult({ key, product });
    }, (error: unknown) => {
      if (!controller.signal.aborted) setResult({ key, product: error instanceof Response && error.status === 404 ? "missing" : "error" });
    });
    return () => controller.abort();
  }, [key, slug, locale]);

  const product = result?.key === key ? result.product : undefined;
  const readyProduct = typeof product === "object" && product.kind !== "bike" ? product : undefined;
  useEffect(() => {
    if (!readyProduct) return;
    const defaultVariant = firstVariant(readyProduct);
    const { media } = finishPhotos(readyProduct, defaultVariant?.finish, defaultVariant?.media);
    recordRecentlyViewed(toViewedProduct(readyProduct, readyProduct.kind, locale, media?.poster_path ?? readyProduct.photos?.[0]?.url ?? null));
  }, [readyProduct, locale]);
  usePageTitle(typeof product === "object" ? product.name : product === "missing" ? text.missing : undefined);
  const vi = locale === "vi";
  if (product === undefined) return <DetailShape locale={locale} />;
  if (product === "error") return <ErrorState title={vi ? "Không tải được sản phẩm." : "Couldn’t load product."}
    action={<Button onClick={() => setAttempt((value) => value + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />;
  if (product === "missing" || product.kind === "bike") return <div className="gear-missing">
    <PageHeader title={text.missing} />
    <Button popoverTarget="search-bar">{vi ? "Tìm sản phẩm khác" : "Find another product"}</Button>
    <div>{gearEntries.map(([path, label]) => <Link key={path} to={`/${path}`}>{label[locale]}</Link>)}</div>
  </div>;


  const variant = (selection?.slug === slug && product.variants.find((item) => item.sku === selection.sku))
    || firstVariant(product);
  const { media, shown } = finishPhotos(product, variant?.finish, variant?.media);
  const [path, name] = product.kind === "part" || product.kind === "tool" ? gearEntries[1] : gearEntries[0];
  const outOfStock = !variant || variant.available < 1;
  const allOutOfStock = product.variants.every((item) => item.available < 1);
  return <>
    <article className="product">
      <ProductStage product={product} variant={variant} choose={(sku) => setSelection({ slug, sku })} shown={shown} gear worn={product.kind === "wear"} locale={locale} currency={currency}
        back={<Link className="back-link" to={`/${path}?kind=${product.kind}`}>← {names[product.kind][locale]}<span className="sr-only">, {name[locale]}</span></Link>}
        photos={(stand) => <Viewer key={media?.id ?? media?.poster_path ?? slug} media={media} video={product.video} name={product.name} locale={locale} gear detail stand={stand} />} />
      <SimilarProducts slug={product.slug} outOfStock={outOfStock} allOutOfStock={allOutOfStock} locale={locale} currency={currency} />
      <ProductFacts product={product} estimatedWeight={variant?.estimated_weight} gear locale={locale} />
      <ProductWarranty slug={product.slug} locale={locale} />
      <ProductGuides slug={product.slug} locale={locale} />
      <RecentlyViewed locale={locale} excludeSlug={product.slug} />
    </article>
    <ProductQuestions locale={locale} slug={product.slug} />
    <Discussion key={`talk-${slug}`} topic="product" id={slug} locale={locale} />
    <ProductReviews key={slug} slug={slug} locale={locale} />
  </>;
}
