import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";
import { playShopSound } from "./shop-sound";
import { formatPrice, getCart, rewardNumber, ShopApiError, shopRequest } from "./api";
import type { Cart, CartLine, Currency, Locale } from "./api";
import { CashChoice, cashErrorKey, cashReason, type PayMethod } from "./cash-choice";
import { cashNeedsSignIn, SignIn, usePaymentMethods } from "./sign-in-to-buy";
import { aboveCardLimit, cartProblems, depositInstead, MisfitNote, PickupOnly, pickupOnlyNames, staffCart, useCart, useMisfits } from "./cart";
import { isOnePhone } from "./one-phone";
import { clearDraft, readDraft, savedDraft, writeDraft } from "./checkout-draft";
import { DeliveryRange, type Estimate } from "./delivery-range";
import { formatSavedAddress, mergeServedProvinces, type SavedAddress, type ServedZone } from "./saved-addresses";
import { Button } from "./components/ui/button";
import { FieldError } from "./components/ui/field";
import { Input } from "./components/ui/input";
import { RewardRules, WaitingPoints, type Wallet } from "./rewards";
import { handoverNote, type TradeIn } from "./trade-in-note";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { CheckoutPolicies, PendingCheckout, PaymentConfirmation } from "./payment-confirmation";
import { testMode } from "./order-payment";
import { cardConfirmation as confirmation } from "./card-confirmation";
import { PlacePicker } from "./place-picker";
import { StepList } from "./step-list";
import { optionText } from "./variant-choices";
import type { Province } from "./place-picker";
import { day } from "./warranty";
import { ErrorState, PageHeader } from "./states";
import "./checkout.css";

interface Store { id: number; code: string; name_vi: string; name_en: string }
interface Slot { id: number; starts_at: string; ends_at: string; available: number }
interface Offer {
  checkout_id: string;
  cart_revision: number;
  currency: Currency;
  fee_minor: number;
  discount_minor: number;
  discounts?: { code: string }[];
  reward_minor?: number;
  reward_earn_points?: number;
  trade_in_minor?: number;
  deposit_minor?: number;
  total_minor: number;
  server_time: string;
  payment_method?: PayMethod | null;
  reward_points?: number;
  trade_in_id?: string | null;
  rate_stale: boolean;
  transfer_days: [number, number] | null;
  delivery_routes: { store_id: number; promised_on: string }[];
  /** Missing from a quote older than this page, like the offer. */
  delivery_estimates?: (Estimate & { store_id: number })[];
  point_offer?: { points: number } | null;
  allocations: { sku: string; store_id: number; quantity: number; unit_minor: number }[];
  services: { id: string; name: string; starts_at: string; ends_at: string; net_minor: number; no_show_fee_minor: number; no_show_refund_minor: number; fitted_return_terms: { revision: number; notice_vi: string; notice_en: string } | null }[];
}
interface Preview extends Offer { pickup_earliest_at: string | null; first_pickup_slot_id: number | null }
interface Quote extends Offer { quote_id: string; expires_at: string }
interface PayResult { order_id: string; state: string }
interface PayRequest { checkout_id: string; revision: number; quote_id: string; name: string; email: string; phone: string; payment_method?: PayMethod; fitted_return_terms_revision?: number }

const orderPath = ({ id, state }: { id: string; state: string }) => state === "pending" ? `/checkout?payment=${id}` : `/orders/${id}/result`;

const embeddedText = {
  vi: { loading: "Đang tải đơn hàng…", failed: "Không tải được trang thanh toán.", uncertain: "Chưa xác nhận thanh toán. Đừng thanh toán lại.", check: "Kiểm tra đơn hàng" },
  en: { loading: "Loading order…", failed: "Couldn’t load checkout.", uncertain: "Payment unconfirmed. Don’t pay again.", check: "Check order" },
};

/** Kept for a reload of this tab. Never a card value, a payment session, an access token or the key of a payment attempt. */
interface Draft {
  contact: { name: string; email: string; phone: string };
  ready: boolean;
  method: "pickup" | "delivery";
  store: string;
  province: string;
  ward: string | null;
  address: string;
  codes: string[];
  points?: string;
  tradeIn?: string;
  slots: Slot[];
  slot: string;
  preview?: Preview;
  quote?: Quote & { cart: Cart };
  submitted?: PayRequest;
}

function matchingChoices(quote: NonNullable<Draft["quote"]>, draft: Draft) {
  const codes = (values: string[]) => values.map((code) => code.trim().normalize("NFKC").toUpperCase()).sort().join(",");
  const goods = !!quote.cart.lines.length;
  return (quote.reward_points ?? 0) === (goods ? Number(draft.points || 0) : 0)
    && codes(quote.discounts?.map(({ code }) => code) ?? []) === codes(goods ? draft.codes ?? [] : [])
    && (quote.trade_in_id ?? "") === (goods && draft.method === "pickup" ? draft.tradeIn ?? "" : "");
}

const contactFields = ["name", "email", "phone"] as const;
// The request field that the server names in a 422, and the input it belongs to.
const serverFields = { name: "name", email: "email", phone: "phone", pickup_store_id: "store", pickup_slot_id: "slot", delivery_locality: "province", delivery_address: "address", discount_codes: "code", reward_points: "points", trade_in_id: "tradeIn" } as const;
type Field = (typeof serverFields)[keyof typeof serverFields] | "ward";

const wrongContact = (contact: Draft["contact"]) => contactFields.filter((field) =>
  field === "email" ? !/^[^\s@]+@[^\s@]+[.\u3002\uff0e\uff61][^\s@]+$/.test(contact.email.trim())
    : field === "phone" ? !isOnePhone(contact.phone) : !contact[field].trim());

