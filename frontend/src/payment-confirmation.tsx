import { useEffect, useRef, useState } from "react";
import type { ComponentType } from "react";
import { Link, useNavigate } from "react-router";
import { formatPrice, shopRequest } from "./api";
import type { Locale } from "./api";
import type { Order } from "./customer-order";
import { Button } from "./components/ui/button";
import { checkoutPolicyLead, policyLinks, policyNavLabel } from "./policy-links";

export type CardConfirmation = ComponentType<{ clientSecret: string; locale: Locale; dark: boolean; onSubmitted: () => void }>;

export const testMode = { vi: "Chế độ thử: không trừ tiền thật.", en: "Test mode: no real money is charged." };

const messages = {
  vi: {
    title: "Xác nhận thanh toán bằng thẻ", reference: "Mã đơn hàng", loading: "Đang kiểm tra phiên thanh toán…",
    waiting: "Chưa thể mở thanh toán bằng thẻ. Hãy kiểm tra lại phiên này hoặc xem trạng thái đơn hàng. Không đặt lại đơn.",
    open: "Mở phiên thanh toán", retry: "Kiểm tra lại phiên thanh toán", status: "Xem trạng thái đơn hàng",
    checkout: "Thanh toán", pending: "Bạn có đơn đang chờ thanh toán", blocked: "Giỏ hiện tại chưa được đặt. Hãy xem đơn trước khi tiếp tục.",
    checking: "Đang kiểm tra thanh toán. Đừng thanh toán lại.",
    uncertain: "Chưa rõ trạng thái thanh toán. Đừng thanh toán lại.",
    unavailable: "Không thể mở đơn hàng. Hãy xem trạng thái đơn hàng.", total: "Tổng đơn hàng", deposit: "Đặt cọc bằng thẻ", cart: "Về giỏ hàng",
  },
  en: {
    title: "Confirm card payment", reference: "Order ID", loading: "Checking the payment session…",
    waiting: "Card payment is not available yet. Check this session again or view your order status. Do not place the order again.",
    open: "Open payment session", retry: "Check payment session again", status: "View order status",
    checkout: "Checkout", pending: "You have an order awaiting payment", blocked: "Your current cart has not been ordered. Review the existing order before continuing.",
    checking: "We’re checking your payment. Don’t pay again.",
    uncertain: "Payment status is uncertain. Don’t pay again.",
    unavailable: "Could not open this order. View the order status.", total: "Order total", deposit: "Card deposit", cart: "Back to cart",
  },
};

type PaymentOrder = Pick<Order, "bank" | "state" | "lines" | "workshop" | "currency" | "total_minor" | "deposit_minor">;

function usePaymentOrder(path: string) {
  const [order, setOrder] = useState<PaymentOrder | null>();
  useEffect(() => {
    let active = true;
    void shopRequest<PaymentOrder>(path).then(
      (result) => { if (active) setOrder(result); },
      () => { if (active) setOrder(null); },
    );
    return () => { active = false; };
  }, [path]);
  return order;
}

export function CheckoutPolicies({ locale, disclosure = false, lead = true }: { locale: Locale; disclosure?: boolean; lead?: boolean }) {
  return <nav className="checkout-policies" aria-label={policyNavLabel[locale]}>
    {disclosure && <strong className="checkout-disclosure">{testMode[locale]}</strong>}
    {lead && <span>{checkoutPolicyLead[locale]}</span>}
    {policyLinks.map(([path, name]) => <Link key={path} to={`/${path}`}>{name[locale]}</Link>)}
  </nav>;
}

