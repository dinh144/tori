import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { CSSProperties, RefObject } from "react";
import { Link, useLocation } from "react-router";
import { getBike, getProducts, priceText, shopRequest } from "./api";
import type { BikeDetail, Currency, Locale, ProductCard, UsdRate } from "./api";
import { CountUp } from "./count-up";
import { bikeCutout, cutouts } from "./cutouts";
import { Film } from "./film";
import { Button } from "./components/ui/button";
import type { HomeMotion } from "./home-motion";
import { ProductPhoto } from "./media";
import { extraPart } from "./lazy-page";
import { RateCredit, servicePrice } from "./rate-credit";
import { Turntable, type TurntableHandle } from "./turntable";
import { Tyre, type TyreHandle } from "./tyre";
import { PersonalHome } from "./personal-home";
import { storeName, useStores } from "./use-stores";
import { sizeRange } from "./variant-choices";
import "./home.css";

const NameLoop = extraPart(async () => (await import("./name-loop")).NameLoop);

type Text = Record<Locale, string>;
type Display = { locale: Locale; currency: Currency };

// Which bike opens each ride type. Name, price and sizes always come from the catalogue.
const kinds: { category: string; slug: string; name: Text; all: Text }[] = [
  { category: "road", slug: "giant-defy-advanced-2", name: { vi: "Đường trường", en: "Road" }, all: { vi: "Mọi xe đường trường", en: "All road bikes" } },
  { category: "mtb", slug: "specialized-p-4", name: { vi: "Địa hình", en: "Trail" }, all: { vi: "Mọi xe địa hình", en: "All trail bikes" } },
  { category: "folding", slug: "brompton-c-line-4-speed", name: { vi: "Xe gấp", en: "Folding" }, all: { vi: "Mọi xe gấp", en: "All folding bikes" } },
  { category: "city", slug: "specialized-sirrus-x-2-0", name: { vi: "Xe phố", en: "City" }, all: { vi: "Mọi xe phố", en: "All city bikes" } },
  { category: "kids", slug: "trek-precaliber-20-7-speed", name: { vi: "Trẻ em", en: "Kids" }, all: { vi: "Mọi xe trẻ em", en: "All kids’ bikes" } },
];

// share: tyre radius as a share of the photo's width, measured from the photo. mm: outer diameter of the wheel.
const wheelSizes: { label: string; mm: number; share: number; slug: string; text: Text }[] = [
  { label: "16″", mm: 419, share: .139, slug: "brompton-c-line-4-speed", text: { vi: "Gấp lại xách theo", en: "Folds up to carry" } },
  { label: "20″", mm: 496, share: .187, slug: "trek-precaliber-20-7-speed", text: { vi: "Vừa tầm trẻ em", en: "The right height for kids" } },
  { label: "700c", mm: 692, share: .196, slug: "trek-fx-2-gen-4", text: { vi: "Đi phố, đi xa", en: "City streets, long rides" } },
  { label: "29″", mm: 734, share: .196, slug: "trek-marlin-6-gen-3", text: { vi: "Lăn qua đá, rễ cây", en: "Rolls over rocks and roots" } },
];

const favouriteGear = ["fizik-kudo-mips", "camelbak-podium-620", "wahoo-elemnt-bolt-3", "giant-recon-hl-900", "fizik-tempo-argo-r3",
  "giant-surelock-flex-combo-8", "giant-ultra-light-pedals", "liv-zorya-long-finger-gloves"];

// The bike that stands on the home page in 3D.
const showcaseSlug = "specialized-sirrus-x-2-0";

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

export function useReducedMotion() {
  return useSyncExternalStore((change) => {
    reducedMotion.addEventListener("change", change);
    return () => reducedMotion.removeEventListener("change", change);
  }, () => reducedMotion.matches);
}

export function useBox(element: RefObject<HTMLElement | null>) {
  const [box, setBox] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const target = element.current;
    if (!target) return;
    const measure = () => setBox({ width: target.clientWidth, height: target.clientHeight });
    const observer = new ResizeObserver(measure);
    observer.observe(target);
    measure();
    return () => observer.disconnect();
  }, [element]);
  return box;
}

