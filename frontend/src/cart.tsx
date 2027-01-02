import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { ShoppingBag } from "lucide-react";
import { playShopSound } from "./shop-sound";
import { changeCartLine, formatPrice, getCart, getProducts, priceText, removeCartService, shopRequest, ShopApiError } from "./api";
import type { Cart, CartLine, Currency, Locale, ProductCard } from "./api";
import type { CartBike, Misfit } from "./cart-fit";
import { cutouts, finishCutout } from "./cutouts";
import { ProductPhoto } from "./media";
import { cashNeedsSignIn, usePaymentMethods } from "./sign-in-to-buy";
import { Tick, useReflow } from "./reflow";
import { optionText } from "./variant-choices";
import { RateCredit } from "./rate-credit";
import { extraPart } from "./lazy-page";
import { Button } from "./components/ui/button";
import { Empty } from "./components/ui/empty";
import { Sheet, SheetClose, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle, SheetTrigger } from "./components/ui/sheet";
import { Loading, Nothing, PageHeader, WaitButton } from "./states";
import "./cart.css";

const CartAddons = extraPart(async () => (await import("./suggestions")).CartAddons);

type Display = { locale: Locale; currency: Currency };

/** Reloading does not help: only a customer or a guest has a cart. */
export const staffCart = {
  vi: "Tài khoản nhân viên không có giỏ hàng. Hãy đăng xuất ở trang Tài khoản để mua hàng.",
  en: "Staff accounts have no cart. Sign out on the Account page to shop.",
};

const messages = {
  vi: {
    title: "Giỏ hàng", page: "Xem giỏ hàng", close: "Đóng", empty: "Giỏ hàng đang trống.", add: "Thêm vào giỏ", addLoose: "Thêm vào giỏ (không lắp đặt)",
    busy: "Đang cập nhật giỏ hàng…", error: "Không thể xác nhận giỏ hàng. Hãy tải lại trước khi chỉnh sửa.", staff: staffCart.vi, retry: "Tải lại giỏ hàng", changed: "Giỏ hàng đã thay đổi. Hãy xem lại rồi thử lại.",
    stockChanged: "Tồn kho đã thay đổi. Hãy xem lại số lượng.", priceUnknown: "Giá chưa xác minh.", perUnit: "mỗi sản phẩm", noHold: "Thêm vào giỏ không giữ hàng.",
    remove: "Xóa", decrease: "Giảm số lượng", increase: "Tăng số lượng", quantity: "Số lượng", stock: (count: number) => `Còn ${count} sản phẩm`,
    added: "Đã thêm vào giỏ hàng.", partial: (count: number, total: number) => `${count}/${total} món đã có trong giỏ; các món còn lại chưa thêm được.`, services: "Dịch vụ xưởng", noStock: "Không đủ hàng cho số lượng đã chọn.", full: "Giỏ đã đủ 10 món khác nhau. Hãy đặt đơn này trước.",
  },
  en: {
    title: "Cart", page: "View cart", close: "Close", empty: "Your cart is empty.", add: "Add to cart", addLoose: "Add to cart (unfitted)",
    busy: "Updating cart…", error: "Could not confirm your cart. Refresh it before editing.", staff: staffCart.en, retry: "Refresh cart", changed: "Your cart changed. Review it and try again.",
    stockChanged: "Stock changed. Review your quantity.", priceUnknown: "Price unverified.", perUnit: "per item", noHold: "Adding items to your cart does not reserve them.",
    remove: "Remove", decrease: "Decrease quantity", increase: "Increase quantity", quantity: "Quantity", stock: (count: number) => `${count} in stock`,
    added: "Added to your cart.", partial: (count: number, total: number) => `${count} of ${total} items are in your cart; the rest could not be added.`, services: "Workshop services", noStock: "Not enough stock for the selected quantity.", full: "Your cart already holds 10 different items. Order these first.",
  },
};

