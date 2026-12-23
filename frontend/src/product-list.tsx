import { startTransition, useEffect, useOptimistic, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { formatPrice, priceText } from "./api";
import type { Display, Locale, ProductCard } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Sheet, SheetClose, SheetContent, SheetFooter, SheetHeader, SheetTitle, SheetTrigger } from "./components/ui/sheet";
import { BrandLogo } from "./brand-logo";
import { bikeCutout, cutouts } from "./cutouts";
import { ProductPhoto } from "./media";
import { RateCredit } from "./rate-credit";
import { useReflow } from "./reflow";
import { CardShapes, Nothing } from "./states";
import { storeName, useStores } from "./use-stores";
import { filterSizes, sizeRange } from "./variant-choices";
import { WheelTop } from "./wheel-top";

export type ProductGroup = { key: string; name: string; cutout: string };

const text = {
  vi: {
    loading: "Đang tải…", error: "Không thể tải sản phẩm. Chưa xác nhận được tồn kho.", empty: "Không có sản phẩm phù hợp.", hint: "Chọn trên vành để lọc theo loại.",
    filters: "Bộ lọc", all: "Tất cả", size: "Cỡ", price: "Giá (VND)", from: "Giá từ (VND)", to: "Giá tối đa (VND)", swapped: "Giá từ đang cao hơn giá tối đa.",
    clear: "Xóa bộ lọc", drop: "Bỏ lọc", soldOut: "Hết hàng", at: "Còn hàng tại", where: "tại", above: "Từ", below: "Đến",
  },
  en: {
    loading: "Loading…", error: "Could not load products. Stock is unconfirmed.", empty: "No matching products.", hint: "Pick a type on the wheel.",
    filters: "Filters", all: "All", size: "Size", price: "Price (VND)", from: "Minimum price (VND)", to: "Maximum price (VND)", swapped: "The minimum price is above the maximum.",
    clear: "Clear filters", drop: "Remove filter", soldOut: "Out of stock", at: "In stock in", where: "in", above: "From", below: "Up to",
  },
};

