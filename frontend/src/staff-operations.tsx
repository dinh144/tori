import { useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router";
import { AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { orderCode, type Locale } from "./api";
import { statusLabel } from "./staff-status";
import { request, RequestError, useAdminData } from "./staff-request";
import { goodsText, StaffStockBalances } from "./staff-stock-balances";
import { LoadStatus, PageButtons, StoreSelect, type Store } from "./staff-desk-controls";
import { ErrorState, Nothing, WaitButton } from "./states";
import { saved } from "./staff-saved";
import { NoNamesHint } from "./no-names-hint";
import "./staff-workshop-calendar.css";

type Stock = { sku: string; lot: string; on_hand: number; held: number; revision: number; name?: string | null; options?: Record<string, string> };
type User = { id: string; email: string; role: string; store_id: number | null; active: boolean; two_step_enabled: boolean };
type Slot = { id: number; starts_at: string; ends_at: string; capacity: number; revision: number; closed: boolean; appointments: { order_id: string; customer_name?: string | null; state: string }[] };
type Workshop = { revision: number; intervals: number[][]; bookings: { id: string; order_id: string | null; visit_id?: string | null; contact?: string | null; name: string; name_en?: string; name_vi?: string; starts_at: string; ends_at: string; state: string; revision: number }[] };

function useMutation(locale: Locale) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saves, setSaves] = useState(0);
  const [version, setVersion] = useState(0);
  async function save(path: string, method: string, payload: object) {
    setBusy(true);
    setError("");
    try {
      const answer = await request(path, { method, body: JSON.stringify(payload) });
      saved(locale === "vi" ? "Đã lưu." : "Saved.");
      setSaves((value) => value + 1);
      return answer;
    } catch (error) {
      const code = error instanceof RequestError ? error.code : undefined;
      setError(code === "recent_sign_in_required"
        ? (locale === "vi" ? "Chưa lưu: bước này cần đăng nhập bằng mật khẩu trong 15 phút gần đây. Hãy đăng xuất, đăng nhập lại bằng mật khẩu rồi lưu." : "Not saved: this step needs a password sign-in from the last 15 minutes. Sign out, sign in again with your password, then save.")
        : code === "password_not_set"
        ? (locale === "vi" ? "Chưa lưu: bước này cần mật khẩu, mà tài khoản của bạn chỉ đăng nhập bằng Google hoặc Facebook. Hãy vào cửa hàng, mở Tài khoản, chọn Bảo mật và dữ liệu để đặt mật khẩu, đăng nhập lại bằng mật khẩu rồi lưu." : "Not saved: this step needs a password, and your account only signs in with Google or Facebook. In the shop, open Account, then Security and data, and set a password. Sign in again with it, then save.")
        : code && code in stockRefusals ? stockRefusals[code][locale]
        : (locale === "vi" ? "Không xác nhận được thay đổi. Dữ liệu đang được tải lại." : "Could not confirm the change. Refreshing data."));
    } finally {
      setVersion((value) => value + 1);
      setBusy(false);
    }
  }
  // Another store or day is another form: the last error is not about it.
  return { busy, error, version, saves, save, forget: () => setError("") };
}

const stockRefusals: Record<string, { vi: string; en: string }> = {
  stock_changed: { vi: "Chưa lưu: số lượng của lô này không còn như lúc bạn mở trang, có thể đồng nghiệp vừa ghi nhận. Hãy xem số mới trong danh sách rồi nhập lại nếu vẫn cần.", en: "Not saved: the count of this lot is no longer the one you saw, a colleague may have just recorded a change. Check the new count in the list, then enter yours again if it is still needed." },
  stock_outside_bounds: { vi: "Chưa lưu: không thể bớt nhiều hơn số còn bán được. Hàng đang giữ cho khách phải ở lại kho. Hãy nhập số nhỏ hơn.", en: "Not saved: you cannot take away more than is free to sell. Items held for customers must stay in stock. Enter a smaller number." },
  pre_owned_single_unit: { vi: "Mỗi mã xe cũ chỉ có một chiếc tại cửa hàng đã kiểm tra xe.", en: "Each pre-owned code allows only one bike at the store that inspected it." },
  pre_owned_return_required: { vi: "Chỉ có thể nhập lại xe đã bán sau khi hoàn tất quy trình trả hàng.", en: "A sold bike can go back into stock only through the return process." },
  already_staff: { vi: "Chưa mời: người này đã là nhân viên. Hãy tìm email trong danh sách để đổi vai trò hoặc mở khóa.", en: "Not invited: this person is already on the staff. Find the address in the list to change the role or unlock the account." },
  account_locked: { vi: "Chưa lưu: tài khoản đang bị khóa, nên chỉ đổi được thành khách hàng. Muốn đổi sang vai trò khác, hãy mở khóa trước.", en: "Not saved: the account is locked, so it can only become a customer. For another role, unlock it first." },
  invalid_stock_delta: { vi: "Chưa lưu: nhập hàng cần số lớn hơn 0. Muốn bớt hàng, hãy chọn “Điều chỉnh” và nhập số âm.", en: "Not saved: receiving goods needs a number above 0. To take goods away, choose “Adjust” and enter a negative number." },
};

