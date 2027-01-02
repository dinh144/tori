import { useEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { Link } from "react-router";
import { countView, priceText, shopRequest } from "./api";
import type { BikeDetail, Display, Locale } from "./api";
import { BrandLogo } from "./brand-logo";
import { mainFacts, namedSpecs, sameSizeName, sizeTable } from "./bike-facts";
import { AddToCart, DepositRule, PickupOnly } from "./cart";
import { bikeCutout, cutoutFile, cutouts, finishCutout } from "./cutouts";
import type { BikeCutout, Cutout } from "./cutouts";
import { useBox, useReducedMotion } from "./home";
import type { Zone } from "./delivery-estimate";
import { extraPart } from "./lazy-page";
import { ProductHeart } from "./product-heart";
import { ProductShare } from "./product-share";
import { RateCredit } from "./rate-credit";
import { Tyre, type TyreHandle } from "./tyre";
import { storeName, type Store } from "./use-stores";
import { finishName, choiceName, chooseVariant, isRealSize, pairedVariant, sizeName, variantChoices } from "./variant-choices";
import "./product.css";

const StockAlert = extraPart(async () => (await import("./stock-alert")).StockAlert);
const ProductDelivery = extraPart(async () => (await import("./delivery-estimate")).ProductDelivery);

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

// A low, wide screen gets a smaller photo, so that size and price stay above the pinned buy button.
const photoHeight = (width: number) => Math.min(400, Math.max(240, Math.min(width * .62, innerHeight * .34)));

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

/** A product on the wheel: name and colour beside it, its sizes on the rim, price and basket below. */
export function ProductStage({ product, variant, choose, gear = false, worn = false, shown, back, extra, photos, locale, currency }: Display & {
  product: BikeDetail; variant?: Variant; choose: (sku: string) => void; gear?: boolean;
  /** Clothes: the workshop has nothing to fit. */
  worn?: boolean;
  /** The colour on the photo, when it is known. */
  shown?: string; back: ReactNode; extra?: ReactNode; photos: (stand: (cutout: Cutout) => CSSProperties) => ReactNode;
}) {
  const vi = locale === "vi";
  const { recall } = product;
  const stage = useRef<HTMLDivElement>(null);
  const photo = useRef<HTMLDivElement>(null);
  const { width } = useBox(stage);
  const { height: crest } = useBox(photo);
  const [moved, setMoved] = useState("");
  const unpriced = variant?.price_vnd === null;
  const nearby = useNearby(unpriced ? undefined : variant?.sku, locale);
  const range = useSizeRanges(product.slug, gear);
  useEffect(() => countView(product.slug), [product.slug]);

  const narrow = width <= 1100;
  const radius = narrow ? Math.max(520, width * 1.2) : Math.max(1100, width * .9);
  const band = width <= 760 ? 78 : 84;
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
  const labels = sizes?.values.map((value) => sizeName(value, locale)) ?? [];
  const chip = Math.max(53, ...labels.map((label) => 26 + label.length * 11));
  const wrapSizes = labels.length * (chip + 8) > width - 16;
  const step = Math.min(chip + 14, (width - 16) / Math.max(1, labels.length)) / (radius - band / 2) * 180 / Math.PI;
  const tyre = useRoll(-Math.max(0, sizes?.values.indexOf(size ?? "") ?? 0) * step);

  function stand(cutout: Cutout): CSSProperties {
    const { ground, rear, front } = cutout;
    const room = (narrow ? photoHeight(width) : Math.max(120, crest)) - 12;
    if (ground && rear && front) {
      const tall = cutout.h / cutout.w > .7;
      const w = narrow ? Math.min(width * (tall ? .78 : .94), 620, width > 700 ? room / (cutout.h / cutout.w * ground) : Infinity) : Math.min(width * .54, room / (cutout.h / cutout.w * ground));
      return standOn({ ...cutout, ground, rear, front }, w, radius);
    }
    const h = Math.min(room - 14, cutout.h * 1.15, width * (narrow ? .8 : .4) * cutout.h / cutout.w);
    const w = h * cutout.w / cutout.h;
    return { width: w, height: h, left: `calc(50% - ${w / 2}px)`, bottom: 16 };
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
  return <div className="product-top" ref={stage}>
    <div className="product-head">
      {back}
      <div className="product-brand">
        <BrandLogo brand={product.brand !== undefined ? product.brand : product.provenance.brand} name={product.name} />
        <ProductHeart slug={product.slug} name={product.name} locale={locale} />
      </div>
      <h1>{product.name}</h1>
      <ProductShare key={`${product.slug}:${variant?.sku ?? ""}`} slug={product.slug} gear={gear} sku={variant?.sku} locale={locale} />
      {others.map(({ key, values }) => <fieldset className="finishes" key={key} data-many={values.length > 6 || undefined}>
        <legend>{choiceName(key, values, locale)}: <b>{variant && optionLabel(key, variant.options[key] ?? "")}</b></legend>
        {values.length > 1 && values.map((value) => {
          const { note, label, input } = option(key, value);
          return <label key={value} title={label}>{input}{key === "finish" && <Swatch slug={product.slug} finish={value} />}<span>{label}{note}</span></label>;
        })}
      </fieldset>)}
      {finish && shown && shown !== finish && <p className="photo-note">{vi ? `Ảnh đang hiện màu ${finishName(shown, locale)}. Chưa có ảnh màu ${finishName(finish, locale)}.` : `The photo shows ${shown}. There is no photo of ${finish} yet.`}</p>}
      {extra}
    </div>
    <div className="product-wheel" style={{ "--crest": `${crest}px` } as CSSProperties}>
      <Tyre ref={tyre} className="product-tyre" radius={radius} crest={crest} band={band} spokes />
      <div className="product-photo" ref={photo} style={{ "--photo": `${photoHeight(width)}px` } as CSSProperties}>{photos(stand)}</div>
      {!!sizes && sizes.values.length > 1 && <fieldset className="rim-sizes" data-wrap={wrapSizes || undefined} style={wrapSizes ? undefined : { top: crest + radius }}>
        <legend className="sr-only">{choiceName("size", sizes.values, locale)}</legend>
        {sizes.values.map((value, index) => {
          const { state, input } = option("size", value);
          return <label key={value} data-state={state} style={wrapSizes ? undefined : { width: Math.min(chip, step / 180 * Math.PI * (radius - band / 2) - 2), transform: `rotate(${(index - (labels.length - 1) / 2) * step}deg) translateY(${band / 2 - radius}px) translate(-50%, -50%)` }}>
            {input}<span>{labels[index]}</span>
          </label>;
        })}
      </fieldset>}
      <div className="product-deal on-wheel" style={{ paddingTop: (sizes && sizes.values.length > 1 && wrapSizes ? 0 : band) + (narrow ? 14 : 26) }}>
        <p className="size-hint" aria-live="polite">
          {moved || (height ? (vi ? `Cỡ ${sizeName(size, locale)}: cao ${height.min_cm} đến ${height.max_cm} cm.` : `Size ${sizeName(size, locale)}: ${height.min_cm} to ${height.max_cm} cm tall.`)
            : !sizes ? null
            : sizes.values.length > 1 || isRealSize(sizes.values[0]) ? `${choiceName("size", sizes.values, locale)} ${sizeName(size ?? sizes.values[0], locale)}.`
            : vi ? "Một cỡ." : "One size.")}
          {!!missing.length && !moved && ` ${vi ? `Màu ${finishName(finish ?? "", locale)} không có cỡ` : `${finish} is not made in`} ${missing.map((value) => sizeName(value, locale)).join(", ")}.`}
          {fitCharts[product.slug] && sizes && sizes.values.length > 1 && <>{" "}<Link to={`/fit?${new URLSearchParams({ model: fitCharts[product.slug], ...(variant ? { sku: variant.sku } : {}) })}`}>{vi ? "Tìm cỡ" : "Find my size"}</Link></>}
        </p>
        {variant ? <>
          <div className="deal-row">
            <p className="price" data-none={(currency === "VND" ? variant.price_vnd : variant.price_usd_minor) === null || undefined}>{priceText(variant.price_vnd, variant.price_usd_minor, product.provenance.price?.converted, { locale, currency })}</p>
            {!unpriced && <div className="near">
              <p role="status">{variant.available < 1 ? (vi ? "Hết hàng" : "Out of stock") : vi ? `Còn ${variant.available} ${gear ? "sản phẩm" : "xe"}` : `${variant.available} in stock`}</p>
              {nearby?.pickup?.map(({ store_id, name, available }) => <span key={store_id} data-in={available > 0}>{name} {available ? (vi ? `còn ${available}` : available) : (vi ? "tạm hết" : "none")}</span>)}
            </div>}
          </div>
          {currency === "USD" && <RateCredit locale={locale} rate={product.usd_rate} />}
        </> : <p role="status">{vi ? "Chưa có phiên bản để chọn." : "No options available."}</p>}
        {recall && <section className="recall" aria-label={recall.title}>
          <strong>{recall.title}</strong>
          <p>{recall.text}</p>
          <a href={recall.inquiry}>{recall.check}</a> · <a href={recall.source}>{vi ? "Thông báo CPSC 27-126" : "CPSC notice 27-126"}</a>
        </section>}
      </div>
      {variant?.purchasable && <div className="product-buy on-wheel"><AddToCart key={variant.sku} sku={variant.sku} locale={locale} loose={gear && !worn} /></div>}
      {variant && variant.price_vnd !== null && variant.available < 1 && <div className="product-deal on-wheel"><StockAlert key={variant.sku} sku={variant.sku} locale={locale} /></div>}
      {variant && <div className="product-deal on-wheel">
        {unpriced ? <>
          <p>{vi ? "Chưa có giá xác minh nên chưa thể đặt mua." : "Ordering is unavailable until the price is verified."}</p>
          <Link className="button inverse" to="/support">{vi ? "Hỏi cửa hàng về giá" : "Ask the shop for a price"}</Link>
        </> : variant.purchasable ? <ul className="promises">
          <li><b>{vi ? "Nhận tại cửa hàng" : "Store pickup"}</b>{" "}
            {soon ? (vi ? `dự kiến sớm nhất ${day(soon.starts_at)}, ${soon.name}` : `estimated from ${day(soon.starts_at)}, ${soon.name}`)
              : nearby?.pickup && !transfer ? (vi ? "chưa có giờ trống cho món này" : "no open time for this item yet") : null}{" "}
            {transfer && (vi ? `Chuyển hàng giữa các cửa hàng dự kiến ${transfer[0]}–${transfer[1]} ngày; chọn giờ sau khi hàng đến.` : `Estimated store transfer: ${transfer[0]}–${transfer[1]} days; choose a time after arrival.`)}{" "}{stock}</li>
          {(variant.price_vnd ?? 0) > product.card_limit_vnd ? <li><DepositRule locale={locale} limit={product.card_limit_vnd} /></li> : variant.pickup_only ? <li><PickupOnly locale={locale} /></li> : nearby && <li><b>{vi ? "Giao tận nơi" : "Delivery"}</b> <ProductDelivery variant={variant} limit={product.card_limit_vnd} zones={nearby.zones ?? []} stockedStores={nearby.stockedStores} locale={locale} currency={currency} /></li>}
          <li><b>{vi ? "Trả góp tại cửa hàng" : "Pay in instalments at the store"}</b>{vi
            ? "Bạn thu xếp trả góp trực tiếp tại cửa hàng. Trang web này là đồ án môn học của sinh viên và không hỗ trợ trả góp trực tuyến."
            : "Instalments are arranged in person at the store. This website is a student project and does not offer online instalments."}</li>
          {/* The terms stand here because /support asks for a sign-in; link the public policy page when it exists. */}
          <li><b>{vi ? "Đổi ý" : "Changed your mind"}</b> {vi ? "trả hàng trong 7 ngày sau ngày nhận, trừ món xưởng đã lắp theo yêu cầu" : "return it within 7 days of receipt, except items the workshop fitted for you"}</li>
        </ul> : stock}
      </div>}
    </div>
  </div>;
}

/** Product details, with the usual parts first and every maker specification on request. */
export function ProductFacts({ product, size, estimatedWeight, gear = false, locale }: { product: BikeDetail; size?: string | null; estimatedWeight?: Variant["estimated_weight"]; gear?: boolean; locale: Locale }) {
  const vi = locale === "vi";
  const specs = product.specs ?? {};
  const facts = mainFacts(specs, gear, locale);
  const all = gear ? [] : [...namedSpecs(specs, locale)];
  const notes = gear ? [] : [
    { note: product.box_contents, title: vi ? "Trong hộp có gì" : "Box contents" },
    { note: product.assembly, title: vi ? "Lắp ráp" : "Assembly" },
  ];
  if (!product.description && !facts.length && !estimatedWeight && !notes.some(({ note }) => note)) return null;
  return <section className="product-facts" aria-labelledby="facts-heading">
    <h2 id="facts-heading">{gear ? (vi ? "Thông tin." : "Details.") : (vi ? "Bên trong chiếc xe." : "Inside the bike.")}</h2>
    <div>
      {product.description && <p>{product.description}</p>}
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
      <SizeTable product={product} size={size} locale={locale} />
    </div>
  </section>;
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
  return <div className="size-table">
    <h3 id="size-table">{title}</h3>
    <div tabIndex={0} role="region" aria-labelledby="size-table">
      <table>
        {several && <thead><tr><th scope="col">{vi ? "Cỡ" : "Size"}</th>{sizes.map((name, index) => <th scope="col" key={name} data-chosen={chosen(index) || undefined}>{sizeName(name, locale)}{chosen(index) && <small>{vi ? "đang chọn" : "chosen"}</small>}</th>)}</tr></thead>}
        <tbody>{rows.map(([name, values]) => <tr key={name}><th scope="row">{name}</th>{values.map((value, index) => <td key={index} data-chosen={chosen(index) || undefined}>{value}</td>)}</tr>)}</tbody>
      </table>
    </div>
    {source && <a className="link" href={source} target="_blank" rel="noopener noreferrer">{vi ? "Nguồn số đo" : "Source of the measurements"}: {new URL(source).hostname.replace(/^www\./, "")} ↗</a>}
  </div>;
}
