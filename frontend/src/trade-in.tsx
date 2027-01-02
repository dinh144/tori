import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { formatPrice, ShopApiError, shopRequest } from "./api";
import type { Locale } from "./api";
import type { ResaleDraft } from "./admin-pre-owned";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { FileDrop } from "./file-drop";
import { PageButtons } from "./staff-desk-controls";
import { useAdminData } from "./staff-request";
import { ErrorState, Loading, Nothing, PageHeader, WaitButton } from "./states";
import { collectNote, handoverNote, language, type TradeIn } from "./trade-in-note";
import { useStores } from "./use-stores";
import { ViewTabs } from "./view-tabs";
import "./trade-in-desk.css";
import "./trade-in.css";

const PreOwnedDesk = lazy(async () => ({ default: (await import("./admin-pre-owned")).PreOwnedDesk }));


const states: Record<TradeIn["status"], [string, string]> = { requested: ["Waiting for a quote", "Đang chờ báo giá"], quoted: ["Quoted", "Đã báo giá"], declined: ["Declined", "Đã từ chối"] };
const photoFindings: Record<string, [string, string]> = {
  scratches: ["Scratches", "Vết trầy xước"],
  rust: ["Rust", "Vết gỉ sét"],
  worn_tyres: ["Worn tyres", "Lốp mòn"],
  missing_parts: ["Missing parts", "Thiếu bộ phận"],
};
const failures: Record<string, [string, string]> = {
  trade_in_open_limit: ["You already have three requests waiting for a quote.", "Bạn đang có ba yêu cầu chờ báo giá."],
  photo_unavailable: ["A photo could not be attached. Choose the photos again.", "Không đính kèm được ảnh. Hãy chọn lại ảnh."],
  trade_in_changed: ["Someone else just handled this request. Check it again.", "Yêu cầu vừa được người khác xử lý. Hãy xem lại."],
  trade_in_received: ["The store already has this old bike, so its credit cannot be declined.", "Cửa hàng đã nhận chiếc xe cũ này nên không thể từ chối khoản thu cũ."],
  trade_in_received_lower: ["The store already has this old bike, so its credit cannot go down.", "Cửa hàng đã nhận chiếc xe cũ này nên không thể giảm khoản thu cũ."],
  trade_in_closed: ["This credit is already on an order or declined; it cannot change.", "Khoản thu cũ này đã gắn với đơn hàng hoặc đã từ chối, không thể thay đổi."],
  trade_in_credit_required: ["Enter the credit amount.", "Hãy nhập số tiền thu cũ."],
  trade_in_reason_required: ["Write the reason.", "Hãy ghi lý do."],
};

const failure = (cause: unknown, locale: Locale) => {
  const text = language(locale);
  const known = cause instanceof ShopApiError ? failures[cause.code ?? ""] : undefined;
  if (known) return text(...known);
  if (cause instanceof ShopApiError && [413, 415, 422].includes(cause.status)) return text("Check the details. Photos must be JPEG or PNG, up to 8 MiB and 4096 px per side.", "Hãy kiểm tra lại thông tin. Ảnh phải là JPEG hoặc PNG, tối đa 8 MiB và 4096 px mỗi chiều.");
  if (cause instanceof ShopApiError && cause.status === 429) return text("You have uploaded too many photos. Try again in a minute.", "Bạn đã tải lên quá nhiều ảnh. Hãy thử lại sau một phút.");
  return text("Could not complete this request. Nothing was changed; try again.", "Không thể hoàn tất yêu cầu. Chưa có gì thay đổi, hãy thử lại.");
};
async function upload(file: File) {
  const send = () => fetch("/api/trade-in-photos", { method: "POST", credentials: "same-origin", body: file, headers: { "Content-Type": "application/octet-stream" } });
  let response = await send();
  // The server processes one photo at a time and answers 503 to the others.
  if (response.status === 503) {
    await new Promise((done) => setTimeout(done, 1000));
    response = await send();
  }
  if (!response.ok) throw new ShopApiError(response.status);
  return (await response.json() as { id: string }).id;
}