export function StaffStock({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const stores = useAdminData<Store[]>("/admin/desk-stores");
  const [params] = useSearchParams();
  const [selected, setSelected] = useState(Number(params.get("store")) || 0);
  const store = selected || stores.data?.[0]?.id;
  const [sku, setSku] = useState("");
  const [skuInput, setSkuInput] = useState("");
  const skuField = useRef<HTMLInputElement>(null);
  const [offset, setOffset] = useState(0);
  const mutation = useMutation(locale);
  const path = `/admin/stock/${store}`;
  const { data, error, refreshing } = useAdminData<Stock[]>(store ? `${path}?${new URLSearchParams({ locale, sku, offset: String(offset), v: String(mutation.version) })}` : null);

  function form(place: string | number, row?: Stock) {
    return <form className="staff-actions" onSubmit={(event) => {
      event.preventDefault();
      const fields = new FormData(event.currentTarget);
      void mutation.save(path, "POST", { ...Object.fromEntries(fields), sku: row?.sku ?? fields.get("sku"), lot: row?.lot ?? fields.get("lot"), action: fields.get("action") ?? "receive", delta: Number(fields.get("delta")), revision: row?.revision ?? 0 });
    }}>
      {row ? <label>{vi ? "Thao tác" : "Action"}<select name="action"><option value="receive">{vi ? "Nhập hàng" : "Receive"}</option><option value="adjust">{vi ? "Điều chỉnh" : "Adjust"}</option></select></label> : <>
        <label>SKU<input name="sku" required maxLength={200} /></label><label>{vi ? "Lô hàng" : "Lot"}<input name="lot" required maxLength={100} /></label>
      </>}
      <label>{vi ? "Thay đổi số lượng" : "Quantity change"}<input type="number" name="delta" required min={row ? -2147483647 : 1} max={2147483647} /></label>
      <label>{vi ? "Lý do" : "Reason"}<input name="reason" required maxLength={1000} aria-describedby={`${place}-reason-hint`} /></label>
      <NoNamesHint id={`${place}-reason-hint`} locale={locale} />
      <WaitButton type="submit" busy={mutation.busy || refreshing} error={mutation.error} place={row ? `${row.sku}:${row.lot}` : "new"}>{vi ? "Ghi nhận" : "Record"}</WaitButton>
    </form>;
  }

  return <><h1>{vi ? "Kho hàng" : "Inventory"}</h1>
    {!store || !stores.data ? <LoadStatus locale={locale} error={stores.error} /> : <div className="staff-panels">
      <div className="staff-actions"><StoreSelect stores={stores.data} value={store} setValue={(id) => { setSelected(id); setOffset(0); mutation.forget(); }} locale={locale} />
      </div>
      <StaffStockBalances key={store} locale={locale} store={store} version={mutation.version} quiet={!data && !error} showLots={(value) => { setSkuInput(value); setSku(value); setOffset(0); skuField.current?.focus(); }} />
      <form className="staff-actions" onSubmit={(event) => { event.preventDefault(); setSku(skuInput.trim()); setOffset(0); }}>
        <label>{vi ? "Lọc lô theo SKU" : "Filter lots by SKU"}<input ref={skuField} value={skuInput} onChange={(event) => setSkuInput(event.target.value)} maxLength={200} /></label><Button type="submit">{vi ? "Lọc" : "Filter"}</Button>
      </form>
      <section className="admin-panel" key={`${store}:${mutation.saves}`}><h2>{vi ? "Nhập lô mới" : "Receive a new lot"}</h2>{form("new")}</section>
      {!data ? <LoadStatus locale={locale} error={error} /> : !data.length ? <Nothing next={vi ? "Nhập lô mới ở trên hoặc đổi bộ lọc SKU." : "Receive a lot above, or change the SKU filter."}>{vi ? "Không tìm thấy lô hàng." : "No lots found."}</Nothing> : data.map((row, at) => <section className="admin-panel" key={`${store}:${row.sku}:${row.lot}:${row.revision}`}>
        <h2>{row.sku} · {row.lot === "unverified" ? (vi ? "Không có số lô" : "No lot number") : row.lot}</h2>{goodsText(row, locale) && <p>{goodsText(row, locale)}</p>}<p>{vi ? "Trong kho" : "On hand"}: {row.on_hand} · {vi ? "Đang giữ" : "Held"}: {row.held}</p>{form(at, row)}
      </section>)}
      <PageButtons locale={locale} offset={offset} go={setOffset} size={50} more={data?.length === 50} />
    </div>}
  </>;
}

const roles = { customer: ["Khách hàng", "Customer"], staff: ["Nhân viên", "Staff"], admin: ["Quản trị viên", "Admin"] };

function ResetStaffTwoStep({ row, locale, mutation }: { row: User; locale: Locale; mutation: ReturnType<typeof useMutation> }) {
  const vi = locale === "vi";
  const label = vi ? "Đặt lại xác minh hai bước" : "Reset two-step verification";
  const [reason, setReason] = useState("");
  const trimmed = reason.trim();
  return <AlertDialog onOpenChange={(open) => {
    if (open) mutation.forget();
    else setReason("");
  }}>
    <AlertDialogTrigger type="button" disabled={mutation.busy}>{label}<span className="sr-only"> {row.email}</span></AlertDialogTrigger>
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{label}?</AlertDialogTitle>
        <AlertDialogDescription>{vi ? "Thao tác này đăng xuất nhân viên trên mọi thiết bị và tắt xác minh hai bước để họ có thể thiết lập lại." : "This signs the staff member out everywhere and turns off two-step verification so they can set it up again."}</AlertDialogDescription>
      </AlertDialogHeader>
      <form onSubmit={(event) => {
        event.preventDefault();
        if (!mutation.busy && trimmed) void mutation.save(`/admin/users/${row.id}/two-step/reset`, "POST", { reason: trimmed });
      }}>
        <Label className="grid gap-2">{vi ? "Lý do" : "Reason"}<Input name="reason" required maxLength={1000} value={reason} onChange={(event) => setReason(event.target.value)} /></Label>
        <AlertDialogFooter>
          <AlertDialogCancel type="button">{vi ? "Hủy" : "Cancel"}</AlertDialogCancel>
          <WaitButton type="submit" variant="outline" busy={mutation.busy} disabled={!trimmed} error={mutation.error}>{label}</WaitButton>
        </AlertDialogFooter>
      </form>
    </AlertDialogContent>
  </AlertDialog>;
}

function UserRole({ row, stores, email, locale, mutation }: { row: User; stores: Store[]; email: string; locale: Locale; mutation: ReturnType<typeof useMutation> }) {
  const vi = locale === "vi";
  const [role, setRole] = useState(row.active ? row.role : "customer");
  return <section className="desk-record"><h2>{row.email}</h2><p>{roles[row.role as keyof typeof roles]?.[vi ? 0 : 1]} · {row.active ? (vi ? "Đang hoạt động" : "Active") : row.role !== "customer" ? (vi ? "Đã khóa" : "Locked") : (vi ? "Ngừng hoạt động" : "Inactive")}</p>
    {row.email !== email && (row.active || row.role !== "customer") && <form className="staff-actions" onSubmit={(event) => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      void mutation.save(`/admin/users/${row.id}/role`, "PUT", { role, store_id: role === "staff" ? Number(form.get("store")) : null, previous_role: row.role, previous_store_id: row.store_id, reason: form.get("reason") });
    }}>
      {!row.active && <p>{vi ? "Đổi thành khách hàng sẽ mở lại tài khoản như một khách bình thường." : "Changing to customer opens the account again as an ordinary customer."}</p>}
      <label>{vi ? "Vai trò" : "Role"}<select value={role} onChange={(event) => setRole(event.target.value)}>{Object.entries(roles).filter(([key]) => row.active || key === "customer").map(([key, label]) => <option value={key} key={key}>{label[vi ? 0 : 1]}</option>)}</select></label>
      {role === "staff" && <label>{vi ? "Cửa hàng" : "Store"}<select name="store" required defaultValue={row.store_id ?? ""}><option value="" disabled>—</option>{stores.map((store) => <option key={store.id} value={store.id}>{vi ? store.name_vi : store.name_en}</option>)}</select></label>}
      <label>{vi ? "Lý do" : "Reason"}<input name="reason" required maxLength={1000} /></label><WaitButton type="submit" busy={mutation.busy} error={mutation.error} place={String(row.id)}>{vi ? "Lưu vai trò" : "Save role"}</WaitButton>
    </form>}
    {row.email !== email && row.role !== "customer" && <form className="staff-actions" onSubmit={(event) => {
      event.preventDefault();
      void mutation.save(`/admin/users/${row.id}/lock`, "PUT", { locked: row.active, reason: new FormData(event.currentTarget).get("reason") });
    }}>
      <p>{row.active ? (vi ? "Khóa sẽ đăng xuất người này ngay trên mọi thiết bị. Việc họ đã làm vẫn được giữ." : "A lock signs this person out everywhere at once. The work they did is kept.") : (vi ? "Mở khóa trả lại đúng vai trò và cửa hàng cũ." : "Unlocking gives back the same role and store.")}</p>
      <label>{row.active ? (vi ? "Lý do khóa" : "Reason for the lock") : (vi ? "Lý do mở khóa" : "Reason to unlock")}<input name="reason" required maxLength={1000} /></label>
      <WaitButton type="submit" variant="outline" busy={mutation.busy} error={mutation.error} place={`lock:${row.id}`}>{row.active ? (vi ? "Khóa tài khoản" : "Lock account") : (vi ? "Mở khóa" : "Unlock")}</WaitButton>
    </form>}
    {row.role === "staff" && row.two_step_enabled && <ResetStaffTwoStep row={row} locale={locale} mutation={mutation} />}
  </section>;
}

