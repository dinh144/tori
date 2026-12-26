import { Suspense, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { formatPrice, type Display, type Locale, type UsdRate } from "./api";
import { RateCredit, servicePrice } from "./rate-credit";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { useStores } from "./use-stores";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Alert, AlertDescription, AlertTitle } from "./components/ui/alert";
import { Textarea } from "./components/ui/textarea";
import { suggestService, unsafeToRide } from "./fault-words";
import { DeskPicker, PageButtons } from "./staff-desk-controls";
import { Bars, Loading, Nothing, useNavCount, WaitButton } from "./states";
import { ViewTabs } from "./view-tabs";
import { saved } from "./staff-saved";
import { NoNamesHint } from "./no-names-hint";
import { ConfirmButton } from "./confirm-button";
import { GuestDone } from "./guest-done";
import { lazyPage } from "./lazy-page";
import { Ownership } from "./ownership";
import { usePageTitle } from "./page-title";
import "./workshop.css";
import { optionText } from "./variant-choices";

type Text = (english: string, vietnamese: string) => string;
type Store = { id: number; name_en: string; name_vi: string };
type Service = { code: string; name_en: string; name_vi: string; assessment: boolean; price_vnd: number; minutes: number };
type Catalogue = { usd_rate?: UsdRate | null; services: Service[]; stores: Store[] };
type Availability = { starts_at: string[]; service_revision: number };
type Booking = { id: string; name: string; name_en?: string; name_vi?: string; store_id: number; store_name_en: string; store_name_vi: string; service_code: string; revision: number; state: string; starts_at: string; ends_at: string; visit?: Record<string, string> | null; reminder_at?: string | null };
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

async function read<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, options);
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new ApiError(response.status, payload?.detail?.code, payload?.detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}

function post<T>(path: string, data: object, key?: string): Promise<T> {
  return read(path, { method: "POST", headers: { "Content-Type": "application/json", ...(key ? { "Idempotency-Key": key } : {}) }, body: JSON.stringify(data) });
}

const language = (locale: Locale): Text => (english, vietnamese) => locale === "en" ? english : vietnamese;
// Repair quotes are paid at the store, in dong.
const money = (locale: Locale, amount: number) => formatPrice(amount, locale, "VND");
const localDay = (time: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit" }).format(time);
const today = () => localDay(new Date());
const nextDay = (day: string) => new Date(Date.parse(day) + 86_400_000).toISOString().slice(0, 10);
const daysAhead = 14;
const clock = (locale: Locale, dateStyle?: "medium") => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { timeZone: "Asia/Ho_Chi_Minh", dateStyle, timeStyle: "short" });
const when = (locale: Locale, date: string, dateStyle?: "medium") => clock(locale, dateStyle).format(new Date(date));

const switchedOff = (text: Text) => text("The workshop is not taking bookings for this service right now.", "Xưởng hiện tạm ngừng nhận lịch cho dịch vụ này.");

