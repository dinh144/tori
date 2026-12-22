import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { shopRequest } from "./api";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";

// The only host that may receive the customer, whatever the server answers.
const gateway = "https://sandbox.vnpayment.vn/";

const messages = {
  vi: {
    method: "Cách thanh toán", card: "Thẻ quốc tế", vnpay: "VNPay: thẻ ATM, tài khoản ngân hàng hoặc mã QR", currency: "",
    title: "Thanh toán qua VNPay", reference: "Mã đơn hàng", explain: "Bạn sẽ thanh toán trên trang của VNPay rồi quay lại đây. Đơn chỉ được xác nhận khi VNPay báo đã nhận tiền.",
    open: "Mở trang VNPay", loading: "Đang mở VNPay…", failed: "Chưa mở được VNPay. Hãy thử lại hoặc xem trạng thái đơn hàng. Không đặt lại đơn.", status: "Xem trạng thái đơn hàng",
    closed: "Thanh toán qua VNPay không hoàn tất hoặc đã hết hạn, nên đơn đã đóng. Nếu VNPay vẫn báo đã trừ tiền, toàn bộ số tiền sẽ được hoàn lại. Bạn có thể đặt lại từ giỏ hàng.",
  },
  en: {
    method: "Payment method", card: "International card", vnpay: "VNPay: domestic card, bank account or QR code", currency: "VNPay charges in Vietnamese đồng, so prices are shown in VND.",
    title: "Pay with VNPay", reference: "Order reference", explain: "You pay on VNPay's page and then come back here. The order is confirmed only when VNPay reports the payment.",
    open: "Open VNPay", loading: "Opening VNPay…", failed: "Could not open VNPay. Try again or view your order status. Do not place the order again.", status: "View order status",
    closed: "The VNPay payment was not completed or has expired, so this order is closed. If VNPay still reports a charge, the full amount will be refunded. You can order again from your cart.",
  },
};

export function useVnpay(cardReady: boolean) {
  const [available, setAvailable] = useState(false);
  const [chosen, setChosen] = useState(false);
  useEffect(() => {
    let active = true;
    void shopRequest<{ vnpay?: boolean }>("/checkout/payment-methods").then((methods) => {
      if (active) setAvailable(methods.vnpay === true);
    }, () => undefined);
    return () => { active = false; };
  }, []);
  return { available, cardReady, selected: available && (chosen || !cardReady), choose: setChosen };
}

export function PaymentChoice({ vnpay, locale, onChange }: { vnpay: ReturnType<typeof useVnpay>; locale: Locale; onChange: () => void }) {
  const text = messages[locale];
  if (!vnpay.available) return null;
  const choose = (value: boolean) => { vnpay.choose(value); onChange(); };
  return <fieldset className="checkout-fields"><legend>{text.method}</legend>
    {vnpay.cardReady && <label className="payment-choice"><input type="radio" name="payment" checked={!vnpay.selected} onChange={() => choose(false)} />{text.card}</label>}
    <label className="payment-choice"><input type="radio" name="payment" checked={vnpay.selected} onChange={() => choose(true)} />{text.vnpay}
      <img src="/brands/vnpay.svg" alt="" width={87} height={24} /></label>
    {vnpay.selected && text.currency && <p>{text.currency}</p>}
  </fieldset>;
}

export function VnpayPayment({ orderId, locale }: { orderId: string; locale: Locale }) {
  const [state, setState] = useState<"ready" | "busy" | "failed">("ready");
  const heading = useRef<HTMLHeadingElement>(null);
  const navigate = useNavigate();
  const text = messages[locale];
  const orderPath = `/orders/${encodeURIComponent(orderId)}`;

  useEffect(() => { heading.current?.focus(); }, []);
  // The browser's Back button can show this page again as it was when it left.
  useEffect(() => {
    const restore = (event: PageTransitionEvent) => { if (event.persisted) setState("ready"); };
    window.addEventListener("pageshow", restore);
    return () => window.removeEventListener("pageshow", restore);
  }, []);

  async function open() {
    setState("busy");
    try {
      const link = await shopRequest<{ state: string; redirect_url: string | null }>(`${orderPath}/vnpay`, "POST");
      if (link.redirect_url?.startsWith(gateway)) window.location.assign(link.redirect_url);
      else if (link.state === "open") setState("failed");
      else void navigate(`${orderPath}/result`, { replace: true });
    } catch {
      setState("failed");
    }
  }

  return <section className="checkout-page">
    <h1 tabIndex={-1} ref={heading}>{text.title}</h1>
    <p>{text.reference}: <strong>{orderId}</strong></p>
    <p>{text.explain}</p>
    {state !== "ready" && <p role={state === "failed" ? "alert" : "status"}>{state === "failed" ? text.failed : text.loading}</p>}
    <Button disabled={state === "busy"} onClick={() => void open()}>{text.open}</Button>
    <Link to={`${orderPath}/result`}>{text.status}</Link>
  </section>;
}

export function VnpayClosed({ locale }: { locale: Locale }) {
  return <p>{messages[locale].closed} <Link to="/cart">{locale === "vi" ? "Mở giỏ hàng" : "Open cart"}</Link></p>;
}
