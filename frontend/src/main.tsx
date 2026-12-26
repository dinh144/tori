import { startTransition, StrictMode, useCallback, useEffect, useLayoutEffect, useOptimistic, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes, useLocation, useMatch, useNavigationType, useParams, useSearchParams } from "react-router";

import { getBike, getBikeCategories, getBikes, priceText } from "./api";
import type { BikeCard, BikeDetail, Currency, Locale } from "./api";
import { bikeParts, namedSpecs } from "./bike-facts";
import { RateCredit } from "./rate-credit";
import { finishPhotos } from "./media";
import { pathTitle, tabTitle, usePageTitle } from "./page-title";
import { ProductList } from "./product-list";
import { RecentlyViewed, SimilarProducts } from "./product-extras";
import { recordRecentlyViewed, toViewedProduct } from "./recently-viewed";
import { firstVariant, ProductFacts, ProductStage } from "./product-stage";
import { sizeName, sortSizes } from "./variant-choices";
import { Ownership } from "./ownership";
import { ProductWarranty } from "./warranty";
import { Loading, Nothing, ProductShape } from "./states";
import { WheelTop } from "./wheel-top";
import { ChatDock, ChatProvider, ProductQuestions } from "./chat";
import "./assistant.css";
import { ProductReviews } from "./reviews";
import { PartViewer } from "./handover";
import { BrandLink } from "./bird-mark";
import { SiteFooter } from "./site-footer";
import { lazyPage, PageBoundary, PageFailed, ReloadOrHome } from "./lazy-page";
import { PhoneMenu, ShopMenu, gearEntries } from "./shop-menu";
import { GearCatalogue, GearPage } from "./gear";
import { CartPage, CartProvider, CartTray } from "./cart";
import { Look } from "./look";
import { useTheme } from "./use-theme";
import { useKeptFocus } from "./kept-focus";
import { Home } from "./home";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Sheet, SheetClose, SheetContent, SheetFooter, SheetHeader, SheetTitle, SheetTrigger } from "./components/ui/sheet";
import { Skeleton } from "./components/ui/skeleton";
import { Switch } from "./components/ui/switch";
// The styles of the lazy pages stay here: tokens.css must come after them.
import "./staff-desk.css";
import "./account.css";
import "./support.css";
import "./workshop.css";
import "./tokens.css";
import "virtual:theme.css";
import "./motion.css";
import "./bench.css";

const Admin = lazyPage(async () => (await import("./admin")).Admin);
const Account = lazyPage(async () => (await import("./account")).Account);
const Privacy = lazyPage(async () => (await import("./privacy")).Privacy);
const Terms = lazyPage(async () => (await import("./policies")).Terms);
const Shipping = lazyPage(async () => (await import("./policies")).Shipping);
const Returns = lazyPage(async () => (await import("./policies")).Returns);
const Faq = lazyPage(async () => (await import("./faq")).Faq);
const Assistant = lazyPage(async () => (await import("./assistant")).Assistant);
const Support = lazyPage(async () => (await import("./support")).Support);
const Workshop = lazyPage(async () => (await import("./workshop")).Workshop);
const WorkshopBooking = lazyPage(async () => (await import("./workshop")).WorkshopBooking);
const TestRide = lazyPage(async () => (await import("./workshop")).TestRide);
const CheckoutPage = lazyPage(async () => (await import("./checkout")).CheckoutPage);
const CustomerOrder = lazyPage(async () => (await import("./customer-order")).CustomerOrder);
const Bikes = lazyPage(async () => (await import("./my-bikes")).Bikes);
const FitFinder = lazyPage(async () => (await import("./fit")).FitFinder);
const Stores = lazyPage(async () => (await import("./stores")).Stores);
const JournalList = lazyPage(async () => (await import("./journal-list")).JournalList);
const JournalArticle = lazyPage(async () => (await import("./journal-article")).JournalArticle);
const Launch = lazyPage(async () => (await import("./launch")).Launch);
const RideBench = lazyPage(async () => (await import("./ride-bench")).RideBench);