type Invite = { id: string; email: string; role: string; store_id: number | null; expires_at: string };

function StaffInvites({ stores, locale }: { stores: Store[]; locale: Locale }) {
  const vi = locale === "vi";
  const mutation = useMutation(locale);
  const [role, setRole] = useState("staff");
  const [sent, setSent] = useState<{ email: string; link: string | null }>();
  const open = useAdminData<Invite[]>(`/admin/staff-invites?v=${mutation.version}`);
  return <section className="admin-panel"><h2>{vi ? "Mời nhân viên" : "Invite staff"}</h2>
    <form className="staff-actions" key={mutation.saves} onSubmit={async (event) => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      const email = String(form.get("email"));
      setSent(undefined);
      const answer = await mutation.save("/admin/staff-invites", "POST", { email, role, store_id: role === "staff" ? Number(form.get("store")) : null, reason: form.get("reason") });
      if (answer) setSent({ email, link: (answer as { link: string | null }).link });
    }}>
      <label>Email<input type="email" name="email" required maxLength={254} autoComplete="off" /></label>
      <label>{vi ? "Vai trò" : "Role"}<select value={role} onChange={(event) => setRole(event.target.value)}>{(["staff", "admin"] as const).map((key) => <option value={key} key={key}>{roles[key][vi ? 0 : 1]}</option>)}</select></label>
      {role === "staff" && <label>{vi ? "Cửa hàng" : "Store"}<select name="store" required defaultValue=""><option value="" disabled>—</option>{stores.map((store) => <option key={store.id} value={store.id}>{vi ? store.name_vi : store.name_en}</option>)}</select></label>}
      <label>{vi ? "Lý do" : "Reason"}<input name="reason" required maxLength={1000} /></label>
      <WaitButton type="submit" busy={mutation.busy} error={mutation.error} place="invite">{vi ? "Mời" : "Invite"}</WaitButton>
    </form>
    {sent && <div role="status">{sent.link ? <>
      <p>{vi ? `Cửa hàng chưa bật gửi email. Hãy tự gửi liên kết này cho ${sent.email}. Liên kết chỉ hiện một lần, dùng một lần và hết hạn sau 72 giờ.` : `The shop does not send mail yet. Pass this link on to ${sent.email} yourself. It is shown only now, works once and expires in 72 hours.`}</p>
      <label>{vi ? "Liên kết mời" : "Invitation link"}<input readOnly value={sent.link} onFocus={(event) => event.target.select()} /></label>
      <Button type="button" variant="outline" onClick={() => void navigator.clipboard.writeText(sent.link!).then(() => saved(vi ? "Đã sao chép." : "Copied."), () => {})}>{vi ? "Sao chép" : "Copy"}</Button>
    </> : <p>{vi ? `Lời mời sẽ được gửi đến ${sent.email}.` : `The invitation goes to ${sent.email} by email.`}</p>}</div>}
    {!open.data ? <LoadStatus locale={locale} error={open.error} /> : <ul>{open.data.map((row) => { const store = stores.find((item) => item.id === row.store_id); return <li key={row.id}>
      <span>{row.email} · {roles[row.role as keyof typeof roles][vi ? 0 : 1]}{store && ` · ${vi ? store.name_vi : store.name_en}`} · {vi ? "hết hạn" : "expires"} {new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(row.expires_at))}</span>{" "}
      <Button type="button" variant="outline" disabled={mutation.busy} aria-label={vi ? `Rút lời mời của ${row.email}` : `Withdraw the invitation of ${row.email}`} onClick={() => { setSent(undefined); void mutation.save(`/admin/staff-invites/${row.id}/withdraw`, "POST", {}); }}>{vi ? "Rút lại" : "Withdraw"}</Button>
    </li>; })}</ul>}
  </section>;
}

