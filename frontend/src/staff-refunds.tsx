import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { formatPrice, type Currency, type Locale } from "./api";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { ConfirmButton } from "./confirm-button";
import { LoadStatus, PageButtons } from "./staff-desk-controls";
import { reviewReasons } from "./staff-orders";
import { statusLabel } from "./staff-status";
import { request, RequestError, useAdminData } from "./staff-request";

type Held = { id: string; order_id: string; amount_minor: number; currency: Currency; reason: string; can_settle: boolean };
type Sent = { path: "retry" | "paid-by-hand"; body?: object; key: string };

// The server's page size: refunds that wait for a person come first.
const pageSize = 50;

const problems: Record<string, [string, string]> = {
  refund_not_held: ["Khoản này không còn chờ xử lý: đã có người xử lý, hoặc cửa hàng đang tự gửi. Đừng trả tiền cho khách. Xem Nhật ký thay đổi để biết ai đã làm.", "This refund no longer waits for you: someone handled it, or the shop is sending it. Do not pay the customer. The change log says who did it."],
  refund_check_failed: ["Chưa hỏi được Stripe nên chưa thay đổi gì. Đừng trả tiền cho khách. Hãy thử lại sau.", "Stripe could not be asked, so nothing changed. Do not pay the customer. Try again later."],
  refund_amount_mismatch: ["Số tiền đã thay đổi nên chưa thay đổi gì. Hãy xem lại số tiền.", "The amount is different now, so nothing changed. Check the amount again."],
};

function PaidByHand({ row, amount, locale, busy, onConfirm }: { row: Held; amount: string; locale: Locale; busy: boolean; onConfirm: (reason: string) => void }) {
  const vi = locale === "vi";
  const [reason, setReason] = useState<string>();
  const label = vi ? "Đóng khoản này để tự trả" : "Close it and pay by hand";
  function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setReason(String(new FormData(event.currentTarget).get("reason")).trim());
  }
  return <form className="grid gap-2" onSubmit={ask}>
    <Label className="grid gap-1">{vi ? "Trả bằng cách nào, vì sao" : "How you will pay, and why"}
      <Input name="reason" required maxLength={500} pattern=".*\S.*" aria-describedby={`${row.id}-hint`} /></Label>
    <p id={`${row.id}-hint`}>{vi ? "Ghi vào nhật ký. Đừng ghi số tài khoản hay số thẻ." : "Kept in the change log. Leave out account and card numbers."}</p>
    <div><Button type="submit" variant="outline" disabled={busy}>{label}</Button></div>
    <AlertDialog open={reason !== undefined} onOpenChange={(open) => { if (!open) setReason(undefined); }}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{vi ? `Bạn sẽ tự trả ${amount} cho khách?` : `Will you pay the customer ${amount} yourself?`}</AlertDialogTitle>
          <AlertDialogDescription>{vi ? "Cửa hàng sẽ không bao giờ gửi khoản này nữa, và khách sẽ thấy là đã hoàn tiền. Không thể hoàn tác. Chỉ trả tiền sau khi trang này báo đã đóng." : "The shop will never send this refund again, and the customer will see it as done. This cannot be undone. Pay only after this page says it is closed."}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{vi ? "Hủy" : "Cancel"}</AlertDialogCancel>
          <AlertDialogAction type="button" onClick={() => { setReason(undefined); onConfirm(reason!); }}>{label}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  </form>;
}

