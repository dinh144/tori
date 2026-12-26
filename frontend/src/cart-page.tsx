import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { changeCartLine, changeCartVariant, formatPrice, getGearDetail, priceText, ShopApiError } from "./api";
import type { BikeDetail, Cart, CartLine, Currency, Locale } from "./api";
import { aboveCardLimit, CartContents, cartProblems, depositInstead, DepositRule, lineName, linePhoto, messages, PickupOnly, pickupOnlyNames, useCards, useCart } from "./cart";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { ProductPhoto } from "./media";
import { Tick } from "./reflow";
import { extraPart } from "./lazy-page";
import { keepForLater, maxQuantity, savedNow, takeSaved, useSaved } from "./saved-for-later";
import type { SavedLine } from "./saved-for-later";
import { SignInToBuy } from "./sign-in-to-buy";
import { Loading, WaitButton } from "./states";
import { useResource } from "./use-resource";
import { optionText, variantChoices } from "./variant-choices";
import { WheelTop } from "./wheel-top";

const CartAddons = extraPart(async () => (await import("./suggestions")).CartAddons);

type Display = { locale: Locale; currency: Currency };

const texts = {
  vi: {
    change: "Đổi cỡ, màu", version: "Cỡ và màu", apply: "Đổi", single: "Sản phẩm này chỉ có một phiên bản.", left: (count: number) => `còn ${count}`, soldOut: "hết hàng",
    tooMany: (count: number) => `Giỏ sẽ có ${count} món phiên bản này, mỗi phiên bản tối đa ${maxQuantity}. Hãy giảm số lượng trước.`,
    short: (left: number, count: number) => `Phiên bản này còn ${left}, giỏ sẽ có ${count}. Hãy giảm số lượng trước.`,
    joins: (count: number) => `Phiên bản này đã có trong giỏ. Hai dòng sẽ gộp thành một, số lượng ${count}.`,
    bound: "Phiên bản này trong giỏ dành cho một xe của bạn nên không đổi số lượng được.",
    unknown: "Chưa xem được giá và tồn kho hiện tại. Hãy tải lại trang.",
    save: "Để dành", unsaved: "Trình duyệt không lưu được, món hàng vẫn ở trong giỏ.",
    saved: "Để dành mua sau", savedNote: "Danh sách chỉ có trên trình duyệt này, không giữ hàng và không giữ giá. Đăng xuất sẽ xóa danh sách.",
    back: "Chuyển vào giỏ", remove: "Xóa", removeSaved: "Xóa khỏi danh sách để dành", quantity: "Số lượng", gone: "Cửa hàng không còn bán phiên bản này.", none: "Hết hàng",
    repriced: (price: string) => `Giá đã đổi. Lúc để dành là ${price}.`,
    part: (count: number) => `Lúc này chỉ chuyển được ${count} vào giỏ, phần còn lại vẫn để dành.`, full: "Giỏ đã có hết số lượng mua được của phiên bản này.",
  },
  en: {
    change: "Change size, colour", version: "Size and colour", apply: "Change", single: "This product has only one version.", left: (count: number) => `${count} left`, soldOut: "sold out",
    tooMany: (count: number) => `Your cart would hold ${count} of this version, and the most is ${maxQuantity}. Reduce the quantity first.`,
    short: (left: number, count: number) => `Only ${left} of this version left; your cart would hold ${count}. Reduce the quantity first.`,
    joins: (count: number) => `This version is already in your cart. The two lines become one, quantity ${count}.`,
    bound: "This version in your cart is for one bike of yours, so its quantity cannot change.",
    unknown: "Could not check the current price and stock. Reload the page.",
    save: "Save for later", unsaved: "Your browser could not save it, so the item is still in your cart.",
    saved: "Saved for later", savedNote: "This list is only in this browser and holds neither stock nor price. Signing out clears it.",
    back: "Move to cart", remove: "Remove", removeSaved: "Remove from the saved list", quantity: "Quantity", gone: "The shop no longer sells this version.", none: "Sold out",
    repriced: (price: string) => `The price has changed. It was ${price} when you saved it.`,
    part: (count: number) => `Only ${count} can move to your cart now; the rest stays saved.`, full: "Your cart already holds all you can buy of this version.",
  },
};