export function StaffUsers({ locale, email }: { locale: Locale; email: string }) {
  const vi = locale === "vi";
  const [offset, setOffset] = useState(0);
  const [q, setQ] = useState("");
  const mutation = useMutation(locale);
  const stores = useAdminData<Store[]>("/admin/desk-stores");
  const users = useAdminData<User[]>(`/admin/users?offset=${offset}${q && `&q=${encodeURIComponent(q)}`}&v=${mutation.version}`);
  return <><h1>{vi ? "Người dùng và vai trò" : "Users and roles"}</h1>
    <form className="staff-actions" role="search" onSubmit={(event) => { event.preventDefault(); setQ(String(new FormData(event.currentTarget).get("q")).trim()); setOffset(0); }}>
      <Label className="grow">{vi ? "Tìm theo email hoặc tên trên đơn hàng" : "Search by email or by the name on an order"}<Input type="search" name="q" maxLength={320} /></Label>
      <Button type="submit">{vi ? "Tìm" : "Search"}</Button>
    </form>
    {!stores.data || !users.data ? <LoadStatus locale={locale} error={stores.error || users.error} /> : <div className="staff-panels">
      <StaffInvites stores={stores.data} locale={locale} />
      {!!users.data.length && <div className="desk-records">{users.data.map((row) => <UserRole key={`${row.id}:${row.role}:${row.store_id}:${row.active}:${mutation.saves}`} row={row} stores={stores.data!} locale={locale} email={email} mutation={{ ...mutation, busy: mutation.busy || users.refreshing }} />)}</div>}
      {!users.data.length && <p>{vi ? "Không tìm thấy người dùng." : "No users found."}</p>}
      <PageButtons locale={locale} offset={offset} go={setOffset} size={25} more={users.data.length === 25} />
    </div>}
  </>;
}

