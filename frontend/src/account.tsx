import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { useCart } from "./cart";
import { clearDraft } from "./checkout-draft";
import { AccountSecurity } from "./account-security";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Switch } from "./components/ui/switch";
import { RewardWallet } from "./rewards";
import { request, useAdminData } from "./staff-request";
import { TradeIns } from "./trade-in";
import { Loading, Nothing, WaitButton } from "./states";
import "./account.css";

export type AccountMode = "login" | "signup" | "verify" | "forgot" | "reset" | "order-access" | "claim";

const labels = {
  en: {
    account: "Your account", login: "Sign in", signup: "Create an account", verify: "Verify your email", forgot: "Forgot your password?",
    reset: "Set a new password", "order-access": "Find a guest order", claim: "Claim a guest order", email: "Email address", password: "Password",
    newPassword: "New password", order: "Order ID", send: "Send email", open: "Open order", confirm: "Claim this order", next: "Continue",
    requested: "If these details match, a link will arrive by email. Open it in your browser to continue.",
    changed: "Password saved. You can now sign in.", error: "Could not complete this request. Check your details or request a new link.",
    missing: "Open the link from your email to continue.", clear: "Remove guest access from this browser", cleared: "Guest access removed.",
    claimHelp: "Sign in to the account that requested this link before you confirm.", logout: "Sign out",
    logoutHelp: "When you sign out, this browser forgets the orders, visits and cart made without an account, and a visit booked without an account cannot be opened online again.",
    orders: "Your orders", none: "You have no orders yet.", pending: "Payment pending", checking: "Checking payment", kept: "Confirmed", closed: "Closed", cancelled: "Cancelled",
  },
  vi: {
    account: "Tài khoản của bạn", login: "Đăng nhập", signup: "Tạo tài khoản", verify: "Xác minh email", forgot: "Quên mật khẩu?",
    reset: "Đặt mật khẩu mới", "order-access": "Tìm đơn hàng mua không cần tài khoản", claim: "Thêm đơn hàng vào tài khoản", email: "Địa chỉ email", password: "Mật khẩu",
    newPassword: "Mật khẩu mới", order: "Mã đơn hàng", send: "Gửi email", open: "Mở đơn hàng", confirm: "Thêm đơn hàng này", next: "Tiếp tục",
    requested: "Nếu thông tin khớp, bạn sẽ nhận được liên kết qua email. Hãy mở liên kết trong trình duyệt để tiếp tục.",
    changed: "Đã lưu mật khẩu. Bạn có thể đăng nhập ngay.", error: "Không thể hoàn tất yêu cầu. Hãy kiểm tra thông tin hoặc yêu cầu liên kết mới.",
    missing: "Hãy mở liên kết trong email để tiếp tục.", clear: "Xóa quyền xem đơn hàng trên trình duyệt này", cleared: "Đã xóa quyền xem đơn hàng.",
    claimHelp: "Hãy đăng nhập vào tài khoản đã yêu cầu liên kết này trước khi xác nhận.", logout: "Đăng xuất",
    logoutHelp: "Khi bạn đăng xuất, trình duyệt này sẽ quên đơn hàng, lịch hẹn và giỏ hàng tạo khi chưa đăng nhập, và lịch hẹn đặt không cần tài khoản sẽ không mở lại được trên web.",
    orders: "Đơn hàng của bạn", none: "Bạn chưa có đơn hàng nào.", pending: "Chờ thanh toán", checking: "Đang kiểm tra thanh toán", kept: "Đã xác nhận", closed: "Đã đóng", cancelled: "Đã hủy",
  },
};

const modes = ["login", "signup", "verify", "forgot", "reset", "order-access", "claim"] as const;
type OrderReference = { order_id: string };
type AccountOrder = OrderReference & { state: "pending" | "checking" | "kept" | "closed"; cancelled?: boolean; currency: "VND" | "USD"; total_minor: number };

async function api<T>(path: string, body?: Record<string, FormDataEntryValue | string>, method = body ? "POST" : "GET"): Promise<T> {
  const response = await fetch(`/api${path}`, {
    credentials: "same-origin", cache: "no-store", referrerPolicy: "no-referrer", method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body && JSON.stringify(body),
  });
  if (!response.ok) throw response.status;
  return (response.status === 204 || response.status === 202 ? undefined : await response.json()) as T;
}

