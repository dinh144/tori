import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { formatPrice, type Locale, rewardNumber } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { ConfirmButton } from "./confirm-button";
import { clearRecentlyViewed } from "./recently-viewed";
import type { Wallet } from "./rewards";
import { request, RequestError, requestError, useAdminData } from "./staff-request";
import type { TradeIn } from "./trade-in-note";
import { TwoStepSettings } from "./two-step";

/** One action at a time, its result in words, and the sign-in page once the session has ended. */
function useAction(locale: Locale) {
  const vi = locale === "vi";
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; failed?: boolean }>();
  async function run(action: () => Promise<string>, reasons: Record<number, string> = {}) {
    if (busy) return;
    setBusy(true);
    setNotice(undefined);
    try {
      setNotice({ text: await action() });
    } catch (error) {
      const status = error instanceof RequestError ? error.status : 0;
      // Back here after signing in; a step that needs a fresh sign-in says why there.
      if (status === 401) {
        clearRecentlyViewed();
        navigate("/account/login", { replace: true, state: { next: "/account/security", reason: error instanceof RequestError ? error.code : undefined } });
      }
      setNotice({ failed: true, text: reasons[status] ?? (status === 429
        ? (vi ? "Bạn đã thử quá nhiều lần. Hãy đợi rồi thử lại." : "Too many tries. Wait a while and try again.")
        : (vi ? "Không thể hoàn tất. Hãy thử lại." : "Could not complete this. Try again.")) });
    } finally {
      setBusy(false);
    }
  }
  return { busy, run, message: notice && <p role={notice.failed ? "alert" : "status"}>{notice.text}</p> };
}

function LoadState({ locale, error }: { locale: Locale; error?: boolean }) {
  const vi = locale === "vi";
  return error
    ? <p role="alert">{vi ? "Không tải được phần này." : "Could not load this part."} <Link to="/account/login">{vi ? "Đăng nhập lại" : "Sign in again"}</Link></p>
    : <p role="status">{vi ? "Đang tải…" : "Loading…"}</p>;
}

function PasswordSection({ locale, customer, onChanged }: { locale: Locale; customer: boolean; onChanged: () => void }) {
  const vi = locale === "vi";
  const { busy, run, message } = useAction(locale);
  const { data, error } = useAdminData<{ set: boolean }>("/me/password");

  function change(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const body = JSON.stringify(Object.fromEntries(new FormData(form)));
    void run(async () => {
      await request("/me/password", { method: "POST", body });
      form.reset();
      onChanged();
      const changed = vi ? "Đã đổi mật khẩu. Các thiết bị khác đã bị đăng xuất và bạn sẽ nhận được email báo." : "Password changed. Other devices were signed out and a notice is on its way by email.";
      if (!customer) return changed;
      return changed + (vi
        ? " Nếu đã bật thông báo đơn hàng, hãy bật lại trong mục Thông báo."
        : " If you had order alerts on, turn them on again in Notifications.");
    }, { 400: vi ? "Mật khẩu hiện tại chưa đúng." : "The current password is not right." });
  }

  return <section aria-labelledby="password-title">
    <h2 id="password-title">{vi ? "Mật khẩu" : "Password"}</h2>
    {message}
    {!data ? <LoadState locale={locale} error={error} /> : data.set ? <form onSubmit={change}>
      <label>{vi ? "Mật khẩu hiện tại" : "Current password"}<Input type="password" name="current_password" autoComplete="current-password" required maxLength={256} /></label>
      <label>{vi ? "Mật khẩu mới (ít nhất 12 ký tự)" : "New password (at least 12 characters)"}<Input type="password" name="password" autoComplete="new-password" required minLength={12} maxLength={256} /></label>
      <Button type="submit" disabled={busy}>{vi ? "Đổi mật khẩu" : "Change password"}</Button>
    </form> : <>
      <p>{vi ? "Bạn đăng nhập bằng Google hoặc Facebook nên chưa có mật khẩu. Để đặt mật khẩu, hãy mở liên kết gửi đến email của bạn, rồi đăng nhập lại." : "You sign in with Google or Facebook, so you have no password. To set one, open the link we send to your email address, then sign in again."}</p>
      <Button disabled={busy} onClick={() => void run(async () => {
        await request("/me/password/link", { method: "POST" });
        return vi ? "Đã gửi liên kết. Liên kết dùng được trong 30 phút." : "Link sent. It works for 30 minutes.";
      })}>{vi ? "Gửi liên kết đặt mật khẩu" : "Email me a link"}</Button>
    </>}
  </section>;
}

