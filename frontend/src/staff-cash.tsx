import { useEffect, useRef, useState } from "react";
import type { SubmitEvent } from "react";
import { formatPrice, orderCode, type Locale } from "./api";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { request, RequestError } from "./staff-request";

type CashOrder = {
  cash?: { state: string; amount_minor: number; deposit_minor?: number } | null;
  cash_deadline?: string | null;
  /** The old bike that pays for a part of the new one. */
  trade_in?: { received_order_id?: string | null } | null;
  refunds?: { status: string }[];
  /** Sent to an administrator only: nobody else may pay cash back. */
  cash_refunds?: { id: string; amount_minor: number; status: string }[];
  pickup: { state: string } | null;
  shipments: { id: string; status: string; tracking?: string | null; cash_delivery_attempts?: number }[];
};
/** Stands where staff otherwise confirm the old bike. Plain text: the order may belong to another store. */
export function ReceivedBike({ order, locale }: { order: string; locale: Locale }) {
  return <p>{locale === "vi" ? "Đã nhận xe cũ cùng đơn" : "Old bike already received with order"} <span className="staff-id">{orderCode(order)}</span></p>;
}

type Question = { action: string; body: object; label: string; title: string; text: string; done: string };

const unknown = { vi: "Chưa biết đã ghi nhận hay chưa. Hãy ghi lại lần nữa: tiền không bị ghi hai lần.", en: "It is not known whether this was recorded. Record it again: the money is not counted twice." };
export const refusals: Record<string, { vi: string; en: string }> = {
  cash_deadline_passed: { vi: "Đã quá hạn nhận hàng nên đơn này không thu tiền được nữa. Đừng giao hàng.", en: "The time to collect this order has passed, so its cash can no longer be taken. Do not hand over the items." },
  cash_amount_mismatch: { vi: "Số tiền trên trang không khớp với đơn. Hãy xem lại số tiền rồi ghi lại.", en: "The amount on this page does not match the order. Check the amount, then record it again." },
  trade_in_check_required: { vi: "Đơn này có khoản thu cũ. Hãy xem xe cũ và đánh dấu ô trước khi thu tiền.", en: "This order has a trade-in credit. Check the old bike and tick the box before you take the cash." },
  pickup_not_ready: { vi: "Đơn này không còn chờ khách nhận. Có thể một đồng nghiệp đã ghi nhận rồi.", en: "This order is no longer waiting for the customer. A colleague may have recorded it already." },
  shipment_not_deliverable: { vi: "Kiện hàng này không còn chờ thu tiền. Có thể một đồng nghiệp đã ghi nhận rồi.", en: "This parcel is no longer waiting for its cash. A colleague may have recorded it already." },
  delivery_attempt_recorded: { vi: "Lần giao này đã được ghi nhận rồi. Hãy xem số lần giao hiện tại.", en: "This visit has already been recorded. Check the current number of visits." },
  new_trip_required: { vi: "Lần giao này đã được ghi nhận rồi. Hãy bắt đầu giao lại trước khi ghi nhận thêm một lần không gặp khách.", en: "This visit has already been recorded. Start the delivery again before you record another missed visit." },
  cash_return_unavailable: { vi: "Kiện hàng này không đang trên đường về cửa hàng. Có thể một đồng nghiệp đã nhận lại rồi.", en: "This parcel is not on its way back to the store. A colleague may have taken it back already." },
  cash_method_mismatch: { vi: "Đơn này không trả tiền mặt theo cách này. Hãy xem lại cách nhận hàng.", en: "This order is not paid in cash this way. Check how the customer receives it." },
  order_not_accepted: { vi: "Đơn này không còn hiệu lực. Đừng thu tiền và đừng giao hàng.", en: "This order is no longer active. Do not take cash or hand over the items." },
  goods_needed_by_booking: { vi: "Lịch hẹn xưởng còn cần món hàng trong đơn này. Hãy hoàn tất lịch hẹn trước.", en: "A workshop booking still needs an item of this order. Finish the booking first." },
  fit_withdrawal_unresolved: { vi: "Lịch hẹn xưởng của món hàng này có thông báo về độ tương thích chưa xử lý. Hãy xử lý thông báo trước.", en: "The workshop booking for this item has an open notice about its fit. Resolve the notice first." },
  cash_refund_not_due: { vi: "Khoản này đã được trả lại rồi. Đừng trả thêm cho khách.", en: "This refund has already been paid back. Do not pay the customer again." },
  cash_refund_not_found: { vi: "Không tìm thấy khoản phải trả lại này. Đừng trả tiền cho khách.", en: "This refund was not found. Do not pay the customer." },
  idempotency_conflict: { vi: "Lần ghi này trùng mã với một lần khác. Hãy tải lại trang rồi xem đơn trước khi ghi lại.", en: "This record clashes with another one. Reload the page and check the order before you record it again." },
  fulfilment_not_found: { vi: "Đơn này không thuộc cửa hàng của bạn. Hãy nhờ cửa hàng của đơn ghi nhận.", en: "This order does not belong to your store. Ask the store of the order to record it." },
  order_not_found: { vi: "Không tìm thấy đơn này ở cửa hàng của bạn.", en: "This order was not found at your store." },
  session_required: { vi: "Phiên đăng nhập đã hết. Hãy đăng nhập lại rồi ghi nhận.", en: "Your session has ended. Sign in again, then record it." },
  staff_access_required: { vi: "Tài khoản của bạn không có quyền ghi nhận tiền mặt.", en: "Your account may not record cash." },
};
const other = { vi: "Chưa ghi nhận được. Hãy tải lại trang rồi thử lại.", en: "This was not recorded. Reload the page, then try again." };

