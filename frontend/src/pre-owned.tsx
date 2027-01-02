import { useEffect, useState } from "react";
import { Link } from "react-router";
import { getBikes, priceText, type Display, type PreOwnedGrade, type ProductCard } from "./api";
import { BrandLogo } from "./brand-logo";
import { Button } from "./components/ui/button";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { ProductPhoto } from "./media";
import { gradeLabels, preOwnedTag, warrantyLabel } from "./pre-owned-words";
import { RateCredit } from "./rate-credit";
import { CardShapes, ErrorState, Nothing, PageHeader } from "./states";
import { storeName, useStores } from "./use-stores";
import { sizeRange } from "./variant-choices";
import "./pre-owned.css";

export function PreOwnedPage({ locale, currency }: Display) {
  const vi = locale === "vi";
  const stores = useStores();
  const [cards, setCards] = useState<ProductCard[] | null>();
  const [grade, setGrade] = useState<"" | PreOwnedGrade>("");
  const [storeId, setStoreId] = useState("");
  const [inStockOnly, setInStockOnly] = useState(false);
  const [attempt, retry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setCards(undefined);
    void getBikes(locale, controller.signal, { pre_owned: "true", limit: "200" }).then(
      (rows) => { if (!controller.signal.aborted) setCards(rows.filter((card) => card.pre_owned)); },
      () => { if (!controller.signal.aborted) setCards(null); },
    );
    return () => controller.abort();
  }, [locale, attempt]);

  const visible = cards?.filter((card) => {
    const info = card.pre_owned!;
    if (grade && info.condition_grade !== grade) return false;
    if (storeId && String(info.store_id) !== storeId) return false;
    if (inStockOnly && card.available < 1) return false;
    return true;
  });

  const filtered = !!(grade || storeId || inStockOnly);
  const storeById = (id: number) => stores?.find((item) => item.id === id);

  const clear = () => { setGrade(""); setStoreId(""); setInStockOnly(false); };
  const clearButton = (main: boolean) => <Button variant={main ? "default" : "ghost"} onClick={clear}>{vi ? "Xóa bộ lọc" : "Clear filters"}</Button>;
  const onward = <div className="toolbar">
    <Button variant="outline" render={<Link to="/bikes" />}>{vi ? "Xem xe đạp" : "Shop bikes"}</Button>
    <Link className="link" to="/account/trade-in">{vi ? "Thu cũ đổi mới" : "Trade in your bike"}</Link>
  </div>;

  return <section className="pre-owned-page" data-empty={visible?.length === 0 || undefined} aria-label={vi ? "Xe cũ đã kiểm tra" : "Inspected pre-owned bikes"}>
    <PageHeader title={vi ? "Xe cũ đã kiểm tra" : "Inspected pre-owned bikes"}
      description={vi ? "Xưởng Tori kiểm tra 5 hạng mục và ghi rõ tình trạng từng xe." : "Tori checks five items and records each bike’s condition."}
      action={onward} />

    {cards === undefined && <p role="status">{vi ? "Đang tải xe cũ…" : "Loading pre-owned bikes…"}</p>}
    {!!cards?.length && <div className="pre-owned-filters">
      <p role="status">{visible!.length > 0 && (vi ? `${visible!.length} xe cũ` : `${visible!.length} pre-owned ${visible!.length === 1 ? "bike" : "bikes"}`)}</p>
      <label className="catalogue-sort">{vi ? "Tình trạng" : "Condition"}
        <NativeSelect value={grade} onChange={(event) => setGrade(event.target.value as "" | PreOwnedGrade)}>
          <NativeSelectOption value="">{vi ? "Tất cả" : "All"}</NativeSelectOption>
          {(["like_new", "good", "fair"] as const).map((key) => <NativeSelectOption key={key} value={key}>{gradeLabels[key][locale]}</NativeSelectOption>)}
        </NativeSelect>
      </label>
      {!!stores?.length && <label className="catalogue-sort">{vi ? "Cửa hàng" : "Store"}
        <NativeSelect value={storeId} onChange={(event) => setStoreId(event.target.value)}>
          <NativeSelectOption value="">{vi ? "Tất cả" : "All"}</NativeSelectOption>
          {stores.map((store) => <NativeSelectOption key={store.id} value={store.id}>{storeName(store, locale)}</NativeSelectOption>)}
        </NativeSelect>
      </label>}
      <label><input type="checkbox" checked={inStockOnly} onChange={(event) => setInStockOnly(event.target.checked)} /> {vi ? "Chỉ xem xe còn hàng" : "In stock only"}</label>
      {filtered && !!visible?.length && clearButton(false)}
    </div>}

    {cards === null && <ErrorState title={vi ? "Không tải được xe cũ." : "Couldn’t load pre-owned bikes."}
      action={<Button onClick={() => retry(attempt + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />}
    {cards === undefined && <CardShapes count={4} />}
    {visible && !visible.length && <Nothing next={cards?.length ? clearButton(true) : undefined}><span role="status">{cards?.length ? (vi ? "Không có xe cũ phù hợp." : "No matching pre-owned bikes.") : (vi ? "Hiện chưa có xe cũ mở bán." : "No pre-owned bikes are on sale right now.")}</span></Nothing>}

    {!!visible?.length && <ul className="shop-list" aria-label={vi ? "Danh sách xe cũ đã kiểm tra" : "Inspected pre-owned bikes list"}>
      {visible.map((card, index) => {
        const info = card.pre_owned!;
        const store = storeById(info.store_id);
        return <li key={card.slug}>
          <Link className="shop-tile" to={`/bikes/${encodeURIComponent(card.slug)}`} aria-label={`${vi ? "Xem xe" : "View bike"}: ${card.name}, ${info.unit_code}`}>
            <span className="shop-photo" data-plain>
              <ProductPhoto slug={card.slug} path={card.poster_path} name="" locale={locale} upload loading={index < 2 ? "eager" : "lazy"} fetchPriority={index < 2 ? "high" : "auto"} sizes="(max-width: 760px) 38vw, 23vw" />
            </span>
            <small>{preOwnedTag(info.unit_code, locale)}</small>
            <BrandLogo brand={card.brand} name={card.name} />
            <h2>{card.name}</h2>
            <strong>{priceText(card.from_price_vnd, card.from_price_usd_minor, card.price_converted, { locale, currency })}</strong>
            <small>{gradeLabels[info.condition_grade][locale]}{store ? ` · ${storeName(store, locale)}` : ""} · {warrantyLabel(info.warranty_months, locale)}</small>
            {!!card.sizes.length && <small>{sizeRange(card.sizes, locale)}</small>}
            <small data-in={card.available > 0}>{card.available > 0 ? (vi ? "Còn 1 xe duy nhất" : "1 unique bike available") : (vi ? "Hiện không có sẵn" : "Currently unavailable")}</small>
          </Link>
        </li>;
      })}
    </ul>}
    {currency === "USD" && <RateCredit locale={locale} rate={visible?.[0]?.usd_rate} />}
  </section>;
}
