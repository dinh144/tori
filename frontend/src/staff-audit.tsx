import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { formatPrice, type Currency, type Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect } from "./components/ui/native-select";
import { useAdminData } from "./staff-request";
import { Loading, Nothing } from "./states";
import { storeName, useStores } from "./use-stores";

const actions: Record<string, [string, string]> = {
  "account.delete": ["Xóa tài khoản khách", "Delete customer account"],
  "product.edit": ["Sửa sản phẩm", "Edit product"],
  "stock.receive": ["Nhập kho", "Receive stock"],
  "stock.adjust": ["Điều chỉnh tồn kho", "Adjust stock"],
  "role.change": ["Đổi vai trò", "Change role"],
  "delivery.coverage": ["Sửa vùng giao hàng", "Edit delivery coverage"],
  "delivery.fee": ["Sửa phí giao hàng", "Edit delivery fee"],
  "delivery.fee_remove": ["Xóa mức phí giao hàng", "Remove delivery fee"],
  "discount.policy": ["Sửa chính sách giảm giá", "Edit discount policy"],
  "launch.create": ["Thêm mục bình chọn", "Add a voting item"],
  "launch.photo": ["Đổi ảnh mục bình chọn", "Change the photo of a voting item"],
  "launch.open": ["Mở bình chọn", "Open voting"],
  "launch.close": ["Đóng bình chọn", "Close voting"],
  "reward.offer": ["Sửa ưu đãi điểm", "Edit point offer"],
  "price.accept": ["Áp dụng giá đề xuất", "Accept suggested price"],
  "price.dismiss": ["Bỏ qua đề xuất giá", "Dismiss price suggestion"],
  "price.undo": ["Hoàn tác giá đã áp dụng", "Undo an applied price"],
  "price.limits": ["Sửa giới hạn gợi ý giá", "Edit price suggestion limits"],
  "reward.rule": ["Sửa quy tắc điểm thưởng", "Edit reward rule"],
  "csv.import": ["Nhập tệp CSV", "Import CSV file"],
  "discount.code": ["Sửa mã giảm giá", "Edit discount code"],
  "journal.create": ["Tạo bài viết", "Create post"],
  "journal.update": ["Sửa bài viết", "Edit post"],
  "journal.publish": ["Đăng bài viết", "Publish post"],
  "journal.unpublish": ["Gỡ bài viết", "Unpublish post"],
  "journal.archive": ["Lưu trữ bài viết", "Archive post"],
  "category.create": ["Thêm danh mục", "Add category"],
  "category.rename": ["Đổi tên danh mục", "Rename category"],
  "category.retire": ["Ngừng dùng danh mục", "Retire category"],
  "photo.upload": ["Tải ảnh lên", "Upload photo"],
  "photo.reorder": ["Sắp xếp ảnh", "Reorder photos"],
  "photo.alt": ["Sửa mô tả ảnh", "Edit photo alt text"],
  "photo.retire": ["Ngừng dùng ảnh", "Retire photo"],
  "assistant.setting": ["Sửa cài đặt trợ lý AI", "Edit AI assistant settings"],
  "bank_transfer.close": ["Đóng khoản chuyển khoản chưa rõ", "Close unknown bank transfer"],
  "cash.pickup": ["Thu tiền khi nhận tại cửa hàng", "Cash at pickup"],
  "cash.delivery": ["Thu tiền khi giao hàng", "Cash on delivery"],
  "cash.refund": ["Hoàn tiền mặt", "Cash refund"],
  "counter.sale": ["Bán tại quầy", "Counter sale"],
  "repair.payment": ["Thu tiền sửa xe", "Repair payment"],
  "till.open": ["Mở ca bán hàng", "Open a shift"],
  "till.close": ["Đóng ca bán hàng", "Close a shift"],
  "variant.barcode": ["Gắn mã vạch", "Link a bar code"],
  "refund.retry": ["Gửi lại khoản hoàn tiền", "Send refund again"],
  "refund.paid_by_hand": ["Đóng khoản hoàn tiền để tự trả", "Close refund paid by hand"],
  "return.requested": ["Ghi yêu cầu trả hàng tại quầy", "Record a return request at the desk"],
  "return.approved": ["Duyệt yêu cầu trả, đổi hàng", "Approve return or exchange"],
  "return.rejected": ["Từ chối yêu cầu trả, đổi hàng", "Refuse return or exchange"],
  "return.received": ["Nhận lại hàng để kiểm tra", "Receive returned item"],
  "return.exchanged": ["Giao món đổi cho khách", "Hand over exchanged item"],
  "return.completed": ["Hoàn tất trả hàng", "Complete return"],
  "return.update": ["Xử lý yêu cầu trả hàng (mục cũ)", "Update return claim (older entries)"],
  "workshop.day": ["Sửa lịch xưởng", "Edit workshop day"],
  "service.edit": ["Sửa dịch vụ xưởng", "Edit workshop service"],
  "booking.action": ["Xử lý lịch hẹn", "Update booking"],
  "fit.withdraw": ["Thu hồi quy tắc lắp ráp", "Withdraw fit rule"],
  "pickup.slot": ["Sửa khung giờ nhận hàng", "Edit pickup slot"],
  "shipment.dispatch": ["Gửi hàng", "Dispatch shipment"],
  "shipment.miss": ["Không giao được kiện hàng", "Parcel not delivered"],
  "trip.start": ["Bắt đầu giao hàng (mô phỏng)", "Start delivery (simulated)"],
  "trip.pause": ["Tạm dừng giao hàng (mô phỏng)", "Pause delivery (simulated)"],
  "trip.resume": ["Tiếp tục giao hàng (mô phỏng)", "Resume delivery (simulated)"],
  "trip.next": ["Sang bước giao hàng tiếp theo (mô phỏng)", "Skip to the next delivery step (simulated)"],
  "trip.speed": ["Đổi tốc độ giao hàng (mô phỏng)", "Change delivery speed (simulated)"],
  "shipment.deliver": ["Giao hàng xong", "Mark delivered"],
  "transfer.update": ["Chuyển kho", "Stock transfer"],
  "warranty.request": ["Ghi yêu cầu bảo hành tại quầy", "Record a warranty request at the desk"],
  "warranty.update": ["Xử lý yêu cầu bảo hành", "Update warranty request"],
  "order.ready": ["Báo hàng sẵn sàng", "Order marked ready"],
  "order.collect": ["Khách nhận hàng", "Order collected"],
  "order.handover": ["Bàn giao xe", "Bike handover"],
  "order.serial": ["Ghi số khung xe", "Record frame serial"],
  "repair.quote": ["Lập báo giá sửa chữa", "Issue repair quote"],
  "repair.work": ["Ghi công việc sửa chữa", "Record repair work"],
  "review.moderate": ["Kiểm duyệt đánh giá", "Moderate review"],
  "support.hours": ["Sửa giờ hỗ trợ", "Edit support hours"],
  "support.claim": ["Nhận hỗ trợ", "Claim support thread"],
  "support.close": ["Đóng hỗ trợ", "Close support thread"],
  "support.reply": ["Trả lời khách", "Reply to customer"],
  "trade_in.quote": ["Báo giá thu cũ", "Quote trade-in"],
  "trade_in.decline": ["Từ chối thu cũ", "Decline trade-in"],
};