/** The cash of one order: what is due, and what happened at the counter or at the door. Each record is asked for twice. After a `missed` ride the next miss waits for a new ride. */
export function StaffCash({ locale, path, order, missed, reload }: { locale: Locale; path: string; order: CashOrder; missed?: boolean; reload: () => Promise<void> }) {
  const vi = locale === "vi";
  const [question, setQuestion] = useState<Question>();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [oldBikeChecked, setOldBikeChecked] = useState(false);
  const [reference, setReference] = useState("");
  const [note, setNote] = useState<{ text: string; refused?: boolean }>();
  const line = useRef<HTMLParagraphElement>(null);
  // `busy` reaches the button only with the next drawing; the second press of a double press comes before it.
  const sending = useRef(false);
  // The same record keeps its key, so the server counts a repeated one once.
  const attempt = useRef({ record: "", key: "" });
  useEffect(() => { if (note) line.current?.focus(); }, [note]);
  const { cash, pickup } = order;
  if (!cash) return null;
  const parcel = order.shipments[0];
  const amount = formatPrice(cash.amount_minor, locale, "VND");
  const due = cash.state === "cash_due";
  const back = cash.state === "void" && parcel?.status === "returning";
  const atDoor = due && parcel?.status === "shipped";
  // Without a number the parcel left on a simulated ride, whose card shows the customer the reason.
  const ride = atDoor && !parcel.tracking;
  const atCounter = due && pickup?.state === "booked";
  const text = note?.text ?? (cash.state === "cash_received" ? vi ? `Đã thu ${amount} tiền mặt.` : `${amount} received in cash.` : undefined);
  if (!due && !back && !text) return null;
  const action = pickup ? "/cash/pickup" : `/shipments/${parcel?.id}/cash`;

  const ask = (next: Question) => { setQuestion(next); setOpen(true); };

  async function send({ action, body, done }: Question) {
    if (sending.current) return;
    sending.current = true;
    setOpen(false);
    setBusy(true);
    setNote(undefined);
    const record = `${action} ${JSON.stringify(body)}`;
    if (attempt.current.record !== record) attempt.current = { record, key: crypto.randomUUID() };
    try {
      await request(`${path}${action}`, { method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": attempt.current.key } });
      // It is recorded even if the page cannot show it yet.
      await reload().catch(() => {});
      setNote({ text: done });
    } catch (caught) {
      const answered = caught instanceof RequestError && caught.status < 500;
      if (answered) await reload().catch(() => {});
      setNote({ text: (answered ? refusals[caught.code ?? ""] ?? other : unknown)[locale], refused: true });
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const reason = String(form.get("reason")).trim();
    const label = event.nativeEvent.submitter?.textContent ?? "";
    const pressed = (event.nativeEvent.submitter as HTMLButtonElement | null)?.value;
    const cancelled = cash?.deposit_minor
      ? vi ? "đơn bị hủy, toàn bộ tiền đặt cọc được hoàn về thẻ" : "the order is cancelled and the whole deposit goes back to the card"
      : vi ? "đơn bị hủy, khách không phải trả tiền" : "the order is cancelled and the customer has nothing to pay";
    if (pressed === "return") return ask({ action, label, body: { action: "return", condition: form.get("condition"), reason },
      title: vi ? "Kiện hàng đã về cửa hàng?" : "Is the parcel back at the store?",
      text: form.get("condition") === "saleable" ? vi ? "Hàng được nhập lại kho để bán." : "The items go back into stock for sale." : vi ? "Hàng được để riêng, không bán." : "The items are set aside and not sold.",
      done: vi ? "Đã ghi nhận kiện hàng về cửa hàng." : "The parcel is recorded as back at the store." });
    if (pressed === "absent") return ask({ action, label, body: { action: "absent", failed_attempts: parcel.cash_delivery_attempts ?? 0, reason },
      title: vi ? "Ghi nhận không gặp khách?" : "Record that the customer was missed?",
      text: parcel.cash_delivery_attempts ? vi ? `Đây là lần thứ hai: ${cancelled}. Kiện hàng phải về cửa hàng.` : `This is the second time: ${cancelled}. The parcel must come back to the store.` : vi ? "Kiện hàng sẽ được giao thêm một lần nữa." : "The parcel will be delivered one more time.",
      done: vi ? "Đã ghi nhận không gặp khách." : "The missed visit is recorded." });
    ask({ action, label, body: { action: "refuse", reason },
      title: vi ? "Ghi nhận khách từ chối?" : "Record that the customer refused?",
      text: vi ? `Không thu tiền: ${cancelled}. ${pickup ? "Hàng được nhập lại kho." : "Kiện hàng phải về cửa hàng."}` : `No cash is taken: ${cancelled}. ${pickup ? "The items go back into stock." : "The parcel must come back to the store."}`,
      done: vi ? "Đã ghi nhận khách từ chối." : "The refusal is recorded." });
  }

  const receivedWith = order.trade_in?.received_order_id;
  const checkBike = !!order.trade_in && !receivedWith;
  const owed = order.cash_refunds?.filter(({ status }) => status === "cash_due") ?? [];
  const received = vi ? `Đã thu ${amount}` : `Received ${amount}`;
  return <section className="desk-order-cash" aria-labelledby="staff-cash">
    <h3 id="staff-cash" tabIndex={-1}>{vi ? "Tiền mặt" : "Cash"}</h3>
    {due && <p className="text-2xl font-semibold">{cash.deposit_minor ? vi ? "Đã đặt cọc · Cần thu" : "Deposit paid · Collect" : vi ? "Chưa thanh toán · Cần thu" : "Unpaid · Collect"} {amount}</p>}
    {!!cash.deposit_minor && <p>{vi ? "Tổng đơn hàng" : "Order total"}: {formatPrice(cash.amount_minor + cash.deposit_minor, locale, "VND")} · {vi ? "Đã đặt cọc bằng thẻ" : "Deposit paid by card"}: {formatPrice(cash.deposit_minor, locale, "VND")}</p>}
    {due && <p>{vi ? "Phải thu tiền mặt trước khi giao hàng." : "Take the cash before handing over the items."}</p>}
    {atCounter && order.cash_deadline && <p>{vi ? "Khách nhận hàng chậm nhất" : "The customer must collect by"} <time dateTime={order.cash_deadline}>{new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(order.cash_deadline))}</time></p>}
    {due && parcel?.status === "preparing" && <p>{vi ? "Hãy xác nhận gửi kiện hàng trước." : "Dispatch the parcel first."}</p>}
    {text && <p ref={line} tabIndex={-1} role={note?.refused ? "alert" : "status"}>{text}</p>}
    {(atCounter || atDoor) && <div className="staff-actions">
      {!!cash.deposit_minor && <Label className="grow">{vi ? "Mã phiếu thu (không bắt buộc)" : "Payment reference (optional)"}<Input value={reference} maxLength={180} onChange={(event) => setReference(event.target.value)} /></Label>}
      {receivedWith && <ReceivedBike order={receivedWith} locale={locale} />}
      {checkBike && <label><input type="checkbox" checked={oldBikeChecked} onChange={(event) => setOldBikeChecked(event.target.checked)} /> {vi ? "Khách đã mang xe cũ đến và xe đúng như báo giá" : "The old bike is here and matches the quote"}</label>}
      <Button type="button" disabled={busy || checkBike && !oldBikeChecked} onClick={() => ask({ action, body: { action: "collect", amount_minor: cash.amount_minor, ...(reference.trim() && { reference: reference.trim() }), ...(checkBike && { trade_in_confirmed: true }) }, label: received,
      title: vi ? `Đã nhận đủ ${amount} tiền mặt?` : `Is the full ${amount} in cash received?`,
      text: pickup ? vi ? "Đơn được ghi là đã trả tiền và khách đã nhận hàng. Không sửa lại được." : "The order is recorded as paid and collected. This cannot be undone." : vi ? "Đơn được ghi là đã trả tiền và kiện hàng được ghi là đã giao. Không sửa lại được." : "The order is recorded as paid and the parcel as delivered. This cannot be undone.",
      done: vi ? `Đã thu ${amount} tiền mặt.` : `${amount} received in cash.` })}>{vi ? `Thu ${amount} tiền mặt` : `Collect ${amount} in cash`}</Button></div>}
    {(atCounter || atDoor || back) && <form key={`${parcel?.status} ${parcel?.cash_delivery_attempts}`} className="staff-actions" onSubmit={submit}>
      {back && <Label>{vi ? "Tình trạng hàng" : "Condition of the items"}<NativeSelect name="condition" required defaultValue="">
        <NativeSelectOption value="" disabled>{vi ? "Chọn một mục" : "Choose an option"}</NativeSelectOption>
        <NativeSelectOption value="saleable">{vi ? "Còn tốt, bán được" : "Good, can be sold"}</NativeSelectOption>
        <NativeSelectOption value="quarantine">{vi ? "Để riêng, không bán" : "Set aside, not for sale"}</NativeSelectOption>
      </NativeSelect></Label>}
      <Label className="grow">{back ? vi ? "Lý do" : "Reason" : atDoor ? vi ? "Lý do không giao được" : "Reason it was not delivered" : vi ? "Lý do khách từ chối" : "Reason the customer refused"}<Input name="reason" required maxLength={500} pattern=".*\S.*" title={vi ? "Hãy ghi lý do." : "Enter a reason."} aria-describedby={ride ? "staff-cash-reason" : undefined} /></Label>
      {back ? <Button type="submit" value="return" disabled={busy}>{vi ? "Đã nhận lại kiện hàng" : "Parcel is back"}</Button> : <>
        {atDoor && !missed && <Button type="submit" value="absent" variant="outline" disabled={busy}>{vi ? "Không gặp khách" : "Customer missed"}</Button>}
        <Button type="submit" value="refuse" variant="outline" disabled={busy}>{vi ? "Khách từ chối" : "Customer refused"}</Button></>}
      {ride && <small id="staff-cash-reason" className="basis-full">{missed ? vi ? "Muốn ghi nhận thêm một lần không gặp khách, hãy bắt đầu giao lại trước." : "To record another missed visit, start the delivery again first." : vi ? "Nếu không gặp khách, khách sẽ thấy lý do này." : "If the customer was missed, they see this reason."}</small>}
    </form>}
    {owed.map((refund) => {
      const sum = formatPrice(refund.amount_minor, locale, "VND");
      const label = vi ? `Xác nhận đã trả lại ${sum}` : `Confirm ${sum} paid back`;
      return <div key={refund.id}>
        <p className="text-2xl font-semibold">{vi ? "Cần trả lại khách" : "Pay back to the customer"} {sum}</p>
        <div className="staff-actions"><Button type="button" disabled={busy} onClick={() => ask({ action: `/cash/refunds/${refund.id}/pay`, body: { amount_minor: refund.amount_minor }, label,
          title: vi ? `Đã trả lại khách đủ ${sum} tiền mặt?` : `Has the customer received the full ${sum} in cash?`,
          text: vi ? "Khoản này được ghi là đã hoàn tiền. Không sửa lại được." : "The refund is recorded as paid. This cannot be undone.",
          done: vi ? `Đã trả lại khách ${sum} tiền mặt.` : `${sum} paid back in cash.` })}>{label}</Button></div>
      </div>;
    })}
    {!owed.length && order.refunds?.some(({ status }) => status === "cash_due") && <p role="note">{vi ? "Còn khoản tiền mặt phải trả lại khách. Hãy báo cho quản trị viên. Đừng tự trả tiền cho khách." : "Cash is still owed to the customer. Tell an admin. Do not repay the customer yourself."}</p>}
    <AlertDialog open={open} onOpenChange={setOpen}>
      {question && <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{question.title}</AlertDialogTitle>
          <AlertDialogDescription>{question.text}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{vi ? "Hủy" : "Cancel"}</AlertDialogCancel>
          <AlertDialogAction type="button" onClick={() => void send(question)}>{question.label}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>}
    </AlertDialog>
  </section>;
}
