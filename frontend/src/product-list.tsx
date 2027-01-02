import { Fragment, startTransition, useEffect, useMemo, useOptimistic, useRef, useState, useSyncExternalStore } from "react";
import type { ReactNode } from "react";
import { Link, useLocation, useSearchParams } from "react-router";
import { countMiss, formatPrice, getProducts, priceText, shopRequest } from "./api";
import type { Display, Locale, ProductCard } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Sheet, SheetClose, SheetContent, SheetFooter, SheetHeader, SheetTitle, SheetTrigger } from "./components/ui/sheet";
import { BrandLogo } from "./brand-logo";
import { useChat } from "./chat";
import { bikeCutout, cutouts, finishCutout } from "./cutouts";
import { ProductPhoto } from "./media";
import { RecentlyViewed } from "./product-extras";
import { priceRangeChanges } from "./price-filter";
import { dongBound, RateCredit, usdCents } from "./rate-credit";
import { readPrice } from "./typed-numbers";
import { pathTitle } from "./page-title";
import { extraPart, ReloadOrHome } from "./lazy-page";
import { useReflow } from "./reflow";
import { CardShapes, ErrorState, Nothing, PageHeader } from "./states";
import { storeName, useStores } from "./use-stores";
import { filterSizes, isFrameSize, isHandlebar, sizeRange } from "./variant-choices";
import { WheelTop } from "./wheel-top";
import "./bikes-catalogue.css";

const HeartButton = extraPart(async () => (await import("./favourites")).HeartButton);
const loadSlider = () => import("./components/ui/slider");
const Slider = extraPart(async () => (await loadSlider()).Slider);

const filterSheet = matchMedia("(max-width: 760px)");
const searchSheet = matchMedia("(width < 1024px)");
const sheetSnapshot = () => filterSheet.matches;
const searchSheetSnapshot = () => searchSheet.matches;
function watchFilterSheet(update: () => void) {
  filterSheet.addEventListener("change", update);
  return () => filterSheet.removeEventListener("change", update);
}
function watchSearchSheet(update: () => void) {
  searchSheet.addEventListener("change", update);
  return () => searchSheet.removeEventListener("change", update);
}

export type ProductGroup = { key: string; name: string; cutout: string };

const text = {
  vi: {
    loading: "Đang tải…", error: "Không thể tải sản phẩm. Chưa xác nhận được tồn kho.", empty: "Không có sản phẩm phù hợp.", hint: "Chọn trên vành để lọc theo loại.",
    filters: "Bộ lọc", kind: "Loại sản phẩm", all: "Tất cả", size: "Cỡ", price: "Giá", from: "Giá từ", to: "Giá tối đa", swapped: "Giá từ đang cao hơn giá tối đa.", unread: "Hãy nhập giá bằng số, ví dụ 30.000.000 hoặc 30tr.",
    clear: "Xóa bộ lọc", drop: "Bỏ lọc", soldOut: "Hết hàng", at: "Còn hàng tại", where: "tại", above: "Từ", below: "Đến",
    sort: "Sắp xếp", defaultSort: "Mặc định", popular: "Phổ biến nhất", ascending: "Giá thấp đến cao", descending: "Giá cao đến thấp",
    noBikes: "Không có xe phù hợp.", filtering: "Đang lọc theo", noFilters: "Hiện không có xe trong danh mục.",
    brand: "Hãng", colour: "Màu", search: "Từ khóa", other: "Thử ít chữ hơn, tên hãng, loại hàng hoặc mã hàng (SKU).", lostBrand: (name: string) => `Bộ lọc theo hãng “${name}” không còn nữa.`,
    more: (left: number) => `Xem thêm (còn ${left})`,
    noMinimum: "Không có giá tối thiểu", noMaximum: "Không có giá tối đa",
  },
  en: {
    loading: "Loading…", error: "Could not load products. Stock is unconfirmed.", empty: "No matching products.", hint: "Pick a type on the wheel.",
    filters: "Filters", kind: "Type of product", all: "All", size: "Size", price: "Price", from: "Minimum price", to: "Maximum price", swapped: "The minimum price is above the maximum.", unread: "Enter the price as a number, for example 1200.",
    clear: "Clear filters", drop: "Remove filter", soldOut: "Out of stock", at: "In stock in", where: "in", above: "From", below: "Up to",
    sort: "Sort by", defaultSort: "Default", popular: "Most popular", ascending: "Price: low to high", descending: "Price: high to low",
    noBikes: "No matching bikes.", filtering: "Current filters", noFilters: "There are currently no bikes in the catalogue.",
    brand: "Brand", colour: "Colour", search: "Keywords", other: "Try fewer words, a brand, a type of product or a SKU.", lostBrand: (name: string) => `The brand filter “${name}” no longer exists.`,
    more: (left: number) => `Show more (${left} left)`,
    noMinimum: "No minimum price", noMaximum: "No maximum price",
  },
};

// The server's plain colours in the order of the filter.
const colourNames: Record<string, Record<Locale, string>> = {
  black: { vi: "Đen", en: "Black" }, white: { vi: "Trắng", en: "White" }, grey: { vi: "Xám, bạc", en: "Grey, silver" }, red: { vi: "Đỏ", en: "Red" },
  orange: { vi: "Cam", en: "Orange" }, yellow: { vi: "Vàng", en: "Yellow" }, green: { vi: "Xanh lá", en: "Green" }, blue: { vi: "Xanh dương", en: "Blue" },
  purple: { vi: "Tím", en: "Purple" }, pink: { vi: "Hồng", en: "Pink" }, brown: { vi: "Nâu, be", en: "Brown, beige" }, other: { vi: "Màu khác", en: "Other" },
};

