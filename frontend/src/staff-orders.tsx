import { useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { Button } from "./components/ui/button";
import { formatPrice, type Currency, type Locale } from "./api";
import { request, RequestError, useAdminData } from "./staff-request";
import { actions } from "./handover";
import { OpenWarrantyRequests, StaffWarranty } from "./staff-warranty";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Input } from "./components/ui/input";
import { optionText } from "./variant-choices";
import { Label } from "./components/ui/label";
import { storeName, useStores, type Store } from "./use-stores";
import { Loading, Nothing, WaitButton } from "./states";
import { saved } from "./staff-saved";

type Summary = { id: string; state: string; payment_reviews: string[] };
type Row = Summary & { customer_name?: string | null };
type OwnedBike = { id: string; sku: string; last_event_id: number };
type TradeInCredit = { bike: string; amount_minor: number; currency: Currency; store_id: number };
type Order = Summary & {
  operator_store_id: number | null;
  shipments: { id: string; store_id: number; status: string; promised_on: string; tracking: string | null }[];
  transfers: { id: string; source_store_id: number; destination_store_id: number; status: string }[];
  units: { last_event_id: number; owned_bike: OwnedBike | null; id: string; name: string; sku: string; size: string | null; finish: string | null; disposition: string }[];
  pickup: { store_id: number; starts_at: string; state: string; ready?: boolean; can_mark_ready?: boolean } | null;
  cash?: { state: string } | null;
  trade_in?: TradeInCredit | null;
  returns: { id: string; unit_id: string; status: string; reason: string; condition: string | null; verified_issue: string | null; inspection_reason: string | null; photos?: string[]; exchange?: { sku: string; options: Record<string, string>; reserved: boolean; expires_at: string | null } | null; exchange_lot?: string | null }[];
};

const states: Record<string, string> = {
  pending: "Đang chờ", checking: "Đang kiểm tra", kept: "Đã xác nhận", closed: "Đã đóng",
  reserved: "Đã giữ chỗ", preparing: "Đang chuẩn bị", shipped: "Đã gửi", delivered: "Đã giao", cancelled: "Đã hủy",
  allocated: "Đã phân bổ", in_transit: "Đang chuyển", arrived: "Đã đến",
  active: "Đang xử lý", awaiting_receipt: "Chờ nhận", quarantined: "Đã cách ly", restored: "Đã nhập lại kho",
  held: "Đã giữ chỗ", booked: "Đã đặt lịch", collected: "Đã nhận hàng", released: "Đã hủy giữ chỗ", ready_to_collect: "Sẵn sàng để nhận",
  requested: "Đã yêu cầu", approved: "Đã duyệt", rejected: "Đã từ chối", received: "Đã tiếp nhận", completed: "Đã hoàn tất", withdrawn: "Khách đã rút", exchanged: "Đã đổi",
  saleable: "Có thể bán", damaged: "Hư hỏng", unused: "Chưa sử dụng", faulty: "Có lỗi", wrong: "Sai sản phẩm",
  wrong_fit: "Không vừa", ineligible: "Không đủ điều kiện",
};

const reviewReasons: Record<string, { vi: string; en: string }> = {
  invalid_provider_record: { vi: "Dữ liệu Stripe không khớp với đơn hàng", en: "The Stripe record does not match the order" },
  settlement_mismatch: { vi: "Stripe đã thu số tiền khác với đơn hàng", en: "Stripe collected a different amount than the order" },
  payment_unresolved: { vi: "Stripe chưa có kết quả thanh toán cuối cùng", en: "Stripe has no final payment result yet" },
  other_refund_in_review: { vi: "Chờ xử lý khoản hoàn tiền khác của đơn này", en: "Waiting for another refund of this order" },
  session_not_found: { vi: "Không tìm thấy phiên thanh toán trên Stripe", en: "No payment session was found at Stripe" },
  refund_outcome_unknown: { vi: "Chưa rõ Stripe đã hoàn tiền hay chưa", en: "Stripe did not confirm whether the refund went through" },
  provider_refund_missing: { vi: "Không tìm thấy khoản hoàn tiền trên Stripe", en: "The refund was not found at Stripe" },
  dispute_open: { vi: "Khách đang khiếu nại khoản thanh toán", en: "The payment is disputed" },
  unknown_refund: { vi: "Stripe có khoản hoàn tiền không do Tori tạo", en: "Stripe shows a refund Tori did not create" },
  exceeds_capture: { vi: "Tiền hoàn vượt quá số đã thu", en: "The refund exceeds the captured amount" },
  capture_mismatch: { vi: "Số tiền đã thu không khớp với Stripe", en: "The captured amount does not match Stripe" },
};