const messages = {
  vi: {
    aboveDeposit: "Tổng thanh toán quá lớn, kể cả khi đặt cọc 10%. Hãy tách thành nhiều đơn nhỏ hơn hoặc nhắn nhân viên ở trang Hỗ trợ.", aboveMaximum: "Tổng thanh toán vượt quá mức tối đa của một lần thanh toán bằng thẻ", belowMinimum: "Tổng thanh toán thấp hơn mức tối thiểu của một lần thanh toán bằng thẻ", tooManyLines: "Số dòng sản phẩm, dịch vụ và phí trong đơn vượt quá mức tối đa của một lần thanh toán bằng thẻ",
    workshopGoods: "Sản phẩm lắp tại xưởng phải có sẵn tại cửa hàng đã đặt lịch, và được nhận tại đó hoặc giao từ đó. Hãy đổi cách nhận hàng hoặc xóa lịch xưởng khỏi giỏ hàng.", serviceGone: "Lịch xưởng trong giỏ hàng không còn hiệu lực. Hãy xóa lịch đó khỏi giỏ hàng rồi thử lại.",
    linkedBikeUnavailable: "Xe đạp liên kết không còn khả dụng. Hãy xóa phụ tùng liên kết đó khỏi giỏ hàng rồi thử lại.",
    fullStreetAddress: "Số nhà, tên đường và phường, xã hoặc đặc khu",
    savedAddresses: "Sổ địa chỉ đã lưu", chooseAddress: "Chọn từ sổ địa chỉ", defaultSuffix: "Mặc định", useAddress: "Dùng địa chỉ này", manageAddresses: "Quản lý sổ địa chỉ", addressApplied: "Đã điền thông tin từ sổ địa chỉ. Hãy kiểm tra lại trước khi tiếp tục.", addressNotServed: "Chúng tôi không còn giao tới khu vực của địa chỉ này. Hãy chọn địa chỉ khác.",
    rewards: "Điểm thưởng", rewardPoints: "Điểm muốn dùng", rewardBalance: "Điểm đang có", rewardMost: "Đơn này dùng được tối đa", rewardFew: "Chưa đủ điểm hoặc tiền hàng để dùng điểm cho đơn này.", rewardOrCode: "Chỉ dùng được điểm hoặc mã giảm giá. Hãy để trống một trong hai.", rewardDiscount: "Giảm từ điểm thưởng", rewardEarn: "Điểm sẽ tích khi hoàn tất đơn", rewardError: "Không thể dùng số điểm này. Hãy xem số dư và điều kiện dùng điểm rồi thử lại.", tradeIn: "Khoản thu cũ", tradeInNone: "Không dùng", tradeInOnly: "Khoản thu cũ chỉ trừ vào giá xe đạp và không dùng chung với mã giảm giá hay điểm thưởng.", tradeInReturn: "Khoản thu cũ được chia cho các xe trong đơn. Nếu bạn trả lại một xe, bạn được hoàn số tiền đã trả cho xe đó, không gồm phần thu cũ, và khoản thu cũ vẫn tính là đã dùng. Khoản thu cũ chỉ dùng lại được khi bạn không giữ xe nào của đơn này.", tradeInPickup: "Khoản thu cũ chỉ dùng cho đơn nhận tại cửa hàng, vì nhân viên phải kiểm tra xe cũ khi giao xe mới. Muốn dùng, hãy chọn nhận tại cửa hàng.", tradeInError: "Không thể dùng khoản thu cũ này. Báo giá phải còn hạn, đơn phải nhận tại cửa hàng, có xe đạp và không dùng mã giảm giá hay điểm thưởng.", tradeInDiscount: "Trừ khoản thu cũ",
    checkout: "Thanh toán", steps: ["Liên hệ", "Nhận hàng", "Kiểm tra đơn"], cart: "Quay lại giỏ hàng", back: "Quay lại", next: "Tiếp tục", review: "Kiểm tra đơn", empty: "Giỏ hàng đang trống.", fixCart: "Hãy sửa giỏ hàng rồi tiếp tục.",
    goodsOnly: "Mã giảm giá chỉ áp dụng cho sản phẩm, không áp dụng cho dịch vụ xưởng.", remainder: "Số tiền hoàn lại nếu vắng hẹn", minutes: (value: number) => `${value} phút`,
    workshopTerms: "Bạn có thể tự đổi lịch đến 24 giờ trước giờ hẹn; sau đó hãy nhờ xưởng hỗ trợ. Hủy trước giờ hẹn được hoàn toàn bộ tiền dịch vụ. Phí vắng hẹn là 30% số tiền dịch vụ đã trả và chỉ áp dụng khi nhân viên ghi nhận lý do từ 15 phút sau giờ hẹn.",
    refundTerms: "Tiền hoàn được xử lý sau khi xác nhận hủy hoặc ghi nhận vắng hẹn. Thời điểm tiền về thẻ tùy thuộc vào ngân hàng. Nếu xưởng có lỗi hoặc ghi nhận vắng hẹn nhầm, bạn được hoàn đủ tiền dịch vụ; khoản hoàn trước đó sẽ được trừ khỏi số tiền còn phải hoàn.",
    complaints: "Nếu có tranh chấp về phí vắng hẹn, hãy liên hệ xưởng đã đặt và cung cấp mã đơn hàng để yêu cầu xem xét.",
    name: "Họ và tên", email: "Email", phone: "Điện thoại", method: "Cách nhận hàng", pickup: "Nhận tại cửa hàng", delivery: "Giao hàng", choose: "Chọn một mục", store: "Cửa hàng", province: "Tỉnh hoặc thành phố", ward: "Phường, xã hoặc đặc khu", placeSearch: "Gõ để tìm", noPlace: "Không tìm thấy", address: "Số nhà, tên đường", promos: "Có mã giảm giá?", code: "Mã giảm giá", addCode: "Thêm mã", removeCode: "Xóa mã", codeLimit: "Dùng được tối đa 3 mã.",
    fix: { name: "Hãy nhập họ và tên.", email: "Hãy nhập đúng email, ví dụ ten@example.com.", phone: "Hãy nhập đúng một số điện thoại, ví dụ 0901234567. Số nước ngoài bắt đầu bằng dấu +.", store: "Hãy chọn cửa hàng.", slot: "Hãy chọn giờ nhận hàng.", province: "Hãy chọn tỉnh hoặc thành phố trong danh sách.", ward: "Hãy chọn phường, xã hoặc đặc khu trong danh sách.", address: "Hãy nhập số nhà và tên đường.", code: "Mã này không dùng được hoặc đã có trong danh sách.", points: "Hãy nhập số điểm trong mức được dùng cho đơn này, hoặc để trống.", tradeIn: "Hãy chọn lại khoản thu cũ hoặc không dùng." }, slots: "Giờ nhận hàng", noSlots: "Chưa có giờ nhận hàng phù hợp. Hãy chọn cửa hàng khác hoặc giao hàng.",
    transfer: (minimum: number, maximum: number) => `Chuyển hàng trong ${minimum}–${maximum} ngày. Chọn giờ nhận sau khi cửa hàng báo hàng đã đến.`,
    loading: "Đang tải…", retry: "Thử lại", error: "Không thể hoàn tất yêu cầu. Hãy thử lại.", cartError: "Không thể tải giỏ hàng.", changed: "Giỏ hàng hoặc báo giá đã thay đổi. Hãy kiểm tra lại cách nhận hàng.", priceMoved: "Giá đã thay đổi.", notPlaced: "Đơn chưa được đặt. Hãy kiểm tra lại đơn trước khi đặt.", moved: (name: string, old: string, now: string) => `${name}: giá cũ ${old}, giá mới ${now}.`, unavailable: "Lựa chọn này không còn hàng hoặc không còn chỗ. Hãy chọn lại.", rate: "Chưa có tỷ giá USD. Hãy chuyển sang Tiếng Việt · VND để tiếp tục.", stale: "Đang dùng tỷ giá gần nhất có sẵn.", deliveryError: "Không thể giao các sản phẩm này đến khu vực đã chọn. Hãy thử nhận tại cửa hàng.", discountError: "Không thể áp dụng các mã giảm giá đã nhập.", bankUnavailable: "Hiện không trả bằng chuyển khoản được. Đơn chưa được đặt. Hãy chọn cách trả tiền khác.", cardUnavailable: "Thanh toán bằng thẻ hiện chưa sẵn sàng. Đơn chưa được đặt và hàng chưa được giữ. Hãy thử lại sau.",
    discount: "Giảm giá", fee: "Phí giao hàng", total: "Tổng thanh toán", expiry: "Báo giá có hiệu lực đến", reserved: "Hàng và lịch được giữ trong 30 phút khi bắt đầu thanh toán. Nếu xác nhận đến muộn, đơn chỉ được giữ khi vẫn còn hàng và chỗ; nếu không, khoản thanh toán được hoàn lại toàn bộ.", reservedVisit: "Nếu lịch xưởng trong đơn bắt đầu trong 30 phút đó, hàng và lịch chỉ được giữ đến giờ hẹn.", missedDelivery: "Mỗi kiện được giao tối đa 2 lần. Nếu không gặp bạn cả 2 lần hoặc bạn từ chối nhận, kiện về cửa hàng. Khi hàng về, số tiền bạn đã trả cho các món trong kiện được hoàn vào thẻ, còn phí giao hàng không được hoàn.", pay: "Tiếp tục thanh toán bằng thẻ", free: "Đặt đơn không cần thanh toán", errors: "Hãy kiểm tra lại các thông tin đã nhập.", consent: "Tôi đã đọc và đồng ý với điều kiện trả hàng đối với phụ kiện đã lắp.", noShow: "Phí vắng hẹn", promised: "Dự kiến giao", sentFrom: "gửi từ cửa hàng", estimateFrom: "Giao từ", offerPoints: "Điểm thêm từ ưu đãi", workshopOnly: "Đơn này chỉ gồm dịch vụ xưởng.", kept: "Đơn hàng đã được xác nhận", pending: "Đơn hàng đang chờ xác nhận", reference: "Mã đơn hàng", unresolved: "Chưa xác nhận đã thanh toán. Không thanh toán lại cho cùng đơn hàng.",
  },
  en: {
    aboveDeposit: "The total is too high, even with a 10% deposit. Split it into smaller orders or message staff on the Support page.", aboveMaximum: "The total is above the most that one card payment allows", belowMinimum: "The total is below the least that one card payment allows", tooManyLines: "The order has more lines of items, services and fees than one card payment allows",
    workshopGoods: "Items fitted in the workshop must be in stock at the store you booked, and collected there or delivered from it. Change how you receive the order, or remove the workshop booking from your cart.", serviceGone: "The workshop booking in your cart is no longer valid. Remove it from your cart and try again.",
    linkedBikeUnavailable: "The linked bike is no longer available. Remove the linked part from your cart and try again.",
    fullStreetAddress: "House number, street, and ward, commune or special zone",
    savedAddresses: "Saved addresses", chooseAddress: "Choose from address book", defaultSuffix: "Default", useAddress: "Use this address", manageAddresses: "Manage address book", addressApplied: "Filled in details from your address book. Review them before continuing.", addressNotServed: "We no longer deliver to the area of this address. Choose another address.",
    rewards: "Reward points", rewardPoints: "Points to use", rewardBalance: "Available points", rewardMost: "Most you can use on this order", rewardFew: "You do not have enough points, or enough goods in the cart, to use points on this order.", rewardOrCode: "Use either points or discount codes. Leave one of them empty.", rewardDiscount: "Points discount", rewardEarn: "Points you earn when the order is finished", rewardError: "These points cannot be used. Check your balance and the terms, then try again.", tradeIn: "Trade-in credit", tradeInNone: "Do not use", tradeInOnly: "Trade-in credit comes off bikes only and cannot be combined with discount codes or points.", tradeInReturn: "The credit is shared between the bikes on this order. If you return one of them, you get back the money you paid for that bike, not its share of the credit, and the credit stays used. You can use the credit again only if you keep none of these bikes.", tradeInPickup: "Trade-in credit is only for orders collected at a store, because staff check the old bike when they hand over the new one. To use it, choose store pickup.", tradeInError: "This trade-in credit cannot be used. The quote must still be valid, and the order needs store pickup, a bike and no discount codes or points.", tradeInDiscount: "Trade-in credit",
    checkout: "Checkout", steps: ["Contact", "Fulfilment", "Review"], cart: "Back to cart", back: "Back", next: "Continue", review: "Review order", empty: "Your cart is empty.", fixCart: "Change your cart, then continue.",
    goodsOnly: "Discount codes apply to goods only, not workshop services.", remainder: "No-show refund", minutes: (value: number) => `${value} min`,
    workshopTerms: "Move your booking online up to 24 hours before it starts. After that, ask the shop. Cancel before the start for a full service refund. The 30% no-show fee applies only if staff record a reason at least 15 minutes after the scheduled start.",
    refundTerms: "Refunds are processed after cancellation is confirmed or a no-show is recorded. When the credit reaches your card depends on your bank. If the shop is at fault or marked you absent in error, you are entitled to a full service refund, less any amount already refunded.",
    complaints: "To dispute a no-show fee, contact the shop you booked with and give your order ID so they can review it.",
    name: "Full name", email: "Email", phone: "Phone", method: "Fulfilment method", pickup: "Store pickup", delivery: "Delivery", choose: "Choose an option", store: "Store", province: "Province or city", ward: "Ward, commune or special zone", placeSearch: "Type to search", noPlace: "No match", address: "House number and street", promos: "Have a discount code?", code: "Discount code", addCode: "Add code", removeCode: "Remove code", codeLimit: "You can use up to 3 codes.",
    fix: { name: "Enter your full name.", email: "Enter a valid email, for example name@example.com.", phone: "Enter exactly one phone number, for example 0901234567. Start a number from abroad with +.", store: "Choose a store.", slot: "Choose a pickup time.", province: "Choose a province or city from the list.", ward: "Choose a ward, commune or special zone from the list.", address: "Enter your house number and street.", code: "This code cannot be used or is already in the list.", points: "Enter points within the limits for this order, or leave this empty.", tradeIn: "Choose the trade-in credit again, or do not use it." }, slots: "Pickup time", noSlots: "No eligible pickup times. Choose another store or try delivery.",
    transfer: (minimum: number, maximum: number) => `Transfer takes ${minimum}–${maximum} days. Choose a pickup time once the store confirms arrival.`,
    loading: "Loading…", retry: "Try again", error: "Could not complete your request. Try again.", cartError: "Could not load your cart.", changed: "Your cart or quote changed. Review fulfilment again.", priceMoved: "The price changed.", notPlaced: "No order was placed. Review your order again before you place it.", moved: (name: string, old: string, now: string) => `${name}: old price ${old}, new price ${now}.`, unavailable: "Stock or appointments are no longer available for this selection. Choose again.", rate: "USD pricing is unavailable. Switch to Tiếng Việt · VND to continue.", stale: "Using the last available exchange rate.", deliveryError: "These items cannot ship to the selected area. Try store pickup.", discountError: "The entered discount codes cannot be applied.", bankUnavailable: "Bank transfer is not available right now. No order was placed. Choose another way to pay.", cardUnavailable: "Card payment is not available right now. No order was placed and nothing is held. Try again later.",
    discount: "Discount", fee: "Delivery fee", total: "Total", expiry: "Quote valid until", reserved: "Stock and appointments are held for 30 minutes when payment starts. A late confirmation keeps the order only if stock and appointments are still available; otherwise, the whole payment is refunded.", reservedVisit: "If the workshop visit in this order starts within those 30 minutes, stock and appointments are held only until it starts.", missedDelivery: "Each shipment gets at most 2 delivery attempts. If we miss you both times, or you refuse it, it goes back to the store. Once it is back, what you paid for its items is refunded to your card, but the delivery fee is not.", pay: "Continue to card payment", free: "Place order without payment", errors: "Check the details you entered.", consent: "I have read and agree to the fitted-accessory return terms.", noShow: "No-show fee", promised: "Estimated delivery", sentFrom: "sent from the store in", estimateFrom: "Sent from", offerPoints: "Extra points from your offer", workshopOnly: "This order contains workshop services only.", kept: "Order confirmed", pending: "Order awaiting confirmation", reference: "Order ID", unresolved: "Payment is not confirmed. Do not repay the same order.",
  },
};

