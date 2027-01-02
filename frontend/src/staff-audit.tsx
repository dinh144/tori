import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { formatPrice, orderCode, type Currency, type Locale } from "./api";
import { kindName, kinds, pieces, type Change } from "./change-log-words";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect } from "./components/ui/native-select";
import { useAdminData } from "./staff-request";
import { Loading, Nothing } from "./states";
import { storeName, useStores } from "./use-stores";

const steps: ["submitted" | "approved" | "rejected" | "handover", [string, string]][] = [
  ["submitted", ["chờ quản trị viên duyệt", "waits for an administrator"]],
  ["approved", ["quản trị viên đã duyệt", "approved by an administrator"]],
  ["rejected", ["quản trị viên không duyệt", "refused by an administrator"]],
  ["handover", ["không giao xe mới vì xe cũ không đúng báo giá", "new bike not handed over: the old one was not as quoted"]],
];

const uuid = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

type Entry = Change & { id: number; occurred_at: string; subject_id: string | null;
  refund?: { amount_minor: number; currency: Currency; reason: string | null } | null;
  details?: { old_vnd?: number | null; new_vnd?: number | null; submitted?: 1; approved?: 1; rejected?: 1; handover?: 1; absent?: number; refuse?: 1; return?: 1 } | null };
type AuditPage = { entries: Entry[]; next_before: number | null };

/** What happened to a parcel that nobody took: each step has the same action name. */
function parcelStep(details: Entry["details"], vi: boolean) {
  if (details?.absent) return vi ? `Không gặp khách, lần ${details.absent}` : `Customer missed, visit ${details.absent}`;
  if (details?.refuse) return vi ? "Khách từ chối nhận" : "Refused by the customer";
  if (details?.return) return vi ? "Hàng đã về cửa hàng" : "Back at the store";
}

export function StaffAudit({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const stores = useStores();
  const [filters, setFilters] = useState("");
  const [cursors, setCursors] = useState<number[]>([]);
  const [rangeError, setRangeError] = useState(false);
  const query = new URLSearchParams(filters);
  if (cursors.length) query.set("before", String(cursors.at(-1)));
  const { data, error } = useAdminData<AuditPage>(`/admin/audit?${query}`);

  const amount = (value: number | null | undefined) => value == null ? vi ? "không có" : "none" : formatPrice(value, locale, "VND");

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const params = new URLSearchParams();
    const since = String(form.get("since"));
    const until = String(form.get("until"));
    setRangeError(Boolean(since && until && since > until));
    if (since && until && since > until) return;
    const actor = String(form.get("actor")).trim();
    if (actor) params.set(uuid.test(actor) ? "actor_id" : "actor_email", actor);
    const action = String(form.get("action"));
    if (action) params.set("action", action);
    if (since) params.set("since", new Date(`${since}T00:00:00+07:00`).toISOString());
    if (until) params.set("until", new Date(new Date(`${until}T00:00:00+07:00`).getTime() + 86400000).toISOString());
    setFilters(params.toString());
    setCursors([]);
  }

  return <section className="admin-panel">
    <h1>{vi ? "Nhật ký thay đổi" : "Change log"}</h1>
    <form className="grid gap-2 sm:grid-cols-2" onSubmit={apply}>
      <label>{vi ? "Email hoặc mã người thực hiện" : "Actor email or ID"}<Input name="actor" maxLength={320} /></label>
      <label>{vi ? "Hành động" : "Action"}<NativeSelect name="action">
        <option value="">{vi ? "Tất cả" : "All"}</option>
        {Object.keys(kinds).map((key) => <option key={key} value={key}>{kindName(key, locale)}</option>)}
      </NativeSelect></label>
      <label>{vi ? "Từ ngày (giờ Việt Nam)" : "From date (Vietnam time)"}<Input type="date" name="since" aria-invalid={rangeError || undefined} aria-describedby={rangeError ? "audit-range" : undefined} /></label>
      <label>{vi ? "Đến ngày (giờ Việt Nam)" : "To date (Vietnam time)"}<Input type="date" name="until" aria-invalid={rangeError || undefined} aria-describedby={rangeError ? "audit-range" : undefined} /></label>
      <div><Button type="submit">{vi ? "Lọc" : "Filter"}</Button></div>
    </form>
    {rangeError && <p id="audit-range" role="alert">{vi ? "Ngày kết thúc phải bằng hoặc sau ngày bắt đầu." : "The end date must be on or after the start date."}</p>}
    {error ? <p role="alert">{vi ? "Không thể tải nhật ký." : "Could not load the change log."}</p> : !data ? <Loading locale={locale} rows={8} /> :
      data.entries.length ? <ul className="my-4 grid list-none gap-2 p-0 wrap-anywhere">
        {data.entries.map((entry) => { const store = stores?.find((item) => item.id === entry.store_id); return <li className="admin-panel" key={entry.id}>
          <strong>{kindName(entry.action, locale)}</strong>
          <p><time dateTime={entry.occurred_at}>{new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(entry.occurred_at))}</time></p>
          <p>{pieces(entry, locale).map(({ text, lang }, index) => <span key={index} lang={lang}>{text}</span>)}</p>
          {!entry.changes && !entry.details && <p><small>{vi ? "Mục này được ghi khi nhật ký chưa lưu tên và giá trị trước, sau." : "This entry was written without names and without the values before and after."}</small></p>}
          {entry.subject_id && (!entry.changes || /^(support\.|trade_in\.|account\.delete$|repair\.)/.test(entry.action)) && <p>{vi ? "Mã đối tượng" : "Subject ID"}: {entry.subject_id}</p>}
          {entry.order_id && <p>{vi ? "Đơn hàng" : "Order"}: <Link to={`/admin/orders/${entry.order_id}`}>{orderCode(entry.order_id)}</Link></p>}
          {entry.refund && <p>{vi ? "Hoàn tiền" : "Refund"}: {[formatPrice(entry.refund.amount_minor, locale, entry.refund.currency), entry.refund.reason === "[deleted]" ? vi ? "lý do đã được xóa cùng tài khoản" : "reason removed with the account" : entry.refund.reason].filter(Boolean).join(" · ")}</p>}
          {entry.store_id !== null && <p>{vi ? "Cửa hàng" : "Store"}: {store ? storeName(store, locale) : entry.store_id}</p>}
          {parcelStep(entry.details, vi) && <p>{parcelStep(entry.details, vi)}</p>}
          {entry.details?.new_vnd !== undefined && ((entry.details.old_vnd ?? entry.details.new_vnd) != null || steps.some(([key]) => entry.details?.[key])) && <p>{vi ? "Khoản thu cũ" : "Trade-in credit"}: {amount(entry.details.old_vnd)} → {amount(entry.details.new_vnd)}{steps.map(([key, names]) => entry.details?.[key] && ` · ${names[vi ? 0 : 1]}`)}</p>}
        </li>; })}
      </ul> : <Nothing next={vi ? "Đổi khoảng ngày hoặc bộ lọc rồi tìm lại." : "Change the dates or filters and search again."}>{vi ? "Không có thay đổi." : "No changes found."}</Nothing>}
    <div className="flex flex-wrap gap-2">
      <Button variant="outline" disabled={!cursors.length} onClick={() => setCursors(cursors.slice(0, -1))}>{vi ? "Trang trước" : "Previous"}</Button>
      <Button variant="outline" disabled={!data?.next_before} onClick={() => { if (data?.next_before) setCursors([...cursors, data.next_before]); }}>{vi ? "Trang sau" : "Next"}</Button>
    </div>
  </section>;
}
