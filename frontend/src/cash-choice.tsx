import { useEffect, useState } from "react";
import { formatPrice, ShopApiError, shopRequest } from "./api";
import type { Locale } from "./api";
import { SignIn, type PaymentMethods } from "./sign-in-to-buy";

export type CashMethod = "cash_pickup" | "cash_delivery";
/** Undefined stands for a card. */
export type PayMethod = CashMethod | "bank_transfer";

const reasons = {
  cash_disabled: { vi: "Hiện cửa hàng chỉ nhận trả bằng thẻ.", en: "The shop takes card payment only at the moment." },
  cash_sign_in_required: { vi: "Hãy đăng nhập nếu bạn muốn trả tiền khi nhận hàng.", en: "Sign in if you want to pay when you receive the order." },
  cash_email_unverified: { vi: "Muốn trả tiền khi nhận hàng, bạn cần xác nhận email của tài khoản trước.", en: "To pay when you receive the order, first confirm the email address of your account." },
  cash_order_limit: { vi: "Bạn đang có 3 đơn chưa trả đủ tiền. Hãy nhận và trả đủ tiền một đơn trước khi đặt thêm đơn trả khi nhận.", en: "You already have 3 orders that are not fully paid. Receive and pay for one before you place another order to pay on receipt." },
  cash_phone_limit: { vi: "Số điện thoại này đang có 3 đơn chưa trả đủ tiền. Hãy chọn trả bằng thẻ, hoặc nhận và trả đủ tiền một đơn trước.", en: "This phone number already has 3 orders that are not fully paid. Choose to pay by card, or receive and pay for one of them first." },
  cash_item_limit: { vi: "Khi trả tiền mặt, bạn được mua tối đa 2 cái cho mỗi cỡ hoặc màu của một sản phẩm, tính cả các đơn chưa trả đủ tiền. Muốn mua nhiều hơn, hãy trả bằng thẻ.", en: "With cash you can buy at most 2 of one size or colour of a product, counting your orders that are not fully paid. To buy more, pay online by card." },
  deposit_order_limit: { vi: "Bạn đang có 3 đơn chưa trả đủ tiền. Hãy nhận và trả đủ tiền một đơn, hoặc hủy một đơn, trước khi đặt cọc đơn mới.", en: "You already have 3 orders that are not fully paid. Receive and pay for one, or cancel one, before you pay a deposit on a new order." },
  deposit_phone_limit: { vi: "Số điện thoại này đang có 3 đơn chưa trả đủ tiền. Hãy nhận và trả đủ tiền một đơn, hoặc hủy một đơn, trước khi đặt cọc đơn mới.", en: "This phone number already has 3 orders that are not fully paid. Receive and pay for one, or cancel one, before you pay a deposit on a new order." },
  deposit_item_limit: { vi: "Khi đặt cọc, bạn được mua tối đa 2 cái cho mỗi cỡ hoặc màu của một sản phẩm, tính cả các đơn chưa trả đủ tiền. Muốn mua nhiều hơn, hãy nhắn nhân viên ở trang Hỗ trợ.", en: "With a deposit you can buy at most 2 of one size or colour of a product, counting your orders that are not fully paid. To buy more, message staff on the Support page." },
  nothing_to_collect: { vi: "Đơn này không có khoản nào phải trả khi nhận hàng.", en: "This order has nothing to pay on receipt." },
  services: { vi: "Đơn có dịch vụ xưởng phải trả bằng thẻ.", en: "An order with a workshop service must be paid by card." },
  transfer: { vi: "Hàng phải chuyển từ cửa hàng khác tới nên đơn này phải trả bằng thẻ.", en: "The items come from another store, so this order must be paid by card." },
  delivery_goods: { vi: "Khi giao tận nơi, chỉ đơn gồm toàn phụ kiện mới được trả khi nhận. Bạn vẫn có thể trả tại quầy nếu chọn nhận ở cửa hàng.", en: "For delivery, only orders of accessories alone can be paid on receipt. You can still pay at the counter if you choose store pickup." },
  delivery_total: { vi: "Khi giao tận nơi, chỉ đơn dưới 1.000.000 ₫ mới được trả khi nhận.", en: "For delivery, only orders under ₫1,000,000 can be paid on receipt." },
  delivery_split: { vi: "Hàng được giao từ nhiều cửa hàng nên đơn này phải trả bằng thẻ.", en: "The items ship from more than one store, so this order must be paid by card." },
  card_off: { vi: "Cửa hàng hiện chưa nhận thẻ. Đơn chưa được đặt và hàng chưa được giữ.", en: "The shop does not take cards at the moment. No order was placed and nothing is held." },
  unknown: { vi: "Hiện đơn này chưa thể trả khi nhận hàng.", en: "This order cannot be paid on receipt right now." },
};