const messages = {
  vi: {
    bikes: "Xe đạp", language: "Ngôn ngữ", dark: "Giao diện tối", demo: "Mẫu thử",
    loading: "Đang tải…", error: "Không thể tải dữ liệu.",
    unknown: "Không tìm thấy trang.", missing: "Không tìm thấy xe.", all: "Xem tất cả xe",
    stock: (n: number) => `Còn ${n} xe`,
  },
  en: {
    bikes: "Bicycles", language: "Language", dark: "Dark theme", demo: "Demo",
    loading: "Loading…", error: "Could not load data.",
    unknown: "Page not found.", missing: "Bike not found.", all: "See all bikes",
    stock: (n: number) => `${n} in stock`,
  },
};

type Resource<T> = { status: "loading" } | { status: "error"; missing: boolean } | { status: "ready"; data: T };

function useResource<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [resource, setResource] = useState<Resource<T>>({ status: "loading" });
  useEffect(() => {
    const controller = new AbortController();
    setResource({ status: "loading" });
    void load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setResource({ status: "ready", data });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setResource({ status: "error", missing: error instanceof Response && error.status === 404 });
      },
    );
    return () => controller.abort();
  }, [load]);
  return resource;
}

type Display = { locale: Locale; currency: Currency };

function FitPrompt({ locale, children }: { locale: Locale; children: string }) {
  return <Link to="/fit" className="fit-prompt"><strong>Tori</strong><span>{children}</span><span aria-hidden="true">↗</span>
    <span className="sr-only">{locale === "vi" ? "Tìm cỡ xe" : "Find my fit"}</span></Link>;
}

// One bike per type stands on the wheel of the list, smallest to largest load.
// The names here show until the shop's own category names arrive.
const bikeGroups = [
  ["kids", "trek-precaliber-20-7-speed", "Trẻ em", "Kids"], ["city", "trek-fx-2-gen-4", "Thành phố", "City"], ["road", "giant-defy-advanced-2", "Đường trường", "Road"],
  ["gravel", "canyon-grizl-6", "Đường sỏi", "Gravel"], ["mtb", "giant-talon-1", "Địa hình", "Trail"], ["folding", "brompton-c-line-4-speed", "Xe gấp", "Folding"],
  ["e-bike", "canyon-precede-on-comfort-5", "Xe điện", "E-bike"],
];

function Catalogue({ locale, currency }: Display) {
  const vi = locale === "vi";
  const load = useCallback((group: string | undefined, filters: Record<string, string>, signal: AbortSignal) =>
    getBikes(locale, signal, { ...(group ? { category: group } : {}), ...filters }), [locale]);
  const categories = useResource(useCallback((signal) => getBikeCategories(locale, signal), [locale]));
  const names = categories.status === "ready" ? categories.data : [];
  const groups = [
    ...bikeGroups.map(([key, cutout, nameVi, nameEn]) => ({ key, cutout, name: names.find(({ code }) => code === key)?.name ?? (vi ? nameVi : nameEn) })),
    ...names.filter(({ code }) => !bikeGroups.some(([key]) => key === code)).map(({ code, name }) => ({ key: code, cutout: "", name })),
  ];
  return <ProductList title={vi ? "Khám phá xe đạp." : "Shop bikes."} groupBy="category" load={load} locale={locale} currency={currency}
    groups={groups}
    stockLabel={vi ? "Còn hàng" : "In stock"} count={(items) => vi ? `${items} xe` : `${items} ${items === 1 ? "bike" : "bikes"}`} stock={messages[locale].stock} show={vi ? "Xem xe" : "Show bikes"}
    path={({ slug }) => `/bikes/${encodeURIComponent(slug)}`} tag={({ category, category_name }) => category_name ?? category} transitionName={transitionName}
    actions={({ slug }) => <Link className="shop-compare" to={`/compare?bike=${encodeURIComponent(slug)}`}>{vi ? "So sánh" : "Compare"}</Link>}>
    <FitPrompt locale={locale}>{vi ? "Bạn cần giúp chọn cỡ xe?" : "Need help choosing which size to filter for?"}</FitPrompt>
  </ProductList>;
}

const transitionName = (slug: string) => "bike-" + encodeURIComponent(slug).replace(/%/g, "_");