export function BikePhotos({ ids, locale, photo }: { ids: string[]; locale: Locale; photo: (id: string) => string }) {
  const text = language(locale);
  return <span className="flex flex-wrap gap-2">{ids.map((id, index) => <a key={id} href={photo(id)} target="_blank" rel="noreferrer">
    <img className="h-20 w-20 object-cover" src={photo(id)} alt={`${text("Photo", "Ảnh")} ${index + 1}`} loading="lazy" /></a>)}</span>;
}

/** One photo the desk judges the bike by: large, with a link to the full size and a way to load it again. */
function EvidencePhoto({ src, index, locale }: { src: string; index: number; locale: Locale }) {
  const text = language(locale);
  const [tries, setTries] = useState(0);
  const [failed, setFailed] = useState(false);
  return <li>
    <a href={src} target="_blank" rel="noreferrer" className="link">
      <img key={tries} className="h-32 w-32 object-contain" src={src} alt={`${text("Photo", "Ảnh")} ${index}`} loading="lazy" onError={() => setFailed(true)} onLoad={() => setFailed(false)} />
      <span>{text("Open full photo", "Mở ảnh gốc")} {index}</span></a>
    {failed && <><p>{text("Could not load photo.", "Không tải được ảnh.")}</p>
      <Button type="button" variant="outline" onClick={() => setTries((count) => count + 1)}>{text("Retry", "Thử lại")}<span className="sr-only"> {text("photo", "ảnh")} {index}</span></Button></>}
  </li>;
}

const requestCode = (row: TradeIn) => row.id.slice(0, 8).toUpperCase();

function UsedOnOrder({ row, locale }: { row: TradeIn; locale: Locale }) {
  const used = language(locale)("Used on an order", "Đã dùng cho đơn hàng");
  return row.order_open ? <Link to={`/admin/orders/${row.order_id}`}>{used}</Link> : used;
}

/** How long a quote that is not on an order yet still counts. */
function QuoteValidity({ row, locale }: { row: TradeIn; locale: Locale }) {
  const text = language(locale);
  if (row.status !== "quoted" || row.order_id) return null;
  return row.usable ? <>
    {row.expires_at && <p>{text("Valid until", "Có hiệu lực đến")} {new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "medium", timeStyle: "short" }).format(new Date(row.expires_at))}</p>}
    <p>{collectNote(locale, false, !!row.received_order_id)}</p>
  </> : <p>{text("This quote is over. The credit needs a new quote from the store.", "Báo giá đã hết hạn. Cần cửa hàng báo giá lại để dùng khoản thu cũ.")}</p>;
}

function Details({ row, locale, photo }: { row: TradeIn; locale: Locale; photo: (id: string) => string }) {
  const text = language(locale);
  return <>
    {/* The mail about the answer names the request by the same number. */}
    <p>{text("Request", "Yêu cầu số")} {requestCode(row)}</p>
    <p><strong>{row.bike}</strong> · {text(...states[row.status])}{row.credit_vnd !== null && <> · {formatPrice(row.credit_vnd, locale, "VND")}</>}{row.order_id && <> · <UsedOnOrder row={row} locale={locale} /></>}</p>
    <QuoteValidity row={row} locale={locale} />
    <p>{row.condition}</p>
    {row.note && <p>{text("Store note", "Ghi chú của cửa hàng")}: {row.note}</p>}
    <BikePhotos ids={row.photo_ids} locale={locale} photo={photo} />
  </>;
}

