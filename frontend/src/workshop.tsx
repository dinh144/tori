import { embedded } from "./embedded";
import { Suspense, useEffect, useRef, useState } from "react";
import { ChevronRight } from "lucide-react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { formatPrice, type Locale } from "./api";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { useStores } from "./use-stores";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { DeskPicker, PageButtons } from "./staff-desk-controls";
import { ErrorState, Loading, Nothing, PageHeader, Rows, useNavCount, WaitButton } from "./states";
import { useAdminData } from "./staff-request";
import { ViewTabs } from "./view-tabs";
import { saved } from "./staff-saved";
import { NoNamesHint } from "./no-names-hint";
import { ConfirmButton } from "./confirm-button";
import { GuestDone } from "./guest-done";
import { lazyPage } from "./lazy-page";
import { usePageTitle } from "./page-title";
import "./workshop.css";
import "./staff-assessments.css";
import { optionText } from "./variant-choices";

type Text = (english: string, vietnamese: string) => string;
export type Store = { id: number; name_en: string; name_vi: string };
type Availability = { starts_at: string[]; service_revision: number };
export type Booking = { id: string; name: string; name_en?: string; name_vi?: string; store_id: number; store_name_en: string; store_name_vi: string; service_code: string; revision: number; state: string; starts_at: string; ends_at: string; visit?: Record<string, string> | null; reminder_at?: string | null };
type Part = { variant_id: number; lot: string; quantity: number };
type Line = { kind: "labour" | "part"; description: string; amount_vnd: number; minutes: number; part?: Part; fit_evidence_id?: number | null };
type StaffBooking = Booking & { contact: string | null; payment?: Payment };
type Payment = "none" | "due" | "paid" | "refund_due" | "refunded";
type Quote = { version: number; reason: string; starts_at: string | null; total_vnd: number; old_total_vnd: number | null; delta_vnd: number | null;
  previous_accepted_version: number | null; lines: Line[]; added: Line[]; removed: Line[]; decision: string | null; complete: boolean; work_state: string | null; minutes_remaining: number; payment?: Payment; order_id?: string | null; work_booking_id?: string | null; work_revision?: number | null };
type StaffQuote = Quote & { held_parts: Part[]; consumed_parts: Part[] };

// Loaded when a repair is finished: most visits never take money.
const RepairPayment = lazyPage(async () => (await import("./repair-payment")).RepairPayment);
const RepairDue = lazyPage(async () => (await import("./repair-due")).RepairDue);

class ApiError extends Error {
  constructor(public status: number, public code?: string, public detail?: unknown) { super(`${status}: ${code ?? "request_failed"}`); }
}

export async function read<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, options);
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new ApiError(response.status, payload?.detail?.code, payload?.detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}

export function post<T>(path: string, data: object, key?: string): Promise<T> {
  return read(path, { method: "POST", headers: { "Content-Type": "application/json", ...(key ? { "Idempotency-Key": key } : {}) }, body: JSON.stringify(data) });
}

export const language = (locale: Locale): Text => (english, vietnamese) => locale === "en" ? english : vietnamese;
// Repair quotes are paid at the store, in dong.
const money = (locale: Locale, amount: number) => formatPrice(amount, locale, "VND");
const localDay = (time: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit" }).format(time);
const today = () => localDay(new Date());
const nextDay = (day: string) => new Date(Date.parse(day) + 86_400_000).toISOString().slice(0, 10);
const daysAhead = 14;
const clock = (locale: Locale, dateStyle?: "medium") => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { timeZone: "Asia/Ho_Chi_Minh", dateStyle, timeStyle: "short" });
const when = (locale: Locale, date: string, dateStyle?: "medium") => clock(locale, dateStyle).format(new Date(date));

const switchedOff = (text: Text) => text("The workshop is not taking bookings for this service right now.", "Xưởng hiện tạm ngừng nhận lịch cho dịch vụ này.");

export function errorCopy(cause: unknown, text: Text) {
  if (cause instanceof ApiError) {
    if (cause.code === "service_unavailable") return switchedOff(text);
    if (cause.code === "workshop_unavailable") return text("That time is no longer available. Choose another time.", "Khung giờ đó không còn trống. Vui lòng chọn giờ khác.");
    if (cause.code === "assessment_day_limit") return text("This network has booked today's free visits. Book again tomorrow, or message staff on the Support page.", "Mạng này đã đặt hết lượt hẹn miễn phí của hôm nay. Hãy đặt lại vào ngày mai, hoặc nhắn nhân viên ở trang Hỗ trợ.");
    if (cause.code === "assessment_open_limit") return text("You already have two open bookings of this kind. Move or cancel one before booking another.", "Bạn đang có hai lịch loại này chưa xong. Hãy đổi hoặc hủy một lịch trước khi đặt thêm.");
    if (cause.code === "test_ride_unavailable") return text("This bike is no longer on the floor at that store. Choose another bike or store.", "Cửa hàng này không còn mẫu xe đó để thử. Hãy chọn xe hoặc cửa hàng khác.");
    if (cause.code === "first_service_unavailable") return text("This bike has no free first-year service left to book.", "Xe này không còn lượt bảo dưỡng năm đầu miễn phí để đặt.");
    if (cause.code === "visit_after_deadline") return text("The free service ends before that time. Choose an earlier date.", "Lượt bảo dưỡng miễn phí hết hạn trước giờ đó. Hãy chọn ngày sớm hơn.");
    if (cause.status === 422) return text("Check the phone number or email and the time, then try again.", "Hãy kiểm tra số điện thoại hoặc email và giờ hẹn rồi thử lại.");
    if (cause.code === "staff_reschedule_required") return text("Contact the workshop to move an appointment within 24 hours.", "Vui lòng liên hệ xưởng để dời lịch trong vòng 24 giờ trước hẹn.");
    if (cause.code === "test_ride_move_limit") return text("You have moved this test ride 3 times, the most you can do online. Message the store on the Support page to move it again.", "Bạn đã đổi lịch thử xe này 3 lần, mức tối đa khi tự đổi. Hãy nhắn cửa hàng ở trang Hỗ trợ để đổi tiếp.");
    if (cause.code === "repair_quote_changed") return text("The quote changed. Review the current version before deciding.", "Báo giá đã thay đổi. Hãy xem phiên bản hiện tại trước khi quyết định.");
    if (cause.code === "repair_parts_unavailable" || cause.code === "repair_fit_unavailable") return text("The listed parts could not be confirmed. Ask the workshop to update the quote.", "Chưa thể xác nhận phụ tùng trong báo giá. Hãy yêu cầu xưởng cập nhật.");
    if (cause.code === "repair_work_report_required") return text("Record completed minutes and used parts before issuing a new quote.", "Hãy ghi số phút đã làm và phụ tùng đã dùng trước khi gửi báo giá mới.");
    if (cause.status === 429) return text("Too many requests. Wait one minute and try again.", "Có quá nhiều yêu cầu. Hãy đợi một phút rồi thử lại.");
    if (cause.status === 401 || cause.status === 403) return text("You don’t have access to this page or action.", "Bạn không có quyền truy cập trang hoặc thao tác này.");
  }
  return text("We couldn’t complete that request. Refresh and try again.", "Không thể hoàn tất yêu cầu. Hãy tải lại trang rồi thử lại.");
}

