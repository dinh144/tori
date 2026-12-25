import { useEffect, useState } from "react";
import { shopRequest } from "./api";
import type { Locale } from "./api";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";

export type Estimate = { earliest: string; latest: string; basis: "history" | "thin"; demo: boolean; overdue: boolean };
export type Zone = { locality: string; name_vi: string | null; name_en: string | null; lead_days: number };

/** The days a delivery will probably arrive, always said to be an estimate. */
export function DeliveryRange({ estimate: { earliest, latest, basis, demo, overdue }, locale }: { estimate: Estimate; locale: Locale }) {
  const vi = locale === "vi";
  const range = new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { day: "numeric", month: vi ? "numeric" : "short", timeZone: "UTC" }).formatRange(new Date(earliest), new Date(latest));
  return <>
    <span className="block">{vi ? "Dự kiến nhận" : "Expected"}: {range}</span>
    {overdue && <span className="block">{vi ? "Đơn đang trễ hơn dự kiến." : "This delivery is later than expected."}</span>}
    <small className="block">
      <span>{vi ? "Đây là ước tính, không phải cam kết." : "This is an estimate, not a promise."}</span>
      {basis === "thin" && <>{" "}<span>{vi ? "Cửa hàng còn ít lần giao đến khu vực này nên khoảng ngày rộng." : "We have few deliveries to this area yet, so the range is wide."}</span></>}
      {demo && <>{" "}<span>{vi ? "Tính cả dữ liệu giao hàng minh họa." : "Includes demonstration delivery data."}</span></>}
    </small>
  </>;
}

const chosenArea = "tori-delivery-area";

/** The range for one product, for an area the visitor names; the nearest area until then. */
export function ProductDelivery({ sku, zones, locale }: { sku: string; zones: Zone[]; locale: Locale }) {
  const vi = locale === "vi";
  const areas = new Map(zones.flatMap((zone) => {
    const name = vi ? zone.name_vi : zone.name_en;
    return name ? [[zone.locality, name] as const] : [];
  }));
  const nearest = zones.filter(({ locality }) => areas.has(locality)).sort((a, b) => a.lead_days - b.lead_days)[0]?.locality;
  const [chosen, setChosen] = useState(() => { try { return localStorage.getItem(chosenArea); } catch { return null; } });
  const area = chosen && areas.has(chosen) ? chosen : nearest;
  const [answer, setAnswer] = useState<{ key: string; estimate?: Estimate | null }>();
  const key = `${sku}:${area}`;
  useEffect(() => {
    if (!area) return;
    let active = true;
    void shopRequest<Estimate | null>(`/delivery-estimate?${new URLSearchParams({ sku, locality: area })}`)
      .catch(() => null).then((estimate) => { if (active) setAnswer({ key, estimate }); });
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
    <span className="mt-1 block" aria-live="polite">{answer?.key !== key ? null : answer.estimate
      ? <DeliveryRange estimate={answer.estimate} locale={locale} />
      : vi ? "Chưa ước tính được ngày giao đến khu vực này." : "No delivery estimate for this area."}</span>
    {vi ? "Phí tính theo khu vực khi thanh toán." : "The fee depends on your area at checkout."}
  </>;
}