/** A member asks for a trade-in quote and sees the credit they hold. */
export function TradeIns({ locale }: { locale: Locale }) {
  const text = language(locale);
  const stores = useStores();
  const [rows, setRows] = useState<TradeIn[] | null>();
  const [photos, setPhotos] = useState<File[]>([]);
  const [photoReview, setPhotoReview] = useState(false);
  const [phase, setPhase] = useState<"uploading" | "sending">();
  const busy = phase !== undefined;
  const [notice, setNotice] = useState("");
  const [problem, setProblem] = useState("");
  const uploads = useRef(new Map<File, string>());
  const key = useRef(crypto.randomUUID());
  const historyRequest = useRef(0);
  const load = async () => {
    const request = ++historyRequest.current;
    const result = await shopRequest<TradeIn[]>("/me/trade-ins").catch(() => null);
    if (historyRequest.current === request) setRows(result);
  };
  useEffect(() => { void load(); }, []);
  return <div className="trade-in-layout">
    <div className="trade-in-overview">
      <section aria-labelledby="trade-in-requests">
        <h2 id="trade-in-requests">{text("Your quote requests", "Yêu cầu báo giá của bạn")}</h2>
        {rows === null ? <ErrorState title={text("Could not load previous requests.", "Không tải được yêu cầu trước đây.")}
          action={<Button type="button" variant="outline" onClick={() => { setRows(undefined); void load(); }}>{text("Try again", "Thử lại")}</Button>} />
          : !rows ? <Loading locale={locale} rows={2} /> : !rows.length ? <Nothing>{text("No quote requests yet.", "Chưa có yêu cầu báo giá.")}</Nothing>
            : <ul>{rows.map((row) => <li key={row.id}><Details row={row} locale={locale} photo={(id) => `/api/trade-ins/${row.id}/photos/${id}`} /></li>)}</ul>}
      </section>
      <section aria-labelledby="trade-in-terms">
        <h2 id="trade-in-terms">{text("How the credit works", "Cách dùng khoản thu cũ")}</h2>
        <p>{text("The store quotes a credit toward a new bike. The quote is valid for 30 days. After that you can ask again.", "Cửa hàng báo giá khoản thu cũ để trừ vào giá xe mới. Báo giá có hiệu lực 30 ngày. Hết hạn, bạn có thể gửi yêu cầu lại.")}</p>
        <p>{handoverNote(locale)}</p>
      </section>
    </div>
    <form className="trade-in-form" aria-labelledby="trade-in-form-title" onSubmit={async (event) => {
      event.preventDefault();
      if (busy) return;
      const form = new FormData(event.currentTarget);
      const target = event.currentTarget;
      setPhase("uploading"); setNotice(""); setProblem("");
      try {
        // A photo that arrived is kept for the next try.
        for (const file of photos) if (!uploads.current.has(file)) uploads.current.set(file, await upload(file));
        setPhase("sending");
        await shopRequest("/trade-ins", "POST", { store_id: Number(form.get("store")), bike: form.get("bike"), condition: form.get("condition"), photo_ids: photos.map((file) => uploads.current.get(file)), ...(photoReview && { photo_review: true }) }, { "Idempotency-Key": key.current });
        key.current = crypto.randomUUID();
        target.reset(); setPhotos([]); setPhotoReview(false); uploads.current.clear();
        setNotice(text("Request sent. The store's quote will show here.", "Đã gửi yêu cầu. Báo giá của cửa hàng sẽ hiện ở đây."));
        await load();
      } catch (cause) { setProblem(failure(cause, locale)); } finally { setPhase(undefined); }
    }}>
      <h2 id="trade-in-form-title">{text("Tell us about your old bike", "Thông tin xe cũ")}</h2>
      <label>{text("Store that checks the bike", "Cửa hàng kiểm tra xe")}<NativeSelect name="store" required>
        {stores?.map((store) => <NativeSelectOption key={store.id} value={store.id}>{store[`name_${locale}`]}</NativeSelectOption>)}
      </NativeSelect></label>
      <label>{text("Old bike (brand, model, year)", "Xe cũ (hãng, mẫu, năm)")}<Input name="bike" required maxLength={200} /></label>
      <label>{text("Condition", "Tình trạng")}<Textarea name="condition" required maxLength={1000} /></label>
      <div className="trade-in-photos">
        <div>
          <p id="trade-in-photo-sharing">{text("Tori shares the photos with staff at the stores that check your old bike and hand over your new one. If you opt in, our photo review provider also receives the photos with camera and location details removed. Photograph only the bike. Tori keeps attached photos for at most as long as the trade-in request.", "Tori chia sẻ ảnh với nhân viên ở cửa hàng kiểm tra xe cũ và cửa hàng giao xe mới. Nếu bạn đồng ý, bên phân tích ảnh cũng nhận ảnh đã xóa thông tin máy ảnh và vị trí chụp. Chỉ chụp xe đạp. Tori chỉ lưu ảnh đính kèm đến khi xóa yêu cầu thu cũ.")}</p>
          <Link className="link" to="/privacy">{text("Privacy policy", "Chính sách riêng tư")}</Link>
          <label className="trade-in-consent">
            <input type="checkbox" checked={photoReview} disabled={busy} aria-describedby="trade-in-photo-sharing" onChange={(event) => setPhotoReview(event.target.checked)} />
            <span>{text("Let AI review my photos for visible wear (optional)", "Cho phép AI xem ảnh để gợi ý tình trạng hao mòn nhìn thấy (không bắt buộc)")}</span>
          </label>
        </div>
        <div>
          <FileDrop accept="image/jpeg,image/png" label={text("Photos of the old bike", "Ảnh xe cũ")} button={text("Choose photos", "Chọn ảnh")} disabled={busy}
            onFiles={(files) => setPhotos([...photos, ...files].slice(0, 3))}>{text("1 to 3 JPEG or PNG photos.", "Từ 1 đến 3 ảnh JPEG hoặc PNG.")}</FileDrop>
          {photos.length > 0 && <p>{photos.map((file) => file.name).join(", ")} <Button type="button" variant="ghost" disabled={busy} onClick={() => { setPhotos([]); uploads.current.clear(); }}>{text("Remove photos", "Bỏ ảnh")}</Button></p>}
        </div>
      </div>
      <WaitButton type="submit" busy={busy} disabled={!photos.length || !stores?.length}>{text("Ask for a quote", "Gửi yêu cầu báo giá")}</WaitButton>
      <p role="status" className={busy || notice ? undefined : "sr-only"}>{phase === "uploading" ? text("Uploading photos…", "Đang tải ảnh…") : phase === "sending" ? text("Sending…", "Đang gửi…") : notice}</p>
      {problem && <p role="alert">{problem}</p>}
    </form>
    <p className="trade-in-resale"><Link className="link" to="/pre-owned">{text("Browse inspected pre-owned bikes", "Xem xe cũ đã kiểm tra đang bán")}</Link></p>
  </div>;
}