const exchangeProblems: Record<string, { vi: string; en: string }> = {
  exchange_out_of_stock: { vi: "Món mới đã hết ở cửa hàng này. Có thể duyệt như trả hàng.", en: "The new item is out of stock at this store. You can approve it as a return." },
  exchange_price_differs: { vi: "Món mới nay đã khác giá. Có thể duyệt như trả hàng.", en: "The new item now has a different price. You can approve it as a return." },
  exchange_unavailable: { vi: "Món mới không còn bán. Có thể duyệt như trả hàng.", en: "The new item is no longer sold. You can approve it as a return." },
};

function reviewText(reasons: string[], locale: Locale) {
  return `${locale === "vi" ? "Cần kiểm tra thanh toán" : "Payment needs review"}: ${reasons.map((reason) => reviewReasons[reason]?.[locale] ?? statusLabel(reason, locale)).join(" · ")}`;
}

export function statusLabel(state: string, locale: Locale) {
  return locale === "vi" ? states[state] ?? state : state.replaceAll("_", " ");
}

export function StaffOrders({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [offset, setOffset] = useState(0);
  const [filters, setFilters] = useState({ q: "", state: "", store_id: "" });
  const { data: stores } = useAdminData<Store[]>("/admin/desk-stores");
  const query = new URLSearchParams([["offset", String(offset)], ...Object.entries(filters).filter(([, value]) => value)]);
  const { data, error } = useAdminData<Row[]>(`/admin/orders?${query}`);
  const filter = (change: Partial<typeof filters>) => { setFilters({ ...filters, ...change }); setOffset(0); };
  return <>
    <h1>{vi ? "Đơn hàng" : "Orders"}</h1>
    <OpenWarrantyRequests locale={locale} />
    <form className="staff-actions" role="search" onSubmit={(event) => { event.preventDefault(); filter({ q: String(new FormData(event.currentTarget).get("q")).trim() }); }}>
      <Label className="grow">{vi ? "Tìm theo mã đơn, tên, điện thoại hoặc email" : "Search by order number, name, phone or email"}<Input type="search" name="q" maxLength={320} /></Label>
      <Button type="submit">{vi ? "Tìm" : "Search"}</Button>
      <Label>{vi ? "Trạng thái" : "Status"}<NativeSelect value={filters.state} onChange={(event) => filter({ state: event.target.value })}>
        <NativeSelectOption value="">{vi ? "Tất cả" : "All"}</NativeSelectOption>
        {["pending", "checking", "kept", "closed"].map((state) => <NativeSelectOption key={state} value={state}>{statusLabel(state, locale)}</NativeSelectOption>)}
      </NativeSelect></Label>
      {stores && stores.length > 1 && <Label>{vi ? "Cửa hàng" : "Store"}<NativeSelect value={filters.store_id} onChange={(event) => filter({ store_id: event.target.value })}>
        <NativeSelectOption value="">{vi ? "Tất cả" : "All"}</NativeSelectOption>
        {stores.map((store) => <NativeSelectOption key={store.id} value={store.id}>{vi ? store.name_vi : store.name_en}</NativeSelectOption>)}
      </NativeSelect></Label>}
    </form>
    {error ? <p role="alert">{vi ? "Không tải được đơn hàng." : "Could not load orders."}</p>
      : !data ? <Loading locale={locale} rows={8} />
      : data.length ? <ul className="admin-product-list staff-list">{data.map((row) =>
        <li key={row.id}><Link to={`/admin/orders/${row.id}`}><div><strong>{row.id}</strong><br /><span>{row.customer_name?.trim() || (vi ? "Khách chưa có tên" : "No customer name")}</span></div><span>{statusLabel(row.state, locale)}{!!row.payment_reviews.length && ` · ${reviewText(row.payment_reviews, locale)}`}</span></Link></li>)}</ul>
      : <Nothing next={vi ? "Đổi từ khóa, trạng thái hoặc cửa hàng để tìm đơn khác." : "Change the search, status or store to find other orders."}>{vi ? "Không có đơn hàng." : "No orders found."}</Nothing>}
    <div className="staff-actions">
      <Button disabled={!offset} onClick={() => setOffset(offset - 25)}>{vi ? "Trang trước" : "Previous page"}</Button>
      <Button disabled={data?.length !== 25} onClick={() => setOffset(offset + 25)}>{vi ? "Trang sau" : "Next page"}</Button>
    </div>
  </>;
}

export function StaffOrder({ locale, role }: { locale: Locale; role: string }) {
  const vi = locale === "vi";
  const { orderId } = useParams();
  const path = `/admin/orders/${encodeURIComponent(orderId ?? "")}`;
  const { data, setData, error } = useAdminData<Order>(path);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const pickupStatus = useRef<HTMLParagraphElement>(null);

  async function act(action: string, body?: object, key?: string) {
    setBusy(true);
    setProblem("");
    try {
      await request(`${path}${action}`, {
        method: "POST", body: body ? JSON.stringify(body) : undefined,
        headers: key ? { "Idempotency-Key": key } : undefined,
      });
      setData(await request<Order>(path));
      if (action === "/ready") pickupStatus.current?.focus();
      saved(vi ? "Đã lưu thay đổi." : "Change saved.");
    } catch (error) {
      setProblem((error instanceof RequestError && error.code && exchangeProblems[error.code]?.[locale]) || (vi ? "Không thể xác nhận thay đổi. Hãy tải lại đơn." : "Could not confirm the change. Reload the order."));
    } finally {
      setBusy(false);
    }
  }

  return <>
    <Link className="back-link" to="/admin/orders">← {vi ? "Đơn hàng" : "Orders"}</Link>
    <h1>{vi ? "Chi tiết đơn hàng" : "Order details"}</h1>
    {error ? <p role="alert">{vi ? "Không tìm thấy đơn hàng hoặc bạn không có quyền truy cập." : "Order not found or access denied."}</p>
      : !data ? <Loading locale={locale} /> : <div className="staff-panels">
      <p className="staff-id">{data.id} · {statusLabel(data.state, locale)}</p>
      {!!data.payment_reviews.length && <p role="alert">{reviewText(data.payment_reviews, locale)}</p>}
      <section className="admin-panel"><h2>{vi ? "Sản phẩm" : "Items"}</h2>
        {data.units.length ? <ul>{data.units.map((unit) => <li key={unit.id}>
          <strong>{unit.name}</strong> · {unit.sku}{unit.size && ` · ${unit.size}`}{unit.finish && ` · ${unit.finish}`} · {statusLabel(unit.disposition, locale)}
        </li>)}</ul> : <p>{vi ? "Không có sản phẩm được phân công." : "No assigned items."}</p>}
      </section>
      {data.trade_in && <TradeInPanel credit={data.trade_in} locale={locale} />}
      {data.state === "kept" && data.units.some(u => u.size) && <Evidence units={data.units} locale={locale} busy={busy} error={problem} save={body => act("/handover", body)} />}
      {data.units.map(unit => unit.owned_bike && <OwnedBikeEvidence key={unit.id} unit={unit} bike={unit.owned_bike}
        locale={locale} busy={busy} error={problem} save={body => act("/handover", body)} />)}
      {data.shipments.map((row) => <section key={row.id} className="admin-panel">
        <h2>{vi ? "Giao hàng" : "Shipment"} · {row.store_id}</h2><p>{statusLabel(row.status, locale)} · {row.promised_on}{row.tracking && ` · ${row.tracking}`}</p>
        {data.state === "kept" && row.status === "preparing" && <form className="staff-actions" onSubmit={(event) => {
          event.preventDefault();
          void act(`/shipments/${row.id}/dispatch`, { tracking: new FormData(event.currentTarget).get("tracking") });
        }}><label>{vi ? "Mã vận đơn" : "Tracking number"}<input name="tracking" required maxLength={200} /></label>
          <WaitButton type="submit" busy={busy} error={problem}>{vi ? "Xác nhận gửi" : "Dispatch"}</WaitButton></form>}
        {data.state === "kept" && row.status === "shipped" && <WaitButton busy={busy} error={problem} onClick={() => void act(`/shipments/${row.id}/deliver`)}>{vi ? "Xác nhận đã giao" : "Mark delivered"}</WaitButton>}
      </section>)}
      {data.transfers.map((row) => <section key={row.id} className="admin-panel">
        <h2>{vi ? "Chuyển kho" : "Transfer"} · {row.source_store_id} → {row.destination_store_id}</h2><p>{statusLabel(row.status, locale)}</p>
        {row.status === "allocated" && (role === "admin" || data.operator_store_id === row.source_store_id) && <WaitButton busy={busy} error={problem} onClick={() => void act(`/transfers/${row.id}/dispatch`)}>{vi ? "Gửi hàng chuyển kho" : "Dispatch transfer"}</WaitButton>}
        {row.status === "in_transit" && (role === "admin" || data.operator_store_id === row.destination_store_id) && <WaitButton busy={busy} error={problem} onClick={() => void act(`/transfers/${row.id}/receive`)}>{vi ? "Nhận hàng chuyển kho" : "Receive transfer"}</WaitButton>}
      </section>)}
      {data.pickup && <section className="admin-panel"><h2>{vi ? "Nhận tại cửa hàng" : "Pickup"}</h2>
        <p ref={pickupStatus} tabIndex={-1}>{statusLabel(data.pickup.ready ? "ready_to_collect" : data.pickup.state, locale)} · {new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(data.pickup.starts_at))}</p>
        {data.pickup.state === "booked" && <div className="staff-actions">
          {/* "Ready" stays last: it goes away once pressed, and a late second click must not mark the order collected. */}
          {data.cash?.state !== "cash_due" && <WaitButton busy={busy} error={problem} onClick={() => void act("/collect")}>{vi ? "Xác nhận đã nhận hàng" : "Mark collected"}</WaitButton>}
          {data.pickup.can_mark_ready && <WaitButton busy={busy} error={problem} onClick={() => void act("/ready")}>{vi ? "Báo sẵn sàng" : "Mark ready"}</WaitButton>}
        </div>}
      </section>}
      <StaffWarranty path={path} order={data} locale={locale} />
      {data.returns.map((claim) => <section key={claim.id} className="admin-panel">
        <h2>{claim.exchange ? vi ? "Đổi hàng" : "Exchange" : vi ? "Trả hàng" : "Return"} · {data.units.filter((unit) => unit.id === claim.unit_id).map((unit) => `${unit.name} · ${unit.sku}`)}</h2>
        <p>{statusLabel(claim.status, locale)} · {claim.reason}</p>
        {claim.exchange && <p>{vi ? "Đổi sang" : "New item"}: {[claim.exchange.sku, optionText(claim.exchange.options, locale), claim.exchange_lot && `${vi ? "lô" : "lot"} ${claim.exchange_lot}`].filter(Boolean).join(" · ")}
          {claim.exchange.reserved ? ` · ${vi ? "đang giữ" : "held"}${claim.exchange.expires_at ? ` ${vi ? "đến" : "until"} ${new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(claim.exchange.expires_at))}` : ""}`
            : ["approved", "received"].includes(claim.status) ? ` · ${vi ? "không giữ hàng, xử lý như trả hàng" : "not held, handle as a return"}` : ""}</p>}
        {!!claim.photos?.length && <p className="flex flex-wrap gap-2">{claim.photos.map((id, index) => <a key={id} href={`/api${path}/return-photos/${id}`} target="_blank" rel="noreferrer">
          <img className="h-24 w-24 object-cover" src={`/api${path}/return-photos/${id}`} alt={vi ? `Ảnh lỗi ${index + 1}` : `Fault photo ${index + 1}`} loading="lazy" />
        </a>)}</p>}
        {claim.inspection_reason && <p>{claim.inspection_reason} · {[claim.condition, claim.verified_issue].filter((value): value is string => !!value).map((value) => statusLabel(value, locale)).join(" · ")}</p>}
        {(claim.status === "approved" || claim.status === "received" && claim.exchange?.reserved || role === "admin" && ["requested", "received"].includes(claim.status)) && <form className="staff-actions" onSubmit={(event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          const submitter = (event.nativeEvent as SubmitEvent).submitter;
          void act(`/returns/${claim.id}`, { ...Object.fromEntries(form), action: submitter?.getAttribute("value") }, crypto.randomUUID());
        }}>
          <label>{vi ? "Lý do" : "Reason"}<input name="reason" required maxLength={1000} /></label>
          {claim.status === "approved" ? <>
            <label>{vi ? "Tình trạng" : "Condition"}<select name="condition" required defaultValue=""><option value="" disabled>—</option>{["saleable", "damaged"].map((choice) => <option key={choice} value={choice}>{statusLabel(choice, locale)}</option>)}</select></label>
            <label>{vi ? "Vấn đề đã xác minh" : "Verified issue"}<select name="verified_issue" required defaultValue=""><option value="" disabled>—</option>{["unused", "faulty", "wrong", "wrong_fit", "ineligible"].map((choice) => <option key={choice} value={choice}>{statusLabel(choice, locale)}</option>)}</select></label>
            <WaitButton type="submit" value="receive" busy={busy} error={problem}>{vi ? "Tiếp nhận" : "Receive return"}</WaitButton>
          </> : claim.status === "requested" ? <>
            <WaitButton type="submit" value="approve" busy={busy} error={problem}>{claim.exchange ? vi ? "Duyệt đổi, giữ hàng" : "Approve and hold new item" : vi ? "Duyệt" : "Approve"}</WaitButton>
            {claim.exchange && <WaitButton type="submit" value="approve_as_return" busy={busy} error={problem}>{vi ? "Duyệt như trả hàng" : "Approve as return"}</WaitButton>}
            <WaitButton type="submit" value="reject" busy={busy} error={problem}>{vi ? "Từ chối" : "Reject"}</WaitButton>
          </> : <>
            {claim.exchange?.reserved && <WaitButton type="submit" value="exchange" busy={busy} error={problem}>{vi ? "Đã giao món mới" : "New item handed over"}</WaitButton>}
            {role === "admin" && <WaitButton type="submit" value="settle" busy={busy} error={problem}>{claim.exchange?.reserved ? vi ? "Trả hàng, không đổi" : "Return instead of exchange" : vi ? "Hoàn tất trả hàng" : "Settle return"}</WaitButton>}
          </>}
        </form>}
      </section>)}
    </div>}
  </>;
}

