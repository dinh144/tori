import { useRef, useState } from "react";
import { Link } from "react-router";
import type { Display, ProductCard } from "./api";
import { Button } from "./components/ui/button";
import { favouritePath } from "./favourites";
import { names } from "./gear";
import { usePageTitle } from "./page-title";
import { ProductTile } from "./product-list";
import { RateCredit } from "./rate-credit";
import { request, RequestError, useAdminData } from "./staff-request";
import { CardShapes, ErrorState, Loading, Nothing, PageHeader } from "./states";

type Favourites = { cards: ProductCard[]; gone: { slug: string; name: string }[] };

export function FavouritesPage({ locale, currency }: Display) {
  const vi = locale === "vi";
  const title = vi ? "Sản phẩm yêu thích" : "Favourites";
  usePageTitle(title);
  const [version, setVersion] = useState(0);
  const { data: loaded, error } = useAdminData<Favourites | null>(`/me/favourites?locale=${locale}&v=${version}`);
  // By slug, not a new list: two removals can be on their way at once.
  const [removed, setRemoved] = useState<ReadonlySet<string>>(new Set());
  const [failed, setFailed] = useState("");
  const data = loaded && { cards: loaded.cards.filter(({ slug }) => !removed.has(slug)), gone: loaded.gone.filter(({ slug }) => !removed.has(slug)) };
  const heading = useRef<HTMLHeadingElement>(null);

  async function remove(slug: string) {
    setFailed("");
    try {
      await request(favouritePath(slug), { method: "DELETE" });
      setRemoved((slugs) => new Set(slugs).add(slug));
      heading.current?.focus();
    } catch (failure) {
      // The session ended: ask again, which shows the way to sign in.
      if (failure instanceof RequestError && failure.status === 401) setVersion(version + 1);
      else setFailed(slug);
    }
  }

  const removing = (slug: string, name: string) => <>
    <Button variant="outline" aria-label={vi ? `Bỏ lưu: ${name}` : `Remove: ${name}`} onClick={() => void remove(slug)}>{vi ? "Bỏ lưu" : "Remove"}</Button>
    {failed === slug && <small role="alert">{vi ? "Chưa bỏ được. Hãy thử lại." : "Could not remove it. Try again."}</small>}
  </>;

  return <>
    <PageHeader title={title} headingRef={heading} />
    {error ? <ErrorState title={vi ? "Không tải được danh sách." : "Couldn’t load favourites."}
      action={<Button onClick={() => setVersion((current) => current + 1)}>{vi ? "Thử lại" : "Try again"}</Button>} />
      : data === undefined ? <Loading locale={locale}><CardShapes count={4} /></Loading>
      : data === null ? <p className="notice" data-tone="info"><Link to="/account/login" state={{ next: "/favourites" }}>{vi ? "Đăng nhập tài khoản khách hàng để xem sản phẩm đã lưu" : "Sign in with a customer account to see what you saved"}</Link></p>
      : !data.cards.length && !data.gone.length ? <Nothing next={<Button render={<Link to="/bikes" />}>{vi ? "Xem xe đạp" : "Shop bikes"}</Button>}>{vi ? "Bạn chưa lưu sản phẩm nào." : "You have not saved anything yet."}</Nothing>
      : <>
        {!!data.cards.length && <ul className="shop-list" aria-label={title}>
          {data.cards.map((card) => <li key={card.slug}>
            <ProductTile card={card} locale={locale} currency={currency} path={card.kind === "bike" ? `/bikes/${encodeURIComponent(card.slug)}` : `/gear/${encodeURIComponent(card.slug)}`}
              tag={card.kind === "bike" ? card.category_name ?? card.category : names[card.kind][locale]}
              stock={!card.available ? (vi ? "Hết hàng" : "Out of stock") : card.kind === "bike" ? (vi ? `Còn ${card.available} xe` : `${card.available} in stock`) : vi ? `Còn ${card.available} sản phẩm` : `${card.available} in stock`} />
            {removing(card.slug, card.name)}
          </li>)}
        </ul>}
        {!!data.gone.length && <>
          <h2>{vi ? "Không còn bán" : "No longer sold"}</h2>
          <ul className="account-orders list-none pl-0">{data.gone.map(({ slug, name }) => <li key={slug}><span>{name}</span><span>{removing(slug, name)}</span></li>)}</ul>
        </>}
        {currency === "USD" && <RateCredit locale={locale} rate={data.cards[0]?.usd_rate} />}
      </>}
  </>;
}