const localDay = (instant: Date) => new Intl.DateTimeFormat("en-CA", { dateStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(instant);
const timeLabel = (instant: string, locale: Locale) => new Intl.DateTimeFormat(locale, { timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(instant));
const minuteLabel = (minute: number) => `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;

/** The booked work of one day, in the order it starts. Bookings that start together share one time. */
function WorkshopAgenda({ bookings, day, locale, back }: { bookings: Workshop["bookings"]; day: string; locale: Locale; back: { from: string } }) {
  const vi = locale === "vi";
  const sorted = bookings.toSorted((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at) || Date.parse(a.ends_at) - Date.parse(b.ends_at));
  const times = [...new Set(sorted.map((row) => row.starts_at))].map((start) => [start, sorted.filter((row) => row.starts_at === start)] as const);
  return <ol className="workshop-times">{times.map(([start, rows]) => <li key={start}>
    {/* A booking can count toward this day and have another date itself. */}
    <time dateTime={start}>{timeLabel(start, locale)}{localDay(new Date(start)) !== day && <small>{new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(start))}</small>}</time>
    <ul>{rows.map((row) => {
      const code = `#${row.id.slice(0, 8)}`;
      return <li key={row.id}>
        <h3>{row[`name_${locale}`] ?? row.name}</h3>
        <p>{row.contact && <>{row.contact} · </>}{vi ? "Lịch" : "Booking"} {code}</p>
        <p>{vi ? "đến" : "until"} {timeLabel(row.ends_at, locale)} · {statusLabel(row.state, locale)}</p>
        {row.visit_id ? <Link to={`/admin/workshop/assessments?visit=${row.visit_id}`}>{vi ? "Mở lịch hẹn" : "Open booking"}<span className="sr-only"> {code}</span></Link>
          : row.order_id && <Link to={`/admin/orders/${row.order_id}`} state={back}>{vi ? "Xem đơn hàng" : "View order"}<span className="sr-only"> {code}</span></Link>}
      </li>;
    })}</ul>
  </li>)}</ol>;
}

