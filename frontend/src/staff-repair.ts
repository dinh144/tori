import type { Locale } from "./api";

/** Why the finished work was not saved, and from when it can be. */
export function workRefused(cause: unknown, locale: Locale) {
  const { code, detail } = cause as { code?: string; detail?: { minutes?: number; since?: string; allowed_from?: string } };
  const { minutes = 0, since = "", allowed_from = "" } = detail ?? {};
  const text = (en: string, vi: string) => locale === "en" ? en : vi;
  const at = (time: string) => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "medium", timeStyle: "short" }).format(new Date(time));
  // The clock shows whole minutes, so name the first one that is late enough.
  const from = allowed_from && at(new Date(Date.parse(allowed_from) + 59_999).toISOString());
  if (code === "repair_work_over_clock") return text(`Only ${minutes} min have passed since this work could begin (${at(since)}). Enter the minutes really worked, or save this number from ${from}.`, `Mới qua ${minutes} phút kể từ lúc được phép làm (${at(since)}). Hãy nhập đúng số phút đã làm, hoặc lưu số phút này từ ${from}.`);
  if (code === "repair_work_not_begun") return text(`With 0 minutes there is no work to save yet. Enter the minutes worked. From ${from}, the planned start, 0 minutes ends this booking and frees its parts.`, `0 phút thì chưa có việc nào để lưu. Hãy nhập số phút đã làm. Từ ${from}, giờ bắt đầu dự kiến, 0 phút sẽ kết thúc lịch này và trả lại phụ tùng đang giữ.`);
  if (code === "repair_work_over_quote") return text(`The customer approved ${minutes} min. Save at most that, then send a new quote for the rest.`, `Khách đã duyệt ${minutes} phút. Chỉ lưu tối đa số phút đó, rồi gửi báo giá mới cho phần còn lại.`);
  if (code === "repair_work_parts_not_held") return text("More parts were entered than are held for this work. Lower the used quantity.", "Số phụ tùng đã nhập nhiều hơn số đang giữ cho công việc này. Hãy giảm số lượng đã dùng.");
  if (code === "repair_work_minutes_missing") return text("Enter the minutes worked: parts were used or the repair is marked finished.", "Hãy nhập số phút đã làm, vì đã có phụ tùng được dùng hoặc đã chọn “Đã sửa xong”.");
  if (code === "repair_work_not_active") return text("This work was already saved. Reload the page to see it.", "Công việc này đã được lưu trước đó. Hãy tải lại trang để xem.");
  if (code === "repair_work_finished") return text("This repair is finished. It takes no new quote.", "Xe này đã sửa xong, không gửi thêm báo giá được.");
}
