import { useEffect, useState } from "react";
import { Link } from "react-router";
import { getBikes, priceText, type Display, type PreOwnedGrade, type ProductCard } from "./api";
import { BrandLogo } from "./brand-logo";
import { Button } from "./components/ui/button";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { ReloadOrHome } from "./lazy-page";
import { ProductPhoto } from "./media";
import { gradeLabels, preOwnedTag, warrantyLabel } from "./pre-owned-words";
import { RateCredit } from "./rate-credit";
import { CardShapes, Nothing } from "./states";
import { storeName, useStores } from "./use-stores";
import { sizeRange } from "./variant-choices";

export function PreOwnedPage({ locale, currency }: Display) {
  const vi = locale === "vi";
  const stores = useStores();
  const [cards, setCards] = useState<ProductCard[] | null>();
  const [grade, setGrade] = useState<"" | PreOwnedGrade>("");
  const [storeId, setStoreId] = useState("");
  const [inStockOnly, setInStockOnly] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setCards(undefined);
    void getBikes(locale, controller.signal, { pre_owned: "true", limit: "200" }).then(
      (rows) => { if (!controller.signal.aborted) setCards(rows); },
      () => { if (!controller.signal.aborted) setCards(null); },
    );
    return () => controller.abort();
  }, [locale]);

  const visible = cards?.filter((card) => {
    const info = card.pre_owned;
    if (!info) return false;
    if (grade && info.condition_grade !== grade) return false;
    if (storeId && String(info.store_id) !== storeId) return false;
    if (inStockOnly && card.available < 1) return false;
    return true;
  });

  const filtered = !!(grade || storeId || inStockOnly);
  const storeById = (id: number) => stores?.find((item) => item.id === id);

  return <section aria-labelledby="pre-owned-title">
    <header className="mb-6 grid gap-2">
      <h1 id="pre-owned-title">{vi ? "Xe cũ đã kiểm tra" : "Inspected pre-owned bikes"}</h1>
      <p>{vi
        ? "Mỗi chiếc xe cũ thu mua lại đều được xưởng Tori kiểm tra 5 hạng mục, gắn một mã riêng duy nhất và ghi rõ tình trạng thực tế."
        : "Every trade-in bike resold by Tori passes a 5-point workshop inspection, carries its own unique code, and states its real condition."}</p>
      <p className="toolbar">
        <Link className="link" to="/bikes">{vi ? "Xem xe đạp mới" : "Shop new bikes"}</Link>
        <Link className="link" to="/account/trade-in">{vi ? "Gửi yêu cầu thu cũ đổi mới" : "Trade in your old bike"}</Link>
      </p>
    </header>

    <div className="list-filters mb-6">
      <div className="toolbar">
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
        {filtered && <Button type="button" variant="ghost" onClick={() => { setGrade(""); setStoreId(""); setInStockOnly(false); }}>{vi ? "Xóa bộ lọc" : "Clear filters"}</Button>}
      </div>
      <p role="status">{cards === undefined ? (vi ? "Đang tải…" : "Loading…") : cards === null ? (vi ? "Không tải được danh sách xe cũ." : "Could not load pre-owned bikes.") : vi ? `${visible?.length ?? 0} xe cũ đã kiểm tra` : `${visible?.length ?? 0} inspected pre-owned ${visible?.length === 1 ? "bike" : "bikes"}`}</p>
    </div>

    {cards === null && <ReloadOrHome locale={locale} />}
    {cards === undefined && <CardShapes count={4} />}
    {visible && !visible.length && <Nothing next={<div className="toolbar justify-center">
      {filtered && <Button type="button" onClick={() => { setGrade(""); setStoreId(""); setInStockOnly(false); }}>{vi ? "Xóa bộ lọc" : "Clear filters"}</Button>}
      <Link className="link" to="/bikes">{vi ? "Xem xe đạp mới" : "Shop new bikes"}</Link>
      <Link className="link" to="/account/trade-in">{vi ? "Thu cũ đổi mới" : "Trade in your bike"}</Link>
    </div>}>{filtered ? (vi ? "Không có xe cũ phù hợp bộ lọc." : "No matching pre-owned bikes.") : (vi ? "Hiện chưa có xe cũ đã kiểm tra nào đang mở bán." : "There are no inspected pre-owned bikes on sale right now.")}</Nothing>}

    {!!visible?.length && <ul className="shop-list" aria-label={vi ? "Danh sách xe cũ đã kiểm tra" : "Inspected pre-owned bikes list"}>
      {visible.map((card, index) => {
        const info = card.pre_owned!;
        const store = storeById(info.store_id);
        return <li key={card.slug}>
          <Link className="shop-tile" to={`/bikes/${encodeURIComponent(card.slug)}`}>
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