// The card processor's bounds: the server refuses the order and names the limit.
const chargeErrors = { charge_above_maximum: "aboveMaximum", charge_below_minimum: "belowMinimum", charge_too_many_lines: "tooManyLines", deposit_above_maximum: "aboveDeposit" } as const;
// The offer no longer fits the cart, the stock or the terms: the customer reviews fulfilment again, without the old slot.
const changedErrors = ["cart_changed", "cart_empty", "quote_expired", "quote_changed", "slot_unavailable", "transfer_slot_unavailable", "workshop_unavailable", "fitted_return_terms_required", "physical_destination_required", "physical_destination_unused"];
type ErrorCode = "error" | "changed" | "unavailable" | "linkedBikeUnavailable" | "rate" | "deliveryError" | "discountError" | "rewardError" | "tradeInError" | "cardUnavailable" | "bankUnavailable" | "errors" | "workshopGoods" | "serviceGone" | (typeof chargeErrors)[keyof typeof chargeErrors];

const serverWrong = (error: ShopApiError) => error.fields.flatMap((field) => serverFields[field as keyof typeof serverFields] ?? []);

function timestamp(value: string, locale: Locale) {
  return new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
}

export function CheckoutPage({ locale, dark, embedded = false }: { locale: Locale; dark: boolean; embedded?: boolean }) {
  const [params] = useSearchParams();
  const orderId = params.get("payment");
  if (orderId) return <PaymentConfirmation key={orderId} orderId={orderId} locale={locale} dark={dark} confirmation={confirmation} embedded={embedded} />;
  return <Checkout locale={locale} cardReady={!!confirmation} embedded={embedded} />;
}

/** Waits for the cart, because a saved draft counts only for the checkout it was typed in. */
function Checkout({ locale, cardReady, embedded }: { locale: Locale; cardReady: boolean; embedded: boolean }) {
  const { cart, refresh, notice, busy } = useCart();
  // An order that this tab sent, until it is known whether it was placed.
  const [submitted, setSubmitted] = useState(() => savedDraft<Draft>()?.draft.submitted);
  const [failed, setFailed] = useState(false);
  const [pendingOrder, setPendingOrder] = useState<{ id: string; state?: string }>();
  const [checking, setChecking] = useState(false);
  const [noOrder, setNoOrder] = useState(false);
  const recovery = useRef(false);
  const [retryCheckoutId, setRetryCheckoutId] = useState<string>();
  const navigate = useNavigate();
  const text = messages[locale];
  const appText = embeddedText[locale];
  const [loaded, setLoaded] = useState(false);
  useEffect(() => { void refresh().finally(() => setLoaded(true)); }, [refresh]);
  const recover = useCallback(async () => {
    if (!submitted || recovery.current) return;
    recovery.current = true;
    setChecking(true);
    setNoOrder(false);
    setFailed(false);
    try {
      if (embedded) {
        const order = await shopRequest<{ id: string; state: string } | null>(`/checkout/${encodeURIComponent(submitted.checkout_id)}/order`);
        if (order) {
          clearDraft();
          if (order.state === "pending" || order.state === "checking") {
            setPendingOrder(order);
            setSubmitted(undefined);
          } else void navigate(orderPath(order), { replace: true });
          return;
        }
        setNoOrder(true);
        return;
      }
      const current = await getCart();
      if (current.checkout_id === submitted.checkout_id) {
        if (current.pending_order_id) {
          clearDraft();
          setPendingOrder({ id: current.pending_order_id });
        }
      } else {
        // The server places nothing on a closed checkout: it names the order.
        await shopRequest("/orders", "POST", submitted, { "Idempotency-Key": crypto.randomUUID() });
      }
    } catch (caught) {
      if (embedded || !(caught instanceof ShopApiError) || caught.status === 429 || caught.status >= 500) return setFailed(true);
      if (caught.code === "payment_unresolved" && caught.order) {
        clearDraft();
        setPendingOrder(caught.order);
        setSubmitted(undefined);
        return;
      }
      if (caught.order) {
        clearDraft();
        return void navigate(orderPath(caught.order), { replace: true });
      }
    } finally {
      recovery.current = false;
      setChecking(false);
    }
    setSubmitted(undefined);
  }, [embedded, navigate, submitted]);
  useEffect(() => { void recover(); }, [recover]);
  const blocked = pendingOrder?.id ?? (submitted || retryCheckoutId ? undefined : cart?.pending_order_id);
  if (blocked) return <PendingCheckout key={blocked} orderId={blocked} knownState={pendingOrder?.state} locale={locale} embedded={embedded} />;
  // A cart refresh can see a completed order before the placement response reaches this form.
  const checkoutId = retryCheckoutId ?? cart?.checkout_id;
  if (loaded && checkoutId && !submitted) return <CheckoutForm key={checkoutId} locale={locale} cardReady={cardReady} checkoutId={checkoutId} onBlocked={setPendingOrder} onRetryCheckout={setRetryCheckoutId}
    onUncertain={(body) => { setRetryCheckoutId(undefined); setSubmitted(body); }} embedded={embedded} />;
  if (embedded) return <section className="checkout-page">
    {submitted ? <>
      <p role="alert">{noOrder ? text.notPlaced : appText.uncertain}</p>
      {noOrder ? <Button onClick={() => {
        const saved = savedDraft<Draft>();
        if (saved?.checkout_id === submitted.checkout_id) writeDraft(saved.checkout_id, { ...saved.draft, submitted: undefined });
        setSubmitted(undefined);
      }}>{text.review}</Button>
        : <Button disabled={checking} onClick={() => void recover()}>{appText.check}</Button>}
    </> : loaded && notice ? <>
      <p role="alert">{notice === "staff" ? staffCart[locale] : appText.failed}</p>
      <Button variant="outline" onClick={() => { setLoaded(false); void refresh().finally(() => setLoaded(true)); }}>{text.retry}</Button>
    </> : <p role="status">{appText.loading}</p>}
    <CheckoutPolicies locale={locale} disclosure />
  </section>;
  return <section className="checkout-page">
    <Link to="/cart">← {text.cart}</Link>
    <PageHeader title={text.checkout} />
    {failed ? <><p role="alert">{text.error}</p><Button variant="outline" onClick={() => void recover()}>{text.retry}</Button></>
      : notice === "staff" ? <p role="alert">{staffCart[locale]}</p>
        : notice && !busy ? <ErrorState title={text.cartError} action={<Button variant="outline" onClick={() => void refresh()}>{text.retry}</Button>} />
          : <p role="status">{text.loading}</p>}
  </section>;
}

