import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { formatPrice, ShopApiError, shopRequest } from "./api";
import type { Cart, Currency, Locale } from "./api";
import { useCart } from "./cart";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { RewardRules, rewardNumber, WaitingPoints, type Wallet } from "./rewards";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { PaymentConfirmation } from "./payment-confirmation";
import type { CardConfirmation } from "./payment-confirmation";
import { PlacePicker } from "./place-picker";
import type { Province } from "./place-picker";
import { chargeRefusal, PaymentChoice, useVnpay, VnpayPayment } from "./vnpay";

interface Store { id: number; code: string; name_vi: string; name_en: string }
interface Slot { id: number; starts_at: string; available: number }
interface Offer {
  currency: Currency;
  fee_minor: number;
  discount_minor: number;
  reward_minor?: number;
  reward_earn_points?: number;
  total_minor: number;
  rate_stale: boolean;
  transfer_days: [number, number] | null;
  delivery_routes: { store_id: number; promised_on: string }[];
  allocations: { sku: string; store_id: number; quantity: number; unit_minor: number }[];
  services: { id: string; name: string; starts_at: string; ends_at: string; net_minor: number; no_show_fee_minor: number; no_show_refund_minor: number; fitted_return_terms: { revision: number; notice_vi: string; notice_en: string } | null }[];
}
interface Preview extends Offer { pickup_earliest_at: string | null; first_pickup_slot_id: number | null }
interface Quote extends Offer { quote_id: string; checkout_id: string; cart_revision: number; expires_at: string }
interface PayResult { order_id: string; state: string }

