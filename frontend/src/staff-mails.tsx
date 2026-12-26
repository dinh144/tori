import { useRef, useState } from "react";
import { Link } from "react-router";
import { orderCode, type Locale } from "./api";
import { Button } from "./components/ui/button";
import { LoadStatus, PageButtons } from "./staff-desk-controls";
import { request, RequestError, useAdminData } from "./staff-request";
import { Nothing } from "./states";

type Mail = {
  key: string; name_vi: string; name_en: string; state: "failed" | "waiting"; at: string; tries: number; reason: string | null;
  recipient: string | null; order_id: string | null; booking_id: string | null; trade_in_id: string | null; can_retry: boolean;
};

// The server's page size.
const pageSize = 50;

const reasons: Record<string, [string, string]> = {
  rejected: ["Dịch vụ gửi mail không nhận mail này, thường vì địa chỉ sai.", "The mail service did not take this mail, usually because the address is wrong."],
  unreachable: ["Không liên lạc được với dịch vụ gửi mail.", "The mail service could not be reached."],
  throttled: ["Dịch vụ gửi mail báo cửa hàng gửi quá nhiều trong một lúc.", "The mail service said the shop sent too many at once."],
  refused_key: ["Dịch vụ gửi mail không cho cửa hàng đăng nhập. Hãy kiểm tra cài đặt gửi mail.", "The mail service refused the shop's sign-in. Check the mail settings."],
  interrupted: ["Tiến trình gửi mail dừng giữa lần gửi cuối. Mail có thể đã tới khách.", "The mail program stopped during the last try. The mail may have reached the customer."],
};

const refusals: Record<string, [string, string]> = {
  mail_not_failed: ["Mail này đang chờ gửi hoặc đã gửi rồi, nên không gửi thêm.", "This mail is waiting to be sent or was sent already, so no other one goes out."],
  mail_changed: ["Mail này vừa được thử gửi lại. Hãy xem lại dòng mới rồi quyết định.", "This mail was tried again just now. Look at its new entry before you decide."],
  mail_expired: ["Không gửi lại: liên kết hoặc thông báo trong mail đã hết hạn, đã dùng hoặc không còn dùng được. Khách cần yêu cầu lại.", "Not sent: the link or notice in this mail has expired, was used or no longer works. The customer has to ask again."],
  mail_visit_passed: ["Không gửi lại: lịch hẹn đã qua, đã đổi hoặc đã hủy.", "Not sent: the visit has passed, was moved or was cancelled."],
  mail_outdated: ["Không gửi lại: tin trong mail đã cũ hoặc không còn đúng với đơn hàng.", "Not sent: the news in this mail is old or no longer true for the order."],
  mail_limit: ["Không gửi lại lúc này: địa chỉ này đã nhận đủ số mail cho phép. Hãy thử lại sau nửa giờ.", "Not sent now: this address already got as many mails as allowed. Try again in half an hour."],
  mail_not_repeatable: ["Không gửi lại loại mail này: khách sẽ tưởng việc đó xảy ra thêm một lần.", "This kind is not sent again: the customer would think it happened a second time."],
};

export function StaffMails({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const pick = (pair: [string, string]) => pair[vi ? 0 : 1];
  const [version, setVersion] = useState(0);
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; done?: boolean }>();
  const status = useRef<HTMLDivElement>(null);
  const { data, error } = useAdminData<Mail[]>(`/admin/mails?offset=${offset}&v=${version}`);
  const time = new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" });

  async function retry(row: Mail) {
    setBusy(true);
    setNotice(undefined);
    try {
      await request(`/admin/mails/${encodeURIComponent(row.key)}/retry`, { method: "POST", body: JSON.stringify({ tries: row.tries }) });
      setNotice({ done: true, text: vi ? "Mail sẽ được gửi lại trong ít phút. Nếu lại không được, mail trở lại danh sách này." : "The mail will be sent within minutes. If it fails again, it comes back to this list." });
    } catch (failure) {
      const code = failure instanceof RequestError ? failure.code ?? "" : "";
      setNotice({ text: refusals[code] ? pick(refusals[code]) : vi ? "Chưa rõ mail có được gửi lại không. Bấm lại không gửi hai lần." : "It is not known if the mail will be sent. Pressing again does not send it twice." });
    } finally {
      setVersion((value) => value + 1);
      setBusy(false);
      status.current?.focus();
    }
  }

  return <>
    <h1>{vi ? "Mail lỗi" : "Failed mails"}</h1>
    <p>{vi ? "Mail không gửi được, hoặc đã chờ hơn 15 phút. Mail đang chờ sẽ tự gửi khi dịch vụ mail chạy lại." : "Mails that could not be sent, or that have waited for more than 15 minutes. A waiting mail goes out by itself once the mail service works again."}</p>
    <div ref={status} role="status" tabIndex={-1} className={notice && "notice"} data-tone={notice?.done && "success"}>{notice && <p>{notice.text}</p>}</div>
    {!data ? <LoadStatus locale={locale} error={error} /> : !data.length ? <Nothing>{vi ? "Không có mail nào bị lỗi hoặc chờ lâu." : "No mail failed or waits."}</Nothing> : <div className="staff-panels">
      {data.map((row) => <section className="admin-panel" key={row.key} aria-labelledby={row.key}>
        <h2 id={row.key}>{vi ? row.name_vi : row.name_en}</h2>
        <p><strong>{row.state === "failed" ? vi ? "Không gửi được" : "Failed" : vi ? "Đang chờ gửi" : "Waiting"}</strong> · <time dateTime={row.at}>{time.format(new Date(row.at))}</time> · {vi ? `đã thử ${row.tries} lần` : `${row.tries} ${row.tries === 1 ? "try" : "tries"}`}</p>
        <p>{row.reason && reasons[row.reason] ? pick(reasons[row.reason]) : row.state === "waiting" ? vi ? "Chưa có trả lời từ dịch vụ gửi mail." : "The mail service has not answered yet." : vi ? "Không có ghi chép về lý do." : "No reason was recorded."}</p>
        {row.recipient && <p>{vi ? "Người nhận" : "Recipient"}: {row.recipient}</p>}
        {row.order_id && <p>{vi ? "Đơn hàng" : "Order"}: <Link to={`/admin/orders/${row.order_id}`}>{orderCode(row.order_id)}</Link></p>}
        {row.booking_id && <p>{vi ? "Lịch hẹn" : "Visit"} {orderCode(row.booking_id)}: <Link to="/admin/workshop/assessments">{vi ? "Mở danh sách lịch hẹn" : "Open the visits"}</Link></p>}
        {row.trade_in_id && <p>{vi ? "Yêu cầu thu cũ" : "Trade-in"} {orderCode(row.trade_in_id)}: <Link to="/admin/trade-ins">{vi ? "Mở danh sách thu cũ đổi mới" : "Open the trade-ins"}</Link></p>}
        {row.can_retry ? <div className="staff-actions"><Button variant="outline" disabled={busy} aria-describedby={row.key} onClick={() => void retry(row)}>{vi ? "Thử lại" : "Try again"}</Button></div>
          : row.state === "failed" && <p>{pick(refusals.mail_not_repeatable)}</p>}
      </section>)}
    </div>}
    {(offset > 0 || data?.length === pageSize) && <PageButtons locale={locale} offset={offset} go={setOffset} size={pageSize} more={data?.length === pageSize} />}
  </>;
}
