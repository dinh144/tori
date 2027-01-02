import { useEffect, useRef, useState } from "react";
import { ChevronRight } from "lucide-react";
import { Link, useLocation, useParams } from "react-router";
import { Button } from "./components/ui/button";
import { formatPrice, orderCode, trackingText, type Currency, type Locale } from "./api";
import { staffOrderStatus, statusLabel } from "./staff-status";
import { DeskPicker } from "./staff-desk-controls";
import { request, RequestError, useAdminData } from "./staff-request";
import { pageName } from "./admin-nav";
import { actions } from "./handover-actions";
import { refundStatus } from "./refund-status";
import { OpenWarrantyRequests, StaffWarranty } from "./staff-warranty";
import { day } from "./warranty";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "./components/ui/alert-dialog";
import { ConfirmButton } from "./confirm-button";
import { Input } from "./components/ui/input";
import { optionText } from "./variant-choices";
import { Label } from "./components/ui/label";
import { hasLeft, TripNotes, useTrips } from "./delivery-trip";
import { ParcelBack, TripDesk } from "./staff-trip";
import { storeName, useStores, type Store } from "./use-stores";
import { ErrorState, Loading, Nothing, PageHeader, Rows, WaitButton } from "./states";
import { RecordCell, RecordList, TableBody, TableHead, TableHeader, TableRow } from "./components/ui/table";
import "./staff-orders.css";
import { saved } from "./staff-saved";
import { CounterAftercare, type CounterFacts } from "./counter-aftercare";
import { OrderRepair, type RepairFacts } from "./order-repair";
import { ReceivedBike, refusals, StaffCash } from "./staff-cash";
import { BikePhotos } from "./trade-in";
import { NoNamesHint } from "./no-names-hint";
import "./bike-item.css";

type Summary = { id: string; state: string; cancelled?: boolean; payment_reviews: string[]; demo?: boolean };
type Row = Summary & { customer_name?: string | null; placed_at?: string | null; currency: Currency; total_minor?: number | null;
  name_en?: string | null; name_vi?: string | null; item_count?: number; fulfilment?: string | null; payment_status?: string };
type OwnedBike = { id: string; sku: string; last_event_id: number };
type TradeInCredit = { id: string; bike: string; condition: string; photo_ids: string[]; amount_minor: number; currency: Currency; store_id: number; received_order_id?: string | null };
type Order = Summary & {
  customer_name?: string | null;
  customer_phone?: string | null;
  customer_email?: string | null;
  total_minor?: number | null;
  payment_method?: string | null;
  payment_status?: string;
  amount_due_minor?: number | null;
  operator_store_id: number | null;
  counter?: CounterFacts | null;
  repair?: RepairFacts | null;
  delivery?: { name: string; address: string; phone: string } | null;
  shipments: { id: string; store_id: number; status: string; promised_on: string; delivered_at?: string | null; tracking: string | null; cash_delivery_attempts?: number }[];
  transfers: { id: string; source_store_id: number; destination_store_id: number; status: string }[];
  checks?: { id: number; recorded_at: string; recorded_by: string; bike_unit_id: string; kind: keyof typeof actions; sku: string; position: string | null; service: string | null }[];
  units: { last_event_id: number; owned_bike: OwnedBike | null; can_hand_over?: boolean; id: string; name: string; sku: string; size: string | null; finish: string | null; disposition: string; shipment_id: string | null; pickup_store_id?: number | null }[];
  pickup: { store_id: number; starts_at: string; collected_at?: string | null; state: string; ready?: boolean; can_mark_ready?: boolean; trade_in_refund_minor?: number | null; trade_in_visits?: HandoverVisit[] } | null;
  cash?: { state: string; amount_minor: number; deposit_minor?: number } | null;
  cash_receipt?: { amount_minor: number; recorded_at: string; recorded_by: string; store_id: number; store_name_vi: string; store_name_en: string } | null;
  cash_deadline?: string | null;
  cash_refunds?: { id: string; amount_minor: number; status: string }[];
  trade_in?: TradeInCredit | null;
  currency: Currency;
  refunds?: { amount_minor: number; status: string; includes_delivery_fee: boolean }[];
  returns: { id: string; unit_id: string; status: string; reason: string; condition: string | null; verified_issue: string | null; inspection_reason: string | null; unused_return_ineligible: boolean; photos?: string[]; exchange?: { sku: string; options: Record<string, string>; reserved: boolean; expires_at: string | null } | null; exchange_lot?: string | null }[];
};

export const reviewReasons: Record<string, { vi: string; en: string }> = {
  invalid_provider_record: { vi: "Dữ liệu Stripe không khớp với đơn hàng", en: "The Stripe record does not match the order" },
  settlement_mismatch: { vi: "Stripe đã thu số tiền khác với đơn hàng", en: "Stripe collected a different amount than the order" },
  payment_unresolved: { vi: "Stripe chưa có kết quả thanh toán cuối cùng", en: "Stripe has no final payment result yet" },
  other_refund_in_review: { vi: "Chờ xử lý khoản hoàn tiền khác của đơn này", en: "Waiting for another refund of this order" },
  session_not_found: { vi: "Không tìm thấy phiên thanh toán trên Stripe", en: "No payment session was found at Stripe" },
  refund_outcome_unknown: { vi: "Chưa rõ Stripe đã hoàn tiền hay chưa", en: "Stripe did not confirm whether the refund went through" },
  refund_refused: { vi: "Khoản hoàn tiền bị từ chối nhiều lần", en: "The refund was refused several times" },
  refund_bounced: { vi: "Stripe báo đã hoàn tiền, sau đó báo không thành công", en: "Stripe reported the refund as done, then as failed" },
  provider_refund_missing: { vi: "Không tìm thấy khoản hoàn tiền trên Stripe", en: "The refund was not found at Stripe" },
  dispute_open: { vi: "Khách đang khiếu nại khoản thanh toán", en: "The payment is disputed" },
  unknown_refund: { vi: "Stripe có khoản hoàn tiền không do Tori tạo", en: "Stripe shows a refund Tori did not create" },
  exceeds_capture: { vi: "Tiền hoàn vượt quá số đã thu", en: "The refund exceeds the captured amount" },
  bank_wrong_amount: { vi: "Chuyển khoản sai số tiền: hãy trả lại bằng tay", en: "The transfer was not the right amount: send it back by hand" },
  bank_late: { vi: "Chuyển khoản đến khi đơn đã đóng: hãy trả lại bằng tay", en: "The transfer came after the order closed: send it back by hand" },
  bank_second: { vi: "Khách chuyển khoản thêm lần nữa: hãy trả lại bằng tay", en: "The customer transferred once more: send it back by hand" },
  bank_not_kept: { vi: "Đã chuyển khoản nhưng hết hàng hoặc hết chỗ: hãy trả lại bằng tay", en: "Paid by transfer, but the stock or the place was gone: send it back by hand" },
  bank_refund: { vi: "Đơn trả bằng chuyển khoản: hãy hoàn tiền bằng tay", en: "The order was paid by bank transfer: refund it by hand" },
  capture_mismatch: { vi: "Số tiền đã thu không khớp với Stripe", en: "The captured amount does not match Stripe" },
};