export function SlotPicker({ locale, service, stores, storeId, bookingId, from, askContact, onPick, busy, action, onBikeUnavailable }: { locale: Locale; service: string; stores: Store[]; storeId?: number; bookingId?: string; from?: string; askContact?: boolean; onPick: (store: number, start: string, revision: number, contact: string) => Promise<void>; busy: boolean; action?: string; onBikeUnavailable?: () => void }) {
  const text = language(locale);
  const newRide = onBikeUnavailable !== undefined;
  const [pickedStore, setStore] = useState(stores[0]?.id ?? 0);
  const store = storeId ?? pickedStore;
  const firstDay = () => from && localDay(new Date(from)) > today() ? localDay(new Date(from)) : today();
  const [day, setDay] = useState(firstDay);
  const [picked, setPicked] = useState(false);
  const [ahead, setAhead] = useState(daysAhead);
  const [slots, setSlots] = useState<Availability>();
  const [chosen, setChosen] = useState("");
  const [contact, setContact] = useState("");
  const [contactError, setContactError] = useState("");
  const [missingTime, setMissingTime] = useState(false);
  const [error, setError] = useState<unknown>();
  const [loadError, setLoadError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const contactField = useRef<HTMLInputElement>(null);
  const times = useRef<HTMLFieldSetElement>(null);
  const contactLabel = text("Phone number or email, so the store can reach you", "Số điện thoại hoặc email để cửa hàng liên hệ");
  const lostSlot = newRide && error instanceof ApiError && error.code === "workshop_unavailable";
  useEffect(() => {
    const controller = new AbortController();
    setSlots(undefined); setChosen(""); setError(undefined); setLoadError(false); setMissingTime(false);
    if (store && day) read<Availability>(`/workshop/availability?${new URLSearchParams({ store_id: String(store), day, service, ...(bookingId ? { booking_id: bookingId } : {}) })}`, { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.starts_at.length || !ahead) return setSlots(result);
        setAhead(ahead - 1); setDay(ahead > 1 ? nextDay(day) : firstDay());
      })
      .catch((cause) => { if (!controller.signal.aborted) { setError(cause); setLoadError(true); } });
    return () => controller.abort();
  }, [store, day, service, bookingId, attempt]);
  return <form className="workshop-panel workshop-form" onSubmit={async (event) => {
    event.preventDefault();
    if (busy || !slots || lostSlot) return;
    if (newRide && !chosen) {
      setMissingTime(true);
      times.current?.querySelector("input")?.focus();
      return;
    }
    if (!chosen) return;
    const value = contact.trim();
    if (newRide && !/^(?:\+?[0-9][0-9 .()-]{7,19}|[^\s@]+@[^\s@]+[.。．｡][^\s@]+)$/u.test(value)) {
      setContactError(value ? text("Check your phone number or email", "Kiểm tra số điện thoại hoặc email") : text("Enter a phone number or email", "Nhập số điện thoại hoặc email"));
      contactField.current?.focus();
      return;
    }
    setError(undefined);
    try { await onPick(store, chosen, slots.service_revision, value); }
    catch (cause) {
      setError(cause);
      if (newRide && cause instanceof ApiError && cause.code === "test_ride_unavailable") requestAnimationFrame(() => onBikeUnavailable?.());
      if (newRide && cause instanceof ApiError && cause.status === 422) contactField.current?.focus();
    }
  }}>
    <div className="workshop-fields">
      {storeId === undefined && <label>{text("Store", "Cửa hàng")}<select value={store} onChange={(event) => {
        setStore(Number(event.target.value));
        if (!picked) { setAhead(daysAhead); setDay(firstDay()); }
      }}>{stores.map((item) => <option key={item.id} value={item.id}>{item[`name_${locale}`]}</option>)}</select></label>}
      <label>{text("Date", "Ngày hẹn")}<Input type="date" aria-label={newRide ? text("Date", "Ngày hẹn") : undefined} min={today()} value={day} onChange={(event) => { setPicked(true); setAhead(0); setDay(event.target.value); }} required />
        {newRide && day && <span className="test-ride-date">{new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "full", timeZone: "UTC" }).format(new Date(day))}</span>}
      </label>
      {newRide ? <fieldset ref={times} aria-describedby={missingTime ? "test-ride-time-error" : undefined}>
        <legend>{text("Vietnam time", "Giờ Việt Nam")}</legend>
        {slots?.starts_at.length ? <div className="test-ride-times">{slots.starts_at.map((slot) => <label key={slot}>
          <input type="radio" name="test-ride-time" value={slot} checked={chosen === slot} onChange={() => { setChosen(slot); setMissingTime(false); }} />
          <span>{when(locale, slot)}</span>
        </label>)}</div> : null}
        {!slots && day && !loadError && <p role="status">{text("Loading available times…", "Đang tải giờ trống…")}</p>}
        {slots?.starts_at.length === 0 && <p role="status">{text("No times left. Pick another day.", "Ngày này đã kín. Hãy chọn ngày khác.")}</p>}
        {missingTime && <p id="test-ride-time-error" role="alert">{text("Choose a test ride time", "Chọn giờ thử xe")}</p>}
      </fieldset> : <label>{text("Time (Vietnam)", "Giờ Việt Nam")}<select value={chosen} onChange={(event) => setChosen(event.target.value)} required disabled={!slots?.starts_at.length}>
        <option value="">{slots || error != null || !day ? text("Choose a time", "Chọn khung giờ") : text("Loading times…", "Đang tải giờ…")}</option>{slots?.starts_at.map((slot) => <option key={slot} value={slot}>{when(locale, slot)}</option>)}
      </select></label>}
      {askContact && (newRide ? <div className="workshop-contact">
        <label>{contactLabel}<Input ref={contactField} value={contact} onChange={(event) => { setContact(event.target.value); setContactError(""); }} maxLength={254}
          aria-required="true" aria-invalid={!!contactError || undefined}
          aria-describedby={contactError ? "test-ride-contact-help test-ride-contact-error" : "test-ride-contact-help"} /></label>
        <p id="test-ride-contact-help">{text("Use email to get a reminder.", "Dùng email để nhận thư nhắc lịch.")}</p>
        {contactError && <p role="alert" id="test-ride-contact-error">{contactError}</p>}
      </div> : <label>{contactLabel}<Input value={contact} onChange={(event) => setContact(event.target.value)} maxLength={254} required /></label>)}
    </div>
    {!newRide && slots?.starts_at.length === 0 && <p role="status">{text("No available times on this date.", "Không còn khung giờ trống trong ngày này.")}</p>}
    {error != null && <p role="alert">{bookingId && slots ? <>{text("Could not update booking.", "Không cập nhật được lịch hẹn.")} </> : null}{newRide && loadError ? text("Couldn’t load times", "Không tải được giờ trống") : newRide && lostSlot ? text("This time is taken", "Giờ này đã kín") : errorCopy(error, text)}
      {(!newRide || loadError || lostSlot) && <> <button type="button" onClick={() => setAttempt(attempt + 1)}>{loadError && newRide ? text("Reload times", "Tải lại giờ") : text("Refresh times", "Cập nhật giờ")}</button></>}
    </p>}
    <WaitButton type="submit" busy={busy} disabled={newRide ? !slots?.starts_at.length || lostSlot : !chosen}>{busy && newRide ? text("Booking…", "Đang đặt lịch…") : action ?? text("Confirm time", "Xác nhận giờ hẹn")}</WaitButton>
  </form>;
}