const steps: ["submitted" | "approved" | "rejected" | "handover", [string, string]][] = [
  ["submitted", ["chờ quản trị viên duyệt", "waits for an administrator"]],
  ["approved", ["quản trị viên đã duyệt", "approved by an administrator"]],
  ["rejected", ["quản trị viên không duyệt", "refused by an administrator"]],
  ["handover", ["không giao xe mới vì xe cũ không đúng báo giá", "new bike not handed over: the old one was not as quoted"]],
];

const uuid = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

type Entry = { id: number; occurred_at: string; actor_id: string; actor_email: string | null; action: string; subject_id: string | null; store_id: number | null; order_id?: string | null;
  refund?: { amount_minor: number; currency: Currency; reason: string | null } | null;
  details?: { old_vnd?: number | null; new_vnd?: number | null; submitted?: 1; approved?: 1; rejected?: 1; handover?: 1; absent?: number; refuse?: 1; return?: 1 } | null };
type AuditPage = { entries: Entry[]; next_before: number | null };

/** What happened to a parcel that nobody took: each step has the same action name. */
function parcelStep(details: Entry["details"], vi: boolean) {
  if (details?.absent) return vi ? `Không gặp khách, lần ${details.absent}` : `Customer missed, visit ${details.absent}`;
  if (details?.refuse) return vi ? "Khách từ chối nhận" : "Refused by the customer";
  if (details?.return) return vi ? "Hàng đã về cửa hàng" : "Back at the store";
}

