import { Suspense, useEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { Link } from "react-router";
import { countView, priceText, shopRequest } from "./api";
import type { BikeDetail, Display, Locale } from "./api";
import { BrandLogo } from "./brand-logo";
import { mainFacts, namedSpecs, sameSizeName, sizeTable } from "./bike-facts";
import { AddToCart, DepositRule, PickupOnly } from "./cart";
import { bikeCutout, cutoutFile, cutouts, finishCutout } from "./cutouts";
import type { BikeCutout, Cutout } from "./cutouts";
import { useBox, useReducedMotion } from "./hooks/use-viewport";
import type { Zone } from "./delivery-estimate";
import { extraPart, lazyPage, PartBoundary } from "./lazy-page";
import { ProductHeart } from "./product-heart";
import { ProductShare } from "./product-share";
import { RateCredit } from "./rate-credit";
import type { TyreHandle } from "./tyre";
import { Bars } from "./states";
import { Skeleton } from "./components/ui/skeleton";
import { storeName, type Store } from "./use-stores";
import { finishName, choiceName, chooseVariant, isRealSize, pairedVariant, sizeName, variantChoices } from "./variant-choices";
import "./product.css";

const StockAlert = extraPart(async () => (await import("./stock-alert")).StockAlert);
const ProductDelivery = lazyPage(async () => (await import("./delivery-estimate")).ProductDelivery);

type Variant = BikeDetail["variants"][number];

const knob = 7; // how far the tyre's knobs stand out of its radius

/** Where a bike stands with both tyres on a tyre whose top touches the bottom of the photo's box. */
export function standOn(cutout: BikeCutout, width: number, radius: number): CSSProperties {
  const height = width * cutout.h / cutout.w;
  const half = (cutout.front - cutout.rear) / 2 * width;
  const sag = radius + knob - Math.sqrt((radius + knob) ** 2 - half ** 2);
  return { width, height, left: `calc(50% - ${(cutout.rear + cutout.front) / 2 * width}px)`, bottom: knob - sag - (1 - cutout.ground) * height };
}

/** Turns the tyre to `degrees`, rolling there unless the visitor asked for less motion. */
export function useRoll(degrees: number) {
  const tyre = useRef<TyreHandle>(null);
  // It rolls in on arrival, together with what stands on it.
  const now = useRef(degrees + 13);
  const still = useReducedMotion();
  useEffect(() => {
    const from = now.current;
    let frame = 0;
    let start: number | undefined;
    const step = (time: number) => {
      start ??= time;
      const left = still ? 0 : 1 - Math.min(1, (time - start) / 800);
      now.current = degrees + (from - degrees) * left ** 3;
      tyre.current?.turn(now.current);
      if (left) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [degrees, still]);
  return tyre;
}

/** What a visitor sees first: something in stock, in a colour that has a photo. */
export function firstVariant({ slug, variants }: BikeDetail): Variant | undefined {
  const inStock = variants.filter(({ available }) => available > 0);
  return inStock.find(({ finish }) => finish && finishCutout(slug, finish)) ?? inStock[0] ?? variants[0];
}

type PickupEstimate = { store_id: number; available: number; starts_at: string | null; transfer_days: [number, number] | null };
type Nearby = { pickup?: (PickupEstimate & { name: string })[]; zones?: Zone[]; stockedStores?: number[] };

/** Stock and pickup times per store, and the areas the shop delivers to. Every part may be missing; none is guessed. */
function useNearby(sku: string | undefined, locale: Locale) {
  const [nearby, setNearby] = useState<{ key: string } & Nearby>();
  const key = `${sku}:${locale}`;
  useEffect(() => {
    if (!sku) return;
    let active = true;
    const orNothing = <T,>(work: Promise<T>) => work.catch(() => undefined);
    void Promise.all([
      orNothing(shopRequest<Store[]>("/stores")),
      orNothing(shopRequest<PickupEstimate[]>(`/pickup-estimate/${encodeURIComponent(sku)}?${new URLSearchParams({ locale })}`)),
      orNothing(shopRequest<Zone[]>("/zones")),
    ]).then(([stores, estimates, zones]) => {
      const pickup = stores && estimates?.flatMap((estimate) => {
        const store = stores.find(({ id }) => id === estimate.store_id);
        return store ? [{ ...estimate, name: storeName(store, locale) }] : [];
      });
      const stockedStores = estimates?.filter(({ available }) => available > 0).map(({ store_id }) => store_id);
      if (active) setNearby({ key, pickup, zones, stockedStores });
    });
    return () => { active = false; };
  }, [key, sku, locale]);
  return nearby?.key === key ? nearby : undefined;
}

const fitCharts: Record<string, string> = { "giant-defy-advanced-2": "road", "giant-escape-disc-2": "city", "giant-talon-1": "mountain" };

type SizeRange = { size: string; min_cm: number; max_cm: number };

/** The height range per size: prefers saved admin rules, falls back to the reference chart. */
function useSizeRanges(slug: string, gear: boolean) {
  const [ranges, setRanges] = useState<SizeRange[]>([]);
  useEffect(() => {
    let active = true;
    setRanges([]);
    if (gear) return () => { active = false; };
    const fallback = () => {
      const model = fitCharts[slug];
      if (!model) return;
      void shopRequest<{ chart: { ranges: SizeRange[] } }>(`/fit?model=${model}&height_cm=170`)
        .then(({ chart }) => { if (active) setRanges(chart.ranges); }, () => {});
    };
    void shopRequest<SizeRange[]>(`/bikes/${encodeURIComponent(slug)}/size-rules`)
      .then((rows) => {
        if (!active) return;
        if (rows.length) setRanges(rows);
        else fallback();
      }, fallback);
    return () => { active = false; };
  }, [slug, gear]);
  return (size: string) => ranges.find((range) => sameSizeName(range.size, size));
}

function Swatch({ slug, finish }: { slug: string; finish: string }) {
  const key = finishCutout(slug, finish);
  if (!key) return null;
  const bike = bikeCutout(key);
  return <span className="swatch" data-bike={!!bike || undefined} aria-hidden="true" style={{ backgroundImage: `url("${cutoutFile(key, bike ? 280 : undefined)}")` }} />;
}

/** The gallery and the choices for one purchase. */
export function ProductStage({ product, variant, choose, gear = false, worn = false, shown, back, extra, photos, locale, currency }: Display & {
  product: BikeDetail; variant?: Variant; choose: (sku: string) => void; gear?: boolean;
  /** Clothes: the workshop has nothing to fit. */
  worn?: boolean;
  /** The colour on the photo, when it is known. */
  shown?: string; back: ReactNode; extra?: ReactNode; photos: (stand: (cutout: Cutout) => CSSProperties) => ReactNode;
}) {
  const vi = locale === "vi";
  const { recall } = product;
  const photo = useRef<HTMLDivElement>(null);
  const { width } = useBox(photo);
  const [moved, setMoved] = useState("");
  const unpriced = variant?.price_vnd === null;
  const nearby = useNearby(unpriced ? undefined : variant?.sku, locale);
  const range = useSizeRanges(product.slug, gear);
  useEffect(() => countView(product.slug), [product.slug]);

  const choices = variantChoices(product.variants);
  const sizes = choices.find(({ key }) => key === "size");
  // Colours with a photo come first.
  const others = choices.filter(({ key }) => key !== "size").map(({ key, values }) => ({
    key, values: key === "finish" ? values.toSorted((a, b) => Number(!finishCutout(product.slug, a)) - Number(!finishCutout(product.slug, b))) : values,
  }));
  const size = variant?.options.size;
  const finish = variant?.options.finish;
  const optionLabel = (key: string, value: string) =>
    key === "size" ? sizeName(value, locale) : key === "finish" ? finishName(value, locale) : value;
  function stand(cutout: Cutout): CSSProperties {
    const widthInFrame = Math.min(width * .88, Math.max(0, width * .58 - 52) * cutout.w / cutout.h);
    return { width: widthInFrame, height: widthInFrame * cutout.h / cutout.w, left: `calc(50% - ${widthInFrame / 2}px)`, bottom: "4%" };
  }

  function pick(key: string, value: string) {
    if (!variant) return;
    const next = chooseVariant(product.variants, variant, key, value);
    const lost = Object.keys(variant.options).find((name) => name !== key && next.options[name] !== variant.options[name]);
    setMoved(!lost ? "" : vi
      ? `${optionLabel(key, value)} không có ${choiceName(lost, [variant.options[lost]], locale).toLowerCase()} ${optionLabel(lost, variant.options[lost])}. Đang chọn ${optionLabel(lost, next.options[lost])}.`
      : `${value} is not made in ${sizeName(variant.options[lost], locale)}. ${sizeName(next.options[lost], locale)} is chosen.`);
    choose(next.sku);
  }

  function option(key: string, value: string) {
    const pair = variant && (key === "finish" ? product.variants.find(({ options }) => options.finish === value) : pairedVariant(product.variants, variant, key, value));
    const state = !pair ? "none" : key === "size" && pair.available < 1 ? "out" : undefined;
    const note = state === "none" ? (vi ? ", không có" : ", not made") : state === "out" ? (vi ? ", tạm hết" : ", out of stock") : "";
    const label = optionLabel(key, value);
    return { state, note, label, input: <input type="radio" name={`product-${key}`} value={value} aria-label={`${label}${note}`} checked={variant?.options[key] === value} disabled={state === "none"} onChange={() => pick(key, value)} /> };
  }

  const missing = variant && sizes ? sizes.values.filter((value) => !pairedVariant(product.variants, variant, "size", value)) : [];
  const height = size && range(size);
  const soon = nearby?.pickup?.flatMap(({ starts_at, name }) => starts_at ? [{ starts_at, name }] : [])
    .sort((first, second) => Date.parse(first.starts_at) - Date.parse(second.starts_at))[0];
  const transfer = nearby?.pickup?.find(({ transfer_days }) => transfer_days)?.transfer_days;
  const day = (value: string) => new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { weekday: "short", day: "numeric", month: vi ? "numeric" : "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
  const stock = variant && <Link className="stock-link" to={`/stores?${new URLSearchParams({ sku: variant.sku })}`}>{vi ? "Xem tồn kho theo cửa hàng" : "Check stock by store"}</Link>;
  const vndFallback = currency === "USD" && variant?.price_vnd != null && variant.price_usd_minor === null;
  const fit = fitCharts[product.slug];
  const deliveryLoading = <span role="status">{vi ? "Đang tính phí giao hàng…" : "Estimating delivery…"}</span>;
  const restriction = variant?.purchasable && ((variant.price_vnd ?? 0) > product.card_limit_vnd
    ? <DepositRule locale={locale} limit={product.card_limit_vnd} />
    : variant.pickup_only && <PickupOnly locale={locale} />);
  return <div className="product-top" data-gear={gear || undefined}>
    <div className="product-back">
      {back}
      <div className="product-utilities">
        <ProductHeart slug={product.slug} name={product.name} locale={locale} />
        <ProductShare key={`${product.slug}:${variant?.sku ?? ""}`} slug={product.slug} gear={gear} sku={variant?.sku} locale={locale} />
      </div>
    </div>
    <div className="product-head">
      <h1>{product.name}</h1>
      {variant && <p className="price" data-none={unpriced || undefined}>{priceText(variant.price_vnd, variant.price_usd_minor, product.provenance.price?.converted, { locale, currency: vndFallback ? "VND" : currency })}{vndFallback && " VND"}</p>}
      {vndFallback ? <small>{vi ? "Chưa có giá USD. Giá hiển thị bằng VND." : "USD unavailable. Prices shown in VND."}</small>
        : variant && currency === "USD" && <RateCredit locale={locale} rate={product.usd_rate} />}
    </div>
    <div className="product-photo" ref={photo}>{photos(stand)}</div>
    <div className="product-deal">
      {gear && <div className="gear-summary">
        {product.description && <p>{product.description}</p>}
        <dl>{gearHighlights(product, locale).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
      </div>}
      {others.map(({ key, values }) => <fieldset className="finishes" key={key} data-colours={key === "finish" || undefined} data-many={values.length > 6 || undefined}>
        <legend>{choiceName(key, values, locale)}: <b>{variant && optionLabel(key, variant.options[key] ?? "")}</b></legend>
        {values.length > 1 && values.map((value) => {
          const { note, label, input } = option(key, value);
          return <label key={value} title={label}>{input}{key === "finish" && <Swatch slug={product.slug} finish={value} />}<span>{label}{note}</span></label>;
        })}
      </fieldset>)}
      {finish && shown && shown !== finish && <p className="photo-note">{vi ? `Ảnh đang hiện màu ${finishName(shown, locale)}. Chưa có ảnh màu ${finishName(finish, locale)}.` : `The photo shows ${shown}. There is no photo of ${finish} yet.`}</p>}
      {!!sizes && sizes.values.length > 1 && <fieldset className="finishes product-sizes">
        <legend>{choiceName("size", sizes.values, locale)}</legend>
        {sizes.values.map((value) => {
          const { state, label, input } = option("size", value);
          return <label key={value} data-state={state}>{input}<span>{label}</span></label>;
        })}
      </fieldset>}
        <p className="size-hint" aria-live="polite">
          {moved || (height ? (vi ? `Cỡ ${sizeName(size, locale)}: cao ${height.min_cm} đến ${height.max_cm} cm.` : `Size ${sizeName(size, locale)}: ${height.min_cm} to ${height.max_cm} cm tall.`)
            : !sizes ? null
            : sizes.values.length > 1 || isRealSize(sizes.values[0]) ? `${choiceName("size", sizes.values, locale)} ${sizeName(size ?? sizes.values[0], locale)}.`
            : vi ? "Một cỡ." : "One size.")}
          {!!missing.length && !moved && ` ${vi ? `Màu ${finishName(finish ?? "", locale)} không có cỡ` : `${finish} is not made in`} ${missing.map((value) => sizeName(value, locale)).join(", ")}.`}
          {fit && sizes && sizes.values.length > 1 && <>{" "}<Link to={`/fit?${new URLSearchParams({ model: fit, ...(variant ? { sku: variant.sku } : {}) })}`}>{vi ? "Tìm cỡ" : "Find my size"}</Link></>}
        </p>
        {variant ? !unpriced && <div className="near">
          <p role="status">{variant.available < 1 ? (vi ? "Hết hàng" : "Out of stock") : vi ? `Còn ${variant.available} ${gear ? "sản phẩm" : "xe"}` : `${variant.available} in stock`}</p>
          {nearby?.pickup?.map(({ store_id, name, available }) => <span key={store_id} data-in={available > 0}>{name} {available ? (vi ? `còn ${available}` : available) : (vi ? "tạm hết" : "none")}</span>)}
        </div> : <p role="status">{vi ? "Chưa có phiên bản để chọn." : "No options available."}</p>}
        {recall && <section className="recall" aria-label={recall.title}>
          <strong>{recall.title}</strong>
          <p>{recall.text}</p>
          <a href={recall.inquiry}>{recall.check}</a> · <a href={recall.source}>{vi ? "Thông báo CPSC 27-126" : "CPSC notice 27-126"}</a>
        </section>}
      {restriction && <div className="product-restriction">{restriction}</div>}
      {variant?.purchasable && !unpriced && <div className="product-buy"><AddToCart key={variant.sku} sku={variant.sku} locale={locale} loose={gear && !worn} showMark={!gear} /></div>}
      {variant && !unpriced && variant.available < 1 && <StockAlert key={variant.sku} sku={variant.sku} locale={locale} />}
      {unpriced && <>
        <p>{vi ? "Chưa có giá xác minh nên chưa thể đặt mua." : "Ordering is unavailable until the price is verified."}</p>
        <Link className="button inverse" to="/support">{vi ? "Hỏi cửa hàng về giá" : "Ask the shop for a price"}</Link>
      </>}
      {extra}
      <div className="product-maker"><BrandLogo brand={product.brand !== undefined ? product.brand : product.provenance.brand} name={product.name} /></div>
    </div>
    {variant && !unpriced && <div className="product-fulfilment">
      {variant.purchasable ? <ul className="promises">
          <li><b>{vi ? "Nhận tại cửa hàng" : "Store pickup"}</b>{" "}
            {soon ? (vi ? `dự kiến sớm nhất ${day(soon.starts_at)}, ${soon.name}` : `estimated from ${day(soon.starts_at)}, ${soon.name}`)
              : nearby?.pickup && !transfer ? (vi ? "chưa có giờ trống cho món này" : "no open time for this item yet") : null}{" "}
            {transfer && (vi ? `Chuyển hàng giữa các cửa hàng dự kiến ${transfer[0]}–${transfer[1]} ngày; chọn giờ sau khi hàng đến.` : `Estimated store transfer: ${transfer[0]}–${transfer[1]} days; choose a time after arrival.`)}{" "}{stock}</li>
          {!restriction && <li><b>{vi ? "Giao tận nơi" : "Delivery"}</b>{" "}
            {nearby ? <PartBoundary message={vi ? "Chưa tính được phí giao hàng." : "Couldn’t estimate delivery."}><Suspense fallback={deliveryLoading}><ProductDelivery retry variant={variant} limit={product.card_limit_vnd} zones={nearby.zones ?? []} stockedStores={nearby.stockedStores} locale={locale} currency={currency} /></Suspense></PartBoundary> : deliveryLoading}</li>}
          <li><b>{vi ? "Trả góp tại cửa hàng" : "Pay in instalments at the store"}</b>{vi
            ? "Bạn thu xếp trả góp trực tiếp tại cửa hàng. Trang web này là đồ án môn học của sinh viên và không hỗ trợ trả góp trực tuyến."
            : "Instalments are arranged in person at the store. This website is a student project and does not offer online instalments."}</li>
          {/* The terms stand here because /support asks for a sign-in; link the public policy page when it exists. */}
          <li><b>{vi ? "Đổi ý" : "Changed your mind"}</b> {vi ? "trả hàng trong 7 ngày sau ngày nhận, trừ món xưởng đã lắp theo yêu cầu" : "return it within 7 days of receipt, except items the workshop fitted for you"}</li>
        </ul> : stock}
    </div>}
  </div>;
}

function gearHighlights(product: BikeDetail, locale: Locale) {
  const specs = product.specs ?? {};
  return mainFacts({ connectivity: specs.connectivity, battery: specs.battery, battery_life_hours_max: specs.battery_life_hours_max }, true, locale);
}

/** Product details, with the usual parts first and every maker specification on request. */
export function ProductFacts({ product, size, estimatedWeight, gear = false, locale }: { product: BikeDetail; size?: string | null; estimatedWeight?: Variant["estimated_weight"]; gear?: boolean; locale: Locale }) {
  const vi = locale === "vi";
  const specs = product.specs ?? {};
  const lifted = new Set(gear ? gearHighlights(product, locale).map(([name]) => name) : []);
  const facts = mainFacts(specs, gear, locale).filter(([name]) => !lifted.has(name));
  const all = gear ? [] : [...namedSpecs(specs, locale)];
  const notes = gear ? [] : [
    { note: product.box_contents, title: vi ? "Trong hộp có gì" : "Box contents" },
    { note: product.assembly, title: vi ? "Lắp ráp" : "Assembly" },
  ];
  const hasSpecs = (!gear && product.description) || facts.length || estimatedWeight || notes.some(({ note }) => note);
  return <>
    {!!hasSpecs && <details className="product-facts product-disclosure">
      <summary><h2 id="facts-heading">{gear ? (vi ? "Thông tin." : "Details.") : (vi ? "Bên trong chiếc xe." : "Inside the bike.")}</h2></summary>
      <div>
      {!gear && product.description && <p>{product.description}</p>}
      {notes.map(({ note, title }) => note && <section key={title}>
        <h3>{title}</h3>
        <p className="maker-note">{note.text}</p>
        <a className="link" href={note.source_url} target="_blank" rel="noopener noreferrer">{vi ? "Nguồn của hãng" : "Maker’s source"}</a>{" · "}
        <time dateTime={note.accessed_on}>{new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" }).format(new Date(note.accessed_on))}</time>
      </section>)}
      {(facts.length > 0 || estimatedWeight) && <dl>
        {estimatedWeight && <div>
          <dt>{vi ? "Cân nặng ước tính" : "Estimated weight"}</dt>
          <dd>{estimatedWeight.grams.toLocaleString(locale)} g · {vi ? "Dựa trên" : "Based on"}{" "}
            <a className="link" href={estimatedWeight.source_url}>{estimatedWeight.source_name}</a>
          </dd>
        </div>}
        {facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
      </dl>}
      {all.length > facts.length && <details>
        <summary>{vi ? `Mọi thông số của hãng (${all.length})` : `Every specification from the maker (${all.length})`}</summary>
        <dl>{all.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
      </details>}
      </div>
    </details>}
    <SizeTable product={product} size={size} locale={locale} />
  </>;
}

/** The maker's measurements of each size, with the chosen size marked. */
function SizeTable({ product, size, locale }: { product: BikeDetail; size?: string | null; locale: Locale }) {
  const vi = locale === "vi";
  const table = sizeTable(product.provenance, locale);
  if (!table) return null;
  const { sizes, rows, source } = table;
  const several = sizes.length > 1;
  const chosen = (index: number) => several && !!size && sameSizeName(sizes[index], size);
  const title = sizes.length ? (vi ? "Bảng kích thước" : "Size table") : (vi ? "Kích thước" : "Dimensions");
  return <details className="product-facts product-disclosure size-table">
    <summary><h2 id="size-table">{title}</h2></summary>
    {several && <p id="size-scroll-hint">{vi ? "Cuộn ngang để xem các cỡ khác." : "Scroll sideways to see more sizes."}</p>}
    <div className="size-scroll" tabIndex={0} role="region" aria-labelledby="size-table" aria-describedby={several ? "size-scroll-hint" : undefined}>
      <table>
        {several && <thead><tr><th scope="col">{vi ? "Cỡ" : "Size"}</th>{sizes.map((name, index) => <th scope="col" key={name} data-chosen={chosen(index) || undefined}>{sizeName(name, locale)}{chosen(index) && <small>{vi ? "đang chọn" : "chosen"}</small>}</th>)}</tr></thead>}
        <tbody>{rows.map(([name, values]) => <tr key={name}><th scope="row">{name}</th>{values.map((value, index) => <td key={index} data-chosen={chosen(index) || undefined}>{value.split(" | ").map((entry, position) => {
          const units = entry.split(" / ");
          return units.length === 2 && units[0].endsWith(" mm") && units[1].endsWith(" in")
            ? <span className="size-units" key={position}><span>{units[0]}</span><span>{vi ? units[1].replace(".", ",") : units[1].replace(/ in$/, " inch")}</span></span>
            : <span className="size-units" key={position}>{entry}</span>;
        })}</td>)}</tr>)}</tbody>
      </table>
    </div>
    {source && <a className="link" href={source} target="_blank" rel="noopener noreferrer">{vi ? "Nguồn số đo" : "Source of the measurements"}: {new URL(source).hostname.replace(/^www\./, "")} ↗</a>}
  </details>;
}

export function DetailShape({ locale, bike = false }: { locale: Locale; bike?: boolean }) {
  const vi = locale === "vi";
  const label = bike ? (vi ? "Đang tải xe…" : "Loading bike…") : (vi ? "Đang tải sản phẩm…" : "Loading product…");
  return <div className="product">
    <div className="product-top">
      {bike && <div className="product-back"><Link className="back-link" to="/bikes">← {vi ? "Quay lại danh sách xe" : "Back to bikes"}</Link></div>}
      <div className="product-head"><div role="status"><h1>{label}</h1></div><div aria-hidden="true"><Bars widths={[68, 32]} /></div></div>
      <div className="product-photo" aria-hidden="true"><Skeleton className="detail-placeholder" /></div>
      <div className="product-deal" aria-hidden="true"><Bars widths={[45, 75, 30]} /></div>
    </div>
  </div>;
}