const goneBy = { vi: "Bước này đã được ghi nhận hoặc không còn làm được. Hãy tải lại đơn để xem trạng thái mới.", en: "This step was already recorded or is no longer possible. Reload the order to see its new state." };

const problems: Record<string, { vi: string; en: string }> = {
  ...Object.fromEntries(["shipment_not_dispatchable", "shipment_not_deliverable", "transfer_not_dispatchable", "transfer_not_receivable", "return_transition_unavailable", "order_changed", "handover_changed"].map((code) => [code, goneBy])),
  pickup_not_ready: { vi: "Đơn này chưa đủ hàng tại cửa hàng hoặc không còn chờ khách đến nhận. Hãy tải lại đơn để xem trạng thái mới.", en: "The items are not all at the store, or this order no longer waits to be collected. Reload the order to see its new state." },
  goods_needed_by_booking: refusals.goods_needed_by_booking,
  fit_withdrawal_unresolved: refusals.fit_withdrawal_unresolved,
  order_refunded: { vi: "Đơn này đã được hoàn tiền. Đừng giao hàng.", en: "This order was refunded. Do not hand over the items." },
  exchange_out_of_stock: { vi: "Món mới đã hết ở cửa hàng này. Có thể duyệt như trả hàng.", en: "The new item is out of stock at this store. You can approve it as a return." },
  exchange_price_differs: { vi: "Món mới nay đã khác giá. Có thể duyệt như trả hàng.", en: "The new item now has a different price. You can approve it as a return." },
  delivery_attempt_recorded: { vi: "Lần giao này đã được ghi nhận rồi. Hãy tải lại đơn để xem số lần giao.", en: "This visit has already been recorded. Reload the order to see the number of visits." },
  new_trip_required: { vi: "Lần giao này đã được ghi nhận rồi. Hãy bắt đầu giao lại trước.", en: "This visit has already been recorded. Start the delivery again first." },
  parcel_return_unavailable: { vi: "Kiện hàng này không đang trên đường về cửa hàng. Có thể một đồng nghiệp đã nhận lại rồi.", en: "This parcel is not on its way back to the store. A colleague may have taken it back already." },
  parcel_has_tracking: { vi: "Kiện hàng này đã có mã vận đơn nên không giao mô phỏng được. Hãy tải lại đơn.", en: "This parcel already has a tracking number, so its delivery cannot be simulated. Reload the order." },
  exchange_unavailable: { vi: "Món mới không còn bán. Có thể duyệt như trả hàng.", en: "The new item is no longer sold. You can approve it as a return." },
};

function reviewText(reasons: string[], locale: Locale) {
  return `${locale === "vi" ? "Cần kiểm tra thanh toán" : "Payment needs review"}: ${reasons.map((reason) => reviewReasons[reason]?.[locale] ?? statusLabel(reason, locale)).join(" · ")}`;
}

const demoLabel = (locale: Locale) => locale === "vi" ? "Dữ liệu demo" : "Demo data";
const payments: Record<string, { vi: string; en: string }> = {
  unpaid: { vi: "Chưa thanh toán", en: "Unpaid" }, deposit_paid: { vi: "Đã đặt cọc", en: "Deposit paid" }, paid: { vi: "Đã thanh toán", en: "Paid" },
  checking: { vi: "Đang kiểm tra thanh toán", en: "Checking the payment" }, no_charge: { vi: "Không cần trả", en: "Nothing to pay" },
  refund_due: { vi: "Chờ hoàn tiền", en: "Refund due" }, partly_refunded: { vi: "Đã hoàn một phần", en: "Partly refunded" }, refunded: { vi: "Đã hoàn tiền", en: "Refunded" },
};
const ways: Record<string, { vi: string; en: string }> = { pickup: { vi: "Nhận tại cửa hàng", en: "Pickup" }, delivery: { vi: "Giao hàng", en: "Delivery" } };

function bought(row: Row, locale: Locale) {
  const name = locale === "vi" ? row.name_vi : row.name_en;
  const more = (row.item_count ?? 0) - 1;
  return name && more > 0 ? locale === "vi" ? `${name} và ${more} món khác` : `${name} and ${more} more` : name;
}

/** "active" says only that a unit was not cancelled or returned; the shipment or pickup says whether the customer has it. */
function unitState(unit: Order["units"][number], order: Order) {
  if (unit.disposition !== "active") return unit.disposition;
  const handedOver = unit.shipment_id ? order.shipments.find((row) => row.id === unit.shipment_id)?.status : order.pickup?.state;
  if (handedOver === "delivered" || handedOver === "collected") return handedOver;
  return !unit.shipment_id && order.pickup?.ready ? "ready_to_collect" : "active";
}

function missedDelivery({ status, cash_delivery_attempts }: Order["shipments"][number], cash: boolean, locale: Locale) {
  const vi = locale === "vi";
  if (!cash) {
    if (status === "returned") return vi ? "Không giao được hàng và hàng đã về cửa hàng. Tiền hàng được hoàn cho khách, không gồm phí giao hàng." : "The parcel could not be delivered and is back at the store. Its items are refunded, without the delivery fee.";
    if (status === "returning") return vi ? "Không giao được hàng nên sẽ không giao lại. Khi hàng về cửa hàng, hãy kiểm tra hàng rồi ghi nhận ở đây. Lúc đó tiền hàng mới được hoàn." : "The parcel could not be delivered and will not be sent again. When the items are back at the store, inspect them and record it here. Only then are they refunded.";
    if (status === "shipped" && cash_delivery_attempts) return vi ? "Lần giao đầu không gặp khách. Còn giao thêm một lần nữa. Nếu vẫn không gặp, kiện hàng phải về cửa hàng." : "The customer was missed on the first visit. One more visit is left. If they are missed again, the parcel comes back to the store.";
  }
  if (status === "returned") return vi ? "Không giao được hàng nên sẽ không giao lại. Khách không phải trả tiền." : "The parcel could not be delivered and will not be sent again. The customer has nothing to pay.";
  if (status === "returning") return vi ? "Không giao được hàng nên sẽ không giao lại. Khách không phải trả tiền. Khi hàng về cửa hàng, hãy kiểm tra hàng rồi ghi nhận ở mục “Thanh toán”." : "The parcel could not be delivered and will not be sent again. The customer has nothing to pay. When the items are back at the store, inspect them and record it under “Payment”.";
  if (status === "shipped" && cash_delivery_attempts) return vi ? "Lần giao đầu không gặp khách. Còn giao thêm một lần nữa. Nếu vẫn không gặp, đơn hàng bị hủy và khách không phải trả tiền." : "The customer was missed on the first visit. One more visit is left. If they are missed again, the order is cancelled and they have nothing to pay.";
}

