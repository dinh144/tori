import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { CSSProperties, RefObject } from "react";
import { Link, useLocation } from "react-router";
import { formatPrice, getBike, getProducts, priceText, shopRequest } from "./api";
import type { BikeDetail, Currency, Locale, ProductCard } from "./api";
import { CountUp } from "./count-up";
import { bikeCutout, cutouts } from "./cutouts";
import { Film } from "./film";
import type { HomeMotion } from "./home-motion";
import { ProductPhoto } from "./media";
import { NameLoop } from "./name-loop";
import { RateCredit } from "./rate-credit";
import { Turntable, type TurntableHandle } from "./turntable";
import { Tyre, type TyreHandle } from "./tyre";
import { PersonalHome } from "./suggestions";
import { storeName, useStores } from "./use-stores";
import { sizeRange } from "./variant-choices";
import "./home.css";

type Text = Record<Locale, string>;
type Display = { locale: Locale; currency: Currency };

// Which bike opens each ride type. Name, price and sizes always come from the catalogue.
const kinds: { category: string; slug: string; name: Text; all: Text; line: Text }[] = [
  { category: "road", slug: "giant-defy-advanced-2", name: { vi: "Đường trường", en: "Road" }, all: { vi: "Mọi xe đường trường", en: "All road bikes" }, line: { vi: "Lên xe là đi.", en: "Get on and go." } },
  { category: "mtb", slug: "specialized-p-4", name: { vi: "Địa hình", en: "Trail" }, all: { vi: "Mọi xe địa hình", en: "All trail bikes" }, line: { vi: "Dốc nào cũng thử.", en: "Try every hill." } },
  { category: "folding", slug: "brompton-c-line-4-speed", name: { vi: "Xe gấp", en: "Folding" }, all: { vi: "Mọi xe gấp", en: "All folding bikes" }, line: { vi: "Gấp lại, mang lên nhà.", en: "Fold it, carry it in." } },
  { category: "city", slug: "specialized-sirrus-x-2-0", name: { vi: "Xe phố", en: "City" }, all: { vi: "Mọi xe phố", en: "All city bikes" }, line: { vi: "Phố đông, mình vẫn lướt.", en: "Glide past the traffic." } },
  { category: "kids", slug: "trek-precaliber-20-7-speed", name: { vi: "Trẻ em", en: "Kids" }, all: { vi: "Mọi xe trẻ em", en: "All kids’ bikes" }, line: { vi: "Chiếc xe đầu đời.", en: "Their first real bike." } },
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

const step = 47;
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

type Catalogue = { locale: Locale; products: Map<string, ProductCard>; details: Map<string, BikeDetail | null> };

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
      setCatalogue({ locale, products, details: new Map() });
      const shown = new Set([...rideBikes(products).map(({ slug }) => slug), ...wheelSizes.map(({ slug }) => slug)]);
      // The list has no sizes, so the bikes on stage are read in full.
      for (const slug of shown) if (products.has(slug)) void getBike(slug, locale, signal).catch(() => null).then((bike) => {
        if (!signal.aborted) setCatalogue((current) => current && { ...current, details: new Map(current.details).set(slug, bike) });
      });
    }, () => { if (!signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [locale, attempt]);
  return { catalogue: catalogue?.locale === locale ? catalogue : undefined, failed, retry: () => setAttempt((count) => count + 1) };
}

type Kind = (typeof kinds)[number];

/** One bike per ride type: the chosen one, or another of that type; a type the shop does not sell leaves the wheel. */
function rideBikes(products: Map<string, ProductCard> | undefined): Kind[] {
  if (!products) return kinds;
  const bikes = [...products.values()].filter(({ kind }) => kind === "bike");
  const riding = kinds.flatMap((kind) => {
    const group = bikes.filter(({ category }) => category === kind.category);
    const bike = group.find(({ slug }) => slug === kind.slug) ?? group.find(({ slug }) => bikeCutout(slug)) ?? group.find(({ poster_path }) => poster_path) ?? group[0];
    return bike ? [{ ...kind, slug: bike.slug }] : [];
  });
  return riding.length ? riding : kinds.slice(0, 1);
}

type Price = Pick<ProductCard, "from_price_vnd" | "from_price_usd_minor" | "price_converted">;

const hasPrice = (card: Price, currency: Currency) => (currency === "VND" ? card.from_price_vnd : card.from_price_usd_minor) !== null;

const cardPrice = (card: Price, display: Display) => priceText(card.from_price_vnd, card.from_price_usd_minor, card.price_converted, display);

