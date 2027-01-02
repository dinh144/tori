import { startTransition, StrictMode, Suspense, useCallback, useEffect, useLayoutEffect, useOptimistic, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes, useLocation, useMatch, useNavigationType, useParams, useSearchParams } from "react-router";

import { getBike, getBikeCategories, getBikes } from "./api";
import type { ProductCard, Currency, Locale } from "./api";
import { finishPhotos } from "./media";
import { pathTitle, shopDescription, tabTitle, usePageTitle } from "./page-title";
import { ProductGuides, RecentlyViewed, SimilarProducts } from "./product-extras";
import { recordRecentlyViewed, toViewedProduct } from "./recently-viewed";
import { firstVariant, ProductFacts, ProductStage, DetailShape } from "./product-stage";
import { ProductWarranty } from "./warranty";
import { Ownership } from "./ownership";
import { PageHeader } from "./states";
import { ChatDock, ChatProvider, ProductQuestions } from "./chat";
import { embedded } from "./embedded";
import "./assistant.css";
import { PartViewer } from "./handover";
import { BrandLink } from "./bird-mark";
import { SiteFooter } from "./site-footer";
import { extraPart, lazyPage, PageBoundary, PartBoundary, ReloadButton } from "./lazy-page";
import { PhoneMenu, SearchBar, ShopMenu, gearEntries } from "./shop-menu";
import { CartPage, CartProvider, CartTray } from "./cart";
import { Look } from "./look";
import { useResource } from "./use-resource";
import { useTheme } from "./use-theme";
import { useKeptFocus } from "./kept-focus";
import { Home } from "./home";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { NoticeBell } from "./notice-bell";
import { SoundToggle, useShopSound } from "./sound-toggle";
import { mountCatalogueTools } from "./webmcp-registration";
import { Sheet, SheetClose, SheetContent, SheetFooter, SheetHeader, SheetTitle, SheetTrigger } from "./components/ui/sheet";
import { Switch } from "./components/ui/switch";
// The styles of the lazy pages stay here: tokens.css must come after them.
import "./staff-desk.css";
import "./account.css";
import "./support.css";
import "./workshop.css";
import "./tokens.css";
import "virtual:theme.css";
import "./motion.css";