export function PendingCheckout({ orderId, knownState, locale, embedded = false }: { orderId: string; knownState?: string; locale: Locale; embedded?: boolean }) {
  const path = `/orders/${encodeURIComponent(orderId)}`;
  const order = usePaymentOrder(path);
  const state = order?.state ?? knownState;
  const text = messages[locale];
  return <section className="checkout-page">
    <Link to="/cart" reloadDocument={embedded}>← {text.cart}</Link>
    {!embedded && <h1>{text.checkout}</h1>}
    <div role="status">
      <p>{state === "checking" ? text.checking : state === "pending" ? text.pending : state ? text.blocked : text.uncertain}</p>
      {embedded && <p>{text.reference}: <strong>{orderId}</strong></p>}
      <p>{order ? <>{text.total} <strong>{formatPrice(order.total_minor, locale, order.currency)}</strong></> : order === null ? text.unavailable : text.loading}</p>
      {(state === "pending" || state === "checking") && <p>{text.blocked}</p>}
    </div>
    <div className="toolbar">
      {order?.state === "pending" && !order.bank && <Button render={<Link to={`/checkout?payment=${encodeURIComponent(orderId)}`} />}>{text.open}</Button>}
      <Link to={`${path}/result`}>{embedded ? (locale === "vi" ? "Kiểm tra đơn hàng" : "Check order") : text.status}</Link>
    </div>
    {embedded && <CheckoutPolicies locale={locale} disclosure lead={false} />}
  </section>;
}

export function PaymentConfirmation({ orderId, locale, dark, confirmation: Confirm, embedded = false }: { orderId: string; locale: Locale; dark: boolean; confirmation?: CardConfirmation; embedded?: boolean }) {
  const [clientSecret, setClientSecret] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [checked, setChecked] = useState(false);
  const pending = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const navigate = useNavigate();
  const text = messages[locale];
  const orderPath = `/orders/${encodeURIComponent(orderId)}`;
  const resultPath = `${orderPath}/result`;
  const order = usePaymentOrder(orderPath);

  useEffect(() => { heading.current?.focus(); }, []);
  useEffect(() => {
    if (order && (order.bank || order.state !== "pending")) void navigate(resultPath, { replace: true });
  }, [order, resultPath, navigate]);

  async function checkSession() {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setClientSecret(undefined);
    try {
      const session = await shopRequest<{ state: string; client_secret: string | null }>(`${orderPath}/session`);
      if (session.state === "open" && session.client_secret && Confirm) setClientSecret(session.client_secret);
      else if (!["pending", "open"].includes(session.state)) void navigate(resultPath, { replace: true });
    } catch {
      setClientSecret(undefined);
    } finally {
      pending.current = false;
      setBusy(false);
      setChecked(true);
    }
  }

  return <section className="checkout-page">
    <h1 tabIndex={-1} ref={heading}>{text.title}</h1>
    <p>{text.reference}: <strong>{orderId}</strong></p>
    {order && <><ul>
      {order.lines.map((line) => <li key={line.id}>{line.quantity} × {line.name}</li>)}
      {order.workshop.map((visit) => <li key={visit.id}>{(locale === "vi" ? visit.name_vi : visit.name_en) ?? visit.name}</li>)}
    </ul>
      <p>{text.total} <strong>{formatPrice(order.total_minor, locale, order.currency)}</strong></p>
      {!!order.deposit_minor && <p>{text.deposit} <strong>{formatPrice(order.deposit_minor, locale, order.currency)}</strong></p>}
    </>}
    <p>{testMode[locale]}</p>
    {order === null && <p role="alert">{text.unavailable}</p>}
    {order === undefined && <p role="status">{text.loading}</p>}
    {order?.state === "pending" && !order.bank && (Confirm && clientSecret
      ? <Confirm clientSecret={clientSecret} locale={locale} dark={dark} onSubmitted={() => { setClientSecret(undefined); void navigate(resultPath, { replace: true }); }} />
      : <>{(checked || busy) && <p role="status">{busy ? text.loading : text.waiting}</p>}<Button disabled={busy} onClick={() => void checkSession()}>{checked ? text.retry : text.open}</Button></>)}
    <p><Link to={resultPath}>{text.status}</Link></p>
    {embedded && <CheckoutPolicies locale={locale} lead={false} />}
  </section>;
}
