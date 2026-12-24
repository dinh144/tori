import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { formatPrice, ShopApiError, shopRequest } from "./api";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { FileDrop } from "./file-drop";
import { Loading, Nothing, WaitButton } from "./states";
import { useStores } from "./use-stores";
import { ViewTabs } from "./view-tabs";

export type TradeIn = { id: string; store_id: number; bike: string; condition: string; status: "requested" | "quoted" | "declined"; credit_vnd: number | null; note: string | null;
  order_id: string | null; requested_at: string; revision: number; photo_ids: string[]; usable: boolean; customer_email?: string; order_open?: boolean };

const states: Record<TradeIn["status"], [string, string]> = { requested: ["Waiting for a quote", "Đang chờ báo giá"], quoted: ["Quoted", "Đã báo giá"], declined: ["Declined", "Đã từ chối"] };
const failures: Record<string, [string, string]> = {
  trade_in_open_limit: ["You already have three requests waiting for a quote.", "Bạn đang có ba yêu cầu chờ báo giá."],
  photo_unavailable: ["A photo could not be attached. Choose the photos again.", "Không đính kèm được ảnh. Hãy chọn lại ảnh."],
  trade_in_changed: ["Someone else just handled this request. Check it again.", "Yêu cầu vừa được người khác xử lý. Hãy xem lại."],
  trade_in_closed: ["This credit is already on an order or declined; it cannot change.", "Khoản thu cũ này đã gắn với đơn hàng hoặc đã từ chối, không thể thay đổi."],
  trade_in_credit_required: ["Enter the credit amount.", "Hãy nhập số tiền thu cũ."],
  trade_in_reason_required: ["Write the reason for the customer.", "Hãy ghi lý do để khách biết."],
};

const language = (locale: Locale) => (english: string, vietnamese: string) => locale === "en" ? english : vietnamese;
const failure = (cause: unknown, locale: Locale) => {
  const text = language(locale);
  const known = cause instanceof ShopApiError ? failures[cause.code ?? ""] : undefined;
  if (known) return text(...known);
  if (cause instanceof ShopApiError && [413, 415, 422].includes(cause.status)) return text("Check the details. Photos must be JPEG or PNG, up to 8 MiB and 4096 px per side.", "Hãy kiểm tra lại thông tin. Ảnh phải là JPEG hoặc PNG, tối đa 8 MiB và 4096 px mỗi chiều.");
  if (cause instanceof ShopApiError && cause.status === 429) return text("You have uploaded too many photos. Try again in a minute.", "Bạn đã tải lên quá nhiều ảnh. Hãy thử lại sau một phút.");
  return text("Could not complete this request. Nothing was changed; try again.", "Không thể hoàn tất yêu cầu. Chưa có gì thay đổi, hãy thử lại.");
};
// Staff check the old bike when the customer collects the new one; a delivered order has no such check.
const collectNote = (locale: Locale, pickup?: boolean) => pickup
  ? language(locale)("Bring the old bike when you come to collect the new one.", "Mang xe cũ khi đến nhận xe mới.")
  : language(locale)("If you collect the new bike at a store, bring the old bike.", "Nếu nhận xe mới tại cửa hàng, hãy mang theo xe cũ.");
/** Leave `pickup` out while the customer has not chosen between pickup and delivery. */
export const handoverNote = (locale: Locale, pickup?: boolean) => {
  const text = language(locale);
  const check = pickup === false ? "" : `${collectNote(locale, pickup)} `;
  return check + text("The credit is for bikes on one order, never cash.", "Khoản thu cũ chỉ trừ vào giá xe trên một đơn hàng, không đổi ra tiền mặt.");
};

async function upload(file: File) {
  const response = await fetch("/api/trade-in-photos", { method: "POST", credentials: "same-origin", body: file, headers: { "Content-Type": "application/octet-stream" } });
  if (!response.ok) throw new ShopApiError(response.status);
  return (await response.json() as { id: string }).id;
}