// From this amount on the server asks an administrator first (approval_from_vnd).
const approvalFrom = 20_000_000;

/** The offer, and apart from it the refusal with its reason. */
function QuoteForms({ row, locale, admin, busy, problem, decide }: { row: TradeIn; locale: Locale; admin: boolean; busy: boolean; problem: string; decide: (row: TradeIn, action: string, body: object) => Promise<void> }) {
  const text = language(locale);
  const [amount, setAmount] = useState(String(row.credit_vnd ?? ""));
  return <>
    <form onSubmit={(event) => {
      event.preventDefault();
      const credit = Number(amount);
      const note = String(new FormData(event.currentTarget).get("note")).trim();
      void decide(row, "quote", { ...(credit ? { credit_vnd: credit } : {}), note: note || null });
    }}>
      <label>{text("Credit (VND)", "Số tiền thu cũ (VND)")}<Input name="credit" type="number" min={1} max={99_999_999} value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
      <label>{text("Note to the customer", "Ghi chú cho khách")}<Input name="note" maxLength={1000} defaultValue={row.note ?? ""} /></label>
      <p>{text("Check the amount against the photos.", "Đối chiếu số tiền với ảnh.")}{!admin && ` ${text("From {amount} on, an administrator decides first.", "Từ {amount} trở lên, quản trị viên duyệt trước.").replace("{amount}", formatPrice(approvalFrom, locale, "VND"))}`}</p>
      <WaitButton type="submit" busy={busy} error={problem} place={`${row.id}:quote`}>{!admin && Number(amount) >= approvalFrom ? text("Submit for approval", "Gửi duyệt") : row.status === "quoted" ? text("Change quote", "Sửa báo giá") : text("Send quote", "Gửi báo giá")}</WaitButton>
    </form>
    <details><summary>{text("Decline", "Từ chối")}<span className="sr-only">: {row.bike}</span></summary>
      <form onSubmit={(event) => {
        event.preventDefault();
        void decide(row, "decline", { note: String(new FormData(event.currentTarget).get("why")).trim() || null });
      }}>
        <label>{text("Reason the customer reads", "Lý do khách đọc được")}<Input name="why" required maxLength={1000} /></label>
        <WaitButton type="submit" variant="destructive" busy={busy} error={problem} place={`${row.id}:decline`}>{text("Decline request", "Từ chối yêu cầu")}</WaitButton>
      </form>
    </details>
  </>;
}

