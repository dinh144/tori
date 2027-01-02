import { useState } from "react";
import { Link } from "react-router";
import { orderCode, type Locale } from "./api";
import { Button } from "./components/ui/button";
import { ConfirmButton } from "./confirm-button";
import { LoadStatus, PageButtons } from "./staff-desk-controls";
import { request, RequestError, useAdminData } from "./staff-request";
import { Nothing } from "./states";

type Row = { key: string; kind: string; time: string; attempts: number; order_id: string | null; can_retry: boolean; maybe_sent: boolean; provider_skips: boolean };
const kinds: Record<string, [string, string]> = {
  send_mail_proof: ["Thư tài khoản", "Account email"],
  confirm_order: ["Xác nhận đơn hàng", "Order confirmation"],
  notify_shipped: ["Đơn hàng đã gửi", "Order shipped"],
  notify_shipped_simulated: ["Giao hàng mô phỏng", "Simulated shipment"],
  notify_delivered: ["Đơn hàng đã giao", "Order delivered"],
  notify_returned: ["Hàng đã về cửa hàng", "Parcel returned"],
  invite_pickup: ["Nhận hàng tại cửa hàng", "Store pickup"],
  notify_fit_withdrawal: ["Thay đổi thông tin tương thích", "Compatibility update"],
  notify_missed: ["Giao hàng không gặp khách", "Missed delivery"],
  notify_not_delivered: ["Đơn hàng không giao được", "Undelivered order"],
  notify_warranty: ["Phản hồi bảo hành", "Warranty response"],
  remind_test_ride: ["Nhắc lịch thử xe", "Test ride reminder"],
  remind_workshop: ["Nhắc lịch xưởng", "Workshop reminder"],
  notify_back_in_stock: ["Hàng đã có lại", "Back in stock"],
  notify_ride: ["Cập nhật chuyến đạp chung", "Group ride update"],
};

export function StaffMailFailures({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<"queued" | "refused" | "skipped" | "error">();
  const { data, error, refreshing } = useAdminData<{ rows: Row[]; more: boolean }>(
    "/admin/mail-failures?offset=" + offset + "&v=" + version,
  );
  const time = new Intl.DateTimeFormat(locale, {
    dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh",
  });
  const count = new Intl.NumberFormat(locale);

  const skipped = vi
    ? "Không gửi lại được: dịch vụ thư đang dùng bỏ qua địa chỉ hoặc loại thư này."
    : "Cannot be sent again: the current mail service skips this address or this kind of email.";

  async function retry(row: Row) {
    setBusy(true);
    setOutcome(undefined);
    try {
      await request("/admin/mail-failures/retry", {
        method: "POST",
        body: JSON.stringify({ key: row.key, attempts: row.attempts, may_send_twice: row.maybe_sent }),
      });
      setOutcome("queued");
    } catch (failure) {
      setOutcome(failure instanceof RequestError && failure.status === 409
        ? failure.code === "mail_provider_skips" ? "skipped" : "refused"
        : "error");
    } finally {
      setBusy(false);
      setVersion((value) => value + 1);
    }
  }

  return <>
    <h1>{vi ? "Thư gửi thất bại" : "Failed email"}</h1>
    <div role="status">{outcome === "queued" && (vi ? "Đã xếp hàng để gửi lại." : "Queued for another delivery attempt.")}</div>
    {outcome === "refused" && <p role="alert">{vi ? "Không gửi lại được: thư đã hết hạn, đã có thư mới hơn hoặc đã được xếp hàng." : "Cannot be sent again: the email expired, a newer one replaced it, or it is already queued."}</p>}
    {outcome === "skipped" && <p role="alert">{skipped}</p>}
    {outcome === "error" && <p role="alert">{vi ? "Không xác nhận được việc xếp hàng. Hãy kiểm tra lại danh sách." : "Could not confirm the retry. Check the list again."}</p>}
    {!data ? <><LoadStatus locale={locale} error={error} />
      {error && <Button variant="outline" onClick={() => setVersion((value) => value + 1)}>{vi ? "Tải lại" : "Reload"}</Button>}
    </> : data.rows.length ? <ul className="my-4 grid list-none gap-2 p-0">
      {data.rows.map((row) => <li className="admin-panel" key={row.key}>
        <h2>{kinds[row.kind]?.[vi ? 0 : 1] ?? (vi ? "Thư hệ thống" : "System email")}</h2>
        <p><time dateTime={row.time}>{time.format(new Date(row.time))}</time> · {vi ? "Số lần thử" : "Attempts"} {count.format(row.attempts)}</p>
        {row.order_id && <p>{vi ? "Đơn hàng" : "Order"} <Link to={"/admin/orders/" + row.order_id}>{orderCode(row.order_id)}</Link></p>}
        {row.maybe_sent && <p><strong>{vi ? "Chưa rõ đã gửi hay chưa." : "May have been sent."}</strong></p>}
        {row.can_retry && row.maybe_sent
          ? <ConfirmButton locale={locale} label={vi ? "Vẫn gửi lại" : "Send again anyway"} disabled={busy || refreshing} onConfirm={() => void retry(row)}
              title={vi ? "Gửi lại thư có thể đã tới?" : "Send an email that may have arrived?"}
              text={vi ? "Máy chủ thư có thể đã nhận thư này. Nếu gửi lại, khách có thể nhận hai thư giống nhau." : "The mail server may already have this email. If you send it again, the customer may get it twice."} />
          : row.can_retry
          ? <Button type="button" variant="outline" disabled={busy || refreshing} onClick={() => void retry(row)}>{vi ? "Xếp hàng gửi lại" : "Queue retry"}</Button>
          : <p>{row.provider_skips ? skipped : vi ? "Không thể gửi lại." : "Retry unavailable."}</p>}
      </li>)}
    </ul> : <Nothing>{vi ? "Không có thư gửi thất bại trên trang này." : "No failed email on this page."}</Nothing>}
    {(offset > 0 || data?.more) && <PageButtons locale={locale} offset={offset} go={setOffset} size={50} more={Boolean(data?.more)} />}
  </>;
}
