import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { priceText, shopRequest } from "./api";
import type { Display, Locale, ProductCard } from "./api";
import { AddToCart, PickupOnly, useCart } from "./cart";
import { ProductPhoto } from "./media";

type Suggestion = {
  card: ProductCard;
  /** Null while a size or a colour still has to be chosen on the product page. */
  sku: string | null;
  reason: "bought_together" | "fits_bike" | "basic";
  /** Demonstration orders helped to find that these are bought together. */
  demo?: boolean;
  /** No recorded weight: with it in the cart nothing can be delivered. */
  pickup_only?: boolean;
  because: string | null;
  bike: string | null;
};
type Personal = { on: boolean; gear: Suggestion[]; services: { order_id: string; bike: string; until: string }[] };

function why({ reason, because, bike, demo }: Suggestion, vi: boolean) {
  const fit = bike && (vi ? `Theo thông số thì hợp với ${bike}.` : `Matches the specifications of ${bike}.`);
  if (reason === "fits_bike") return fit;
  return [reason === "basic" ? (vi ? "Đồ cơ bản cho mọi chuyến đi." : "A basic for every ride.")
    : vi ? `Hay được mua cùng những món như ${because}${demo ? " (dữ liệu demo)" : ""}.` : `Often bought with items like ${because}${demo ? " (demo data)" : ""}.`, fit].filter(Boolean).join(" ");
}

function Suggestions({ items, locale, currency }: Display & { items: Suggestion[] }) {
  const vi = locale === "vi";
  return <ul className="suggestions">{items.map((item) => {
    const { card, sku } = item;
    const path = `/gear/${encodeURIComponent(card.slug)}`;
    return <li key={card.slug}>
      <div className="cart-photo"><ProductPhoto slug={card.slug} path={card.poster_path} name="" locale={locale} loading="lazy" upload sizes="112px" /></div>
      <div>
        <h3><Link to={path}>{card.name}</Link></h3>
        <p>{why(item, vi)}</p>
        {item.pickup_only && <PickupOnly locale={locale} />}
        <strong>{priceText(card.from_price_vnd, card.from_price_usd_minor, card.price_converted, { locale, currency })}</strong>
      </div>
      {sku ? <AddToCart sku={sku} locale={locale} label={vi ? "Thêm vào giỏ" : "Add to cart"} name={card.name} />
        : <Link className="button" to={path} aria-label={`${vi ? "Chọn loại" : "Choose options"}: ${card.name}`}>{vi ? "Chọn loại" : "Choose options"}</Link>}
    </li>;
  })}</ul>;
}

/** Up to three items to go with the cart. Without an answer the cart stays as it is. */
export function CartAddons({ locale, currency }: Display) {
  const { cart } = useCart();
  const [found, setFound] = useState<{ locale: Locale; items: Suggestion[] }>();
  const heading = useRef<HTMLHeadingElement>(null);
  const pressed = useRef(false);
  const checkout = cart?.lines.length ? cart.checkout_id : undefined;
  const revision = cart?.revision;
  useEffect(() => {
    if (!checkout) { setFound(undefined); return; }
    let active = true;
    void shopRequest<Suggestion[]>(`/cart/addons?locale=${locale}`).then((items) => { if (active) setFound({ locale, items }); }, () => { if (active) setFound(undefined); });
    return () => { active = false; };
  }, [checkout, revision, locale]);
  // An item that was added leaves the list with its button, so the keyboard goes on from the title.
  useEffect(() => {
    if (pressed.current && document.activeElement === document.body) heading.current?.focus();
    pressed.current = false;
  }, [found]);
  if (found?.locale !== locale || !found.items.length) return null;
  return <section className="cart-addons" aria-labelledby="addons-heading" onClick={() => { pressed.current = true; }}>
    <h2 id="addons-heading" ref={heading} tabIndex={-1}>{locale === "vi" ? "Có thể bạn cần thêm" : "You may also need"}</h2>
    <Suggestions items={found.items} locale={locale} currency={currency} />
  </section>;
}

/** From the customer's own orders and bikes; a visitor who is not signed in gets nothing here. */
export function PersonalHome({ locale, currency }: Display) {
  const vi = locale === "vi";
  const [found, setFound] = useState<{ locale: Locale; data: Personal }>();
  useEffect(() => {
    let active = true;
    void shopRequest<Personal>(`/me/home?locale=${locale}`).then((data) => { if (active) setFound({ locale, data }); }, () => {});
    return () => { active = false; };
  }, [locale]);
  if (found?.locale !== locale) return null;
  const { gear, services } = found.data;
  if (!gear.length && !services.length) return null;
  const date = new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" });
  return <section className="home-personal" aria-labelledby="personal-heading">
    <h2 id="personal-heading">{vi ? "Dành cho bạn." : "For you."}</h2>
    <p>{vi ? "Dựa trên đơn hàng và xe của bạn. " : "From your own orders and bikes. "}<Link to="/account">{vi ? "Tắt trong tài khoản" : "Turn it off in your account"}</Link></p>
    {!!services.length && <ul className="due-services">{services.map((service) => <li key={service.order_id + service.bike}>
      <div><h3>{vi ? "Bảo dưỡng năm đầu miễn phí" : "Free first-year service"}</h3>
        <p>{vi ? `${service.bike} chưa dùng lượt này, còn đến ${date.format(new Date(service.until))}.` : `Not used yet for ${service.bike}. Free until ${date.format(new Date(service.until))}.`}</p></div>
      <Link className="button" to={`/orders/${service.order_id}`} aria-label={`${vi ? "Đặt lịch" : "Book it"}: ${service.bike}`}>{vi ? "Đặt lịch" : "Book it"}</Link>
    </li>)}</ul>}
    {!!gear.length && <Suggestions items={gear} locale={locale} currency={currency} />}
  </section>;
}
