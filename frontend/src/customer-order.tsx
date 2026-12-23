import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { formatPrice, shopRequest } from "./api";
import type { Currency, Locale } from "./api";
import { useCart } from "./cart";
import { CustomerAftercare } from "./customer-aftercare";
import type { Aftercare } from "./customer-aftercare";
import { optionText } from "./variant-choices";
import { Button } from "./components/ui/button";
import { thumbnail } from "./media";
import { rewardNumber } from "./rewards";
import { OrderWarranty } from "./warranty";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Loading, WaitButton } from "./states";

interface Order {
  id: string;
  state: string;
  revision: number;
  currency: Currency;
  total_minor: number;
  payment_method?: string;
  payment_check?: string | null;
  fee_minor: number;
  discount_minor: number;
  reward_points?: number;
  reward_minor?: number;
  appointment: { state: string; starts_at: string | null } | null;
  pickup_store_id: number | null;
  pickup_earliest_at: string | null;
  can_book: boolean;
  lines: { id: string; name: string; size: string | null; finish: string | null; options?: Record<string, string>; quantity: number; photos?: { url: string; alt_vi: string; alt_en: string }[] }[];
  units: { id: string; line_id: string; shipment_id: string | null; net_minor: number; disposition: string }[];
  shipments: { id: string; status: string; promised_on: string; tracking: string | null }[];
  transfers: { id: string; status: string }[];
  refunds: { amount_minor: number; status: string; includes_delivery_fee: boolean }[];
  workshop: { id: string; name: string; starts_at: string; state: string; net_minor: number }[];
  aftercare: Aftercare;
  workshop_management: boolean;
}

const copy = {
  vi: {
    resume: "Tiếp tục thanh toán bằng thẻ", resumeVnpay: "Tiếp tục thanh toán qua VNPay",
    vnpayReview: "VNPay báo một khoản tiền mà cửa hàng cần kiểm tra. Đừng thanh toán lại. Hãy liên hệ cửa hàng và gửi mã đơn hàng này.",
    vnpayRefund: "VNPay báo đã nhận tiền sau khi đơn này đóng, nên cửa hàng hoàn lại khoản tiền đó. Xem trạng thái hoàn tiền bên dưới.",
    vnpayClosed: "Thanh toán qua VNPay không hoàn tất hoặc đã hết hạn, nên đơn đã đóng. Nếu tài khoản của bạn đã bị trừ tiền, hãy liên hệ cửa hàng và gửi mã đơn hàng này trước khi đặt lại.", openCart: "Mở giỏ hàng",
    pendingPayment: "Chưa xác nhận đã thanh toán. Đừng đặt lại đơn hàng.",
    title: "Chi tiết đơn hàng", unavailable: "Không thể mở đơn hàng. Hãy thử lại từ trình duyệt đã đặt đơn.", refresh: "Cập nhật trạng thái", reference: "Mã đơn hàng", details: "Xem chi tiết đơn hàng", total: "Tổng đơn hàng", fee: "Phí giao hàng", discount: "Giảm giá", rewards: "Giảm từ điểm thưởng", goods: "Sản phẩm", pickup: "Nhận tại cửa hàng", shipments: "Giao hàng", transfers: "Chuyển hàng", workshop: "Lịch xưởng", refunds: "Hoàn tiền", promise: "Dự kiến", tracking: "Mã vận đơn", choose: "Chọn giờ nhận hàng", book: "Đặt giờ nhận", retry: "Không thể đặt giờ này. Hãy kiểm tra lại trạng thái và chọn giờ khác.", noSlots: "Chưa có giờ nhận hàng.", payment: "Chưa xác nhận đã thanh toán. Không thanh toán lại cho cùng đơn hàng.",
    statuses: { pending: "Đơn hàng đang chờ xác nhận", checking: "Đang kiểm tra thanh toán", kept: "Đơn hàng đã được xác nhận", closed: "Đơn hàng đã đóng", held: "Đang giữ chỗ", booked: "Đã đặt lịch", collected: "Đã nhận hàng", released: "Đã hủy giữ chỗ", preparing: "Đang chuẩn bị", shipped: "Đã gửi", delivered: "Đã giao", cancelled: "Đã hủy", in_transit: "Đang chuyển", arrived: "Đã đến", checked_in: "Đã đến xưởng", completed: "Đã hoàn tất", expired: "Đã hết hạn", succeeded: "Đã hoàn tiền", failed: "Không thành công", needs_review: "Đang xem xét" },
  },
  en: {
    resume: "Resume card payment", resumeVnpay: "Resume VNPay payment",
    vnpayReview: "VNPay reported money that the shop has to check. Do not pay again. Contact the shop with this order reference.",
    vnpayRefund: "VNPay reported your payment after this order closed, so the shop is returning that money. See the refund status below.",
    vnpayClosed: "The VNPay payment was not completed or has expired, so this order is closed. If money left your account, contact the shop with this order reference before you order again.", openCart: "Open cart",
    pendingPayment: "Payment is not confirmed. Do not place another order.",
    title: "Order details", unavailable: "Could not open this order. Try again in the browser used to place it.", refresh: "Refresh status", reference: "Order reference", details: "View order details", total: "Order total", fee: "Delivery fee", discount: "Discount", rewards: "Points discount", goods: "Items", pickup: "Store pickup", shipments: "Shipments", transfers: "Store transfers", workshop: "Workshop appointments", refunds: "Refunds", promise: "Estimated", tracking: "Tracking number", choose: "Choose a pickup time", book: "Book pickup", retry: "Could not book this time. Check the current status and choose another time.", noSlots: "No pickup times are available.", payment: "Payment is not confirmed. Do not repay the same order.",
    statuses: { pending: "Order awaiting confirmation", checking: "Checking payment", kept: "Order confirmed", closed: "Order closed", held: "Held", booked: "Booked", collected: "Collected", released: "Released", preparing: "Preparing", shipped: "Shipped", delivered: "Delivered", cancelled: "Cancelled", in_transit: "In transit", arrived: "Arrived", checked_in: "Checked in", completed: "Completed", expired: "Expired", succeeded: "Refunded", failed: "Failed", needs_review: "Under review" },
  },
};