function Details({ row, locale, photo }: { row: TradeIn; locale: Locale; photo: (id: string) => string }) {
  const text = language(locale);
  const used = text("Used on an order", "Đã dùng cho đơn hàng");
  return <>
    <p><strong>{row.bike}</strong> · {text(...states[row.status])}{row.credit_vnd !== null && <> · {formatPrice(row.credit_vnd, locale, "VND")}</>}{row.order_id && <> · {row.order_open ? <Link to={`/admin/orders/${row.order_id}`}>{used}</Link> : used}</>}</p>
    {row.status === "quoted" && !row.order_id && <p>{collectNote(locale)}</p>}
    <p>{row.condition}</p>
    {row.note && <p>{text("Store note", "Ghi chú của cửa hàng")}: {row.note}</p>}
    <span className="flex flex-wrap gap-2">{row.photo_ids.map((id, index) => <a key={id} href={photo(id)} target="_blank" rel="noreferrer">
      <img className="h-20 w-20 object-cover" src={photo(id)} alt={`${text("Photo", "Ảnh")} ${index + 1}`} loading="lazy" /></a>)}</span>
  </>;
}

/** A member asks for a trade-in quote and sees the credit they hold. */
export function TradeIns({ locale }: { locale: Locale }) {
  const text = language(locale);
  const stores = useStores();
  const [rows, setRows] = useState<TradeIn[]>();
  const [photos, setPhotos] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const uploads = useRef(new Map<File, string>());
  const key = useRef(crypto.randomUUID());
  const load = () => shopRequest<TradeIn[]>("/me/trade-ins").then(setRows, () => setRows([]));
  useEffect(() => { void load(); }, []);
  return <section aria-labelledby="trade-in-title">
    <h2 id="trade-in-title">{text("Trade in your bike", "Thu cũ đổi mới")}</h2>
    <p>{text("Send photos of your old bike. The store quotes a credit for a new bike.", "Gửi ảnh xe cũ. Cửa hàng báo giá khoản thu cũ để trừ vào giá xe mới.")} {handoverNote(locale)}</p>
    {!rows ? <Loading locale={locale} rows={2} /> : !rows.length ? null
      : <ul>{rows.map((row) => <li key={row.id}><Details row={row} locale={locale} photo={(id) => `/api/trade-ins/${row.id}/photos/${id}`} /></li>)}</ul>}
    <form className="checkout-fields" onSubmit={async (event) => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      const target = event.currentTarget;
      setBusy(true); setNotice("");
      try {
        // A photo that arrived is kept for the next try.
        for (const file of photos) if (!uploads.current.has(file)) uploads.current.set(file, await upload(file));
        await shopRequest("/trade-ins", "POST", { store_id: Number(form.get("store")), bike: form.get("bike"), condition: form.get("condition"), photo_ids: photos.map((file) => uploads.current.get(file)) }, { "Idempotency-Key": key.current });
        key.current = crypto.randomUUID();
        target.reset(); setPhotos([]);
        setNotice(text("Request sent. The store's quote will show here.", "Đã gửi yêu cầu. Báo giá của cửa hàng sẽ hiện ở đây."));
        await load();
      } catch (cause) { setNotice(failure(cause, locale)); } finally { setBusy(false); }
    }}>
      <label>{text("Store that checks the bike", "Cửa hàng kiểm tra xe")}<NativeSelect name="store" required>
        {stores?.map((store) => <NativeSelectOption key={store.id} value={store.id}>{store[`name_${locale}`]}</NativeSelectOption>)}
      </NativeSelect></label>
      <label>{text("Old bike (brand, model, year)", "Xe cũ (hãng, mẫu, năm)")}<Input name="bike" required maxLength={200} /></label>
      <label>{text("Condition", "Tình trạng")}<Textarea name="condition" required maxLength={1000} /></label>
      <FileDrop accept="image/jpeg,image/png" label={text("Photos of the old bike", "Ảnh xe cũ")} button={text("Choose photos", "Chọn ảnh")} disabled={busy}
        onFiles={(files) => setPhotos([...photos, ...files].slice(0, 3))}>{text("1 to 3 JPEG or PNG photos. Only you and the store can see them.", "1 đến 3 ảnh JPEG hoặc PNG. Chỉ bạn và cửa hàng xem được.")}</FileDrop>
      {photos.length > 0 && <p>{photos.map((file) => file.name).join(", ")} <Button type="button" variant="ghost" onClick={() => setPhotos([])}>{text("Remove photos", "Bỏ ảnh")}</Button></p>}
      <p role="status">{notice}</p>
      <WaitButton type="submit" busy={busy} disabled={!photos.length || !stores?.length}>{text("Ask for a quote", "Gửi yêu cầu báo giá")}</WaitButton>
    </form>
  </section>;
}