type CartNotice = "error" | "staff" | "changed" | "stockChanged" | "full" | "priceUnknown";

function useCartState() {
  const [cart, setCart] = useState<Cart>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<CartNotice>();
  const current = useRef<Cart | undefined>(undefined);
  const pending = useRef(false);
  const generation = useRef(0);

  const publish = useCallback((value?: Cart) => {
    current.current = value;
    setCart(value);
  }, []);

  const run = useCallback(async (edit?: (value: Cart) => Promise<Cart>) => {
    if (pending.current) return false;
    pending.current = true;
    const started = generation.current;
    setBusy(true);
    setNotice(undefined);
    try {
      const initial = edit ? current.current ?? await getCart() : await getCart();
      if (started !== generation.current) return false;
      const next = edit ? await edit(initial) : initial;
      if (started !== generation.current) return false;
      publish(next);
      return true;
    } catch (error) {
      if (started !== generation.current) return false;
      if (edit && error instanceof ShopApiError && error.status === 409) {
        try {
          const updated = await getCart();
          if (started !== generation.current) return false;
          publish(updated);
          setNotice(error.code === "cart_changed" ? "changed" : error.code === "stock_unavailable" ? "stockChanged" : error.code === "price_unverified" ? "priceUnknown" : error.code === "cart_full" ? "full" : "changed");
          return false;
        } catch {
          if (started !== generation.current) return false;
          publish();
        }
      } else {
        publish();
      }
      setNotice(error instanceof ShopApiError && error.code === "customer_session_required" ? "staff" : "error");
      return false;
    } finally {
      if (started === generation.current) {
        pending.current = false;
        setBusy(false);
      }
    }
  }, [publish]);

  const refresh = useCallback(() => run(), [run]);
  const invalidate = useCallback(() => {
    generation.current += 1;
    pending.current = false;
    publish();
    setNotice(undefined);
    void run();
  }, [publish, run]);
  return { cart, busy, notice, refresh, run, invalidate };
}

const CartContext = createContext<ReturnType<typeof useCartState> | null>(null);

export function CartProvider({ children }: { children: ReactNode }) {
  return <CartContext.Provider value={useCartState()}>{children}</CartContext.Provider>;
}

export function useCart() {
  const state = useContext(CartContext);
  if (!state) throw new Error("Cart provider is missing");
  return state;
}

const lineName = (line: CartLine, locale: Locale) => (locale === "vi" ? line.name_vi : line.name_en) ?? line.sku;
const inStock = (line: CartLine) => line.stock.reduce((total, store) => total + store.available, 0);

/** One sentence for each line that cannot be bought as it is now. */
export function cartProblems(cart: Cart, locale: Locale) {
  const vi = locale === "vi";
  return cart.lines.flatMap((line) => {
    const name = lineName(line, locale);
    const available = inStock(line);
    if (available === 0) return vi ? `${name} đã hết hàng.` : `${name} is sold out.`;
    if (available < line.quantity) return vi ? `${name} chỉ còn ${available}, trong giỏ có ${line.quantity}.` : `Only ${available} of ${name} left; your cart has ${line.quantity}.`;
    if (line.unit_vnd === null) return vi ? `${name} chưa có giá xác minh.` : `${name} has no verified price.`;
    return [];
  });
}

/** Said wherever an item without a usable weight is shown, before the customer picks a delivery method. */
export function PickupOnly({ locale, names }: { locale: Locale; names?: string[] }) {
  const vi = locale === "vi";
  return <p><strong>{vi ? "Chỉ nhận tại cửa hàng" : "Store pickup only"}{names && `: ${names.join(", ")}`}.</strong>{" "}
    {vi ? "Chưa có cân nặng chính thức để tính phí giao hàng." : "There is no official weight to work out a delivery fee."}</p>;
}

