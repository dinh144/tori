import { useEffect, useState } from "react";
import { priceText, shopRequest } from "./api";
import type { BikeDetail, Display } from "./api";
import { DepositRule, PickupOnly } from "./cart";
import { Button } from "./components/ui/button";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { DeliveryRange, type Estimate } from "./delivery-range";

export type Zone = { locality: string; name_vi: string | null; name_en: string | null; lead_days: number; store_id: number };

type Variant = BikeDetail["variants"][number];
type Delivery = {
  estimate: Estimate | null; fee_vnd: number | null; fee_usd_minor: number | null;
  refusal: "delivery_unserved" | "stock_unavailable" | "delivery_weight_missing" | "delivery_weight_unserved" | null;
};

const chosenArea = "tori-delivery-area";

const refusals: Record<Exclude<NonNullable<Delivery["refusal"]>, "delivery_weight_missing">, Record<"vi" | "en", string>> = {
  delivery_unserved: { vi: "Cửa hàng chưa giao đến khu vực này.", en: "We do not deliver to this area yet." },
  stock_unavailable: { vi: "Cửa hàng còn món này không giao đến khu vực này.", en: "The store that has this item does not deliver to this area." },
  delivery_weight_unserved: { vi: "Món này nặng hơn mức cửa hàng giao đến khu vực này.", en: "This item is heavier than what we deliver to this area." },
};

/** The fee and the range for one piece, for an area the visitor names; the nearest area until then. */
export function ProductDelivery({ variant, limit, zones, stockedStores, locale, currency, retry = false }: Display & { variant: Variant; limit: number; zones: Zone[]; stockedStores?: number[]; retry?: boolean }) {
  const { sku } = variant;
  const vi = locale === "vi";
  const areas = new Map(zones.flatMap((zone) => {
    const name = vi ? zone.name_vi : zone.name_en;
    return name ? [[zone.locality, name] as const] : [];
  }));
  const namedRoutes = zones.filter(({ locality }) => areas.has(locality)).sort((a, b) => a.lead_days - b.lead_days);
  const nearest = (namedRoutes.find(({ store_id }) => stockedStores?.includes(store_id)) ?? namedRoutes[0])?.locality;
  const [chosen, setChosen] = useState(() => { try { return localStorage.getItem(chosenArea); } catch { return null; } });
  const area = chosen && areas.has(chosen) ? chosen : nearest;
  const [answer, setAnswer] = useState<{ key: string; delivery: Delivery | null }>();
  const [attempt, setAttempt] = useState(0);
  const key = `${sku}:${area}:${attempt}`;
  useEffect(() => {
    if (!area) return;
    let active = true;
    void shopRequest<Delivery | null>(`/delivery-estimate?${new URLSearchParams({ sku, locality: area })}`)
      .catch(() => null).then((delivery) => { if (active) setAnswer({ key, delivery }); });
    return () => { active = false; };
  }, [key, sku, area]);
  if (!area) return <>{vi ? "chưa mở khu vực giao" : "no delivery area open yet"}</>;
  return <>
    <label className="grid gap-1">{vi ? "Khu vực giao" : "Delivery area"}
      <NativeSelect value={area} onChange={(event) => {
        setChosen(event.target.value);
        try { localStorage.setItem(chosenArea, event.target.value); } catch { /* The choice then lasts for this page. */ }
      }}>
        {[...areas].sort(([, a], [, b]) => a.localeCompare(b, locale)).map(([code, name]) => <NativeSelectOption key={code} value={code}>{name}</NativeSelectOption>)}
      </NativeSelect>
    </label>
    <div className="mt-1" aria-live="polite">{answer?.key === key
      ? answer.delivery || !retry ? <Answer {...{ delivery: answer.delivery, variant, limit, locale, currency }} />
        : <>{vi ? "Chưa tính được phí giao hàng." : "Couldn’t estimate delivery."}{" "}
          <Button variant="outline" onClick={() => setAttempt((value) => value + 1)}>{vi ? "Thử lại" : "Retry"}</Button></>
      : retry && (vi ? "Đang tính phí giao hàng…" : "Estimating delivery…")}</div>
  </>;
}

function Answer({ delivery, variant, limit, locale, currency }: Display & { delivery: Delivery | null; variant: Variant; limit: number }) {
  const vi = locale === "vi";
  if (delivery?.refusal === "delivery_weight_missing") return <PickupOnly locale={locale} />;
  if (delivery?.refusal) return <>{refusals[delivery.refusal][locale]} {vi ? "Bạn có thể nhận tại cửa hàng." : "You can collect it at a store."}</>;
  if (!delivery?.estimate) return <>{vi ? "Chưa xem được phí và ngày giao đến khu vực này." : "The fee and date for this area are not available right now."}</>;
  // The fee alone can lift an order in dong over what one payment takes.
  if (currency === "VND" && (variant.price_vnd ?? 0) + (delivery.fee_vnd ?? 0) > limit) return <DepositRule locale={locale} limit={limit} />;
  return <>
    <span className="block">{vi ? "Phí giao 1 sản phẩm" : "Delivery fee for 1 item"}: {priceText(delivery.fee_vnd, delivery.fee_usd_minor, false, { locale, currency })}</span>
    <DeliveryRange estimate={delivery.estimate} locale={locale} />
  </>;
}
