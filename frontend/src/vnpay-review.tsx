import { formatPrice } from "./api";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";

export interface VnpayReview {
  payment_method: string;
  payment_reviews: string[];
  payment_debits?: { number: string; provider_amount: string; bank_reference: string; reason: string; final: boolean; recorded_at: string }[];
  vnpay_refunds?: { id: string; amount_minor: number; status: string; review_reason: string | null; generation: number; attempt_status: string | null }[];
}
interface Props { data: VnpayReview; locale: Locale; admin: boolean; busy: boolean; label: (reason: string) => string; send: (body: object) => void }

/** Sends back exactly what this page showed, so the server can refuse a decision about something newer. */
function Decide({ seen, help, button, vi, busy, transaction, send }: { seen: object; help: string; button: string; vi: boolean; busy: boolean; transaction?: boolean; send: Props["send"] }) {
  return <form className="staff-actions" aria-label={button} onSubmit={(event) => {
    event.preventDefault();
    send({ ...seen, ...Object.fromEntries(new FormData(event.currentTarget)) });
  }}>
    <p className="basis-full">{help}</p>
    {transaction && <label>{vi ? "Mã giao dịch hoàn tiền ở VNPay" : "VNPay refund transaction number"}<input name="transaction" required inputMode="numeric" pattern="[1-9][0-9]{0,19}" /></label>}
    <label>{vi ? "Lý do" : "Reason"}<input name="note" required minLength={3} maxLength={500} /></label>
    <Button type="submit" disabled={busy}>{button}</Button>
  </form>;
}

export function VnpayReviewPanel({ data, locale, admin, busy, label, send }: Props) {
  const vi = locale === "vi";
  const form = { vi, busy, send };
  const stuck = data.payment_method === "vnpay" && data.payment_reviews.filter((reason) => reason === "payment_unresolved" || reason === "invalid_provider_record");
  const debits = data.payment_debits ?? [];
  const refunds = data.vnpay_refunds ?? [];
  if (!debits.length && !(admin && ((stuck && stuck.length) || refunds.length))) return null;
  return <section className="admin-panel"><h2>{vi ? "Tiền ở VNPay cần xử lý" : "Money at VNPay to deal with"}</h2>
    {!!debits.length && <ul>{debits.map(({ recorded_at, ...debit }) => <li key={`${debit.number}:${debit.provider_amount}:${debit.bank_reference}`}>
      {vi ? "Mã giao dịch" : "Transaction"} <strong>{debit.number || "?"}</strong>{debit.bank_reference && ` · ${vi ? "mã ngân hàng" : "bank reference"} ${debit.bank_reference}`} · {debit.provider_amount === "0" ? "?" : formatPrice(Number(debit.provider_amount) / 100, locale, "VND")} · {label(debit.reason)} · <time dateTime={recorded_at}>{new Date(recorded_at).toLocaleString(locale, { timeZone: "Asia/Ho_Chi_Minh" })}</time>
      {admin && <Decide {...form} seen={{ action: "debit", ...debit }} button={vi ? "Đánh dấu đã xử lý" : "Mark as dealt with"}
        help={vi ? "Chỉ bấm sau khi đã hoàn hoặc từ chối khoản này trên trang VNPay. Tori không tự hoàn khoản này." : "Only after you refunded or rejected this money in VNPay's portal. Tori does not refund it by itself."} />}
    </li>)}</ul>}
    {admin && refunds.map((refund) => {
      const seen = { refund_id: refund.id, status: refund.status, generation: refund.generation, attempt_status: refund.attempt_status };
      return <div key={refund.id}><h3>{vi ? "Hoàn tiền" : "Refund"} {formatPrice(refund.amount_minor, locale, "VND")} · {refund.review_reason ? label(refund.review_reason) : vi ? "Đang chờ gửi" : "Waiting to be sent"}</h3>
        {(refund.status === "needs_review" || !refund.generation) && <Decide {...form} transaction seen={{ action: "refund_done", ...seen }} button={vi ? "Ghi nhận đã hoàn" : "Record as refunded"}
          help={vi ? "Khi trang VNPay cho thấy khoản này đã hoàn xong." : "When VNPay's portal shows this refund as completed."} />}
        {refund.status === "needs_review" && refund.review_reason !== "refund_number_taken" && <Decide {...form} seen={{ action: "refund_retry", ...seen }} button={vi ? "Gửi lại yêu cầu hoàn" : "Send the refund again"}
          help={vi ? "Chỉ khi VNPay xác nhận chưa có và sẽ không có khoản hoàn này. Nếu không, khách có thể được hoàn hai lần." : "Only when VNPay confirms that this refund does not exist and will not be processed. Otherwise the customer can be refunded twice."} />}
      </div>;
    })}
    {admin && stuck && stuck.map((reason) => <div key={reason}><h3>{label(reason)}</h3>
      {reason === "invalid_provider_record" && <Decide {...form} seen={{ action: "checked", reason }} button={vi ? "Đã đối chiếu" : "Mark as compared"}
        help={vi ? "Khi đơn hàng khớp với trang VNPay." : "When the order matches VNPay's portal."} />}
      <Decide {...form} seen={{ action: "close", reason }} button={vi ? "Đóng đơn chưa thanh toán" : "Close the unpaid order"}
        help={vi ? "Khi trang VNPay không có khoản tiền nào cho đơn này và đã quá hạn trả tiền hơn một giờ. Tiền đến sau đó sẽ được hoàn toàn bộ." : "When VNPay's portal has no money for this order and the payment link ended more than an hour ago. Money that arrives later is refunded in full."} />
    </div>)}
  </section>;
}