export function CustomerOrder({ locale, result = false }: { locale: Locale; result?: boolean }) {
  const { orderId } = useParams();
  return <OrderView key={`${orderId}:${result}`} locale={locale} orderId={orderId ?? ""} result={result} />;
}

function OrderView({ locale, orderId, result }: { locale: Locale; orderId: string; result: boolean }) {
  const path = `/orders/${encodeURIComponent(orderId)}`;
  const { invalidate } = useCart();
  const navigate = useNavigate();
  const text = copy[locale];
  const heading = useRef<HTMLHeadingElement>(null);
  const [order, setOrder] = useState<Order>();
  const [failed, setFailed] = useState(false);
  const [version, setVersion] = useState(0);
  const [slots, setSlots] = useState<{ id: number; starts_at: string; available: number }[]>();
  const [slotsFailed, setSlotsFailed] = useState(false);
  const [slot, setSlot] = useState("");
  const [booking, setBooking] = useState(false);
  const [bookFailed, setBookFailed] = useState(false);
  const storeId = order?.can_book && !result ? order.pickup_store_id : null;

  useEffect(() => { heading.current?.focus(); }, []);
  // A payment provider adds signed payment details to the address; this page needs none.
  useEffect(() => { if (result && window.location.search) void navigate(`${path}/result`, { replace: true }); }, [result, path, navigate]);
  useEffect(() => {
    if (order?.state === "kept") invalidate();
  }, [order?.state, invalidate]);
  useEffect(() => {
    let active = true;
    void shopRequest<Order>(path).then((loaded) => {
      if (active) { setOrder(loaded); setFailed(false); }
    }, () => {
      if (active) { setOrder(undefined); setFailed(true); }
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
    if (value === "reserved") return text.statuses.held;
    if (value === "allocated") return text.statuses.preparing;
    return text.statuses[value as keyof typeof text.statuses] ?? value;
  };
  const refundStatus = (value: string) => {
    if (value === "due") return locale === "vi" ? "Chờ hoàn tiền — chưa hoàn" : "Refund due — not yet refunded";
    if (value === "checking") return locale === "vi" ? "Đang xác minh hoàn tiền" : "Verifying refund — not yet confirmed";
    if (value === "blocked") return locale === "vi" ? "Hoàn tiền cần xem xét — chưa xác nhận" : "Refund needs review — not yet confirmed";
    return status(value);
  };
  const money = (amount: number) => formatPrice(amount, locale, order?.currency ?? "VND");
  const time = (value: string) => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));

  const refunds = order && order.refunds.length > 0 && <><h2>{text.refunds}</h2><ul>{order.refunds.map((refund, index) => <li key={index}>{money(refund.amount_minor)} · {refundStatus(refund.status)}{refund.includes_delivery_fee && ` · ${locale === "vi" ? "Bao gồm phí giao hàng" : "Includes delivery fee"}`}</li>)}</ul></>;

  return <section className="checkout-page">
    <h1 ref={heading} tabIndex={-1}>{result && order ? status(order.state) : text.title}</h1>
    {!order && (failed ? <p role="alert">{text.unavailable}</p> : <Loading locale={locale} rows={6} />)}
    {order && <>
      {!result && <p role="status">{status(order.state)}</p>}
      <p>{text.reference}: <strong>{order.id}</strong></p>
      {order.state === "pending" && <p>{text.pendingPayment}</p>}
      {order.state === "checking" && <p>{text.payment}</p>}
      {order.state === "pending" && order.total_minor > 0 && order.payment_check !== "review" && <p><Link to={`/checkout?payment=${encodeURIComponent(order.id)}${order.payment_method === "vnpay" ? "&method=vnpay" : ""}`}>{order.payment_method === "vnpay" ? text.resumeVnpay : text.resume}</Link></p>}
      {order.payment_check === "review" ? <p>{text.vnpayReview}</p>
        : order.state === "closed" && order.payment_method === "vnpay" && <p>{order.refunds.length ? text.vnpayRefund : <>{text.vnpayClosed} <Link to="/cart">{text.openCart}</Link></>}</p>}
      <dl className="checkout-totals">
        {!result && <><dt>{text.fee}</dt><dd>{money(order.fee_minor)}</dd><dt>{text.discount}</dt><dd>{money(order.discount_minor)}</dd>{!!order.reward_minor && <><dt>{text.rewards} ({rewardNumber(order.reward_points ?? 0, locale)})</dt><dd>{money(order.reward_minor)}</dd></>}</>}
        <dt>{text.total}</dt><dd>{money(order.total_minor)}</dd>
      </dl>
      {result ? <>{order.state === "closed" && refunds}<p><Link to={path}>{text.details}</Link></p></> : <>
        {order.lines.length > 0 && <><h2>{text.goods}</h2><ul>{order.lines.map((line) => {
          // A swapped item stays on its line in the records; the customer has the new one.
          const quantity = line.quantity - (order.aftercare?.return_claims ?? []).filter((claim) => claim.status === "exchanged" && order.units.some((unit) => unit.id === claim.unit_id && unit.line_id === line.id)).length;
          if (!quantity) return null;
          const photo = line.photos?.[0];
          return <li key={line.id}>{photo && <img className="me-2 inline-block h-12 w-16 object-contain" src={thumbnail(photo.url)} alt={photo[locale === "vi" ? "alt_vi" : "alt_en"]} loading="lazy" />}{quantity} × {line.name}{(line.size || line.finish ? [line.size, line.finish] : [optionText(line.options ?? {}, locale)]).filter(Boolean).map((option, index) => <span key={index}> · {option}</span>)}</li>;
        })}</ul></>}
        <OrderWarranty path={path} version={version} reload={() => setVersion((current) => current + 1)} locale={locale} />
        {order.state === "kept" && !order.shipments.length && order.units?.length > 0 && order.appointment?.state !== "collected" && order.units.every((unit) => unit.disposition === "restored" || unit.disposition === "awaiting_receipt") && <p>{locale === "vi" ? "Đã hủy hàng nhận tại cửa hàng" : "Pickup goods cancelled"}</p>}
        {order.shipments.length > 0 && <><h2>{text.shipments}</h2><ul>{order.shipments.map((shipment) => <li key={shipment.id}>{status(shipment.status)} · {text.promise}: {shipment.promised_on}{shipment.tracking && <> · {text.tracking}: {shipment.tracking}</>}</li>)}</ul></>}
        {order.transfers.length > 0 && <><h2>{text.transfers}</h2><ul>{order.transfers.map((transfer) => <li key={transfer.id}>{status(transfer.status)}</li>)}</ul></>}
        {(order.appointment || order.can_book) && <><h2>{text.pickup}</h2>
          {order.appointment && <p>{status(order.appointment.state)}{order.appointment.starts_at && ` · ${time(order.appointment.starts_at)}`}</p>}
          {order.can_book && (slots?.length ? <form className="checkout-fields" onSubmit={(event) => { event.preventDefault(); void bookPickup(); }}>
            <label>{text.choose}<NativeSelect value={slot} onChange={(event) => setSlot(event.target.value)} disabled={booking} required>
              <NativeSelectOption value="">{text.choose}</NativeSelectOption>
              {slots.map((item) => <NativeSelectOption key={item.id} value={item.id}>{time(item.starts_at)}</NativeSelectOption>)}
            </NativeSelect></label>
            <WaitButton type="submit" busy={booking} disabled={!slot}>{text.book}</WaitButton>
          </form> : slotsFailed ? <p role="alert">{locale === "vi" ? "Không tải được giờ nhận hàng. Hãy cập nhật đơn hàng để thử lại." : "Could not load the pickup times. Refresh the order to try again."}</p> : slots ? <p>{text.noSlots}</p> : <Loading locale={locale} rows={1} />)}
          {bookFailed && <p role="alert">{text.retry}</p>}
        </>}
        {order.workshop.length > 0 && <><h2>{text.workshop}</h2><ul>{order.workshop.map((visit) => <li key={visit.id}>{visit.name} · {time(visit.starts_at)} · {status(visit.state)} · {money(visit.net_minor)}{order.workshop_management && visit.state === "booked" && <> · <Link to={`/workshop/bookings/${visit.id}`}>{locale === "vi" ? "Quản lý lịch hẹn" : "Manage visit"}</Link></>}</li>)}</ul></>}
        {refunds}
        {order.aftercare && <CustomerAftercare locale={locale} path={path} order={order} money={money} time={time} refreshVersion={version} reload={async () => {
          setOrder(await shopRequest<Order>(path));
        }} />}
      </>}
    </>}
    <Button type="button" onClick={() => setVersion((current) => current + 1)}>{text.refresh}</Button>
  </section>;
}
