import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { formatPrice, type Locale } from "./api";
import { CashInput } from "./cash-input";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { ConfirmButton } from "./confirm-button";
import { cashDigits, groupDigits } from "./counter-cart";
import { LoadStatus } from "./staff-desk-controls";
import { request, RequestError, useAdminData } from "./staff-request";
import { WaitButton } from "./states";
import "./counter.css";

type Line = { kind: "labour" | "part"; description: string; amount_vnd: number };
type Quote = { lines: Line[]; total_vnd: number; payment?: string; order_id?: string | null; work_booking_id?: string | null; work_revision?: number | null; payment_untracked?: boolean };
type Sold = { order_id: string; total_minor: number; received_minor: number; change_minor: number };
type Props = { locale: Locale; admin: boolean; visit: string; store: number; quote: Quote; reload: () => Promise<void> };

const problems: Record<string, [string, string]> = {
  till_closed: ["Ca bán hàng đã đóng. Hãy mở ca trước khi thu tiền.", "The shift is closed. Open a shift before you take cash."],
  cash_short: ["Khách đưa chưa đủ tiền.", "The cash received is less than the total."],
  repair_paid: ["Tiền sửa xe này đã được thu. Đừng thu thêm.", "This repair is already paid. Do not take the cash again."],
  repair_not_approved: ["Khách chưa duyệt báo giá mới nhất.", "The customer has not approved the newest quote."],
  repair_not_finished: ["Xe chưa sửa xong.", "The repair is not finished."],
  repair_payment_untracked: ["Lúc sửa xong xe này, Tori chưa ghi nhận việc thu tiền sửa xe.", "When this repair was finished, Tori did not record repair payments yet."],
  repair_nothing_due: ["Không có khoản nào phải thu.", "There is nothing to pay."],
  booking_changed: ["Lần thu này vừa được người khác xử lý. Hãy xem trạng thái mới.", "Someone else has just handled this payment. See its new state."],
  booking_correction_unavailable: ["Lần thu này đã được hủy trước đó.", "This payment was already cancelled."],
};