export const cashReason = (key: string, locale: Locale) => (reasons[key as keyof typeof reasons] ?? reasons.unknown)[locale];
export const cashErrorKey = (caught: unknown) => caught instanceof ShopApiError ? caught.reason ?? caught.code ?? "unknown" : "unknown";

/** Names the ways to pay online that the shop takes now. */
const online = (sentence: string, card: boolean) => card
  ? sentence.replace("bằng thẻ", "bằng thẻ hoặc chuyển khoản").replace("by card", "by card or bank transfer").replace("card payment only", "card payment and bank transfer only")
  : sentence.replace("bằng thẻ", "bằng chuyển khoản").replace("by card", "by bank transfer").replace("card payment only", "bank transfer only");

/** Card, bank transfer or cash on receipt. The server decides which of them this order can use; its reason is shown when cash cannot. */
export function CashChoice({ locale, method, body, chosen, busy, onChoose, onCardOff, onDiscountRefused }: {
  locale: Locale; method?: CashMethod; body: object; chosen?: PayMethod | null; busy: boolean; onChoose: (method?: PayMethod) => void; onCardOff: () => void; onDiscountRefused: (error: ShopApiError) => void;
}) {
  const [answer, setAnswer] = useState<{ total?: number; reason?: string; bank?: number }>();
  const [card, setCard] = useState(true);
  useEffect(() => {
    let active = true;
    void (async () => {
      const shop = await shopRequest<PaymentMethods>("/checkout/payment-methods");
      if (active && shop.card === false) { setCard(false); onCardOff(); }
      const total = async (payment: PayMethod) => {
        try {
          return (await shopRequest<{ total_minor: number }>("/quotes/preview", "POST", { ...body, payment_method: payment })).total_minor;
        } catch (caught) {
          if (active && caught instanceof ShopApiError && caught.code === "discount_unavailable") onDiscountRefused(caught);
          throw caught;
        }
      };
      const bank = shop.bank_transfer ? await total("bank_transfer").catch(() => undefined) : undefined;
      if (!method) return { bank };
      if (!shop.cash_methods.includes(method)) return { bank, reason: "cash_disabled" };
      if (shop.cash_sign_in_required) return { bank, reason: "cash_sign_in_required" };
      return total(method).then((cash) => ({ bank, total: cash }), (caught: unknown) => ({ bank, reason: cashErrorKey(caught) }));
    })().catch((caught: unknown) => ({ reason: method && cashErrorKey(caught) })).then((result) => { if (active) setAnswer(result); });
    return () => { active = false; };
    // Asked once per offer: the parent gives a new key when the offer changes.
  }, []);
  if (!answer) return null;
  const vi = locale === "vi";
  const amount = answer.total !== undefined && formatPrice(answer.total, locale, "VND");
  const cash = method === "cash_pickup" ? vi ? "Trả tiền mặt tại quầy khi nhận hàng" : "Pay cash at the counter when you collect" : vi ? "Trả tiền mặt cho người giao khi nhận hàng" : "Pay cash to the courier on delivery";
  const bank = answer.bank !== undefined && formatPrice(answer.bank, locale, "VND");
  const byCash = !!chosen && chosen !== "bank_transfer";
  const choose = (payment?: PayMethod) => { if (!busy) onChoose(payment); };
  return <>
    {(amount || bank || chosen) && <fieldset className="checkout-fields" aria-disabled={busy}>
      <legend>{vi ? "Cách trả tiền" : "How to pay"}</legend>
      {card && <label><input type="radio" name="pay-method" checked={!chosen} onChange={() => choose()} />{vi ? "Trả bằng thẻ ngay bây giờ" : "Pay by card now"}</label>}
      {(bank || chosen === "bank_transfer") && <label><input type="radio" name="pay-method" checked={chosen === "bank_transfer"} onChange={() => choose("bank_transfer")} /><span>{vi ? "Chuyển khoản bằng mã VietQR (chế độ thử)" : "Bank transfer with a VietQR code (test mode)"}{bank && <> · <strong>{bank}</strong></>}</span></label>}
      {method && (amount || byCash) && <label><input type="radio" name="pay-method" checked={byCash} onChange={() => choose(method)} /><span>{cash}{amount && <> · <strong>{amount}</strong></>}</span></label>}
    </fieldset>}
    {answer.reason && <p>{bank ? online(cashReason(answer.reason, locale), card) : cashReason(answer.reason, locale)}{answer.reason === "cash_sign_in_required" && <> <SignIn locale={locale} /></>}</p>}
  </>;
}