/** A list of products with its filters in the address, so a reload, a link and the back button keep them. */
export function ProductList<Card extends ProductCard>({ title, groupBy, groups, load, stockLabel, count, stock, show, path, tag, actions, transitionName, locale, currency, children }: Display & {
  title: string;
  /** The address parameter and card field that hold the group. */
  groupBy: "category" | "kind"; groups: ProductGroup[];
  load: (group: string | undefined, filters: Record<string, string>, signal: AbortSignal) => Promise<Card[]>;
  stockLabel: string; count: (items: number) => string; stock: (items: number) => string; show: string;
  path: (card: Card) => string; tag: (card: Card) => string; actions?: (card: Card) => ReactNode; transitionName?: (slug: string) => string; children?: ReactNode;
}) {
  const copy = text[locale];
  const [address, setAddress] = useSearchParams();
  const [params, showParams] = useOptimistic(address);
  const group = groups.find(({ key }) => key === params.get(groupBy))?.key;
  const size = (params.get("size") ?? "").trim().slice(0, 30);
  const amount = (name: string) => (params.get(name) ?? "").replace(/\D/g, "").slice(0, 15);
  const min = amount("min_price_vnd");
  const max = amount("max_price_vnd");
  const inStock = params.get("in_stock") === "true";
  const stores = useStores();
  const code = params.get("store") ?? "";
  // A store the shop does not have is no filter; until the stores are known the address is taken as it is.
  const store = stores && !stores.some((item) => item.code === code) ? "" : code;
  const place = stores?.find((item) => item.code === store);
  const swapped = !!min && !!max && Number(min) > Number(max);

  const [everything, setEverything] = useState<{ locale: Locale; items: Card[] }>();
  const [result, setResult] = useState<{ key: string; items: Card[] | null }>();
  const all = everything?.locale === locale ? everything.items : undefined;
  const sizes = filterSizes(all?.filter((card) => !group || card[groupBy] === group).flatMap((card) => card.sizes) ?? [], locale);
  // Makers write one size in more than one way ("S", "Small"); the button stands for all of them.
  const chosen = sizes.find(({ values }) => values.includes(size));
  const wanted = size ? chosen?.values ?? [size] : [undefined];
  const key = JSON.stringify([title, group, wanted, min, max, inStock, store]);

  useEffect(() => {
    if (swapped) return;
    const controller = new AbortController();
    const [, , each] = JSON.parse(key) as [string, string, (string | null)[]];
    void Promise.all(each.map((value) => load(group, {
      ...(value ? { size: value } : {}),
      ...(min ? { min_price_vnd: min } : {}),
      ...(max ? { max_price_vnd: max } : {}),
      ...(inStock ? { in_stock: "true" } : {}),
      ...(store ? { store } : {}),
    }, controller.signal))).then((lists) => {
      if (!controller.signal.aborted) setResult({ key, items: [...new Map(lists.flat().map((card) => [card.slug, card])).values()] });
    }, () => {
      if (!controller.signal.aborted) setResult({ key, items: null });
    });
    return () => controller.abort();
  }, [key, load, group, min, max, inStock, store, swapped]);

  // After the list itself, which takes the answer that theme.js asked for.
  useEffect(() => {
    const controller = new AbortController();
    void load(undefined, {}, controller.signal).then((items) => { if (!controller.signal.aborted) setEverything({ locale, items }); }, () => {});
    return () => controller.abort();
  }, [load, locale]);

  function set(changes: Record<string, string>) {
    // The router's own parameters are those of the last render: two quick choices would lose the first.
    const next = new URLSearchParams(window.location.search);
    for (const [name, value] of Object.entries(changes)) {
      if (value) next.set(name, value);
      else next.delete(name);
    }
    startTransition(() => {
      showParams(next);
      setAddress(next, { replace: true });
    });
  }

  const items = swapped ? undefined : result?.key === key ? result.items : undefined;
  // The last answer stays on the page until the next one is here, so its products can glide to their new places.
  const listed = items === undefined && !swapped && result && JSON.parse(result.key)[0] === title ? result.items : items;
  const list = useRef<HTMLUListElement>(null);
  useReflow(list, listed, true);
  const price = (value: string) => formatPrice(Number(value), locale, "VND");
  const active: [string, string][] = [
    ...(group ? [[groupBy, groups.find((item) => item.key === group)!.name] as [string, string]] : []),
    ...(size ? [["size", `${copy.size} ${chosen?.label ?? size}`] as [string, string]] : []),
    ...(min ? [["min_price_vnd", `${copy.above} ${price(min)}`] as [string, string]] : []),
    ...(max ? [["max_price_vnd", `${copy.below} ${price(max)}`] as [string, string]] : []),
    ...(inStock ? [["in_stock", stockLabel] as [string, string]] : []),
    ...(place ? [["store", `${copy.at} ${storeName(place, locale)}`] as [string, string]] : []),
  ];
  const clear = () => set({ [groupBy]: "", size: "", min_price_vnd: "", max_price_vnd: "", in_stock: "", store: "" });
  // A group without products leaves the wheel; a size of another group would only give an empty list.
  const present = groups.filter(({ key }) => !all || all.some((card) => card[groupBy] === key));
  const pickGroup = (key: string) => set({ [groupBy]: key, size: "" });

  const sizeButtons = (sizes.length > 0 || size) && <div className="filter-sizes" role="group" aria-label={copy.size}>
    <span aria-hidden="true">{copy.size}</span>
    {sizes.map(({ label, values }) => <Button variant="outline" key={label} aria-pressed={values.includes(size)} onClick={() => set({ size: values.includes(size) ? "" : values[0] })}>{label}</Button>)}
  </div>;
  const fields = (where: "wide" | "sheet") => <>
    {where === "sheet" && sizeButtons}
    <fieldset className="filter-price">
      <legend>{copy.price}</legend>
      {([["min_price_vnd", copy.above, copy.from, min], ["max_price_vnd", copy.below, copy.to, max]] as const).map(([name, short, label, value]) =>
        <label key={name}><span aria-hidden="true">{short}</span> <Input value={value} aria-label={label} aria-invalid={swapped || undefined} aria-describedby={swapped ? `${where}-swapped` : undefined} inputMode="numeric" maxLength={15} onChange={(event) => set({ [name]: event.target.value.replace(/\D/g, "") })} /></label>)}
      {swapped && <p id={`${where}-swapped`} role="alert">{copy.swapped}</p>}
    </fieldset>
    <label><input type="checkbox" checked={inStock} onChange={(event) => set({ in_stock: event.target.checked ? "true" : "" })} /> {stockLabel}</label>
    {!!stores?.length && <div className="filter-sizes filter-stores" role="group" aria-label={copy.at}>
      <span aria-hidden="true">{copy.at}</span>
      {stores.map((item) => <Button variant="outline" key={item.code} aria-pressed={item.code === store} onClick={() => set({ store: item.code === store ? "" : item.code })}>{storeName(item, locale)}</Button>)}
    </div>}
    {where === "wide" && sizeButtons}
  </>;
  const allButton = <Button variant="outline" aria-pressed={!group} onClick={() => pickGroup("")}>{copy.all}</Button>;

  return <>
    <WheelTop label={copy.hint} items={present.map(({ key, name, cutout }) => ({ key, label: name, cutout, pressed: key === group, choose: () => pickGroup(key === group ? "" : key) }))}>
      <h1>{title}</h1>
      <p>{copy.hint}</p>
    </WheelTop>
    <div className="list-filters">
      {/* Keyword search (issue #8) belongs at the start of this row and the price sort (issue #2) at its end. */}
      <div className="list-filters-wide" data-loading={!all || !stores || undefined}>{allButton}
        {/* A type without a cut-out has no place on the wheel. */}
        {present.filter(({ cutout }) => !cutout).map(({ key, name }) => <Button variant="outline" key={key} aria-pressed={key === group} onClick={() => pickGroup(key === group ? "" : key)}>{name}</Button>)}
        {fields("wide")}</div>
      <div className="list-filters-phone">
        <Sheet>
          <SheetTrigger render={<Button variant="outline" />}>{copy.filters}{active.length > 0 && ` (${active.length})`}</SheetTrigger>
          <SheetContent side="bottom" className="catalogue-filter-sheet">
            <SheetHeader><SheetTitle>{copy.filters}</SheetTitle></SheetHeader>
            <div className="toolbar" role="group" aria-label={copy.hint}>
              {allButton}
              {present.map(({ key, name }) => <Button variant="outline" key={key} aria-pressed={key === group} onClick={() => pickGroup(key)}>{name}</Button>)}
            </div>
            {fields("sheet")}
            <SheetFooter>
              {active.length > 0 && <Button variant="outline" onClick={clear}>{copy.clear}</Button>}
              <SheetClose render={<Button />}>{show}{items && ` (${items.length})`}</SheetClose>
            </SheetFooter>
          </SheetContent>
        </Sheet>
      </div>
      <div className="list-state">
        <p role="status">{swapped ? "" : items === undefined ? copy.loading : items === null ? copy.error : items.length ? count(items.length) : copy.empty}</p>
        {active.map(([name, label]) => <Button variant="outline" key={name} className="filter-chip" aria-label={`${copy.drop}: ${label}`} onClick={() => set({ [name]: "" })}>{label} <span aria-hidden="true">×</span></Button>)}
        {active.length > 0 && <Button variant="ghost" className="filter-clear" onClick={clear}>{copy.clear}</Button>}
      </div>
    </div>
    {!swapped && items === undefined && !listed?.length && <CardShapes count={Math.min(result?.items?.length || 8, 12)} />}
    {items?.length === 0 && !swapped && active.length > 0 && <Nothing next={<Button onClick={clear}>{locale === "vi" ? "Xem tất cả" : "Show all"}</Button>}>{locale === "vi" ? "Bỏ bớt bộ lọc để thấy thêm sản phẩm." : "Remove a filter to see more products."}</Nothing>}
    {!!listed?.length && <ul className="shop-list" aria-label={title} aria-busy={items === undefined || undefined} ref={list}>
      {listed.map((card, index) => <li key={card.slug}>
        <Link className="shop-tile" to={path(card)} viewTransition={!!transitionName}>
          <span className="shop-photo" data-bike={!!bikeCutout(card.slug) || undefined} data-plain={!cutouts[card.slug] || undefined} style={{ viewTransitionName: transitionName?.(card.slug) }}>
            <ProductPhoto slug={card.slug} path={card.poster_path} name="" locale={locale} upload loading={index < 2 ? "eager" : "lazy"} fetchPriority={index < 2 ? "high" : "auto"} sizes="(max-width: 760px) 38vw, 23vw" />
          </span>
          <small>{tag(card)}</small>
          <BrandLogo brand={card.brand} name={card.name} />
          <h2>{card.name}</h2>
          <strong>{priceText(card.from_price_vnd, card.from_price_usd_minor, card.price_converted, { locale, currency })}</strong>
          {!!card.sizes.length && <small>{sizeRange(card.sizes, locale)}</small>}
          <small data-in={card.available > 0}>{card.available > 0 ? stock(card.available) : copy.soldOut}{place && ` ${copy.where} ${storeName(place, locale)}`}</small>
        </Link>
        {actions?.(card)}
      </li>)}
    </ul>}
    {currency === "USD" && <RateCredit locale={locale} rate={items?.[0]?.usd_rate} />}
    {items !== undefined && children}
  </>;
}