export function StaffRefunds({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; order?: string; log?: boolean }>();
  const [offset, setOffset] = useState(0);
  const { data, error } = useAdminData<Held[]>(`/admin/refunds?offset=${offset}&v=${version}`);
  const status = useRef<HTMLDivElement>(null);
  // A click without an answer is sent again as it was, so the server knows it is the same one.
  const unanswered = useRef(new Map<string, Partial<Record<Sent["path"], Sent>>>());

  async function send(row: Held, next: Omit<Sent, "key">, done: string) {
    const before = unanswered.current.get(row.id);
    const sent = before?.[next.path] ?? { ...next, key: crypto.randomUUID() };
    unanswered.current.set(row.id, { ...before, [next.path]: sent });
    setBusy(true);
    setNotice(undefined);
    try {
      await request(`/admin/refunds/${row.id}/${next.path}`, { method: "POST", headers: { "Idempotency-Key": sent.key }, body: sent.body && JSON.stringify(sent.body) });
      unanswered.current.delete(row.id);
      setNotice({ text: done, order: row.order_id });
      setVersion((value) => value + 1);
    } catch (failure) {
      const { status: http, code = "" } = failure instanceof RequestError ? failure : { status: 0 };
      // Without a clear refusal the change may have been made: the row stays, to ask again.
      const refused = code in problems || (http >= 400 && http < 500);
      // Only these come after the server looked for an earlier click; any other refusal says nothing about it.
      const settled = code === "refund_not_held" || code === "refund_amount_mismatch";
      if (refused && before && !settled) {
        unanswered.current.set(row.id, before);
        setNotice({ log: true, text: vi ? "Chưa biết lần bấm trước đã có hiệu lực chưa. Đừng trả tiền cho khách. Nếu cần, hãy đăng nhập lại ở thẻ khác rồi bấm lại nút đó trên trang này, hoặc xem"
          : "It is not known if your earlier click worked. Do not pay the customer. If needed, sign in again in another tab, then press the same button on this page, or look in the" });
        return;
      }
      if (refused) {
        unanswered.current.delete(row.id);
        setVersion((value) => value + 1);
      }
      setNotice({ text: problems[code]?.[vi ? 0 : 1] ?? (refused ? vi ? "Chưa thay đổi gì. Đừng trả tiền cho khách. Hãy tải lại trang và đăng nhập lại." : "Nothing changed. Do not pay the customer. Reload the page and sign in again."
        : vi ? "Chưa nhận được trả lời. Đừng trả tiền cho khách. Hãy bấm lại nút đó trên trang này: bấm lại không tạo thêm lần nào." : "No answer yet. Do not pay the customer. Press the same button again on this page: it does not count twice.") });
    } finally {
      setBusy(false);
      status.current?.focus();
    }
  }

  return <>
    <h1>{vi ? "Khoản hoàn tiền bị giữ" : "Held refunds"}</h1>
    <p>{vi ? "Cửa hàng chưa hoàn được các khoản này. Chỉ trả tiền cho khách sau khi trang này báo đã đóng khoản đó." : "The shop could not send these refunds. Pay a customer only after this page says that refund is closed."}</p>
    <div ref={status} role="status" tabIndex={-1} className={notice && "notice"} data-tone={notice?.order && "success"}>{notice && <p>{notice.text}{notice.order && <> <Link to={`/admin/orders/${notice.order}`}>{vi ? "Mở đơn hàng" : "Open the order"}</Link></>}{notice.log && <> <Link to="/admin/audit">{vi ? "Nhật ký thay đổi" : "Change log"}</Link>.</>}</p>}</div>
    {!data ? <LoadStatus locale={locale} error={error} /> : !data.length ? <p>{vi ? "Không có khoản nào bị giữ." : "No refund is held."}</p> : <div className="staff-panels">
      {data.map((row) => { const amount = formatPrice(row.amount_minor, locale, row.currency); return <section className="admin-panel" key={row.id} aria-labelledby={`${row.id} ${row.id}-order`}>
        <h2 id={row.id}>{amount}</h2>
        <p className="wrap-anywhere" id={`${row.id}-order`}>{vi ? "Đơn hàng" : "Order"}: <Link to={`/admin/orders/${row.order_id}`}>{row.order_id}</Link></p>
        <p>{reviewReasons[row.reason]?.[locale] ?? statusLabel(row.reason, locale)}</p>
        {row.can_settle ? <>
          <div className="staff-actions"><ConfirmButton locale={locale} disabled={busy} label={vi ? "Gửi lại qua Stripe" : "Send again with Stripe"}
            title={vi ? `Gửi lại ${amount} qua Stripe?` : `Send ${amount} again with Stripe?`}
            text={vi ? "Tiền về cách khách đã thanh toán. Trong lúc chờ Stripe trả lời, đừng trả tiền cho khách bằng cách khác." : "The money goes back the way the customer paid. While Stripe has not answered, do not pay the customer another way."}
            onConfirm={() => void send(row, { path: "retry" }, vi ? "Sẽ gửi lại trong ít phút. Nếu Stripe lại từ chối, khoản này trở lại danh sách. Đừng tự trả tiền cho khách." : "It will be sent within minutes. If Stripe refuses again, it comes back to this list. Do not pay the customer yourself.")} /></div>
          <PaidByHand row={row} amount={amount} locale={locale} busy={busy}
            onConfirm={(reason) => void send(row, { path: "paid-by-hand", body: { amount_minor: row.amount_minor, reason } }, vi ? `Đã đóng. Hãy trả khách ${amount} ngay, đúng một lần.` : `Closed. Pay the customer ${amount} now, once.`)} />
        </> : <p>{vi ? "Cửa hàng tự kiểm tra lại mỗi 10 phút và có thể vẫn gửi khoản này. Đừng tự trả tiền cho khách." : "The shop checks again every 10 minutes and may still send it. Do not pay the customer yourself."}</p>}
      </section>; })}
    </div>}
    {(offset > 0 || data?.length === pageSize) && <PageButtons locale={locale} offset={offset} go={setOffset} size={pageSize} more={data?.length === pageSize} />}
  </>;
}