export function StaffCalendar({ locale, role, mode }: { locale: Locale; role: string; mode: "pickup" | "workshop" }) {
  const vi = locale === "vi";
  const [asked, setAsked] = useState(0);
  const stores = useAdminData<Store[]>(`/admin/desk-stores${asked ? `?v=${asked}` : ""}`);
  const { pathname, search } = useLocation();
  const [params, setParams] = useSearchParams();
  const selected = Number(params.get("store")) || 0;
  const day = params.get("day") ?? localDay(new Date());
  const back = { from: pathname + search };
  const store = selected || stores.data?.[0]?.id;
  const mutation = useMutation(locale);
  const path = store && day ? `/admin/${mode}-calendar/${store}/${day}?v=${mutation.version + asked}` : null;
  const pickup = useAdminData<Slot[]>(mode === "pickup" ? path : null);
  const workshop = useAdminData<Workshop>(mode === "workshop" ? path : null);
  const busy = mutation.busy || pickup.refreshing || workshop.refreshing;

  const workshopFailed = <ErrorState title={vi ? "Không tải được lịch xưởng." : "Could not load workshop schedule."}
    action={<Button type="button" variant="outline" onClick={() => setAsked((count) => count + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />;

  function slotEditor(row?: Slot) {
    return <form className="staff-actions" onSubmit={(event) => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      void mutation.save(`/admin/pickup-slots${row ? `/${row.id}` : ""}`, row ? "PUT" : "POST", { store_id: store, starts_at: row?.starts_at ?? `${day}T${form.get("start")}:00+07:00`, ends_at: row?.ends_at ?? `${day}T${form.get("end")}:00+07:00`, capacity: Number(form.get("capacity")), closed: form.has("closed"), revision: row?.revision });
    }}>
      {!row && <><label>{vi ? "Bắt đầu" : "Starts"}<input name="start" type="time" required /></label><label>{vi ? "Kết thúc" : "Ends"}<input name="end" type="time" required /></label></>}
      <label>{vi ? "Sức chứa" : "Capacity"}<input name="capacity" type="number" defaultValue={row?.capacity ?? 1} min={0} max={2147483647} required /></label>
      {row && <label>{vi ? "Đóng khung giờ" : "Close slot"}<input name="closed" type="checkbox" defaultChecked={row.closed} /></label>}
      <WaitButton type="submit" busy={busy} error={mutation.error} place={row ? String(row.id) : "new"}>{row ? (vi ? "Lưu" : "Save") : (vi ? "Thêm khung giờ" : "Add slot")}</WaitButton>
    </form>;
  }

  return <><h1>{mode === "pickup" ? (vi ? "Lịch nhận hàng" : "Pickup calendar") : (vi ? "Lịch xưởng" : "Workshop calendar")}</h1>
    {store && stores.data ? <div className="staff-panels">
      <div className="staff-actions"><StoreSelect stores={stores.data} locale={locale} value={store} setValue={(id) => { setParams({ store: String(id), day }, { replace: true }); mutation.forget(); }} /><label>{vi ? "Ngày (giờ Việt Nam)" : "Date (Vietnam time)"}<input value={day} type="date" onChange={(event) => { setParams({ store: String(store), day: event.target.value }, { replace: true }); mutation.forget(); }} /></label></div>
      {day && (mode === "pickup" ? !pickup.data ? <LoadStatus locale={locale} error={pickup.error} /> : <>
        {role === "admin" && <section className="admin-panel" key={`${store}:${day}:${mutation.saves}`}><h2>{vi ? "Khung giờ mới" : "New pickup slot"}</h2>{slotEditor()}</section>}
        {!pickup.data.length && <Nothing next={role === "admin" ? vi ? "Thêm khung giờ ở trên hoặc chọn ngày khác." : "Add a slot above, or choose another day." : vi ? "Chọn ngày khác." : "Choose another day."}>{vi ? "Không có khung giờ." : "No pickup slots."}</Nothing>}
        {pickup.data.map((row) => <section className="admin-panel" key={`${row.id}:${row.revision}`}><h2>{timeLabel(row.starts_at, locale)}–{timeLabel(row.ends_at, locale)}</h2>
          <p>{vi ? "Sức chứa" : "Capacity"}: {row.capacity}{row.closed && (vi ? " · Đã đóng" : " · Closed")}</p>
          <ul className="staff-list">{row.appointments.map((item) => <li key={item.order_id}><Link to={`/admin/orders/${item.order_id}`} state={back}>{item.customer_name?.trim() || orderCode(item.order_id)}</Link> · {statusLabel(item.state, locale)}</li>)}</ul>
          {role === "admin" && slotEditor(row)}
        </section>)}
      </> : !workshop.data ? workshop.error ? workshopFailed : <LoadStatus locale={locale} /> : <div className="workshop-day">
        <h2>{new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "full", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(`${day}T00:00:00+07:00`))}</h2>
        {workshop.data.bookings.length ? <WorkshopAgenda bookings={workshop.data.bookings} day={day} locale={locale} back={back} />
          : <Nothing next={vi ? "Chọn ngày khác để xem lịch hẹn." : "Choose another day to see its bookings."}>{vi ? "Không có lịch xưởng trong ngày." : "No workshop bookings that day."}</Nothing>}
        {role === "admin" && <details className="admin-panel" key={`${store}:${day}:${workshop.data.revision}`}><summary>{vi ? "Giờ làm việc" : "Workshop hours"}{!!workshop.data.intervals.length && `: ${workshop.data.intervals.map((pair) => pair.map(minuteLabel).join("–")).join(", ")}`}</summary><form className="staff-actions" onSubmit={(event) => {
          event.preventDefault();
          const raw = String(new FormData(event.currentTarget).get("intervals")).trim();
          const intervals = raw ? raw.split(",").map((pair) => pair.trim().split("-").map((time) => { const [hour, minute] = time.split(":").map(Number); return hour * 60 + minute; })) : [];
          void mutation.save(`/admin/workshop/days/${store}/${day}`, "PUT", { revision: workshop.data?.revision, intervals });
        }}><label>{vi ? "Các khung giờ, phân cách bằng dấu phẩy" : "Comma-separated time ranges"}<input name="intervals" defaultValue={workshop.data.intervals.map((pair) => pair.map(minuteLabel).join("-")).join(",")} pattern="(?:[0-9]{2}:[0-9]{2}-[0-9]{2}:[0-9]{2})(?:, *[0-9]{2}:[0-9]{2}-[0-9]{2}:[0-9]{2})*" placeholder="09:00-12:00, 13:00-18:00" /></label><WaitButton type="submit" busy={busy} error={mutation.error} place="hours">{vi ? "Lưu" : "Save"}</WaitButton></form></details>}
      </div>)}
    </div> : mode === "workshop" && stores.error ? workshopFailed : <LoadStatus locale={locale} error={stores.error} />}
  </>;
}