const moment = (value: string, locale: Locale) => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));

type Device = { id: string; browser: string | null; system: string | null; created_at: string; last_used_at: string; current: boolean };

function SessionSection({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { busy, run, message } = useAction(locale);
  const { data, error, setData } = useAdminData<Device[]>("/me/sessions");
  const name = ({ browser, system }: Device) => [browser, system].filter(Boolean).join(vi ? " trên " : " on ") || (vi ? "Thiết bị không rõ" : "Unknown device");

  const end = (id?: string) => void run(async () => {
    // 404: that session has ended already, which is what was asked for.
    await request(id ? `/me/sessions/${id}` : "/me/sessions", { method: "DELETE" }).catch((failure: unknown) => {
      if (!(failure instanceof RequestError && failure.status === 404)) throw failure;
    });
    setData(data!.filter((device) => device.current || (id && device.id !== id)));
    return id ? (vi ? "Đã đăng xuất thiết bị đó." : "That device was signed out.") : (vi ? "Đã đăng xuất mọi thiết bị khác." : "All other devices were signed out.");
  });

  return <section aria-labelledby="sessions-title">
    <h2 id="sessions-title">{vi ? "Thiết bị đang đăng nhập" : "Signed-in devices"}</h2>
    {message}
    {!data ? <LoadState locale={locale} error={error} /> : <>
      <ul className="account-sessions">{data.map((device) => <li key={device.id}>
        <strong>{name(device)}</strong>
        {device.current && <span>{vi ? "Thiết bị này" : "This device"}</span>}
        <span>{vi ? "Đăng nhập" : "Signed in"}: {moment(device.created_at, locale)}</span>
        <span>{vi ? "Dùng lần cuối" : "Last used"}: {moment(device.last_used_at, locale)}</span>
        {!device.current && <Button variant="outline" disabled={busy} aria-label={`${vi ? "Đăng xuất" : "Sign out"}: ${name(device)}, ${moment(device.created_at, locale)}`} onClick={() => end(device.id)}>{vi ? "Đăng xuất" : "Sign out"}</Button>}
      </li>)}</ul>
      {data.length > 1 && <Button variant="outline" disabled={busy} onClick={() => end()}>{vi ? "Đăng xuất mọi thiết bị khác" : "Sign out all other devices"}</Button>}
    </>}
  </section>;
}

async function download() {
  const response = await fetch("/api/me/export", { method: "POST", cache: "no-store" });
  if (!response.ok) throw await requestError(response);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await response.blob());
  link.download = "tori-data.json";
  link.click();
  URL.revokeObjectURL(link.href);
}