export const bookingStates: Record<string, [string, string]> = {
  booked: ["Booked", "Đã đặt"], checked_in: ["Checked in", "Đã tiếp nhận"], completed: ["Completed", "Đã hoàn tất"],
  cancelled_by_customer: ["Cancelled", "Đã hủy"], cancelled_by_shop: ["Cancelled by shop", "Xưởng đã hủy"],
  no_show: ["Missed", "Vắng mặt"], corrected: ["Corrected", "Đã điều chỉnh"], released: ["Released", "Đã giải phóng"],
};

const paymentStates: Record<string, [string, string]> = {
  due: ["Not paid", "Chưa thu"], paid: ["Paid", "Đã thu"], refund_due: ["Refund due", "Chờ hoàn tiền"], refunded: ["Refunded", "Đã hoàn tiền"],
};

function partIdentity(part: Part, text: Text) {
  return `${text("Variant", "Biến thể")} #${part.variant_id} · ${text("Lot", "Lô hàng")} ${part.lot}`;
}

function QuoteSummary({ locale, quote, staff = false }: { locale: Locale; quote: Quote; staff?: boolean }) {
  const text = language(locale);
  const list = (lines: Line[]) => <ul>{lines.map((line, index) => <li key={index}>
    {line.description || text("Description pending", "Chưa có mô tả")} · {money(locale, line.amount_vnd)}
    {line.part ? <> · ×{line.part.quantity}{staff && <> · {partIdentity(line.part, text)} · {line.fit_evidence_id != null
      ? `${text("Fit evidence", "Bằng chứng lắp vừa")} #${line.fit_evidence_id}`
      : text("No fit evidence recorded", "Chưa ghi nhận bằng chứng lắp vừa")}</>}</> : ` · ${line.minutes} ${text("min", "phút")}`}
  </li>)}</ul>;
  return <>
    <p className="workshop-kicker">{text("Version", "Phiên bản")} {quote.version}</p>
    <p>{quote.reason}</p>
    <h3>{text("Scope and price", "Công việc và chi phí")}</h3>{list(quote.lines)}
    {quote.previous_accepted_version !== null && <>
      <p>{text("Last approved version", "Phiên bản đã duyệt gần nhất")} {quote.previous_accepted_version} · {money(locale, quote.old_total_vnd ?? 0)}</p>
      <h3>{text("Added", "Bổ sung")}</h3>{quote.added.length ? list(quote.added) : <p>{text("None", "Không có")}</p>}
      <h3>{text("Removed", "Đã bỏ")}</h3>{quote.removed.length ? list(quote.removed) : <p>{text("None", "Không có")}</p>}
      <p>{text("Price change", "Chênh lệch giá")}: {money(locale, quote.delta_vnd ?? 0)}</p>
    </>}
    <p><strong>{text("Total", "Tổng cộng")}: {money(locale, quote.total_vnd)}</strong> · {text("Pay at the store", "Thanh toán tại cửa hàng")}</p>
    {quote.starts_at && quote.work_state !== "finished" && <p>{text("Proposed start (Vietnam)", "Giờ bắt đầu dự kiến (Việt Nam)")}: {when(locale, quote.starts_at, "medium")} · {quote.minutes_remaining} {text("min remaining", "phút còn lại")}</p>}
    <p role="status">{quote.decision === "refused" ? text("Declined. This work is not authorized.", "Đã từ chối. Xưởng không được làm công việc này.") :
      quote.decision === "accepted" ? (staff ? text("The customer approved this version.", "Khách đã duyệt phiên bản này.") : text("You approved this exact version.", "Bạn đã duyệt đúng phiên bản này.")) :
      !quote.complete ? text("Scope incomplete. Approval is unavailable.", "Phạm vi chưa đầy đủ. Chưa thể duyệt báo giá.") : text("Awaiting a decision for this version.", "Phiên bản này đang chờ quyết định.")}</p>
    {quote.work_state === "paused" && <p>{text("Work paused. A new quote is needed before work resumes.", "Xưởng đã tạm dừng. Cần báo giá mới trước khi tiếp tục.")}</p>}
    {quote.work_state === "finished" && <p>{text("Repair finished.", "Đã sửa xong.")}</p>}
  </>;
}

/** Null while the visit has no quote. */
const readQuote = <View extends Quote = Quote>(path: string, signal?: AbortSignal) => read<View | null>(`${path}/quote`, { signal });

