import { useEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { Link } from "react-router";
import { countView, priceText, shopRequest } from "./api";
import type { BikeDetail, Display, Locale } from "./api";
import { BrandLogo } from "./brand-logo";
import { bikeParts, specValue } from "./bike-facts";
import { AddToCart, PickupOnly } from "./cart";
import { bikeCutout, cutoutFile, cutouts, finishCutout } from "./cutouts";
import type { BikeCutout, Cutout } from "./cutouts";
import { useBox, useReducedMotion } from "./home";
import { RateCredit } from "./rate-credit";
import { Tyre, type TyreHandle } from "./tyre";
import { storeName, type Store } from "./use-stores";
import { choiceName, chooseVariant, isRealSize, pairedVariant, sizeName, variantChoices } from "./variant-choices";
import "./product.css";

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

type Slot = { starts_at: string; available: number };
type Nearby = { stores: { name: string; count?: number; slot?: string }[]; lead?: number };

/** Stock and pickup times per store, and how soon a delivery is ready. Every part may be missing; none is guessed. */
function useNearby(sku: string | undefined, bike: boolean, locale: Locale) {
  const [nearby, setNearby] = useState<{ key: string } & Nearby>();
  const key = `${sku}:${locale}`;
  useEffect(() => {
    if (!sku) return;
    let active = true;
    // The shop needs a day to build up a bike, as checkout does.
    const ready = Date.now() + (bike ? 24 * 3600_000 : 0);
    const orNothing = <T,>(work: Promise<T>) => work.catch(() => undefined);
    void Promise.all([shopRequest<Store[]>("/stores"), orNothing(shopRequest<{ lead_days: number }[]>("/zones"))]).then(async ([stores, zones]) => {
      const rows = await Promise.all(stores.map(async (store) => {
        const [stock, slots] = await Promise.all([
          orNothing(shopRequest<{ entries: { sku: string; available: number }[] }>(`/stock?${new URLSearchParams({ store: store.code, sku, locale })}`)),
          orNothing(shopRequest<Slot[]>(`/pickup-slots?store_id=${store.id}`)),
        ]);
        return {
          name: storeName(store, locale),
          count: stock && (stock.entries.find((entry) => entry.sku === sku)?.available ?? 0),
          slot: slots?.find(({ starts_at, available }) => available > 0 && Date.parse(starts_at) >= ready)?.starts_at,
        };
      }));
      if (active) setNearby({ key, stores: rows, lead: zones?.length ? Math.min(...zones.map(({ lead_days }) => lead_days)) : undefined });
    }, () => {});
    return () => { active = false; };
  }, [key, sku, bike, locale]);
  return nearby?.key === key ? nearby : undefined;
}

const fitCharts: Record<string, string> = { "giant-defy-advanced-2": "road", "giant-escape-disc-2": "city", "giant-talon-1": "mountain" };

type SizeRange = { size: string; min_cm: number; max_cm: number };

/** The maker's height range per size, for the bikes whose chart the shop holds. */
function useSizeRanges(slug: string) {
  const [ranges, setRanges] = useState<SizeRange[]>([]);
  useEffect(() => {
    const model = fitCharts[slug];
    let active = true;
    setRanges([]);
    if (model) void shopRequest<{ chart: { ranges: SizeRange[] } }>(`/fit?model=${model}&height_cm=170`)
      .then(({ chart }) => { if (active) setRanges(chart.ranges); }, () => {});
    return () => { active = false; };
  }, [slug]);
  const plain = (size: string) => size.replace(/\s*\(.*$/, "").replace("/", "");
  return (size: string) => ranges.find((range) => plain(range.size) === plain(size));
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
  const stage = useRef<HTMLDivElement>(null);
  const photo = useRef<HTMLDivElement>(null);
  const { width } = useBox(stage);
  const { height: crest } = useBox(photo);
  const [moved, setMoved] = useState("");
  const nearby = useNearby(variant?.sku, !gear, locale);
  const range = useSizeRanges(product.slug);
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
  const labels = sizes?.values.map((value) => sizeName(value, locale)) ?? [];
  const chip = Math.max(53, ...labels.map((label) => 26 + label.length * 11));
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
      ? `${value} không có ${choiceName(lost, [variant.options[lost]], locale).toLowerCase()} ${sizeName(variant.options[lost], locale)}. Đang chọn ${sizeName(next.options[lost], locale)}.`
      : `${value} is not made in ${sizeName(variant.options[lost], locale)}. ${sizeName(next.options[lost], locale)} is chosen.`);
    choose(next.sku);
  }

  function option(key: string, value: string) {
    const pair = variant && (key === "finish" ? product.variants.find(({ options }) => options.finish === value) : pairedVariant(product.variants, variant, key, value));
    const state = !pair ? "none" : key === "size" && pair.available < 1 ? "out" : undefined;
    const note = state === "none" ? (vi ? ", không có" : ", not made") : state === "out" ? (vi ? ", tạm hết" : ", out of stock") : "";
    return { state, note, input: <input type="radio" name={`product-${key}`} value={value} aria-label={`${key === "size" ? sizeName(value, locale) : value}${note}`} checked={variant?.options[key] === value} disabled={state === "none"} onChange={() => pick(key, value)} /> };
  }

  const missing = variant && sizes ? sizes.values.filter((value) => !pairedVariant(product.variants, variant, "size", value)) : [];
  const height = size && range(size);
  const soon = nearby?.stores.filter(({ count, slot }) => slot && count).sort((a, b) => a.slot!.localeCompare(b.slot!))[0];
  const day = (value: string) => new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { weekday: "short", day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
  const stock = variant && <Link className="stock-link" to={`/stores?${new URLSearchParams({ sku: variant.sku })}`}>{vi ? "Xem tồn kho theo cửa hàng" : "Check stock by store"}</Link>;
  return <div className="product-top" ref={stage}>
    <div className="product-head">
      {back}
      <BrandLogo brand={product.provenance.brand} name={product.name} />
      <h1>{product.name}</h1>
      {others.map(({ key, values }) => <fieldset className="finishes" key={key} data-many={values.length > 6 || undefined}>
        <legend>{choiceName(key, values, locale)}: <b>{variant?.options[key]}</b></legend>
        {values.length > 1 && values.map((value) => {
          const { note, input } = option(key, value);
          return <label key={value} title={value}>{input}{key === "finish" && <Swatch slug={product.slug} finish={value} />}<span>{value}{note}</span></label>;
        })}
      </fieldset>)}
      {finish && shown && shown !== finish && <p className="photo-note">{vi ? `Ảnh đang hiện màu ${shown}. Chưa có ảnh màu ${finish}.` : `The photo shows ${shown}. There is no photo of ${finish} yet.`}</p>}
      {extra}
    </div>
    <div className="product-wheel" style={{ "--crest": `${crest}px` } as CSSProperties}>
      <Tyre ref={tyre} className="product-tyre" radius={radius} crest={crest} band={band} spokes />
      <div className="product-photo" ref={photo} style={{ "--photo": `${photoHeight(width)}px` } as CSSProperties}>{photos(stand)}</div>
      {!!sizes && sizes.values.length > 1 && <fieldset className="rim-sizes" style={{ top: crest + radius }}>
        <legend className="sr-only">{choiceName("size", sizes.values, locale)}</legend>
        {sizes.values.map((value, index) => {
          const { state, input } = option("size", value);
          return <label key={value} data-state={state} style={{ width: Math.min(chip, step / 180 * Math.PI * (radius - band / 2) - 2), transform: `rotate(${(index - (labels.length - 1) / 2) * step}deg) translateY(${band / 2 - radius}px) translate(-50%, -50%)` }}>
            {input}<span>{labels[index]}</span>
          </label>;
        })}
      </fieldset>}
      <div className="product-deal on-wheel" style={{ paddingTop: band + (narrow ? 14 : 26) }}>
        <p className="size-hint" aria-live="polite">
          {moved || (height ? (vi ? `Cỡ ${sizeName(size, locale)}: cao ${height.min_cm} đến ${height.max_cm} cm.` : `Size ${sizeName(size, locale)}: ${height.min_cm} to ${height.max_cm} cm tall.`)
            : !sizes ? null
            : sizes.values.length > 1 || isRealSize(sizes.values[0]) ? `${choiceName("size", sizes.values, locale)} ${sizeName(size ?? sizes.values[0], locale)}.`
            : vi ? "Một cỡ." : "One size.")}
          {!!missing.length && !moved && ` ${vi ? `Màu ${finish} không có cỡ` : `${finish} is not made in`} ${missing.map((value) => sizeName(value, locale)).join(", ")}.`}
          {fitCharts[product.slug] && sizes && sizes.values.length > 1 && <>{" "}<Link to={`/fit?${new URLSearchParams({ model: fitCharts[product.slug], ...(variant ? { sku: variant.sku } : {}) })}`}>{vi ? "Tìm cỡ" : "Find my size"}</Link></>}
        </p>
        {variant ? <>
          <div className="deal-row">
            <p className="price" data-none={(currency === "VND" ? variant.price_vnd : variant.price_usd_minor) === null || undefined}>{priceText(variant.price_vnd, variant.price_usd_minor, product.provenance.price?.converted, { locale, currency })}</p>
            <div className="near">
              <p role="status">{variant.available < 1 ? (vi ? "Hết hàng" : "Out of stock") : vi ? `Còn ${variant.available} ${gear ? "sản phẩm" : "xe"}` : `${variant.available} in stock`}</p>
              {nearby?.stores.map(({ name, count }) => count !== undefined && <span key={name} data-in={count > 0}>{name} {count ? (vi ? `còn ${count}` : count) : (vi ? "tạm hết" : "none")}</span>)}
            </div>
          </div>
          {currency === "USD" && <RateCredit locale={locale} rate={product.usd_rate} />}
        </> : <p role="status">{vi ? "Chưa có phiên bản để chọn." : "No options available."}</p>}
      </div>
      {variant?.purchasable && <div className="product-buy on-wheel"><AddToCart key={variant.sku} sku={variant.sku} locale={locale} loose={gear && !worn} /></div>}
      {variant && <div className="product-deal on-wheel">
        {variant.purchasable ? <ul className="promises">
          <li><b>{vi ? "Nhận tại cửa hàng" : "Store pickup"}</b> {!nearby ? null : soon ? (vi ? `sớm nhất ${day(soon.slot!)}, ${soon.name}` : `from ${day(soon.slot!)}, ${soon.name}`) : (vi ? "chưa có giờ trống cho món này" : "no open time for this item yet")}{" "}{stock}</li>
          {variant.pickup_only ? <li><PickupOnly locale={locale} /></li> : nearby && <li><b>{vi ? "Giao tận nơi" : "Delivery"}</b> {nearby.lead === undefined ? (vi ? "chưa mở khu vực giao" : "no delivery area open yet") : vi ? `chuẩn bị từ ${nearby.lead} ngày, phí tính theo khu vực khi thanh toán` : `ready from ${nearby.lead} ${nearby.lead === 1 ? "day" : "days"}, the fee depends on your area at checkout`}</li>}
          {/* The terms stand here because /support asks for a sign-in; link the public policy page when it exists. */}
          <li><b>{vi ? "Đổi ý" : "Changed your mind"}</b> {vi ? "trả hàng trong 7 ngày sau ngày nhận, trừ món xưởng đã lắp theo yêu cầu" : "return it within 7 days of receipt, except items the workshop fitted for you"}</li>
        </ul> : stock}
      </div>}
    </div>
  </div>;
}

const gearSpecs: Record<string, [string, string, string?]> = {
  vents: ["Lỗ thông gió", "Vents"], shell: ["Vỏ", "Shell"], adjustment: ["Chỉnh cỡ", "Adjustment"], material: ["Chất liệu", "Material"],
  capacity_ml: ["Dung tích", "Capacity", "ml"], capacity_l: ["Dung tích", "Capacity", "l"], quantity: ["Số lượng", "Quantity"], functions: ["Chức năng", "Functions"],
  display: ["Màn hình", "Display"], storage_gb: ["Bộ nhớ", "Storage", "GB"], battery_life_hours_max: ["Pin dùng tối đa", "Battery life up to", "h"], battery: ["Pin", "Battery"], connectivity: ["Kết nối", "Connection"],
};

/** What the maker says about the product: the usual parts first, every raw line on request. */
export function ProductFacts({ product, gear = false, locale }: { product: BikeDetail; gear?: boolean; locale: Locale }) {
  const vi = locale === "vi";
  const specs = product.specs ?? {};
  const facts = gear
    ? Object.entries(gearSpecs).flatMap(([key, [viName, enName, unit]]) => { const value = specValue(specs[key], locale); return value ? [[vi ? viName : enName, unit ? `${value} ${unit}` : value]] : []; })
    : bikeParts.flatMap(({ label, value }) => { const text = value(specs, locale); return text ? [[label[locale], text]] : []; });
  const all = gear ? [] : Object.entries(specs).flatMap(([key, raw]) => { const value = specValue(raw, locale); return value ? [[key, value]] : []; });
  if (!product.description && !facts.length) return null;
  return <section className="product-facts" aria-labelledby="facts-heading">
    <h2 id="facts-heading">{gear ? (vi ? "Thông tin." : "Details.") : (vi ? "Bên trong chiếc xe." : "Inside the bike.")}</h2>
    <div>
      {product.description && <p>{product.description}</p>}
      {!!facts.length && <dl>{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>}
      {all.length > facts.length && <details>
        <summary>{vi ? `Mọi thông số của hãng (${all.length})` : `Every specification from the maker (${all.length})`}</summary>
        <dl>{all.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
      </details>}
    </div>
  </section>;
}