/** The server picks the currency by this sum. A deposit and delivery follow the total after discounts and trade-in credit, which the cart does not know. */
export const aboveCardLimit = (cart: Cart, extra = 0) => cart.lines.reduce((total, line) => total + (line.unit_vnd ?? 0) * line.quantity, extra) > cart.card_limit_vnd;

/** Why goods above the limit cannot be ordered, and what to change. */
export const depositInstead = (locale: Locale) => locale === "vi"
  ? "Để đặt cọc 10% và trả phần còn lại tại cửa hàng, hãy chọn nhận tại cửa hàng đang có đủ hàng và bỏ dịch vụ sửa xe khỏi giỏ."
  : "To pay a 10% deposit and the rest at the store, choose pickup at a store that has all the items and remove workshop services from the cart.";

export function DepositRule({ locale, limit }: { locale: Locale; limit: number }) {
  const amount = formatPrice(limit, locale, "VND");
  return <>{locale === "vi" ? `Đơn trên ${amount}: trả qua mạng thì đặt cọc 10% bằng thẻ, hàng được giữ 7 ngày; trả tiền mặt, nếu bước Kiểm tra đơn có cách này, thì trả tại cửa hàng. Chỉ nhận tại cửa hàng.`
    : `Orders above ${amount}: paying online takes a 10% deposit in Vietnamese dong and holds the goods for 7 days; cash, if the Review step offers it, is paid at the store. Store pickup only.`}</>;
}

export const pickupOnlyNames = (cart: Cart, locale: Locale) => cart.lines.filter((line) => line.weight_grams === null).map((line) => lineName(line, locale));