function CheckoutForm({ locale, cardReady, checkoutId, onBlocked, onRetryCheckout, onUncertain, embedded }: {
  locale: Locale; cardReady: boolean; checkoutId: string; onBlocked: (order: { id: string; state: string }) => void; onRetryCheckout: (checkoutId: string | undefined) => void;
  onUncertain: (body: PayRequest) => void; embedded: boolean;
}) {
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const { cart: liveCart, refresh, notice } = useCart();
  const { shop, retry: retryMethods } = usePaymentMethods();
  const [draft] = useState(() => readDraft<Draft>(checkoutId));
  const [contact, setContact] = useState(draft?.contact ?? { name: "", email: "", phone: "" });
  const changedContact = useRef(new Set<(typeof contactFields)[number]>());
  const [ready, setReady] = useState(draft?.ready ?? false);
  const [chosenMethod, setMethod] = useState(draft?.method ?? "pickup");
  const [stores, setStores] = useState<Store[]>([]);
  const [provinces, setProvinces] = useState<Province[]>();
  const [store, setStore] = useState(draft?.store ?? "");
  const [provinceCode, setProvinceCode] = useState(draft?.province ?? "");
  const province = provinces?.find((place) => place.code === provinceCode) ?? null;
  const [ward, setWard] = useState(draft?.ward ?? null);
  const [address, setAddress] = useState(draft?.address ?? "");
  const [codes, setCodes] = useState(draft?.codes ?? []);
  const [wallet, setWallet] = useState<Wallet | null>();
  const [walletAttempt, setWalletAttempt] = useState(0);
  const [savedAddresses, setSavedAddresses] = useState<SavedAddress[]>([]);
  const [profileEmail, setProfileEmail] = useState("");
  const [pickedAddressId, setPickedAddressId] = useState("");
  const [addressApplied, setAddressApplied] = useState(false);
  const [rewardPoints, setRewardPoints] = useState(draft?.points ?? "");
  const [restoringPoints, setRestoringPoints] = useState(!!draft?.points);
  const [removedPoints, setRemovedPoints] = useState(false);
  const [credits, setCredits] = useState<TradeIn[]>([]);
  const [tradeIn, setTradeIn] = useState(draft?.tradeIn ?? "");
  const [typedCode, setTypedCode] = useState("");
  const [promoOpen, setPromoOpen] = useState(false);
  const [slots, setSlots] = useState(draft?.slots ?? []);
  const [slot, setSlot] = useState(draft?.slot ?? "");
  const [savedPreview, setPreview] = useState(draft?.preview);
  const discardedQuote = !!draft?.quote && !matchingChoices(draft.quote, draft);
  const [savedQuote, setQuote] = useState(discardedQuote ? undefined : draft?.quote);
  const [submitted, setSubmitted] = useState(draft?.submitted);
  const requestKey = useRef<string | undefined>(undefined);
  // While a payment attempt is open its quote stands; otherwise an offer counts only for the cart it was made for.
  const current = (offer?: Offer) => !!offer && (!liveCart || (offer.checkout_id === liveCart.checkout_id && offer.cart_revision === liveCart.revision));
  const preview = current(savedPreview) ? savedPreview : undefined;
  const quote = requestKey.current || current(savedQuote) ? savedQuote : undefined;
  const cart = quote?.cart ?? liveCart;
  const pickupOnly = cart ? pickupOnlyNames(cart, locale) : [];
  const method = pickupOnly.length ? "pickup" : chosenMethod;
  // The address holds the step, so Back, Forward and reload work; a step whose details are missing falls back.
  const at = { 2: 1, 3: 2 }[params.get("step") ?? ""] ?? 0;
  const step = requestKey.current ? 2 : Math.min(at, !ready ? 0 : quote ? 2 : 1);
  const depth = (location.state as { checkoutDepth?: number } | null)?.checkoutDepth ?? 0;
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [error, setFailure] = useState<{ code: ErrorCode | "cash"; step: number; sku?: string; cash?: string; limit?: ShopApiError["limit"]; discountCodes?: string[] } | undefined>(discardedQuote ? { code: "changed", step: 1 } : undefined);
  const [wrong, setWrong] = useState<Field[]>([]);
  // A refused cash order asks the server again whether cash is still possible.
  const [cashAsked, setCashAsked] = useState(0);
  // The server takes no cards: the card button is left out.
  const [cardOff, setCardOff] = useState(false);
  // The cart that the refused order was reviewed with: its prices are the old ones.
  const [reviewed, setReviewed] = useState<Cart>();
  const pending = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const page = useRef<HTMLElement>(null);
  const contactSummary = useRef<HTMLDivElement>(null);
  const shownStep = useRef(step);
  // The wrong fields that asked for the focus, and their step: the request ends on the render that shows both, even with none of the fields on the page.
  const focusWrong = useRef<{ fields: Field[]; step: number }>(undefined);
  // The pickup times, or that there are none, come above the pressed button.
  const focusTimes = useRef(false);
  const place = useRef("");
  const text = messages[locale];
  const rewardTerms = wallet?.terms;

  useEffect(() => {
    if (discardedQuote && at === 2 && step === 1 && !savedQuote) {
      void navigate("/checkout?step=2", { replace: true });
    }
  }, [discardedQuote, at, step, savedQuote, navigate]);

  useEffect(() => {
    writeDraft(checkoutId, { contact, ready, method: chosenMethod, store, province: provinceCode, ward, address, codes, points: rewardPoints, tradeIn, slots, slot, preview: savedPreview, quote: savedQuote, submitted } satisfies Draft);
  }, [checkoutId, contact, ready, chosenMethod, store, provinceCode, ward, address, codes, rewardPoints, tradeIn, slots, slot, savedPreview, savedQuote, submitted]);
  useEffect(() => {
    place.current = location.key;
    return () => { place.current = ""; };
  }, [location.key]);
  useEffect(() => {
    const asked = focusWrong.current?.fields === wrong && focusWrong.current.step === step;
    const field = asked ? page.current?.querySelector<HTMLElement>('[aria-invalid="true"]') : undefined;
    if (asked && step === 0 && contactSummary.current) contactSummary.current.focus();
    else if (field) field.focus();
    else if (shownStep.current !== step) heading.current?.focus();
    else if (focusTimes.current && !busy) {
      page.current?.querySelector<HTMLElement>("[data-times]")?.focus();
      focusTimes.current = false;
    }
    if (asked) focusWrong.current = undefined;
    shownStep.current = step;
  });
  useEffect(() => {
    if (!shop || shop === "failed" || shop.cash_sign_in_required) return;
    let active = true;
    // Only members have points, trade-in credit and saved addresses; all answer a guest with 401. Cash needs the same sign-in.
    void (async () => {
      void shopRequest<{ email: string; role: string; name: string | null; phone: string | null }>("/me")
        .then((user) => {
          if (!active || user.role !== "customer") return;
          setProfileEmail(user.email);
          if (!draft) {
            setContact((previous) => ({
              ...previous,
              name: changedContact.current.has("name") ? previous.name : user.name ?? "",
              phone: changedContact.current.has("phone") ? previous.phone : user.phone ?? "",
            }));
          }
          return shopRequest<SavedAddress[]>("/me/addresses").then((saved) => {
            if (!active) return;
            setSavedAddresses(saved);
            setPickedAddressId((saved.find((item) => item.is_default) ?? saved[0])?.id ?? "");
          });
        })
        .catch(() => undefined);
      const rows = await shopRequest<TradeIn[]>("/me/trade-ins");
      if (active) setCredits(rows.filter((row) => row.usable));
    })().catch(() => undefined);
    return () => { active = false; };
  }, [draft, shop]);
  const hasGoods = !!cart?.lines.length;
  const readWallet = hasGoods && (!!draft?.points || (!!shop && shop !== "failed" && !shop.cash_sign_in_required));
  useEffect(() => {
    if (!readWallet) return;
    const read = new AbortController();
    const timeout = window.setTimeout(() => read.abort(), 15_000);
    let active = true;
    void shopRequest<Wallet>("/me/rewards", "GET", undefined, undefined, read.signal).then(
      (result) => { if (active) setWallet(result); },
      () => { if (active) setWallet(null); },
    ).finally(() => window.clearTimeout(timeout));
    return () => { active = false; window.clearTimeout(timeout); read.abort(); };
  }, [readWallet, walletAttempt]);
  useEffect(() => {
    let active = true;
    void Promise.all([shopRequest<Store[]>("/stores"), shopRequest<ServedZone[]>("/zones")]).then(([locations, zones]) => {
      if (!active) return;
      setStores(locations);
      setProvinces(mergeServedProvinces(zones));
    }, () => { if (active) setLoadFailed(true); });
    return () => { active = false; };
  }, []);

  function setError(code?: ErrorCode, failedStep = step, sku?: string, limit?: ShopApiError["limit"]) {
    setFailure(code && { code, step: failedStep, sku, limit });
  }

  function markWrong(fields: Field[], failedStep = step) {
    setWrong(fields);
    focusWrong.current = fields.length ? { fields, step: failedStep } : undefined;
    setError("errors", failedStep);
  }

  const fixed = (field: Field) => setWrong((fields) => fields.filter((item) => item !== field));
  const mark = (field: Field) => ({ id: `checkout-${field}`, ...(wrong.includes(field) ? { "aria-invalid": true, "aria-describedby": `checkout-${field}-error` } : {}) });
  // The focused field reads its own message, so only the summary above is announced as an alert.
  const hint = (field: Field) => wrong.includes(field) && <FieldError id={`checkout-${field}-error`} role={undefined}>{text.fix[field]}</FieldError>;

  function goTo(next: number) {
    if (next > at) void navigate(`/checkout?step=${next + 1}`, { state: { checkoutDepth: depth + 1 } });
    else if (next < at && depth >= at - next) void navigate(next - at);
    else if (next < at) void navigate(next ? `/checkout?step=${next + 1}` : "/checkout", { replace: true });
  }

  const clearOffer = useCallback(() => {
    setPreview(undefined);
    setQuote(undefined);
    setSlot("");
    setSlots([]);
    setFailure(undefined);
    setConsent(false);
    setAddressApplied(false);
  }, []);

  function retryWallet() {
    setWallet(undefined);
    setWalletAttempt((attempt) => attempt + 1);
  }

  function applySavedAddress() {
    const chosen = pickedAddress;
    if (!chosen || !pickedServed) return;
    changedContact.current.add("name");
    changedContact.current.add("phone");
    setContact((prev) => ({
      name: chosen.recipient_name,
      email: prev.email.trim() || profileEmail,
      phone: chosen.phone,
    }));
    setProvinceCode(chosen.locality);
    setWard(chosen.ward);
    setAddress(chosen.street);
    if (!pickupOnly.length) setMethod("delivery");
    clearOffer();
    setWrong([]);
    setAddressApplied(true);
  }

  function reviewContact(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = { name: contact.name.trim(), email: contact.email.trim(), phone: contact.phone.trim() };
    const missing = wrongContact(trimmed);
    if (missing.length) return markWrong(missing);
    setContact(trimmed);
    setReady(true);
    setWrong([]);
    setError(undefined);
    setAddressApplied(false);
    goTo(1);
  }

  /** The codes with the typed one added, or nothing when it is already there. */
  function withTypedCode() {
    const code = typedCode.trim();
    if (!code) return codes;
    if (codes.some((item) => item.toUpperCase() === code.toUpperCase())) return undefined;
    return [...codes, code];
  }

  function clearDiscountOffer() {
    setPreview(undefined);
    setQuote(undefined);
    setConsent(false);
    setError(undefined);
  }

  function removeCode(code: string) {
    setCodes(codes.filter((item) => item !== code));
    clearDiscountOffer();
    const remaining = error?.discountCodes?.filter((item) => item !== code.normalize("NFKC").toUpperCase());
    if (remaining?.length) setFailure({ code: "discountError", step: 1, discountCodes: remaining });
  }

  function addCode() {
    const next = withTypedCode();
    if (!next) return markWrong(["code"]);
    if (next === codes) return;
    clearDiscountOffer();
    fixed("code");
    setCodes(next);
    setTypedCode("");
  }

  function resetAttempt() {
    requestKey.current = undefined;
    setSubmitted(undefined);
    onRetryCheckout(undefined);
  }

  function showError(caught: unknown) {
    if (!(caught instanceof ShopApiError)) return setError("error");
    const code = caught.code ?? "";
    if (code === "payment_unresolved" && caught.order) {
      resetAttempt();
      clearDraft();
      onBlocked(caught.order);
    } else if (caught.order) {
      clearDraft();
      void navigate(orderPath(caught.order), { replace: true });
    } else if (changedErrors.includes(code)) {
      setReviewed(cart);
      clearOffer();
      resetAttempt();
      goTo(1);
      void refresh();
      setError("changed", 1);
    } else if (code in chargeErrors) {
      clearOffer();
      resetAttempt();
      goTo(1);
      setError(chargeErrors[code as keyof typeof chargeErrors], 1, undefined, caught.limit);
    } else if (code.startsWith("bank_transfer_")) {
      resetAttempt();
      setError("bankUnavailable");
      setCashAsked(cashAsked + 1);
    } else if (code.startsWith("cash_") || /^deposit_.+_limit$/.test(code)) {
      resetAttempt();
      setFailure({ code: "cash", step, cash: cashErrorKey(caught) });
      setCashAsked(cashAsked + 1);
      setCardOff(false);
    } else if (caught.sku) {
      // The server refused this one item, so nothing was placed: name it and read the cart again.
      clearOffer();
      resetAttempt();
      goTo(1);
      void refresh();
      setError(code.includes("weight") ? "deliveryError" : code === "workshop_goods_unavailable" ? "workshopGoods" : "unavailable", 1, caught.sku);
    } else if (code === "payment_unavailable") {
      resetAttempt();
      setError("cardUnavailable");
    } else if (code.startsWith("trade_in")) {
      clearOffer();
      resetAttempt();
      goTo(1);
      setTradeIn("");
      setError("tradeInError", 1);
    } else if (code === "idempotency_conflict") {
      // The key belongs to another request; with a new key the server still names an order that this checkout already has.
      resetAttempt();
      setError("error");
    } else if (code.includes("reward")) {
      clearOffer();
      resetAttempt();
      goTo(1);
      setRewardPoints("");
      setError("rewardError", 1);
      retryWallet();
    } else if (code === "bike_not_found" || code === "bike_unavailable") setError("linkedBikeUnavailable");
    else if (code === "workshop_goods_unavailable") setError("workshopGoods");
    else if (code === "service_unavailable" || code === "workshop_fit_unavailable") setError("serviceGone");
    else if (code.includes("rate")) setError("rate");
    else if (code.includes("shipping") || code.includes("delivery") || code.includes("weight")) setError("deliveryError");
    else if (code.includes("discount")) {
      clearDiscountOffer();
      resetAttempt();
      goTo(1);
      setFailure({ code: "discountError", step: 1, discountCodes: caught.discountCodes });
    }
    else if (caught.status === 409) setError("unavailable");
    else if (caught.status === 422) markWrong(serverWrong(caught));
    else setError("error");
  }

  /** The checkout and where its goods go, as the quote requests name them. */
  const destination = ({ checkout_id, revision, lines }: Cart) => ({
    checkout_id, revision, locale,
    ...(!lines.length ? {} : method === "pickup" ? { pickup_store_id: Number(store) } : { delivery_locality: province?.code, delivery_address: fullAddress }),
  });

  const sameOffer = (offer: Quote & { cart: Cart }) => ({
    ...destination(offer.cart), discount_codes: offer.cart.lines.length ? codes : [],
    ...(offer.cart.lines.length && offer.reward_points ? { reward_points: offer.reward_points } : {}),
    ...(offer.cart.lines.length && method === "pickup" && offer.trade_in_id ? { trade_in_id: offer.trade_in_id } : {}),
    ...(offer.cart.lines.length && method === "pickup" && !offer.transfer_days && slot ? { pickup_slot_id: Number(slot) } : {}),
  });

  /** The same order, frozen again for the other way to pay. */
  async function choosePayment(payment?: PayMethod) {
    if (!quote || pending.current || waitingForPoints) return;
    pending.current = true;
    setBusy(true);
    setError(undefined);
    try {
      const frozen = await shopRequest<Quote>("/quotes", "POST", { ...sameOffer(quote), ...(payment ? { payment_method: payment } : {}) });
      if (place.current !== location.key) return;
      setQuote({ ...frozen, cart: quote.cart });
      setConsent(false);
    } catch (caught) {
      if (place.current === location.key) showError(caught);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function project(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!cart || pending.current || waitingForPoints) return;
    const physical = cart.lines.length > 0;
    const pickup = physical && method === "pickup";
    const allCodes = physical ? withTypedCode() : [];
    const missing: Field[] = !physical ? [] : method === "pickup"
      ? [...(!store ? ["store" as const] : []), ...(preview && slots.length && !slot ? ["slot" as const] : [])]
      : [...(!province ? ["province" as const] : province.wards.length && !ward ? ["ward" as const] : []), ...(!address.trim() ? ["address" as const] : [])];
    if (!allCodes) missing.push("code");
    if (points && !pointsFit) missing.push("points");
    if (missing.length || !allCodes) return markWrong(missing);
    pending.current = true;
    setBusy(true);
    setWrong([]);
    setError(undefined);
    if (physical) {
      setCodes(allCodes);
      setTypedCode("");
    }
    // The customer may go elsewhere before the answer comes.
    const left = () => place.current !== location.key;
    const base = {
      ...destination(cart), discount_codes: allCodes,
      ...(points ? { reward_points: Number(points) } : {}),
      ...(physical && credit ? { trade_in_id: credit.id } : {}),
    };
    try {
      let pickupSlot = pickup && !preview?.transfer_days ? slot : "";
      if (pickup && (!preview || allCodes !== codes)) {
        const offer = await shopRequest<Preview>("/quotes/preview", "POST", base);
        if (left()) return;
        if (!offer.transfer_days) {
          const allSlots = await shopRequest<Slot[]>(`/pickup-slots?store_id=${Number(store)}`);
          if (left()) return;
          const eligible = offer.pickup_earliest_at ? allSlots.filter((item) => item.available > 0 && Date.parse(item.starts_at) >= Date.parse(offer.pickup_earliest_at!)
            // The store holds goods with a deposit for seven days.
            && (!offer.deposit_minor || Date.parse(item.ends_at) <= Date.parse(offer.server_time) + 7 * 86_400_000)) : [];
          setSlots(eligible);
          setPreview(offer);
          if (!eligible.some((item) => String(item.id) === pickupSlot)) {
            setSlot("");
            focusTimes.current = true;
            return;
          }
        } else {
          pickupSlot = "";
          setSlot("");
          setSlots([]);
        }
      }
      const frozen = await shopRequest<Quote>("/quotes", "POST", { ...base, ...(pickupSlot ? { pickup_slot_id: Number(pickupSlot) } : {}) });
      if (left()) return;
      setQuote({ ...frozen, cart });
      setConsent(false);
      resetAttempt();
      goTo(2);
    } catch (caught) {
      if (!left()) showError(caught);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function pay(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!quote || pending.current || waitingForPoints || (terms && !consent) || currencyChanged || cardMissing) return;
    pending.current = true;
    setBusy(true);
    setError(undefined);
    requestKey.current ??= crypto.randomUUID();
    const body: PayRequest = {
      checkout_id: quote.checkout_id, revision: quote.cart_revision, quote_id: quote.quote_id,
      name: contact.name.trim(), email: contact.email.trim(), phone: contact.phone.trim(),
      ...(quote.payment_method ? { payment_method: quote.payment_method } : {}),
      ...(terms ? { fitted_return_terms_revision: terms.revision } : {}),
    };
    onRetryCheckout(checkoutId);
    setSubmitted(body);
    if (embedded) {
      // Keep the identifier available even if the WebView closes before the response.
      const saved = savedDraft<Draft>();
      if (saved?.checkout_id === checkoutId) writeDraft(checkoutId, { ...saved.draft, submitted: body });
    }
    try {
      const placed = await shopRequest<PayResult>("/orders", "POST", body, { "Idempotency-Key": requestKey.current });
      if (placed.state === "kept" || placed.state === "pending") playShopSound("order");
      const next = placed.state === "pending" && quote.total_minor > 0 && !quote.payment_method ? `/checkout?payment=${placed.order_id}` : `/orders/${placed.order_id}/result`;
      clearDraft();
      void navigate(next, { replace: true });
    } catch (caught) {
      if (embedded && (!(caught instanceof ShopApiError) || caught.status >= 500 || caught.status === 429)) {
        onUncertain(body);
      } else if (caught instanceof ShopApiError && caught.status === 422) {
        resetAttempt();
        setReady(false);
        goTo(0);
        markWrong(serverWrong(caught), 0);
      } else {
        showError(caught);
      }
      if (embedded && caught instanceof ShopApiError && caught.status < 500 && caught.status !== 429) setSubmitted(undefined);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  const goodsVnd = cart?.lines.reduce((sum, line) => sum + line.quantity * (line.unit_vnd ?? 0), 0) ?? 0;
  // A hint only: the server checks every limit again.
  const hasCode = codes.length > 0 || !!typedCode.trim();
  const credit = method === "pickup" ? credits.find((row) => row.id === tradeIn) : undefined;
  const minimumPoints = rewardTerms?.min_points ?? 1;
  const pointCap = rewardTerms
    ? Math.min(wallet.balance, Math.floor(Math.min(Math.floor(goodsVnd * rewardTerms.max_percent / 100), rewardTerms.max_vnd) / rewardTerms.redeem_vnd)) : 0;
  const pointsBlocked = hasCode || (method === "pickup" && !!tradeIn);
  const usablePoints = pointsBlocked ? 0 : pointCap;
  const points = hasGoods ? rewardPoints : "";
  const waitingForPoints = hasGoods && restoringPoints && !requestKey.current;
  const pointsFit = Number.isInteger(Number(points)) && Number(points) >= minimumPoints && Number(points) <= usablePoints;
  const pointLimits = `${minimumPoints}:${usablePoints}`;
  const lastPointLimits = useRef<string>(undefined);
  useEffect(() => {
    if (!wallet || step === 0 || requestKey.current) return;
    const limitsChanged = lastPointLimits.current !== pointLimits;
    lastPointLimits.current = pointLimits;
    if (!waitingForPoints && !limitsChanged) return;
    if (points && !pointsFit) {
      if (!waitingForPoints && document.activeElement?.id === "checkout-points") {
        setWrong((fields) => fields.includes("points") ? fields : [...fields, "points"]);
      } else {
        clearOffer();
        setRewardPoints("");
        setRemovedPoints(true);
      }
    }
    setRestoringPoints(false);
  }, [wallet, step, waitingForPoints, pointLimits, points, pointsFit, clearOffer]);
  const bikeCount = (cart?.lines ?? []).reduce((sum, line) => sum + (line.includes_bike ? line.quantity : 0), 0);
  const terms = quote?.services.find((service) => service.fitted_return_terms)?.fitted_return_terms;
  const currencyChanged = !!quote && quote.currency !== (locale === "vi" || quote.payment_method || (cart && aboveCardLimit(cart)) ? "VND" : "USD") && !requestKey.current;
  const cardMissing = !!quote && !quote.payment_method && quote.total_minor > 0 && (!cardReady || cardOff);
  const storeName = (id: number) => {
    const location = stores.find((item) => item.id === id);
    return location ? location[locale === "vi" ? "name_vi" : "name_en"] : String(id);
  };
  const provinceName = (place: Province) => place[locale === "vi" ? "name_vi" : "name_en"];
  // Couriers read the Vietnamese names, whatever the page language.
  const fullAddress = [address.trim(), province?.wards.length ? ward : null, province?.name_vi].filter(Boolean).join(", ");
  const problems = cart && step < 2 ? cartProblems(cart, locale) : [];
  const misfits = useMisfits(step === 2 ? cart : undefined, locale);
  const pickedAddress = savedAddresses.find((item) => item.id === pickedAddressId);
  const pickedServed = !!provinces?.some((item) => item.code === pickedAddress?.locality);
  const pickedRefused = !!provinces && !!pickedAddress && !pickedServed;
  const addressPicker = savedAddresses.length > 0 && <div className="checkout-address-book">
    <label>{text.chooseAddress}<NativeSelect value={pickedAddressId} onChange={(event) => { setPickedAddressId(event.target.value); setAddressApplied(false); }}>
      {savedAddresses.map((entry) => <NativeSelectOption key={entry.id} value={entry.id}>
        {[entry.label || entry.recipient_name, entry.is_default ? `(${text.defaultSuffix})` : ""].filter(Boolean).join(" ")}
      </NativeSelectOption>)}
    </NativeSelect></label>
    {pickedAddress && <div className="checkout-address-preview">
      <strong>{pickedAddress.recipient_name} · {pickedAddress.phone}</strong>
      <span>{formatSavedAddress(pickedAddress, provinces ?? [], locale)}</span>
    </div>}
    {pickedRefused && <p id="saved-address-refused">{text.addressNotServed}</p>}
    <div className="toolbar">
      <Button type="button" variant="outline" disabled={!pickedServed} aria-describedby={pickedRefused ? "saved-address-refused" : undefined} onClick={applySavedAddress}>{text.useAddress}</Button>
      <Link to="/account/addresses">{text.manageAddresses}</Link>
    </div>
    {addressApplied && <p role="status">{text.addressApplied}</p>}
  </div>;
  const failedLine = cart?.lines.find((line) => line.sku === error?.sku);
  const failedName = failedLine && ((locale === "vi" ? failedLine.name_vi : failedLine.name_en) ?? failedLine.sku);
  const unitPrice = (line: CartLine) => locale === "en" && line.unit_usd_minor !== null ? formatPrice(line.unit_usd_minor, locale, "USD") : line.unit_vnd !== null && formatPrice(line.unit_vnd, locale, "VND");
  const moved = error?.code === "changed" && liveCart ? liveCart.lines.flatMap((line) => {
    const before = reviewed?.lines.find((item) => item.sku === line.sku && item.bike_unit_id === line.bike_unit_id);
    const old = before && before.unit_vnd !== line.unit_vnd && unitPrice(before);
    const now = unitPrice(line);
    return old && now ? [text.moved((locale === "vi" ? line.name_vi : line.name_en) ?? line.sku, old, now)] : [];
  }) : [];
  const money = (amount: number) => formatPrice(amount, locale, quote?.currency ?? "VND");
  if (embedded && cart && !requestKey.current && !cart.lines.length && !cart.services.length) return <section className="checkout-page">
    <p>{text.empty}</p>
    <Button render={<Link to="/cart" reloadDocument />}>{text.cart}</Button>
    <CheckoutPolicies locale={locale} disclosure />
  </section>;
  const vi = locale === "vi";
  if (cart && !requestKey.current && !cart.lines.length && !cart.services.length) return <section className="checkout-page checkout-empty">
    <PageHeader title={vi ? "Chưa có gì để thanh toán" : "Nothing to check out"} />
    <div className="checkout-empty-actions"><Button render={<Link to="/bikes" />}>{vi ? "Xem xe đạp" : "Shop bikes"}</Button>
      <Link to="/riding-gear">{vi ? "Xem đồ đi xe" : "Shop riding gear"}</Link></div>
  </section>;
  const checkMethods = !!cart && !cart.services.length && !requestKey.current;
  const needSignIn = checkMethods && shop && shop !== "failed" && cashNeedsSignIn(shop);
  const checking = checkMethods && !shop;
  const methodError = checkMethods && shop === "failed";
  const guest = shop && shop !== "failed" && shop.cash_sign_in_required;
  const invalidContact = step === 0 ? contactFields.filter((field) => wrong.includes(field)) : [];
  const subtotalVnd = goodsVnd;
  const subtotalUsd = cart?.lines.reduce((sum, line) => sum + line.quantity * (line.unit_usd_minor ?? 0), 0) ?? 0;
  const hasSubtotal = cart?.lines.length && cart.lines.every((line) => line.unit_vnd !== null);
  const showUsd = !vi && cart?.lines.every((line) => line.unit_usd_minor !== null);
  const subtotal = hasSubtotal ? formatPrice(showUsd ? subtotalUsd : subtotalVnd, locale, showUsd ? "USD" : "VND") : undefined;
  const count = cart?.lines.reduce((sum, line) => sum + line.quantity, cart.services.length) ?? 0;
  const summaryTitle = vi ? `Trong giỏ (${count})` : `In your cart (${count})`;
  const summaryLines = cart && <ul>
    {cart.lines.map((line) => <li key={line.sku}><span>{line.quantity} × {(vi ? line.name_vi : line.name_en) ?? line.sku}</span>{unitPrice(line) && <span>{unitPrice(line)}</span>}</li>)}
    {cart.services.map((service) => <li key={service.id}>{vi ? "Lịch xưởng" : "Workshop appointment"} · {timestamp(service.starts_at, locale)}</li>)}
  </ul>;
  return <section className="checkout-page checkout-flow" ref={page}>
    {!embedded && !requestKey.current && <Link to="/cart">← {text.cart}</Link>}
    {!embedded && <PageHeader title={text.checkout} />}
    <div className="checkout-layout">
      {cart && (step < 2 || checking || methodError || needSignIn) && <aside className="checkout-basket">
        <details><summary><span>{summaryTitle}</span>{subtotal && <strong>{vi ? "Tạm tính" : "Subtotal"} · <span>{subtotal}</span></strong>}</summary>{summaryLines}</details>
        <div className="checkout-basket-wide"><h2>{summaryTitle}</h2>{summaryLines}{subtotal && <p><span>{vi ? "Tạm tính" : "Subtotal"}</span><strong>{subtotal}</strong></p>}</div>
      </aside>}
      <div className="checkout-step-panel">
    {checking ? <p role="status">{vi ? "Đang kiểm tra cách thanh toán…" : "Checking payment options…"}</p>
      : methodError ? <ErrorState title={vi ? "Chưa kiểm tra được cách thanh toán." : "Could not check payment options."}
        action={<Button variant="outline" onClick={retryMethods}>{text.retry}</Button>} />
      : needSignIn ? <div className="checkout-sign-in">
        <p>{vi ? "Thanh toán tiền mặt cần tài khoản." : "You need an account to pay cash on receipt."}</p>
        <Button render={<Link to="/account/login" state={{ next: "/checkout" }} />}>{vi ? "Đăng nhập để tiếp tục" : "Sign in to continue"}</Button>
      </div> : <>
    <StepList steps={text.steps} current={step} done={locale === "vi" ? "đã xong" : "done"} />
    <h2 tabIndex={-1} ref={heading}>{text.steps[step]}</h2>
    {removedPoints && step > 0 && <p role="status">{vi ? "Điểm đã lưu không dùng được cho đơn này nên đã được bỏ." : "Your saved points could not be used on this order and were removed."}</p>}
    {step > 0 && waitingForPoints && wallet === null && <>
      <p role="alert">{vi ? "Không tải được điểm thưởng của bạn." : "Could not load your reward points."}</p>
      <div className="toolbar">
        <Button type="button" variant="outline" onClick={retryWallet}>{text.retry}</Button>
        <Button type="button" variant="outline" onClick={() => {
          clearOffer();
          setRewardPoints("");
          setRestoringPoints(false);
        }}>{vi ? "Tiếp tục không dùng điểm" : "Continue without points"}</Button>
      </div>
    </>}
    {problems.length ? <p role="alert">{problems.join(" ")} {text.fixCart}</p>
      : error?.code === "errors" && step === 0 ? invalidContact.length > 0 && <div className="checkout-contact-errors" role="alert" tabIndex={-1} ref={contactSummary}>
        <strong>{vi ? "Kiểm tra thông tin liên hệ" : "Check your contact details"}</strong>
        <ul>{invalidContact.map((field) => <li key={field}><a href={`#checkout-${field}`} onClick={(event) => {
          event.preventDefault();
          document.getElementById(`checkout-${field}`)?.focus();
        }}>{text.fix[field]}</a></li>)}</ul>
      </div>
      : error?.step === step && <p role="alert">{failedName && `${failedName}: `}{error.code === "cash" ? cashReason(error.cash ?? "", locale) : moved.length ? [text.priceMoved, ...moved, text.notPlaced].join(" ") : error.discountCodes?.length ? (locale === "vi"
          ? `Mã sau không dùng được: ${error.discountCodes.join(", ")}. Hãy xóa mã để tiếp tục.`
          : `These codes cannot be used: ${error.discountCodes.join(", ")}. Remove them to continue.`) : text[error.code]}{error.limit && `: ${error.limit.currency ? formatPrice(error.limit.value, locale, error.limit.currency) : error.limit.value}.`}
        {error.code === "aboveMaximum" && error.limit?.currency === "VND" && ` ${depositInstead(locale)}`}</p>}
    {step < 2 && pickupOnly.length > 0 && <PickupOnly locale={locale} names={pickupOnly} />}
    {!cart ? <p role="status">{notice ? text.cartError : text.loading}</p> : <>
      {step === 0 && <form className="checkout-fields" aria-labelledby={guest ? "checkout-guest-title" : undefined} noValidate onSubmit={reviewContact}>
        {guest && <div className="checkout-guest"><strong id="checkout-guest-title">{vi ? "Mua không cần tài khoản" : "Guest checkout"}</strong> <SignIn locale={locale} /></div>}
        {addressPicker}
        {contactFields.map((field) => <Fragment key={field}><label>{text[field]}<Input {...mark(field)} required type={field === "email" ? "email" : field === "phone" ? "tel" : "text"} autoComplete={field === "phone" ? "tel" : field}
          maxLength={{ name: 150, email: 254, phone: 40 }[field]} value={contact[field]} onChange={(event) => {
            changedContact.current.add(field);
            const next = { ...contact, [field]: event.target.value };
            setContact(next); setReady(ready && !wrongContact(next).length); fixed(field);
          }} /></label>{hint(field)}</Fragment>)}
        <Button type="submit" disabled={problems.length > 0}>{text.next}</Button>
      </form>}
      {step === 1 && <form className="checkout-fields" noValidate onSubmit={(event) => void project(event)}>
        <fieldset disabled={busy || loadFailed} className="checkout-fields">
          {!!cart.lines.length ? <>
            <label>{text.method}<NativeSelect value={method} onChange={(event) => { setMethod(event.target.value === "delivery" ? "delivery" : "pickup"); setWrong([]); clearOffer(); }}>
              <NativeSelectOption value="pickup">{text.pickup}</NativeSelectOption>
              <NativeSelectOption value="delivery" disabled={pickupOnly.length > 0}>{text.delivery}</NativeSelectOption>
            </NativeSelect></label>
            {method === "pickup" ? <>
              <label>{text.store}<NativeSelect {...mark("store")} required value={store} onChange={(event) => { setStore(event.target.value); fixed("store"); clearOffer(); }}>
                <NativeSelectOption value="">{text.choose}</NativeSelectOption>
                {stores.map((location) => <NativeSelectOption key={location.id} value={location.id}>{storeName(location.id)}</NativeSelectOption>)}
              </NativeSelect></label>{hint("store")}
              {preview && (slots.length ? <><label>{text.slots}<NativeSelect data-times {...mark("slot")} required value={slot} onChange={(event) => { setSlot(event.target.value); setQuote(undefined); fixed("slot"); }}>
                <NativeSelectOption value="">{text.choose}</NativeSelectOption>
                {slots.map((item) => <NativeSelectOption key={item.id} value={item.id}>{timestamp(item.starts_at, locale)}</NativeSelectOption>)}
              </NativeSelect></label>{hint("slot")}</> : <p role="status" tabIndex={-1} data-times>{text.noSlots}</p>)}
            </> : <>
              {addressPicker}
              <PlacePicker key={locale} label={text.province} placeholder={text.placeSearch} empty={text.noPlace} loading={text.loading} field="province" places={provinces} name={provinceName}
                value={province} onChange={(place) => { setProvinceCode(place?.code ?? ""); setWard(null); if (place) fixed("province"); clearOffer(); }} {...mark("province")} />{hint("province")}
              {!!province?.wards.length && <PlacePicker key={province.code} label={text.ward} placeholder={text.placeSearch} empty={text.noPlace} field="ward" places={province.wards} name={String}
                value={ward} onChange={(place) => { setWard(place); if (place) fixed("ward"); clearOffer(); }} {...mark("ward")} />}{hint("ward")}
              <label>{province && !province.wards.length ? text.fullStreetAddress : text.address}<Input {...mark("address")} required autoComplete="street-address" maxLength={400} value={address} onChange={(event) => { setAddress(event.target.value); fixed("address"); clearOffer(); }} /></label>{hint("address")}
            </>}
          </> : <p>{text.workshopOnly}</p>}
          <p>{text.goodsOnly}</p>
          {!!cart.lines.length && <>
            {codes.map((code) => <div className="toolbar" key={code}><strong>{code}</strong>
              <Button type="button" variant="ghost" aria-label={`${text.removeCode} ${code}`} onClick={() => removeCode(code)}>{text.removeCode}</Button></div>)}
            {codes.length >= 3 ? <p>{text.codeLimit}</p> : promoOpen || codes.length ? <>
              <label>{text.code}<Input {...mark("code")} disabled={!!points || !!credit} autoFocus={promoOpen} autoComplete="off" maxLength={80} value={typedCode}
                onChange={(event) => { setTypedCode(event.target.value); fixed("code"); }}
                onKeyDown={(event) => { if (event.key === "Enter" && typedCode.trim()) { event.preventDefault(); addCode(); } }} /></label>{hint("code")}
              <Button type="button" variant="outline" disabled={!!points || !!credit || !typedCode.trim()} onClick={addCode}>{text.addCode}</Button>
            </> : <Button type="button" variant="link" disabled={!!points || !!credit} aria-expanded={false} onClick={() => setPromoOpen(true)}>{text.promos}</Button>}
          </>}
          {!!cart.lines.length && wallet && rewardTerms && <fieldset className="checkout-fields"><legend>{text.rewards}</legend>
            <p>{text.rewardBalance}: {rewardNumber(wallet.balance, locale)}</p>
            <WaitingPoints wallet={wallet} locale={locale} />
            <RewardRules terms={rewardTerms} locale={locale} />
            {pointCap < minimumPoints && !points ? <p>{text.rewardFew}</p> : <>
              <p>{text.rewardMost}: {rewardNumber(pointCap, locale)}</p>
              <label>{text.rewardPoints}<Input {...mark("points")} type="number" inputMode="numeric" min={rewardTerms.min_points} max={pointCap} disabled={pointsBlocked} value={rewardPoints} onChange={(event) => { setRewardPoints(event.target.value); fixed("points"); clearOffer(); }} /></label>{hint("points")}
              {(hasCode || !!points) && <p>{text.rewardOrCode}</p>}
            </>}
          </fieldset>}
          {!!cart.lines.length && credits.length > 0 && <fieldset className="checkout-fields"><legend>{text.tradeIn}</legend>{method !== "pickup" ? <p>{text.tradeInPickup}</p> : <>
            <label>{text.tradeIn}<NativeSelect {...mark("tradeIn")} value={tradeIn} disabled={hasCode || !!points} onChange={(event) => { setTradeIn(event.target.value); fixed("tradeIn"); clearOffer(); }}>
              <NativeSelectOption value="">{text.tradeInNone}</NativeSelectOption>
              {credits.map((row) => <NativeSelectOption key={row.id} value={row.id}>{row.bike} · {formatPrice(row.credit_vnd ?? 0, locale, "VND")}</NativeSelectOption>)}
            </NativeSelect></label>{hint("tradeIn")}
            <p>{text.tradeInOnly}</p><p>{handoverNote(locale, true, !!credit?.received_order_id)}</p>{bikeCount > 1 && <p>{text.tradeInReturn}</p>}</>}
          </fieldset>}
          <div className="toolbar"><Button type="button" variant="outline" onClick={() => goTo(0)}>{text.back}</Button>
            <Button type="submit" loading={waitingForPoints && wallet === undefined}
              disabled={waitingForPoints || problems.length > 0 || (hasGoods && method === "pickup" && (stores.length === 0 || (!!preview && !slots.length)))}>{text.review}</Button></div>
        </fieldset>
        {loadFailed && <p role="alert">{text.error}</p>}
      </form>}
      {step === 2 && quote && <form className="checkout-fields checkout-review" onSubmit={(event) => void pay(event)}>
        <div className="checkout-review-record"><p>{contact.name} · {contact.email} · {contact.phone}</p>
          <Button type="button" variant="link" disabled={busy || !!requestKey.current} onClick={() => goTo(0)}>{vi ? "Sửa thông tin liên hệ" : "Edit contact details"}</Button></div>
        {cart.lines.length > 0 && <div className="checkout-review-record">
          <p>{method === "pickup" ? `${text.pickup} · ${storeName(Number(store))}${slot ? ` · ${timestamp(slots.find((item) => item.id === Number(slot))!.starts_at, locale)}` : ""}` : `${text.delivery} · ${fullAddress}`}</p>
          <Button type="button" variant="link" disabled={busy || !!requestKey.current} onClick={() => goTo(1)}>{vi ? "Sửa cách nhận hàng" : "Edit fulfilment"}</Button>
        </div>}
        {quote.transfer_days && <p>{text.transfer(...quote.transfer_days)}</p>}
        {quote.delivery_routes.map((route) => {
          const estimate = quote.delivery_estimates?.find((row) => row.store_id === route.store_id);
          return <div key={route.store_id}>{estimate ? <>{text.estimateFrom} {storeName(route.store_id)}<DeliveryRange estimate={estimate} locale={locale} /></>
            : <>{text.promised} · <time dateTime={route.promised_on}>{day(route.promised_on, locale)}</time> · {text.sentFrom} {storeName(route.store_id)}</>}</div>;
        })}
        <ul className="cart-lines">{quote.allocations.map((line) => {
          const item = cart.lines.find((candidate) => candidate.sku === line.sku);
          const options = item && optionText(item.options, locale);
          return <li key={`${line.sku}:${line.store_id}`}>{(locale === "vi" ? item?.name_vi : item?.name_en) ?? line.sku} · {line.quantity} × {money(line.unit_minor)}{options && <small> · {options}</small>}{item && !item.includes_bike && <MisfitNote misfit={misfits?.get(item.product_slug ?? "")} locale={locale} />}</li>;
        })}{quote.services.map((service) => <li key={service.id}>{service.name} · {timestamp(service.starts_at, locale)} · {text.minutes((Date.parse(service.ends_at) - Date.parse(service.starts_at)) / 60_000)} · {money(service.net_minor)}<small> · {text.noShow}: {money(service.no_show_fee_minor)} · {text.remainder}: {money(service.no_show_refund_minor)}</small></li>)}</ul>
        {quote.services.length > 0 && <><p>{text.workshopTerms}</p><p>{text.refundTerms}</p><p>{text.complaints}</p><p>{text.goodsOnly}</p></>}
        <dl className="checkout-totals"><dt>{text.fee}</dt><dd>{money(quote.fee_minor)}</dd><dt>{text.discount}</dt><dd>{money(quote.discount_minor)}</dd>{!!quote.reward_minor && <><dt>{text.rewardDiscount}</dt><dd>{money(quote.reward_minor)}</dd></>}{!!quote.trade_in_minor && <><dt>{text.tradeInDiscount}</dt><dd>{money(quote.trade_in_minor)}</dd></>}{!quote.payment_method && !!quote.deposit_minor && <><dt><strong>{locale === "vi" ? "Đặt cọc, trả ngay bằng thẻ" : "Deposit, paid now by card"}</strong></dt><dd><strong>{money(quote.deposit_minor)}</strong></dd><dt>{locale === "vi" ? "Còn lại, trả tại cửa hàng" : "Rest, paid at the store"}</dt><dd>{money(quote.total_minor - quote.deposit_minor)}</dd></>}{!!quote.reward_earn_points && <><dt>{text.rewardEarn}</dt><dd>{rewardNumber(quote.reward_earn_points, locale)}</dd></>}{!!quote.point_offer && <><dt>{text.offerPoints}</dt><dd>{rewardNumber(quote.point_offer.points, locale)}</dd></>}</dl>
        {!quote.payment_method && !!quote.deposit_minor && <p className="notice" data-tone="info">{locale === "vi"
          ? "Đơn này vượt mức tối đa của một lần thanh toán bằng thẻ, nên bạn đặt cọc trước. Tiền đặt cọc được trừ vào giá đơn hàng. Cửa hàng giữ hàng 7 ngày kể từ khi nhận được tiền cọc. Nếu bạn hủy trước khi nhận hàng hoặc không đến nhận kịp, bạn được hoàn lại toàn bộ tiền đặt cọc."
          : "This order is above the most that one card payment allows, so you pay a deposit first. The deposit and the rest are in Vietnamese dong. The deposit is part of the price. The store holds the goods for 7 days from the moment the deposit is paid. If you cancel before pickup or do not collect in time, you get the whole deposit back."}</p>}
        {quote.currency === "USD" && quote.total_minor > 0 && <p className="notice" data-tone="info">{locale === "vi"
          ? `Toàn bộ ${money(quote.total_minor)} được trừ vào thẻ ngay, bằng đô la Mỹ.`
          : `The full amount of ${money(quote.total_minor)} is charged to your card now, in US dollars.`}</p>}
        {quote.rate_stale && <p>{text.stale}</p>}
        {currencyChanged && <p role="alert">{text.changed}</p>}
        <p>{text.expiry}: <time dateTime={quote.expires_at}>{timestamp(quote.expires_at, locale)}</time></p>
        {terms && <><p>{locale === "vi" ? terms.notice_vi : terms.notice_en}</p><label><input type="checkbox" required disabled={busy || !!requestKey.current} checked={consent} onChange={(event) => setConsent(event.target.checked)} />{text.consent}</label></>}
        {quote.total_minor > 0 && !requestKey.current && <CashChoice key={`${quote.cart_revision}:${cashAsked}`} locale={locale} method={!cart.lines.length ? undefined : method === "pickup" ? "cash_pickup" : "cash_delivery"}
          body={sameOffer(quote)} chosen={quote.payment_method} busy={busy || waitingForPoints} onChoose={(payment) => void choosePayment(payment)} onCardOff={() => setCardOff(true)} onDiscountRefused={showError} />}
        {cardMissing ? <p role="alert">{cardOff ? cashReason("card_off", locale) : text.cardUnavailable}</p> : quote.total_minor > 0 && !quote.payment_method && <><p>{text.reserved}</p>{quote.services.length > 0 && <p>{text.reservedVisit}</p>}{quote.delivery_routes.length > 0 && <p>{text.missedDelivery}</p>}{!embedded && <p>{testMode[locale]}</p>}</>}
        {quote.payment_method === "bank_transfer" && <>{quote.services.length > 0 && <p>{text.reservedVisit}</p>}{quote.delivery_routes.length > 0 && <p>{text.missedDelivery.replace("vào thẻ", "vào tài khoản ngân hàng").replace("your card", "your bank account")}</p>}<p>{locale === "vi" ? "Hàng và lịch được giữ trong 30 phút để bạn chuyển khoản. Đây là chế độ thử: đừng chuyển tiền thật." : "Stock and appointments are held for 30 minutes while you transfer. This is test mode: do not send real money."}</p></>}
        <dl className="checkout-totals checkout-final-total"><dt><strong>{text.total}</strong></dt><dd><strong>{money(quote.total_minor)}</strong></dd></dl>
        <div className="toolbar"><Button type="button" variant="outline" disabled={busy || !!requestKey.current} onClick={() => goTo(1)}>{text.back}</Button>
          {!(cardMissing && (cardOff || embedded)) && <Button type="submit" disabled={busy || waitingForPoints || currencyChanged || cardMissing || (!!terms && !consent)}>{quote.payment_method === "bank_transfer" ? locale === "vi" ? "Đặt hàng và xem mã QR" : "Place order and show the QR code" : quote.payment_method ? locale === "vi" ? "Đặt hàng, trả tiền khi nhận" : "Place order, pay on receipt" : quote.total_minor === 0 ? text.free : text.pay}</Button>}</div>
      </form>}
    </>}
    {busy && <p role="status">{text.loading}</p>}
    </>}
      </div>
    </div>
    <CheckoutPolicies locale={locale} disclosure={embedded} />
  </section>;
}