/** Staff quote or decline trade-ins of their store; every decision is audited. */
export function TradeInDesk({ locale, admin }: { locale: Locale; admin: boolean }) {
  const text = language(locale);
  const [view, setView] = useState("requested");
  const [resaleDraft, setResaleDraft] = useState<ResaleDraft>();
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const { data: rows, error: failed, refreshing } = useAdminData<TradeIn[]>(view === "resale" ? null : `/admin/trade-ins?view=${view}&offset=${offset}&v=${version}`);
  const [notice, setNotice] = useState("");
  const [problem, setProblem] = useState("");
  const status = useRef<HTMLParagraphElement>(null);
  // An answered row leaves the list and takes the pressed button with it.
  useEffect(() => { if (notice) status.current?.focus(); }, [notice]);
  const [busy, setBusy] = useState(false);
  const chooseView = (next: string) => { setOffset(0); setView(next); };
  async function decide(row: TradeIn, action: string, body: object) {
    setBusy(true); setProblem(""); setNotice("");
    try {
      const next = await shopRequest<TradeIn>(`/admin/trade-ins/${row.id}/${action}`, "POST", { revision: row.revision, ...body });
      setNotice(action === "quote" && next.proposed_vnd != null ? text("Sent to an administrator. The customer sees nothing yet.", "Đã gửi quản trị viên duyệt. Khách chưa thấy gì.") : text("Saved.", "Đã lưu."));
    } catch (cause) {
      // Without a clear answer the decision may have arrived: the list is asked again, the decision is not sent again.
      const refused = cause instanceof ShopApiError && cause.status >= 400 && cause.status < 500;
      (refused && cause.code === "trade_in_changed" ? setNotice : setProblem)(refused ? failure(cause, locale)
        : action === "quote" ? text("Quote not confirmed. Check the request in this list before you send it again.", "Chưa xác nhận được báo giá. Hãy xem lại yêu cầu trong danh sách trước khi gửi lại.")
        : text("Decision not confirmed. Check the request in this list before you send it again.", "Chưa xác nhận được quyết định. Hãy xem lại yêu cầu trong danh sách trước khi gửi lại."));
    } finally { setBusy(false); setVersion((value) => value + 1); }
  }
  return <section className="trade-desk">
    <PageHeader title={text("Trade-ins", "Thu cũ đổi mới")} />
    <p role="status" ref={status} tabIndex={-1}>{notice}</p>
    <ViewTabs label={text("Which requests", "Nhóm yêu cầu")} value={view} choose={chooseView}
      views={[["requested", text("To quote", "Cần báo giá")], ["waiting", text("To approve", "Chờ duyệt")], ["quoted", text("Quoted", "Đã báo giá")], ["declined", text("Declined", "Đã từ chối")], ["received", text("Received bikes", "Xe cũ đã nhận")], ["resale", text("Pre-owned resale", "Xe cũ bán lại")]]}>
      {view === "resale" ? <Suspense fallback={<Loading locale={locale} />}><PreOwnedDesk locale={locale} admin={admin} draft={resaleDraft} clearDraft={() => setResaleDraft(undefined)} /></Suspense> : <>
      <details className="trade-terms"><summary>{text("Terms", "Điều kiện")}</summary>
        <p>{text("The customer can use the credit once, on bikes only. Check the old bike against the photos at pickup.", "Khách dùng khoản thu cũ được một lần, chỉ cho xe đạp. Khi khách nhận xe, đối chiếu xe cũ với ảnh.")}</p></details>
      {failed ? <ErrorState title={text("Could not load the trade-ins.", "Không tải được yêu cầu thu cũ.")}
        action={<Button type="button" variant="outline" onClick={() => setVersion((value) => value + 1)}>{text("Retry", "Thử lại")}</Button>} />
        : !rows ? <Loading locale={locale} /> : !rows.length && <Nothing>{text("No requests in this view.", "Không có yêu cầu trong nhóm này.")}</Nothing>}
      {rows?.map((row) => <article key={`${row.id}:${row.revision}`} className="trade-request">
        <div className="trade-evidence">
        <header><h2>{row.bike}</h2><Badge variant="secondary">{text(...states[row.status])}</Badge></header>
        <p>{text("Request", "Yêu cầu số")} {requestCode(row)} · {row.customer_email}</p>
        <p><strong>{text("Condition", "Tình trạng")}: </strong>{row.condition}</p>
        {!!row.photo_ids.length && <ul className="trade-photos">{row.photo_ids.map((id, index) => <EvidencePhoto key={id} src={`/api/admin/trade-ins/${row.id}/photos/${id}`} index={index + 1} locale={locale} />)}</ul>}
        {!!row.photo_findings?.length && <div className="notice" data-tone="info">
          <p><strong>{text("AI photo note", "Ghi chú từ AI về ảnh")}</strong></p>
          <p>{text("These observations may be wrong. Check the photos and make your own decision.", "Nhận xét này có thể sai. Hãy kiểm tra ảnh và tự quyết định.")}</p>
          <ul>{row.photo_findings.map((finding) => Object.hasOwn(photoFindings, finding) && <li key={finding}>{text(...photoFindings[finding])}</li>)}</ul>
        </div>}
        </div>
        <div className="trade-decision">
        {row.credit_vnd !== null && <p className="trade-credit">{formatPrice(row.credit_vnd, locale, "VND")}</p>}
        {row.order_id && <p><UsedOnOrder row={row} locale={locale} /></p>}
        <QuoteValidity row={row} locale={locale} />
        {row.note && <p>{text("Store note", "Ghi chú của cửa hàng")}: {row.note}</p>}
        {row.received_order_id && (row.resale_code && row.resale_slug ? <p className="notice" data-tone="info">
          {text("Listed for resale as", "Đã đăng bán lại với mã")} <strong>{row.resale_code}</strong> ·{" "}
          <Link className="link" to={`/bikes/${encodeURIComponent(row.resale_slug)}`}>{text("View listing", "Xem trang bán")}</Link> ·{" "}
          <Link className="link" to={`/admin/products/${encodeURIComponent(row.resale_slug)}`}>{text("Photos & product", "Ảnh & sản phẩm")}</Link>
        </p> : <p><Button type="button" variant="outline" onClick={() => { setResaleDraft({ trade_in_id: row.id, store_id: row.received_store_id ?? row.store_id }); setView("resale"); }}>{text("List for resale", "Đăng bán lại xe cũ")}</Button></p>)}
        {row.proposed_vnd != null ? <>
          <p className="notice" data-tone="info">{text("Waiting for an administrator", "Chờ quản trị viên duyệt")}: {formatPrice(row.proposed_vnd, locale, "VND")}{row.proposed_note && ` · ${row.proposed_note}`}</p>
          {admin && !row.order_id && <form onSubmit={(event) => {
            event.preventDefault();
            const note = String(new FormData(event.currentTarget).get("reason")).trim();
            const action = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
            void decide(row, String(action), { note: action === "reject" && note || null });
          }}>
            <label>{text("Reason for the staff (required to refuse)", "Lý do cho nhân viên (bắt buộc khi không duyệt)")}<Input name="reason" maxLength={1000} /></label>
            <div className="staff-actions">
              <WaitButton type="submit" value="approve" busy={busy} error={problem} place={`${row.id}:approve`}>{text("Approve", "Duyệt")}</WaitButton>
              <WaitButton type="submit" value="reject" variant="outline" busy={busy} error={problem} place={`${row.id}:reject`}>{text("Refuse", "Không duyệt")}</WaitButton>
            </div>
          </form>}
        </> : row.proposed_note && <p className="notice" data-tone="info">{text("An administrator refused the last quote", "Quản trị viên không duyệt báo giá vừa gửi")}: {row.proposed_note}</p>}
        {row.status !== "declined" && !row.order_id && <QuoteForms row={row} locale={locale} admin={admin} busy={busy} problem={problem} decide={decide} />}
        </div>
      </article>)}
      {view === "received" && <PageButtons locale={locale} offset={offset} go={setOffset} size={50} more={rows?.length === 50 && !refreshing && !busy} />}
      </>}
    </ViewTabs>
  </section>;
}
