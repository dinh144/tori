import type { Locale } from "./api";

export type Estimate = { earliest: string; latest: string; basis: "history" | "thin"; demo: boolean; overdue: boolean };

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
      {demo && <>{" "}<span>{vi ? "Tính cả dữ liệu demo." : "Includes demo data."}</span></>}
    </small>
  </>;
}
