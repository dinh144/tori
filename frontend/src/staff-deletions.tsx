import { useState } from "react";
import type { Locale } from "./api";
import { ConfirmButton } from "./confirm-button";
import { Button } from "./components/ui/button";
import { PageButtons } from "./staff-desk-controls";
import { request, RequestError, useAdminData } from "./staff-request";
import { ErrorState, PageHeader } from "./states";
import "./staff-deletions.css";

type Deletion = { id: string; email: string; requested_at: string; blockers: string[]; unpaid_repair_until: string | null };

// The server's page size: requests it can confirm come first.
const pageSize = 50;

const reasons: Record<string, [string, string]> = {
  open_order: ["Đơn hàng chưa xong: chưa thanh toán, chưa giao hoặc chưa nhận", "An order is open: not paid, not delivered or not collected"],
  open_return: ["Yêu cầu trả hàng chưa xử lý xong", "A return is still open"],
  open_warranty: ["Yêu cầu bảo hành chưa xử lý xong", "A warranty claim is still open"],
  pending_refund: ["Còn khoản hoàn tiền chưa hoàn tất", "A refund is not finished"],
  workshop: ["Có lịch hẹn hoặc xe đang ở xưởng", "A workshop visit is booked or the bike is in the workshop"],
  unpaid_repair: ["Xe đã sửa xong nhưng chưa thu tiền sửa. Lý do này hết hạn lúc", "A finished repair is not paid yet. This reason ends on"],
  waiting_points: ["Có điểm thưởng đang chờ, chưa dùng được", "Reward points are on hold and not usable yet"],
  trade_in_credit: ["Khoản thu cũ quay lại sau khi khách gửi yêu cầu và vẫn dùng được, còn xe cũ thì cửa hàng đã nhận. Hãy báo khách dùng khoản này, hoặc rút yêu cầu rồi gửi lại để bỏ nó", "A trade-in credit came back after the request and is still usable, and the store has the old bike. Tell the customer to use it, or to withdraw the request and ask again to give it up"],
  staff_account: ["Đây là tài khoản nhân viên. Hãy đổi vai trò về khách hàng trước", "This is a staff account. Change its role to customer first"],
};

export function StaffDeletions({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const time = new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" });
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [offset, setOffset] = useState(0);
  const { data, error, refreshing } = useAdminData<Deletion[]>(`/admin/account-deletions?offset=${offset}&v=${version}`);

  async function confirm(row: Deletion) {
    setBusy(true);
    setNotice("");
    try {
      await request(`/admin/account-deletions/${row.id}/confirm`, { method: "POST" });
      setNotice(vi ? "Đã xóa dữ liệu cá nhân của tài khoản." : "The account's personal data was deleted.");
    } catch (failure) {
      const status = failure instanceof RequestError ? failure.status : 0;
      setNotice(status === 409 ? (vi ? "Chưa xóa được: có việc còn dở. Xem lý do bên dưới." : "Not deleted: something is still open. See the reason below.")
        : status === 404 ? (vi ? "Khách đã rút yêu cầu, hoặc yêu cầu đã được xác nhận." : "The customer withdrew the request, or it is already confirmed.")
        : status === 401 ? (vi ? "Chưa xóa: bước này cần đăng nhập bằng mật khẩu trong 15 phút gần đây. Hãy đăng xuất, đăng nhập lại bằng mật khẩu rồi xác nhận. Nếu bạn chỉ đăng nhập bằng Google hoặc Facebook, trước hết hãy vào cửa hàng, mở Tài khoản, chọn Bảo mật và dữ liệu để đặt mật khẩu." : "Not deleted: this step needs a password sign-in from the last 15 minutes. Sign out, sign in again with your password, then confirm. If you only sign in with Google or Facebook, first set a password: in the shop, open Account, then Security and data.")
        : (vi ? "Không xác nhận được. Danh sách đang được tải lại." : "Could not confirm. Reloading the list."));
    } finally {
      setVersion((value) => value + 1);
      setBusy(false);
    }
  }

  return <>
    <PageHeader title={vi ? "Yêu cầu xóa tài khoản" : "Account deletion requests"} />
    <p role="status">{notice}</p>
    {!data ? error && !refreshing
      ? <ErrorState title={vi ? "Không tải được yêu cầu." : "Couldn’t load requests."}
        action={<Button variant="outline" onClick={() => setVersion(value => value + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
      : <p role="status">{vi ? "Đang tải yêu cầu…" : "Loading requests…"}</p>
      : !data.length ? <p>{offset ? (vi ? "Trang này đã trống" : "This page is empty") : (vi ? "Không có yêu cầu đang chờ" : "No pending requests")}</p> : <div className="deletion-queue">
      {data.map((row) => <section className="admin-panel deletion-row" key={row.id} aria-label={row.email}>
        <div>
        <h2>{row.email}</h2>
        <p>{vi ? "Gửi lúc" : "Requested"}: {time.format(new Date(row.requested_at))}</p>
        {row.blockers.length > 0 && <><p>{vi ? "Chưa thể xác nhận vì:" : "Cannot be confirmed yet:"}</p><ul>{row.blockers.map((code) => <li key={code}>{reasons[code]?.[vi ? 0 : 1] ?? code}{code === "unpaid_repair" && row.unpaid_repair_until && ` ${time.format(new Date(row.unpaid_repair_until))}`}</li>)}</ul></>}
        </div>
        <details name="deletion-requests">
          <summary>{vi ? "Xem yêu cầu" : "Review request"}</summary>
          <p>{vi ? "Xác nhận sẽ xóa vĩnh viễn dữ liệu cá nhân. Đơn hàng và thanh toán được giữ lại nhưng không còn tên khách." : "Confirming deletes the personal data for good. Orders and payments stay without the customer's name."}</p>
          <ConfirmButton locale={locale} disabled={busy || refreshing || row.blockers.length > 0} onConfirm={() => void confirm(row)}
          label={vi ? "Xác nhận xóa" : "Confirm deletion"} title={vi ? "Xóa dữ liệu của khách này?" : "Delete this customer's data?"}
          text={vi ? `${row.email} sẽ mất tài khoản. Không thể hoàn tác. Đơn hàng và thanh toán được giữ lại mà không còn tên khách.` : `${row.email} will lose the account. This cannot be undone. Orders and payments remain without the customer's name.`} />
        </details>
      </section>)}
    </div>}
    {(offset > 0 || data?.length === pageSize) && <PageButtons locale={locale} offset={offset} go={setOffset} size={pageSize} more={data?.length === pageSize} />}
  </>;
}