function mountCartStatusMark(mark: SVGSVGElement | null) {
  if (!mark || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  let mounted = true;
  let stop: (() => void) | undefined;
  void import("./cart-status-mark").then(({ playCartStatusMark }) => {
    if (mounted) stop = playCartStatusMark(mark);
  }).catch(() => {}); // The check and confirmation text already show.
  return () => {
    mounted = false;
    stop?.();
  };
}

/** Adds one more unit of a SKU; a list of SKUs adds each one not yet in the cart, so a retry after a partial add does not double any. */
export function AddToCart({ sku, locale, loose = false, label, name, showMark = false }: {
  sku: string | readonly string[]; locale: Locale; loose?: boolean; label?: string; name?: string; showMark?: boolean;
}) {
  const { busy, run, notice } = useCart();
  // A number: that many of the SKUs are in the cart, the others failed.
  const [result, setResult] = useState<"added" | "failed" | number>();
  const text = messages[locale];
  const skus = typeof sku === "string" ? [sku] : sku;
  const action = label ?? (loose ? text.addLoose : text.add);

  async function add() {
    setResult(undefined);
    let present = 0;
    let changed = false;
    const added = await run(async (cart) => {
      present = 0;
      for (const one of skus) {
        const quantity = cart.lines.find((line) => line.sku === one)?.quantity ?? 0;
        if (typeof sku === "string" || !quantity) {
          cart = await changeCartLine(cart.checkout_id, cart.revision, one, quantity + 1);
          changed = true;
        }
        present++;
      }
      return cart;
    });
    if (added && changed) playShopSound("cart");
    setResult(added ? "added" : present || "failed");
  }

  return <div className="purchase">
    <WaitButton className="w-full" variant={name ? "outline" : undefined} busy={busy} disabled={!skus.length} aria-label={name && `${action}: ${name}`} onClick={() => void add()}>{action}</WaitButton>
    {result === "added" && <p role="status" className="notice" data-tone="success">
      {showMark && <svg ref={mountCartStatusMark} className="cart-status-mark" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"
        fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <circle cx="12" cy="12" r="9" />
        <path d="M7.5 12.25 10.5 15.25 16.75 8.75" />
      </svg>}
      {text.added} <Link to="/cart">{text.page}</Link>
    </p>}
    {result === "failed" && notice && <p role="alert">{text[notice]}</p>}
    {typeof result === "number" && <p role="alert">{text.partial(result, skus.length)} {notice && text[notice]}</p>}
  </div>;
}

/** Photo path and price source of every product, for the lines of a cart; the cart itself does not carry them. */
function useCards(locale: Locale, wanted = true) {
  const [cards, setCards] = useState<Map<string, ProductCard>>();
  useEffect(() => {
    if (!wanted) return;
    const controller = new AbortController();
    void getProducts(locale, controller.signal).then((products) => {
      if (!controller.signal.aborted) setCards(new Map(products.map((product) => [product.slug, product])));
    }, () => {});
    return () => controller.abort();
  }, [locale, wanted]);
  return cards;
}

/** Why a part of the cart fits none of its bikes, by the product of the part. Asked only for a cart with both; without an answer nothing is said. */
export function useMisfits(cart: Cart | undefined, locale: Locale) {
  const [found, setFound] = useState<{ key: string; parts: Map<string, Misfit> }>();
  const lines = cart?.lines.filter((line) => line.product_slug) ?? [];
  const bikes = new Map(lines.filter((line) => line.includes_bike).map((line) => [line.product_slug!, lineName(line, locale)]));
  const key = bikes.size && lines.some((line) => !line.includes_bike) ? JSON.stringify([locale, [...bikes].sort()]) : "";
  useEffect(() => {
    if (!key) return;
    const controller = new AbortController();
    const [language, list] = JSON.parse(key) as [Locale, [string, string][]];
    void import("./cart-fit").then(({ findMisfits }) => findMisfits(list.map(([slug, name]): CartBike => ({ slug, name })), language, controller.signal)).then((parts) => {
      if (!controller.signal.aborted) setFound({ key, parts });
    }, () => {});
    return () => controller.abort();
  }, [key]);
  return key && found?.key === key ? found.parts : undefined;
}

/** A warning, never a stop: the customer may have another bike. */
export function MisfitNote({ misfit, locale, onNavigate }: { misfit?: Misfit; locale: Locale; onNavigate?: () => void }) {
  return misfit && <p role="status" className="notice cart-misfit">{misfit.text} <Link to={`/bench?bike=${encodeURIComponent(misfit.bike)}`} onClick={onNavigate}>{locale === "vi" ? "Xem món vừa với xe này" : "See what fits this bike"}</Link></p>;
}

/** Both names of each workshop service by its code, asked for only when the cart holds one. */
function useServiceNames(needed: boolean) {
  const [names, setNames] = useState<Map<string, Record<`name_${Locale}`, string>>>();
  useEffect(() => {
    if (!needed) return;
    let active = true;
    void shopRequest<{ services: ({ code: string } & Record<`name_${Locale}`, string>)[] }>("/services")
      .then(({ services }) => { if (active) setNames(new Map(services.map((service) => [service.code, service]))); }, () => {});
    return () => { active = false; };
  }, [needed]);
  return names;
}

const linePhoto = ({ product_slug: slug, options }: CartLine) => slug ? finishCutout(slug, options.finish === "standard" ? undefined : options.finish) ?? slug : "";

function CartContents({ locale, currency, cards, onNavigate, onContinue }: Display & { cards?: Map<string, ProductCard>; onNavigate?: () => void; onContinue?: () => void }) {
  const { cart, busy, notice, run, refresh } = useCart();
  const text = messages[locale];
  const vi = locale === "vi";
  const list = useRef<HTMLUListElement>(null);
  const [rejected, setRejected] = useState<string>();
  useReflow(list, cart);
  const serviceNames = useServiceNames(!!cart?.services.length);
  const misfits = useMisfits(cart, locale);
  return <>
    {busy && cart && <p role="status" className="cart-updating">{text.busy}</p>}
    {busy && !cart && <Loading locale={locale} rows={2} />}
    {notice && <p role="alert">{notice === "error" && !cart ? vi ? "Không tải được giỏ hàng." : "Could not load cart." : text[notice]}</p>}
    {notice === "error" && <WaitButton variant="outline" busy={busy} onClick={() => void refresh()}>{text.retry}</WaitButton>}
    {onContinue && cart && !cart.lines.length && !cart.services.length && <Nothing next={
      <Button onClick={onContinue}>{vi ? "Tiếp tục mua sắm" : "Continue shopping"}</Button>}>{text.empty}</Nothing>}
    {!!cart?.lines.length && <ul className="cart-lines" aria-label={text.title} ref={list}>
      {cart.lines.map((line) => {
        const name = lineName(line, locale);
        const path = line.product_slug ? `/${line.includes_bike ? "bikes" : "gear"}/${encodeURIComponent(line.product_slug)}` : null;
        const available = inStock(line);
        const setQuantity = async (quantity: number) => {
          setRejected(undefined);
          if (!await run(() => changeCartLine(cart.checkout_id, cart.revision, line.sku, quantity))) setRejected(line.sku);
        };
        const card = cards?.get(line.product_slug ?? "");
        const price = (count: number) => priceText(line.unit_vnd && line.unit_vnd * count, line.unit_usd_minor && line.unit_usd_minor * count, card?.price_converted, { locale, currency });
        const unknown = (currency === "VND" ? line.unit_vnd : line.unit_usd_minor) == null;
        const shown = cutouts[linePhoto(line)]?.finish;
        return <li className="cart-line" key={line.sku}>
          <div className="cart-photo">
            {/* The catalogue photo may show another colour. */}
            <ProductPhoto slug={linePhoto(line)} path={shown ? undefined : card?.poster_path} name="" locale={locale} sizes="72px" />
          </div>
          <div>
            <h2>{path ? <Link to={path} onClick={onNavigate}>{name}</Link> : name}</h2>
            <p>{optionText(line.options, locale)}</p>
            {shown && line.options.finish && line.options.finish !== "standard" && shown !== line.options.finish && <p>{vi ? `Ảnh màu ${shown}.` : `Photo shows ${shown}.`}</p>}
            <p data-short={available < line.quantity || undefined}>{available < line.quantity ? text.noStock : text.stock(available)}</p>
            {line.weight_grams === null && <PickupOnly locale={locale} />}
            {!line.includes_bike && <MisfitNote misfit={misfits?.get(line.product_slug ?? "")} locale={locale} onNavigate={onNavigate} />}
            {!unknown && <p className="cart-unit-price">{price(1)}{line.quantity > 1 && ` ${text.perUnit}`}</p>}
          </div>
          <div className="cart-deal">
            {(unknown || line.quantity > 1) && <strong><Tick>{price(line.quantity)}</Tick></strong>}
            <div className="stepper">
              <WaitButton variant="outline" busy={busy} disabled={!!line.bike_unit_id || line.quantity <= 1} aria-label={`${text.decrease}: ${name}`} onClick={() => void setQuantity(line.quantity - 1)}>−</WaitButton>
              <span><span className="sr-only">{text.quantity}: </span><Tick>{line.quantity}</Tick></span>
              <WaitButton variant="outline" busy={busy} disabled={!!line.bike_unit_id || line.quantity >= Math.min(available, 10) || line.unit_vnd === null} aria-label={`${text.increase}: ${name}`} onClick={() => void setQuantity(line.quantity + 1)}>+</WaitButton>
            </div>
            <WaitButton variant="ghost" busy={busy} aria-label={`${text.remove}: ${name}`} onClick={() => void setQuantity(0)}>{text.remove}</WaitButton>
          </div>
          {rejected === line.sku && notice && <p className="cart-line-error" role="status">{vi ? "Không cập nhật được số lượng." : "Could not update quantity."}</p>}
        </li>;
      })}
    </ul>}
    {!!cart?.services.length && <section>
      <h2>{text.services}</h2>
      <ul className="cart-lines">{cart.services.map((service) => <li className="cart-service" key={service.id}>
        <strong>{serviceNames?.get(service.service)?.[`name_${locale}`] ?? text.services}</strong>
        <p><time dateTime={service.starts_at}>{new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(service.starts_at))}</time></p>
        <WaitButton variant="ghost" busy={busy} onClick={() => void run(() => removeCartService(cart.checkout_id, cart.revision, service.id))}>{text.remove}</WaitButton>
      </li>)}</ul>
    </section>}
    {currency === "USD" && <RateCredit locale={locale} rate={cart?.usd_rate} />}
  </>;
}