function errorCopy(cause: unknown, text: Text) {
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

const scopes: Record<string, [string, string]> = {
  "quick-check": ["Pressure, wheels, brakes, shifting and minor adjustments.", "Kiểm tra áp suất, bánh xe, phanh, chuyển số và tinh chỉnh nhẹ."],
  "ride-ready": ["Drivetrain cleaning and lubrication; brake and gear adjustments.", "Vệ sinh và bôi trơn bộ truyền động; chỉnh phanh và bộ số."],
  "repair-assessment": ["Inspection only. Review a separate quote before any repair begins.", "Chỉ kiểm tra tình trạng xe. Xem báo giá riêng trước khi xưởng sửa chữa."],
  "fit-basics": ["Saddle and reach adjustment.", "Điều chỉnh yên và tầm với."],
  "build-check": ["Assembly and safety check.", "Lắp ráp và kiểm tra an toàn."],
};

export function SlotPicker({ locale, service, stores, storeId, bookingId, from, askContact, onPick, busy }: { locale: Locale; service: string; stores: Store[]; storeId?: number; bookingId?: string; from?: string; askContact?: boolean; onPick: (store: number, start: string, revision: number, contact: string) => Promise<void>; busy: boolean }) {
  const text = language(locale);
  const [store, setStore] = useState(storeId ?? stores[0]?.id ?? 0);
  const firstDay = () => from && localDay(new Date(from)) > today() ? localDay(new Date(from)) : today();
  const [day, setDay] = useState(firstDay);
  const [picked, setPicked] = useState(false);
  // Days still to try for the first free time, until the visitor picks a date.
  const [ahead, setAhead] = useState(daysAhead);
  const [slots, setSlots] = useState<Availability>();
  const [chosen, setChosen] = useState("");
  const [contact, setContact] = useState("");
  const [error, setError] = useState<unknown>();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setSlots(undefined); setChosen(""); setError(undefined);
    if (store && day) read<Availability>(`/workshop/availability?${new URLSearchParams({ store_id: String(store), day, service, ...(bookingId ? { booking_id: bookingId } : {}) })}`, { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.starts_at.length || !ahead) return setSlots(result);
        setAhead(ahead - 1); setDay(ahead > 1 ? nextDay(day) : firstDay());
      })
      .catch((cause) => { if (!controller.signal.aborted) setError(cause); });
    return () => controller.abort();
  }, [store, day, service, bookingId, attempt]);
  return <form className="workshop-panel workshop-form" onSubmit={async (event) => {
    event.preventDefault();
    if (chosen && slots && !busy) { setError(undefined); try { await onPick(store, chosen, slots.service_revision, contact.trim()); } catch (cause) { setError(cause); } }
  }}>
    <div className="workshop-fields">
      {storeId === undefined && <label>{text("Store", "Cửa hàng")}<select value={store} onChange={(event) => {
        setStore(Number(event.target.value));
        if (!picked) { setAhead(daysAhead); setDay(firstDay()); }
      }}>{stores.map((item) => <option key={item.id} value={item.id}>{item[`name_${locale}`]}</option>)}</select></label>}
      <label>{text("Date", "Ngày hẹn")}<Input type="date" min={today()} value={day} onChange={(event) => { setPicked(true); setAhead(0); setDay(event.target.value); }} required /></label>
      <label>{text("Time (Vietnam)", "Giờ Việt Nam")}<select value={chosen} onChange={(event) => setChosen(event.target.value)} required disabled={!slots?.starts_at.length}>
        <option value="">{slots || error != null || !day ? text("Choose a time", "Chọn khung giờ") : text("Loading times…", "Đang tải giờ…")}</option>{slots?.starts_at.map((slot) => <option key={slot} value={slot}>{when(locale, slot)}</option>)}
      </select></label>
      {askContact && <label>{text("Phone number or email, so the store can reach you", "Số điện thoại hoặc email để cửa hàng liên hệ")}<Input value={contact} onChange={(event) => setContact(event.target.value)} maxLength={254} required /></label>}
    </div>
    {slots?.starts_at.length === 0 && <p role="status">{text("No available times on this date.", "Không còn khung giờ trống trong ngày này.")}</p>}
    {error != null && <p role="alert">{errorCopy(error, text)} <button type="button" onClick={() => setAttempt(attempt + 1)}>{text("Refresh times", "Cập nhật giờ")}</button></p>}
    <WaitButton type="submit" busy={busy} disabled={!chosen}>{text("Confirm time", "Xác nhận giờ hẹn")}</WaitButton>
  </form>;
}