function Missing({ locale, children }: { locale: Locale; children: string }) {
  usePageTitle(children);
  return <><h1>{children}</h1><p><Link className="button" to="/bikes">{messages[locale].all}</Link></p></>;
}

function BikePage({ locale, currency }: Display) {
  const { slug = "" } = useParams();
  const copy = messages[locale];
  const vi = locale === "vi";
  const result = useResource(useCallback((signal) => getBike(slug, locale, signal), [slug, locale]));
  usePageTitle(result.status === "ready" ? result.data.name : undefined);
  const [address, setAddress] = useSearchParams();
  const [sku, showSku] = useOptimistic(address.get("sku") ?? "");
  const readyBike = result.status === "ready" ? result.data : undefined;
  useEffect(() => {
    if (!readyBike) return;
    const defaultVariant = firstVariant(readyBike);
    const { media } = finishPhotos(readyBike, defaultVariant?.finish, defaultVariant?.media);
    recordRecentlyViewed(toViewedProduct(readyBike, "bike", locale, media?.poster_path ?? readyBike.photos?.[0]?.url ?? null));
  }, [readyBike, locale]);
  // In the address like the filters of the list, so a reload, a link and the back button keep the colour and size.
  const choose = (next: string) => startTransition(() => {
    showSku(next);
    setAddress({ sku: next }, { replace: true });
  });
  if (result.status === "loading") return <ProductShape locale={locale} />;
  if (result.status === "error" && result.missing) return <Missing locale={locale}>{copy.missing}</Missing>;
  if (result.status === "error") return <PageFailed locale={locale} />;
  const bike = result.data;
  const variant = bike.variants.find((item) => item.sku === sku) ?? firstVariant(bike);
  const { media, shown } = finishPhotos(bike, variant?.finish, variant?.media);
  const outOfStock = !variant || variant.available < 1;
  const allOutOfStock = bike.variants.every((item) => item.available < 1);
  return <>
    <article className="product">
      <PartViewer path={variant ? `/products/${encodeURIComponent(bike.slug)}/parts?sku=${encodeURIComponent(variant.sku)}` : null} media={media} video={bike.video} name={bike.name} locale={locale} transitionName={transitionName(slug)}
        stage={(viewer) => <>
          <ProductStage product={bike} variant={variant} choose={choose} shown={shown} locale={locale} currency={currency} photos={viewer}
            back={<Link className="back-link" to={`/bikes?category=${encodeURIComponent(bike.category)}`}>← {bike.category_name ?? bike.category}{bike.demo && ` · ${copy.demo}`}</Link>}
            extra={<div className="product-links"><Link className="link" to={`/compare?bike=${encodeURIComponent(bike.slug)}`}>{vi ? "So với xe khác" : "Compare"}</Link><Link className="link" to={`/test-ride?product=${encodeURIComponent(bike.slug)}${variant ? `&sku=${encodeURIComponent(variant.sku)}` : ""}`}>{vi ? "Đặt lịch thử xe" : "Test ride"}</Link></div>} />
          <SimilarProducts slug={bike.slug} outOfStock={outOfStock} allOutOfStock={allOutOfStock} locale={locale} currency={currency} />
          <ProductFacts product={bike} size={variant?.size} locale={locale} />
          <ProductWarranty slug={bike.slug} locale={locale} />
          <Ownership locale={locale} />
          <RecentlyViewed locale={locale} excludeSlug={bike.slug} />
        </>} />
    </article>
    <ProductQuestions locale={locale} slug={bike.slug} />
    <ProductReviews key={slug} slug={slug} locale={locale} />
  </>;
}