const messages = {
  vi: {
    vnpayPay: "Tiếp tục đến VNPay", vnpayUnavailable: "VNPay hiện chưa sẵn sàng. Đơn chưa được đặt. Hãy quay lại và chọn cách thanh toán khác.",
    linkedBikeUnavailable: "Xe đạp liên kết không còn khả dụng. Hãy xóa phụ tùng liên kết đó khỏi giỏ hàng rồi thử lại.",
    rewards: "Điểm thưởng", rewardPoints: "Điểm muốn dùng", rewardBalance: "Điểm đang có", rewardMost: "Đơn này dùng được tối đa", rewardFew: "Chưa đủ điểm hoặc tiền hàng để dùng điểm cho đơn này.", rewardOrCode: "Chỉ dùng được điểm hoặc mã giảm giá. Hãy để trống một trong hai.", rewardDiscount: "Giảm từ điểm thưởng", rewardEarn: "Điểm sẽ tích khi hoàn tất đơn", rewardError: "Không thể dùng số điểm này. Hãy xem số dư và điều kiện dùng điểm rồi thử lại.",
    checkout: "Thanh toán", steps: ["Liên hệ", "Nhận hàng", "Kiểm tra đơn"], cart: "Quay lại giỏ hàng", back: "Quay lại", next: "Tiếp tục", review: "Kiểm tra đơn", empty: "Giỏ hàng đang trống.",
    goodsOnly: "Mã giảm giá chỉ áp dụng cho sản phẩm, không áp dụng cho dịch vụ xưởng.", remainder: "Số tiền hoàn lại nếu vắng hẹn", minutes: (value: number) => `${value} phút`,
    workshopTerms: "Bạn có thể tự đổi lịch đến 24 giờ trước giờ hẹn; sau đó hãy nhờ xưởng hỗ trợ. Hủy trước giờ hẹn được hoàn toàn bộ tiền dịch vụ. Phí vắng hẹn là 30% số tiền dịch vụ đã trả và chỉ áp dụng khi nhân viên ghi nhận lý do từ 15 phút sau giờ hẹn.",
    refundTerms: "Tiền hoàn được xử lý sau khi xác nhận hủy hoặc ghi nhận vắng hẹn. Thời điểm tiền về thẻ tùy thuộc vào ngân hàng. Nếu xưởng có lỗi hoặc ghi nhận vắng hẹn nhầm, bạn được hoàn đủ tiền dịch vụ; khoản hoàn trước đó sẽ được trừ khỏi số tiền còn phải hoàn.",
    complaints: "Nếu có tranh chấp về phí vắng hẹn, hãy liên hệ xưởng đã đặt và cung cấp mã đơn hàng để yêu cầu xem xét.",
    name: "Họ và tên", email: "Email", phone: "Điện thoại", method: "Cách nhận hàng", pickup: "Nhận tại cửa hàng", delivery: "Giao hàng", choose: "Chọn một mục", store: "Cửa hàng", province: "Tỉnh hoặc thành phố", ward: "Phường, xã hoặc đặc khu", placeSearch: "Gõ để tìm", noPlace: "Không tìm thấy", address: "Số nhà, tên đường", promos: "Mã giảm giá (tối đa 3)", code: "Mã", slots: "Giờ nhận hàng", noSlots: "Chưa có giờ nhận hàng phù hợp. Hãy chọn cửa hàng khác hoặc giao hàng.",
    transfer: (minimum: number, maximum: number) => `Chuyển hàng trong ${minimum}–${maximum} ngày. Chọn giờ nhận sau khi cửa hàng báo hàng đã đến.`,
    loading: "Đang tải…", error: "Không thể hoàn tất yêu cầu. Hãy thử lại.", cartError: "Không thể tải giỏ hàng.", changed: "Giỏ hàng hoặc báo giá đã thay đổi. Hãy kiểm tra lại cách nhận hàng.", unavailable: "Lựa chọn này không còn hàng hoặc không còn chỗ. Hãy chọn lại.", rate: "Chưa có tỷ giá USD. Hãy chuyển sang Tiếng Việt · VND để tiếp tục.", stale: "Đang dùng tỷ giá gần nhất có sẵn.", deliveryError: "Không thể giao các sản phẩm này đến khu vực đã chọn. Hãy thử nhận tại cửa hàng.", discountError: "Không thể áp dụng các mã giảm giá đã nhập.", cardUnavailable: "Thanh toán bằng thẻ hiện chưa sẵn sàng. Đơn chưa được đặt và hàng chưa được giữ. Hãy thử lại sau.",
    discount: "Giảm giá", fee: "Phí giao hàng", total: "Tổng thanh toán", expiry: "Báo giá có hiệu lực đến", reserved: "Hàng và lịch được giữ trong 30 phút khi bắt đầu thanh toán. Nếu xác nhận đến muộn, đơn chỉ được giữ khi vẫn còn hàng và chỗ; nếu không, khoản thanh toán được hoàn lại toàn bộ.", pay: "Tiếp tục thanh toán bằng thẻ", free: "Đặt đơn không cần thanh toán", errors: "Hãy kiểm tra lại các thông tin đã nhập.", consent: "Tôi đã đọc và đồng ý với điều kiện trả hàng đối với phụ kiện đã lắp.", noShow: "Phí vắng hẹn", promised: "Dự kiến giao", workshopOnly: "Đơn này chỉ gồm dịch vụ xưởng.", kept: "Đơn hàng đã được xác nhận", pending: "Đơn hàng đang chờ xác nhận", reference: "Mã đơn hàng", unresolved: "Chưa xác nhận đã thanh toán. Không thanh toán lại cho cùng đơn hàng.",
  },
  en: {
    vnpayPay: "Continue to VNPay", vnpayUnavailable: "VNPay is not available right now. No order was placed. Go back and choose another payment method.",
    linkedBikeUnavailable: "The linked bike is no longer available. Remove the linked part from your cart and try again.",
    rewards: "Reward points", rewardPoints: "Points to use", rewardBalance: "Available points", rewardMost: "Most you can use on this order", rewardFew: "You do not have enough points, or enough goods in the cart, to use points on this order.", rewardOrCode: "Use either points or discount codes. Leave one of them empty.", rewardDiscount: "Points discount", rewardEarn: "Points you earn when the order is finished", rewardError: "These points cannot be used. Check your balance and the terms, then try again.",
    checkout: "Checkout", steps: ["Contact", "Fulfilment", "Review"], cart: "Back to cart", back: "Back", next: "Continue", review: "Review order", empty: "Your cart is empty.",
    goodsOnly: "Discount codes apply to goods only, not workshop services.", remainder: "No-show refund", minutes: (value: number) => `${value} min`,
    workshopTerms: "Move your booking online up to 24 hours before it starts. After that, ask the shop. Cancel before the start for a full service refund. The 30% no-show fee applies only if staff record a reason at least 15 minutes after the scheduled start.",
    refundTerms: "Refunds are processed after cancellation is confirmed or a no-show is recorded. When the credit reaches your card depends on your bank. If the shop is at fault or marked you absent in error, you are entitled to a full service refund, less any amount already refunded.",
    complaints: "To dispute a no-show fee, contact the shop you booked with and give your order reference so they can review it.",
    name: "Full name", email: "Email", phone: "Phone", method: "Fulfilment method", pickup: "Store pickup", delivery: "Delivery", choose: "Choose an option", store: "Store", province: "Province or city", ward: "Ward, commune or special zone", placeSearch: "Type to search", noPlace: "No match", address: "House number and street", promos: "Discount codes (up to 3)", code: "Code", slots: "Pickup time", noSlots: "No eligible pickup times. Choose another store or try delivery.",
    transfer: (minimum: number, maximum: number) => `Transfer takes ${minimum}–${maximum} days. Choose a pickup time once the store confirms arrival.`,
    loading: "Loading…", error: "Could not complete your request. Try again.", cartError: "Could not load your cart.", changed: "Your cart or quote changed. Review fulfilment again.", unavailable: "Stock or appointments are no longer available for this selection. Choose again.", rate: "USD pricing is unavailable. Switch to Tiếng Việt · VND to continue.", stale: "Using the last available exchange rate.", deliveryError: "These items cannot ship to the selected area. Try store pickup.", discountError: "The entered discount codes cannot be applied.", cardUnavailable: "Card payment is not available right now. No order was placed and nothing is held. Try again later.",
    discount: "Discount", fee: "Delivery fee", total: "Total", expiry: "Quote valid until", reserved: "Stock and appointments are held for 30 minutes when payment starts. A late confirmation keeps the order only if stock and appointments are still available; otherwise, the whole payment is refunded.", pay: "Continue to card payment", free: "Place order without payment", errors: "Check the details you entered.", consent: "I have read and agree to the fitted-accessory return terms.", noShow: "No-show fee", promised: "Estimated delivery", workshopOnly: "This order contains workshop services only.", kept: "Order confirmed", pending: "Order awaiting confirmation", reference: "Order reference", unresolved: "Payment is not confirmed. Do not repay the same order.",
  },
};