const held = ({ status }: { status: string }) => status === "blocked" || status === "needs_review";

/** Only the person who can close a held refund may repay the customer, so nobody pays twice. */
function HeldRefund({ locale, role }: { locale: Locale; role: string }) {
  const vi = locale === "vi";
  if (role !== "admin") return <p role="note">{vi ? "Hãy báo cho quản trị viên. Đừng tự trả tiền cho khách." : "Tell an admin. Do not repay the customer yourself."}</p>;
  return <p role="note">{vi ? "Đừng tự trả tiền cho khách khi chưa đóng khoản này. Hãy mở trang " : "Do not repay the customer before this refund is closed. Open "}
    <Link to="/admin/refunds">{vi ? "Khoản hoàn tiền bị giữ" : "Held refunds"}</Link>.</p>;
}

/** What each visit to the list showed, by its history entry. In memory only: a search can hold contact details, so a reload forgets it. */
const lists = new Map<string, { filters: { q: string; state: string; store_id: string }; offset: number }>();

export function StaffOrders({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { key, state: back, search: params } = useLocation();
  const [{ filters, offset }, setList] = useState(lists.get(back?.list ?? key) ?? { filters: { q: "", state: new URLSearchParams(params).get("state") === "payment_review" ? "payment_review" : "", store_id: "" }, offset: 0 });
  const setOffset = (next: number) => setList({ filters, offset: next });
  useEffect(() => { lists.set(key, { filters, offset }); }, [key, filters, offset]);
  const { data: stores } = useAdminData<Store[]>("/admin/desk-stores");
  const query = new URLSearchParams([["offset", String(offset)], ...Object.entries(filters).filter(([, value]) => value)]);
  const [read, setRead] = useState(0);
  const [reviewRead, retryReview] = useState(0);
  const reviewQuery = new URLSearchParams();
  if (filters.store_id) reviewQuery.set("store_id", filters.store_id);
  if (reviewRead) reviewQuery.set("v", String(reviewRead));
  const { data: checks, error: checksFailed, refreshing: checking } = useAdminData<{ count: number }>(`/admin/payment-reviews${reviewQuery.size ? `?${reviewQuery}` : ""}`);
  const { data: suggestions } = useAdminData<{ orders: number; demo_orders: number }>("/admin/suggestions");
  const search = useRef<HTMLInputElement>(null);
  useEffect(() => { if (back?.focusSearch) search.current?.focus(); }, [back?.focusSearch]);
  const filter = (change: Partial<typeof filters>) => setList({ filters: { ...filters, ...change }, offset: 0 });
  const clearSearch = () => { if (search.current) search.current.value = ""; };
  return <div className="desk-orders">
    <PageHeader title={vi ? "Đơn hàng" : "Orders"} action={!!checks?.count && !checking && <div role="note" className="desk-orders-review">
      <span>{vi ? `${checks.count} đơn cần kiểm tra thanh toán.` : checks.count === 1 ? "1 order has a payment that needs review." : `${checks.count} orders have a payment that needs review.`}</span>
      <Button type="button" variant="link" onClick={() => { clearSearch(); filter({ q: "", state: "payment_review" }); }}>{vi ? "Xem các đơn này" : "Show these orders"}</Button>
    </div>} />
    <form className="desk-orders-filters" role="search" onSubmit={(event) => {
      event.preventDefault();
      filter({ q: String(new FormData(event.currentTarget).get("q")).trim() });
    }}>
      <div className="desk-orders-search">
        <Label htmlFor="staff-order-query">{vi ? "Tìm theo mã đơn, tên, điện thoại hoặc email" : "Search by order number, name, phone or email"}</Label>
        <div>
          <Input id="staff-order-query" type="search" name="q" ref={search} maxLength={320} defaultValue={filters.q} autoComplete="off" />
          <Button type="submit">{vi ? "Tìm" : "Search"}</Button>
        </div>
      </div>
      <Label>{vi ? "Trạng thái" : "Status"}<NativeSelect value={filters.state} onChange={(event) => filter({ state: event.target.value })}>
        <NativeSelectOption value="">{vi ? "Tất cả" : "All"}</NativeSelectOption>
        {["pending", "checking", "kept", "closed"].map((state) => <NativeSelectOption key={state} value={state}>{statusLabel(state, locale)}</NativeSelectOption>)}
        <NativeSelectOption value="payment_review">{vi ? "Cần kiểm tra thanh toán" : "Payment needs review"}</NativeSelectOption>
      </NativeSelect></Label>
      {stores && stores.length > 1 && <Label>{vi ? "Cửa hàng" : "Store"}<NativeSelect value={filters.store_id} onChange={(event) => filter({ store_id: event.target.value })}>
        <NativeSelectOption value="">{vi ? "Tất cả" : "All"}</NativeSelectOption>
        {stores.map((store) => <NativeSelectOption key={store.id} value={store.id}>{vi ? store.name_vi : store.name_en}</NativeSelectOption>)}
      </NativeSelect></Label>}
    </form>
    {checksFailed && !checking && <ErrorState title={vi ? "Không đếm được các đơn cần kiểm tra thanh toán" : "Could not count orders needing payment review"}
      action={<Button variant="outline" onClick={() => retryReview((current) => current + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />}
    <OpenWarrantyRequests locale={locale}>
      <OrderResults key={read} reread={read > 0} path={`/admin/orders?${query}`} locale={locale} listKey={key} offset={offset} setOffset={setOffset}
        filtered={!!(filters.q || filters.state || filters.store_id)}
        clear={() => { clearSearch(); setList({ filters: { q: "", state: "", store_id: "" }, offset: 0 }); search.current?.focus(); }}
        refresh={() => setRead((current) => current + 1)} />
    </OpenWarrantyRequests>
    {!!suggestions?.demo_orders && <details className="desk-orders-demo">
      <summary>{demoLabel(locale)}</summary>
      <p>{vi ? `Gợi ý mua kèm dựa trên ${suggestions.orders} đơn, gồm ${suggestions.demo_orders} đơn mẫu.`
        : `Add-on suggestions use ${suggestions.orders} orders, including ${suggestions.demo_orders} demo orders.`}</p>
    </details>}
  </div>;
}

function OrderResults({ path, locale, listKey, offset, setOffset, filtered, clear, refresh, reread }: {
  path: string; locale: Locale; listKey: string; offset: number; setOffset: (next: number) => void;
  filtered: boolean; reread: boolean; clear: () => void; refresh: () => void;
}) {
  const vi = locale === "vi";
  const { data, error } = useAdminData<Row[]>(path);
  const firstPath = useRef(path);
  const retrying = reread && firstPath.current === path;
  const columns = vi ? ["Đơn hàng", "Sản phẩm", "Ngày đặt", "Giao nhận", "Thanh toán", "Tổng tiền"] : ["Order", "Items", "Placed", "Fulfilment", "Payment", "Total"];
  const hasAmount = data?.some((row) => row.total_minor != null);
  return <div className="desk-orders-results">
    {error ? <ErrorState title={vi ? "Không tải được danh sách đơn hàng" : "Could not load the order list"}
      action={<Button variant="outline" onClick={refresh}>{vi ? "Thử lại" : "Retry"}</Button>} />
      : !data ? <><p role="status">{retrying ? vi ? "Đang tải lại đơn hàng…" : "Reloading orders…" : vi ? "Đang tải đơn hàng…" : "Loading orders…"}</p><Rows count={4} /></>
      : !data.length ? <Nothing next={<Button variant="outline" onClick={filtered ? clear : refresh}>
        {filtered ? vi ? "Xóa bộ lọc" : "Clear filters" : vi ? "Tải lại" : "Refresh"}
      </Button>}>{filtered ? vi ? "Không có đơn phù hợp" : "No matching orders" : vi ? "Chưa có đơn hàng" : "No orders yet"}</Nothing>
      : <RecordList className="desk-orders-table" aria-label={vi ? "Danh sách đơn hàng" : "Order list"}>
        <TableHeader role="rowgroup"><TableRow role="row">
          {columns.slice(0, hasAmount ? 6 : 5).map((label, index) => <TableHead key={label} role="columnheader"
            className={index === 5 ? "desk-orders-amount" : undefined}>{label}</TableHead>)}
        </TableRow></TableHeader>
        <TableBody role="rowgroup">{data.map((row) => {
          const code = orderCode(row.id);
          const customer = row.customer_name?.trim() || (vi ? "Khách chưa có tên" : "No customer name");
          const product = bought(row, locale);
          const date = row.placed_at && day(row.placed_at, locale);
          const amount = row.total_minor != null ? formatPrice(row.total_minor, locale, row.currency) : null;
          const state = statusLabel(row.cancelled ? "cancelled" : row.state, locale);
          const payment = payments[row.payment_status ?? ""]?.[locale];
          const way = ways[row.fulfilment ?? ""]?.[locale];
          const demo = row.demo && demoLabel(locale);
          const review = !!row.payment_reviews.length && reviewText(row.payment_reviews, locale);
          return <TableRow key={row.id} role="row">
            <RecordCell label={columns[0]} className="desk-orders-identity">
              <Link to={`/admin/orders/${row.id}`} state={{ list: listKey }} className="desk-orders-link">
                <strong title={row.id}>{code}</strong>{" "}<span>{customer}</span>{" "}
                <small className="sr-only">{[product, review, date, amount, state, payment, way, demo].filter(Boolean).join(" ")}</small>
                <ChevronRight aria-hidden="true" />
              </Link>
            </RecordCell>
            <RecordCell label={columns[1]} className="desk-orders-items"><span>{product || "—"}</span></RecordCell>
            <RecordCell label={columns[2]} className="desk-orders-date"><span>{date || "—"}</span></RecordCell>
            <RecordCell label={columns[3]} className="desk-orders-fulfilment"><span>{[state, way, demo].filter(Boolean).join(" · ")}</span></RecordCell>
            <RecordCell label={columns[4]} className="desk-orders-payment"><span>
              {row.payment_status === "unpaid" ? <strong>{payment}</strong> : payment || "—"}
              {review && <span className="desk-orders-payment-review">{review}</span>}
            </span></RecordCell>
            {hasAmount && <RecordCell label={columns[5]} className="desk-orders-amount" data-missing={amount === null}><span>{amount ?? "—"}</span></RecordCell>}
          </TableRow>;
        })}</TableBody>
      </RecordList>}
    {data && (offset > 0 || data.length === 25) && <div className="staff-actions desk-orders-pages">
      <Button variant="outline" disabled={!offset} onClick={() => setOffset(offset - 25)}>{vi ? "Trang trước" : "Previous page"}</Button>
      {data.length > 0 && <Button variant="outline" disabled={data.length !== 25} onClick={() => setOffset(offset + 25)}>{vi ? "Trang sau" : "Next page"}</Button>}
    </div>}
  </div>;
}

const paymentWays: Record<string, Record<Locale, string>> = {
  card: { vi: "Thẻ", en: "Card" },
  card_deposit: { vi: "Đặt cọc bằng thẻ, trả tiền mặt tại cửa hàng", en: "Card deposit, cash at pickup" },
  bank_transfer: { vi: "Chuyển khoản", en: "Bank transfer" },
  cash_pickup: { vi: "Tiền mặt tại cửa hàng", en: "Cash at pickup" },
  cash_delivery: { vi: "Tiền mặt khi giao hàng", en: "Cash on delivery" },
  no_charge: { vi: "Không cần thanh toán", en: "No payment needed" },
};

export function StaffOrder(props: { locale: Locale; role: string }) {
  const { orderId = "" } = useParams();
  return <OrderDetail key={orderId} orderId={orderId} {...props} />;
}

function OrderDetail({ locale, role, orderId }: { locale: Locale; role: string; orderId: string }) {
  const vi = locale === "vi";
  const { state: opened } = useLocation();
  const from: string = opened?.from ?? "/admin/orders";
  const path = `/admin/orders/${encodeURIComponent(orderId)}`;
  const [read, retry] = useState(0);
  const { data, setData, error, status, refreshing } = useAdminData<Order>(read ? `${path}?v=${read}` : path);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [unconfirmed, setUnconfirmed] = useState(false);
  const [acted, setActed] = useState(0);
  const trips = useTrips(data?.shipments.some(hasLeft) ? path : undefined, acted);
  const stores = useStores();
  const storeOf = (id: number) => {
    const store = stores?.find((item) => item.id === id);
    return store ? storeName(store, locale) : id;
  };
  const [oldBikeChecked, setOldBikeChecked] = useState(false);
  const [handingOver, setHandingOver] = useState(false);
  const receivedWith = data?.trade_in?.received_order_id;
  const checkBike = !!data?.trade_in && !receivedWith;
  const pickupStatus = useRef<HTMLParagraphElement>(null);
  const time = (value: string) => new Intl.DateTimeFormat(locale, {
    dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh",
  }).format(new Date(value));
  const phone = data?.customer_phone || data?.delivery?.phone;

  async function act(action: string, body?: object, key?: string) {
    setBusy(true);
    setProblem("");
    setUnconfirmed(false);
    try {
      await request(`${path}${action}`, {
        method: "POST", body: body ? JSON.stringify(body) : undefined,
        headers: key ? { "Idempotency-Key": key } : undefined,
      });
      setData(await request<Order>(path));
      if (action === "/ready") pickupStatus.current?.focus();
      saved(vi ? "Đã lưu thay đổi." : "Change saved.");
    } catch (error) {
      const message = error instanceof RequestError && error.code ? problems[error.code]?.[locale] : undefined;
      setProblem(message ?? (vi ? "Chưa xác nhận được thay đổi." : "Could not confirm the change."));
      setUnconfirmed(!message);
    } finally {
      setBusy(false);
      setActed((count) => count + 1);
    }
  }

  const origin = <Link className="back-link" to={from} state={opened}>← {pageName(from, locale)}</Link>;
  const reload = () => {
    retry((current) => current + 1);
    setProblem("");
    setUnconfirmed(false);
  };
  if (refreshing || !data && !error) return <div className="desk-order-state">
    {origin}
    <p role="status">{vi ? "Đang tải đơn hàng…" : "Loading order…"}</p>
    <Rows count={3} />
  </div>;
  if (!data) return <div className="desk-order-state">
    {origin}
    {status === 401 || status === 403 || status === 404 ? <>
      <PageHeader title={vi ? "Không mở được đơn hàng" : "Order unavailable"} />
      <Nothing next={<Button render={<Link to="/admin/orders" state={{ focusSearch: true }} />}>{vi ? "Tìm đơn hàng" : "Find an order"}</Button>}>
        {vi ? "Kiểm tra mã đơn hoặc quyền truy cập" : "Check the order number or your access"}
      </Nothing>
    </> : <ErrorState title={vi ? "Không tải được đơn hàng" : "Could not load order"}
      action={<Button variant="outline" onClick={reload}>{vi ? "Thử lại" : "Retry"}</Button>} />}
  </div>;

  const paid = data.payment_status ? payments[data.payment_status]?.[locale] : undefined;
  const completed = data.pickup?.state === "collected" || data.shipments.length > 0 && data.shipments.every(({ status }) => status === "delivered");
  const ordersOrigin = from === "/admin/orders";
  const backToOrders = completed && ordersOrigin;
  return <div className="desk-order">
    {!backToOrders && origin}
    <PageHeader title={`${vi ? "Đơn hàng" : "Order"} ${orderCode(data.id)}`} action={backToOrders &&
      <Button render={<Link to={from} state={opened} />}>{vi ? "Về danh sách đơn" : "Back to orders"}</Button>} />
    <div className="desk-order-status">
      <p role="status"><strong>{staffOrderStatus(data, locale)}</strong>{data.demo && ` · ${demoLabel(locale)}`}</p>
      {paid && <p><strong>{paid}</strong></p>}
    </div>
    {unconfirmed && <Button className="desk-order-reload" variant="outline" onClick={reload}>{vi ? "Tải lại đơn để kiểm tra" : "Reload order to verify"}</Button>}
    <div className="desk-order-layout">
      <div className="desk-order-contact">
        {(data.customer_name?.trim() || phone || data.customer_email || data.delivery) && <section className="admin-panel">
          <h2>{vi ? "Khách hàng" : "Customer"}</h2>
          <dl className="desk-order-facts">
            {data.customer_name?.trim() && <div><dt>{vi ? "Tên" : "Name"}</dt><dd><strong>{data.customer_name}</strong></dd></div>}
            {phone && <div><dt>{vi ? "Điện thoại" : "Phone"}</dt><dd>{phone}</dd></div>}
            {data.customer_email && <div><dt>{vi ? "Email của khách" : "Customer email"}</dt><dd>{data.customer_email}</dd></div>}
            {data.delivery && <>
              <div><dt>{vi ? "Người nhận" : "Recipient"}</dt><dd>{data.delivery.name}</dd></div>
              <div><dt>{vi ? "Giao đến" : "Deliver to"}</dt><dd>{data.delivery.address}</dd></div>
              {data.delivery.phone !== phone && <div><dt>{vi ? "Điện thoại người nhận" : "Recipient phone"}</dt><dd>{data.delivery.phone}</dd></div>}
            </>}
          </dl>
        </section>}
      </div>
      <div className="desk-order-fulfilment staff-panels">
        {(data.payment_status || data.cash || !!data.payment_reviews.length) && <section className="admin-panel">
          <h2>{vi ? "Thanh toán" : "Payment"}</h2>
          <dl className="desk-order-facts">
            {data.amount_due_minor != null && <div className="desk-order-due"><dt>{vi ? "Còn phải trả" : "Amount due"}</dt><dd><strong>{formatPrice(data.amount_due_minor, locale, data.currency)}</strong></dd></div>}
            {data.total_minor != null && <div><dt>{vi ? "Tổng đơn hàng" : "Order total"}</dt><dd><strong>{formatPrice(data.total_minor, locale, data.currency)}</strong></dd></div>}
            {data.payment_method && paymentWays[data.payment_method] && <div><dt>{vi ? "Phương thức" : "Method"}</dt><dd>{paymentWays[data.payment_method][locale]}</dd></div>}
          </dl>
          {!!data.payment_reviews.length && <p role="alert">{reviewText(data.payment_reviews, locale)}</p>}
          <StaffCash locale={locale} path={path} order={data} missed={trips.seen?.deliveries.some(({ trip }) => trip.state === "failed")} reload={async () => { setData(await request<Order>(path)); setActed((count) => count + 1); }} />
          {data.cash_receipt && <section className="admin-panel" aria-labelledby="cash-receipt">
            <h2 id="cash-receipt">{vi ? "Thông tin thu tiền mặt" : "Cash collection record"}</h2>
            <p>{vi ? "Đã thu" : "Collected"}: <strong>{formatPrice(data.cash_receipt.amount_minor, locale, data.currency)}</strong></p>
            <p>{vi ? "Người thu" : "Collected by"}: {data.cash_receipt.recorded_by}</p>
            <p>{vi ? "Cửa hàng" : "Store"}: {locale === "vi" ? data.cash_receipt.store_name_vi : data.cash_receipt.store_name_en}</p>
            <p><time dateTime={data.cash_receipt.recorded_at}>{new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(data.cash_receipt.recorded_at))}</time></p>
          </section>}
        </section>}
        {data.shipments.map((row) => <section key={row.id} className="admin-panel">
          <h2>{vi ? "Giao hàng" : "Shipment"} · {storeOf(row.store_id)}</h2><p>{statusLabel(row.status, locale)}{row.tracking && ` · ${trackingText(row.tracking, locale)}`}</p>
          {!["returning", "returned", "cancelled"].includes(row.status) && <p>{vi ? "Ngày dự kiến giao" : "Expected delivery date"}: <time dateTime={row.promised_on}>{day(row.promised_on, locale)}</time></p>}
          {row.delivered_at && <p>{vi ? "Đã giao lúc" : "Delivered at"}: <time dateTime={row.delivered_at}>{time(row.delivered_at)}</time></p>}
          {missedDelivery(row, !!data.cash, locale) && <p>{missedDelivery(row, !!data.cash, locale)}</p>}
          {data.state === "kept" && row.status === "preparing" && <form className="staff-actions" onSubmit={(event) => {
            event.preventDefault();
            void act(`/shipments/${row.id}/dispatch`, { tracking: new FormData(event.currentTarget).get("tracking") });
          }}><label>{vi ? "Mã vận đơn" : "Tracking number"}<input name="tracking" required maxLength={200} /></label>
            <WaitButton type="submit" busy={busy} error={problem}>{vi ? "Xác nhận gửi" : "Dispatch"}</WaitButton></form>}
          {data.state === "kept" && row.status === "shipped" && data.cash?.state !== "cash_due" && <WaitButton busy={busy} error={problem} onClick={() => void act(`/shipments/${row.id}/deliver`)}>{vi ? "Xác nhận đã giao" : "Mark delivered"}</WaitButton>}
          {(data.state === "kept" || row.status === "returned") && <TripDesk locale={locale} path={path} shipment={row} {...trips} name={data.shipments.length > 1 ? `${vi ? "Giao hàng mô phỏng" : "Simulated delivery"}, ${storeOf(row.store_id)}` : undefined} cash={data.cash?.state === "cash_due" ? formatPrice(data.cash.amount_minor, locale, "VND") : undefined} busy={busy} error={problem} act={act} />}
          {data.state === "kept" && !data.cash && ["shipped", "returning"].includes(row.status) && <ParcelBack locale={locale} shipment={row} seen={trips.seen} busy={busy} error={problem} act={act} />}
        </section>)}
        <TripNotes locale={locale} {...trips} />
        {data.transfers.map((row) => <section key={row.id} className="admin-panel">
          <h2>{vi ? "Chuyển kho" : "Transfer"} · {storeOf(row.source_store_id)} → {storeOf(row.destination_store_id)}</h2><p>{statusLabel(row.status, locale)}</p>
          {row.status === "allocated" && (role === "admin" || data.operator_store_id === row.source_store_id) && <WaitButton busy={busy} error={problem} onClick={() => void act(`/transfers/${row.id}/dispatch`)}>{vi ? "Gửi hàng chuyển kho" : "Dispatch transfer"}</WaitButton>}
          {row.status === "in_transit" && (role === "admin" || data.operator_store_id === row.destination_store_id) && <WaitButton busy={busy} error={problem} onClick={() => void act(`/transfers/${row.id}/receive`)}>{vi ? "Nhận hàng chuyển kho" : "Receive transfer"}</WaitButton>}
        </section>)}
        {data.pickup && !data.repair && <section className="admin-panel"><h2>{vi ? "Nhận tại cửa hàng" : "Pickup"}</h2>
          <p ref={pickupStatus} tabIndex={-1}>{statusLabel(data.pickup.ready ? "ready_to_collect" : data.pickup.state, locale)}</p>
          <p>{vi ? "Cửa hàng" : "Store"}: {storeOf(data.pickup.store_id)} · <Link to="/stores">{vi ? "Xem vị trí" : "View location"}</Link></p>
          <p>{vi ? "Giờ hẹn nhận hàng" : "Scheduled pickup"}: <time dateTime={data.pickup.starts_at}>{time(data.pickup.starts_at)}</time></p>
          {data.pickup.collected_at && <p>{vi ? "Đã bàn giao lúc" : "Handed over at"}: <time dateTime={data.pickup.collected_at}>{time(data.pickup.collected_at)}</time></p>}
          {data.pickup.state === "booked" && <div className="staff-actions">
            {/* "Ready" stays last: it goes away once pressed, and a late second click must not mark the order collected. */}
            {receivedWith && data.cash?.state !== "cash_due" && <ReceivedBike order={receivedWith} locale={locale} />}
            {checkBike && data.cash?.state !== "cash_due" && <label><input type="checkbox" checked={oldBikeChecked} onChange={(event) => setOldBikeChecked(event.target.checked)} /> {vi ? "Khách đã mang xe cũ đến và xe đúng như báo giá" : "The old bike is here and matches the quote"}</label>}
            {data.cash?.state !== "cash_due" && <WaitButton variant={data.pickup.can_mark_ready ? "outline" : "default"} busy={busy} error={problem} disabled={checkBike && !oldBikeChecked} onClick={() => setHandingOver(true)}>{vi ? "Xác nhận đã nhận hàng" : "Mark collected"}</WaitButton>}
            {data.pickup.can_mark_ready && <WaitButton busy={busy} error={problem} onClick={() => void act("/ready")}>{vi ? "Báo sẵn sàng" : "Mark ready"}</WaitButton>}
          </div>}
          <AlertDialog open={handingOver} onOpenChange={setHandingOver}>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>{vi ? "Khách đã nhận hàng của đơn này?" : "Does the customer have the goods of this order?"}</AlertDialogTitle>
                <AlertDialogDescription>{vi ? `Đơn ${orderCode(data.id)} được ghi là đã giao cho khách và thời hạn bảo hành bắt đầu tính. Không thể hoàn tác.` : `Order ${orderCode(data.id)} is recorded as handed over and its warranty starts. This cannot be undone.`}</AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>{vi ? "Hủy" : "Cancel"}</AlertDialogCancel>
                <AlertDialogAction type="button" onClick={() => { setHandingOver(false); void act("/collect", checkBike ? { trade_in_confirmed: true } : undefined); }}>{vi ? "Xác nhận đã nhận hàng" : "Mark collected"}</AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
          {data.pickup.state === "booked" && checkBike && data.pickup.trade_in_refund_minor != null && <div className="desk-order-refusal">
            <RefuseHandover locale={locale} busy={busy} refund={data.pickup.trade_in_refund_minor}
              visits={data.pickup.trade_in_visits ?? []} currency={data.currency} send={(body) => void act("/trade-in-refusal", body, crypto.randomUUID())} />
          </div>}
        </section>}
      </div>
      <div className="desk-order-history staff-panels">
        {data.repair ? <section className="admin-panel"><OrderRepair locale={locale} repair={data.repair} visit={(id) => `/admin/workshop/assessments?visit=${id}`} /></section>
        : <section className="admin-panel"><h2>{vi ? "Sản phẩm" : "Items"}</h2>
          {data.units.length ? <ul className="desk-order-units">{data.units.map((unit) => <li key={unit.id}>
            <div><strong>{unit.name}</strong><small>{[unit.sku, optionText({ size: unit.size ?? "", finish: unit.finish ?? "" }, locale)].filter(Boolean).join(" · ")}</small></div>
            <span>{statusLabel(unitState(unit, data), locale)}</span>
          </li>)}</ul> : <Nothing>{vi ? "Không có sản phẩm được phân công" : "No assigned items"}</Nothing>}
        </section>}
        {data.trade_in && <TradeInPanel credit={data.trade_in} store={storeOf(data.trade_in.store_id)} locale={locale} />}
        {!!data.checks?.length && <section className="admin-panel"><h2>{vi ? "Đã ghi nhận khi bàn giao" : "Recorded at handover"}</h2>
          <ul>{data.checks.map((check) => <li key={check.id}><strong>{actions[check.kind][locale]}</strong> · {[check.sku, check.position, check.service, `${vi ? "xe" : "bike"} ${check.bike_unit_id.slice(0, 8)}`].filter(Boolean).join(" · ")}<br />
            {new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(check.recorded_at))} · {check.recorded_by}</li>)}</ul>
        </section>}
        {data.state === "kept" && data.units.some(u => u.size && (!data.operator_store_id || !u.pickup_store_id || u.pickup_store_id === data.operator_store_id)) && (data.units.some(u => u.size && u.can_hand_over)
          ? <Evidence units={data.units.filter(u => u.can_hand_over)} locale={locale} busy={busy} error={problem} save={body => act("/handover", body)} />
          : <section className="admin-panel"><h2>{vi ? "Phiếu bàn giao" : "Handover Card"}</h2><p>{data.units.some(u => u.size && ["active", "ready_to_collect"].includes(unitState(u, data)))
            ? vi ? "Chỉ ghi được phiếu bàn giao sau khi khách đã nhận xe." : "You can fill in the handover card once the customer has the bike."
            : vi ? "Không ghi được phiếu bàn giao vì xe đã hủy, đã trả hoặc đang có yêu cầu trả, đổi hàng." : "You cannot fill in the handover card: the bike was cancelled or returned, or has an open return or exchange request."}</p></section>)}
        {data.units.map(unit => unit.owned_bike && <OwnedBikeEvidence key={unit.id} unit={unit} bike={unit.owned_bike}
          locale={locale} busy={busy} error={problem} save={body => act("/handover", body)} />)}
        {data.counter && <CounterAftercare locale={locale} repair={!!data.repair} path={path} facts={data.counter} units={data.units} reload={async () => { setData(await request<Order>(path)); }} />}
        {!!data.refunds?.length && <section className="admin-panel"><h2>{vi ? "Hoàn tiền" : "Refunds"}</h2>
          <ul>{data.refunds.map((refund, index) => <li key={index}>{formatPrice(refund.amount_minor, locale, data.currency)} · {held(refund) ? vi ? "Chưa xác nhận đã hoàn tiền" : "Refund not confirmed" : refundStatus(refund.status, locale)}{refund.includes_delivery_fee && ` · ${vi ? "Bao gồm phí giao hàng" : "Includes delivery fee"}`}</li>)}</ul>
          {data.refunds.some(held) && <HeldRefund locale={locale} role={role} />}
        </section>}
        <StaffWarranty path={path} order={data} locale={locale} />
        {data.returns.map((claim) => <section key={claim.id} className="admin-panel">
          <h2>{claim.exchange ? vi ? "Đổi hàng" : "Exchange" : vi ? "Trả hàng" : "Return"} · {data.units.filter((unit) => unit.id === claim.unit_id).map((unit) => `${unit.name} · ${unit.sku}`)}</h2>
          <p>{statusLabel(claim.status, locale)} · {claim.reason}</p>
          {claim.exchange && <p>{vi ? "Đổi sang" : "New item"}: {[claim.exchange.sku, optionText(claim.exchange.options, locale), claim.exchange_lot && claim.exchange_lot !== "unverified" && `${vi ? "lô" : "lot"} ${claim.exchange_lot}`].filter(Boolean).join(" · ")}
            {claim.exchange.reserved ? ` · ${vi ? "đang giữ" : "held"}${claim.exchange.expires_at ? ` ${vi ? "đến" : "until"} ${new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(claim.exchange.expires_at))}` : ""}`
              : ["approved", "received"].includes(claim.status) ? ` · ${vi ? "không giữ hàng, xử lý như trả hàng" : "not held, handle as a return"}` : ""}</p>}
          {!!claim.photos?.length && <p className="flex flex-wrap gap-2">{claim.photos.map((id, index) => <a key={id} href={`/api${path}/return-photos/${id}`} target="_blank" rel="noreferrer">
            <img className="h-24 w-24 object-cover" src={`/api${path}/return-photos/${id}`} alt={vi ? `Ảnh lỗi ${index + 1}` : `Fault photo ${index + 1}`} loading="lazy" />
          </a>)}</p>}
          {claim.inspection_reason && <p>{claim.inspection_reason} · {[claim.condition, claim.verified_issue].filter((value): value is string => !!value).map((value) => statusLabel(value, locale)).join(" · ")}</p>}
          {claim.status === "approved" && claim.exchange?.reserved && <>
            <p>{vi ? "Kết quả kiểm tra quyết định việc đổi hàng:" : "The inspection decides what happens to the exchange:"}</p>
            <ul>{(vi ? [
              "“Có thể bán” và “Chưa sử dụng”: vẫn đổi hàng, món mới tiếp tục được giữ nếu tiếp nhận trước khi hết hạn giữ.",
              "“Hư hỏng”, “Có lỗi”, “Sai sản phẩm” hoặc “Không vừa”, trừ khi chọn “Không đủ điều kiện”: không đổi nữa, chuyển thành trả hàng và hoàn tiền. Món mới không còn được giữ.",
              "“Không đủ điều kiện”, dù tình trạng nào: không đổi và không hoàn tiền. Món mới không còn được giữ.",
            ] : [
              "“saleable” and “unused”: the exchange goes on and the new item stays held if you receive the item before the hold ends.",
              "“damaged”, “faulty”, “wrong” or “wrong fit”, unless “ineligible” is chosen: no exchange. It becomes a return with a refund, and the new item is no longer held.",
              "“ineligible”, in either condition: no exchange and no refund. The new item is no longer held.",
            ]).map((line) => <li key={line}>{line}</li>)}</ul>
          </>}
          {role !== "admin" && (claim.status === "requested" || claim.status === "received" && !claim.exchange?.reserved) && <p role="note">{vi ? "Đang chờ quản trị viên xử lý." : "Waiting for an admin."}</p>}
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
              {role === "admin" && (claim.unused_return_ineligible
                ? <WaitButton type="submit" value="settle_ineligible" busy={busy} error={problem}>{vi ? "Từ chối và không hoàn tiền" : "Reject without refund"}</WaitButton>
                : <WaitButton type="submit" value="settle" busy={busy} error={problem}>{claim.exchange?.reserved ? vi ? "Trả hàng, không đổi" : "Return instead of exchange" : vi ? "Hoàn tất trả hàng" : "Settle return"}</WaitButton>)}
            </>}
          </form>}
        </section>)}
      </div>
    </div>
  </div>;
}