function Comparison({ locale, currency }: Display) {
  const vi = locale === "vi";
  const copy = messages[locale];
  const [params, setParams] = useSearchParams();
  const slugs = [...new Set(params.getAll("bike").filter(Boolean))].slice(0, 3);
  const selection = JSON.stringify(slugs);
  const catalogue = useResource(useCallback((signal) => getBikes(locale, signal), [locale]));
  const details = useResource(useCallback(async (signal) => {
    const requested = JSON.parse(selection) as string[];
    return Promise.all(requested.map(async (slug) => {
      try {
        return { slug, bike: await getBike(slug, locale, signal) };
      } catch {
        return { slug, bike: undefined };
      }
    }));
  }, [selection, locale]));
  const title = vi ? "So sánh xe đạp." : "Compare bikes.";
  const unknown = vi ? "Hãng chưa ghi" : "Not stated";
  const [differences, setDifferences] = useState(false);
  const [everything, setEverything] = useState(false);
  const columns = details.status === "ready" ? details.data : [];
  const named = new Map(everything ? columns.flatMap(({ bike }) => bike ? [[bike, namedSpecs(bike.specs, locale)] as const] : []) : []);
  const facts = [...new Set([...named.values()].flatMap((lines) => [...lines.keys()]))].sort((a, b) => a.localeCompare(b, locale));
  const rows = [
    { label: vi ? "Giá từ" : "Price from", value: ({ variants, provenance }: BikeDetail) => {
      const cheapest = variants.reduce<BikeDetail["variants"][number] | undefined>(
        (lowest, variant) => variant.price_vnd !== null &&
          (lowest?.price_vnd == null || variant.price_vnd < lowest.price_vnd) ? variant : lowest, undefined,
      );
      return priceText(cheapest?.price_vnd ?? null, cheapest?.price_usd_minor ?? null, provenance.price?.converted, { locale, currency });
    } },
    { label: vi ? "Loại xe" : "Category", value: (bike: BikeDetail) => bike.category_name ?? bike.category },
    { label: vi ? "Cỡ xe" : "Sizes", value: ({ variants }: BikeDetail) => {
      const sizes = [...new Set(variants.flatMap(({ size }) => size ? [size] : []))];
      return sizes.length ? sortSizes(sizes).map((size) => sizeName(size, locale)).join(", ") : undefined;
    } },
    { label: vi ? "Tồn kho" : "Stock", value: ({ variants }: BikeDetail) => variants.length
      ? copy.stock(variants.reduce((total, variant) => total + variant.available, 0)) : undefined },
    ...bikeParts.map(({ label, value }) => ({ label: label[locale], value: (bike: BikeDetail) => value(bike.specs, locale) })),
    ...facts.map((label) => ({ label, value: (bike: BikeDetail) => named.get(bike)?.get(label) })),
  ].map(({ label, value }) => ({ label, cells: columns.map(({ slug, bike }) => ({ slug, text: bike && value(bike) })) }))
    // A part that no chosen bike states, or that is the same on all of them, tells nothing about the difference.
    .filter(({ cells }) => cells.some(({ text }) => text) && !(differences && new Set(cells.map(({ text }) => text)).size < 2));
  function update(index: number, slug: string) {
    const next = [...slugs];
    next[index] = slug;
    setParams({ bike: next.filter(Boolean) });
  }
  return <>
    <WheelTop items={slugs.map((slug) => ({ key: slug, cutout: slug }))}>
      <h1>{title}</h1>
      <p>{vi ? "Chọn tối đa ba xe để đối chiếu giá, cỡ và thông số." : "Choose up to three bikes to compare price, sizes and specifications."}</p>
    </WheelTop>
    {catalogue.status === "ready" ? <div className="compare-selectors">
      {Array.from({ length: 3 }, (_, index) => <label key={index}>
        {vi ? `Xe ${index + 1}` : `Bike ${index + 1}`}
        <NativeSelect className="w-full" value={slugs[index] ?? ""} onChange={(event) => update(index, event.target.value)}>
          <NativeSelectOption value="">{vi ? "Chọn xe" : "Choose a bike"}</NativeSelectOption>
          {slugs[index] && !catalogue.data.some(({ slug }) => slug === slugs[index])
            && <NativeSelectOption value={slugs[index]}>{vi ? "Xe không có sẵn" : "Bike unavailable"}</NativeSelectOption>}
          {catalogue.data.map(({ slug, name }) =>
            <NativeSelectOption key={slug} value={slug} disabled={slug !== slugs[index] && slugs.includes(slug)}>{name}</NativeSelectOption>)}
        </NativeSelect>
      </label>)}
    </div> : catalogue.status === "error" ? <><p role="alert">{copy.error}</p><ReloadOrHome locale={locale} /></>
      : <Loading locale={locale}><div className="compare-selectors">{[1, 2, 3].map((item) => <Skeleton key={item} className="loading-row" />)}</div></Loading>}
    {!slugs.length && catalogue.status === "ready" && <Nothing next={vi ? "Chọn xe trong các ô ở trên để bắt đầu." : "Pick a bike in the fields above to begin."}>{vi ? "Chưa có xe nào để so sánh." : "No bikes to compare yet."}</Nothing>}
    {slugs.length > 0 && catalogue.status === "ready" && details.status === "loading" && <Loading locale={locale} rows={8} />}
    {!!columns.length && <>
      <div className="compare-options">
        {columns.length > 1 && <label><Switch checked={differences} onCheckedChange={setDifferences} /> {vi ? "Chỉ hiện điểm khác" : "Only show differences"}</label>}
        <label><Switch checked={everything} onCheckedChange={setEverything} /> {vi ? "Hiện mọi thông số của hãng" : "Show every maker specification"}</label>
      </div>
      {/* The rows are laid out as grids, so each part says its table role itself. */}
      <table role="table" className="comparison" aria-label={title} style={{ "--bikes": columns.length } as CSSProperties}>
        <thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col" className="sr-only">{vi ? "Thông tin" : "Details"}</th>
          {columns.map(({ slug, bike }) => <th role="columnheader" scope="col" key={slug}>
            {bike ? <Link to={`/bikes/${encodeURIComponent(slug)}`}>{bike.name}</Link> : (vi ? "Xe không có sẵn" : "Bike unavailable")}
          </th>)}
        </tr></thead>
        <tbody role="rowgroup">{rows.map(({ label, cells }, index) => <tr role="row" key={index}>
          <th role="rowheader" scope="row">{label}</th>
          {cells.map(({ slug, text }) => <td role="cell" key={slug} data-none={!text || undefined}>{text ?? unknown}</td>)}
        </tr>)}</tbody>
      </table>
    </>}
    {currency === "USD" && <RateCredit locale={locale} rate={columns.find(({ bike }) => bike?.usd_rate)?.bike?.usd_rate} />}
  </>;
}