export function WorkshopBooking({ locale }: { locale: Locale }) {
  const text = language(locale);
  const { id } = useParams();
  const stores = useStores();
  const path = `/bookings/${id}`;
  const [booking, setBooking] = useState<Booking>();
  const [quote, setQuote] = useState<Quote | null>(null);
  const [loadError, setLoadError] = useState<unknown>();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [move, setMove] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const refresh = async () => {
    const current = await read<Booking>(path);
    setBooking(current);
    if (current.service_code === "repair-assessment") setQuote(await readQuote(path));
  };
  useEffect(() => {
    const controller = new AbortController();
    setBooking(undefined); setQuote(null); setLoadError(undefined); setError(undefined); setMove(false);
    read<Booking>(path, { signal: controller.signal }).then(async (current) => {
      if (controller.signal.aborted) return;
      setBooking(current);
      if (current.service_code === "repair-assessment") {
        try {
          const currentQuote = await readQuote(path);
          if (!controller.signal.aborted) setQuote(currentQuote);
        } catch (cause) {
          if (!controller.signal.aborted) setError(cause);
        }
      }
    }).catch((cause) => { if (!controller.signal.aborted) setLoadError(cause); });
    return () => controller.abort();
  }, [path, attempt]);
  const testRide = booking?.service_code === "test-ride";
  const storeCode = testRide && stores?.find((store) => store.id === booking.store_id)?.code;
  const title = testRide ? text("Test ride booking", "Lịch thử xe") : text("Workshop booking", "Lịch hẹn xưởng");
  const ownerRequired = loadError instanceof ApiError && loadError.code === "order_owner_sign_in_required";
  const refused = loadError instanceof ApiError && [401, 403, 404, 422].includes(loadError.status);
  const refusedTitle = text("Can’t open this booking", "Không mở được lịch hẹn");
  const refusedHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (refused && !ownerRequired) refusedHeading.current?.focus(); }, [refused, ownerRequired]);
  usePageTitle(refused ? refusedTitle : booking && title);
  const act = async (callback: () => Promise<void>) => {
    setBusy(true); setError(undefined);
    try { await callback(); } catch (cause) { setError(cause); }
    finally { setBusy(false); }
  };
  const backTo = testRide ? `/test-ride${storeCode ? `?${new URLSearchParams({ store: storeCode })}` : ""}` : "/workshop";
  const backLabel = testRide ? text("Back to test rides", "Quay lại đặt lịch thử xe") : text("Back to workshop", "Quay lại xưởng");
  const completed = booking?.state === "completed";
  const heading = embedded ? <h1 className="sr-only">{title}</h1> : <PageHeader title={title} />;
  if (!booking) return <section className="workshop-page booking-recovery">
    {ownerRequired ? <>{heading}<NeedsAccount text={text} /></>
      : refused ? <>
        <PageHeader title={refusedTitle} headingRef={refusedHeading} description={text("Check the link or contact the store.", "Kiểm tra lại liên kết hoặc liên hệ cửa hàng.")} />
        <div className="workshop-actions"><Button render={<Link to="/support" />}>{text("Contact support", "Liên hệ hỗ trợ")}</Button>{!embedded && <Link to={backTo}>{backLabel}</Link>}</div>
      </> : loadError != null ? <>
        {heading}
        <ErrorState title={text("Couldn’t load booking", "Chưa tải được lịch hẹn")} action={<Button variant="outline" onClick={() => setAttempt(attempt + 1)}>{text("Try again", "Thử lại")}</Button>} />
      </> : <>
        {heading}
        <p role="status">{text("Loading booking…", "Đang tải lịch hẹn…")}</p><Rows count={3} />
      </>}
  </section>;
  return <section className="workshop-page workshop-booking" aria-label={title}>
    {!completed && !embedded && <Link className="workshop-booking-back" to={backTo}>{backLabel}</Link>}
    {heading}
    {error instanceof ApiError && error.code === "order_owner_sign_in_required" ? <NeedsAccount text={text} />
      : error != null && <><p role="alert">{errorCopy(error, text)}</p>
        <WaitButton variant="outline" busy={busy} onClick={() => act(refresh)}>{text("Reload appointment", "Tải lại lịch hẹn")}</WaitButton></>}
    <article className="workshop-panel workshop-booking-record">
      <div className="workshop-booking-heading">
        <h2>{booking[`name_${locale}`] || booking.name}</h2>
        <p role="status">{bookingStates[booking.state] ? text(...bookingStates[booking.state]) : text("Pending", "Đang chờ")}</p>
      </div>
      <div className="workshop-booking-when">
        <p>{clock(locale, "medium").formatRange(new Date(booking.starts_at), new Date(booking.ends_at))}</p>
        <p>{text("Vietnam time", "Giờ Việt Nam")}</p>
        <p>{booking[`store_name_${locale}`]}</p>
      </div>
      {booking.visit && <p>{[booking.visit[`name_${locale}`] ?? booking.visit.name, options(booking.visit, locale)].filter(Boolean).join(" · ")}</p>}
      {booking.service_code === "test-ride" && <p>{text("Free.", "Miễn phí.")}</p>}
      {booking.service_code === "test-ride" && booking.state === "booked" && booking.reminder_at && <p>{text("A reminder email is scheduled for", "Thư nhắc lịch hẹn sẽ gửi vào")} {when(locale, booking.reminder_at, "medium")} ({text("Vietnam time", "giờ Việt Nam")}).</p>}
      {booking.service_code === "test-ride" && (booking.state === "cancelled_by_customer" || booking.state === "cancelled_by_shop") && <p>{text("No reminder email will be sent for this cancelled ride.", "Thư nhắc cho lịch thử xe đã hủy này sẽ không được gửi.")}</p>}
      {booking.service_code === "first-year-service" && <p>{text("Free first-year service. A missed visit uses it unless the store corrects it.", "Bảo dưỡng năm đầu miễn phí. Nếu vắng mặt, lượt này được tính là đã dùng trừ khi cửa hàng điều chỉnh.")}</p>}
      {booking.state === "booked" && <div className="workshop-actions">
        <Button variant={quote?.complete && !quote.decision ? "outline" : "default"} type="button" disabled={busy} aria-expanded={move} onClick={() => setMove(!move)}>{text("Reschedule", "Đổi lịch")}</Button>
        <ConfirmButton locale={locale} disabled={busy} label={text("Cancel booking", "Hủy lịch hẹn")} keep={text("Keep booking", "Giữ lịch hẹn")}
          title={text("Cancel this booking?", "Hủy lịch hẹn này?")}
          text={text("This time opens up for others. To come after all, you need a new booking.", "Khung giờ này sẽ mở lại cho người khác. Nếu vẫn muốn đến, bạn cần đặt lịch mới.")}
          onConfirm={() => void act(async () => setBooking(await post<Booking>(`${path}/cancel`, { revision: booking.revision })))} />
      </div>}
    </article>
    {move && booking.state === "booked" && <SlotPicker locale={locale} service={booking.service_code} stores={[]} storeId={booking.store_id} bookingId={booking.id} from={booking.starts_at} busy={busy} onPick={async (_, starts_at) => {
        setBusy(true); try { setBooking(await post<Booking>(`${path}/reschedule`, { revision: booking.revision, starts_at })); setMove(false); } finally { setBusy(false); }
    }} />}
    {booking.service_code === "repair-assessment" && <article className="workshop-panel">
      <h2>{text("Repair quote", "Báo giá sửa chữa")}</h2>
      {quote ? <><QuoteSummary locale={locale} quote={quote} />
      {quote.payment && quote.payment !== "none" && <Suspense fallback={null}><RepairDue locale={locale} payment={quote.payment} total={quote.total_vnd} order={quote.order_id} /></Suspense>}
      {!quote.decision && <div className="workshop-actions">
        <WaitButton busy={busy} disabled={!quote.complete} onClick={() => act(async () => {
          try { setQuote(await post<Quote>(`${path}/consent`, { version: quote.version, decision: "accepted" })); }
          catch (cause) { await refresh(); throw cause; }
        })}>{text("Approve version", "Duyệt phiên bản")} {quote.version}</WaitButton>
        <WaitButton variant="outline" busy={busy} onClick={() => act(async () => {
          try { setQuote(await post<Quote>(`${path}/consent`, { version: quote.version, decision: "refused" })); }
          catch (cause) { await refresh(); throw cause; }
        })}>{text("Decline version", "Từ chối phiên bản")} {quote.version}</WaitButton>
      </div>}</> : <p>{text("No quote yet. The workshop will inspect the bike first.", "Chưa có báo giá. Xưởng sẽ kiểm tra xe trước.")}</p>}
      <WaitButton variant="outline" busy={busy} onClick={() => act(refresh)}>{text("Refresh booking", "Cập nhật lịch hẹn")}</WaitButton>
    </article>}
    {completed && !embedded && <Link className="button button-line workshop-booking-back" to={backTo}>{backLabel}</Link>}
    <GuestDone locale={locale} />
  </section>;
}

/** `refused` comes from the staff pages, so customers do not load its texts. */
export function AssessmentDesk({ locale, admin, refused }: { locale: Locale; admin: boolean; refused: Refused }) {
  const [params] = useSearchParams();
  const linked = params.get("visit");
  return <AssessmentWorkspace key={linked ?? ""} locale={locale} admin={admin} refused={refused} linked={linked} />;
}

const assessmentsPath = "/admin/workshop/assessments";
const assessmentPageSize = 50;