function TradeInPanel({ credit, store, locale }: { credit: TradeInCredit; store: string | number; locale: Locale }) {
  const vi = locale === "vi";
  return <section className="admin-panel"><h2>{vi ? "Thu cũ đổi mới" : "Trade-in"}</h2>
    <p><strong>{credit.bike}</strong> · {formatPrice(credit.amount_minor, locale, credit.currency)}</p>
    <p>{vi ? "Cửa hàng báo giá" : "Quoted by"}: {store}</p>
    <p>{vi ? "Tình trạng khách mô tả" : "Condition the customer described"}: {credit.condition}</p>
    <BikePhotos ids={credit.photo_ids} locale={locale} photo={(id) => `/api/admin/trade-ins/${credit.id}/photos/${id}`} />
  </section>;
}

type HandoverVisit = { id: string; name: string; starts_at: string; ends: boolean };

/** The old bike is missing or not as quoted: no handover, the order is cancelled and refunded. */
function RefuseHandover({ locale, busy, refund, visits, currency, send }: { locale: Locale; busy: boolean; refund: number; visits: HandoverVisit[]; currency: Currency; send: (body: object) => void }) {
  const vi = locale === "vi";
  const [problem, setProblem] = useState("");
  const [reason, setReason] = useState("");
  const [bike, setBike] = useState("");
  const label = vi ? "Không giao xe và hủy đơn" : "Do not hand over, cancel the order";
  const amount = formatPrice(refund, locale, currency);
  const named = (ends: boolean) => visits.filter((visit) => visit.ends === ends).map((visit) => `${visit.name} (${new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(visit.starts_at))})`).join(", ");
  const ending = named(true);
  const staying = named(false);
  const work = [
    ending && (vi ? `Lịch xưởng bị hủy và hoàn tiền cùng đơn: ${ending}.` : `Workshop visits cancelled and refunded with the order: ${ending}.`),
    staying && (vi ? `Lịch xưởng đã tiếp nhận hoặc đã xong, vẫn giữ và không hoàn tiền: ${staying}.` : `Workshop visits already checked in or done, kept and not refunded: ${staying}.`),
  ].filter(Boolean).join(" ");
  return <fieldset className="checkout-fields" disabled={busy}>
    <legend>{vi ? "Xe cũ không có hoặc không đúng báo giá" : "The old bike is missing or not as quoted"}</legend>
    <label>{vi ? "Vấn đề" : "Problem"}<NativeSelect value={problem} onChange={(event) => setProblem(event.target.value)}>
      <option value="">{vi ? "Chọn" : "Choose"}</option>
      <option value="not_brought">{vi ? "Khách không mang xe cũ" : "The customer did not bring it"}</option>
      <option value="does_not_match">{vi ? "Xe không đúng như báo giá" : "It does not match the quote"}</option>
    </NativeSelect></label>
    <label>{vi ? "Khách còn giữ xe cũ không?" : "Does the customer still have the old bike?"}<NativeSelect value={bike} onChange={(event) => setBike(event.target.value)}>
      <option value="">{vi ? "Chọn" : "Choose"}</option>
      <option value="yes">{vi ? "Còn, khoản thu cũ dùng lại được" : "Yes, the credit can be used again"}</option>
      <option value="no">{vi ? "Không, khoản thu cũ kết thúc" : "No, the credit ends"}</option>
    </NativeSelect></label>
    <label>{vi ? "Lý do (khách đọc được)" : "Reason (the customer reads it)"}<Input value={reason} maxLength={500} onChange={(event) => setReason(event.target.value)} /></label>
    {work && <p>{work}</p>}
    <ConfirmButton locale={locale} label={label} keep={vi ? "Giữ đơn hàng" : "Keep the order"} disabled={busy || !problem || !bike || !reason.trim()}
      title={refund ? vi ? `Hủy đơn và hoàn ${amount}?` : `Cancel the order and refund ${amount}?` : vi ? "Hủy đơn hàng này?" : "Cancel this order?"}
      text={`${refund ? vi ? `Khách được hoàn ${amount}.` : `The customer gets ${amount} back.` : vi ? "Không có khoản tiền nào phải hoàn." : "There is no money to refund."} ${vi ? "Xe mới trở lại kho. Không thể hoàn tác." : "The new bike goes back to stock. This cannot be undone."}${work && ` ${work}`}`}
      onConfirm={() => send({ problem, reason: reason.trim(), customer_has_bike: bike === "yes" })} />
  </fieldset>;
}

