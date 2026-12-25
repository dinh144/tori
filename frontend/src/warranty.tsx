import { useEffect, useRef, useState } from "react";
import { ShopApiError, shopRequest } from "./api";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Textarea } from "./components/ui/textarea";
import { useAdminData } from "./staff-request";
import { optionText } from "./variant-choices";
import "./warranty.css";

export type Term = {
  part: Record<Locale, string>; term: number | "lifetime"; condition: Record<Locale, string>;
  source_url: string; read_on: string; ends_on?: string | null;
};
export type WarrantyRequest = { id: string; status: keyof typeof warrantyStates; fault: string; note: string | null; requested_at: string };
export type Unit = {
  unit_id: string; line_id: string; ordinal: number; name: string; size: string | null;
  received_at: string | null; serial: string | null; saved_with_order: boolean; terms: Term[];
  requests: WarrantyRequest[]; can_request: boolean;
};

export const warrantyStates = {
  requested: { vi: "Đang chờ cửa hàng xem", en: "Waiting for the store" },
  accepted: { vi: "Đã tiếp nhận", en: "Accepted" },
  refused: { vi: "Bị từ chối", en: "Refused" },
  sent_to_brand: { vi: "Đã gửi cho hãng", en: "Sent to the brand" },
  repaired: { vi: "Đã sửa xong", en: "Repaired" },
  closed: { vi: "Đã đóng", en: "Closed" },
};

export const day = (value: string, locale: Locale) => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));

export function termText(term: Term["term"], locale: Locale) {
  const vi = locale === "vi";
  if (term === "lifetime") return vi ? "Trọn đời" : "Lifetime";
  const [count, unit] = term % 12 ? [term, "month"] : [term / 12, "year"];
  return vi ? `${count} ${unit === "year" ? "năm" : "tháng"}` : `${count} ${unit}${count === 1 ? "" : "s"}`;
}

export function TermList({ terms, locale }: { terms: Term[]; locale: Locale }) {
  const vi = locale === "vi";
  if (!terms.length) return <p>{vi ? "Chưa ghi nhận bảo hành, hãy hỏi cửa hàng." : "No recorded warranty, ask the store."}</p>;
  const sources = [...new Map(terms.map((term) => [term.source_url, term.read_on]))];
  return <div className="warranty-terms">
    <dl>{terms.map((term) => <div key={term.part.en}>
      <dt>{term.part[locale]}</dt>
      <dd><strong>{termText(term.term, locale)}</strong><p>{term.condition[locale]}</p></dd>
    </div>)}</dl>
    <p>{vi ? "Cửa hàng tóm tắt từ trang của hãng: " : "Summarised by the shop from the maker's page: "}
      {sources.map(([url, read], index) => <span key={url}>{index > 0 && ", "}<a href={url} target="_blank" rel="noreferrer">{new URL(url).hostname.replace("www.", "")}</a> ({vi ? "đọc ngày" : "read on"} {day(read, locale)})</span>)}.</p>
  </div>;
}

export function ProductWarranty({ slug, locale }: { slug: string; locale: Locale }) {
  const vi = locale === "vi";
  const { data, error } = useAdminData<Term[]>(`/products/${encodeURIComponent(slug)}/warranty`);
  return <section className="product-facts" aria-labelledby="warranty-heading">
    <h2 id="warranty-heading">{vi ? "Bảo hành." : "Warranty."}</h2>
    <div>{data ? <TermList terms={data} locale={locale} />
      : <p>{error ? vi ? "Không tải được thông tin bảo hành. Hãy hỏi cửa hàng." : "Could not load the warranty. Ask the store." : vi ? "Đang tải…" : "Loading…"}</p>}</div>
  </section>;
}

/** When each part's warranty ends; it says so when the shop cannot know. */
export function WarrantyDates({ unit, locale }: { unit: Unit; locale: Locale }) {
  const vi = locale === "vi";
  return <>
    <p>{unit.received_at ? `${vi ? "Nhận hàng ngày" : "Received on"} ${day(unit.received_at, locale)}` : vi ? "Chưa ghi nhận ngày bàn giao" : "No handover date recorded"}</p>
    {unit.received_at && unit.terms.length > 0 && <ul>{unit.terms.map((term) => <li key={term.part.en}>{term.part[locale]}: {term.ends_on
      ? `${vi ? "đến" : "until"} ${day(term.ends_on, locale)}`
      : term.term === "lifetime" ? vi ? "không có ngày kết thúc" : "no end date"
      : vi ? "chưa xác định ngày hết hạn, hãy hỏi cửa hàng" : "end date unknown, ask the store"}</li>)}</ul>}
  </>;
}