function TradeInPanel({ credit, locale }: { credit: TradeInCredit; locale: Locale }) {
  const vi = locale === "vi";
  const store = useStores()?.find((item) => item.id === credit.store_id);
  return <section className="admin-panel"><h2>{vi ? "Thu cũ đổi mới" : "Trade-in"}</h2>
    <p><strong>{credit.bike}</strong> · {formatPrice(credit.amount_minor, locale, credit.currency)}</p>
    <p>{vi ? "Cửa hàng báo giá" : "Quoted by"}: {store ? storeName(store, locale) : credit.store_id}</p>
  </section>;
}

function Evidence({ units, locale, busy, error, save }: {
  units: Order["units"]; locale: Locale; busy: boolean; error: string; save: (body: object) => Promise<void>;
}) {
  const vi = locale === "vi";
  const [kind, setKind] = useState("inspection");
  const label = (unit: Order["units"][number]) => <option key={unit.id} value={unit.id}>{unit.sku} · {unit.id.slice(0, 8)}</option>;
  return <section className="admin-panel">
    <h2>{vi ? "Phiếu bàn giao" : "Handover Card"}</h2>
    <form className="bike-item" onSubmit={event => {
      event.preventDefault();
      const fields = Object.fromEntries(new FormData(event.currentTarget));
      const bike = units.find(u => u.id === fields.bike_unit_id);
      if (bike) void save({ kind, previous: bike.last_event_id, unit_id: bike.id, ...fields });
    }}>
      <label>{vi ? "Xe đã giao" : "Received bike"}<NativeSelect name="bike_unit_id" required>{units.filter(u => u.size).map(label)}</NativeSelect></label>
      <label>{vi ? "Thực tế bàn giao" : "Actual work"}<NativeSelect value={kind} onChange={e => setKind(e.target.value)}>
        {Object.entries(actions).map(([key, text]) => <option value={key} key={key}>{text[locale]}</option>)}
      </NativeSelect></label>
      {kind !== "inspection" && <label>{vi ? "Sản phẩm" : "Supplied unit"}<NativeSelect name="unit_id" required>
        {units.filter(u => !u.owned_bike && (!u.size || kind === "service" || kind === "replacement")).map(label)}
      </NativeSelect></label>}
      {kind === "installed" && <label>{vi ? "Vị trí lắp" : "Installed position"}<Input name="position" required /></label>}
      {kind === "service" && <label>{vi ? "Mã lịch đã hoàn tất" : "Completed booking ID"}<Input name="booking_id" required /></label>}
      {kind === "replacement" && <>
        <label>{vi ? "Mã sản phẩm thay thế" : "Replacement SKU"}<Input name="substitute_sku" required /></label>
        <label>{vi ? "Lô thay thế" : "Replacement lot"}<Input name="substitute_lot" required /></label>
        <label>{vi ? "Mã xác nhận đồng ý" : "Consent reference"}<Input name="consent_reference" required /></label>
      </>}
      <WaitButton type="submit" busy={busy} error={error}>{vi ? "Ghi nhận bàn giao" : "Record handover"}</WaitButton>
    </form>
  </section>;
}

function OwnedBikeEvidence({ unit, bike, locale, busy, error, save }: {
  unit: Order["units"][number]; bike: OwnedBike; locale: Locale; busy: boolean; error: string; save: (body: object) => Promise<void>;
}) {
  const vi = locale === "vi";
  return <section className="admin-panel">
    <h2>{vi ? "Lắp phụ tùng lên xe đã mua" : "Installation on an owned bike"}</h2>
    <p>{unit.sku} · {unit.id.slice(0, 8)} → {bike.sku} · {bike.id.slice(0, 8)}</p>
    <form className="bike-item" onSubmit={event => {
      event.preventDefault();
      const position = new FormData(event.currentTarget).get("position");
      void save({ kind: "installed", bike_unit_id: bike.id, unit_id: unit.id, previous: bike.last_event_id, position });
    }}>
      <label>{vi ? "Vị trí lắp" : "Installed position"}<Input name="position" required maxLength={200} /></label>
      <WaitButton type="submit" busy={busy} error={error}>{vi ? "Ghi nhận lắp đặt" : "Record installation"}</WaitButton>
    </form>
  </section>;
}