function cartSubtotal(lines: CartLine[], display: Display, cards?: Map<string, ProductCard>) {
  const known = lines.filter((line) => (display.currency === "VND" ? line.unit_vnd : line.unit_usd_minor) != null);
  const sum = (unit: "unit_vnd" | "unit_usd_minor") => known.reduce((total, line) => total + (line[unit] ?? 0) * line.quantity, 0);
  const subtotal = known.length ? priceText(sum("unit_vnd"), sum("unit_usd_minor"), known.some(({ product_slug }) => cards?.get(product_slug ?? "")?.price_converted), display)
    : display.locale === "vi" ? "Chưa có giá" : "No price yet";
  return { subtotal, unpriced: lines.length - known.length };
}

function CartCheckout({ locale, goodsOnly }: { locale: Locale; goodsOnly: boolean }) {
  const { shop } = usePaymentMethods();
  const vi = locale === "vi";
  if (goodsOnly && shop && shop !== "failed" && cashNeedsSignIn(shop)) return <>
    <p>{vi ? "Đăng nhập để trả tiền mặt khi nhận hàng. Giỏ hàng được giữ nguyên." : "Sign in to pay cash on receipt. Your cart is saved."}</p>
    <Button render={<Link to="/account/login" state={{ next: "/checkout" }} />}>{vi ? "Đăng nhập để tiếp tục" : "Sign in to continue"}</Button>
  </>;
  return <Button render={<Link to="/checkout" />}>{vi ? "Tiếp tục thanh toán" : "Continue to checkout"}</Button>;
}

