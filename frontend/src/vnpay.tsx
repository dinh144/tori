import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { formatPrice, shopRequest } from "./api";
import type { Currency, Locale, ShopApiError } from "./api";
import { Button } from "./components/ui/button";
import { testMode } from "./payment-confirmation";

// The only host that may receive the customer, whatever the server answers.
const gateway = "https://sandbox.vnpayment.vn/";

interface Refusal { code: string; payment_method: string; limit_minor: number; currency: Currency; other_methods: string[] }

/** The server's answer when a payment method cannot take the amount of this order. */
export const chargeRefusal = (error: ShopApiError) => error.code?.startsWith("charge_") ? error.detail as Refusal : undefined;

const messages = {
  vi: {
    above: (method: string, limit: string) => `${method} chỉ thanh toán được tối đa ${limit} mỗi đơn, thấp hơn tổng tiền của đơn này.`,
    below: (method: string, limit: string) => `${method} chỉ nhận đơn từ ${limit}, cao hơn tổng tiền của đơn này.`,
    lines: (method: string) => `${method} không nhận đơn có quá nhiều dòng hàng.`,
    useVnpay: "Đơn này thanh toán được qua VNPay. Hãy chọn VNPay.", useCash: "Đơn này trả tiền mặt tại cửa hàng được. Hãy liên hệ cửa hàng để đặt.", useOther: "Hãy chọn cách thanh toán khác hoặc liên hệ cửa hàng.",
    method: "Cách thanh toán", card: "Thẻ quốc tế", vnpay: "VNPay: thẻ ATM, tài khoản ngân hàng hoặc mã QR", currency: "",
    title: "Thanh toán qua VNPay", reference: "Mã đơn hàng", explain: "Bạn sẽ thanh toán trên trang của VNPay rồi quay lại đây. Đơn chỉ được xác nhận khi VNPay báo đã nhận tiền.",
    open: "Mở trang VNPay", loading: "Đang mở VNPay…", failed: "Chưa mở được VNPay. Hãy thử lại hoặc xem trạng thái đơn hàng. Không đặt lại đơn.", status: "Xem trạng thái đơn hàng",
    checking: "Đang kiểm tra đơn hàng…", again: "Mở lại VNPay", opened: "Bạn đã mở VNPay cho đơn này. Nếu đã thanh toán thì đừng trả lại: đơn được cập nhật sau khoảng một phút. Chỉ mở lại khi bạn chưa trả tiền.",
  },
  en: {
    above: (method: string, limit: string) => `${method} can take at most ${limit} per order, less than the total of this order.`,
    below: (method: string, limit: string) => `${method} needs an order of at least ${limit}, more than the total of this order.`,
    lines: (method: string) => `${method} cannot take an order with this many lines.`,
    useVnpay: "VNPay can take this order. Choose VNPay.", useCash: "You can pay cash for this order at a store. Contact the store to order.", useOther: "Choose another payment method or contact a store.",
    method: "Payment method", card: "International card", vnpay: "VNPay: domestic card, bank account or QR code", currency: "VNPay charges in Vietnamese đồng, so prices are shown in VND.",
    title: "Pay with VNPay", reference: "Order reference", explain: "You pay on VNPay's page and then come back here. The order is confirmed only when VNPay reports the payment.",
    open: "Open VNPay", loading: "Opening VNPay…", failed: "Could not open VNPay. Try again or view your order status. Do not place the order again.", status: "View order status",
    checking: "Checking your order…", again: "Open VNPay again", opened: "You already opened VNPay for this order. If you paid, do not pay again: the order updates in about a minute. Open it again only if you have not paid.",
  },
};

export function useVnpay(cardReady: boolean, locale: Locale, saved = false) {
  const [available, setAvailable] = useState(false);
  const [chosen, setChosen] = useState(saved);
  // One per method, so that two refused methods do not take turns.
  const [refusals, setRefusals] = useState<Refusal[]>([]);
  const refuse = (refusal?: Refusal) => setRefusals((all) => refusal ? [...all.filter((old) => old.payment_method !== refusal.payment_method), refusal] : []);
  // A card pays in USD on the English page, where another limit applies.
  useEffect(() => { setRefusals([]); }, [locale]);
  useEffect(() => {
    let active = true;
    let retry: number | undefined;
    const load = () => void shopRequest<{ vnpay?: boolean }>("/checkout/payment-methods").then((methods) => {
      if (active) setAvailable(methods.vnpay === true);
    }, () => { if (active) retry = window.setTimeout(load, 5000); });
    load();
    return () => { active = false; window.clearTimeout(retry); };
  }, []);
  const selected = available && (chosen || !cardReady);
  const refused = refusals.some((refusal) => (refusal.payment_method === "vnpay") === selected);
  return { available, cardReady, chosen, selected, refused, choose: setChosen, refusals, refuse };
}