/** The cut-out of a colour that the filter found, or the usual one when no photo shows it. */
const cardPhoto = ({ slug, finishes }: ProductCard) => finishes?.map((finish) => finishCutout(slug, finish)).find(Boolean) ?? slug;

// Drawing hundreds of tiles freezes a phone for seconds.
const tilesAtOnce = 100;

// The last question this page prepared itself. Kept for the next list, as the unsent question is.
let written = "";

/** The catalogue card keeps its detail link and favourite control independent. */
export function ProductTile({ card, path, tag, stock, transition, eager = false, favourite, locale, currency, typeFirst, showVnd, gear, bikeCatalogue }: Display & {
  card: ProductCard; path: string; tag: string; stock: string; transition?: string; eager?: boolean; favourite?: ReactNode;
  typeFirst?: boolean; showVnd?: boolean; gear?: boolean; bikeCatalogue?: boolean;
}) {
  const fallback = (showVnd || bikeCatalogue) && card.from_price_vnd !== null && card.from_price_usd_minor === null && currency === "USD";
  const price = fallback
    ? priceText(card.from_price_vnd, null, card.price_converted, { locale, currency: "VND" }).replace(/₫\s*|\s*₫/g, "").trim() + "\u00a0VND"
    : priceText(card.from_price_vnd, showVnd && card.from_price_vnd === null ? null : card.from_price_usd_minor, card.price_converted, { locale, currency });
  const brand = bikeCatalogue && card.brand && !card.name.toLowerCase().startsWith(card.brand.toLowerCase()) ? card.brand : "";
  const name = brand ? `${brand} ${card.name}` : card.name;
  return <div className={bikeCatalogue ? "product-card bike-list-card" : "product-card"}>
    {bikeCatalogue && <small className="bike-list-type">{tag}</small>}
    <Link className="shop-tile" to={path} viewTransition={!!transition}
      aria-label={gear ? `${locale === "vi" ? "Xem sản phẩm" : "View product"}: ${card.name}` : bikeCatalogue ? `${locale === "vi" ? "Xem xe" : "View bike"} ${name}` : undefined}>
      <span className="shop-photo" data-bike={!!bikeCutout(card.slug) || undefined} data-plain={!cutouts[card.slug] || undefined} style={{ viewTransitionName: transition }}>
        <ProductPhoto slug={cardPhoto(card)} path={card.poster_path} name="" locale={locale} upload loading={eager ? "eager" : "lazy"} fetchPriority={eager ? "high" : "auto"} sizes="(max-width: 760px) 45vw, 25vw" />
      </span>
      {!gear && <strong>{fallback && bikeCatalogue ? <span className="bike-price-vnd">{price}</span> : price}</strong>}
      {(typeFirst || gear) && <small className={gear ? "gear-card-kind" : undefined}>{tag}</small>}
      <h2>{name}</h2>
      {gear && <strong>{price}</strong>}
      {!!card.sizes.length && <small>{sizeRange(card.sizes, locale)}</small>}
      {card.from_price_vnd !== null && <small data-in={card.available > 0}>{stock}</small>}
      {!typeFirst && !gear && !bikeCatalogue && <small>{tag}</small>}
      {!gear && !bikeCatalogue && <BrandLogo brand={card.brand} name={card.name} />}
    </Link>
    {favourite && <div className="card-favourite">{favourite}</div>}
  </div>;
}