const ProductReviews = lazyPage(async () => (await import("./reviews")).ProductReviews);
const Discussion = extraPart(async () => (await import("./discussion")).Discussion);
const ProductList = lazyPage(async () => (await import("./product-list")).ProductList<ProductCard>);
const Admin = lazyPage(async () => (await import("./admin")).Admin);
const Account = lazyPage(async () => (await import("./account")).Account);
const Privacy = lazyPage(async () => (await import("./privacy")).Privacy);
const Terms = lazyPage(async () => (await import("./policies")).Terms);
const Shipping = lazyPage(async () => (await import("./policies")).Shipping);
const Returns = lazyPage(async () => (await import("./policies")).Returns);
const Faq = lazyPage(async () => (await import("./faq")).Faq);
const Assistant = lazyPage(async () => (await import("./assistant")).Assistant);
const ScanLabel = lazyPage(async () => (await import("./scan-label")).ScanLabel);
const Support = lazyPage(async () => (await import("./support")).Support);
const Workshop = lazyPage(async () => (await import("./workshop-page")).Workshop);
const WorkshopBooking = lazyPage(async () => (await import("./workshop")).WorkshopBooking);
const TestRide = lazyPage(async () => (await import("./workshop")).TestRide);
const CheckoutPage = lazyPage(async () => (await import("./checkout")).CheckoutPage);
const CustomerOrder = lazyPage(async () => (await import("./customer-order")).CustomerOrder);
const Bikes = lazyPage(async () => (await import("./my-bikes")).Bikes);
const FitFinder = lazyPage(async () => (await import("./fit")).FitFinder);
const GearCatalogue = lazyPage(async () => (await import("./gear")).GearCatalogue);
const GearPage = lazyPage(async () => (await import("./gear")).GearPage);
const Comparison = lazyPage(async () => (await import("./compare")).Comparison);
const SearchPage = lazyPage(async () => (await import("./search")).SearchPage);
const RideRoutes = lazyPage(async () => (await import("./ride-routes")).RideRoutes);
const Stores = lazyPage(async () => (await import("./stores")).Stores);
const JournalList = lazyPage(async () => (await import("./journal-list")).JournalList);
const JournalArticle = lazyPage(async () => (await import("./journal-article")).JournalArticle);
const Launch = lazyPage(async () => (await import("./launch")).Launch);
const FavouritesPage = lazyPage(async () => (await import("./favourites-page")).FavouritesPage);
const Rides = lazyPage(async () => (await import("./group-rides")).Rides);
const RideBench = lazyPage(async () => (await import("./ride-bench")).RideBench);
const PreOwnedPage = lazyPage(async () => (await import("./pre-owned")).PreOwnedPage);
const PreOwnedPanel = lazyPage(async () => (await import("./pre-owned-panel")).PreOwnedPanel);
const BikeScaleDemo = lazyPage(async () => (await import("./bike-scale-demo")).BikeScaleDemo);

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
  const load = useCallback((group: string | undefined, filters: Record<string, string>, signal: AbortSignal, first?: (cards: ProductCard[]) => void) =>
    getBikes(locale, signal, { ...(group ? { category: group } : {}), ...filters }, first), [locale]);
  const categories = useResource(useCallback((signal) => getBikeCategories(locale, signal), [locale]));
  const names = categories.status === "ready" ? categories.data : [];
  const groups = [
    ...bikeGroups.map(([key, cutout, nameVi, nameEn]) => ({ key, cutout, name: names.find(({ code }) => code === key)?.name ?? (vi ? nameVi : nameEn) })),
    ...names.filter(({ code }) => !bikeGroups.some(([key]) => key === code)).map(({ code, name }) => ({ key: code, cutout: "", name })),
  ];
  return <ProductList title={vi ? "Khám phá xe đạp." : "Shop bikes."} groupBy="category" load={load} locale={locale} currency={currency}
    groups={groups}
    stockLabel={vi ? "Còn hàng" : "In stock"} count={(items) => vi ? `${items} xe` : `${items} ${items === 1 ? "bike" : "bikes"}`} stock={messages[locale].stock} show={vi ? "Xem xe" : "Show bikes"}
    path={({ slug }) => `/bikes/${encodeURIComponent(slug)}`} tag={({ category, category_name, pre_owned }) => pre_owned ? `${vi ? "Xe cũ đã kiểm tra" : "Inspected pre-owned"} · ${pre_owned.unit_code}` : category_name ?? category} transitionName={transitionName}
    actions={({ slug }) => <Link className="shop-compare" to={`/compare?bike=${encodeURIComponent(slug)}`}>{vi ? "So sánh" : "Compare"}</Link>}>
    <FitPrompt locale={locale}>{vi ? "Bạn cần giúp chọn cỡ xe?" : "Need help choosing which size to filter for?"}</FitPrompt>
    <Link to="/pre-owned" className="fit-prompt"><strong>Tori</strong><span>{vi ? "Xem riêng xe cũ đã kiểm tra" : "Browse inspected pre-owned bikes"}</span><span aria-hidden="true">↗</span><span className="sr-only">{vi ? "Xe cũ đã kiểm tra" : "Inspected pre-owned bikes"}</span></Link>
    <p><Link className="link" to="/bike-scale-demo">{vi ? "Xem xe mẫu ở kích thước thật" : "Explore a life-size demo bike"}</Link></p>
  </ProductList>;
}

const transitionName = (slug: string) => "bike-" + encodeURIComponent(slug).replace(/%/g, "_");

function Missing({ locale, children }: { locale: Locale; children: string }) {
  usePageTitle(children);
  return <PageHeader title={children} action={<Button render={<Link to="/bikes" />}>{messages[locale].all}</Button>} />;
}