export function StaffAudit({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const stores = useStores();
  const [filters, setFilters] = useState("");
  const [cursors, setCursors] = useState<number[]>([]);
  const [rangeError, setRangeError] = useState(false);
  const query = new URLSearchParams(filters);
  if (cursors.length) query.set("before", String(cursors.at(-1)));
  const { data, error } = useAdminData<AuditPage>(`/admin/audit?${query}`);

  const amount = (value: number | null | undefined) => value == null ? vi ? "không có" : "none" : formatPrice(value, locale, "VND");

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const params = new URLSearchParams();
    const since = String(form.get("since"));
    const until = String(form.get("until"));
    setRangeError(Boolean(since && until && since > until));
    if (since && until && since > until) return;
    const actor = String(form.get("actor")).trim();
    if (actor) params.set(uuid.test(actor) ? "actor_id" : "actor_email", actor);
    const action = String(form.get("action"));
    if (action) params.set("action", action);
    if (since) params.set("since", new Date(`${since}T00:00:00+07:00`).toISOString());
    if (until) params.set("until", new Date(new Date(`${until}T00:00:00+07:00`).getTime() + 86400000).toISOString());
    setFilters(params.toString());
    setCursors([]);
  }

  return <section className="admin-panel">
    <h1>{vi ? "Nhật ký thay đổi" : "Change log"}</h1>
    <form className="grid gap-2 sm:grid-cols-2" onSubmit={apply}>
      <label>{vi ? "Email hoặc mã người thực hiện" : "Actor email or ID"}<Input name="actor" maxLength={320} /></label>
      <label>{vi ? "Hành động" : "Action"}<NativeSelect name="action">
        <option value="">{vi ? "Tất cả" : "All"}</option>
        {Object.entries(actions).map(([key, names]) => <option key={key} value={key}>{names[vi ? 0 : 1]}</option>)}
      </NativeSelect></label>
      <label>{vi ? "Từ ngày (giờ Việt Nam)" : "From date (Vietnam time)"}<Input type="date" name="since" /></label>
      <label>{vi ? "Đến ngày (giờ Việt Nam)" : "To date (Vietnam time)"}<Input type="date" name="until" /></label>
      <div><Button type="submit">{vi ? "Lọc" : "Filter"}</Button></div>
    </form>
    {rangeError && <p role="alert">{vi ? "Ngày kết thúc phải bằng hoặc sau ngày bắt đầu." : "The end date must be on or after the start date."}</p>}
    {error ? <p role="alert">{vi ? "Không thể tải nhật ký." : "Could not load the change log."}</p> : !data ? <Loading locale={locale} rows={8} /> :
      data.entries.length ? <ul className="my-4 grid list-none gap-2 p-0 wrap-anywhere">
        {data.entries.map((entry) => { const store = stores?.find((item) => item.id === entry.store_id); return <li className="admin-panel" key={entry.id}>
          <strong>{actions[entry.action]?.[vi ? 0 : 1] ?? entry.action}</strong>
          <p><time dateTime={entry.occurred_at}>{new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(entry.occurred_at))}</time></p>
          <p>{vi ? "Người thực hiện" : "Actor"}: {entry.actor_email ?? entry.actor_id}</p>
          {entry.subject_id && <p>{vi ? "Mã đối tượng" : "Subject ID"}: {entry.subject_id}</p>}
          {entry.order_id && <p>{vi ? "Đơn hàng" : "Order"}: <Link to={`/admin/orders/${entry.order_id}`}>{entry.order_id}</Link></p>}
          {entry.refund && <p>{vi ? "Hoàn tiền" : "Refund"}: {[formatPrice(entry.refund.amount_minor, locale, entry.refund.currency), entry.refund.reason].filter(Boolean).join(" · ")}</p>}
          {entry.store_id !== null && <p>{vi ? "Cửa hàng" : "Store"}: {store ? storeName(store, locale) : entry.store_id}</p>}
          {parcelStep(entry.details, vi) && <p>{parcelStep(entry.details, vi)}</p>}
          {entry.details?.new_vnd !== undefined && <p>{entry.action.startsWith("price.") ? vi ? "Giá" : "Price" : vi ? "Khoản thu cũ" : "Trade-in credit"}: {amount(entry.details.old_vnd)} → {amount(entry.details.new_vnd)}{steps.map(([key, names]) => entry.details?.[key] && ` · ${names[vi ? 0 : 1]}`)}</p>}
        </li>; })}
      </ul> : <Nothing next={vi ? "Đổi khoảng ngày hoặc bộ lọc rồi tìm lại." : "Change the dates or filters and search again."}>{vi ? "Không có thay đổi." : "No changes found."}</Nothing>}
    <div className="flex flex-wrap gap-2">
      <Button variant="outline" disabled={!cursors.length} onClick={() => setCursors(cursors.slice(0, -1))}>{vi ? "Trang trước" : "Previous"}</Button>
      <Button variant="outline" disabled={!data?.next_before} onClick={() => { if (data?.next_before) setCursors([...cursors, data.next_before]); }}>{vi ? "Trang sau" : "Next"}</Button>
    </div>
  </section>;
}