export function PaymentChoice({ vnpay, locale, onChange }: { vnpay: ReturnType<typeof useVnpay>; locale: Locale; onChange: () => void }) {
  const text = messages[locale];
  const { refusals } = vnpay;
  const reasons = refusals.map((refusal) => <p key={refusal.payment_method} id={`${refusal.payment_method}-refusal`} role="alert">
    {(refusal.code === "charge_above_maximum" ? text.above : refusal.code === "charge_below_minimum" ? text.below : text.lines)(refusal.payment_method === "vnpay" ? "VNPay" : text.card, formatPrice(refusal.limit_minor, locale, refusal.currency))}
    {" "}{refusal.other_methods.includes("vnpay") ? text.useVnpay : refusal.other_methods.includes("cash_pickup") ? text.useCash : text.useOther}
  </p>);
  if (!vnpay.available) return <>{reasons}</>;
  // The refused method stays marked while the customer picks another one for the same order.
  const choose = (value: boolean) => { vnpay.choose(value); onChange(); refusals.forEach(vnpay.refuse); };
  const option = (value: boolean) => {
    const method = value ? "vnpay" : "card";
    const refused = refusals.some((refusal) => refusal.payment_method === method);
    return { type: "radio", name: "payment", checked: vnpay.selected === value, onChange: () => choose(value), disabled: refused, "aria-describedby": refused ? `${method}-refusal` : undefined };
  };
  return <fieldset className="checkout-fields"><legend>{text.method}</legend>
    {vnpay.cardReady && <label className="flex min-h-11 items-center gap-3"><input {...option(false)} />{text.card}</label>}
    <label className="flex min-h-11 items-center gap-3"><input {...option(true)} /><span className="min-w-0 flex-1">{text.vnpay}</span>
      <span className="shrink-0 rounded-md bg-white px-2 py-1"><img src="/brands/vnpay.svg" alt="" width={87} height={24} /></span></label>
    {reasons}
    {vnpay.selected && text.currency && <p>{text.currency}</p>}
  </fieldset>;
}

export function VnpayPayment({ orderId, locale }: { orderId: string; locale: Locale }) {
  const [state, setState] = useState<"checking" | "ready" | "opened" | "busy" | "failed">("checking");
  const heading = useRef<HTMLHeadingElement>(null);
  const navigate = useNavigate();
  const text = messages[locale];
  const orderPath = `/orders/${encodeURIComponent(orderId)}`;

  useEffect(() => { heading.current?.focus(); }, []);
  // After the browser's Back button the customer may have paid already, so ask first.
  useEffect(() => {
    let active = true;
    const check = () => {
      setState("checking");
      void shopRequest<{ state: string; payment_check?: string | null }>(orderPath).then((order) => {
        if (!active) return;
        if (order.state !== "pending" || order.payment_check === "review") void navigate(`${orderPath}/result`, { replace: true });
        else setState(order.payment_check === "opened" ? "opened" : "ready");
      }, () => { if (active) setState("failed"); });
    };
    const restore = (event: PageTransitionEvent) => { if (event.persisted) check(); };
    check();
    window.addEventListener("pageshow", restore);
    return () => { active = false; window.removeEventListener("pageshow", restore); };
  }, [orderPath, navigate]);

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
    <p>{testMode[locale]}</p>
    {state !== "ready" && <p role={state === "failed" ? "alert" : "status"}>{state === "failed" ? text.failed : state === "opened" ? text.opened : state === "busy" ? text.loading : text.checking}</p>}
    <Button disabled={state === "busy" || state === "checking"} onClick={() => void open()}>{state === "opened" ? text.again : text.open}</Button>
    <p><Link to={`${orderPath}/result`}>{text.status}</Link></p>
  </section>;
}
