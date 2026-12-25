import { useEffect, useRef, useState } from "react";
import type { ComponentType } from "react";
import { Link, useNavigate } from "react-router";
import { shopRequest } from "./api";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";

export type CardConfirmation = ComponentType<{ clientSecret: string; locale: Locale; dark: boolean; onSubmitted: () => void }>;

export const testMode = { vi: "Chế độ thử: không trừ tiền thật.", en: "Test mode: no real money is charged." };

const messages = {
  vi: {
    title: "Xác nhận thanh toán bằng thẻ", reference: "Mã đơn hàng", loading: "Đang kiểm tra phiên thanh toán…",
    waiting: "Chưa thể mở thanh toán bằng thẻ. Hãy kiểm tra lại phiên này hoặc xem trạng thái đơn hàng. Không đặt lại đơn.",
    open: "Mở phiên thanh toán", retry: "Kiểm tra lại phiên thanh toán", status: "Xem trạng thái đơn hàng",
  },
  en: {
    title: "Confirm card payment", reference: "Order reference", loading: "Checking the payment session…",
    waiting: "Card payment is not available yet. Check this session again or view your order status. Do not place the order again.",
    open: "Open payment session", retry: "Check payment session again", status: "View order status",
  },
};

export function PaymentConfirmation({ orderId, locale, dark, confirmation: Confirm }: { orderId: string; locale: Locale; dark: boolean; confirmation?: CardConfirmation }) {
  const [clientSecret, setClientSecret] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [checked, setChecked] = useState(false);
  const pending = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const navigate = useNavigate();
  const text = messages[locale];
  const orderPath = `/orders/${encodeURIComponent(orderId)}`;
  const resultPath = `${orderPath}/result`;

  useEffect(() => { heading.current?.focus(); }, []);
  useEffect(() => {
    // An order paid by bank transfer has no card session: its own page shows the code.
    void shopRequest<{ bank?: object | null }>(orderPath).then((order) => { if (order.bank) void navigate(resultPath, { replace: true }); }, () => undefined);
  }, [orderPath, resultPath, navigate]);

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
    <p>{testMode[locale]}</p>
    {Confirm && clientSecret
      ? <Confirm clientSecret={clientSecret} locale={locale} dark={dark} onSubmitted={() => { setClientSecret(undefined); void navigate(resultPath, { replace: true }); }} />
      : <>{(checked || busy) && <p role="status">{busy ? text.loading : text.waiting}</p>}<Button disabled={busy} onClick={() => void checkSession()}>{checked ? text.retry : text.open}</Button></>}
    <Link to={resultPath}>{text.status}</Link>
  </section>;
}