type Catalogue = { locale: Locale; products: Map<string, ProductCard>; showcase?: BikeDetail };

function useCatalogue(locale: Locale) {
  const [catalogue, setCatalogue] = useState<Catalogue>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setFailed(false);
    void getProducts(locale, signal).then((items) => {
      const products = new Map(items.map((item) => [item.slug, item]));
      if (signal.aborted) return;
      setCatalogue({ locale, products });
      // The list has no parts, and only the bike in 3D shows them.
      if (products.has(showcaseSlug)) void getBike(showcaseSlug, locale, signal).then((showcase) => {
        if (!signal.aborted) setCatalogue({ locale, products, showcase });
      }, () => {});
    }, () => { if (!signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [locale, attempt]);
  return { catalogue: catalogue?.locale === locale ? catalogue : undefined, failed, retry: () => setAttempt((count) => count + 1) };
}

type Kind = (typeof kinds)[number];

/** One bike per ride type: the chosen one, or another of that type; a type the shop does not sell leaves the wheel. */
function rideBikes(products: Map<string, ProductCard> | undefined): Kind[] {
  if (!products) return [];
  const bikes = [...products.values()].filter(({ kind }) => kind === "bike");
  const riding = kinds.flatMap((kind) => {
    const group = bikes.filter(({ category }) => category === kind.category);
    const bike = group.find(({ slug }) => slug === kind.slug) ?? group.find(({ slug }) => bikeCutout(slug)) ?? group.find(({ poster_path }) => poster_path) ?? group[0];
    return bike ? [{ ...kind, slug: bike.slug }] : [];
  });
  return riding;
}

type Price = Pick<ProductCard, "from_price_vnd" | "from_price_usd_minor" | "price_converted">;

const hasPrice = (card: Price, currency: Currency) => (currency === "VND" ? card.from_price_vnd : card.from_price_usd_minor) !== null;

const cardPrice = (card: Price, display: Display) => priceText(card.from_price_vnd, card.from_price_usd_minor, card.price_converted, display);

/** The price of a bike by its slug; undefined while the list is still on its way. */
function bikePrice(slug: string, catalogue: Catalogue | undefined, display: Display) {
  const card = catalogue?.products.get(slug);
  return card && cardPrice(card, display);
}

function Ride({ locale, currency, catalogue, failed, retry }: Display & {
  catalogue?: Catalogue; failed: boolean; retry: () => void;
}) {
  const vi = locale === "vi";
  const products = catalogue?.products;
  const riding = useMemo(() => rideBikes(products), [products]);
  const [category, setCategory] = useState(kinds[0].category);
  const [playing, setPlaying] = useState(false);
  const [filmFailed, setFilmFailed] = useState(false);
  const current = riding.find((kind) => kind.category === category) ?? riding[0];
  const card = current && products?.get(current.slug);
  const stores = useStores();
  const places = stores?.length ? stores.map((store) => storeName(store, locale)).join(vi ? " hoặc " : " or ") : undefined;

  return <section className="ride" aria-label={vi ? "Xe nổi bật" : "Featured bikes"}>
    <div className="ride-stage">
      <h1>{vi ? "Ngồi lên xe, phố chậm lại." : "On a bike, the city slows down."}</h1>
      <div className="ride-display">
        <div className="ride-photo">
          {playing ? <Film locale={locale} onFailure={() => { setFilmFailed(true); setPlaying(false); }} />
            : card ? <Link to={"/bikes/" + encodeURIComponent(card.slug)} aria-label={card.name}>
              <ProductPhoto slug={card.slug} path={card.poster_path} name="" locale={locale}
                sizes="(min-width: 1024px) 740px, (min-width: 650px) 600px, 90vw" loading="eager" fetchPriority="high" />
            </Link> : <div className="ride-status">
              <p role="status">{failed ? (vi ? "Không tải được xe." : "Couldn’t load bikes.")
                : catalogue ? (vi ? "Chưa có xe nổi bật." : "No featured bikes yet.")
                : (vi ? "Đang tải xe…" : "Loading bikes…")}</p>
              {failed && <Button variant="outline" onClick={retry}>{vi ? "Tải lại" : "Try again"}</Button>}
            </div>}
        </div>
        {card && <div className="ride-caption" aria-live="polite">
          <strong>{card.name}</strong>
          <span className="ride-price num">{cardPrice(card, { locale, currency })}</span>
          {card.sizes.length > 0 && <span className="ride-size">{sizeRange(card.sizes, locale)}</span>}
        </div>}
      </div>
      <div className="ride-actions">
        <Button render={<Link to="/bikes" />}>{vi ? "Xem xe đạp" : "Shop bikes"}</Button>
        <div className="ride-utilities">
          <Button variant="ghost" render={<Link to="/bench" />}>{vi ? "Ráp thử" : "Ride Bench"}</Button>
          <Button variant="ghost" onClick={() => { setFilmFailed(false); setPlaying(!playing); }}>
            {playing ? (vi ? "Dừng phim" : "Pause film") : (vi ? "Xem phim" : "Watch film")}
          </Button>
        </div>
        {filmFailed && <p role="status">{vi ? "Không tải được phim." : "Couldn’t load the film."}</p>}
      </div>
      <nav className="ride-departments" aria-label={vi ? "Danh mục cửa hàng" : "Shop departments"}>
        <Link className="link" to="/riding-gear">{vi ? "Đồ đi xe" : "Riding gear"}</Link>
        <Link className="link" to="/parts-tools">{vi ? "Phụ tùng & dụng cụ" : "Parts & tools"}</Link>
      </nav>
      {current && <div className="ride-types">
        <div className="kinds" role="group" aria-label={vi ? "Chọn loại xe" : "Choose a type of bike"}>
          {riding.map(({ category, name }) => <Button key={category} variant="outline"
            aria-current={category === current.category || undefined}
            onClick={() => { setCategory(category); setPlaying(false); }}>{name[locale]}</Button>)}
        </div>
        <Link className="link" to={"/bikes?category=" + encodeURIComponent(current.category)}>{current.all[locale]}</Link>
      </div>}
    </div>
    <p className="ride-promise">
      <span>{vi ? "Nhận miễn phí tại " + (places ?? "cửa hàng") + "." : "Free pickup in " + (places ?? "store") + "."}</span>{" "}
      <span>{vi ? "Đổi ý trả trong 7 ngày, trừ món xưởng đã lắp." : "7-day returns, except workshop-fitted items."}</span>
    </p>
  </section>;
}

function WheelSizes({ locale, currency, catalogue, roll }: Display & { catalogue?: Catalogue; roll: RefObject<(() => void) | null> }) {
  const vi = locale === "vi";
  const scale = useRef<HTMLDivElement>(null);
  const { width, height } = useBox(scale);
  const sizes = wheelSizes.filter(({ slug }) => !catalogue || catalogue.products.has(slug));
  const [picked, setPicked] = useState("29″");
  const timers = useRef<number[]>([]);
  const cancel = () => timers.current.forEach(clearTimeout);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  useEffect(() => {
    roll.current = () => { timers.current = sizes.map(({ label }, index) => window.setTimeout(() => setPicked(label), index * 420)); };
  });

  const biggest = bikeCutout("trek-marlin-6-gen-3")!;
  const narrow = width <= 760;
  const y = height - (narrow ? 150 : 8);
  // On a narrow page the size buttons lie above the bikes, so the tallest one, with 16-inch wheels, has to end below them.
  const full = narrow ? Math.min(width * .98, height * 1.04) : Math.min(width * .535, height * 1.6);
  const pixels = full * .392 / 734;
  const x = (narrow ? (width - full) / 2 : width * .235) + full * biggest.rear;
  const size = sizes.find(({ label }) => label === picked) ?? sizes.at(-1);
  const card = size && catalogue?.products.get(size.slug);
  if (!size) return null;
  return <section className="wheel-sizes on-wheel" aria-labelledby="sizes-heading">
    <div className="wheel-sizes-head">
      <h2 id="sizes-heading">{vi ? "Bánh cỡ nào, đi kiểu đó." : "Wheel size sets the ride."}</h2>
      <p>{vi ? "Các xe đặt cạnh nhau theo đúng tỉ lệ cỡ bánh. Bấm một cỡ để so." : "These bikes stand side by side at their true wheel size. Pick a size to compare."}</p>
    </div>
    <div className="scale" ref={scale}>
      <div className="scale-glow" />
      <svg aria-hidden="true">
        <line x1="0" x2={width} y1={y} y2={y} />
        {sizes.map(({ label, mm }) => <circle key={label} data-on={label === size.label} cx={x} cy={y - mm * pixels / 2} r={mm * pixels / 2} />)}
      </svg>
      {sizes.map(({ label, mm, share, slug }) => {
        const bike = bikeCutout(slug)!;
        const w = mm * pixels / 2 / share;
        const h = w * bike.h / bike.w;
        return <div className="scale-bike" key={label} data-on={label === size.label} style={{ width: w, height: h, left: x - bike.rear * w, top: y - bike.ground * h }}>
          <ProductPhoto slug={slug} path={catalogue?.products.get(slug)?.poster_path} name="" locale={locale} loading="lazy" sizes={`${Math.round(w)}px`} />
        </div>;
      })}
      <div className="picks" role="group" aria-label={vi ? "Cỡ bánh" : "Wheel size"}>
        {sizes.map(({ label }) => <button key={label} type="button" aria-pressed={label === size.label}
          onClick={() => { cancel(); setPicked(label); }} onPointerEnter={(event) => { if (event.pointerType === "mouse") { cancel(); setPicked(label); } }}>{label}</button>)}
      </div>
      <div className="tell" aria-live="polite">
        <span>{size.text[locale]}</span>
        {card && <>
          <strong>{card.name}</strong>
          <span className="num">{bikePrice(size.slug, catalogue, { locale, currency }) ?? "…"}</span>
          <Link className="link" to={`/bikes/${encodeURIComponent(size.slug)}`}>{vi ? "Xem chiếc này" : "See this bike"}</Link>
        </>}
      </div>
    </div>
  </section>;
}

function GearOrbit({ locale, currency, catalogue, failed, handle }: Display & { catalogue?: Catalogue; failed: boolean; handle: RefObject<((degrees: number) => void) | null> }) {
  const vi = locale === "vi";
  const list = useRef<HTMLUListElement>(null);
  const tyre = useRef<TyreHandle>(null);
  useLayoutEffect(() => {
    handle.current = (degrees) => {
      list.current?.style.setProperty("--turned", `${degrees}deg`);
      tyre.current?.turn(degrees);
    };
  }, [handle]);
  const gear = useMemo(() => {
    const all = [...catalogue?.products.values() ?? []].filter(({ kind }) => kind !== "bike");
    const rank = ({ slug }: ProductCard) => favouriteGear.includes(slug) ? favouriteGear.indexOf(slug) : cutouts[slug] ? 100 : 200;
    return all.filter(({ slug, poster_path }) => cutouts[slug] || poster_path).sort((a, b) => rank(a) - rank(b)).slice(0, 8);
  }, [catalogue?.products]);
  return <section className="orbit" data-bare={failed || undefined} aria-labelledby="gear-heading">
    <Tyre ref={tyre} className="orbit-wheel" band={32} />
    <div className="orbit-middle">
      <h2 id="gear-heading">{vi ? "Đủ đồ rồi hẵng đi." : "Gear up, then go."}</h2>
      <Link className="button inverse" to="/riding-gear">{vi ? "Xem đồ đi xe" : "Shop riding gear"} <span className="dot" aria-hidden="true" /></Link>
    </div>
    {!!gear.length && <ul className="goods" ref={list} style={{ "--count": gear.length } as CSSProperties}>
      {gear.map((item, index) => <li key={item.slug} style={{ "--index": index } as CSSProperties}>
        <Link to={`/gear/${encodeURIComponent(item.slug)}`}>
          <span className="goods-photo"><ProductPhoto slug={item.slug} path={item.poster_path} name="" locale={locale} loading="lazy" upload sizes="(max-width: 760px) 50vw, 170px" /></span>
          <strong>{item.name}</strong>
          <span className="num">{cardPrice(item, { locale, currency })}</span>
        </Link>
      </li>)}
    </ul>}
  </section>;
}

type Service = { code: string; name_en: string; name_vi: string; assessment: boolean; price_vnd: number; minutes: number };

function WorkshopWindow({ locale, currency }: Display) {
  const vi = locale === "vi";
  const [catalogue, setCatalogue] = useState<{ services: Service[]; usd_rate?: UsdRate | null } | null>();
  useEffect(() => {
    let active = true;
    void shopRequest<NonNullable<typeof catalogue>>("/services").then((result) => { if (active) setCatalogue(result); }, () => { if (active) setCatalogue(null); });
    return () => { active = false; };
  }, []);
  return <section className="home-workshop" aria-labelledby="workshop-heading">
    <div className="porthole"><img src="/cutouts/drivetrain.webp" loading="lazy" width="922" height="732" alt={vi ? "Cận cảnh bộ truyền động của một chiếc xe đường trường" : "Close view of a road bike’s drivetrain"} /></div>
    <div>
      <h2 id="workshop-heading">{vi ? "Xưởng Tori." : "Tori Workshop."}</h2>
      <p>{vi ? "Chọn việc cần làm, chọn cửa hàng, chọn giờ. Giá và thời gian ghi sẵn." : "Pick a job, a store and a time. Prices and durations are listed up front."}</p>
      {catalogue === null && <p role="status">{vi ? "Chưa tải được bảng giá xưởng." : "Could not load workshop prices."}</p>}
      <ul className="jobs">{catalogue?.services.map((service) => <li key={service.code}><Link to="/workshop">
        <strong>{service[`name_${locale}`]}</strong>
        <span>{service.minutes} {vi ? "phút" : "min"}</span>
        <b className="num">{servicePrice(service, catalogue.usd_rate, { locale, currency })}</b>
      </Link></li>)}</ul>
      <Link className="button inverse" to="/workshop">{vi ? "Đặt lịch xưởng" : "Book the workshop"} <span className="dot" aria-hidden="true" /></Link>
    </div>
  </section>;
}

const stores = [
  { code: "hanoi", x: 330, name: { vi: "Hà Nội", en: "Hanoi" } },
  { code: "hcmc", x: 1086, name: { vi: "TP. Hồ Chí Minh", en: "Ho Chi Minh City" } },
];

function TwinStores({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  return <section className="twin" aria-labelledby="stores-heading">
    <h2 id="stores-heading">{vi ? "Hai cửa hàng, một chiếc xe." : "Two stores, one bike."}</h2>
    <div className="twin-bike">
      <svg viewBox="0 0 1440 760" aria-hidden="true">
        {stores.map(({ code, x }) => <g className="twin-wheel" key={code} data-axle={`${x} 488`}>
          <circle cx={x} cy="488" r="236" strokeWidth="22" />
          {Array.from({ length: 28 }, (_, index) => {
            const [across, down] = [Math.cos(index * Math.PI / 14), Math.sin(index * Math.PI / 14)];
            return <line key={index} x1={x + across * 190} y1={488 + down * 190} x2={x + across * 224} y2={488 + down * 224} strokeWidth="3" />;
          })}
        </g>)}
        <path className="twin-line" strokeWidth="15" d="M330 488 L632 508 L532 170 L330 488 M632 508 L956 214 L545 214 M948 172 L1086 488 M948 172 L938 128 L1010 118 q58 -4 62 46 q2 44 -48 46 M532 170 L520 118 M462 112 q62 -14 128 4" />
        <circle className="twin-line" cx="632" cy="508" r="44" strokeWidth="13" />
      </svg>
      {stores.map(({ code, x, name }) => <Link className="city" key={code} to={`/stores?store=${code}`} style={{ left: `${x / 14.4}%` }}>
        <strong>{name[locale]}</strong>{" "}<span>{vi ? "Thử xe và nhận xe" : "Test rides and pickup"}</span>{" "}<span className="link">{vi ? "Xem xe ở đây" : "See bikes here"}</span>
      </Link>)}
    </div>
  </section>;
}

/** What the shop holds today, counted from the API; a number that has not arrived is left out. */
function ShopNumbers({ locale, catalogue }: { locale: Locale; catalogue?: Catalogue }) {
  const vi = locale === "vi";
  const stores = useStores();
  const [brands, setBrands] = useState<string[]>([]);
  useEffect(() => {
    let active = true;
    void shopRequest<string[]>("/catalogue/brands").then((names) => { if (active) setBrands(names); }, () => {});
    return () => { active = false; };
  }, []);
  const numbers = [
    [catalogue?.products.size, vi ? "sản phẩm" : "products"],
    [brands.length, vi ? "thương hiệu" : "brands"],
    [stores?.length, vi ? "cửa hàng" : "stores"],
  ].filter((entry): entry is [number, string] => !!entry[0]);
  if (!numbers.length) return null;
  return <section className="home-numbers" aria-labelledby="numbers-heading">
    <h2 id="numbers-heading">{vi ? "Trong cửa hàng." : "In the shop."}</h2>
    <ul className="counts">{numbers.map(([value, name]) => <li key={name}><strong><CountUp to={value} /></strong> <span>{name}</span></li>)}</ul>
    {!!brands.length && <details className="home-brands">
      <summary>{vi ? "Thương hiệu" : "Brands"}</summary>
      <NameLoop names={brands} label={vi ? "Thương hiệu đang bán" : "Brands we sell"}
      pause={vi ? "Dừng chạy chữ" : "Pause the names"} play={vi ? "Cho chữ chạy" : "Play the names"} />
    </details>}
  </section>;
}

export function Home({ locale, currency }: Display) {
  const root = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();
  const [broken, setBroken] = useState(false);
  const still = reduced || broken;
  const { catalogue, failed, retry } = useCatalogue(locale);
  const motion = useRef<HomeMotion>(null);
  const turnGear = useRef<(degrees: number) => void>(null);
  const roll = useRef<() => void>(null);
  const table = useRef<TurntableHandle>(null);

  useEffect(() => {
    const home = root.current;
    if (still || !home) return;
    let cancelled = false;
    void import("./home-motion").then(({ startHomeMotion }) => {
      if (cancelled) return;
      motion.current = startHomeMotion(home, {
        turnGear: (degrees) => turnGear.current?.(degrees),
        rollSizes: () => roll.current?.(),
        walk: (progress) => table.current?.turn(progress),
      });
    }).catch(() => { if (!cancelled) setBroken(true); });
    return () => {
      cancelled = true;
      motion.current?.stop();
      motion.current = null;
    };
  }, [still]);

  // Set by "Done on this computer"; focus moves to it so it is read out on arrival.
  const guestDone = useLocation().state?.guestDone === true;
  const doneNote = useRef<HTMLParagraphElement>(null);
  useEffect(() => { doneNote.current?.focus(); }, []);

  const showcase = catalogue?.products.get(showcaseSlug);
  return <div className="home" ref={root}>
    {guestDone && <p ref={doneNote} tabIndex={-1} role="status" className="notice done-note" data-tone="success">{locale === "vi" ? "Đã xong. Trình duyệt này không còn mở được đơn hàng và lịch hẹn của bạn." : "Done. This browser no longer opens your orders or visits."}</p>}
    <Ride locale={locale} currency={currency} catalogue={catalogue} failed={failed} retry={retry} />
    <GearOrbit locale={locale} currency={currency} catalogue={catalogue} failed={failed} handle={turnGear} />
    {!failed && (!catalogue || showcase) && <Turntable ref={table} slug={showcaseSlug} name={showcase?.name ?? ""} price={bikePrice(showcaseSlug, catalogue, { locale, currency })}
      bike={catalogue?.showcase} still={still} locale={locale} />}
    {!failed && <WheelSizes locale={locale} currency={currency} catalogue={catalogue} roll={roll} />}
    <PersonalHome locale={locale} currency={currency} />
    <ShopNumbers locale={locale} catalogue={catalogue} />
    <WorkshopWindow locale={locale} currency={currency} />
    <TwinStores locale={locale} />
    {currency === "USD" && <p className="home-rate"><RateCredit locale={locale} rate={catalogue?.products.values().next().value?.usd_rate} /></p>}
  </div>;
}