function App() {
  const admin = useMatch("/admin/*");

  const [locale, setLocale] = useState<Locale>(
    () => localStorage.getItem("tori-locale") === "en" ? "en" : "vi",
  );
  const { dark, setDark } = useTheme(!!admin);
  const currency = locale === "vi" ? "VND" : "USD";
  const copy = messages[locale];
  const { pathname } = useLocation();
  const navigation = useNavigationType();

  useKeptFocus();

  // A link opens the next page at its top; Back and Forward keep the browser's own position.
  const page = useRef("");
  useLayoutEffect(() => {
    // A colour or filter only replaces the address of the same page.
    if (navigation !== "POP" && !(navigation === "REPLACE" && page.current === pathname)) {
      window.scrollTo({ top: 0, behavior: "instant" });
      // The next Tab starts at the new page too. The chat stays open beside it and keeps the focus; so does a field of the page that asked for it.
      // At the staff desk the menu keeps it, or takes it back when it closes on a phone.
      const main = document.getElementById("main");
      // On a slow device a panel whose link was followed is gone before this page is drawn; its button, which opened it, keeps the focus then too.
      if (!admin && page.current !== pathname && !document.activeElement?.closest("#main, [role=dialog], [aria-haspopup=dialog]")) main?.focus({ preventScroll: true });
    }
    page.current = pathname;
  }, [pathname, navigation]);

  // Before the effects of the page itself, which may know a better name.
  useLayoutEffect(() => { document.title = tabTitle(pathTitle(pathname, locale)); }, [pathname, locale]);

  useEffect(() => {
    document.documentElement.lang = locale;
    localStorage.setItem("tori-locale", locale);
  }, [locale]);
  if (admin) return <Look locale={locale} dark={dark}><PageBoundary locale={locale} path={pathname}><Admin locale={locale} dark={dark} setDark={setDark} /></PageBoundary></Look>;

  return (
    <Look locale={locale} dark={dark}>
      <a className="skip-link" href="#main">{locale === "vi" ? "Tới nội dung" : "Skip to content"}</a>
      <header className="site-header">
        <BrandLink to="/" />
        <ShopMenu locale={locale} />
        <div className="settings">
          <label className="language">
            <span aria-hidden="true">{locale.toUpperCase()}</span>
            <NativeSelect aria-label={copy.language} value={locale} onChange={(event) => setLocale(event.target.value === "en" ? "en" : "vi")}>
              <NativeSelectOption lang="vi" value="vi">Tiếng Việt · VND</NativeSelectOption>
              <NativeSelectOption lang="en" value="en">English · USD</NativeSelectOption>
            </NativeSelect>
          </label>
          <label className="theme">
            <Switch className="hint" aria-label={copy.dark} checked={dark} onCheckedChange={setDark} />
            <span className="sr-only">{copy.dark}</span>
          </label>
          <NavLink to="/account">{locale === "vi" ? "Tài khoản" : "Account"}</NavLink>
          <CartTray locale={locale} currency={currency} />
          <PhoneMenu locale={locale} />
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        <PageBoundary locale={locale} path={pathname}><Routes>
          <Route index element={<Home locale={locale} currency={currency} />} />
          <Route path="/bench" element={<RideBench locale={locale} currency={currency} />} />
          <Route path="/bikes" element={<Catalogue locale={locale} currency={currency} />} />
          <Route path="/bikes/:slug" element={<BikePage locale={locale} currency={currency} />} />
          <Route path="/compare" element={<Comparison locale={locale} currency={currency} />} />
          <Route path="/fit" element={<FitFinder locale={locale} />} />
          <Route path="/account/*" element={<Account locale={locale} />} />
          <Route path="/terms" element={<Terms locale={locale} />} />
          <Route path="/shipping" element={<Shipping locale={locale} />} />
          <Route path="/returns" element={<Returns locale={locale} />} />
          <Route path="/privacy" element={<Privacy locale={locale} />} />
          <Route path="/faq" element={<Faq locale={locale} />} />
          <Route path="/assistant" element={<Assistant key={locale} locale={locale} />} />
          <Route path="/support" element={<Support locale={locale} />} />
          <Route path="/trade-in" element={<Navigate to="/account/trade-in" replace />} />
          <Route path="/workshop" element={<Workshop locale={locale} currency={currency} />} />
          <Route path="/test-ride" element={<TestRide locale={locale} />} />
          <Route path="/workshop/bookings/:id" element={<WorkshopBooking locale={locale} />} />
          {gearEntries.map(([path, name]) => <Route key={path} path={path} element={<GearCatalogue key={path} section={path} title={name[locale]} locale={locale} currency={currency} />} />)}
          <Route path="/gear/:slug" element={<GearPage locale={locale} currency={currency} />} />
          <Route path="/cart" element={<CartPage locale={locale} currency={currency} />} />
          <Route path="/checkout" element={<CheckoutPage locale={locale} dark={dark} />} />
          <Route path="/orders/:orderId/result" element={<CustomerOrder locale={locale} result />} />
          <Route path="/orders/:orderId" element={<CustomerOrder locale={locale} />} />
          <Route path="/stores" element={<Stores locale={locale} />} />
          <Route path="/journal" element={<JournalList locale={locale} />} />
          <Route path="/journal/:slug" element={<JournalArticle locale={locale} />} />
          <Route path="/launch" element={<Launch locale={locale} />} />
          <Route path="/me/bikes" element={<Bikes locale={locale} />} />
          <Route path="/orders/:orderId/handover" element={<Bikes locale={locale} />} />
          <Route path="*" element={<Missing locale={locale}>{copy.unknown}</Missing>} />
        </Routes></PageBoundary>
      </main>
      <SiteFooter locale={locale} />
      <ChatDock locale={locale} />
    </Look>
  );
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing app root");

createRoot(root).render(
  <StrictMode>
    <BrowserRouter><CartProvider><ChatProvider><App /></ChatProvider></CartProvider></BrowserRouter>
  </StrictMode>,
);