/** `again` asks for price and stock anew; the last answer stands until the new one is here, so the controls keep the focus. */
function useProduct(slug: string, locale: Locale) {
  const [asked, setAsked] = useState(0);
  const now = useResource(useCallback((signal: AbortSignal) => getGearDetail(slug, locale, signal), [slug, locale, asked]));
  const [last, setLast] = useState(now);
  if (now.status !== "loading" && now !== last) setLast(now);
  return { product: asked && now.status === "loading" ? last : now, again: () => setAsked((count) => count + 1) };
}
/** Two versions of one product need two names for a screen reader. */
const versionName = (line: Parameters<typeof lineName>[0] & Pick<CartLine, "options">, locale: Locale) => [lineName(line, locale), optionText(line.options, locale)].filter(Boolean).join(", ");
const quantityOf = (cart: Cart | undefined, sku: string) => cart?.lines.find((line) => line.sku === sku)?.quantity ?? 0;

/** The shop keeps the quantity of an item for one bike that the customer owns. */
const isBound = (cart: Cart | undefined, sku: string) => !!cart?.lines.find((line) => line.sku === sku)?.bike_unit_id;

/** In the order of the product page: by colour, then from the small size to the large. */
function inOrder(variants: BikeDetail["variants"]) {
  const choices = variantChoices(variants);
  return variants.toSorted((a, b) => choices.reduce((found, { key, values }) => found || values.indexOf(a.options[key]) - values.indexOf(b.options[key]), 0));
}

/** One list of whole versions with their price and stock; the cart changes only after the button. */
function VersionPicker({ line, locale, currency }: Display & { line: CartLine }) {
  const { cart, busy, run } = useCart();
  const text = texts[locale];
  const { product, again } = useProduct(line.product_slug!, locale);
  const [sku, setSku] = useState(line.sku);
  if (product.status === "loading") return <Loading locale={locale} rows={1} />;
  if (product.status === "error") return <p role="alert">{product.missing ? text.gone : text.unknown}</p>;
  const variants = inOrder(product.data.variants);
  if (!variants.length) return <p role="status">{text.gone}</p>;
  if (!variants.some((variant) => variant.sku !== line.sku)) return <p role="status">{text.single}</p>;
  const chosen = sku === line.sku ? undefined : variants.find((variant) => variant.sku === sku);
  const there = quantityOf(cart, sku);
  const count = line.quantity + there;
  const refused = chosen && (isBound(cart, sku) ? text.bound : count > maxQuantity ? text.tooMany(count) : count > chosen.available ? chosen.available ? text.short(chosen.available, count) : text.none : undefined);
  async function apply() {
    if (!await run((now) => changeCartVariant(now.checkout_id, now.revision, line.sku, sku))) again();
  }
  const offer = (variant: BikeDetail["variants"][number]) => `${priceText(variant.price_vnd, variant.price_usd_minor, product.data.provenance.price?.converted, { locale, currency })} · ${variant.available ? text.left(variant.available) : text.soldOut}`;
  return <div className="cart-version">
    <label>{text.version}
      <NativeSelect autoFocus aria-label={`${text.version}: ${versionName(line, locale)}`} value={sku} disabled={busy} onChange={(event) => setSku(event.target.value)}>
        {/* A version that left the shop is still what the line holds. */}
        {!variants.some((variant) => variant.sku === line.sku) && <NativeSelectOption value={line.sku}>{optionText(line.options, locale)}</NativeSelectOption>}
        {variants.map((variant) => <NativeSelectOption key={variant.sku} value={variant.sku} disabled={!variant.purchasable && variant.sku !== line.sku}>
          {optionText(variant.options, locale) || variant.sku} · {offer(variant)}
        </NativeSelectOption>)}
      </NativeSelect>
    </label>
    {/* A phone cuts the end of the closed list. */}
    {chosen && <p>{offer(chosen)}</p>}
    <p role="status">{refused ?? (chosen && there > 0 ? text.joins(count) : "")}</p>
    {chosen?.pickup_only && line.weight_grams !== null && <PickupOnly locale={locale} />}
    <WaitButton size="sm" busy={busy} disabled={!chosen || !!refused} onClick={() => void apply()}>{text.apply}</WaitButton>
  </div>;
}

function LineMore({ line, locale, currency }: Display & { line: CartLine }) {
  const { busy, run } = useCart();
  const [open, setOpen] = useState(false);
  const [unsaved, setUnsaved] = useState(false);
  const text = texts[locale];
  const name = versionName(line, locale);
  // An item for one bike that the customer owns belongs to that bike.
  if (!line.product_slug || line.bike_unit_id) return null;

  function save() {
    const kept = keepForLater(line);
    setUnsaved(!kept);
    if (kept) void run(async (cart) => {
      try {
        return await changeCartLine(cart.checkout_id, cart.revision, line.sku, 0);
      } catch (error) {
        // Without an answer of the shop, also behind a gateway error, the line may be gone from the cart, so it stays in the list.
        if (error instanceof ShopApiError && error.status < 500) takeSaved(line.sku, line.quantity);
        throw error;
      }
    });
  }

  return <>
    <div className="cart-more">
      {!!Object.keys(line.options).length && <WaitButton variant="ghost" size="sm" busy={busy} aria-expanded={open} aria-label={`${text.change}: ${name}`} onClick={() => setOpen(!open)}>{text.change}</WaitButton>}
      <WaitButton variant="ghost" size="sm" busy={busy} aria-label={`${text.save}: ${name}`} onClick={save}>{text.save}</WaitButton>
    </div>
    {unsaved && <p role="alert">{text.unsaved}</p>}
    {open && <VersionPicker line={line} locale={locale} currency={currency} />}
  </>;
}