/** Staff quote or decline trade-ins of their store; every decision is audited. */
export function TradeInDesk({ locale }: { locale: Locale }) {
  const text = language(locale);
  const [view, setView] = useState("requested");
  const [rows, setRows] = useState<TradeIn[]>();
  const [failed, setFailed] = useState(false);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => shopRequest<TradeIn[]>(`/admin/trade-ins?view=${view}`).then((loaded) => { setRows(loaded); setFailed(false); }, () => setFailed(true));
  useEffect(() => { setRows(undefined); void load(); }, [view]);
  return <section className="admin-panel">
    <h1>{text("Trade-ins", "Thu cũ đổi mới")}</h1>
    <p>{text("Quote a credit from the photos. The customer can use it once, on bikes only. Check the old bike against the photos at pickup.", "Báo giá thu cũ dựa trên ảnh. Khách dùng được một lần, chỉ cho xe đạp. Khi khách nhận xe, đối chiếu xe cũ với ảnh.")}</p>
    <p role="status">{notice}</p>
    {failed && <p role="alert">{text("Could not load the trade-ins.", "Không tải được yêu cầu thu cũ.")}</p>}
    <ViewTabs label={text("Which requests", "Nhóm yêu cầu")} value={view} choose={setView}
      views={[["requested", text("To quote", "Cần báo giá")], ["quoted", text("Quoted", "Đã báo giá")], ["declined", text("Declined", "Đã từ chối")]]}>
      {!rows ? !failed && <Loading locale={locale} /> : !rows.length && <Nothing>{text("Nothing here.", "Không có yêu cầu nào.")}</Nothing>}
      {rows?.map((row) => <article key={`${row.id}:${row.revision}`} className="bike-item">
        <p>{row.customer_email}</p>
        <Details row={row} locale={locale} photo={(id) => `/api/admin/trade-ins/${row.id}/photos/${id}`} />
        {row.status !== "declined" && !row.order_id && <form onSubmit={async (event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          const action = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
          const credit = Number(form.get("credit"));
          const note = String(form.get("note")).trim();
          setBusy(true); setNotice("");
          try {
            await shopRequest(`/admin/trade-ins/${row.id}/${action}`, "POST", { revision: row.revision, ...(action === "quote" && credit ? { credit_vnd: credit } : {}), note: note || null });
            setNotice(text("Saved.", "Đã lưu."));
          } catch (cause) { setNotice(failure(cause, locale)); } finally { setBusy(false); await load(); }
        }}>
          <label>{text("Credit (VND)", "Số tiền thu cũ (VND)")}<Input name="credit" type="number" min={1} max={99_999_999} defaultValue={row.credit_vnd ?? ""} /></label>
          <label>{text("Note to the customer (required to decline)", "Ghi chú cho khách (bắt buộc khi từ chối)")}<Input name="note" maxLength={1000} defaultValue={row.note ?? ""} /></label>
          <div className="staff-actions">
            <Button type="submit" value="quote" disabled={busy}>{row.status === "quoted" ? text("Change quote", "Sửa báo giá") : text("Send quote", "Gửi báo giá")}</Button>
            <Button type="submit" value="decline" variant="outline" disabled={busy}>{text("Decline", "Từ chối")}</Button>
          </div>
        </form>}
      </article>)}
    </ViewTabs>
  </section>;
}