function DataSection({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { busy, run, message } = useAction(locale);
  return <section aria-labelledby="data-title">
    <h2 id="data-title">{vi ? "Tải dữ liệu của tôi" : "Download my data"}</h2>
    <p>{vi ? "Một tệp JSON gồm hồ sơ, địa chỉ, đơn hàng, lịch hẹn, đánh giá, tin nhắn hỗ trợ, điểm thưởng, cấu hình xe đã lưu, sản phẩm yêu thích, thông báo, chuyến đạp chung đã đăng ký, phiếu bầu, xe đã đăng, câu hỏi, bình luận, báo cáo đã gửi, chiều cao và ngân sách trợ lý đang nhớ và các câu trợ lý trả lời chưa tốt mà cửa hàng còn giữ. Tệp được tạo khi bạn bấm và chúng tôi không giữ bản sao." : "One JSON file with your profile, addresses, orders, bookings, reviews, support messages, reward points, saved setups, favourites, notifications, group ride sign-ups, votes, builds you posted, your questions, comments and reports, the height and budget the assistant remembers, and the questions the assistant did not answer well that the shop still keeps. It is made when you ask, and we keep no copy."}</p>
    {message}
    <Button disabled={busy} onClick={() => void run(async () => {
      await download();
      return vi ? "Đã tải tệp. Hãy cất tệp ở nơi chỉ bạn mở được." : "File downloaded. Keep it where only you can open it.";
    }, { 429: vi ? "Bạn vừa tải nhiều lần. Hãy thử lại sau 30 phút." : "You have downloaded it several times just now. Try again in 30 minutes." })}>{vi ? "Tải dữ liệu" : "Download data"}</Button>
  </section>;
}

function DeletionSection({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { busy, run, message } = useAction(locale);
  const { data, error, setData } = useAdminData<{ requested_at: string | null }>("/me/deletion");
  const { data: wallet, error: walletError } = useAdminData<Wallet>("/me/rewards");
  const waiting = wallet?.waiting.reduce((sum, { points }) => sum + points, 0) ?? 0;
  const lost = (wallet?.balance ?? 0) + waiting;
  const { data: tradeIns, error: tradeInError, setData: setTradeIns } = useAdminData<TradeIn[]>("/me/trade-ins");
  const received = (tradeIns ?? []).filter((row) => row.usable && row.received_order_id);
  const credits = received.map((row) => {
    const credit = formatPrice(row.credit_vnd ?? 0, locale, "VND");
    return vi
      ? `Khoản thu cũ bạn sẽ mất: ${credit}. Cửa hàng đã nhận xe cũ của bạn (${row.bike}). Nếu không muốn mất, hãy dùng khoản này trước hoặc nhắn cho cửa hàng ở trang Hỗ trợ.`
      : `Trade-in credit you will lose: ${credit}. The store already has your old bike (${row.bike}). To keep the credit, use it first or write to us on the Support page.`;
  });
  const points = lost > 0 && (vi
    ? `Số điểm thưởng bạn sẽ mất: ${rewardNumber(lost, locale)}${waiting ? ` (gồm ${rewardNumber(waiting, locale)} điểm đang chờ)` : ""}.`
    : `Reward points you will lose: ${rewardNumber(lost, locale)}${waiting ? ` (including ${rewardNumber(waiting, locale)} still waiting)` : ""}.`);
  const loss = [points, ...credits].filter(Boolean).join(" ");
  return <section aria-labelledby="deletion-title">
    <h2 id="deletion-title">{vi ? "Xóa tài khoản" : "Delete my account"}</h2>
    {message}
    {!data || !wallet || !tradeIns ? <LoadState locale={locale} error={error || walletError || tradeInError} /> : data.requested_at ? <>
      <p>{vi ? `Bạn đã gửi yêu cầu lúc ${moment(data.requested_at, locale)}. Yêu cầu đang chờ quản trị viên xác nhận. Khi được xác nhận, bạn sẽ bị đăng xuất và tài khoản không khôi phục được.` : `You sent a request on ${moment(data.requested_at, locale)}. It is waiting for an administrator. Once confirmed, you are signed out and the account cannot be restored.`}</p>
      {loss && <p><strong>{loss}</strong></p>}
      <Button variant="outline" disabled={busy} onClick={() => void run(async () => {
        await request("/me/deletion", { method: "DELETE" });
        setData({ requested_at: null });
        return vi ? "Đã rút yêu cầu. Tài khoản của bạn vẫn như cũ." : "Request withdrawn. Your account stays as it was.";
      })}>{vi ? "Rút yêu cầu" : "Withdraw the request"}</Button>
    </> : <>
      <p>{vi ? "Chúng tôi xóa email, họ tên, số điện thoại, địa chỉ, tin nhắn và thiết bị đăng nhập của bạn. Đơn hàng và thanh toán được giữ lại nhưng không còn tên." : "We delete your email, name, phone number, addresses, messages and signed-in devices. Orders and payments stay without your name."} <Link to="/privacy">{vi ? "Xem chi tiết" : "Read the details"}</Link></p>
      {loss && <p><strong>{loss}</strong></p>}
      <p>{vi ? "Yêu cầu chỉ được xác nhận khi không còn đơn hàng, trả hàng, yêu cầu bảo hành, hoàn tiền, lịch xưởng, tiền sửa xe chưa trả (trong 30 ngày sau khi sửa xong) hoặc điểm đang chờ, và không có khoản thu cũ nào quay lại sau khi bạn gửi yêu cầu." : "A request is confirmed only when no order, return, warranty claim, refund, workshop visit, unpaid repair (for 30 days after the work was finished) or waiting points are open, and no trade-in credit has come back since you asked."}</p>
      <ConfirmButton locale={locale} disabled={busy} label={vi ? "Yêu cầu xóa tài khoản" : "Request deletion"} title={vi ? "Gửi yêu cầu xóa tài khoản?" : "Ask us to delete your account?"}
        text={`${loss ? `${loss} ` : ""}${vi ? "Bạn có thể rút yêu cầu cho đến khi quản trị viên xác nhận. Hãy tải dữ liệu trước nếu bạn cần giữ lại." : "You can withdraw it until an administrator confirms. Download your data first if you want to keep it."}`}
        onConfirm={() => void run(async () => {
          try {
            setData(await request<{ requested_at: string }>("/me/deletion", { method: "POST", body: JSON.stringify({ seen_credits: Object.fromEntries(received.map(({ id, credit_vnd }) => [id, credit_vnd])) }) }));
          } catch (failure) {
            if (failure instanceof RequestError && failure.status === 409) setTradeIns(await request<TradeIn[]>("/me/trade-ins"));
            throw failure;
          }
          clearRecentlyViewed();
          return vi ? "Đã gửi yêu cầu." : "Request sent.";
        }, {
          409: vi ? "Chưa gửi yêu cầu: bạn có khoản thu cũ mới, hoặc số tiền của khoản thu cũ đã đổi. Hãy xem lại những gì bạn sẽ mất rồi gửi lại." : "Request not sent: you have a new trade-in credit, or the amount of one has changed. Check what you will lose, then ask again.",
          429: vi ? "Bạn vừa gửi yêu cầu nhiều lần. Hãy thử lại sau 30 phút." : "You have sent several requests just now. Try again in 30 minutes.",
        })} />
    </>}
  </section>;
}

export function AccountSecurity({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const navigate = useNavigate();
  const { data: profile } = useAdminData<{ role: string }>("/me");
  const [passwordChanges, setPasswordChanges] = useState(0);
  return <div className="account-panel">
    <h1>{vi ? "Bảo mật và dữ liệu" : "Security and data"}</h1>
    <Link to="/account">{vi ? "Về tài khoản" : "Back to your account"}</Link>
    <PasswordSection locale={locale} customer={profile?.role === "customer"} onChanged={() => setPasswordChanges((count) => count + 1)} />
    <TwoStepSettings locale={locale} eligible={profile?.role === "staff" || profile?.role === "admin"} onChanged={() => setPasswordChanges((count) => count + 1)}
      onSignIn={() => navigate("/account/login", { replace: true, state: { next: "/account/security", reason: "two_step_setup" } })} />
    <SessionSection key={passwordChanges} locale={locale} />
    {profile?.role === "customer" && <><DataSection locale={locale} /><DeletionSection locale={locale} /></>}
  </div>;
}
