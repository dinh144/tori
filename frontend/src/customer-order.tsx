import { embedded } from "./embedded";
import { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { Printer } from "lucide-react";
import { formatPrice, orderCode, rewardNumber, ShopApiError, shopRequest, trackingText } from "./api";
import type { Currency, Locale } from "./api";
import type { BankPayment } from "./bank-pay";
import { extraPart, lazyPage, PartBoundary } from "./lazy-page";
import type { RepairFacts } from "./order-repair";
import { useCart } from "./cart";
import { hasLeft, TripCard, TripNotes, TripUnknown, useTrips } from "./delivery-trip";
import { CustomerAftercare } from "./customer-aftercare";
import { CardHold } from "./card-hold";
import type { Aftercare } from "./customer-aftercare";
import { DeliveryRange, type Estimate } from "./delivery-range";
import { optionText } from "./variant-choices";
import { Button } from "./components/ui/button";
import { thumbnail } from "./media";
import { day } from "./warranty";
import { OrderWarranty } from "./warranty-requests";
import { bookingStates, FirstService } from "./workshop";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { storeName, useStores } from "./use-stores";
import { refundNote, refundStatus } from "./refund-status";
import { Loading, PageHeader, WaitButton } from "./states";
import { GuestDone } from "./guest-done";
import { testMode } from "./payment-confirmation";
import "./customer-order.css";
import "./order-print.css";

// Its code draws the QR code; only an order paid by bank transfer needs it.
const BankPay = lazyPage(async () => (await import("./bank-pay")).BankPay);
const OrderRepair = extraPart(async () => (await import("./order-repair")).OrderRepair);

const TradeInNotice = lazyPage(async () => (await import("./order-trade-in")).TradeInNotice);

export interface Order {
  id: string;
  state: string;
  cancelled?: boolean;
  revision: number;
  placed_at?: string | null;
  currency: Currency;
  total_minor: number;
  payment_status: "unpaid" | "checking" | "deposit_paid" | "paid" | "no_charge" | "partly_refunded" | "refunded";
  fee_minor: number;
  discount_minor: number;
  reward_points?: number;
  reward_minor?: number;
  offer_points?: number;
  trade_in_minor?: number;
  deadline?: string;
  card_hold_until?: string | null;
  /** The last closing time before a deadline outside the store's hours. */
  collect_by?: string | null;
  cash?: { method: string; state: string; amount_minor: number; deposit_minor?: number } | null;
  deposit_minor?: number;
  bank?: BankPayment | null;
  trade_in_refusal?: { problem: string; reason: string; credit_kept: boolean } | null;
  bring_old_bike?: boolean;
  appointment: { state: string; starts_at: string | null; ready?: boolean } | null;
  pickup_store_id: number | null;
  pickup_earliest_at: string | null;
  can_book: boolean;
  lines: { id: string; sku?: string; unit_minor?: number; name: string; options: Record<string, string>; quantity: number; photos?: { url: string; alt_vi: string; alt_en: string }[] }[];
  units: { id: string; line_id: string; shipment_id: string | null; net_minor: number; disposition: string }[];
  delivery?: { name: string; address: string; phone: string } | null;
  shipments: { id: string; store_id: number; status: string; promised_on: string; delivered_at?: string | null; estimate?: Estimate | null; tracking: string | null; cash_delivery_attempts?: number }[];
  transfers: { id: string; status: string }[];
  refunds: { amount_minor: number; status: string; includes_delivery_fee: boolean }[];
  workshop: { id: string; name: string; name_en?: string; name_vi?: string; starts_at: string; state: string; net_minor: number }[];
  aftercare: Aftercare;
  workshop_management: boolean;
  /** Set when the order paid for a repair: it has no goods and nothing to collect. */
  repair?: RepairFacts | null;
}

const copy = {
  vi: {
    resume: "Tiếp tục thanh toán bằng thẻ",
    paymentStatus: { unpaid: ["Chưa trả", ""], checking: ["Đang kiểm tra thanh toán", "Chờ hệ thống xác nhận; không thanh toán lại."], deposit_paid: ["Đã đặt cọc bằng thẻ, phần còn lại trả tại cửa hàng", ""], paid: ["Đã trả", "Bạn không cần thanh toán thêm cho đơn này."], no_charge: ["Không cần trả", "Đơn hàng này không yêu cầu thanh toán."], partly_refunded: ["Đã hoàn một phần", "Số tiền đã hoàn nằm ở mục Hoàn tiền bên dưới."], refunded: ["Đã hoàn tiền", "Khoản tiền đã được hoàn."] },
    paymentCard: "Nếu bạn chưa trả, bấm Tiếp tục thanh toán bằng thẻ. Đừng đặt lại đơn hàng.", paymentClosed: "Bạn không cần trả gì cho đơn này.",
    pendingPayment: "Chưa xác nhận đã thanh toán. Đừng đặt lại đơn hàng.",
    title: "Chi tiết đơn hàng", refresh: "Cập nhật trạng thái", reference: "Mã đơn hàng", details: "Xem đơn hàng", total: "Tổng đơn hàng", fee: "Phí giao hàng", discount: "Giảm giá", rewards: "Giảm từ điểm thưởng", offerPoints: "Điểm thêm từ ưu đãi", tradeIn: "Trừ khoản thu cũ", goods: "Sản phẩm", pickup: "Nhận tại cửa hàng", shipments: "Giao hàng", transfers: "Chuyển hàng", workshop: "Lịch xưởng", refunds: "Hoàn tiền", promise: "Dự kiến", tracking: "Mã vận đơn", choose: "Chọn giờ nhận hàng", book: "Đặt giờ nhận", retry: "Không thể đặt giờ này. Hãy kiểm tra lại trạng thái và chọn giờ khác.", noSlots: "Chưa có giờ nhận hàng.", payment: "Chưa xác nhận đã thanh toán. Không thanh toán lại cho cùng đơn hàng.",
    statuses: { pending: "Đơn hàng đang chờ xác nhận", checking: "Đang kiểm tra thanh toán", kept: "Đơn hàng đã được xác nhận", closed: "Đơn hàng đã đóng", held: "Đang giữ chỗ", booked: "Đã đặt lịch", ready: "Sẵn sàng để nhận", collected: "Đã nhận hàng", released: "Đã hủy giữ chỗ", preparing: "Đang chuẩn bị", shipped: "Đã gửi", delivered: "Đã giao", cancelled: "Đã hủy", in_transit: "Đang chuyển", arrived: "Đã đến", checked_in: "Đã đến xưởng", completed: "Đã hoàn tất", expired: "Đã hết hạn", succeeded: "Đã hoàn tiền", failed: "Không thành công" },
  },
  en: {
    resume: "Resume card payment",
    paymentStatus: { unpaid: ["Not paid", ""], checking: ["Payment being checked", "Wait for confirmation; do not pay again."], deposit_paid: ["Deposit paid by card, the rest is due at the store", ""], paid: ["Paid", "No further payment is needed for this order."], no_charge: ["No payment needed", "This order does not require payment."], partly_refunded: ["Partly refunded", "The refunded amount is under Refunds below."], refunded: ["Refunded", "The money has been refunded."] },
    paymentCard: "If you have not paid, click Resume card payment. Do not place another order.", paymentClosed: "You do not need to pay anything for this order.",
    pendingPayment: "Payment is not confirmed. Do not place another order.",
    title: "Order details", refresh: "Refresh status", reference: "Order ID", details: "View order", total: "Order total", fee: "Delivery fee", discount: "Discount", rewards: "Points discount", offerPoints: "Extra points from your offer", tradeIn: "Trade-in credit", goods: "Items", pickup: "Store pickup", shipments: "Shipments", transfers: "Store transfers", workshop: "Workshop appointments", refunds: "Refunds", promise: "Estimated", tracking: "Tracking number", choose: "Choose a pickup time", book: "Book pickup", retry: "Could not book this time. Check the current status and choose another time.", noSlots: "No pickup times are available.", payment: "Payment is not confirmed. Do not repay the same order.",
    statuses: { pending: "Order awaiting confirmation", checking: "Checking payment", kept: "Order confirmed", closed: "Order closed", held: "Held", booked: "Booked", ready: "Ready to collect", collected: "Collected", released: "Released", preparing: "Preparing", shipped: "Shipped", delivered: "Delivered", cancelled: "Cancelled", in_transit: "In transit", arrived: "Arrived", checked_in: "Checked in", completed: "Completed", expired: "Expired", succeeded: "Refunded", failed: "Failed" },
  },
};

export function CustomerOrder({ locale, result = false }: { locale: Locale; result?: boolean }) {
  const { orderId } = useParams();
  return <OrderView key={`${orderId}:${result}`} locale={locale} orderId={orderId ?? ""} result={result} />;
}

function OrderView({ locale, orderId, result }: { locale: Locale; orderId: string; result: boolean }) {
  const path = `/orders/${encodeURIComponent(orderId)}`;
  const { invalidate } = useCart();
  const text = copy[locale];
  const heading = useRef<HTMLHeadingElement>(null);
  const [order, setOrder] = useState<Order>();
  const [failed, setFailed] = useState<"refused" | "transport">();
  const [version, setVersion] = useState(0);
  const [slots, setSlots] = useState<{ id: number; starts_at: string; available: number }[]>();
  const [slotsFailed, setSlotsFailed] = useState(false);
  const [slot, setSlot] = useState("");
  const [booking, setBooking] = useState(false);
  const [bookFailed, setBookFailed] = useState(false);
  const stores = useStores();
  const pickupStore = stores?.find((store) => store.id === order?.pickup_store_id);
  const storeId = order?.can_book && !result ? order.pickup_store_id : null;

  const reload = useCallback(() => setVersion((current) => current + 1), []);

  const trips = useTrips(!result && order?.shipments.some(hasLeft) ? path : undefined, version);
  // Staff delivered a parcel or missed the customer: the rest of the page has to say so too.
  const outcome = trips.seen?.deliveries.map(({ status, trip }) => `${status} ${trip.failed_at}`).join();
  const lastOutcome = useRef<string>(undefined);
  useEffect(() => {
    if (lastOutcome.current !== undefined && lastOutcome.current !== outcome) reload();
    lastOutcome.current = outcome;
  }, [outcome, reload]);

  const hasOrder = !!order;
  useLayoutEffect(() => {
    if (document.activeElement === document.body || document.activeElement?.id === "main") heading.current?.focus({ preventScroll: true });
  }, [hasOrder, failed]);
  useEffect(() => {
    if (order?.state === "kept") invalidate();
  }, [order?.state, invalidate]);
  useEffect(() => {
    let active = true;
    void shopRequest<Order>(path).then((loaded) => {
      if (active) { setOrder(loaded); setFailed(undefined); }
    }, (error: unknown) => {
      if (!active) return;
      if (error instanceof ShopApiError && [401, 403, 404].includes(error.status)) {
        setOrder(undefined);
        setFailed("refused");
      } else setFailed("transport");
    });
    return () => { active = false; };
  }, [path, version]);
  useEffect(() => {
    if (storeId === null || !order?.pickup_earliest_at) return;
    const cutoff = Date.parse(order.pickup_earliest_at);
    setSlots(undefined);
    setSlotsFailed(false);
    setSlot("");
    let active = true;
    void shopRequest<NonNullable<typeof slots>>(`/pickup-slots?store_id=${storeId}`).then((loaded) => {
      if (active) setSlots(loaded.filter((item) => item.available > 0 && Date.parse(item.starts_at) >= cutoff));
    }, () => { if (active) setSlotsFailed(true); });
    return () => { active = false; };
  }, [storeId, order]);

  async function bookPickup() {
    if (!order?.can_book || !slot || booking) return;
    setBooking(true);
    setBookFailed(false);
    try {
      await shopRequest(`${path}/appointments`, "POST", { slot_id: Number(slot), revision: order.revision });
    } catch {
      setBookFailed(true);
    } finally {
      setSlot("");
      setVersion((current) => current + 1);
      setBooking(false);
    }
  }

  const status = (value: string) => {
    if (value === "returning") return locale === "vi" ? "Đang chuyển về cửa hàng" : "Going back to the store";
    if (value === "returned") return locale === "vi" ? "Đã về cửa hàng" : "Back at the store";
    if (value === "reserved") return text.statuses.held;
    if (value === "allocated") return text.statuses.preparing;
    return text.statuses[value as keyof typeof text.statuses] ?? bookingStates[value]?.[locale === "vi" ? 1 : 0] ?? value;
  };
  const paymentStatusNote = order
    ? order.payment_status === "unpaid"
      ? order.cancelled || order.state === "closed" || order.cash?.state === "void"
        ? text.paymentClosed
        : order.cash || order.bank ? "" : text.paymentCard
      : text.paymentStatus[order.payment_status][1]
    : "";
  const deliveryNote = ({ status, cash_delivery_attempts }: Order["shipments"][number]) => {
    if (!order?.cash) {
      if (status === "returning") return locale === "vi" ? "Không giao được hàng nên chúng tôi sẽ không giao lại. Khi hàng về cửa hàng, số tiền bạn đã trả cho các món trong kiện được hoàn lại; phí giao hàng không được hoàn." : "The parcel could not be delivered and we will not send it again. Once it is back at the store, what you paid for its items is refunded; the delivery fee is not.";
      if (status === "returned") return locale === "vi" ? "Hàng đã về cửa hàng. Số tiền bạn đã trả cho các món trong kiện được hoàn lại; phí giao hàng không được hoàn." : "The parcel is back at the store. What you paid for its items is refunded; the delivery fee is not.";
      if (status === "shipped" && cash_delivery_attempts) return locale === "vi" ? "Lần giao đầu không gặp bạn. Chúng tôi sẽ giao thêm một lần nữa. Nếu vẫn không gặp, kiện hàng về cửa hàng và tiền hàng được hoàn lại, trừ phí giao hàng." : "We missed you on the first visit. We will try once more. If we miss you again, the parcel goes back to the store and its items are refunded, without the delivery fee.";
    }
    if (status === "returning" || status === "returned") return locale === "vi" ? "Không giao được hàng nên chúng tôi sẽ không giao lại. Bạn không phải trả tiền." : "The parcel could not be delivered and we will not send it again. You have nothing to pay.";
    if (status === "shipped" && cash_delivery_attempts) return locale === "vi" ? "Lần giao đầu không gặp bạn. Chúng tôi sẽ giao thêm một lần nữa. Nếu vẫn không gặp, đơn hàng bị hủy và bạn không phải trả tiền." : "We missed you on the first visit. We will try once more. If we miss you again, the order is cancelled and you have nothing to pay.";
  };
  // The first sentence says what happened. With several parcels each one says it in the list.
  const only = order?.shipments.length === 1 && order.shipments[0];
  const undelivered = only && deliveryNote({ ...only, status: only.status === "returned" ? "returning" : only.status })?.split(". ")[0];
  // Goods returned or exchanged keep their parcel; a cancelled parcel lists what it held.
  const goodsIn = (shipment: Order["shipments"][number]) => order?.lines.map((line) => {
    const count = order.units.filter((unit) => unit.line_id === line.id && unit.shipment_id === shipment.id && (unit.disposition === "active" || shipment.status === "cancelled")).length;
    return count && `${count} × ${[line.name, optionText(line.options, locale)].filter(Boolean).join(" · ")}`;
  }).filter(Boolean).join(", ");
  const money = (amount: number) => formatPrice(amount, locale, order?.currency ?? "VND");
  const deposit = order?.deposit_minor ?? 0;
  const vi = locale === "vi";
  // Every item came back and is refunded or about to be; a visit that still stands keeps the order alive.
  const returned = !!order && !order.cancelled && order.state === "kept" && order.refunds.length > 0 && order.units.length > 0 && order.units.every((unit) => unit.disposition !== "active")
    && order.refunds.reduce((sum, refund) => sum + refund.amount_minor, 0) >= order.units.reduce((sum, unit) => sum + unit.net_minor, 0)
    && !order.workshop.some((visit) => ["booked", "checked_in"].includes(visit.state));
  const moneyBack = order && (order.cancelled || order.state === "closed" || returned) ? refundNote(order.refunds, money, locale, !!order.bank) : undefined;
  const headline = order && (returned ? moneyBack ? vi ? "Đã trả hàng" : "Order returned" : vi ? "Đã trả hàng và hoàn tiền" : "Order returned and refunded"
    : status(order.cancelled ? "cancelled" : order.state));
  const time = (value: string) => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));

  const reference = order && orderCode(order.id);
  const detailsTitle = vi ? `Đơn hàng ${reference}` : `Order ${reference}`;
  const activeReturn = order?.aftercare?.return_claims?.find(({ status }) => status === "requested");
  const collected = !result && order?.state === "kept" && !order.cancelled && !returned
    && order.appointment?.state === "collected" && !order.shipments.length;
  const resume = order?.state === "pending" && order.payment_status === "unpaid" && order.total_minor > 0 && !order.bank;
  const pendingResult = order?.state === "pending" || order?.state === "checking" || !!order?.bank && order.payment_status === "unpaid";
  const refresh = <Button type="button" variant="link" onClick={reload}>{text.refresh}</Button>;
  if (!order) return <section className="checkout-page order-screen order-recovery">
    {failed === "refused" ? <>
      <div role="alert">
        <PageHeader title={result ? vi ? "Chưa kiểm tra được kết quả" : "Unable to check order status" : vi ? "Không thể mở đơn hàng." : "Unable to open order"} headingRef={heading} />
        <p>{result ? vi ? "Hãy kiểm tra đơn trước khi thanh toán lại." : "Check your order before paying again."
          : vi ? "Đăng nhập hoặc dùng email đặt hàng và mã đơn đầy đủ." : "Sign in or use your purchase email and full order ID."}</p>
      </div>
      <Button render={<Link to="/account/order-access" />}>{vi ? "Tra cứu đơn hàng" : "Find an order"}</Button>
      <Link to="/account/login">{vi ? "Đăng nhập" : "Sign in"}</Link>
    </> : <>
      <PageHeader title={text.title} headingRef={heading} />
      {failed === "transport" ? <><p role="alert">{vi ? "Không tải được đơn hàng." : "Could not load the order."}</p>{refresh}</>
        : <><p className="order-loading">{vi ? "Đang kiểm tra đơn hàng…" : "Checking order…"}</p><Loading locale={locale} rows={3} /></>}
    </>}
  </section>;

  return <section className={`checkout-page order-sheet order-screen ${result ? "order-result" : "order-detail"}`}>
    {order && !result && <header className="order-print-head" aria-hidden="true">
      <strong>Tori</strong>
      <span>Phiếu đơn hàng / Order slip</span>
    </header>}
    <PageHeader title={result ? headline ?? text.title : detailsTitle} headingRef={heading} />
    {embedded && result && !order.bank && <p><strong>{testMode[locale]}</strong></p>}
    {failed === "transport" && <p role="alert">{vi ? "Không cập nhật được đơn hàng." : "Could not refresh order."}</p>}
    <div className="order-record">
      <p>{text.reference}: <strong>{reference}</strong></p>
      {/* The guest lookup takes only the whole ID. */}
      <p><small>{vi ? "Mã đơn hàng đầy đủ" : "Full order ID"}: <span className="select-all wrap-anywhere">{order.id}</span></small></p>
      {order.placed_at && <p>{order.repair ? vi ? "Ngày trả tiền" : "Paid on" : vi ? "Ngày đặt" : "Ordered on"}: <strong>{day(order.placed_at, locale)}</strong></p>}
      {!result && <p className="order-status" role="status">
        <strong>{collected ? status("collected") : headline}</strong>{undelivered && `. ${undelivered}.`}
      </p>}
      {!result && activeReturn && <p>{vi ? "Yêu cầu trả hàng đang chờ duyệt." : "Your return request is awaiting review."}</p>}
      {collected && !activeReturn && order.lines.length > 0 && <p>{vi ? "Xem sản phẩm và bảo hành bên dưới." : "See your items and warranty below."}</p>}
    </div>
    <div className="order-layout">
      {(!result || pickupStore || order.appointment || order.delivery || order.trade_in_refusal || order.bring_old_bike) && <section className="order-fulfilment">
        {!result && order.delivery && <p>{vi ? "Giao đến" : "Deliver to"}: <strong>{order.delivery.name} · {order.delivery.address} · {order.delivery.phone}</strong></p>}
        {(order.trade_in_refusal || order.bring_old_bike) && <PartBoundary message={vi ? "Không tải được thông tin xe cũ. Hãy tải lại trang." : "The trade-in details could not load. Reload the page."}><Suspense><TradeInNotice order={order} money={money} time={time} locale={locale} /></Suspense></PartBoundary>}
        {pickupStore && <p>{order.repair ? vi ? "Cửa hàng" : "Store" : text.pickup}: <strong>{storeName(pickupStore, locale)}</strong></p>}
        {!result && <>
          {order.shipments.length > 0 && <><h2>{text.shipments}</h2><ul>{order.shipments.map((shipment, index) => {
            const name = order.shipments.length > 1 ? `${locale === "vi" ? "Kiện hàng" : "Shipment"} ${index + 1}` : undefined;
            const ride = trips.seen?.deliveries.find((row) => row.shipment_id === shipment.id);
            // The simulated ride says when it arrives, so no range of days stands beside it.
            const showEstimate = !["delivered", "returning", "returned", "cancelled"].includes(shipment.status);
            const estimate = showEstimate && (trips.seen ? !ride : !hasLeft(shipment)) && shipment.estimate;
            const rideName = name && `${locale === "vi" ? "Giao hàng mô phỏng" : "Simulated delivery"}, ${name.toLowerCase()}`;
            return <li key={shipment.id}>{name && `${name} · `}{status(shipment.status)}{shipment.status === "delivered" && shipment.delivered_at && <> · <time dateTime={shipment.delivered_at}>{day(shipment.delivered_at, locale)}</time></>}{showEstimate && !estimate && ` · ${text.promise}: ${day(shipment.promised_on, locale)}`}{shipment.tracking && <> · {text.tracking}: {trackingText(shipment.tracking, locale)}</>}{estimate && <DeliveryRange estimate={estimate} locale={locale} />}{order.shipments.length > 1 && goodsIn(shipment) && <p>{goodsIn(shipment)}</p>}{deliveryNote(shipment) && <p>{deliveryNote(shipment)}</p>}
              {trips.seen && ride ? <TripCard locale={locale} path={path} row={ride} seen={trips.seen} name={rideName} cash={order.cash?.state === "cash_due" ? money(order.cash.amount_minor) : undefined} /> : <TripUnknown locale={locale} shipment={shipment} name={rideName} {...trips} />}</li>;
          })}</ul><TripNotes locale={locale} {...trips} /></>}
          {order.transfers.length > 0 && <><h2>{text.transfers}</h2><ul>{order.transfers.map((transfer) => <li key={transfer.id}>{status(transfer.status)}</li>)}</ul></>}
          {!order.repair && ((!collected && order.appointment) || order.can_book) && <div className="order-pickup" id="order-pickup" tabIndex={-1}><h2>{text.pickup}</h2>
            {!collected && order.appointment && <p>{status(order.appointment.ready ? "ready" : order.appointment.state)}{order.appointment.starts_at && !["collected", "released"].includes(order.appointment.state) && ` · ${time(order.appointment.starts_at)}`}</p>}
            {order.can_book && (slots?.length ? <form className="checkout-fields" onSubmit={(event) => { event.preventDefault(); void bookPickup(); }}>
              <label>{text.choose}<NativeSelect value={slot} onChange={(event) => setSlot(event.target.value)} disabled={booking} required>
                <NativeSelectOption value="">{text.choose}</NativeSelectOption>
                {slots.map((item) => <NativeSelectOption key={item.id} value={item.id}>{time(item.starts_at)}</NativeSelectOption>)}
              </NativeSelect></label>
              <WaitButton type="submit" busy={booking} disabled={!slot}>{text.book}</WaitButton>
            </form> : slotsFailed ? <p role="alert">{locale === "vi" ? "Không tải được giờ nhận hàng. Hãy cập nhật đơn hàng để thử lại." : "Could not load the pickup times. Refresh the order to try again."}</p> : slots ? <p>{text.noSlots}</p> : <Loading locale={locale} rows={1} />)}
            {bookFailed && <p role="alert">{text.retry}</p>}
          </div>}
        </>}
        {result && order.delivery && <p>{text.shipments}</p>}
        {result && order.appointment && <p>{status(order.appointment.ready ? "ready" : order.appointment.state)}</p>}
      </section>}
      <section className="order-payment">
        {moneyBack ? <p><strong>{moneyBack.amount}</strong> — {moneyBack.how}</p> : !result && (order.state === "checking" && order.payment_status === "checking" ? <p>{paymentStatusNote}</p>
          : <p><strong>{text.paymentStatus[order.payment_status][0]}</strong>{paymentStatusNote && ` — ${paymentStatusNote}`}</p>)}
        {order.bank && <PartBoundary message={locale === "vi" ? "Không tải được phần chuyển khoản. Hãy tải lại trang." : "The bank transfer details could not load. Reload the page."}>
          <Suspense fallback={<Loading locale={locale} />}><BankPay bank={order.bank} deadline={order.deadline} path={path} locale={locale} onChange={reload} /></Suspense></PartBoundary>}
        {result && order.state === "pending" && !order.bank && <p>{text.pendingPayment}</p>}
        {result && order.state === "checking" && !order.bank && <p>{text.payment}</p>}
        {order.cash?.state === "cash_due" && <p className="notice" data-tone="info">{order.cash.deposit_minor ? locale === "vi"
          ? `Đã đặt cọc ${money(order.cash.deposit_minor)}. Hãy trả ${money(order.cash.amount_minor)} còn lại tại cửa hàng. Nếu bạn hủy trước khi nhận hàng hoặc không đến kịp, bạn được hoàn lại toàn bộ tiền đặt cọc.`
          : `Deposit of ${money(order.cash.deposit_minor)} paid. Pay the remaining ${money(order.cash.amount_minor)} at the store. If you cancel before pickup or do not come in time, you get the whole deposit back.`
          : locale === "vi"
          ? `Chưa thanh toán. Hãy trả ${money(order.cash.amount_minor)} tiền mặt khi nhận hàng.`
          : `Not paid yet. Pay ${money(order.cash.amount_minor)} in cash when you receive the order.`} {order.cash.method === "cash_delivery"
          ? locale === "vi" ? `Người giao nhận tiền mặt trước khi đưa hàng. Ngày dự kiến giao ${result ? "có trong chi tiết đơn hàng" : "nằm ở mục Giao hàng bên dưới"}.` : `The courier takes the cash before handing over the parcel. The expected day is ${result ? "in the order details" : "under Shipments below"}.`
          : <>{locale === "vi" ? "Trả tại quầy của cửa hàng nhận hàng" : "Pay at the counter of the pickup store"}{order.deadline && <>{locale === "vi" ? ", chậm nhất " : ", at the latest "}<time dateTime={order.collect_by ?? order.deadline}>{time(order.collect_by ?? order.deadline)}</time>{locale === "vi" ? ". Sau giờ này đơn bị hủy." : ". After that the order is cancelled."}</>}</>}</p>}
        {deposit > 0 && (order.state === "pending" || order.state === "checking") && <p className="notice" data-tone="info">{vi
          ? `Tiền đặt cọc bằng thẻ là ${money(deposit)}, ${money(order.total_minor - deposit)} còn lại trả tại cửa hàng. Cửa hàng giữ hàng 7 ngày kể từ khi nhận được tiền cọc.`
          : `The deposit by card is ${money(deposit)}, the remaining ${money(order.total_minor - deposit)} is paid at the store. The store holds the goods for 7 days from the moment the deposit is paid.`}</p>}
        {deposit > 0 && order.state === "closed" && order.refunds.length > 0 && !moneyBack && <p className="notice" data-tone="info">{vi
          ? `Bạn được hoàn lại toàn bộ tiền đặt cọc ${money(deposit)} và không phải trả phần còn lại.`
          : `You get the whole deposit of ${money(deposit)} back and do not have to pay the rest.`}</p>}

        <div className="no-print"><CardHold locale={locale} path={path} revision={order.revision} until={order.card_hold_until} reload={async () => setOrder(await shopRequest<Order>(path))} /></div>
        <dl className="checkout-totals">
          {!result && <>{!!order.trade_in_minor && <><dt>{vi ? "Giá trước khi trừ" : "Price before credit"}</dt><dd>{money(order.total_minor + order.trade_in_minor + order.discount_minor + (order.reward_minor ?? 0) - order.fee_minor)}</dd></>}<dt>{text.fee}</dt><dd>{money(order.fee_minor)}</dd><dt>{text.discount}</dt><dd>{money(order.discount_minor)}</dd>{!!order.reward_minor && <><dt>{text.rewards} ({rewardNumber(order.reward_points ?? 0, locale)})</dt><dd>{money(order.reward_minor)}</dd></>}{!!order.trade_in_minor && <><dt>{text.tradeIn}</dt><dd>{money(order.trade_in_minor)}</dd></>}</>}
          <dt>{text.total}</dt><dd data-order-total>{money(order.total_minor)}</dd>
          {deposit > 0 && order.state !== "closed" && <>
            <dt>{order.cash ? vi ? "Đã đặt cọc bằng thẻ" : "Deposit paid by card" : vi ? "Đặt cọc bằng thẻ" : "Deposit by card"}</dt><dd>{money(deposit)}</dd>
            <dt>{order.cash?.state === "cash_received" ? vi ? "Đã trả tại cửa hàng" : "Paid at the store" : vi ? "Còn lại, trả tại cửa hàng" : "Rest, paid at the store"}</dt><dd>{money(order.total_minor - deposit)}</dd></>}
          {!result && !!order.offer_points && <><dt>{text.offerPoints}</dt><dd>{rewardNumber(order.offer_points, locale)}</dd></>}
        </dl>
        {resume && <Button className="no-print" render={<Link to={`/checkout?payment=${encodeURIComponent(order.id)}`} />}>{text.resume}</Button>}
        {!result && !resume && order.can_book && <Button className="no-print" render={<Link to="#order-pickup" onClick={() => document.getElementById("order-pickup")?.focus()} />}>{vi ? "Chọn giờ nhận hàng" : "Choose pickup time"}</Button>}
        {!result && !resume && !order.can_book && activeReturn && <Button className="no-print" render={<Link to="#order-return-requests" onClick={() => document.getElementById("order-return-requests")?.focus()} />}>{vi ? "Xem yêu cầu trả hàng" : "View return request"}</Button>}
        {result && <div className="order-result-actions no-print">
          <Button variant={resume ? "outline" : "default"} render={<Link to={path} />}>{text.details}</Button>
          {(pendingResult || failed === "transport") && refresh}
        </div>}
      </section>
      {!result && <div className="order-aftercare">
        {order.repair && <OrderRepair locale={locale} repair={order.repair} visit={(id) => `/workshop/bookings/${id}`} />}
        <OrderWarranty path={path} version={version} reload={reload} locale={locale} goods={text.goods} lines={order.lines.flatMap((line) => {
          // A swapped item stays on its line in the records; the customer has the new one.
          const quantity = line.quantity - (order.aftercare?.return_claims ?? []).filter((claim) => claim.status === "exchanged" && order.units.some((unit) => unit.id === claim.unit_id && unit.line_id === line.id)).length;
          if (!quantity) return [];
          const photo = line.photos?.[0];
          const options = optionText(line.options, locale);
          return [{ id: line.id, printMeta: line.sku, content: <div className="order-item">
            {photo && <img className="order-item-photo" src={thumbnail(photo.url)} alt={vi ? photo.alt_vi : photo.alt_en} loading="lazy" />}
            <div className="order-item-details">
              <Link to={`/search?q=${encodeURIComponent(line.name)}`}>{line.name}</Link>
              {options && <p>{options}</p>}
              <p>{vi ? "Số lượng" : "Quantity"} {quantity}</p>
            </div>
            {line.unit_minor !== undefined && <strong className="order-item-price">{money(line.unit_minor * quantity)}</strong>}
          </div> }];
        })} />
        {order.state === "kept" && <FirstService key={version} locale={locale} path={path} />}
        {order.state === "kept" && !order.shipments.length && order.units?.length > 0 && order.appointment?.state !== "collected" && order.units.every((unit) => unit.disposition === "restored" || unit.disposition === "awaiting_receipt") && <p>{locale === "vi" ? "Đã hủy hàng nhận tại cửa hàng" : "Pickup goods cancelled"}</p>}
        {!order.repair && order.workshop.length > 0 && <><h2>{text.workshop}</h2><ul>{order.workshop.map((visit) => <li key={visit.id}>{visit[`name_${locale}`] || visit.name} · {time(visit.starts_at)} · {status(visit.state)} · {money(visit.net_minor)}{order.workshop_management && visit.state === "booked" && <> · <Link to={`/workshop/bookings/${visit.id}`}>{locale === "vi" ? "Quản lý lịch hẹn" : "Manage visit"}</Link></>}</li>)}</ul></>}
        {order.refunds.length > 0 && <><h2>{text.refunds}</h2><ul>{order.refunds.map((refund, index) => <li key={index}>{money(refund.amount_minor)} · {refundStatus(refund.status, locale)}{refund.includes_delivery_fee && ` · ${locale === "vi" ? "Bao gồm phí giao hàng" : "Includes delivery fee"}`}</li>)}</ul></>}
        {order.aftercare && <CustomerAftercare locale={locale} path={path} order={order} stores={stores} money={money} time={time} refreshVersion={version} reload={async () => {
          setOrder(await shopRequest<Order>(path));
        }} />}
      </div>}
    </div>
    {!result && <>
      {!result && <div className="order-slip-notice" data-order-slip-notice>
        {locale === "vi" ? <>
          <p><strong>Phiếu đơn hàng — không phải hóa đơn thuế / hóa đơn giá trị gia tăng (GTGT).</strong></p>
          <p lang="en">Order slip — not a tax or VAT invoice.</p>
        </> : <>
          <p><strong>Order slip — not a tax or VAT invoice.</strong></p>
          <p lang="vi">Phiếu đơn hàng — không phải hóa đơn thuế / hóa đơn giá trị gia tăng (GTGT).</p>
        </>}
      </div>}
      <div className="order-actions no-print">
        {/* The web view of the app cannot print. */}
        {!embedded && <Button type="button" variant={resume || order.can_book || activeReturn ? "outline" : "default"} onClick={() => window.print()}>
          <Printer aria-hidden="true" />
          {vi ? "In phiếu đơn hàng" : "Print order slip"}
        </Button>}
        {refresh}
      </div>
    </>}
    <div className="no-print"><GuestDone locale={locale} orders linkOnly={result} /></div>
  </section>;
}