/** The cash for a finished repair: what is due, what was paid, and the way back from a wrong entry. */
export function RepairPayment({ locale, admin, visit, store, quote, reload }: Props) {
  const vi = locale === "vi";
  const money = (value: number) => formatPrice(value, locale, "VND");
  const total = quote.total_vnd;
  const open = quote.payment === "due" || quote.payment === "refunded";
  const [tries, setTries] = useState(0);
  const till = useAdminData<{ shift: object | null }>(open ? `/admin/till/${store}?v=${tries}` : null);
  const [received, setReceived] = useState("");
  const [sold, setSold] = useState<Sold>();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const replay = useRef<{ cash: number; key: string } | null>(null);
  const done = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (sold) done.current?.focus(); }, [sold]);
  const cash = Number(cashDigits(received));
  const change = received ? cash - total : undefined;

  async function send(callback: () => Promise<void>) {
    setBusy(true);
    setProblem("");
    try {
      await callback();
    } catch (failure) {
      const known = failure instanceof RequestError && failure.status < 500;
      const words = known && problems[failure.code ?? ""];
      setProblem(words ? words[vi ? 0 : 1] : known ? vi ? "Chưa ghi nhận được. Hãy tải lại trang rồi thử lại." : "This was not recorded. Reload the page and try again."
        : vi ? "Chưa rõ đã ghi nhận hay chưa. Hãy bấm lại với đúng số tiền này: hệ thống không ghi hai lần." : "It is not known whether this was recorded. Press again with the same amount: it is never recorded twice.");
      setTries((value) => value + 1);
      if (known) await reload().catch(() => {});
    } finally {
      setBusy(false);
    }
  }

  const pay = () => send(async () => {
    // The same cash sent again after a lost answer must not become a second payment.
    if (replay.current?.cash !== cash) replay.current = { cash, key: crypto.randomUUID() };
    const sale = await request<Sold>(`/admin/bookings/${visit}/payment`, {
      method: "POST", headers: { "Idempotency-Key": replay.current.key }, body: JSON.stringify({ received_minor: cash }),
    });
    replay.current = null;
    setReceived("");
    setSold(sale);
    await reload().catch(() => {});
  });

  const undo = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const reason = new FormData(event.currentTarget).get("reason");
    void send(async () => {
      await request(`/admin/bookings/${quote.work_booking_id}/correct`, { method: "POST", body: JSON.stringify({ revision: quote.work_revision, reason }) });
      setSold(undefined);
      await reload();
    });
  };

  return <section className="workshop-panel w-full" aria-labelledby="repair-payment">
    <h3 id="repair-payment" ref={done} tabIndex={-1}>{sold ? vi ? "Đã thu tiền sửa xe" : "Repair payment recorded" : quote.payment_untracked ? vi ? "Tiền sửa xe" : "Repair payment" : vi ? "Thu tiền sửa xe" : "Take the repair payment"}</h3>
    {sold && <p className="counter-total w-full">{vi ? "Tiền thối lại" : "Change"} <strong>{money(sold.change_minor)}</strong></p>}
    <ul className="counter-lines w-full">{quote.lines.map((line, index) => <li key={index}>
      <div><strong>{line.description}</strong><small>{line.kind === "labour" ? vi ? "Công sửa" : "Labour" : vi ? "Phụ tùng" : "Part"}</small></div>
      <span className="tabular-nums">{money(line.amount_vnd)}</span>
    </li>)}</ul>
    <p className="counter-total w-full">{vi ? "Tổng" : "Total"} <strong>{money(total)}</strong></p>
    {!total && <p>{vi ? "Không có khoản nào phải thu." : "There is nothing to pay."}</p>}
    {quote.payment_untracked && <p role="note">{problems.repair_payment_untracked[vi ? 0 : 1]}</p>}
    {quote.payment === "paid" && <p role="status"><strong>{vi ? "Đã thu" : "Paid"}</strong>{sold && <> · {vi ? "khách đưa" : "received"} {money(sold.received_minor)}</>}</p>}
    {quote.payment === "refund_due" && <p role="status">{vi ? `Đã hủy lần thu này. Hãy mở đơn hàng để ghi nhận đã trả lại khách ${money(total)}. Sau đó mới thu lại được.` : `This payment was cancelled. Open the order to record that ${money(total)} was paid back. Only then can the repair be paid again.`}</p>}
    {quote.payment === "refunded" && <p role="status">{vi ? "Lần thu trước đã được hoàn tiền. Nếu khách trả lại, hãy thu tiền ở dưới." : "The earlier payment was refunded. If the customer pays after all, take the payment below."}</p>}
    {quote.order_id && <div className="workshop-actions">
      <Button render={<Link to={`/admin/orders/${quote.order_id}/receipt`} />} variant={sold ? "default" : "outline"}>{vi ? "In phiếu" : "Print receipt"}</Button>
      <Button render={<Link to={`/admin/orders/${quote.order_id}`} />} variant="outline">{vi ? "Mở đơn hàng" : "Open the order"}</Button>
    </div>}
    {open && !till.data && <LoadStatus locale={locale} error={till.error} />}
    {open && till.data && !till.data.shift && <p role="note">{vi ? "Chưa thu được tiền: cửa hàng chưa mở ca bán hàng." : "Payment is not possible yet: the store has no open shift."} <Link to="/admin/counter">{vi ? "Mở ca" : "Open a shift"}</Link></p>}
    {open && till.data?.shift && <form className="workshop-form grid w-full gap-3" onSubmit={(event) => event.preventDefault()}>
      <div className="workshop-actions items-end">
        <div className="grid gap-1"><CashInput locale={locale} name="received" label={vi ? "Khách đưa (₫)" : "Cash received (₫)"} value={received} setValue={setReceived} /></div>
        <Button type="button" variant="outline" onClick={() => setReceived(groupDigits(String(total), locale))}>{vi ? "Đưa đủ" : "Exact cash"}</Button>
      </div>
      <p className="counter-total" aria-live="polite">{change !== undefined && change < 0 ? vi ? "Còn thiếu" : "Still missing" : vi ? "Thối lại" : "Change"} <strong>{change === undefined ? "—" : money(Math.abs(change))}</strong></p>
      <div><ConfirmButton locale={locale} disabled={busy || change === undefined || change < 0} label={vi ? "Thu tiền" : "Take payment"}
        title={vi ? `Đã nhận ${money(cash)} tiền mặt?` : `Is ${money(cash)} in cash received?`}
        text={vi ? `Tổng ${money(total)}, thối lại ${money(change ?? 0)}. Hệ thống ghi một đơn đã trả tiền; phụ tùng không bị trừ kho lần nữa.` : `Total ${money(total)}, change ${money(change ?? 0)}. A paid order is recorded; the parts are not taken from stock again.`}
        onConfirm={() => void pay()} /></div>
    </form>}
    {quote.payment === "paid" && (admin ? <details className="w-full"><summary>{vi ? "Ghi nhầm? Hoàn tiền" : "Wrong entry? Refund it"}</summary>
      <form className="workshop-form mt-3 grid gap-3" onSubmit={undo}>
        <p>{vi ? `Hoàn lại đủ ${money(total)}. Phụ tùng vẫn ở trên xe và không trở về kho; công việc vẫn là đã sửa xong. Khi khách đã nhận lại tiền, bạn thu lại được.` : `The full ${money(total)} goes back. The parts stay on the bike and do not return to stock; the work stays finished. Once the money is back with the customer, the repair can be paid again.`}</p>
        <Label>{vi ? "Lý do" : "Reason"}<Input name="reason" required maxLength={500} pattern=".*\S.*" title={vi ? "Hãy ghi lý do." : "Enter a reason."} /></Label>
        <div><WaitButton type="submit" variant="outline" busy={busy}>{vi ? "Hủy lần thu này" : "Cancel this payment"}</WaitButton></div>
      </form></details> : <p role="note">{vi ? "Ghi nhầm? Hãy báo quản trị viên để hoàn tiền." : "Wrong entry? Tell an admin, who can refund it."}</p>)}
    {problem && <p role="alert">{problem}</p>}
  </section>;
}