function NotFound({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  usePageTitle(messages[locale].unknown);
  return <div className="max-w-[35rem]">
    <PageHeader title={messages[locale].unknown} description={vi ? "Kiểm tra lại đường dẫn." : "Check the address."} />
    <div className="toolbar">
      <Button render={<Link to="/" />}>{vi ? "Về trang chủ" : "Go home"}</Button>
      <Button variant="outline" onClick={() => document.getElementById("search-bar")?.showPopover()}>{vi ? "Tìm sản phẩm" : "Find products"}</Button>
      <Link className="link" to="/bikes">{messages[locale].all}</Link>
    </div>
  </div>;
}

/** A reload keeps the whole address, with the chosen colour and size. */
function BikeFailed({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  return <div className="max-w-[35rem]" role="alert">
    <PageHeader title={vi ? "Không tải được thông tin xe." : "Couldn’t load bike details."} description={vi ? "Hãy thử lại sau ít phút." : "Try again in a few minutes."} />
    <div className="toolbar">
      <Button onClick={() => window.location.reload()}>{vi ? "Tải lại trang" : "Reload the page"}</Button>
      <Link className="link" to="/bikes">{messages[locale].all}</Link>
    </div>
  </div>;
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
  if (result.status === "loading") return <DetailShape locale={locale} bike />;
  if (result.status === "error" && result.missing) return <Missing locale={locale}>{copy.missing}</Missing>;
  if (result.status === "error") return <BikeFailed locale={locale} />;
  const bike = result.data;
  const variant = bike.variants.find((item) => item.sku === sku) ?? firstVariant(bike);
  const { media, shown } = finishPhotos(bike, variant?.finish, variant?.media);
  const outOfStock = !variant || variant.available < 1;
  const allOutOfStock = bike.variants.every((item) => item.available < 1);
  return <>
    <article className="product">
      <PartViewer path={variant ? `/products/${encodeURIComponent(bike.slug)}/parts?sku=${encodeURIComponent(variant.sku)}` : null} media={media} video={bike.video} name={bike.name} locale={locale} transitionName={transitionName(slug)} detail
        stage={(viewer) => <>
          <ProductStage product={bike} variant={variant} choose={choose} shown={shown} locale={locale} currency={currency} photos={viewer}
            back={<Link className="back-link" to={`/bikes?category=${encodeURIComponent(bike.category)}`}>← {bike.category_name ?? bike.category}{bike.demo && ` · ${copy.demo}`}</Link>}
            extra={<div className="product-links"><Link className="link" to={`/compare?bike=${encodeURIComponent(bike.slug)}`}>{vi ? "So với xe khác" : "Compare"}</Link><Link className="link" to={`/test-ride?product=${encodeURIComponent(bike.slug)}${variant ? `&sku=${encodeURIComponent(variant.sku)}` : ""}`}>{vi ? "Đặt lịch thử xe" : "Test ride"}</Link></div>} />
          <SimilarProducts slug={bike.slug} outOfStock={outOfStock} allOutOfStock={allOutOfStock} locale={locale} currency={currency} />
          {bike.pre_owned && <PartBoundary message={<>{vi ? "Không tải được tình trạng của xe cũ này." : "The condition of this pre-owned bike could not load."} <ReloadButton locale={locale} /></>}>
            <Suspense><PreOwnedPanel preOwned={bike.pre_owned} locale={locale} /></Suspense></PartBoundary>}
          <ProductFacts product={bike} size={variant?.size} estimatedWeight={variant?.estimated_weight} locale={locale} />
          {!bike.pre_owned && <ProductWarranty slug={bike.slug} locale={locale} />}
          <Ownership locale={locale} />
          <ProductGuides slug={bike.slug} locale={locale} />
          <RecentlyViewed locale={locale} excludeSlug={bike.slug} />
        </>} />
    </article>
    <ProductQuestions locale={locale} slug={bike.slug} />
    <Discussion key={`talk-${slug}`} topic="product" id={slug} locale={locale} />
    <PartBoundary message={<>{vi ? "Không tải được đánh giá của khách hàng." : "The customer reviews could not load."} <ReloadButton locale={locale} /></>}>
      <Suspense><ProductReviews key={slug} slug={slug} locale={locale} /></Suspense></PartBoundary>
  </>;
}

function App() {
  const admin = useMatch("/admin/*");
  const support = useMatch("/support");
  const embeddedSupport = support && /\bAndroid\b[^)]*;\s*wv\)/.test(navigator.userAgent);

  const [locale, setLocale] = useState<Locale>(
    () => localStorage.getItem("tori-locale") === "en" ? "en" : "vi",
  );
  const { dark, setDark } = useTheme(!!admin);
  const currency = locale === "vi" ? "VND" : "USD";
  const copy = messages[locale];
  const { pathname, key: locationKey, state } = useLocation();
  const embeddedPage = embeddedSupport || (embedded && /^\/(orders\/[^/]+(\/result)?|workshop\/bookings\/[^/]+)\/?$/.test(pathname));
  const navigation = useNavigationType();
  const sound = useShopSound(!admin);

  useKeptFocus();

  useEffect(() => mountCatalogueTools(pathname, locale), [pathname, locationKey, locale]);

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
  const titlePath = pathname === "/account/login" && state?.fromTradeIn === true ? "/trade-in" : pathname;
  useLayoutEffect(() => { document.title = tabTitle(pathTitle(titlePath, locale)); }, [titlePath, locale]);
  useLayoutEffect(() => {
    if (!/^\/journal(?:\/[^/]+)?\/?$/.test(pathname)) {
      document.querySelector('meta[name="description"]')?.setAttribute("content", shopDescription[locale]);
    }
  }, [pathname, locale]);

  useEffect(() => {
    document.documentElement.lang = locale;
    localStorage.setItem("tori-locale", locale);
  }, [locale]);
  const preferences = <>
    <label className="language">
      <span className="language-code" aria-hidden="true">{locale.toUpperCase()}</span>
      <span className="preference-name" aria-hidden="true">{copy.language}</span>
      <NativeSelect aria-label={copy.language} value={locale} onChange={(event) => setLocale(event.target.value === "en" ? "en" : "vi")}>
        <NativeSelectOption lang="vi" value="vi">Tiếng Việt · VND</NativeSelectOption>
        <NativeSelectOption lang="en" value="en">English · USD</NativeSelectOption>
      </NativeSelect>
    </label>
    <label className="theme">
      <Switch className="hint" aria-label={copy.dark} checked={dark} onCheckedChange={setDark} />
      <span className="preference-name" aria-hidden="true">{copy.dark}</span>
    </label>
  </>;

  const shopHeader = <NoticeBell locale={locale}>{(bell, menuItem) => <header className="site-header">
        <BrandLink to="/" />
        <ShopMenu locale={locale} />
        <div className="settings">
          <div className="desktop-preferences">{preferences}</div>
          <NavLink to="/account">{locale === "vi" ? "Tài khoản" : "Account"}</NavLink>
          <SearchBar locale={locale} scanLabel={locale === "vi" ? "Quét nhãn" : "Scan a label"} />
          <ChatDock locale={locale} />
          {bell}
          <SoundToggle locale={locale} on={sound} />
          <CartTray locale={locale} currency={currency} />
          <PhoneMenu locale={locale} sound={sound} preferences={preferences} notices={menuItem} />
        </div>
      </header>}</NoticeBell>;
  if (admin) return <Look locale={locale} dark={dark}><PageBoundary locale={locale} path={pathname}><Admin locale={locale} setLocale={setLocale} dark={dark} setDark={setDark} shopHeader={shopHeader} /></PageBoundary></Look>;

  return (
    <Look locale={locale} dark={dark}>
      <a className="skip-link" href="#main">{locale === "vi" ? "Tới nội dung" : "Skip to content"}</a>
      {!embeddedPage && shopHeader}
      <main id="main" tabIndex={-1} className={embeddedPage ? "embedded-page" : undefined}>
        <PageBoundary locale={locale} path={pathname}><Routes>
          <Route index element={<Home locale={locale} currency={currency} />} />
          <Route path="/bench" element={<RideBench locale={locale} currency={currency} />} />
          <Route path="/bikes" element={<Catalogue locale={locale} currency={currency} />} />
          <Route path="/pre-owned" element={<PreOwnedPage locale={locale} currency={currency} />} />
          <Route path="/bikes/:slug" element={<BikePage locale={locale} currency={currency} />} />
          <Route path="/bike-scale-demo" element={<BikeScaleDemo locale={locale} />} />
          <Route path="/favourites" element={<FavouritesPage locale={locale} currency={currency} />} />
          <Route path="/compare" element={<Comparison locale={locale} currency={currency} />} />
          <Route path="/fit" element={<FitFinder locale={locale} />} />
          <Route path="/account/*" element={<Account locale={locale} />} />
          <Route path="/terms" element={<Terms locale={locale} />} />
          <Route path="/shipping" element={<Shipping locale={locale} />} />
          <Route path="/returns" element={<Returns locale={locale} />} />
          <Route path="/privacy" element={<Privacy locale={locale} />} />
          <Route path="/faq" element={<Faq locale={locale} />} />
          <Route path="/assistant" element={<Assistant key={locale} locale={locale} />} />
          <Route path="/scan" element={<ScanLabel locale={locale} />} />
          <Route path="/support" element={<Support locale={locale} embedded={!!embeddedSupport} />} />
          <Route path="/trade-in" element={<Navigate to="/account/trade-in" replace />} />
          <Route path="/workshop" element={<Workshop locale={locale} currency={currency} />} />
          <Route path="/test-ride" element={<TestRide locale={locale} />} />
          <Route path="/workshop/bookings/:id" element={<WorkshopBooking locale={locale} />} />
          {gearEntries.map(([path, name]) => <Route key={path} path={path} element={<GearCatalogue key={path} section={path} title={name[locale]} locale={locale} currency={currency} />} />)}
          <Route path="/search" element={<SearchPage locale={locale} currency={currency} />} />
          <Route path="/gear/:slug" element={<GearPage locale={locale} currency={currency} />} />
          <Route path="/cart" element={<CartPage locale={locale} currency={currency} />} />
          <Route path="/checkout" element={<CheckoutPage locale={locale} dark={dark} />} />
          <Route path="/orders/:orderId/result" element={<CustomerOrder locale={locale} result />} />
          <Route path="/orders/:orderId" element={<CustomerOrder locale={locale} />} />
          <Route path="/stores" element={<Stores locale={locale} />} />
          <Route path="/routes" element={<RideRoutes locale={locale} />} />
          <Route path="/journal" element={<JournalList locale={locale} />} />
          <Route path="/journal/:slug" element={<JournalArticle locale={locale} />} />
          <Route path="/launch" element={<Launch locale={locale} />} />
          <Route path="/rides" element={<Rides locale={locale} />} />
          <Route path="/me/bikes" element={<Bikes locale={locale} />} />
          <Route path="/orders/:orderId/handover" element={<Bikes locale={locale} />} />
          <Route path="*" element={<NotFound locale={locale} />} />
        </Routes></PageBoundary>
      </main>
      {!embeddedPage && <SiteFooter locale={locale} />}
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