export function CartTray({ locale, currency }: Display) {
  const { cart, refresh } = useCart();
  const [open, setOpen] = useState(false);
  // The whole catalogue, so only for a tray that is open or holds something: most pages never need it.
  const cards = useCards(locale, open || !!cart?.lines.length);
  const text = messages[locale];
  const count = cart ? cart.lines.reduce((total, line) => total + line.quantity, cart.services.length) : undefined;
  // The bag hops when something is added, not when the basket is first read.
  const [before, setBefore] = useState(count);
  const [added, setAdded] = useState(false);
  if (count !== undefined && count !== before) {
    setBefore(count);
    setAdded(before !== undefined && count > before);
  }
  const hasContents = !!count;
  const subtotal = cart?.lines.length ? cartSubtotal(cart.lines, { locale, currency }, cards) : undefined;
  const label = `${text.title}${count === undefined ? "" : ` (${count})`}`;
  return <Sheet open={open} onOpenChange={(next) => { setOpen(next); if (next) void refresh(); }}>
    <SheetTrigger render={<Button variant="outline" size="sm" className="cart-trigger" />} data-added={added || undefined} onAnimationEnd={() => setAdded(false)}>
      <ShoppingBag aria-hidden="true" className="cart-trigger-icon" />
      <span className="cart-trigger-label">{label}</span>
      {!!count && <span className="cart-trigger-count" aria-hidden="true">{count}</span>}
    </SheetTrigger>
    <SheetContent className="cart-tray">
      <SheetHeader>
        <SheetTitle>{text.title}</SheetTitle>
        <SheetDescription className="sr-only">{hasContents ? text.noHold : text.title}</SheetDescription>
        <SheetClose render={<Button variant="outline" size="sm" />}>{text.close}</SheetClose>
      </SheetHeader>
      <div className="cart-tray-items"><CartContents locale={locale} currency={currency} cards={cards} onNavigate={() => setOpen(false)} onContinue={() => setOpen(false)} /></div>
      {hasContents && <SheetFooter>
        <p>{text.noHold}</p>
        {subtotal && <dl><dt>{locale === "vi" ? "Tạm tính" : "Subtotal"}</dt><dd><Tick>{subtotal.subtotal}</Tick></dd></dl>}
        {subtotal && subtotal.unpriced > 0 && subtotal.unpriced < (cart?.lines.length ?? 0) && <small>{locale === "vi" ? "Chưa gồm món chưa có giá." : "Unpriced items are excluded."}</small>}
        <Button render={<Link to="/cart" onClick={() => setOpen(false)} />} size="lg">{text.page}</Button>
      </SheetFooter>}
    </SheetContent>
  </Sheet>;
}