function SavedRow({ line, cart, locale, currency }: Display & { line: SavedLine; cart: Cart }) {
  const { busy, run } = useCart();
  const text = texts[locale];
  const name = lineName(line, locale);
  const label = versionName(line, locale);
  const { product, again } = useProduct(line.product_slug, locale);
  const known = product.status === "ready" || product.status === "error" && product.missing;
  const data = product.status === "ready" ? product.data : undefined;
  const inCart = quantityOf(cart, line.sku);
  const bound = isBound(cart, line.sku);
  const { variant, movable: free, repriced } = savedNow(line, data, inCart, currency);
  const movable = bound ? 0 : free;
  const price = (vnd: number | null, usd: number | null) => priceText(vnd, usd, data?.provenance.price?.converted, { locale, currency });

  async function back() {
    if (await run((now) => changeCartLine(now.checkout_id, now.revision, line.sku, quantityOf(now, line.sku) + movable))) takeSaved(line.sku, movable);
    else again();
  }

  return <li className="cart-line">
    <div className="cart-photo"><ProductPhoto slug={linePhoto(line)} name="" locale={locale} sizes="112px" /></div>
    <div>
      <h3>{data ? <Link to={`/${line.includes_bike ? "bikes" : "gear"}/${encodeURIComponent(line.product_slug)}`}>{name}</Link> : name}</h3>
      <p>{optionText(line.options, locale)}</p>
      <p>{text.quantity}: {line.quantity}</p>
      {product.status === "loading" && <Loading locale={locale} rows={1} />}
      {product.status === "error" && !product.missing && <p role="alert">{text.unknown}</p>}
      {known && !variant && <p data-short>{text.gone}</p>}
      {variant && <p data-short={!variant.available || undefined}>{variant.available ? messages[locale].stock(variant.available) : text.none}</p>}
      {repriced && <p data-short>{text.repriced(price(line.unit_vnd, line.unit_usd_minor))}</p>}
      {movable > 0 && movable < line.quantity && <p>{text.part(movable)}</p>}
      {!!variant?.purchasable && !movable && <p>{bound ? text.bound : text.full}</p>}
    </div>
    <div className="cart-deal">
      {variant && <strong>{price(variant.price_vnd, variant.price_usd_minor)}</strong>}
      {variant && <WaitButton variant="outline" busy={busy} disabled={!movable} aria-label={`${text.back}: ${label}`} onClick={() => void back()}>{text.back}</WaitButton>}
      <WaitButton variant="ghost" busy={busy} aria-label={`${text.removeSaved}: ${label}`} onClick={() => takeSaved(line.sku, line.quantity)}>{text.remove}</WaitButton>
    </div>
  </li>;
}

/** Lines put aside, outside the cart and all its sums. shortcut: each row asks for its own product; ask for all at once when people save dozens. */
function Saved({ cart, locale, currency }: Display & { cart: Cart }) {
  const lines = useSaved();
  const text = texts[locale];
  return !!lines.length && <section className="cart-saved" aria-labelledby="saved-heading">
    <h2 id="saved-heading">{text.saved}</h2>
    <p>{text.savedNote}</p>
    <ul className="cart-lines">{lines.map((line) => <SavedRow key={line.sku} line={line} cart={cart} locale={locale} currency={currency} />)}</ul>
  </section>;
}

