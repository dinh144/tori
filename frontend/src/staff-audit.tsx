import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { formatPrice, orderCode, type Currency, type Locale } from "./api";
import { account, kindName, kinds, pieces, type Change } from "./change-log-words";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect } from "./components/ui/native-select";
import { useAdminData } from "./staff-request";
import { ErrorState, Loading, Nothing, PageHeader } from "./states";
import { storeName, useStores } from "./use-stores";
import "./staff-audit.css";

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

/** What was done, for a row that already names the person and the order. */
function deed(entry: Entry, locale: Locale) {
  const actor = `${account(entry.actor_email, entry.actor_id, locale)} `;
  return pieces({ ...entry, order_id: null }, locale).map((piece, index) => index || !piece.text.startsWith(actor) ? piece : { ...piece, text: piece.text.slice(actor.length) });
}

export function StaffAudit({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const stores = useStores();
  const [filters, setFilters] = useState("");
  const [cursors, setCursors] = useState<number[]>([]);
  const [rangeError, setRangeError] = useState(false);
  const [version, setVersion] = useState(0);
  const [datesOpen, setDatesOpen] = useState(false);
  const [dates, setDates] = useState({ since: "", until: "" });
  const query = new URLSearchParams(filters);
  if (cursors.length) query.set("before", String(cursors.at(-1)));
  if (version) query.set("v", String(version));
  const { data, error, refreshing } = useAdminData<AuditPage>(`/admin/audit?${query}`);

  const day = (value: string) => value ? new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(`${value}T00:00:00+07:00`)) : "…";
  const range = dates.since || dates.until ? `${day(dates.since)} – ${day(dates.until)}` : vi ? "Tất cả" : "All";
  const amount = (value: number | null | undefined) => value == null ? vi ? "không có" : "none" : formatPrice(value, locale, "VND");

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const params = new URLSearchParams();
    const since = String(form.get("since"));
    const until = String(form.get("until"));
    setRangeError(Boolean(since && until && since > until));
    if (since && until && since > until) { setDatesOpen(true); return; }
    const actor = String(form.get("actor")).trim();
    if (actor) params.set(uuid.test(actor) ? "actor_id" : "actor_email", actor);
    const action = String(form.get("action"));
    if (action) params.set("action", action);
    if (since) params.set("since", new Date(`${since}T00:00:00+07:00`).toISOString());
    if (until) params.set("until", new Date(new Date(`${until}T00:00:00+07:00`).getTime() + 86400000).toISOString());
    setFilters(params.toString());
    setCursors([]);
  }

  const date = (name: "since" | "until", label: string) => <label>{label}<Input type="date" name={name} value={dates[name]} onChange={(event) => setDates({ ...dates, [name]: event.target.value })}
    aria-invalid={rangeError || undefined} aria-describedby={rangeError ? "audit-range" : undefined} /></label>;

  return <div className="audit-page">
    <PageHeader title={vi ? "Nhật ký thay đổi" : "Change log"} />
    <form className="admin-panel audit-filter" onSubmit={apply}>
      <label>{vi ? "Email hoặc mã người thực hiện" : "Actor email or ID"}<Input name="actor" maxLength={320} /></label>
      <label>{vi ? "Hành động" : "Action"}<NativeSelect name="action">
        <option value="">{vi ? "Tất cả" : "All"}</option>
        {Object.keys(kinds).map((key) => <option key={key} value={key}>{kindName(key, locale)}</option>)}
      </NativeSelect></label>
      <div className="audit-range-toggle"><Button variant="outline" aria-expanded={datesOpen} aria-controls="audit-dates" onClick={() => setDatesOpen(!datesOpen)}>{`${vi ? "Khoảng ngày" : "Date range"}: ${range}`}</Button></div>
      <div id="audit-dates" className="audit-dates" data-open={datesOpen}>
        {date("since", vi ? "Từ ngày (giờ Việt Nam)" : "From date (Vietnam time)")}
        {date("until", vi ? "Đến ngày (giờ Việt Nam)" : "To date (Vietnam time)")}
      </div>
      <Button type="submit">{vi ? "Lọc" : "Filter"}</Button>
      {rangeError && <p id="audit-range" role="alert">{vi ? "Ngày kết thúc phải bằng hoặc sau ngày bắt đầu." : "The end date must be on or after the start date."}</p>}
    </form>
    {error ? <ErrorState title={vi ? "Không tải được nhật ký." : "Could not load the change log."} detail={vi ? "Bộ lọc vẫn được giữ nguyên." : "Your filters are kept."}
      action={<Button loading={refreshing} onClick={() => setVersion(version + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} /> : !data ? <Loading locale={locale} rows={8} /> :
      data.entries.length ? <div className="audit-log">
        <div className="audit-heads" aria-hidden="true">{(vi ? ["Thời gian", "Người thực hiện", "Hành động", "Đơn hàng", "Cửa hàng", "Chi tiết"] : ["Time", "Actor", "Action", "Order", "Store", "Details"]).map((head) => <span key={head}>{head}</span>)}</div>
        <ul>
          {data.entries.map((entry) => { const store = stores?.find((item) => item.id === entry.store_id); return <li key={entry.id}>
            <strong className="audit-action">{kindName(entry.action, locale)}</strong>
            <time className="audit-time" dateTime={entry.occurred_at}>{new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(entry.occurred_at))}</time>
            <p className="audit-actor">{account(entry.actor_email, entry.actor_id, locale)}</p>
            {entry.order_id && <p className="audit-order"><span className="audit-label">{vi ? "Đơn hàng" : "Order"}: </span><Link to={`/admin/orders/${entry.order_id}`}>{orderCode(entry.order_id)}</Link></p>}
            {entry.store_id !== null && <p className="audit-store"><span className="audit-label">{vi ? "Cửa hàng" : "Store"}: </span>{store ? storeName(store, locale) : entry.store_id}</p>}
            <div className="audit-details">
              {/* An action of a newer release has no sentence; its raw name already heads the row. */}
              {kinds[entry.action] && <p className="audit-deed">{deed(entry, locale).map(({ text, lang }, index) => <span key={index} lang={lang}>{text}</span>)}</p>}
              {entry.refund && <p>{vi ? "Hoàn tiền" : "Refund"}: {[formatPrice(entry.refund.amount_minor, locale, entry.refund.currency), entry.refund.reason === "[deleted]" ? vi ? "lý do đã được xóa cùng tài khoản" : "reason removed with the account" : entry.refund.reason].filter(Boolean).join(" · ")}</p>}
              {parcelStep(entry.details, vi) && <p>{parcelStep(entry.details, vi)}</p>}
              {entry.details?.new_vnd !== undefined && ((entry.details.old_vnd ?? entry.details.new_vnd) != null || steps.some(([key]) => entry.details?.[key])) && <p>{vi ? "Khoản thu cũ" : "Trade-in credit"}: {amount(entry.details.old_vnd)} → {amount(entry.details.new_vnd)}{steps.map(([key, names]) => entry.details?.[key] && ` · ${names[vi ? 0 : 1]}`)}</p>}
              {entry.subject_id && (!entry.changes || /^(support\.|trade_in\.|account\.delete$|repair\.)/.test(entry.action)) && <p><small>{vi ? "Mã đối tượng" : "Subject ID"}: {entry.subject_id}</small></p>}
              {!entry.changes && !entry.details && <p><small>{vi ? "Mục này được ghi khi nhật ký chưa lưu tên và giá trị trước, sau." : "This entry was written without names and without the values before and after."}</small></p>}
            </div>
          </li>; })}
        </ul>
      </div> : <Nothing next={vi ? "Đổi khoảng ngày hoặc bộ lọc rồi tìm lại." : "Change the dates or filters and search again."}>{vi ? "Không có thay đổi phù hợp." : "No matching changes."}</Nothing>}
    {!(data && !data.next_before && !cursors.length) && <div className="staff-actions">
      <Button variant="outline" disabled={!cursors.length} onClick={() => setCursors(cursors.slice(0, -1))}>{vi ? "Trang trước" : "Previous"}</Button>
      <Button variant="outline" disabled={!data?.next_before} onClick={() => { if (data?.next_before) setCursors([...cursors, data.next_before]); }}>{vi ? "Trang sau" : "Next"}</Button>
    </div>}
  </div>;
}