function timestamp(value: string, locale: Locale) {
  return new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
}

export function CheckoutPage({ locale, dark, confirmation }: { locale: Locale; dark: boolean; confirmation?: CardConfirmation }) {
  const [params] = useSearchParams();
  const orderId = params.get("payment");
  if (orderId && params.get("method") === "vnpay") return <VnpayPayment key={orderId} orderId={orderId} locale={locale} />;
  if (orderId) return <PaymentConfirmation key={orderId} orderId={orderId} locale={locale} dark={dark} confirmation={confirmation} />;
  return <CheckoutForm locale={locale} cardReady={!!confirmation} />;
}

function CheckoutForm({ locale, cardReady }: { locale: Locale; cardReady: boolean }) {
  const navigate = useNavigate();
  const { cart: liveCart, refresh, notice } = useCart();
  const vnpay = useVnpay(cardReady, locale);
  const paymentMethod = vnpay.selected ? { payment_method: "vnpay" } : {};
  const paymentPath = (id: string, byVnpay: boolean) => `/checkout?payment=${id}${byVnpay ? "&method=vnpay" : ""}`;
  const [step, setStep] = useState(0);
  const [contact, setContact] = useState({ name: "", email: "", phone: "" });
  const [method, setMethod] = useState<"pickup" | "delivery">("pickup");
  const [stores, setStores] = useState<Store[]>([]);
  const [provinces, setProvinces] = useState<Province[]>([]);
  const [store, setStore] = useState("");
  const [province, setProvince] = useState<Province | null>(null);
  const [ward, setWard] = useState<string | null>(null);
  const [address, setAddress] = useState("");
  const [codes, setCodes] = useState(["", "", ""]);
  const [wallet, setWallet] = useState<Wallet>();
  const [rewardPoints, setRewardPoints] = useState("");
  const [slots, setSlots] = useState<Slot[]>([]);
  const [slot, setSlot] = useState("");
  const [preview, setPreview] = useState<Preview>();
  const [quote, setQuote] = useState<Quote & { cart: Cart }>();
  const cart = quote?.cart ?? liveCart;
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [error, setError] = useState<keyof Pick<typeof messages.en, "error" | "changed" | "unavailable" | "linkedBikeUnavailable" | "rate" | "deliveryError" | "discountError" | "rewardError" | "cardUnavailable" | "vnpayUnavailable" | "errors">>();
  const requestKey = useRef<string | undefined>(undefined);
  const pending = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const text = messages[locale];
  const rewardTerms = wallet?.terms;

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    let active = true;
    void shopRequest<Wallet>("/me/rewards").then((result) => {
      if (active) setWallet(result);
    }, () => undefined);
    return () => { active = false; };
  }, []);
  useEffect(() => { if (step > 0) heading.current?.focus(); }, [step]);
  useEffect(() => {
    let active = true;
    void Promise.all([shopRequest<Store[]>("/stores"), shopRequest<{ locality: string }[]>("/zones"), import("./provinces.json")]).then(([locations, zones, places]) => {
      if (!active) return;
      setStores(locations);
      const served = new Set(zones.map((zone) => zone.locality));
      setProvinces(places.default.filter((place) => served.has(place.code)));
    }, () => { if (active) setLoadFailed(true); });
    return () => { active = false; };
  }, []);

  function clearOffer() {
    vnpay.refuse(undefined);
    setPreview(undefined);
    setQuote(undefined);
    setSlot("");
    setSlots([]);
    setError(undefined);
    setConsent(false);
  }

  function reviewContact(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = { name: contact.name.trim(), email: contact.email.trim(), phone: contact.phone.trim() };
    if (!trimmed.name || !trimmed.phone || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed.email)) {
      setError("errors");
      return;
    }
    setContact(trimmed);
    setError(undefined);
    setStep(1);
  }

  function showError(caught: unknown) {
    if (!(caught instanceof ShopApiError)) return setError("error");
    const code = caught.code ?? "";
    const refusal = chargeRefusal(caught);
    if (refusal) {
      clearOffer();
      requestKey.current = undefined;
      setStep(1);
      return vnpay.refuse(refusal);
    }
    if (code === "payment_unresolved" && caught.order) {
      const destination = caught.order.state === "pending" ? paymentPath(caught.order.id, caught.order.payment_method === "vnpay") : `/orders/${caught.order.id}/result`;
      void navigate(destination, { replace: true });
    } else if (code === "checkout_kept" || code === "cart_changed" || code === "quote_expired" || code === "quote_changed" || code === "slot_unavailable" || code === "workshop_unavailable") {
      clearOffer();
      requestKey.current = undefined;
      setStep(1);
      void refresh();
      setError("changed");
    } else if (code === "payment_unavailable") {
      requestKey.current = undefined;
      setError("cardUnavailable");
    } else if (code === "vnpay_disabled") {
      requestKey.current = undefined;
      setError("vnpayUnavailable");
    } else if (code.includes("reward")) {
      clearOffer();
      setStep(1);
      setRewardPoints("");
      setError("rewardError");
      void shopRequest<Wallet>("/me/rewards").then(setWallet, () => setWallet(undefined));
    } else if (code === "bike_not_found" || code === "bike_unavailable") setError("linkedBikeUnavailable");
    else if (code.includes("rate")) setError("rate");
    else if (code.includes("shipping") || code.includes("delivery") || code.includes("weight")) setError("deliveryError");
    else if (code.includes("discount")) setError("discountError");
    else if (caught.status === 409) setError("unavailable");
    else if (caught.status === 422) setError("errors");
    else setError("error");
  }

  async function project(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!cart || pending.current) return;
    pending.current = true;
    setBusy(true);
    setError(undefined);
    const physical = cart.lines.length > 0;
    const base = {
      checkout_id: cart.checkout_id, revision: cart.revision, locale, ...paymentMethod, discount_codes: codes.map((code) => code.trim()).filter(Boolean),
      ...(physical && rewardTerms && Number(rewardPoints) > 0 ? { reward_points: Number(rewardPoints) } : {}),
      ...(physical && method === "pickup" ? { pickup_store_id: Number(store) } : {}),
      ...(physical && method === "delivery" ? { delivery_locality: province?.code, delivery_address: fullAddress } : {}),
    };
    try {
      if (physical && method === "pickup" && !preview) {
        const offer = await shopRequest<Preview>("/quotes/preview", "POST", base);
        if (!offer.transfer_days) {
          const allSlots = await shopRequest<Slot[]>(`/pickup-slots?store_id=${Number(store)}`);
          setSlots(offer.pickup_earliest_at ? allSlots.filter((item) => item.available > 0 && Date.parse(item.starts_at) >= Date.parse(offer.pickup_earliest_at!)) : []);
          setPreview(offer);
          return;
        }
      }
      const frozen = await shopRequest<Quote>("/quotes", "POST", { ...base, ...(slot ? { pickup_slot_id: Number(slot) } : {}) });
      setQuote({ ...frozen, cart });
      setConsent(false);
      requestKey.current = undefined;
      setStep(2);
    } catch (caught) {
      showError(caught);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function pay(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!quote || pending.current || (terms && !consent) || currencyChanged || cardMissing) return;
    pending.current = true;
    setBusy(true);
    setError(undefined);
    requestKey.current ??= crypto.randomUUID();
    try {
      const placed = await shopRequest<PayResult>("/orders", "POST", {
        checkout_id: quote.checkout_id, revision: quote.cart_revision, quote_id: quote.quote_id,
        ...paymentMethod, name: contact.name.trim(), email: contact.email.trim(), phone: contact.phone.trim(),
        ...(terms ? { fitted_return_terms_revision: terms.revision } : {}),
      }, { "Idempotency-Key": requestKey.current });
      const destination = placed.state === "pending" && quote.total_minor > 0 ? paymentPath(placed.order_id, vnpay.selected) : `/orders/${placed.order_id}/result`;
      void navigate(destination, { replace: true });
    } catch (caught) {
      if (caught instanceof ShopApiError && caught.status === 422) {
        requestKey.current = undefined;
        clearOffer();
        setStep(0);
        setError("errors");
      } else {
        showError(caught);
      }
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  const goodsVnd = cart?.lines.reduce((sum, line) => sum + line.quantity * (line.unit_vnd ?? 0), 0) ?? 0;
  // A hint only: the server checks every limit again.
  const usablePoints = rewardTerms ? Math.min(wallet?.balance ?? 0, Math.floor(Math.min(Math.floor(goodsVnd * rewardTerms.max_percent / 100), rewardTerms.max_vnd) / rewardTerms.redeem_vnd)) : 0;
  const hasCode = codes.some((code) => code.trim());
  const terms = quote?.services.find((service) => service.fitted_return_terms)?.fitted_return_terms;
  const currencyChanged = !!quote && quote.currency !== (locale === "vi" || vnpay.selected ? "VND" : "USD") && !requestKey.current;
  const cardMissing = !!quote && quote.total_minor > 0 && !cardReady && !vnpay.selected;
  const storeName = (id: number) => {
    const location = stores.find((item) => item.id === id);
    return location ? location[locale === "vi" ? "name_vi" : "name_en"] : String(id);
  };
  const provinceName = (place: Province) => place[locale === "vi" ? "name_vi" : "name_en"];
  // Couriers read the Vietnamese names, whatever the page language.
  const fullAddress = [address.trim(), ward, province?.name_vi].join(", ");
  const money = (amount: number) => formatPrice(amount, locale, quote?.currency ?? "VND");
  return <section className="checkout-page">
    {!requestKey.current && <Link to="/cart">← {text.cart}</Link>}
    <h1>{text.checkout}</h1>
    <ol className="toolbar checkout-steps">{text.steps.map((label, index) => <li key={label} aria-current={index === step ? "step" : undefined}>{index + 1}. {label}</li>)}</ol>
    <h2 tabIndex={-1} ref={heading}>{text.steps[step]}</h2>
    {error && <p role="alert">{text[error]}</p>}
    {!cart ? <p role="status">{notice ? text.cartError : text.loading}</p> : !cart.lines.length && !cart.services.length ? <p>{text.empty}</p> : <>
      {step === 0 && <form className="checkout-fields" noValidate onSubmit={reviewContact}>
        {(["name", "email", "phone"] as const).map((field) => <label key={field}>{text[field]}<Input required type={field === "email" ? "email" : field === "phone" ? "tel" : "text"} autoComplete={field === "phone" ? "tel" : field}
          maxLength={{ name: 150, email: 254, phone: 40 }[field]} value={contact[field]} onChange={(event) => setContact({ ...contact, [field]: event.target.value })} /></label>)}
        <Button type="submit">{text.next}</Button>
      </form>}
      {step === 1 && <form className="checkout-fields" onSubmit={(event) => void project(event)}>
        <fieldset disabled={busy || loadFailed} className="checkout-fields">
          {!!cart.lines.length ? <>
            <label>{text.method}<NativeSelect value={method} onChange={(event) => { setMethod(event.target.value === "delivery" ? "delivery" : "pickup"); clearOffer(); }}>
              <NativeSelectOption value="pickup">{text.pickup}</NativeSelectOption>
              <NativeSelectOption value="delivery">{text.delivery}</NativeSelectOption>
            </NativeSelect></label>
            {method === "pickup" ? <>
              <label>{text.store}<NativeSelect required value={store} onChange={(event) => { setStore(event.target.value); clearOffer(); }}>
                <NativeSelectOption value="">{text.choose}</NativeSelectOption>
                {stores.map((location) => <NativeSelectOption key={location.id} value={location.id}>{storeName(location.id)}</NativeSelectOption>)}
              </NativeSelect></label>
              {preview && (slots.length ? <label>{text.slots}<NativeSelect required value={slot} onChange={(event) => setSlot(event.target.value)}>
                <NativeSelectOption value="">{text.choose}</NativeSelectOption>
                {slots.map((item) => <NativeSelectOption key={item.id} value={item.id}>{timestamp(item.starts_at, locale)}</NativeSelectOption>)}
              </NativeSelect></label> : <p role="status">{text.noSlots}</p>)}
            </> : <>
              <PlacePicker key={locale} label={text.province} placeholder={text.placeSearch} empty={text.noPlace} field="province" places={provinces} name={provinceName}
                value={province} onChange={(place) => { setProvince(place); setWard(null); clearOffer(); }} />
              {province && <PlacePicker key={province.code} label={text.ward} placeholder={text.placeSearch} empty={text.noPlace} field="ward" places={province.wards} name={String}
                value={ward} onChange={(place) => { setWard(place); clearOffer(); }} />}
              <label>{text.address}<Input required autoComplete="street-address" maxLength={400} value={address} onChange={(event) => { setAddress(event.target.value); clearOffer(); }} /></label>
            </>}
          </> : <p>{text.workshopOnly}</p>}
          <p>{text.goodsOnly}</p>
          {!!cart.lines.length && <fieldset className="checkout-fields"><legend>{text.promos}</legend>
            {codes.map((code, index) => <label key={index}>{text.code} {index + 1}<Input maxLength={80} disabled={!!rewardPoints} value={code} onChange={(event) => {
              setCodes(codes.map((value, codeIndex) => index === codeIndex ? event.target.value : value)); clearOffer();
            }} /></label>)}
          </fieldset>}
          {!!cart.lines.length && wallet && rewardTerms && <fieldset className="checkout-fields"><legend>{text.rewards}</legend>
            <p>{text.rewardBalance}: {rewardNumber(wallet.balance, locale)}</p>
            <WaitingPoints wallet={wallet} locale={locale} />
            <RewardRules terms={rewardTerms} locale={locale} />
            {usablePoints < rewardTerms.min_points ? <p>{text.rewardFew}</p> : <>
              <p>{text.rewardMost}: {rewardNumber(usablePoints, locale)}</p>
              <label>{text.rewardPoints}<Input type="number" inputMode="numeric" min={rewardTerms.min_points} max={usablePoints} disabled={hasCode} value={rewardPoints} onChange={(event) => { setRewardPoints(event.target.value); clearOffer(); }} /></label>
              {(hasCode || !!rewardPoints) && <p>{text.rewardOrCode}</p>}
            </>}
          </fieldset>}
          <PaymentChoice vnpay={vnpay} locale={locale} onChange={clearOffer} />
          <div className="toolbar"><Button type="button" variant="outline" onClick={() => setStep(0)}>{text.back}</Button>
            <Button type="submit" disabled={(!!cart.lines.length && method === "pickup" && (stores.length === 0 || (!!preview && !slots.length)))}>{text.review}</Button></div>
        </fieldset>
        {loadFailed && <p role="alert">{text.error}</p>}
      </form>}
      {step === 2 && quote && <form className="checkout-fields" onSubmit={(event) => void pay(event)}>
        <p>{contact.name} · {contact.email} · {contact.phone}</p>
        {cart.lines.length > 0 && <p>{method === "pickup" ? `${text.pickup} · ${storeName(Number(store))}${slot ? ` · ${timestamp(slots.find((item) => item.id === Number(slot))!.starts_at, locale)}` : ""}` : `${text.delivery} · ${fullAddress}`}</p>}
        {quote.transfer_days && <p>{text.transfer(...quote.transfer_days)}</p>}
        {quote.delivery_routes.map((route) => <p key={route.store_id}>{text.promised} · {storeName(route.store_id)} · <time dateTime={route.promised_on}>{route.promised_on}</time></p>)}
        <ul className="cart-lines">{quote.allocations.map((line) => {
          const item = cart.lines.find((candidate) => candidate.sku === line.sku);
          return <li key={`${line.sku}:${line.store_id}`}>{(locale === "vi" ? item?.name_vi : item?.name_en) ?? line.sku} · {line.quantity} × {money(line.unit_minor)}</li>;
        })}{quote.services.map((service) => <li key={service.id}>{service.name} · {timestamp(service.starts_at, locale)} · {text.minutes((Date.parse(service.ends_at) - Date.parse(service.starts_at)) / 60_000)} · {money(service.net_minor)}<small> · {text.noShow}: {money(service.no_show_fee_minor)} · {text.remainder}: {money(service.no_show_refund_minor)}</small></li>)}</ul>
        {quote.services.length > 0 && <><p>{text.workshopTerms}</p><p>{text.refundTerms}</p><p>{text.complaints}</p><p>{text.goodsOnly}</p></>}
        <dl className="checkout-totals"><dt>{text.fee}</dt><dd>{money(quote.fee_minor)}</dd><dt>{text.discount}</dt><dd>{money(quote.discount_minor)}</dd>{!!quote.reward_minor && <><dt>{text.rewardDiscount}</dt><dd>{money(quote.reward_minor)}</dd></>}<dt><strong>{text.total}</strong></dt><dd><strong>{money(quote.total_minor)}</strong></dd>{!!quote.reward_earn_points && <><dt>{text.rewardEarn}</dt><dd>{rewardNumber(quote.reward_earn_points, locale)}</dd></>}</dl>
        {quote.rate_stale && <p>{text.stale}</p>}
        {currencyChanged && <p role="alert">{text.changed}</p>}
        <p>{text.expiry}: <time dateTime={quote.expires_at}>{timestamp(quote.expires_at, locale)}</time></p>
        {terms && <><p>{locale === "vi" ? terms.notice_vi : terms.notice_en}</p><label><input type="checkbox" required disabled={busy || !!requestKey.current} checked={consent} onChange={(event) => setConsent(event.target.checked)} />{text.consent}</label></>}
        {cardMissing ? <p role="alert">{text.cardUnavailable}</p> : quote.total_minor > 0 && <p>{text.reserved}</p>}
        <div className="toolbar"><Button type="button" variant="outline" disabled={busy || !!requestKey.current} onClick={() => { clearOffer(); setStep(1); }}>{text.back}</Button>
          <Button type="submit" disabled={busy || currencyChanged || cardMissing || (!!terms && !consent)}>{quote.total_minor === 0 ? text.free : vnpay.selected ? text.vnpayPay : text.pay}</Button></div>
      </form>}
    </>}
    {busy && <p role="status">{text.loading}</p>}
  </section>;
}