export function CartPage({ locale, currency }: Display) {
  const { cart, refresh } = useCart();
  const cards = useCards(locale);
  const text = messages[locale];
  const vi = locale === "vi";
  useEffect(() => { void refresh(); }, [refresh]);
  const lines = cart?.lines ?? [];
  const problems = cart ? cartProblems(cart, locale) : [];
  const above = !!cart && aboveCardLimit(cart);
  // shortcut: the cart knows no delivery fee or service price, 5 million covers both today; raise it when they do. In English such a cart is charged in dollars, far from the limit.
  const limit = cart && (above || (vi && aboveCardLimit(cart, 5_000_000))) ? formatPrice(cart.card_limit_vnd, locale, "VND") : undefined;
  const known = lines.filter((line) => (currency === "VND" ? line.unit_vnd : line.unit_usd_minor) != null);
  const sum = (unit: "unit_vnd" | "unit_usd_minor") => known.reduce((total, line) => total + (line[unit] ?? 0) * line.quantity, 0);
  const subtotal = known.length ? priceText(sum("unit_vnd"), sum("unit_usd_minor"), known.some(({ product_slug }) => cards?.get(product_slug ?? "")?.price_converted), { locale, currency })
    : vi ? "Chưa có giá" : "No price yet";
  const unpriced = lines.length - known.length;
  const items = useMemo(() => [...new Set(cart?.lines.map(linePhoto))].slice(0, 5).map((cutout) => ({ key: cutout, cutout })), [cart]);
  return <section className="cart-page">
    <WheelTop items={items}>
      <h1>{text.title}</h1>
      <p>{text.noHold}</p>
    </WheelTop>
    <div className="cart-body">
      <div>
        <CartContents locale={locale} currency={currency} cards={cards} more={(line) => <LineMore line={line} locale={locale} currency={currency} />} />
        {cart && <Saved cart={cart} locale={locale} currency={currency} />}
      </div>
      {cart && (lines.length > 0 || cart.services.length > 0) && <section className="cart-summary" aria-labelledby="summary-heading">
        <h2 id="summary-heading">{vi ? "Tóm tắt" : "Summary"}</h2>
        <dl>
          {!!lines.length && <><dt className="cart-subtotal">{vi ? "Tạm tính" : "Subtotal"}</dt><dd className="cart-subtotal"><Tick>{subtotal}</Tick></dd></>}
          {!!lines.length && <><dt>{vi ? "Nhận tại cửa hàng" : "Store pickup"}</dt><dd>{vi ? "Không mất phí" : "Free"}</dd></>}
          {!!lines.length && <><dt>{vi ? "Giao tận nơi" : "Delivery"}</dt><dd>{pickupOnlyNames(cart, locale).length ? (vi ? "Không có cho giỏ hàng này" : "Not available for this cart")
            : limit ? (vi ? `Không có cho giỏ hàng này nếu tổng sau giảm giá trên ${limit}, tính cả phí giao hàng và dịch vụ` : `Not available for this cart if the total after discounts is above ${limit}, with the delivery fee and services`)
            : vi ? "Chưa tính, tùy khu vực bạn chọn ở bước sau" : "Not included; depends on the area you choose next"}</dd></>}
          {!!cart.services.length && <><dt>{text.services}</dt><dd>{vi ? "Chưa tính, hiện ở bước sau" : "Not included; shown at the next step"}</dd></>}
        </dl>
        {/* The server takes no deposit for a cart with workshop services. */}
        {above && !cart.services.length && <p><DepositRule locale={locale} limit={cart.card_limit_vnd} /> {vi ? "Tính theo tổng sau giảm giá và khoản thu cũ." : "This counts the total after discounts and trade-in credit."}</p>}
        {limit && cart.services.length > 0 && <p>{vi ? `Tổng sau giảm giá, tính cả dịch vụ, nếu trên ${limit} thì vượt quá mức tối đa của một lần thanh toán bằng thẻ.` : `If the total after discounts, with the services, is above ${limit}, it is more than one card payment allows.`}{above && ` ${depositInstead(locale)}`}</p>}
        {unpriced > 0 && known.length > 0 && <p>{vi ? `Chưa gồm ${unpriced} món chưa có giá.` : `${unpriced} unpriced ${unpriced === 1 ? "item is" : "items are"} not included.`}</p>}
        {problems.length ? <p role="status" className="notice">{problems.join(" ")} {vi ? "Hãy giảm số lượng hoặc xóa món đó để thanh toán." : "Reduce the quantity or remove the item to check out."}</p> : <>{!cart.services.length && <SignInToBuy locale={locale} />}<div className="cart-checkout">
          {!!lines.length && <strong aria-hidden="true"><Tick>{subtotal}</Tick></strong>}
          <Link className="button inverse" to="/checkout">{vi ? "Tiếp tục thanh toán" : "Continue to checkout"}</Link>
        </div></>}
        <small>{vi ? "Tổng cuối cùng hiện ra trước khi bạn trả tiền." : "You see the final total before you pay."}</small>
      </section>}
      {/* Last: it arrives after the cart, and must not push the total away. */}
      <CartAddons locale={locale} currency={currency} />
    </div>
  </section>;
}