function AccountForm({ locale, mode }: { locale: Locale; mode: AccountMode }) {
  const { invalidate } = useCart();
  const copy = labels[locale];
  const navigate = useNavigate();
  const location = useLocation();
  const [token, setToken] = useState(() => new URLSearchParams(location.hash.slice(1)).get("token"));
  const [notice, setNotice] = useState<"requested" | "changed" | "cleared" | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const passwordProof = mode === "verify" || mode === "reset";
  const email = mode === "login" || mode === "signup" || mode === "forgot" || (!token && (mode === "order-access" || mode === "claim"));
  const order = !token && (mode === "order-access" || mode === "claim");
  const missing = passwordProof && !token;

  useEffect(() => {
    function readMailLink() {
      const nextToken = new URLSearchParams(window.location.hash.slice(1)).get("token");
      if (!nextToken) return;
      window.history.replaceState(window.history.state, "", location.pathname);
      setToken(nextToken);
      setNotice(null);
      setFailed(false);
    }
    readMailLink();
    window.addEventListener("hashchange", readMailLink);
    return () => window.removeEventListener("hashchange", readMailLink);
  }, [location.pathname]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || missing) return;
    const body = Object.fromEntries(new FormData(event.currentTarget));
    if (token) body.token = token;
    setBusy(true);
    setFailed(false);
    try {
      if (mode === "login") {
        await api("/auth/login", body);
        invalidate();
        navigate(location.state?.next === "/account/security" ? "/account/security" : "/account", { replace: true });
      } else if (mode === "reset") {
        await api("/auth/email/reset", body);
        invalidate();
        navigate("/account", { replace: true });
      } else if ((mode === "claim" || mode === "order-access") && token) {
        const result = await api<OrderReference>(mode === "claim" ? "/order-claims" : "/order-access/redeem", body);
        navigate(`/orders/${result.order_id}`, { replace: true });
      } else {
        await api(mode === "claim" ? "/order-claims/request" : mode === "order-access" ? "/order-access" : `/auth/email/${mode}`, body);
        setNotice(passwordProof ? "changed" : "requested");
      }
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  async function revoke() {
    setBusy(true);
    setFailed(false);
    try {
      await api("/order-access", undefined, "DELETE");
      setNotice("cleared");
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return <section className="account-panel" aria-labelledby="account-title">
    <h1 id="account-title">{copy[mode]}</h1>
    {mode === "login" && location.state?.reason === "recent_sign_in_required" && <p role="status">{locale === "vi" ? "Để tải dữ liệu hoặc xóa tài khoản, bạn cần đăng nhập lại bằng mật khẩu. Sau đó bạn sẽ quay về trang bảo mật. Nếu bạn đăng nhập bằng Google hoặc Facebook, hãy đặt mật khẩu ở trang bảo mật trước." : "To download your data or delete your account, sign in again with your password. You will then return to the security page. If you sign in with Google or Facebook, set a password on the security page first."}</p>}
    {mode === "claim" && <p>{copy.claimHelp} <Link target="_blank" rel="noreferrer" to="/account/login">{copy.login}</Link></p>}
    {notice && <p role="status" className="notice" data-tone={notice === "requested" ? "info" : "success"}>{copy[notice]}</p>}
    {failed && <p role="alert">{copy.error}</p>}
    {missing && <p className="notice" data-tone="info">{copy.missing}</p>}
    {!missing && notice !== "changed" && notice !== "requested" && <form onSubmit={submit}>
      {email && <label>{copy.email}<Input type="email" name="email" autoComplete="email" maxLength={254} required /></label>}
      {order && <label>{copy.order}<Input name="order_id" maxLength={36} required /></label>}
      {(passwordProof || mode === "login") && <label>{copy[passwordProof ? "newPassword" : "password"]}
        <Input type="password" name="password" autoComplete={passwordProof ? "new-password" : "current-password"} required minLength={passwordProof ? 12 : 1} maxLength={256} />
      </label>}
      <WaitButton type="submit" busy={busy}>{token && mode === "claim" ? copy.confirm : token && mode === "order-access" ? copy.open : mode === "login" ? copy.login : passwordProof ? copy.next : copy.send}</WaitButton>
    </form>}
    {mode === "order-access" && !token && <WaitButton type="button" variant="outline" busy={busy} onClick={() => void revoke()}>{copy.clear}</WaitButton>}
    <nav aria-label={copy.account}>
      {(["login", "signup", "forgot", "order-access"] as const).filter((item) => item !== mode).map((item) => <Link key={item} to={`/account/${item}`}>{copy[item]}</Link>)}
    </nav>
  </section>;
}

function PersonalSwitch({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { data, error, setData } = useAdminData<{ on: boolean }>("/me/home");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  async function choose(on: boolean) {
    setBusy(true);
    setFailed(false);
    try {
      await request("/me/home", { method: "PUT", body: JSON.stringify({ on }) });
      setData({ on });
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  return <section aria-labelledby="personal-title">
    <h2 id="personal-title">{vi ? "Gợi ý cho bạn" : "Suggestions for you"}</h2>
    <p>{vi ? "Trang chủ dùng đơn hàng và xe của bạn để gợi ý đồ hợp xe và nhắc lịch bảo dưỡng. Giỏ hàng dùng xe của bạn để gợi ý đồ lắp vừa. Khi bạn tắt, cả hai không dùng nữa. Chỉ bạn thấy phần này." : "The home page uses your orders and bikes to suggest gear that fits and to remind you of a service. The cart uses your bikes to suggest items that fit them. When this is off, neither does. Only you see it."}</p>
    {data && <label className="account-switch"><Switch checked={data.on} loading={busy} onCheckedChange={(on) => void choose(on)} /> {vi ? "Dùng đơn hàng và xe của tôi để gợi ý" : "Use my orders and bikes for suggestions"}</label>}
    {(failed || error) && <p role="alert">{vi ? "Không thể đọc hoặc lưu lựa chọn này. Hãy thử lại." : "Could not read or save this choice. Try again."}</p>}
  </section>;
}

function AccountHome({ locale }: { locale: Locale }) {
  const { invalidate } = useCart();
  const copy = labels[locale];
  const navigate = useNavigate();
  const [profile, setProfile] = useState<{ email: string; role: string }>();
  const [orders, setOrders] = useState<AccountOrder[]>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    void api<{ email: string; role: string }>("/me").then(async (user) => {
      if (!active) return;
      setProfile(user);
      if (user.role === "customer") {
        const data = await api<AccountOrder[]>("/me/orders");
        if (active) setOrders(data);
      }
    }).catch((error: unknown) => {
      if (!active) return;
      if (error === 401) navigate("/account/login", { replace: true });
      else setFailed(true);
    });
    return () => { active = false; };
  }, [navigate]);

  async function logout() {
    try {
      await api("/logout", undefined, "POST");
      clearDraft();
      invalidate();
      navigate("/account/login", { replace: true });
    } catch {
      setFailed(true);
    }
  }

  return <section className="account-panel" aria-labelledby="account-title">
    <h1 id="account-title">{copy.account}</h1>
    {failed ? <p role="alert">{copy.error}</p> : (!profile || profile.role === "customer" && !orders) && <Loading locale={locale} />}
    {profile && <><p>{profile.email}</p><p>{copy.logoutHelp}</p><Button variant="outline" onClick={() => void logout()}>{copy.logout}</Button></>}
    {profile && <Link to="/account/security">{locale === "vi" ? "Bảo mật và dữ liệu" : "Security and data"}</Link>}
    <Link to="/me/bikes">{locale === "vi" ? "Xe của tôi" : "My bikes"}</Link>
    {orders && <><h2>{copy.orders}</h2>{orders.length ? <ul className="account-orders">
      {orders.map((order) => <li key={order.order_id}>
        <Link to={`/orders/${order.order_id}`}>{order.order_id}</Link>
        {order.state === "kept" && !order.cancelled && <span><Link to={`/orders/${order.order_id}/handover`}>{locale === "vi" ? "Phiếu bàn giao" : "Handover Card"}</Link></span>}
        <span>{copy[order.cancelled ? "cancelled" : order.state]} · {new Intl.NumberFormat(locale, { style: "currency", currency: order.currency }).format(order.total_minor / (order.currency === "USD" ? 100 : 1))}</span>
      </li>)}
    </ul> : <Nothing next={<Link to="/bikes">{locale === "vi" ? "Xem xe đạp" : "Shop bikes"}</Link>}>{copy.none}</Nothing>}<Link to="/account/claim">{copy.claim}</Link><RewardWallet locale={locale} /><TradeIns locale={locale} /><PersonalSwitch locale={locale} /></>}
  </section>;
}

function SocialConfirmation() {
  const location = useLocation();
  const navigate = useNavigate();
  const { invalidate } = useCart();
  const [token] = useState(() => new URLSearchParams(location.hash.slice(1)).get("token"));
  const [status, setStatus] = useState<"ready" | "working" | "failed" | "other-browser">("ready");

  useEffect(() => {
    window.history.replaceState(window.history.state, "", location.pathname);
  }, [location.pathname]);

  async function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token || status === "working") return;
    setStatus("working");
    try {
      await api("/auth/social/confirm", { token });
      invalidate();
      navigate("/account", { replace: true });
    } catch (error) {
      setStatus(error === 409 ? "other-browser" : "failed");
    }
  }

  return <section className="account-panel" aria-labelledby="account-title">
    <h1 id="account-title">Confirm your email</h1>
    {!token ? <p>Open the link in your email to continue.</p> :
      <form onSubmit={confirm}>
        <p>Confirm only if you started this sign-up.</p>
        {status === "failed" && <p role="alert">Could not confirm this link. <Link to="/account/login">Go to sign-in</Link></p>}
        {status === "other-browser" && <p role="alert">Open this link in the browser where you started.</p>}
        <WaitButton type="submit" busy={status === "working"}>Confirm</WaitButton>
      </form>}
  </section>;
}

export function Account({ locale }: { locale: Locale }) {
  const location = useLocation();
  if (location.pathname === "/account/social-check") {
    return <section className="account-panel"><h1>Check your email to continue</h1></section>;
  }
  if (location.pathname === "/account/social-confirm") return <SocialConfirmation key={location.key} />;
  if (location.pathname === "/account/security") return <AccountSecurity locale={locale} />;
  const mode = modes.find((entry) => location.pathname === `/account/${entry}`);
  return mode ? <AccountForm key={location.key} locale={locale} mode={mode} /> : <AccountHome locale={locale} />;
}