/** The price of a bike by its slug; undefined while the list is still on its way. */
function bikePrice(slug: string, catalogue: Catalogue | undefined, display: Display) {
  const card = catalogue?.products.get(slug);
  return card && cardPrice(card, display);
}

function sizeText(bike: BikeDetail | null | undefined, locale: Locale) {
  if (!bike) return;
  return sizeRange([...new Set(bike.variants.flatMap(({ size }) => size ? [size] : []))], locale);
}

type RideHandle = { turn: (position: number) => void };

function Ride({ locale, currency, catalogue, failed, retry, still, go, handle }: Display & {
  catalogue?: Catalogue; failed: boolean; retry: () => void; still: boolean; go: (index: number, instant?: boolean) => boolean; handle: RefObject<RideHandle | null>;
}) {
  const vi = locale === "vi";
  const label = useId();
  const stage = useRef<HTMLDivElement>(null);
  const rotor = useRef<HTMLDivElement>(null);
  const facts = useRef<HTMLDivElement>(null);
  const tabs = useRef<HTMLDivElement>(null);
  const tyre = useRef<TyreHandle>(null);
  const place = useRef(0);
  const { width, height } = useBox(stage);
  const products = catalogue?.products;
  const riding = useMemo(() => rideBikes(products), [products]);
  const [chosen, setActive] = useState(0);
  const active = Math.min(chosen, riding.length - 1);
  // The first screen loads one bike; the others wait for the first scroll or choice.
  const [everyPhoto, setEveryPhoto] = useState(false);

  const narrow = width <= 1020;
  const radius = narrow ? Math.max(560, width * 1.25) : Math.max(1150, width * 1.02);
  // On a low window the wheel rises, so the headline and both buttons stay on the first screen.
  const ground = narrow ? height * .5 : Math.min(height * .672, height - 198 - Math.min(94, Math.max(46, width * .059)) * 1.04);
  const top = narrow ? 128 : 78;
  const sides = 2 * (Math.min(64, width * .0445) + 180);
  const room = Math.max(0, Math.min(narrow ? width * .95 : Math.min(width * .63, width - sides), (ground - top) / .625));

  const turn = useCallback((position: number) => {
    place.current = position;
    const last = riding.length - 1;
    const now = Math.max(0, Math.min(last, Math.round(position)));
    const from = Math.max(0, Math.min(Math.max(0, last - 1), Math.floor(position)));
    const mix = Math.max(0, Math.min(1, (position - from - .25) * 2));
    if (rotor.current) rotor.current.style.transform = `rotate(${-position * step}deg)`;
    tyre.current?.turn(-position * step);
    stage.current?.style.setProperty("--sky-from", `var(--sky-${riding[from].category})`);
    stage.current?.style.setProperty("--sky-to", `var(--sky-${riding[Math.min(last, from + 1)].category})`);
    stage.current?.style.setProperty("--sky-mix", `${mix * 100}%`);
    if (facts.current) facts.current.style.opacity = String(Math.max(0, 1 - Math.abs(position - now) * 9));
    setActive(now);
  }, [riding]);

  useLayoutEffect(() => { handle.current = { turn }; }, [handle, turn]);
  useLayoutEffect(() => turn(Math.min(place.current, riding.length - 1)), [turn, riding]);

  useEffect(() => {
    if (still) return;
    const load = () => setEveryPhoto(true);
    addEventListener("scroll", load, { once: true });
    return () => removeEventListener("scroll", load);
  }, [still]);

  useEffect(() => {
    const row = tabs.current;
    const tab = row?.children[active] as HTMLElement | undefined;
    if (row && tab && row.scrollWidth > row.clientWidth) row.scrollTo({ left: tab.offsetLeft - 20, behavior: still ? "instant" : "smooth" });
  }, [active, still]);

  function choose(index: number) {
    setEveryPhoto(true);
    if (!go(index)) turn(index);
  }

  const stores = useStores();
  const places = stores?.length ? stores.map((store) => storeName(store, locale)).join(vi ? " hoặc " : " or ") : undefined;
  const current = riding[active];
  const price = bikePrice(current.slug, catalogue, { locale, currency });
  return <section className="ride" aria-label={vi ? "Xe nổi bật" : "Featured bikes"} style={still ? undefined : { height: `${riding.length * 100 + 90}svh` }}
    // The film lies over the wheel until the page scrolls: a keyboard that gets here moves it out of the way.
    onFocus={() => { if (!still && scrollY < innerHeight * .9) go(0, true); }}>
    <div className="ride-stage" ref={stage}>
      <div className="ride-glow" />
      <Tyre ref={tyre} className="ride-wheel" radius={radius} crest={ground} band={narrow ? 44 : 62} spokes />
      <div className="rotor" ref={rotor} style={{ top: ground + radius }}>
        {riding.map(({ slug, category, all }, index) => {
          const card = products?.get(slug);
          const bike = bikeCutout(slug);
          let style: CSSProperties;
          if (bike) {
            const w = bike.h / bike.w > .7 ? room * .84 : room; // the folding bike is tall
            const h = w * bike.h / bike.w;
            const half = (bike.front - bike.rear) / 2 * w;
            const sag = radius + 7 - Math.sqrt((radius + 7) ** 2 - half ** 2); // both tyres touch the curve
            style = { width: w, height: h, left: -(bike.rear + bike.front) / 2 * w, top: -(radius + 7 - sag) - bike.ground * h };
          } else {
            const size = Math.min(room * .7, ground - top);
            style = { width: size, height: size, left: -size / 2, top: -radius - size };
          }
          const r = radius - (narrow ? 27 : 39);
          const photo = (everyPhoto || index === active) && <ProductPhoto slug={slug} path={card?.poster_path} name={card?.name ?? ""} locale={locale}
            // On a phone a slightly smaller file is a third of the bytes, and the eye does not see it.
            sizes={`${Math.round(narrow ? room * .87 : room)}px`} loading="eager" />;
          return <div className="mount" key={category} style={{ transform: `rotate(${index * step}deg)` }} inert={index !== active}>
            <Link to={card ? `/bikes/${encodeURIComponent(slug)}` : "/bikes"} aria-label={card?.name ?? all[locale]} style={style}>{photo}</Link>
            {card && <svg aria-hidden="true">
              <path id={`${label}-${index}`} fill="none" d={`M${-r * Math.sin(.32)} ${-r * Math.cos(.32)}A${r} ${r} 0 0 1 ${r * Math.sin(.32)} ${-r * Math.cos(.32)}`} />
              <text><textPath href={`#${label}-${index}`} startOffset="50%">
                {[card.name.split(" - ")[0].toLocaleUpperCase(locale), narrow && hasPrice(card, currency) && bikePrice(slug, catalogue, { locale, currency })].filter(Boolean).join(" · ")}
              </textPath></text>
            </svg>}
          </div>;
        })}
      </div>
      <div className="kinds" role="group" aria-label={vi ? "Chọn loại xe" : "Choose a type of bike"} ref={tabs}>
        {riding.map(({ category, name }, index) => <button key={category} type="button" aria-current={index === active || undefined} onClick={() => choose(index)}>{name[locale]}</button>)}
      </div>
      <div className="facts" ref={facts} aria-live="polite">
        {failed ? <>
          <span role="status">{vi ? "Chưa tải được giá xe." : "Could not load bike prices."}</span>
          <button type="button" onClick={retry}>{vi ? "Tải lại" : "Try again"}</button>
        </> : products?.has(current.slug) ? <>
          <strong className="num">{price ?? "…"}</strong>
          <span className="soft">{sizeText(catalogue?.details.get(current.slug), locale) ?? "…"}</span>
          <Link className="link" to={`/bikes/${encodeURIComponent(current.slug)}`}>{vi ? "Xem chiếc này" : "See this bike"}</Link>
        </> : null}
        <Link className="link" to={`/bikes?category=${encodeURIComponent(current.category)}`}>{current.all[locale]}</Link>
      </div>
      <div className="hub on-wheel" style={{ top: ground + (narrow ? 50 : 84) }}>
        <h1>{riding.map(({ category, line }, index) =>
          <span key={category} data-state={index === active ? "now" : index < active ? "past" : undefined}><span>{line[locale]}</span></span>)}</h1>
        <div className="hub-actions">
          <Link className="button inverse" to="/bikes">{vi ? "Xem xe" : "Shop bikes"} <span className="dot" aria-hidden="true" /></Link>
          <Link className="button button-line" to="/bench">{vi ? "Ráp thử" : "Ride Bench"}</Link>
        </div>
        <p className="hub-promise">
          <span>{vi ? `Nhận miễn phí tại ${places ?? "cửa hàng"}.` : `Free pickup in ${places ?? "store"}.`}</span>{" "}
          <span>{vi ? "Đổi ý trả trong 7 ngày, trừ món xưởng đã lắp." : "7-day returns, except workshop-fitted items."}</span>
        </p>
      </div>
    </div>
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
  const full = narrow ? width * .98 : Math.min(width * .535, height * 1.6);
  const pixels = full * .196 * 2 / 734;
  const x = (narrow ? width * .01 : width * .235) + full * biggest.rear;
  const y = height - (narrow ? 150 : 8);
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

function WorkshopWindow({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [services, setServices] = useState<Service[] | null>();
  useEffect(() => {
    let active = true;
    void shopRequest<{ services: Service[] }>("/services").then((result) => { if (active) setServices(result.services); }, () => { if (active) setServices(null); });
    return () => { active = false; };
  }, []);
  return <section className="home-workshop" aria-labelledby="workshop-heading">
    <div className="porthole"><img src="/cutouts/drivetrain.webp" loading="lazy" width="922" height="732" alt={vi ? "Cận cảnh bộ truyền động của một chiếc xe đường trường" : "Close view of a road bike’s drivetrain"} /></div>
    <div>
      <h2 id="workshop-heading">{vi ? "Xưởng Tori." : "Tori Workshop."}</h2>
      <p>{vi ? "Chọn việc cần làm, chọn cửa hàng, chọn giờ. Giá và thời gian ghi sẵn." : "Pick a job, a store and a time. Prices and durations are listed up front."}</p>
      {services === null && <p role="status">{vi ? "Chưa tải được bảng giá xưởng." : "Could not load workshop prices."}</p>}
      <ul className="jobs">{services?.map((service) => <li key={service.code}><Link to="/workshop">
        <strong>{service[`name_${locale}`]}</strong>
        <span>{service.minutes} {vi ? "phút" : "min"}</span>
        <b className="num">{service.assessment ? (vi ? "Miễn phí" : "Free") : formatPrice(service.price_vnd, locale, "VND")}</b>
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
    {!!brands.length && <NameLoop names={brands} label={vi ? "Thương hiệu đang bán" : "Brands we sell"}
      pause={vi ? "Dừng chạy chữ" : "Pause the names"} play={vi ? "Cho chữ chạy" : "Play the names"} />}
  </section>;
}

export function Home({ locale, currency }: Display) {
  const root = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();
  const [broken, setBroken] = useState(false);
  const still = reduced || broken;
  const { catalogue, failed, retry } = useCatalogue(locale);
  const motion = useRef<HomeMotion>(null);
  const ride = useRef<RideHandle>(null);
  const turnGear = useRef<(degrees: number) => void>(null);
  const roll = useRef<() => void>(null);
  const table = useRef<TurntableHandle>(null);
  const bikes = useRef(kinds.length);
  bikes.current = rideBikes(catalogue?.products).length;

  useEffect(() => {
    const home = root.current;
    if (still || !home) return;
    let cancelled = false;
    void import("./home-motion").then(({ startHomeMotion }) => {
      if (cancelled) return;
      motion.current = startHomeMotion(home, {
        bikes: () => bikes.current,
        turn: (position) => ride.current?.turn(position),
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

  const go = useCallback((index: number, instant = false) => {
    motion.current?.ride(index, instant);
    return motion.current !== null;
  }, []);

  // Set by "Done on this computer"; focus moves to it so it is read out on arrival.
  const guestDone = useLocation().state?.guestDone === true;
  const doneNote = useRef<HTMLParagraphElement>(null);
  useEffect(() => { doneNote.current?.focus(); }, []);

  const showcase = catalogue?.products.get(showcaseSlug);
  return <div className="home" ref={root}>
    {guestDone && <p ref={doneNote} tabIndex={-1} role="status" className="notice done-note" data-tone="success">{locale === "vi" ? "Đã xong. Trình duyệt này không còn mở được đơn hàng và lịch hẹn của bạn." : "Done. This browser no longer opens your orders or visits."}</p>}
    <Film locale={locale} reduced={reduced} still={still} onward={() => { if (!go(0)) root.current?.querySelector(".ride")?.scrollIntoView(); }} />
    <Ride locale={locale} currency={currency} catalogue={catalogue} failed={failed} retry={retry} still={still} go={go} handle={ride} />
    <PersonalHome locale={locale} currency={currency} />
    {!failed && (!catalogue || showcase) && <Turntable ref={table} slug={showcaseSlug} name={showcase?.name ?? ""} price={bikePrice(showcaseSlug, catalogue, { locale, currency })}
      bike={catalogue?.details.get(showcaseSlug)} still={still} locale={locale} />}
    {!failed && <WheelSizes locale={locale} currency={currency} catalogue={catalogue} roll={roll} />}
    <GearOrbit locale={locale} currency={currency} catalogue={catalogue} failed={failed} handle={turnGear} />
    <ShopNumbers locale={locale} catalogue={catalogue} />
    <WorkshopWindow locale={locale} />
    <TwinStores locale={locale} />
    {currency === "USD" && <p className="home-rate"><RateCredit locale={locale} rate={catalogue?.products.values().next().value?.usd_rate} /></p>}
  </div>;
}