type CompletedVisit = { id: string; name_vi: string; name_en: string; starts_at: string; customer_name: string | null };

function Evidence({ units, locale, busy, error, save }: {
  units: Order["units"]; locale: Locale; busy: boolean; error: string; save: (body: object) => Promise<void>;
}) {
  const vi = locale === "vi";
  const [kind, setKind] = useState("inspection");
  const [chosen, setChosen] = useState("");
  const [visit, setVisit] = useState("");
  const supplied = units.filter(u => !u.owned_bike && (!u.size || kind === "service" || kind === "replacement"));
  const unit = supplied.find(u => u.id === chosen) ?? supplied[0];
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
      {kind !== "inspection" && <label>{vi ? "Sản phẩm" : "Supplied unit"}<NativeSelect name="unit_id" required value={unit?.id ?? ""} onChange={event => { setChosen(event.target.value); setVisit(""); }}>
        {supplied.map(label)}
      </NativeSelect></label>}
      {kind === "installed" && <>
        <label>{vi ? "Vị trí lắp" : "Installed position"}<Input name="position" required aria-describedby="position-hint" /></label>
        <NoNamesHint id="position-hint" locale={locale} />
      </>}
      {kind === "service" && <>
        {unit && <DeskPicker<CompletedVisit> key={unit.id} locale={locale} label={vi ? "Tìm lịch đã hoàn tất của sản phẩm này" : "Find a completed booking of this unit"} placeholder={vi ? "Tên dịch vụ, mã lịch hoặc tên khách" : "Service, booking code or customer"}
          empty={vi ? "Không có lịch đã hoàn tất nào khớp." : "No completed booking matches."} path={`/admin/units/${unit.id}/completed-visits?`} code={item => item.id} value={visit} onPick={item => setVisit(item.id)}
          name={item => [item[`name_${locale}`], day(item.starts_at, locale), item.customer_name, item.id.slice(0, 8)].filter(Boolean).join(" · ")} />}
        <label>{vi ? "Mã lịch đã hoàn tất" : "Completed booking ID"}<Input name="booking_id" required value={visit} onChange={event => setVisit(event.target.value)} /></label>
      </>}
      {kind === "replacement" && <>
        <label>{vi ? "Mã sản phẩm thay thế" : "Replacement SKU"}<Input name="substitute_sku" required /></label>
        <label>{vi ? "Lô thay thế" : "Replacement lot"}<Input name="substitute_lot" required /></label>
        <label>{vi ? "Mã xác nhận đồng ý" : "Consent reference"}<Input name="consent_reference" required aria-describedby="consent-hint" /></label>
        <NoNamesHint id="consent-hint" locale={locale} />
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
      <label>{vi ? "Vị trí lắp" : "Installed position"}<Input name="position" required maxLength={200} aria-describedby={`${unit.id}-position-hint`} /></label>
      <NoNamesHint id={`${unit.id}-position-hint`} locale={locale} />
      <WaitButton type="submit" busy={busy} error={error}>{vi ? "Ghi nhận lắp đặt" : "Record installation"}</WaitButton>
    </form>
  </section>;
}