export function CartPage({ locale, currency }: Display) {
  const { cart, refresh, busy } = useCart();
  const cards = useCards(locale);
  const text = messages[locale];
  const vi = locale === "vi";
  useEffect(() => { void refresh(); }, [refresh]);
  const lines = cart?.lines ?? [];
  const problems = cart ? cartProblems(cart, locale) : [];
  const above = !!cart && aboveCardLimit(cart);
  // shortcut: the cart knows no delivery fee or service price, 5 million covers both today; raise it when they do. In English such a cart is charged in dollars, far from the limit.
  const limit = cart && (above || (vi && aboveCardLimit(cart, 5_000_000))) ? formatPrice(cart.card_limit_vnd, locale, "VND") : undefined;
  const { subtotal, unpriced } = cartSubtotal(lines, { locale, currency }, cards);
  const count = cart?.lines.reduce((sum, line) => sum + line.quantity, cart.services.length) ?? 0;
  const empty = !!cart && count === 0;
  const page = useRef<HTMLElement>(null);
  const hadItems = useRef(false);
  useLayoutEffect(() => {
    if (empty && hadItems.current && document.activeElement === document.body) page.current?.focus();
    hadItems.current = count > 0;
  }, [count, empty]);
  if (empty) return <section className="cart-page cart-empty" ref={page} tabIndex={-1}>
    <Empty className="nothing"><h1>{text.empty}</h1>
      <Button render={<Link to="/bikes" />}>{vi ? "Xem xe đạp" : "Shop bikes"}</Button>
      <Link to="/riding-gear">{vi ? "Xem đồ đi xe" : "Shop riding gear"}</Link></Empty>
  </section>;
  return <section className="cart-page">
    <PageHeader title={text.title}
      description={count ? vi ? `${count} món` : `${count} ${count === 1 ? "item" : "items"}` : undefined} />
    <div className="cart-body">
      <div><CartContents locale={locale} currency={currency} cards={cards} /></div>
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
        {unpriced > 0 && unpriced < lines.length && <p>{vi ? `Chưa gồm ${unpriced} món chưa có giá.` : `${unpriced} unpriced ${unpriced === 1 ? "item is" : "items are"} not included.`}</p>}
        {problems.length ? <p role="status" className="notice">{problems.join(" ")} {lines.some((line) => line.unit_vnd !== null && inStock(line) > 0 && inStock(line) < line.quantity)
          ? vi ? "Hãy giảm số lượng hoặc xóa món đó để thanh toán." : "Reduce the quantity or remove the item to check out."
          : vi ? "Hãy xóa món đó để thanh toán." : "Remove the item to check out."}</p> : null}
        <p>{text.noHold}</p>
        {!problems.length && (busy ? <Button disabled>{vi ? "Tiếp tục thanh toán" : "Continue to checkout"}</Button>
          : <CartCheckout locale={locale} goodsOnly={!cart.services.length} />)}
      </section>}
      {/* Last: it arrives after the cart, and must not push the total away. */}
      <CartAddons locale={locale} currency={currency} />
    </div>
  </section>;
}