export function RequestList({ requests, locale }: { requests: WarrantyRequest[]; locale: Locale }) {
  const vi = locale === "vi";
  return <ul>{requests.map((request) => <li key={request.id}>
    {vi ? "Yêu cầu ngày" : "Request of"} {day(request.requested_at, locale)}: <strong>{warrantyStates[request.status][locale]}</strong>
    <p>{request.fault}</p>
    {request.note && <p>{vi ? "Cửa hàng" : "Store"}: {request.note}</p>}
  </li>)}</ul>;
}

function RequestForm({ path, unit, reload, locale }: { path: string; unit: Unit; reload: () => void; locale: Locale }) {
  const vi = locale === "vi";
  const key = useRef("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  return <details><summary>{vi ? "Gửi yêu cầu bảo hành" : "Request warranty service"}</summary>
    <form className="checkout-fields" onSubmit={async (event) => {
      event.preventDefault();
      const fault = new FormData(event.currentTarget).get("fault");
      // The same text keeps its key, so sending it again never makes a second request.
      key.current ||= crypto.randomUUID();
      setBusy(true);
      setNotice("");
      try {
        await shopRequest(`${path}/warranty-requests`, "POST", { unit_id: unit.unit_id, fault }, { "Idempotency-Key": key.current });
        reload();
      } catch (error) {
        const refused = error instanceof ShopApiError && error.status < 500;
        setNotice(refused ? vi ? "Chưa gửi được yêu cầu cho sản phẩm này. Hãy cập nhật trạng thái đơn." : "This item cannot take a request now. Refresh the order status."
          : vi ? "Chưa xác nhận được kết quả. Hãy bấm gửi lại." : "The result is not confirmed. Send it again.");
        setBusy(false);
      }
    }}>
      <label>{vi ? "Mô tả lỗi" : "Describe the fault"}<Textarea name="fault" required maxLength={1000} disabled={busy} onChange={() => { key.current = ""; }} /></label>
      <p>{vi ? "Cửa hàng sẽ xem và trả lời ngay tại đây. Gửi yêu cầu chưa có nghĩa là được bảo hành." : "The store reviews it and answers here. A request is not yet an accepted warranty."}</p>
      <Button type="submit" disabled={busy}>{vi ? "Gửi yêu cầu" : "Send request"}</Button>
      {notice && <p role="alert">{notice}</p>}
    </form>
  </details>;
}

export function OrderWarranty({ path, version, reload, locale }: { path: string; version: number; reload: () => void; locale: Locale }) {
  const vi = locale === "vi";
  const [units, setUnits] = useState<Unit[]>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    void shopRequest<Unit[]>(`${path}/warranty`).then((loaded) => {
      if (active) { setUnits(loaded); setFailed(false); }
    }, () => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [path, version]);
  if (failed) return <p>{vi ? "Không tải được thông tin bảo hành. Hãy cập nhật trạng thái." : "Could not load the warranty. Refresh the status."}</p>;
  if (!units?.length) return null;
  const lines = [...new Set(units.map((unit) => unit.line_id))].map((id) => units.filter((unit) => unit.line_id === id));
  return <>
    <h2>{vi ? "Bảo hành" : "Warranty"}</h2>
    {lines.map((items) => <section className="order-warranty" key={items[0].line_id}>
      <h3>{items[0].name}{items[0].size && ` · ${optionText({ size: items[0].size }, locale)}`}</h3>
      {!items[0].saved_with_order && items[0].terms.length > 0 && <p>{vi ? "Đơn này không lưu điều kiện bảo hành của sản phẩm. Dưới đây là thông tin hiện tại, hãy hỏi cửa hàng để xác nhận." : "This order did not save the warranty terms of this item. This is today's record; ask the store to confirm it."}</p>}
      {items.map((unit) => <div key={unit.unit_id}>
        {items.length > 1 && <h4>{vi ? "Món" : "Unit"} {unit.ordinal}</h4>}
        <WarrantyDates unit={unit} locale={locale} />
        {unit.size && unit.received_at && <p>{vi ? "Số khung" : "Frame serial"}: {unit.serial ?? (vi ? "chưa ghi nhận" : "not recorded")}</p>}
        {unit.requests.length > 0 && <RequestList requests={unit.requests} locale={locale} />}
        {unit.can_request && <RequestForm key={unit.requests.length} path={path} unit={unit} reload={reload} locale={locale} />}
      </div>)}
      {items[0].terms.length ? <details><summary>{vi ? "Điều kiện bảo hành" : "Warranty terms"}</summary><TermList terms={items[0].terms} locale={locale} /></details>
        : <TermList terms={[]} locale={locale} />}
    </section>)}
  </>;
}
