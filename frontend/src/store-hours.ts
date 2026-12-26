import type { Locale } from "./api";

/** Minutes from midnight; empty is a closed day, null is a day not planned yet. */
export type StoreDay = { day: string; intervals: [number, number][] | null };

const local = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "short", timeStyle: "short" });
export const clock = (minutes: number) => `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;

export function dayName(day: string, locale: Locale) {
  return new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { weekday: "long", day: "numeric", month: "numeric", timeZone: "UTC" }).format(new Date(day));
}

export function dayHours({ intervals }: StoreDay, locale: Locale) {
  if (!intervals) return locale === "vi" ? "Chưa có lịch" : "Not planned yet";
  return intervals.map(([from, to]) => `${clock(from)}–${clock(to)}`).join(", ") || (locale === "vi" ? "Đóng cửa" : "Closed");
}

/** Whether a store is open at this moment, and when that changes. */
export function openText(days: StoreDay[], now: Date, locale: Locale) {
  const vi = locale === "vi";
  const [today, time] = local.format(now).split(" ");
  const minute = Number(time.slice(0, 2)) * 60 + Number(time.slice(3));
  const open = days.find(({ day }) => day === today)?.intervals?.find(([from, to]) => from <= minute && minute < to);
  if (open) return vi ? `Đang mở cửa đến ${clock(open[1])}` : `Open until ${clock(open[1])}`;
  for (const { day, intervals } of days) {
    const next = day < today ? undefined : intervals?.find(([from]) => day > today || from > minute);
    if (!next) continue;
    const when = day === today ? (vi ? "hôm nay" : "today") : dayName(day, locale);
    return vi ? `Đang đóng cửa, mở lại ${clock(next[0])} ${when}` : `Closed, opens ${clock(next[0])} ${when}`;
  }
  return vi ? "Chưa có giờ mở cửa sắp tới" : "No opening hours planned";
}
