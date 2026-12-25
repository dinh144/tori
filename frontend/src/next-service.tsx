import { Link } from "react-router";
import type { Locale } from "./api";
import { DemoLabel } from "./demo-label";

export type NextServiceDue = {
  bike_unit_id: string; order_id: string; category: string; received_on: string; due_on: string | null; last_visit_on: string | null;
  visits: number; usual_days: number | null; interval_days: number | null; overdue: boolean; unmatched_visits: number; free_service: boolean; free_until: string | null; can_assess: boolean; booked_visit: string | null; demo: boolean;
};

const kinds: Record<string, Record<Locale, string>> = {
  city: { vi: "xe phố", en: "a city bike" }, folding: { vi: "xe gấp", en: "a folding bike" }, kids: { vi: "xe trẻ em", en: "a kids’ bike" },
  road: { vi: "xe đường trường", en: "a road bike" }, gravel: { vi: "xe gravel", en: "a gravel bike" },
  "e-bike": { vi: "xe trợ lực điện", en: "an e-bike" }, mtb: { vi: "xe địa hình", en: "a mountain bike" },
};

/** An estimate from dates only: it never says that the bike is fine to ride. */
export function NextService({ due, locale }: { due: NextServiceDue; locale: Locale }) {
  const vi = locale === "vi";
  const id = `next-service-${due.bike_unit_id}`;
  const date = (value: string) => new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
  const kind = kinds[due.category]?.[locale] ?? (vi ? "loại xe này" : "this kind of bike");
  return <section aria-labelledby={id}>
    <h3 id={id}>{vi ? "Lần bảo dưỡng tới" : "Next service"}</h3>
    {due.demo && <DemoLabel locale={locale} />}
    {due.due_on ? <>
      <p><strong>{due.overdue ? vi ? "Đã tới hạn từ khoảng" : "Was due around" : vi ? "Khoảng" : "Around"} {date(due.due_on)}</strong></p>
      <p>{due.last_visit_on
        ? vi ? `Lần bảo dưỡng hoặc sửa gần nhất là ${date(due.last_visit_on)}.` : `The last service or repair was on ${date(due.last_visit_on)}.`
        : vi ? `Bạn nhận xe ngày ${date(due.received_on)}.` : `You received the bike on ${date(due.received_on)}.`}
        {vi ? ` Với ${kind}, xưởng thường hẹn sau khoảng ${due.usual_days} ngày.` : ` For ${kind} the workshop usually suggests about ${due.usual_days} days.`}
        {due.interval_days !== due.usual_days && (vi ? ` Xe đã bảo dưỡng hoặc sửa ${due.visits} lần, dày hơn mức đó, nên lần này tính ${due.interval_days} ngày.`
          : ` This bike was serviced or repaired ${due.visits} times, more often than that, so we count ${due.interval_days} days.`)}</p>
    </> : <p>{vi ? "Xưởng chưa có mức thời gian cho loại xe này nên không đoán ngày." : "We have no service interval for this kind of bike, so we don’t guess a date."}</p>}
    {due.unmatched_visits > 0 && <p>{vi ? `Khi đó tài khoản của bạn có nhiều xe. ${due.unmatched_visits} lần vào xưởng không ghi là xe nào nên chưa được tính.`
      : `You had several bikes at the time, so visits that name no bike are not counted: ${due.unmatched_visits}.`}</p>}
    <p><small>{vi ? "Đây là ước tính theo ngày, không phải kết quả kiểm tra xe và không bảo đảm xe an toàn. Thấy xe có gì lạ thì ngừng đi và mang xe tới xưởng."
      : "This is an estimate from dates, not an inspection, and no promise that the bike is safe. If something feels wrong, stop riding and bring it in."}</small></p>
    {due.booked_visit ? <Link to={`/workshop/bookings/${due.booked_visit}`}>{vi ? "Xem lịch bảo dưỡng năm đầu đã đặt" : "View your booked first-year service"}</Link>
      : due.free_service ? <Link to={`/orders/${due.order_id}`}>{vi ? "Đặt lịch bảo dưỡng năm đầu miễn phí" : "Book the free first-year service"}{due.free_until && (vi ? `, còn đến ${date(due.free_until)}` : `, free until ${date(due.free_until)}`)}</Link>
      : due.can_assess && <Link to="/workshop?service=repair-assessment">{vi ? "Đặt lịch kiểm tra xe miễn phí" : "Book a free assessment"}</Link>}
  </section>;
}