function AssessmentWorkspace({ locale, admin, refused, linked }: { locale: Locale; admin: boolean; refused: Refused; linked: string | null }) {
  const text = language(locale);
  // A link from a finished repair names its visit, even when it is outside the current page.
  const [opened, setOpened] = useState<StaffBooking | null>();
  const [view, setView] = useState(linked ? "completed" : "active");
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [linkRevision, setLinkRevision] = useState(0);
  const list = useAdminData<StaffBooking[]>(`${assessmentsPath}?view=${view}&offset=${offset}&v=${revision}`);
  const direct = useAdminData<StaffBooking[]>(linked && opened === undefined
    ? `${assessmentsPath}?view=completed&visit=${encodeURIComponent(linked)}&v=${linkRevision}` : null);
  const selected = opened === undefined ? direct.data?.[0] : opened;
  const showDirect = !!linked && opened === undefined && !selected;
  const detail = useRef<HTMLHeadingElement>(null);
  const origin = useRef<HTMLButtonElement>(null);
  const visits = useRef<HTMLDivElement>(null);
  const restore = useRef(false);
  const grouped = new Map<string, StaffBooking[]>();
  for (const booking of list.data ?? []) {
    const day = localDay(new Date(booking.starts_at));
    const group = grouped.get(day);
    if (group) group.push(booking);
    else grouped.set(day, [booking]);
  }
  const date = new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", {
    timeZone: "Asia/Ho_Chi_Minh", weekday: "long", day: "numeric", month: "short", year: "numeric",
  });
  useNavCount("workshop/assessments", view === "active" && !offset && list.data && list.data.length < assessmentPageSize ? list.data.length : undefined);

  useEffect(() => {
    if (selected || showDirect) {
      detail.current?.focus();
    } else if (restore.current) {
      restore.current = false;
      (origin.current?.isConnected ? origin.current : visits.current)?.focus();
    }
  }, [selected?.id, showDirect]);

  const back = () => { restore.current = true; setOpened(null); };
  const retry = text("Retry", "Thử lại");
  const loading = <><p role="status">{text("Loading visits…", "Đang tải lịch hẹn…")}</p><Rows count={3} /></>;
  const problem = text("Could not load visits", "Không tải được lịch hẹn");
  const reload = () => setRevision((value) => value + 1);
  const listWaiting = list.refreshing && list.error;
  const linkWaiting = direct.refreshing || (!direct.data && !direct.error);
  const backButton = <Button variant="link" onClick={back}>{text("Back to visits", "Về danh sách lịch hẹn")}</Button>;

  return <section className="workshop-page staff-assessments" data-visit-open={!!selected || showDirect}>
    <PageHeader title={text("Free visits", "Lịch hẹn miễn phí")} />
    <div className="staff-assessment-tabs">
      <ViewTabs label={text("Which bookings", "Nhóm lịch hẹn")} value={view} choose={(value) => { setView(value); setOffset(0); }}
        views={[["active", text("To do", "Cần làm")], ["completed", text("Inspected", "Đã kiểm tra")], ["closed", text("Cancelled or missed", "Đã hủy hoặc vắng")]]}>
        <div className="staff-assessment-list" ref={visits} tabIndex={-1}>
          {list.error && !listWaiting ? <ErrorState title={problem}
            detail={list.status === 401 || list.status === 403 ? errorCopy(new ApiError(list.status), text) : undefined}
            action={<Button variant="outline" onClick={reload}>{retry}</Button>} />
            : !list.data ? loading : !list.data.length && <Nothing next={text("Choose another list above.", "Chọn nhóm lịch hẹn khác ở trên.")}>
              {text("No visits in this view", "Không có lịch hẹn trong nhóm này")}
            </Nothing>}
          {[...grouped].map(([day, bookings]) => <div key={day} className="staff-assessment-day">
            <h2><time dateTime={day}>{date.format(new Date(bookings[0].starts_at))}</time></h2>
            <ul className="record-list">{bookings.map((booking) => <li key={booking.id}>
              <button className="staff-assessment-row" type="button" aria-pressed={selected?.id === booking.id} onClick={(event) => {
                origin.current = event.currentTarget;
                setOpened(booking);
                if (selected?.id === booking.id) detail.current?.focus();
              }}>
                <span className="sr-only">{text("Open booking", "Mở lịch hẹn")}</span>
                <time dateTime={booking.starts_at}>{when(locale, booking.starts_at)}</time>
                <span className="staff-assessment-row-copy">
                  <strong>{booking[`name_${locale}`] || booking.name || text("Visit", "Lịch hẹn")}</strong>
                  <span>{booking.contact ?? booking.id.slice(0, 8)}</span>
                  <span>{bookingStates[booking.state] ? text(...bookingStates[booking.state]) : text("Pending", "Đang chờ")}
                    {booking.payment && paymentStates[booking.payment] && <> · <strong>{text(...paymentStates[booking.payment])}</strong></>}
                  </span>
                </span>
                <ChevronRight aria-hidden="true" />
              </button>
            </li>)}</ul>
          </div>)}
          {list.data && (offset > 0 || list.data.length === assessmentPageSize) && <PageButtons locale={locale} offset={offset} go={setOffset} size={assessmentPageSize} more={list.data.length === assessmentPageSize} />}
        </div>
      </ViewTabs>
      <div className="staff-assessment-detail" data-idle={!selected && !showDirect}>
        {selected ? <AssessmentEditor key={selected.id} locale={locale} admin={admin} refused={refused} initial={selected} onChange={reload} title={detail} back={backButton} />
          : showDirect ? <article className="workshop-panel">
            {backButton}
            <h2 ref={detail} tabIndex={-1}>{text("Booking", "Lịch hẹn")}</h2>
            {linkWaiting ? loading : direct.error ? <ErrorState title={problem}
              detail={direct.status === 401 || direct.status === 403 ? errorCopy(new ApiError(direct.status), text) : undefined}
              action={<Button variant="outline" onClick={() => setLinkRevision((value) => value + 1)}>{retry}</Button>} />
              : <Nothing>{text("Booking unavailable", "Không tìm thấy lịch hẹn")}</Nothing>}
          </article> : !!list.data?.length && <Nothing>{text("Select a visit", "Chọn một lịch hẹn")}</Nothing>}
      </div>
    </div>
  </section>;
}

type Refused = (cause: unknown, locale: Locale) => string | undefined;

