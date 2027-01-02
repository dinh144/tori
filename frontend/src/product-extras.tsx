import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { X } from "lucide-react";
import { getSimilarProducts, priceText } from "./api";
import type { Display, Locale, ProductCard } from "./api";
import { BrandLogo } from "./brand-logo";
import { Button } from "./components/ui/button";
import { bikeCutout, cutouts } from "./cutouts";
import { useJournal, type ArticleSummary } from "./journal";
import { ProductPhoto } from "./media";
import { clearRecentlyViewed, removeRecentlyViewed, useRecentlyViewed } from "./recently-viewed";
import { sizeRange } from "./variant-choices";
import "./shop-tiles.css";
import "./product-extras.css";

const productPath = (kind: ProductCard["kind"], slug: string) =>
  kind === "bike" ? `/bikes/${encodeURIComponent(slug)}` : `/gear/${encodeURIComponent(slug)}`;

export function ProductGuides({ slug, locale }: { slug: string; locale: Locale }) {
  const guides = useJournal<Pick<ArticleSummary, "slug" | "title">[]>(
    `/products/${encodeURIComponent(slug)}/guides?locale=${locale}`,
  )?.data;
  if (!guides?.length) return null;

  return <section className="product-facts" aria-labelledby="product-guides-heading">
    <h2 id="product-guides-heading">{locale === "vi" ? "Bài viết liên quan" : "Related guides"}</h2>
    <ul className="space-y-2">
      {guides.map((guide) => <li key={guide.slug}>
        <Link className="link" to={`/journal/${guide.slug}`}>{guide.title}</Link>
      </li>)}
    </ul>
  </section>;
}

export function SimilarProducts({ slug, outOfStock, allOutOfStock, locale, currency }: Display & {
  slug: string;
  outOfStock: boolean;
  allOutOfStock: boolean;
}) {
  const vi = locale === "vi";
  const key = `${slug}:${locale}`;
  const [state, setState] = useState<{ key: string; items: ProductCard[] }>();

  useEffect(() => {
    if (!outOfStock) return;
    const controller = new AbortController();
    void getSimilarProducts(slug, locale, controller.signal, 4).then(
      (items) => {
        if (!controller.signal.aborted) setState({ key, items });
      },
      () => {
        // Degrade quietly if alternatives cannot load so no extra error noise appears.
        if (!controller.signal.aborted) setState({ key, items: [] });
      },
    );
    return () => controller.abort();
  }, [key, slug, locale, outOfStock]);

  if (!outOfStock) return null;
  const loaded = state?.key === key ? state.items : undefined;
  if (!loaded?.length) return null;

  return <section className="product-extras" aria-labelledby="similar-heading">
    <div className="extras-head">
      <div>
        <h2 id="similar-heading">{vi ? "Mẫu tương tự đang còn hàng" : "Similar models in stock"}</h2>
        <p className="extras-note">{allOutOfStock
          ? (vi ? "Sản phẩm này hiện tạm hết hàng. Dưới đây là các mẫu cùng loại còn sẵn." : "This model is currently out of stock. Here are similar models available now.")
          : (vi ? "Phiên bản bạn chọn đang tạm hết. Bạn có thể xem các mẫu cùng loại còn hàng." : "The selected option is out of stock. You can also check similar models available now.")}</p>
      </div>
    </div>
    <ul className="extras-grid">
      {loaded.map((card) => <li key={card.slug} className="extras-card">
        <Link className="shop-tile" to={productPath(card.kind, card.slug)}>
          <span className="shop-photo" data-bike={!!bikeCutout(card.slug) || undefined} data-plain={!cutouts[card.slug] || undefined}>
            <ProductPhoto slug={card.slug} path={card.poster_path} name="" locale={locale} upload loading="lazy" sizes="(max-width: 760px) 44vw, 22vw" />
          </span>
          <small>{card.category_name ?? card.category}</small>
          <BrandLogo brand={card.brand} name={card.name} />
          <h3>{card.name}</h3>
          <strong>{priceText(card.from_price_vnd, card.from_price_usd_minor, card.price_converted, { locale, currency })}</strong>
          {!!card.sizes.length && <small>{sizeRange(card.sizes, locale)}</small>}
          <small data-in="true">{vi ? `Còn ${card.available} sản phẩm` : `${card.available} in stock`}</small>
        </Link>
      </li>)}
    </ul>
  </section>;
}

export function RecentlyViewed({ locale, excludeSlug }: {
  locale: Locale;
  excludeSlug?: string;
}) {
  const vi = locale === "vi";
  const all = useRecentlyViewed();
  const items = excludeSlug ? all.filter((entry) => entry.slug !== excludeSlug) : all;
  const removeRefs = useRef(new Map<string, HTMLButtonElement>());
  const pendingFocus = useRef<string | null>(null);

  useEffect(() => {
    const target = pendingFocus.current;
    if (!target) return;
    pendingFocus.current = null;
    if (target === "__main__") {
      document.getElementById("main")?.focus();
      return;
    }
    removeRefs.current.get(target)?.focus();
  }, [items]);

  if (!items.length) return null;

  return <section className="product-extras" aria-labelledby="recent-heading">
    <div className="extras-head">
      <h2 id="recent-heading">{vi ? "Vừa xem" : "Recently viewed"}</h2>
      <Button type="button" variant="ghost" className="extras-clear" onClick={() => {
        pendingFocus.current = "__main__";
        clearRecentlyViewed();
      }}>
        {vi ? "Xóa tất cả" : "Clear all"}
      </Button>
    </div>
    <ul className="extras-grid">
      {items.map((item, index) => {
        const displayName = item.names[locale] ?? item.name;
        const displayCategory = item.categories[locale] ?? item.category_name;
        return <li key={item.slug} className="extras-card">
          <Button
            ref={(node) => {
              if (node) removeRefs.current.set(item.slug, node);
              else removeRefs.current.delete(item.slug);
            }}
            type="button"
            variant="outline"
            className="extras-remove"
            aria-label={vi ? `Xóa ${displayName} khỏi vừa xem` : `Remove ${displayName} from recently viewed`}
            onClick={() => {
              pendingFocus.current = items.length > 1
                ? (items[index + 1]?.slug ?? items[index - 1]?.slug ?? "__main__")
                : "__main__";
              removeRecentlyViewed(item.slug);
            }}
          >
            <X aria-hidden="true" />
          </Button>
          <Link className="shop-tile" to={productPath(item.kind, item.slug)}>
            <span className="shop-photo" data-bike={!!bikeCutout(item.slug) || undefined} data-plain={!cutouts[item.slug] || undefined}>
              <ProductPhoto slug={item.slug} path={item.poster_path} name="" locale={locale} upload loading="lazy" sizes="(max-width: 760px) 44vw, 22vw" />
            </span>
            <small>{displayCategory}</small>
            <BrandLogo brand={item.brand} name={displayName} />
            <h3>{displayName}</h3>
          </Link>
        </li>;
      })}
    </ul>
  </section>;
}