/** A list of products with its filters in the address, so a reload, a link and the back button keep them. */
export function ProductList<Card extends ProductCard>({ title, groupBy, groups, load, stockLabel, count, stock, show, path, tag, actions, transitionName, sizesPerGroup, locale, currency, children, search, gear, bikes }: Display & {
  title: string;
  /** The address parameter and card field that hold the group. */
  groupBy: "category" | "kind"; groups: ProductGroup[];
  load: (group: string | undefined, filters: Record<string, string>, signal: AbortSignal, first?: (cards: Card[]) => void) => Promise<Card[]>;
  stockLabel: string; count: (items: number, cards: Card[]) => string; stock: (items: number, card: Card) => string; show: string;
  path: (card: Card) => string; tag: (card: Card) => string; actions?: (card: Card) => ReactNode; transitionName?: (slug: string) => string;
  /** A size means something else on a glove than on a bike: offer sizes only within a group. */
  sizesPerGroup?: boolean;
  children?: ReactNode;
  gear?: { loading: string; error: string; empty: string; otherDepartment: ReactNode; parts?: boolean };
  search?: {
    header: (state: { empty: boolean; filtered: boolean }) => ReactNode;
    departments: ReactNode;
  };
  bikes?: { fit: ReactNode; preOwned: ReactNode };
}) {
  const copy = text[locale];
  const vi = locale === "vi";
  const [address, setAddress] = useSearchParams();
  const [params, showParams] = useOptimistic(address);
  const group = groups.find(({ key }) => key === params.get(groupBy))?.key;
  const size = (params.get("size") ?? "").trim().slice(0, 30);
  const amount = (name: string) => (params.get(name) ?? "").replace(/\D/g, "").slice(0, 15);
  const min = amount("min_price_vnd");
  const max = amount("max_price_vnd");
  const q = (params.get("q") ?? "").trim().slice(0, 80);
  const inStock = params.get("in_stock") === "true";
  const sort = (["popular", "price_asc", "price_desc"] as const).find((name) => name === params.get("sort")) ?? "default";
  const brand = (params.get("brand") ?? "").trim().slice(0, 180);
  const asked = params.get("colour") ?? "";
  // The server refuses a colour it does not know.
  const colour = Object.hasOwn(colourNames, asked) ? asked : "";
  const stores = useStores();
  const code = params.get("store") ?? "";
  // A store the shop does not have is no filter; until the stores are known the address is taken as it is.
  const store = stores && !stores.some((item) => item.code === code) ? "" : code;
  const place = stores?.find((item) => item.code === store);
  const swapped = !!min && !!max && Number(min) > Number(max);

  const [everything, setEverything] = useState<{ locale: Locale; q: string; items: Card[] }>();
  const [result, setResult] = useState<{ key: string; items: Card[] | null }>();
  const [attempt, setAttempt] = useState(0);
  const retry = () => { setResult(undefined); setAttempt((previous) => previous + 1); };
  const all = everything?.locale === locale && everything.q === q ? everything.items : undefined;
  const sizes = filterSizes(all?.filter((card) => group ? card[groupBy] === group : !sizesPerGroup).flatMap((card) => card.sizes) ?? [], locale, !!bikes);
  // Makers write one size in more than one way ("S", "Small"); the button stands for all of them.
  const chosen = sizes.find(({ values }) => values.includes(size));
  const wanted: (string | undefined)[] = size ? chosen?.values ?? [size] : [undefined];
  const key = JSON.stringify([title, group, wanted, min, max, inStock, store, sort, q, brand, colour, attempt]);
  const filtered = !!(group || size || min || max || inStock || store || brand || colour);

  useEffect(() => {
    if (swapped) return;
    const controller = new AbortController();
    const [, , each] = JSON.parse(key) as [string, string, (string | null)[]];
    // A list can join several kinds or size spellings; the order over the whole shop puts the joined cards in line.
    const ranking = sort === "popular" ? getProducts(locale, controller.signal, { sort, ...(q ? { q } : {}), ...(brand ? { brand } : {}), ...(colour ? { colour } : {}) }) : undefined;
    void Promise.all([ranking, ...each.map((value) => load(group, {
      ...(value ? { size: value } : {}),
      ...(min ? { min_price_vnd: min } : {}),
      ...(max ? { max_price_vnd: max } : {}),
      ...(inStock ? { in_stock: "true" } : {}),
      ...(store ? { store } : {}),
      ...(sort !== "default" ? { sort } : {}),
      ...(q ? { q } : {}),
      ...(brand ? { brand } : {}),
      ...(colour ? { colour } : {}),
    }, controller.signal, each.length > 1 ? undefined : (cards) => {
      // The space makes it another key that reads the same: these cards show while the page still loads.
      if (!controller.signal.aborted) setResult({ key: `${key} `, items: cards });
    }))]).then(([ranked, ...lists]) => {
      if (controller.signal.aborted) return;
      const cards = new Map<string, Card>();
      for (const card of (lists as Card[][]).flat()) {
        const previous = cards.get(card.slug);
        if (!previous || (card.from_price_vnd !== null && (previous.from_price_vnd === null || card.from_price_vnd < previous.from_price_vnd))) {
          cards.set(card.slug, card);
        }
      }
      const items = [...cards.values()];
      // A list can combine several kinds or size spellings; order the combined cards too.
      if (ranked) {
        const places = new Map(ranked.map(({ slug }, place) => [slug, place]));
        const place = ({ slug }: Card) => places.get(slug) ?? ranked.length;
        items.sort((a, b) => place(a) - place(b));
      } else if (q || sort !== "default") items.sort((a, b) => {
        if (sort !== "default") {
          const x = a.from_price_vnd, y = b.from_price_vnd;
          if (x === null && y !== null) return 1;
          if (y === null && x !== null) return -1;
          if (x !== null && y !== null && x !== y) return sort === "price_asc" ? x - y : y - x;
        }
        const better = (a.search_rank ?? 0) - (b.search_rank ?? 0);
        if (better) return better;
        return a.slug < b.slug ? -1 : a.slug > b.slug ? 1 : 0;
      });
      setResult({ key, items });
      if (!filtered) setEverything({ locale, q, items });
    }, () => {
      if (!controller.signal.aborted) setResult({ key, items: null });
    });
    return () => controller.abort();
  }, [key, load, group, min, max, inStock, store, sort, q, brand, colour, swapped, filtered, locale, attempt]);

  // Without a filter the list itself is everything; a search is a list of its own.
  const missing = filtered && !all;
  useEffect(() => {
    if (!missing) return;
    const controller = new AbortController();
    void load(undefined, q ? { q } : {}, controller.signal).then((items) => { if (!controller.signal.aborted) setEverything({ locale, q, items }); }, () => {});
    return () => controller.abort();
  }, [load, locale, missing, q, attempt]);

  function set(changes: Record<string, string>) {
    // The router's own parameters are those of the last render: two quick choices would lose the first.
    const next = new URLSearchParams(window.location.search);
    // Another list starts at its top again.
    for (const [name, value] of Object.entries({ shown: "", ...changes })) {
      if (value) next.set(name, value);
      else next.delete(name);
    }
    startTransition(() => {
      showParams(next);
      setAddress(next, { replace: true });
    });
  }

  // No product here carries the brand of the address: it may have another name now, or be gone from the shop.
  const lost = !!brand && !!all && !all.some((card) => card.brand === brand);
  const [now, setNow] = useState<{ asked: string; name: string | null }>();
  useEffect(() => {
    if (!lost) return;
    let active = true;
    const answer = (name: string | null) => {
      if (!active) return;
      setNow({ asked: brand, name });
      if (name && name !== brand) set({ brand: name });
    };
    // Without an answer the list only says that nothing fits.
    void shopRequest<string | null>(`/catalogue/brand-name?${new URLSearchParams({ name: brand })}`).then(answer, () => answer(brand));
    return () => { active = false; };
  }, [brand, lost]);
  const known = now?.asked === brand ? now : undefined;

  const items = swapped ? undefined : result?.key === key ? result.items : undefined;
  // The last answer stays on the page until the next one is here, so its products can glide to their new places.
  const previous = result && JSON.parse(result.key);
  const listed = items === undefined && !swapped && previous?.[0] === title && (!search || previous[8] === q) ? result?.items : items;
  const list = useRef<HTMLUListElement>(null);
  const bikeCount = useRef<HTMLDivElement>(null);
  // In the address, so the way back from a product leads to the same tile.
  const shown = Math.max(tilesAtOnce, Number(params.get("shown")) || 0);
  const tiles = useMemo(() => listed?.slice(0, shown), [listed, shown]);
  const more = (listed?.length ?? 0) - shown;
  useReflow(list, tiles, true);
  const added = useRef(0);
  useEffect(() => {
    // The button may be gone now: go on at the first new product.
    if (added.current) list.current?.children[added.current]?.querySelector("a")?.focus({ preventScroll: true });
    added.current = 0;
  }, [shown]);
  // The address keeps dong, so a link means the same in both languages; the fields show the currency of the page.
  const rateCards = all ?? result?.items;
  const missingUsd = (cards: Card[] | null | undefined) =>
    cards?.some((card) => card.from_price_vnd !== null && card.from_price_usd_minor === null);
  const fallback = bikes && currency === "USD" && (missingUsd(all) || missingUsd(listed));
  const rate = currency === "USD" && !fallback ? (search || gear ? rateCards?.find((card) => card.from_price_usd_minor !== null) : rateCards?.[0])?.usd_rate?.vnd_per_usd : undefined;
  const unit = rate ? "USD" : "VND";
  const dollars = (value: string) => Math.round(usdCents(Number(value), rate!) / 100);
  const price = (value: string) => rate ? formatPrice(dollars(value) * 100, locale, "USD") : formatPrice(Number(value), locale, "VND");
  const typed = (value: string, side: "from" | "to") => {
    const digits = readPrice(value);
    return digits && rate ? String(dongBound(Number(digits), rate, side)) : digits;
  };
  // The text as typed ("30tr") stays in its field for as long as the filter is the one it gave.
  const [drafts, setDrafts] = useState<Record<string, { text: string; value: string; unit: string; wrong?: boolean }>>({});
  const live = (name: string, value: string) => drafts[name]?.value === value && drafts[name].unit === unit ? drafts[name] : undefined;
  const [sliding, setSliding] = useState<readonly number[]>();
  const compactFilters = !!(search || gear);
  const phoneFilters = useSyncExternalStore(compactFilters ? watchSearchSheet : watchFilterSheet, compactFilters ? searchSheetSnapshot : sheetSnapshot);
  // The other layout has its own slider: a drag cut off by the change was never applied.
  useEffect(() => setSliding(undefined), [phoneFilters]);
  const units = (vnd: number) => rate ? dollars(String(vnd)) : vnd;
  const highest = (all ?? []).reduce((peak, card) => Math.max(peak, card.from_price_vnd ?? 0), 0);
  const peak = units(highest);
  const step = 10 ** Math.max(0, Math.floor(Math.log10(peak / 100)));
  // The catalogue gives starting prices. Leave headroom, and let the top of the track remove the cap.
  const ceiling = (Math.floor(Math.max(peak * 1.2, units(Number(min)), units(Number(max))) / step) + 1) * step;
  const bounds = [units(Number(min)), max ? units(Number(max)) : ceiling];

  function commitSlider(values: number | readonly number[]) {
    setSliding(undefined);
    if (swapped || typeof values === "number") return;
    const changes = priceRangeChanges(min, max, ceiling, bounds, values, rate);
    if (!Object.keys(changes).length) return;
    setDrafts((previous) => Object.fromEntries(Object.entries(previous).filter(([name]) => !Object.hasOwn(changes, name))));
    set(changes);
  }
  const active: [string, string][] = [
    ...(q && !search ? [["q", `${copy.search} “${q}”`] as [string, string]] : []),
    ...(group ? [[groupBy, groups.find((item) => item.key === group)!.name] as [string, string]] : []),
    ...(size ? [["size", `${copy.size} ${chosen?.label ?? size}`] as [string, string]] : []),
    ...(brand ? [["brand", `${copy.brand} ${brand}`] as [string, string]] : []),
    ...(colour ? [["colour", `${copy.colour}: ${colourNames[colour][locale]}`] as [string, string]] : []),
    ...(min ? [["min_price_vnd", `${copy.above} ${price(min)}`] as [string, string]] : []),
    ...(max ? [["max_price_vnd", `${copy.below} ${price(max)}`] as [string, string]] : []),
    ...(inStock ? [["in_stock", stockLabel] as [string, string]] : []),
    ...(place ? [["store", `${copy.at} ${storeName(place, locale)}`] as [string, string]] : []),
    ...(sort !== "default" ? [["sort", { popular: copy.popular, price_asc: copy.ascending, price_desc: copy.descending }[sort]] as [string, string]] : []),
  ];
  const { draft, setDraft, setOpen } = useChat();
  const { pathname } = useLocation();
  function askAssistant() {
    const wish = `${pathTitle(pathname, locale)}: ${active.map(([, label]) => label).join(", ")}.`;
    // What the visitor typed and has not sent stays.
    if (!draft.trim() || draft === written) {
      written = `${wish} ${locale === "vi" ? "Tori có sản phẩm nào gần với yêu cầu này không?" : "Which of your products come closest to this?"}`;
      setDraft(written);
    }
    setOpen(true);
  }
  const clear = () => { setDrafts({}); set({ [groupBy]: "", size: "", min_price_vnd: "", max_price_vnd: "", in_stock: "", store: "", sort: "", ...(!search && { q: "" }), brand: "", colour: "" }); };
  const filters = active.filter(([name]) => name !== "sort");
  const clearBikes = () => { bikeCount.current?.focus({ preventScroll: true }); clear(); };
  const empty = items !== undefined && items !== null && items.length === 0;
  // Only the words that were sent, never each letter: the search field asks on submit.
  const confirmedMiss = empty && (!search || !filtered || all?.length === 0);
  useEffect(() => { if (q && confirmedMiss) countMiss(q); }, [q, confirmedMiss]);
  // A group without products leaves the wheel; a size of another group would only give an empty list.
  const present = groups.filter(({ key }) => !all?.length || all.some((card) => card[groupBy] === key));
  const pickGroup = (key: string) => set({ [groupBy]: key, size: "" });

  // Only what is left in the list with the other choices, and always the one chosen now.
  const rest = (all ?? []).filter((card) => (!group || card[groupBy] === group) && (!size || card.sizes.some((value) => wanted.includes(value))) && (!inStock || card.available > 0));
  const brands = [...new Set([brand, ...rest.filter((card) => !colour || card.colours?.includes(colour)).map((card) => card.brand ?? "")])].filter(Boolean).sort((a, b) => a.localeCompare(b));
  const colours = Object.keys(colourNames).filter((name) => name === colour || rest.some((card) => (!brand || card.brand === brand) && card.colours?.includes(name)));

  const sizeGroup = (label: string, choices: typeof sizes, shown = choices.length > 0) => shown && <div className="filter-sizes" role="group" aria-label={label}>
    <span aria-hidden="true">{label}</span>
    {choices.map(({ label, values }, index) => <Fragment key={label}>
      {gear && index > 0 && /^\d+$/.test(label) && !/^\d+$/.test(choices[index - 1].label) && <span className="size-break" aria-hidden="true" />}
      <Button variant="outline" aria-pressed={values.includes(size)} onClick={() => set({ size: values.includes(size) ? "" : values[0] })}>{label}</Button>
    </Fragment>)}
  </div>;
  const sizeButtons = sizeGroup(copy.size, sizes, sizes.length > 0 || !!size);
  const sizeHint = gear && !group && !size && filterSizes(all?.flatMap((card) => card.sizes) ?? [], locale).length > 0
    && <p className="filter-size-hint">{vi ? "Chọn loại để lọc theo cỡ." : "Choose a category to filter by size."}</p>;
  const priceSlider = <div className="filter-price-slider">
    <Slider value={swapped ? [0, ceiling] : sliding ?? bounds}
      max={ceiling} step={step} largeStep={step * 10} disabled={!highest || swapped} thumbCollisionBehavior="none"
      getAriaLabel={(index) => `${index === 0 ? copy.from : copy.to} (${unit})`}
      getAriaValueText={(_, value, index) => index === 0 && value === 0 ? copy.noMinimum : index === 1 && value === ceiling ? copy.noMaximum : formatPrice(value * (rate ? 100 : 1), locale, unit)}
      onValueChange={(values) => { if (typeof values !== "number") setSliding(values); }}
      onValueCommitted={commitSlider} />
  </div>;
  const priceFields = (where: "wide" | "sheet") =>
    <fieldset className="filter-price">
      <legend>{`${copy.price} (${unit})`}</legend>
      {([["min_price_vnd", copy.above, copy.from, min, "from"], ["max_price_vnd", copy.below, copy.to, max, "to"]] as const).map(([name, short, label, value, side], index) => {
        const draft = live(name, value);
        const change = (text: string, value: string, wrong = false) => {
          setDrafts({ ...drafts, [name]: { text, value, unit, wrong } });
          set({ [name]: value });
        };
        const leave = () => { if (draft && typed(draft.text, side) === undefined) change(draft.text, "", true); };
        const preview = sliding?.[index];
        const shown = preview !== undefined && preview !== bounds[index]
          ? (preview === (index === 0 ? 0 : ceiling) ? "" : preview)
          : draft?.text ?? (value && rate ? dollars(value) : value);
        return <label key={name}><span aria-hidden="true">{short}</span> <Input value={shown} aria-label={`${label} (${unit})`}
          aria-invalid={swapped || draft?.wrong || undefined} aria-describedby={draft?.wrong ? `${where}-unread` : swapped ? `${where}-swapped` : undefined} inputMode="numeric" maxLength={rate ? 9 : 15}
          // Half a word ("30t") is no price yet: the filter stays as it is until the field is left.
          onChange={(event) => change(event.target.value, typed(event.target.value, side) ?? value)}
          onBlur={leave} onKeyDown={(event) => { if (event.key === "Enter") leave(); }} /></label>;
      })}
      {(where === "sheet" || !phoneFilters) && priceSlider}
      {(live("min_price_vnd", min)?.wrong || live("max_price_vnd", max)?.wrong) && <p id={`${where}-unread`} role="alert">{copy.unread}</p>}
      {swapped && <p id={`${where}-swapped`} role="alert">{copy.swapped}</p>}
    </fieldset>;
  const stockFilter = <label><input type="checkbox" checked={inStock} onChange={(event) => set({ in_stock: event.target.checked ? "true" : "" })} /> {stockLabel}</label>;
  const storeButtons = !!stores?.length && <div className="filter-sizes filter-stores" role="group" aria-label={copy.at}>
      <span aria-hidden="true">{copy.at}</span>
      {stores.map((item) => <Button variant="outline" key={item.code} aria-pressed={item.code === store} onClick={() => set({ store: item.code === store ? "" : item.code })}>{storeName(item, locale)}</Button>)}
    </div>;
  const selectFilters = ([["brand", copy.brand, brand, brands.map((name) => [name, name])], ["colour", copy.colour, colour, colours.map((name) => [name, colourNames[name][locale]])]] as const).map(([name, label, value, options]) =>
      options.length > 0 && <label className="catalogue-sort" key={name}>{label} <select value={value} onChange={(event) => set({ [name]: event.target.value })}>
        <option value="">{copy.all}</option>
        {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select></label>);
  const sortFilter = <label className="catalogue-sort">{copy.sort} <select value={sort} onChange={(event) => set({ sort: event.target.value === "default" ? "" : event.target.value })}>
      <option value="default">{copy.defaultSort}</option>
      <option value="popular">{copy.popular}</option>
      <option value="price_asc">{copy.ascending}</option>
      <option value="price_desc">{copy.descending}</option>
    </select></label>;
  const allButton = <Button variant="outline" aria-pressed={!group} onClick={() => pickGroup("")}>{copy.all}</Button>;
  const narrowed = gear && filters.some(([name]) => name !== groupBy);
  const listState = useRef<HTMLDivElement>(null);
  const kindButtons = <div className="toolbar catalogue-kinds" role="group" aria-label={copy.kind}>
    {(!gear || gear.parts) && allButton}
    {(gear ? groups : present).map(({ key, name }) => <Button variant="outline" key={key} aria-pressed={key === group} onClick={() => pickGroup(gear && key === group ? "" : key)}>{name}</Button>)}
  </div>;
  const chips = active.map(([name, label]) => <Button variant="outline" key={name} className="filter-chip" aria-label={`${copy.drop}: ${label}`}
    onClick={() => {
      if (search || gear) listState.current?.focus();
      if ((search || gear) && name === groupBy) pickGroup("");
      else set({ [name]: "" });
    }}>{label} <span aria-hidden="true">×</span></Button>);
  const cards = !!listed?.length && <ul className="shop-list" aria-label={title} aria-busy={items === undefined || undefined} ref={list}>
    {tiles!.map((card, index) => <li key={card.slug}>
      <ProductTile card={card} path={path(card)} tag={tag(card)} stock={`${card.available > 0 ? stock(card.available, card) : copy.soldOut}${place ? ` ${copy.where} ${storeName(place, locale)}` : ""}`}
        transition={transitionName?.(card.slug)} eager={index < 2} locale={locale} currency={currency} typeFirst={!!search} showVnd={!!(search || gear)} gear={!!gear} bikeCatalogue={!!bikes}
        favourite={<HeartButton slug={card.slug} name={card.name} locale={locale} />} />
      {actions?.(card)}
    </li>)}
  </ul>;
  const showMore = more > 0 && <p className="toolbar justify-center"><Button variant="outline" onClick={() => { added.current = shown; set({ shown: String(shown + tilesAtOnce) }); }}>{copy.more(more)}</Button></p>;
  const skeleton = !swapped && items === undefined && !listed?.length && <CardShapes count={Math.min(result?.items?.length || 8, 12)} />;
  const credit = currency === "USD" && <RateCredit locale={locale} rate={items?.find((card) => !bikes || (card.from_price_vnd !== null && card.from_price_usd_minor !== null))?.usd_rate} />;

  if (search || gear) {
    const simpleEmpty = !!search && empty && !filtered;
    const fallback = currency === "USD" && listed && listed.some((card) => card.from_price_vnd !== null && card.from_price_usd_minor === null);
    const allFallback = fallback && listed.every((card) => card.from_price_vnd === null || card.from_price_usd_minor === null);
    return <div className={gear ? "gear-catalogue" : "search-page"} data-parts={gear?.parts || undefined} data-empty={simpleEmpty || undefined}>
      {search ? search.header({ empty, filtered }) : <PageHeader title={title} />}
      <div className={gear ? "gear-layout" : "search-catalogue"} data-empty={simpleEmpty || undefined}>
        <div className="list-state" ref={listState} tabIndex={-1}><p role="status">{swapped ? "" : items === undefined ? (narrowed ? vi ? "Đang lọc…" : "Filtering…" : gear?.loading ?? (vi ? "Đang tìm…" : "Searching…")) : items?.length ? count(items.length, items) : ""}</p></div>
        {!simpleEmpty && <>
          {kindButtons}
          <div className={gear ? "gear-filter-rail list-filters-wide" : "search-filter-rail"} role="group" aria-label={copy.filters}
            data-loading={gear && (!all || !stores) ? "" : undefined}>
            {search && selectFilters}
            {sizeHint}{sizeButtons}
            {priceFields("wide")}
            {stockFilter}
            {storeButtons}
            {gear && selectFilters}
            {gear && <Button variant="outline" onClick={() => listState.current?.focus()}>{vi ? "Xem kết quả" : "View results"}</Button>}
          </div>
          <div className={gear ? "gear-controls" : "search-controls"}>
            <div className="list-filters-phone"><Sheet>
              <SheetTrigger render={<Button variant="outline" onPointerDown={() => void loadSlider().catch(() => {})} />}>{copy.filters}{filters.length > 0 && ` (${filters.length})`}</SheetTrigger>
              <SheetContent side="bottom" className={gear ? "catalogue-filter-sheet gear-filter-sheet" : "catalogue-filter-sheet"}>
                <SheetHeader><SheetTitle>{copy.filters}</SheetTitle></SheetHeader>
                {gear && !gear.parts && <div className="toolbar" role="group" aria-label={copy.kind}>{allButton}
                  {groups.map(({ key, name }) => <Button variant="outline" key={key} aria-pressed={key === group} onClick={() => pickGroup(key === group ? "" : key)}>{name}</Button>)}
                </div>}
                {search && selectFilters}
                {sizeHint}{sizeButtons}
                {priceFields("sheet")}
                {stockFilter}
                {storeButtons}
                {gear && selectFilters}
                <SheetFooter>
                  {!!filters.length && <Button variant="outline" onClick={clear}>{copy.clear}</Button>}
                  <SheetClose render={<Button />}>{show}{items && ` (${items.length})`}</SheetClose>
                </SheetFooter>
              </SheetContent>
            </Sheet></div>
            {sortFilter}
          </div>
        </>}
        <div className={gear ? "gear-results" : "search-results"}>
          {active.length > 0 && !simpleEmpty && <div className="toolbar search-chips">
            {chips}{!empty && <Button variant="ghost" className="filter-clear" onClick={() => { listState.current?.focus(); clear(); }}>{copy.clear}</Button>}
          </div>}
          {items === null && <ErrorState title={narrowed ? vi ? "Không lọc được sản phẩm." : "Couldn’t filter products." : gear?.error ?? (vi ? "Không tải được kết quả." : "Couldn’t load results.")}
            action={<Button onClick={retry}>{vi ? "Thử lại" : "Retry"}</Button>} />}
          {empty && (!lost || known) && <section className={gear ? "gear-empty" : "search-empty"}>
            <Nothing next={filtered || (gear && q) ? <div className="toolbar"><Button onClick={() => { listState.current?.focus(); clear(); }}>{copy.clear}</Button>{gear && <Button variant="outline" onClick={askAssistant}>{vi ? "Hỏi trợ lý AI" : "Ask the AI assistant"}</Button>}</div> : gear?.otherDepartment ?? search?.departments}>
              <span role="status">{gear ? filtered || q ? copy.empty : gear.empty : filtered ? (vi ? "Không có kết quả với bộ lọc này." : "No results with these filters.") : (vi ? "Không có kết quả." : "No results.")}</span>
              {lost && known?.name === null && ` ${copy.lostBrand(brand)}`}
            </Nothing>
          </section>}
          {fallback && <p className="search-price-note">{allFallback
            ? vi ? "Chưa có giá USD. Giá hiển thị bằng VND." : "USD unavailable. Prices shown in VND."
            : vi ? "Sản phẩm chưa có giá USD hiển thị giá VND." : "Products without USD prices are shown in VND."}</p>}
          {skeleton}{cards}{showMore}{credit}
        </div>
      </div>
      <RecentlyViewed locale={locale} />
    </div>;
  }

  const tilesAndStates = <>
    {bikes && items === null && !swapped && <ErrorState
      title={filters.length ? (vi ? "Không lọc được xe." : "Couldn’t filter bikes.") : (vi ? "Không tải được danh sách xe." : "Couldn’t load bikes.")}
      action={<Button variant="outline" onClick={retry}>{vi ? "Thử lại" : "Retry"}</Button>} />}
    {!bikes && items === null && !swapped && <ReloadOrHome locale={locale} />}
    {skeleton}
    {bikes && empty && (!lost || known) && <section className="catalogue-empty" aria-label={filters.length ? copy.noBikes : (vi ? "Chưa có xe để xem." : "No bikes listed yet.")}>
      <Nothing next={filters.length ? <>
        <p>{copy.filtering} {filters.map(([, label]) => label).join(" · ")}</p>
        <div className="toolbar">
          <Button onClick={clearBikes}>{copy.clear}</Button>
          <Button variant="outline" onClick={askAssistant}>{vi ? "Hỏi Tori" : "Ask Tori"}</Button>
          <Link className="link" to="/faq">{vi ? "Câu hỏi thường gặp" : "Frequently asked questions"}</Link>
        </div>
      </> : <Button render={<Link to="/riding-gear" />}>{vi ? "Xem đồ đi xe" : "Shop riding gear"}</Button>}>
        {filters.length ? copy.noBikes : (vi ? "Chưa có xe để xem." : "No bikes listed yet.")}{lost && known?.name === null && " " + copy.lostBrand(brand)}
      </Nothing>
    </section>}
    {!bikes && empty && (!lost || known) && <section className="catalogue-empty" aria-label={groupBy === "category" ? copy.noBikes : copy.empty}>
      <Nothing next={<>
        {filters.length > 0 && <p>{copy.filtering} {filters.map(([, label]) => label).join(" · ")}</p>}
        {filters.some(([name]) => name !== "q") && <p>{locale === "vi" ? "Bỏ bớt bộ lọc để thấy thêm sản phẩm." : "Remove a filter to see more products."}</p>}
        {q && <p>{copy.other}</p>}
        {active.length > 0 && <div className="toolbar justify-center">
          <Button onClick={clear}>{locale === "vi" ? "Xem tất cả" : "Show all"}</Button>
          <Button variant="outline" onClick={clear}>{copy.clear}</Button>
          <Button variant="outline" onClick={askAssistant}>{locale === "vi" ? "Hỏi trợ lý AI" : "Ask the AI assistant"}</Button>
          <Link className="link" to="/faq">{locale === "vi" ? "Câu hỏi thường gặp" : "Frequently asked questions"}</Link>
        </div>}
      </>}>
        <span role="status">{groupBy === "category" ? (filters.length ? copy.noBikes : copy.noFilters) : copy.empty}{lost && known?.name === null && " " + copy.lostBrand(brand)}</span>
      </Nothing>
    </section>}
    {cards}{showMore}{credit}
    {items !== undefined && children}
    <RecentlyViewed locale={locale} />
  </>;

  if (bikes) {
    const types = <div className="bike-types" role="group" aria-label={copy.kind}>
      {allButton}
      {present.map(({ key, name }) => <Button key={key} variant="outline" aria-pressed={key === group} onClick={() => pickGroup(key === group ? "" : key)}>{name}</Button>)}
    </div>;
    const fields = (where: "wide" | "sheet") => <>
      {sizeGroup(vi ? "Cỡ khung" : "Frame size", sizes.filter(({ values }) => values.every(isFrameSize)))}
      {bikes.fit}
      {sizeGroup(vi ? "Độ cao tay lái" : "Handlebar height", sizes.filter(({ values }) => values.every(isHandlebar)))}
      {sizeGroup(vi ? "Cỡ khác" : "Other sizes", sizes.filter(({ values }) => values.some((value) => !isFrameSize(value) && !isHandlebar(value))))}
      {priceFields(where)}
      <div className="bike-availability">{stockFilter}{storeButtons}</div>
      {selectFilters}
    </>;
    const filterTitle = vi ? "Lọc xe đạp" : "Filter bikes";
    return <div className="bikes-catalogue">
      <div className="bikes-title"><PageHeader title={title} /></div>
      <div className="bike-categories">{types}{bikes.preOwned}</div>
      <div className="bike-count" id="bike-results" tabIndex={-1} ref={bikeCount}>
        <p role="status">{swapped || items === null ? "" : items === undefined
          ? (filters.length ? (vi ? "Đang lọc…" : "Filtering…") : (vi ? "Đang tải xe…" : "Loading bikes…"))
          : count(items.length, items)}</p>
        {fallback && <p>{vi ? "Chưa có giá USD. Giá hiển thị bằng VND." : "USD unavailable. Prices shown in VND."}</p>}
      </div>
      {/* Stays mounted when a turned phone gets the wide layout: an open sheet must close by itself and hand on the focus. */}
      <div className="bike-filter-trigger" hidden={!phoneFilters}>
        <Sheet>
          <SheetTrigger render={<Button variant="outline" onPointerDown={() => void loadSlider().catch(() => {})} />}>{copy.filters}{filters.length > 0 && " (" + filters.length + ")"}</SheetTrigger>
          <SheetContent side="bottom" className="bike-filter-sheet">
            <SheetHeader>
              <SheetTitle>{filterTitle}</SheetTitle>
              <SheetClose render={<Button variant="ghost" />}>{vi ? "Đóng" : "Close"}</SheetClose>
            </SheetHeader>
            <div className="bike-filter-fields">{types}{fields("sheet")}</div>
            <SheetFooter>
              <Button variant="outline" onClick={() => { if (active.length) clear(); }} aria-disabled={!active.length}>{copy.clear}</Button>
              <SheetClose render={<Button />}>{items
                ? (vi ? "Xem " + items.length + " xe" : show + " (" + items.length + ")")
                : show}</SheetClose>
            </SheetFooter>
          </SheetContent>
        </Sheet>
      </div>
      {!phoneFilters && <aside className="bike-filter-rail" aria-label={filterTitle}>
        <div className="bike-filter-head">
          <h2>{copy.filters}</h2>
          <Button variant="ghost" onClick={clearBikes} disabled={!active.length}>{copy.clear}</Button>
        </div>
        <div className="bike-filter-fields">{fields("wide")}</div>
        <a className="link" href="#bike-results">{vi ? "Xem kết quả" : "View results"}</a>
      </aside>}
      <div className="bike-sort">{sortFilter}</div>
      {active.length > 0 && <div className="bike-filter-chips">
        {active.map(([name, label]) => <Button variant="outline" key={name} className="filter-chip" aria-label={copy.drop + ": " + label} onClick={() => {
          bikeCount.current?.focus({ preventScroll: true });
          set({ [name]: "", ...(name === groupBy ? { size: "" } : {}) });
        }}>{label} <span aria-hidden="true">×</span></Button>)}
        {phoneFilters && !empty && <Button variant="ghost" onClick={clearBikes}>{copy.clear}</Button>}
      </div>}
      <div className="bike-results">{tilesAndStates}</div>
    </div>;
  }
  return <>
    <WheelTop label={copy.hint} items={present.map(({ key, name, cutout }) => ({ key, label: name, cutout, pressed: key === group, choose: () => pickGroup(key === group ? "" : key) }))}>
      <h1>{title}</h1>
      <p>{copy.hint}</p>
    </WheelTop>
    <div className="list-filters">
      <div className="list-filters-wide" data-loading={!all || !stores ? "" : undefined}>
        <div className="catalogue-filter-primary">
          {allButton}
          {priceFields("wide")}
          {stockFilter}
        </div>
        <div className="catalogue-filter-choices">
          {/* A type without a cut-out has no place on the wheel. */}
          {present.filter(({ cutout }) => !cutout).map(({ key, name }) => <Button variant="outline" key={key} aria-pressed={key === group} onClick={() => pickGroup(key === group ? "" : key)}>{name}</Button>)}
          {storeButtons}
          {sizeButtons}
        </div>
        <div className="catalogue-filter-selects">{selectFilters}{sortFilter}</div>
      </div>
      <div className="list-filters-phone">
        <Sheet>
          <SheetTrigger render={<Button variant="outline" onPointerDown={() => void loadSlider().catch(() => {})} />}>{copy.filters}{active.length > 0 && ` (${active.length})`}</SheetTrigger>
          <SheetContent side="bottom" className="catalogue-filter-sheet">
            <SheetHeader><SheetTitle>{copy.filters}</SheetTitle></SheetHeader>
            <div className="toolbar" role="group" aria-label={copy.kind}>
              {allButton}
              {present.map(({ key, name }) => <Button variant="outline" key={key} aria-pressed={key === group} onClick={() => pickGroup(key)}>{name}</Button>)}
            </div>
            {sizeButtons}
            {priceFields("sheet")}
            {stockFilter}
            {storeButtons}
            {selectFilters}
            {sortFilter}
            <SheetFooter>
              {active.length > 0 && <Button variant="outline" onClick={clear}>{copy.clear}</Button>}
              <SheetClose render={<Button variant="outline" />}>{show}{items && ` (${items.length})`}</SheetClose>
            </SheetFooter>
          </SheetContent>
        </Sheet>
      </div>
      {/* A section, so that the focus stays here when a pressed filter goes away. */}
      <section className="list-state">
        <p role="status">{swapped ? "" : items === undefined ? copy.loading : items === null ? copy.error : items.length ? count(items.length, items) : ""}</p>
        {chips}
        {active.length > 0 && !empty && <Button variant="ghost" className="filter-clear" onClick={clear}>{copy.clear}</Button>}
      </section>
    </div>
    {tilesAndStates}
  </>;
}