function AssessmentEditor({ locale, admin, refused, initial, onChange, title, back }: { locale: Locale; admin: boolean; refused: Refused; initial: StaffBooking; onChange: () => void; title: React.Ref<HTMLHeadingElement>; back: React.ReactNode }) {
  const text = language(locale);
  const path = `/admin/bookings/${initial.id}`;
  const [booking, setBooking] = useState<Booking>(initial);
  const [quote, setQuote] = useState<StaffQuote | null>();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [lines, setLines] = useState<Line[]>([]);
  const [start, setStart] = useState("");
  const [quoteProblem, setQuoteProblem] = useState("");
  const repair = initial.service_code === "repair-assessment";
  const [quoteRead, setQuoteRead] = useState<{ error: unknown }>();
  const [quoteAttempt, setQuoteAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    if (repair) void readQuote<StaffQuote>(path, controller.signal).then((value) => {
      if (!controller.signal.aborted) setQuote(value);
    }, (cause: unknown) => {
      if (!controller.signal.aborted) setQuoteRead({ error: cause });
    });
    else setQuote(null);
    return () => controller.abort();
  }, [path, repair, quoteAttempt]);
  const act = async (callback: () => Promise<void>) => {
    setBusy(true); setError(undefined); setQuoteProblem("");
    try { await callback(); saved(text("Saved.", "Đã lưu.")); } catch (cause) { setError(cause); }
    finally { setBusy(false); }
  };
  // What the server asks of a version before the customer can approve it; it may still be sent without.
  const missing = [
    !start && text("a start time", "giờ bắt đầu sửa"),
    !lines.length && text("labour or a part", "công việc hoặc phụ tùng"),
    lines.some((line) => line.part && line.fit_evidence_id == null) && text("the fit evidence of a part", "bằng chứng lắp vừa của phụ tùng"),
  ].filter(Boolean);
  // A finished repair takes no new quote.
  const finished = quote?.work_state === "finished";
  const editable = repair && booking.state === "completed" && quote !== undefined && !finished;
  return <article className="workshop-panel">
    {back}
    <h2 ref={title} tabIndex={-1}>{repair ? text("Repair assessment", "Đánh giá sửa chữa") : initial[`name_${locale}`] || initial.name} {booking.id.slice(0, 8)}</h2>
    <p className="staff-assessment-identity">
      <time dateTime={booking.starts_at}>{when(locale, booking.starts_at, "medium")}</time>
      <span>{bookingStates[booking.state] ? text(...bookingStates[booking.state]) : text("Pending", "Đang chờ")}</span>
      {initial[`store_name_${locale}`] && <span>{initial[`store_name_${locale}`]}</span>}
    </p>
    {initial.visit && <p>{[initial.visit[`name_${locale}`] ?? initial.visit.name, options(initial.visit, locale), initial.visit.sku].filter(Boolean).join(" · ")}</p>}
    <Link to={`/workshop/bookings/${booking.id}`}>{text("Customer booking link", "Liên kết lịch hẹn cho khách")}</Link>
    <p>{text("Contact", "Liên hệ")}: {initial.contact ?? text("Not recorded", "Chưa có")}</p>
    {error != null && !quoteProblem && <p role="alert">{refused(error, locale) ?? errorCopy(error, text)}</p>}
    {(booking.state === "booked" || booking.state === "checked_in") && <WaitButton busy={busy} onClick={() => act(async () => {
      setBooking(await post<Booking>(`${path}/${booking.state === "booked" ? "check-in" : "complete"}`, { revision: booking.revision })); onChange();
    })}>{booking.state === "booked" ? text("Check in bike", "Tiếp nhận xe") : repair ? text("Complete assessment", "Hoàn tất kiểm tra") : text("Complete visit", "Hoàn tất lịch hẹn")}</WaitButton>}
    {/* Without this a missed appointment stays at the top of the list. */}
    {booking.state === "booked" && Date.now() > Date.parse(booking.starts_at) + 15 * 60_000 && <WaitButton variant="outline" busy={busy} onClick={() => act(async () => {
      setBooking(await post<Booking>(`${path}/no-show`, { revision: booking.revision, reason: text("The customer did not arrive.", "Khách không đến.") })); onChange();
    })}>{text("Customer did not arrive", "Khách không đến")}</WaitButton>}
    {repair && quote === undefined && (quoteRead ? <ErrorState title={text("Could not load the quote", "Không tải được báo giá")}
      detail={errorCopy(quoteRead.error, text)}
      action={<Button variant="outline" onClick={() => { setQuoteRead(undefined); setQuoteAttempt((value) => value + 1); }}>{text("Retry", "Thử lại")}</Button>} />
      : <Loading locale={locale} rows={2} />)}
    {quote && <QuoteSummary locale={locale} quote={quote} staff />}
    {!!quote?.consumed_parts.length && <>
      <h3>{text("Parts already consumed", "Phụ tùng đã sử dụng")}</h3>
      <ul>{quote.consumed_parts.map((part) => <li key={JSON.stringify([part.variant_id, part.lot])}>{partIdentity(part, text)} · ×{part.quantity}</li>)}</ul>
    </>}
    {quote && finished && <Suspense fallback={<Loading locale={locale} rows={2} />}><RepairPayment locale={locale} admin={admin} visit={booking.id} store={booking.store_id} quote={quote}
      reload={async () => { setQuote(await readQuote<StaffQuote>(path)); onChange(); }} /></Suspense>}
    {quote?.decision === "accepted" && quote.work_state !== "finished" && <p>{text("Payment opens when the repair is finished.", "Thu tiền được khi xe đã sửa xong.")}</p>}
    {quote?.work_state === "booked" && <form key={quote.version} className="workshop-panel workshop-form" onSubmit={(event) => {
      event.preventDefault(); const fields = new FormData(event.currentTarget);
      const finished = fields.has("finished");
      const parts = quote.held_parts.map((part, index) => `${partIdentity(part, text)}: ${text("used", "đã dùng")} ${Number(fields.get(`used-${index}`))}/${part.quantity}`);
      if (!window.confirm([finished
        ? text("Finish this repair? The customer can then pay, and no new quote can be sent.", "Hoàn tất sửa xe? Sau đó khách có thể trả tiền và không gửi thêm báo giá được.")
        : text("Pause this repair? The customer must approve a new quote before work resumes.", "Tạm dừng sửa xe? Khách cần duyệt báo giá mới trước khi xưởng làm tiếp."),
      ...parts].join("\n"))) return;
      const used_parts = quote.held_parts.flatMap((part, index) => {
        const quantity = Number(fields.get(`used-${index}`));
        return Array.from({ length: Math.ceil(quantity / 100) }, (_, chunk) => ({ ...part, quantity: Math.min(100, quantity - chunk * 100) }));
      });
      act(async () => { setQuote(await post<StaffQuote>(`${path}/repair-work`, { version: quote.version, minutes_worked: Number(fields.get("minutes")), finished, used_parts })); onChange(); });
    }}>
      <h3>{text("Record actual work", "Ghi công việc đã làm")}</h3>
      <label>{text("Minutes worked", "Số phút đã làm")}<Input name="minutes" type="number" min={0} max={quote.minutes_remaining} defaultValue={0} required /></label>
      {quote.held_parts.length === 0 && <p>{text("No parts currently held for this work.", "Không có phụ tùng nào đang được giữ cho công việc này.")}</p>}
      {quote.held_parts.map((part, index) => <label key={JSON.stringify([part.variant_id, part.lot])}>{text("Used quantity", "Số lượng đã dùng")} · {partIdentity(part, text)} · {text("Held", "Đang giữ")} ×{part.quantity}<Input name={`used-${index}`} type="number" min={0} max={part.quantity} defaultValue={0} /></label>)}
      <label><span><input type="checkbox" name="finished" /> {text("Repair finished (otherwise pause)", "Đã sửa xong (không chọn thì tạm dừng)")}</span></label>
      <WaitButton busy={busy} type="submit">{text("Record work", "Lưu công việc")}</WaitButton>
    </form>}
    {editable && <form className="workshop-panel workshop-form" onSubmit={(event) => {
      event.preventDefault(); const fields = new FormData(event.currentTarget);
      act(async () => {
        try { setQuote(await post<StaffQuote>(`${path}/quotes`, { previous_version: quote?.version ?? 0, reason: fields.get("reason"), starts_at: start ? `${start}:00+07:00` : null, lines })); }
        catch (cause) {
          setQuoteProblem(cause instanceof ApiError && cause.status === 422 ? text("Check the amounts, minutes, parts and start time of the quote, then send it again.", "Hãy kiểm tra số tiền, số phút, phụ tùng và giờ bắt đầu trong báo giá rồi gửi lại.") : errorCopy(cause, text));
          setQuote(await readQuote<StaffQuote>(path));
          throw cause;
        }
      });
    }}>
      <h3>{text("Issue a new quote version", "Gửi phiên bản báo giá mới")}</h3>
      <p>{text("Enter the full scope, including work and parts already used. A new version needs new approval.", "Nhập toàn bộ phạm vi, gồm thời gian và phụ tùng đã sử dụng. Phiên bản mới cần được duyệt lại.")}</p>
      <label>{text("Reason for scope or changes", "Lý do cho phạm vi hoặc thay đổi")}<Input name="reason" maxLength={1000} required /></label>
      <label>{text("Proposed repair start (Vietnam)", "Giờ bắt đầu sửa dự kiến (Việt Nam)")}<Input name="start" type="datetime-local" step={900} value={start} onChange={(event) => setStart(event.target.value)} /></label>
      <div className="workshop-actions">
        <Button type="button" variant="outline" disabled={!quote} onClick={() => setLines(quote?.lines.map((line) => ({ ...line })) ?? [])}>{text("Copy current scope", "Sao chép phạm vi hiện tại")}</Button>
        <Button type="button" variant="outline" disabled={lines.length >= 40} onClick={() => setLines([...lines, { kind: "labour", description: "", amount_vnd: 0, minutes: 15 }])}>{text("Add labour", "Thêm công sửa")}</Button>
        <Button type="button" variant="outline" disabled={lines.length >= 40} onClick={() => setLines([...lines, { kind: "part", description: "", amount_vnd: 0, minutes: 0, part: { variant_id: 0, lot: "", quantity: 1 } }])}>{text("Add part", "Thêm phụ tùng")}</Button>
      </div>
      {lines.map((line, index) => {
        const update = (patch: Partial<Line>) => setLines(lines.map((item, itemIndex) => itemIndex === index ? { ...item, ...patch } : item));
        return <fieldset key={index} className="workshop-fields items-start">
          <legend>{line.kind === "labour" ? text("Labour", "Công sửa") : text("Part", "Phụ tùng")} {index + 1}</legend>
          <div className="grid gap-1">
            <label>{text("Description", "Mô tả")}<Input value={line.description} required pattern=".*\S.*" maxLength={1000} aria-describedby={`line-${index}-hint`} onChange={(event) => update({ description: event.target.value })} /></label>
            <NoNamesHint id={`line-${index}-hint`} locale={locale} />
          </div>
          <label>{text("Line total (VND)", "Thành tiền (VND)")}<Input type="number" min={0} max={1_000_000_000} value={line.amount_vnd} onChange={(event) => update({ amount_vnd: Number(event.target.value) })} /></label>
          {line.part ? <PartFields locale={locale} store={booking.store_id} description={line.description} part={line.part} fit={line.fit_evidence_id} update={update} /> : <label>{text("Minutes", "Số phút")}<Input type="number" min={15} max={240} step={15} value={line.minutes} onChange={(event) => update({ minutes: Number(event.target.value) })} /></label>}
          <Button type="button" variant="outline" className="self-center" onClick={() => setLines(lines.filter((_, itemIndex) => index !== itemIndex))}>{text("Remove line", "Bỏ dòng")}</Button>
        </fieldset>;
      })}
      {!!missing.length && <p>{text("The customer cannot approve this version yet. Missing:", "Khách chưa duyệt được phiên bản này. Còn thiếu:")} {missing.join(", ")}.</p>}
      <WaitButton busy={busy} error={quoteProblem} type="submit">{text("Send new version", "Gửi phiên bản mới")}</WaitButton>
    </form>}
  </article>;
}