/** The words are not kept or shown to staff, and leave this field only when the visitor asks the assistant. */
function FaultField({ locale, services, selected, onChoose, words, onWords, warned, onLeave }: { locale: Locale; services: Service[]; selected?: Service; onChoose: (service: Service) => void; words: string; onWords: (words: string) => void; warned: boolean; onLeave: () => void }) {
  const text = language(locale);
  const [asking, setAsking] = useState(false);
  // An answer counts only for the words it was asked for.
  const [answer, setAnswer] = useState<{ words: string; code: string | null }>();
  const unsafe = warned || unsafeToRide(words);
  const answered = answer?.words === words && !unsafe ? answer : undefined;
  const code = answered?.code ?? suggestService(words, services.map((service) => service.code));
  const suggested = services.find((service) => service.code === code);
  return <div className="workshop-panel workshop-form">
    <label className="w-full">{text("What is wrong with the bike?", "Xe bị gì?")}<Textarea rows={2} maxLength={500} autoComplete="off" value={words} onChange={(event) => onWords(event.target.value)} onBlur={onLeave} aria-describedby="fault-safety fault-privacy" /></label>
    <p id="fault-safety">{text("If the brakes, steering, wheels, fork or frame feel wrong, or you are not sure, do not ride the bike. Bring it in or call the store.", "Nếu thấy phanh, tay lái, bánh xe, phuộc hoặc khung có gì không ổn, hoặc bạn không chắc, đừng đạp xe. Hãy mang xe đến xưởng hoặc gọi cho cửa hàng.")}</p>
    <p id="fault-privacy">{text("We do not keep these words and staff do not see them, so tell the store when you arrive.", "Tori không lưu nội dung này và nhân viên không thấy, nên hãy kể lại với cửa hàng khi bạn đến.")}</p>
    {warned && <Alert id="fault-warning" variant="destructive">
      <AlertTitle className="text-base font-bold">{text("Do not ride it. Bring it in.", "Đừng đạp xe này. Hãy mang xe đến xưởng.")}</AlertTitle>
      <AlertDescription className="text-base">{text("A fault in the brakes, steering, wheels, fork or frame can make you fall.", "Lỗi ở phanh, tay lái, bánh xe, phuộc hoặc khung có thể khiến bạn ngã.")}</AlertDescription>
    </Alert>}
    <div role="status">{suggested && <p>{text("Suggested service:", "Dịch vụ gợi ý:")} <strong>{suggested[`name_${locale}`]}</strong>. {text("You can choose another one below.", "Bạn có thể chọn dịch vụ khác bên dưới.")}</p>}
      {answered && !answered.code && <p>{text("The assistant has no other suggestion.", "Trợ lý không có gợi ý khác.")}</p>}</div>
    <div className="workshop-actions">
      {suggested && <Button aria-pressed={suggested.code === selected?.code} onClick={() => onChoose(suggested)}>{text("Choose this service", "Chọn dịch vụ này")}</Button>}
      {words.trim() && !unsafe && !answered && <WaitButton type="button" variant="outline" busy={asking} onClick={async () => {
        setAsking(true);
        const { service } = await post<{ service: string | null }>("/workshop/suggestion", { problem: words }).catch(() => ({ service: null }));
        setAnswer({ words, code: services.some((item) => item.code === service) ? service : null });
        setAsking(false);
      }}>{text("Ask the AI assistant", "Hỏi trợ lý AI")}</WaitButton>}
    </div>
  </div>;
}

export function Workshop({ locale, currency }: Display) {
  const text = language(locale);
  const navigate = useNavigate();
  const [catalogue, setCatalogue] = useState<Catalogue>();
  const [params] = useSearchParams();
  const [picked, setSelected] = useState<Service>();
  // A link from a bike may name the service.
  const selected = picked ?? catalogue?.services.find((service) => service.code === params.get("service"));
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [words, setWords] = useState("");
  // The words the warning goes by: they follow after a pause, so it does not come and go while the visitor types.
  const [settled, setSettled] = useState("");
  const warned = unsafeToRide(settled);
  const warnedAt = useRef(0);
  useEffect(() => { const pause = setTimeout(() => setSettled(words), 800); return () => clearTimeout(pause); }, [words]);
  useEffect(() => { if (warned) warnedAt.current = Date.now(); }, [warned]);
  const warnNow = () => { if (unsafeToRide(words)) setSettled(words); };
  const replay = useRef<{ payload: string; key: string } | null>(null);
  const picker = useRef<HTMLHeadingElement>(null);
  // On a phone the times open far below the pressed button.
  useEffect(() => { if (selected) picker.current?.focus(); }, [selected]);
  useEffect(() => { read<Catalogue>("/services").then(setCatalogue).catch(setError); }, []);
  return <section className="workshop-page">
    <p className="workshop-kicker">{text("TORI / SERVICE", "TORI / DỊCH VỤ")}</p>
    <h1>{text("Workshop", "Xưởng xe")}</h1>
    <p>{text("Book a service at your local Tori workshop. Not sure what your bike needs? Start with a free repair assessment.", "Đặt lịch tại xưởng Tori. Chưa rõ xe cần làm gì? Hãy bắt đầu bằng buổi đánh giá sửa chữa miễn phí.")} <Link to="/test-ride">{text("Want to try a bike first? Book a free test ride.", "Muốn thử xe trước? Đặt lịch thử xe miễn phí.")}</Link></p>
    {error != null && <p role="alert">{errorCopy(error, text)}</p>}
    <FaultField locale={locale} services={catalogue?.services ?? []} selected={selected} onChoose={setSelected} words={words} onWords={setWords} warned={warned} onLeave={warnNow} />
    {!catalogue && error == null && <Loading locale={locale}><div className="workshop-services">{[1, 2, 3, 4, 5].map((item) =>
      <div className="workshop-panel workshop-shape" key={item}><Bars widths={[45, 70, 95, 80]} /></div>)}</div></Loading>}
    <div className="workshop-services">{catalogue?.services.map((service) => <article className="workshop-panel" key={service.code}>
      <p className="workshop-kicker">{service.minutes} {text("min", "phút")} · {servicePrice(service, catalogue.usd_rate, { locale, currency })}</p>
      <h2>{service[`name_${locale}`]}</h2><p>{scopes[service.code] ? text(...scopes[service.code]) : null}</p>
      <Button variant={service.assessment ? "default" : "outline"} aria-pressed={service.code === selected?.code} onClick={() => setSelected(service)}>{text("Choose", "Chọn")} {service[`name_${locale}`]}</Button>
    </article>)}</div>
    {currency === "USD" && <RateCredit locale={locale} rate={catalogue?.usd_rate} />}
    {selected && catalogue && <section aria-label={text("Select an appointment", "Chọn lịch hẹn")}>
      <h2 ref={picker} tabIndex={-1}>{selected[`name_${locale}`]}</h2>
      <p>{selected.assessment ? text("No payment to book. If you approve repairs, settle the quote at the store.", "Không cần thanh toán khi đặt lịch. Nếu đồng ý sửa chữa, bạn thanh toán tại cửa hàng.") : text("Prepaid at checkout. Parts and work outside the stated scope are not included. Cancel before the start for a full refund; a no-show keeps a 30% fee.", "Thanh toán trước bằng thẻ khi đặt đơn. Không bao gồm phụ tùng và công việc ngoài phạm vi nêu trên. Hủy trước giờ hẹn được hoàn toàn bộ; nếu vắng mặt, xưởng giữ 30%.")}</p>
      <SlotPicker key={selected.code} locale={locale} service={selected.code} stores={catalogue.stores} askContact={selected.assessment} busy={busy} onPick={async (store_id, starts_at, service_revision, contact) => {
        // A press straight from the field shows the warning first; the next press confirms.
        if (unsafeToRide(words) && (!warned || Date.now() - warnedAt.current < 1000)) {
          warnNow();
          requestAnimationFrame(() => document.getElementById("fault-warning")?.scrollIntoView({ block: "center" }));
          return;
        }
        setBusy(true);
        try {
          if (selected.assessment) {
            await post("/bookings/assessment-session", {});
            const body = { store_id, starts_at, service_revision, contact };
            const payload = JSON.stringify(body);
            if (replay.current?.payload !== payload) replay.current = { payload, key: crypto.randomUUID() };
            const booking = await post<Booking>("/bookings/assessments", body, replay.current.key);
            navigate(`/workshop/bookings/${booking.id}`);
          } else {
            const cart = await read<{ checkout_id: string; revision: number }>("/cart");
            await post("/cart/services", { checkout_id: cart.checkout_id, revision: cart.revision, store_id, starts_at, service: selected.code });
            navigate("/cart");
          }
        } finally { setBusy(false); }
      }} />
    </section>}
    <Ownership locale={locale} />
  </section>;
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

function QuoteSummary({ locale, quote }: { locale: Locale; quote: Quote }) {
  const text = language(locale);
  const list = (lines: Line[]) => <ul>{lines.map((line, index) => <li key={index}>
    {line.description || text("Description pending", "Chưa có mô tả")} · {money(locale, line.amount_vnd)}
    {line.part ? <> · ×{line.part.quantity} · {partIdentity(line.part, text)} · {line.fit_evidence_id != null
      ? `${text("Fit evidence", "Bằng chứng lắp vừa")} #${line.fit_evidence_id}`
      : text("No fit evidence recorded", "Chưa ghi nhận bằng chứng lắp vừa")}</> : ` · ${line.minutes} ${text("min", "phút")}`}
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
    {quote.starts_at && <p>{text("Proposed start (Vietnam)", "Giờ bắt đầu dự kiến (Việt Nam)")}: {when(locale, quote.starts_at, "medium")} · {quote.minutes_remaining} {text("min remaining", "phút còn lại")}</p>}
    <p role="status">{quote.decision === "refused" ? text("Declined. This work is not authorized.", "Đã từ chối. Xưởng không được làm công việc này.") :
      quote.decision === "accepted" ? text("You approved this exact version.", "Bạn đã duyệt đúng phiên bản này.") :
      !quote.complete ? text("Scope incomplete. Approval is unavailable.", "Phạm vi chưa đầy đủ. Chưa thể duyệt báo giá.") : text("Awaiting a decision for this version.", "Phiên bản này đang chờ quyết định.")}</p>
    {quote.work_state === "paused" && <p>{text("Work paused. A new quote is needed before work resumes.", "Xưởng đã tạm dừng. Cần báo giá mới trước khi tiếp tục.")}</p>}
    {quote.work_state === "finished" && <p>{text("Repair finished.", "Đã sửa xong.")}</p>}
  </>;
}

/** Null while the visit has no quote. */
const readQuote = <View extends Quote = Quote>(path: string) => read<View | null>(`${path}/quote`);

export function WorkshopBooking({ locale }: { locale: Locale }) {
  const text = language(locale);
  const { id } = useParams();
  const path = `/bookings/${id}`;
  const [booking, setBooking] = useState<Booking>();
  const [quote, setQuote] = useState<Quote | null>(null);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [move, setMove] = useState(false);
  const refresh = async () => {
    const current = await read<Booking>(path);
    setBooking(current);
    if (current.service_code === "repair-assessment") setQuote(await readQuote(path));
  };
  useEffect(() => { refresh().catch(setError); }, [path]);
  const title = booking?.service_code === "test-ride" ? text("Test ride booking", "Lịch thử xe") : text("Workshop booking", "Lịch hẹn xưởng");
  usePageTitle(booking && title);
  const act = async (callback: () => Promise<void>) => {
    setBusy(true); setError(undefined);
    try { await callback(); } catch (cause) { setError(cause); }
    finally { setBusy(false); }
  };
  return <section className="workshop-page">
    <Link to="/workshop">{text("Back to workshop", "Quay lại xưởng")}</Link>
    <h1>{title}</h1>
    {error instanceof ApiError && error.code === "order_owner_sign_in_required" ? <NeedsAccount text={text} />
      : error != null && <p role="alert">{errorCopy(error, text)}</p>}
    {!booking && error == null && <Loading locale={locale} />}
    {booking && <article className="workshop-panel">
      <h2>{booking[`name_${locale}`] || booking.name}</h2>
      {booking.visit && <p>{[booking.visit[`name_${locale}`] ?? booking.visit.name, options(booking.visit, locale)].filter(Boolean).join(" · ")}</p>}
      {booking.service_code === "test-ride" && <p>{text("Free.", "Miễn phí.")}</p>}
      {booking.service_code === "test-ride" && booking.state === "booked" && booking.reminder_at && <p>{text("A reminder email is scheduled for", "Thư nhắc lịch hẹn sẽ gửi vào")} {when(locale, booking.reminder_at, "medium")} ({text("Vietnam time", "giờ Việt Nam")}).</p>}
      {booking.service_code === "test-ride" && (booking.state === "cancelled_by_customer" || booking.state === "cancelled_by_shop") && <p>{text("No reminder email will be sent for this cancelled ride.", "Thư nhắc cho lịch thử xe đã hủy này sẽ không được gửi.")}</p>}
      {booking.service_code === "first-year-service" && <p>{text("Free first-year service. A missed visit uses it unless the store corrects it.", "Bảo dưỡng năm đầu miễn phí. Nếu vắng mặt, lượt này được tính là đã dùng trừ khi cửa hàng điều chỉnh.")}</p>}
      <p>{booking[`store_name_${locale}`]}</p>
      <p>{clock(locale, "medium").formatRange(new Date(booking.starts_at), new Date(booking.ends_at))} · {text("Vietnam time", "Giờ Việt Nam")}</p>
      <p role="status">{bookingStates[booking.state] ? text(...bookingStates[booking.state]) : text("Pending", "Đang chờ")}</p>
      {booking.state === "booked" && <div className="workshop-actions">
        <Button variant="outline" type="button" disabled={busy} aria-expanded={move} onClick={() => setMove(!move)}>{text("Reschedule", "Đổi lịch")}</Button>
        <ConfirmButton locale={locale} disabled={busy} label={text("Cancel booking", "Hủy lịch hẹn")} keep={text("Keep booking", "Giữ lịch hẹn")}
          title={text("Cancel this booking?", "Hủy lịch hẹn này?")}
          text={text("This time opens up for others. To come after all, you need a new booking.", "Khung giờ này sẽ mở lại cho người khác. Nếu vẫn muốn đến, bạn cần đặt lịch mới.")}
          onConfirm={() => void act(async () => setBooking(await post<Booking>(`${path}/cancel`, { revision: booking.revision })))} />
      </div>}
      {move && booking.state === "booked" && <SlotPicker locale={locale} service={booking.service_code} stores={[]} storeId={booking.store_id} bookingId={booking.id} from={booking.starts_at} busy={busy} onPick={async (_, starts_at) => {
        setBusy(true); try { setBooking(await post<Booking>(`${path}/reschedule`, { revision: booking.revision, starts_at })); setMove(false); } finally { setBusy(false); }
      }} />}
    </article>}
    {booking?.service_code === "repair-assessment" && <article className="workshop-panel">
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
    {booking && <GuestDone locale={locale} />}
  </section>;
}

/** `refused` comes from the staff pages, so customers do not load its texts. */
export function AssessmentDesk({ locale, admin, refused }: { locale: Locale; admin: boolean; refused: Refused }) {
  const text = language(locale);
  const [bookings, setBookings] = useState<StaffBooking[]>();
  const [selected, setSelected] = useState<StaffBooking>();
  const [error, setError] = useState<unknown>();
  // A link from the order of a finished repair names its visit.
  const [params] = useSearchParams();
  const linked = params.get("visit");
  const [view, setView] = useState(linked ? "completed" : "active");
  const [offset, setOffset] = useState(0);
  const latest = useRef("");
  // A full page of 50 may have more behind it, so it gives no number.
  useNavCount("workshop/assessments", view === "active" && !offset && bookings && bookings.length < 50 ? bookings.length : undefined);
  const refresh = () => {
    const path = `/admin/workshop/assessments?view=${view}&offset=${offset}`;
    latest.current = path;
    return read<StaffBooking[]>(path).then((rows) => { if (latest.current === path) { setBookings(rows); setError(undefined); } }).catch(setError);
  };
  useEffect(() => { setBookings(undefined); setError(undefined); refresh(); }, [view, offset]);
  useEffect(() => {
    if (linked) read<StaffBooking[]>(`/admin/workshop/assessments?view=completed&visit=${encodeURIComponent(linked)}`).then(([found]) => { if (found) setSelected(found); }).catch(setError);
  }, [linked]);
  return <section className="workshop-page">
    <h1>{text("Free visits", "Lịch hẹn miễn phí")}</h1>
    <p>{text("Repair assessments, test rides and first-year services.", "Đánh giá sửa chữa, đạp thử xe và bảo dưỡng năm đầu.")}</p>
    {error != null && <p role="alert">{errorCopy(error, text)}</p>}
    <article className="workshop-panel">
      <h2>{text("Bookings", "Lịch hẹn")}</h2>
      <ViewTabs label={text("Which bookings", "Nhóm lịch hẹn")} value={view} choose={(value) => { setView(value); setOffset(0); }}
        views={[["active", text("To do", "Cần làm")], ["completed", text("Inspected", "Đã kiểm tra")], ["closed", text("Cancelled or missed", "Đã hủy hoặc vắng")]]}>
      {!bookings ? error == null && <Loading locale={locale} /> : !bookings.length && <Nothing next={text("Choose another list above.", "Chọn danh sách khác ở trên.")}>{text("Nothing here.", "Không có lịch nào.")}</Nothing>}
      {bookings?.map((booking) => <Button key={booking.id} variant="outline" aria-pressed={booking.id === selected?.id} onClick={() => setSelected(booking)}>
        <span>{when(locale, booking.starts_at, "medium")} · {booking[`name_${locale}`] || booking.name} · {bookingStates[booking.state] ? text(...bookingStates[booking.state]) : text("Pending", "Đang chờ")} · {booking.contact ?? booking.id.slice(0, 8)}{booking.payment && paymentStates[booking.payment] && <> · <strong className="whitespace-nowrap">{text(...paymentStates[booking.payment])}</strong></>}</span>
      </Button>)}
      <PageButtons locale={locale} offset={offset} go={setOffset} size={50} more={bookings?.length === 50} />
      </ViewTabs>
    </article>
    {selected && <AssessmentEditor key={selected.id} locale={locale} admin={admin} refused={refused} initial={selected} onChange={refresh} />}
  </section>;
}

type Refused = (cause: unknown, locale: Locale) => string | undefined;

function AssessmentEditor({ locale, admin, refused, initial, onChange }: { locale: Locale; admin: boolean; refused: Refused; initial: StaffBooking; onChange: () => void }) {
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
  const title = useRef<HTMLHeadingElement>(null);
  // The list above can be fifty rows long, so the chosen booking would open out of view.
  useEffect(() => { title.current?.focus(); }, []);
  useEffect(() => { if (repair) readQuote<StaffQuote>(path).then(setQuote).catch(setError); else setQuote(null); }, [path, repair]);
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
    <h2 ref={title} tabIndex={-1}>{repair ? text("Repair assessment", "Đánh giá sửa chữa") : initial[`name_${locale}`] || initial.name} {booking.id.slice(0, 8)}</h2>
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
    {quote === undefined && error == null && <Loading locale={locale} rows={2} />}
    {quote && <QuoteSummary locale={locale} quote={quote} />}
    {!!quote?.consumed_parts.length && <>
      <h3>{text("Parts already consumed", "Phụ tùng đã sử dụng")}</h3>
      <ul>{quote.consumed_parts.map((part) => <li key={JSON.stringify([part.variant_id, part.lot])}>{partIdentity(part, text)} · ×{part.quantity}</li>)}</ul>
    </>}
    {quote && finished && <Suspense fallback={<Loading locale={locale} rows={2} />}><RepairPayment locale={locale} admin={admin} visit={booking.id} store={booking.store_id} quote={quote}
      reload={async () => { setQuote(await readQuote<StaffQuote>(path)); onChange(); }} /></Suspense>}
    {quote?.decision === "accepted" && quote.work_state !== "finished" && <p>{text("Payment opens when the repair is finished.", "Thu tiền được khi xe đã sửa xong.")}</p>}
    {quote?.work_state === "booked" && <form key={quote.version} className="workshop-panel workshop-form" onSubmit={(event) => {
      event.preventDefault(); const fields = new FormData(event.currentTarget);
      const used_parts = quote.held_parts.flatMap((part, index) => {
        const quantity = Number(fields.get(`used-${index}`));
        return Array.from({ length: Math.ceil(quantity / 100) }, (_, chunk) => ({ ...part, quantity: Math.min(100, quantity - chunk * 100) }));
      });
      act(async () => { setQuote(await post<StaffQuote>(`${path}/repair-work`, { version: quote.version, minutes_worked: Number(fields.get("minutes")), finished: fields.has("finished"), used_parts })); onChange(); });
    }}>
      <h3>{text("Record actual work", "Ghi công việc đã làm")}</h3>
      <label>{text("Minutes worked", "Số phút đã làm")}<Input name="minutes" type="number" min={0} max={quote.minutes_remaining} defaultValue={0} required /></label>
      {quote.held_parts.length === 0 && <p>{text("No parts currently held for this work.", "Không có phụ tùng nào đang được giữ cho công việc này.")}</p>}
      {quote.held_parts.map((part, index) => <label key={JSON.stringify([part.variant_id, part.lot])}>{text("Used quantity", "Số lượng đã dùng")} · {partIdentity(part, text)} · {text("Held", "Đang giữ")} ×{part.quantity}<Input name={`used-${index}`} type="number" min={0} max={part.quantity} defaultValue={0} /></label>)}
      <label><span><input type="checkbox" name="finished" /> {text("Repair finished (otherwise pause)", "Đã sửa xong (bỏ chọn để tạm dừng)")}</span></label>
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
  const book = useVisit("/bookings/test-rides");
  useEffect(() => {
    read<RideBike[]>(`/test-rides/bikes${product ? `?${new URLSearchParams({ product })}` : ""}`).then(setBikes).catch(setError);
  }, [product]);
  const chosen = store || stores?.find((item) => item.code === params.get("store"))?.id || (bikes?.find((item) => item.sku === sku) ?? bikes?.[0])?.store_id || 0;
  const here = bikes?.filter((bike) => bike.store_id === chosen) ?? [];
  const bike = here.find((item) => item.variant_id === variant) ?? here.find((item) => item.sku === sku) ?? here[0];
  return <section className="workshop-page">
    <p className="workshop-kicker">{text("TORI / TEST RIDE", "TORI / THỬ XE")}</p>
    <h1>{text("Book a test ride", "Đặt lịch thử xe")}</h1>
    <p>{text("Free, 30 minutes, at the store. Choose a bike the store has on the floor today and a time; no account needed. Enter an email address to receive a reminder before your appointment.", "Miễn phí, 30 phút, tại cửa hàng. Chọn mẫu xe cửa hàng đang có và giờ hẹn; không cần tài khoản. Nhập email để nhận thư nhắc trước giờ hẹn.")}</p>
    {error != null && <p role="alert">{errorCopy(error, text)}</p>}
    {(!bikes || !stores) && error == null && <Loading locale={locale} rows={3} />}
    {bikes && stores && (!bikes.length ? <Nothing next={<Link to="/bikes">{text("See all bikes", "Xem tất cả xe")}</Link>}>{text("No store has this bike to ride right now.", "Hiện chưa cửa hàng nào có mẫu xe này để thử.")}</Nothing> : <>
      <div className="workshop-panel workshop-fields">
        <label>{text("Store", "Cửa hàng")}<NativeSelect value={chosen} onChange={(event) => { setStore(Number(event.target.value)); setVariant(0); }}>
          {stores.filter((item) => bikes.some((row) => row.store_id === item.id)).map((item) => <NativeSelectOption key={item.id} value={item.id}>{item[`name_${locale}`]}</NativeSelectOption>)}
        </NativeSelect></label>
        <label>{text("Bike and size", "Xe và cỡ")}<NativeSelect value={bike?.variant_id ?? 0} onChange={(event) => setVariant(Number(event.target.value))}>
          {here.map((item) => <NativeSelectOption key={item.variant_id} value={item.variant_id}>{[item[`name_${locale}`], options(item, locale)].filter(Boolean).join(" · ")}</NativeSelectOption>)}
        </NativeSelect></label>
      </div>
      {bike && <SlotPicker key={chosen} locale={locale} service="test-ride" stores={[]} storeId={chosen} askContact busy={busy} onPick={async (store_id, starts_at, service_revision, contact) => {
        setBusy(true);
        try { await book({ store_id, starts_at, service_revision, variant_id: bike.variant_id, contact }); } finally { setBusy(false); }
      }} />}
    </>)}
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