type ShelfPart = { variant_id: number; sku: string; name: string; options: Record<string, string>; lot: string; available: number; fit_evidence_id: number | null; fits: string | null };

function PartFields({ locale, store, description, part, fit, update }: { locale: Locale; store: number; description: string; part: Part; fit?: number | null; update: (patch: Partial<Line>) => void }) {
  const text = language(locale);
  return <>
    <DeskPicker<ShelfPart> locale={locale} label={text("Find a part in this store", "Tìm phụ tùng tại cửa hàng này")} placeholder={text("Name, code or bike code", "Tên, mã hoặc mã xe")}
      empty={text("No part in stock matches.", "Không có phụ tùng còn hàng nào khớp.")} limit={20} path={`/admin/repair-parts/${store}?locale=${locale}&`}
      code={(item) => [item.variant_id, item.lot, item.fit_evidence_id ?? ""].join("/")} value={[part.variant_id, part.lot, fit ?? ""].join("/")}
      name={(item) => [item.name, optionText(item.options, locale), item.sku, `${text("Lot", "Lô")} ${item.lot}`, `${text("In stock", "Còn")} ${item.available}`, item.fits ? `${text("Fits", "Lắp vừa")} ${item.fits}` : text("No fit evidence", "Chưa có bằng chứng lắp vừa")].filter(Boolean).join(" · ")}
      onPick={(item) => update({ description: description || item.name, part: { ...part, variant_id: item.variant_id, lot: item.lot }, fit_evidence_id: item.fit_evidence_id ?? undefined })} />
    <label>{text("Exact variant ID", "Mã biến thể chính xác")}<Input type="number" min={1} value={part.variant_id || ""} required onChange={(event) => update({ part: { ...part, variant_id: Number(event.target.value) } })} /></label>
    <label>{text("Stock lot", "Lô hàng")}<Input value={part.lot} required onChange={(event) => update({ part: { ...part, lot: event.target.value } })} /></label>
    <label>{text("Quantity", "Số lượng")}<Input type="number" min={1} max={100} value={part.quantity} required onChange={(event) => update({ part: { ...part, quantity: Number(event.target.value) } })} /></label>
    <label>{text("Reviewed fit evidence ID", "Mã bằng chứng lắp vừa đã duyệt")}<Input type="number" min={1} value={fit ?? ""} onChange={(event) => update({ fit_evidence_id: Number(event.target.value) || undefined })} /></label>
  </>;
}

/** Book a free visit: open a guest session if needed, then post once per choice with a stable key. */
function useVisit(path: string) {
  const navigate = useNavigate();
  const replay = useRef<{ payload: string; key: string } | null>(null);
  return async (body: object) => {
    await post("/bookings/assessment-session", {});
    const payload = JSON.stringify(body);
    if (replay.current?.payload !== payload) replay.current = { payload, key: crypto.randomUUID() };
    const booking = await post<Booking>(path, body, replay.current.key);
    navigate(`/workshop/bookings/${booking.id}`);
  };
}

const options = (item: { size?: string | null; finish?: string | null }, locale: Locale) => optionText({ size: item.size ?? "", finish: item.finish ?? "" }, locale);

type RideBike = { variant_id: number; sku: string; product: string; name_en: string; name_vi: string; size: string | null; finish: string | null; store_id: number };

/** The most rows the API sends when no bike is named (after_sale.most_rides). */
const mostRides = 500;

export function TestRide({ locale }: { locale: Locale }) {
  const text = language(locale);
  const [params] = useSearchParams();
  const product = params.get("product");
  const sku = params.get("sku");
  const stores = useStores();
  const [bikes, setBikes] = useState<RideBike[]>();
  const [error, setError] = useState<unknown>();
  const [store, setStore] = useState(0);
  const [variant, setVariant] = useState(0);
  const [busy, setBusy] = useState(false);
  const variantField = useRef<HTMLLabelElement>(null);
  const book = useVisit("/bookings/test-rides");
  useEffect(() => {
    const controller = new AbortController();
    setBikes(undefined);
    setError(undefined);
    read<RideBike[]>(`/test-rides/bikes${product ? `?${new URLSearchParams({ product })}` : ""}`, { signal: controller.signal })
      .then((rows) => { if (!controller.signal.aborted) setBikes(rows); })
      .catch((cause) => { if (!controller.signal.aborted) setError(cause); });
    return () => controller.abort();
  }, [product]);
  const offeredStores = stores?.filter((item) => bikes?.some((row) => row.store_id === item.id)) ?? [];
  const chosen = offeredStores.find((item) => item.id === store)
    ?? offeredStores.find((item) => item.code === params.get("store"))
    ?? offeredStores.find((item) => item.id === bikes?.find((row) => row.sku === sku)?.store_id)
    ?? offeredStores[0];
  const here = bikes?.filter((bike) => bike.store_id === chosen?.id) ?? [];
  const bike = here.find((item) => item.variant_id === variant) ?? here.find((item) => item.sku === sku) ?? here[0];
  const bikeName = (item: RideBike) => [item[`name_${locale}`], options(item, locale)].filter(Boolean).join(" · ");
  return <section className="workshop-page test-ride-page">
    <PageHeader title={text("Book a test ride", "Đặt lịch thử xe")} description={text("Free · 30 minutes · No account needed", "Miễn phí · 30 phút · Không cần tài khoản")} />
    {error != null && <p role="alert">{errorCopy(error, text)}</p>}
    {(!bikes || !stores) && error == null && <Loading locale={locale} rows={3} />}
    {bikes && stores && (!bike || !chosen ? <Nothing next={<Link to="/bikes">{text("See all bikes", "Xem tất cả xe")}</Link>}>{text("No bikes available to try", "Chưa có xe để thử")}</Nothing> : <div className="test-ride-layout">
      <div className="test-ride-bike">
        <label>{text("Store", "Cửa hàng")}<NativeSelect value={chosen.id} disabled={busy} onChange={(event) => { setStore(Number(event.target.value)); setVariant(0); }}>
          {offeredStores.map((item) => <NativeSelectOption key={item.id} value={item.id}>{item[`name_${locale}`]}</NativeSelectOption>)}
        </NativeSelect></label>
        <label ref={variantField}>{text("Bike and size", "Xe và cỡ")}<NativeSelect value={bike.variant_id} disabled={busy} aria-describedby="test-ride-variant" onChange={(event) => setVariant(Number(event.target.value))}>
          {here.map((item) => <NativeSelectOption key={item.variant_id} value={item.variant_id}>{bikeName(item)}</NativeSelectOption>)}
        </NativeSelect></label>
        <p id="test-ride-variant">{bikeName(bike)}</p>
        {!product && bikes.length >= mostRides && <p>{text("This list shows only the first bikes. For another one, open its page and choose Test ride.", "Danh sách này chỉ gồm các xe đầu tiên. Muốn thử xe khác, hãy mở trang của xe đó rồi chọn Đặt lịch thử xe.")} <Link to="/bikes">{text("See all bikes", "Xem tất cả xe")}</Link></p>}
      </div>
      <SlotPicker locale={locale} service="test-ride" stores={[]} storeId={chosen.id} askContact busy={busy}
        action={text("Confirm test ride", "Xác nhận lịch thử xe")} onBikeUnavailable={() => variantField.current?.querySelector("select")?.focus()}
        onPick={async (store_id, starts_at, service_revision, contact) => {
          setBusy(true);
          try { await book({ store_id, starts_at, service_revision, variant_id: bike.variant_id, contact }); } finally { setBusy(false); }
        }} />
      {chosen.code === "hcmc" && <div className="test-ride-routes">
        <Link to="/routes">{text("See sample rides from the Ho Chi Minh City store.", "Xem cung đường đạp thử từ cửa hàng TP. Hồ Chí Minh.")}</Link>
        <p>{text("These loops take longer than a 30-minute test ride.", "Các vòng này dài hơn buổi thử xe 30 phút.")}</p>
      </div>}
    </div>)}
  </section>;
}

/** The free first-year visit is for the account that owns the order. */
function NeedsAccount({ text }: { text: Text }) {
  return <p>{text("To book, open or cancel this visit, sign in and claim this order for your account.", "Để đặt, mở hoặc hủy lịch này, hãy đăng nhập và thêm đơn hàng này vào tài khoản của bạn.")} <Link to="/account/login">{text("Sign in", "Đăng nhập")}</Link> · <Link to="/account/claim">{text("Claim a guest order", "Thêm đơn hàng vào tài khoản")}</Link></p>;
}

type FirstVisit = { unit_id: string; name: string; size: string | null; received_at: string | null; until: string | null; booking_id: string | null; booking_state: string | null; needs_account?: boolean; can_book: boolean; paused?: boolean };

/** The free first-year service of each bike on an order. */
export function FirstService({ locale, path }: { locale: Locale; path: string }) {
  const text = language(locale);
  const stores = useStores();
  const [units, setUnits] = useState<FirstVisit[]>();
  const [open, setOpen] = useState("");
  const [busy, setBusy] = useState(false);
  const book = useVisit(`${path}/first-service`);
  // An order the visitor cannot open shows its own error; this card then stays away.
  useEffect(() => { read<FirstVisit[]>(`${path}/first-service`).then(setUnits).catch(() => setUnits([])); }, [path]);
  if (!units?.length) return null;
  return <section aria-labelledby="first-service">
    <h2 id="first-service">{text("Free first-year service", "Bảo dưỡng năm đầu miễn phí")}</h2>
    <p>{text("One free workshop service per bike in the first year after you receive it.", "Mỗi xe được một lần bảo dưỡng miễn phí tại xưởng trong năm đầu kể từ ngày nhận xe.")}</p>
    <ul>{units.map((unit) => <li key={unit.unit_id}>
      {[unit.name, options(unit, locale)].filter(Boolean).join(" · ")} · {unit.until ? `${text("Free until", "Miễn phí đến")} ${new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "medium" }).format(new Date(unit.until))}` : text("Starts when you receive the bike", "Bắt đầu khi bạn nhận xe")}
      {unit.booking_id && <> · {bookingStates[unit.booking_state ?? ""] ? text(...bookingStates[unit.booking_state ?? ""]) : ""}</>}
      {unit.needs_account && <NeedsAccount text={text} />}
      {unit.booking_id && !unit.needs_account && <> · <Link to={`/workshop/bookings/${unit.booking_id}`}>{text("View visit", "Xem lịch hẹn")}</Link></>}
      {unit.can_book && <> · <Button variant="outline" aria-expanded={open === unit.unit_id} onClick={() => setOpen(open === unit.unit_id ? "" : unit.unit_id)}>{text("Book free service", "Đặt lịch bảo dưỡng")}</Button></>}
      {unit.paused && <> · {switchedOff(text)}</>}
      {open === unit.unit_id && stores && <SlotPicker locale={locale} service="first-year-service" stores={stores} busy={busy} onPick={async (store_id, starts_at, service_revision) => {
        setBusy(true);
        try { await book({ store_id, starts_at, service_revision, unit_id: unit.unit_id }); } finally { setBusy(false); }
      }} />}
    </li>)}</ul>
  </section>;
}
