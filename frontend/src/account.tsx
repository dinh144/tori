import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { useCart } from "./cart";
import { CardHold } from "./card-hold";
import { useChat } from "./chat";
import { clearDraft } from "./checkout-draft";
import { StockAlertConfirm, StockAlertList } from "./stock-alert";
import { AccountAddresses } from "./account-addresses";
import { AssistantMemory } from "./assistant-memory";
import { clearRecentlyViewed } from "./recently-viewed";
import { AccountServiceHistory, historyTitle } from "./account-service-history";
import { AccountSecurity } from "./account-security";
import { pendingTwoStepSignOut, TwoStepPrompt, type SignInResult } from "./two-step";
import { orderCode, type Locale } from "./api";
import { Button } from "./components/ui/button";
import { FieldError } from "./components/ui/field";
import { Input } from "./components/ui/input";
import { Switch } from "./components/ui/switch";
import { isOnePhone } from "./one-phone";
import { useOffers, type OffersState } from "./point-offers";
import { RewardWallet } from "./rewards";
import { refundStatus } from "./refund-status";
import { request, useAdminData } from "./staff-request";
import { refreshShopSoundSession } from "./shop-sound";
import { TradeIns } from "./trade-in";
import { Loading, Nothing, PageHeader, WaitButton } from "./states";
import { optionText } from "./variant-choices";
import { day } from "./warranty";
import "./account.css";

/** The day, the first item and the number of items; the code alone where an old order has none of them. */
function orderName(order: AccountOrder, locale: Locale) {
  const count = order.item_count ?? 0;
  return [
    order.placed_at && day(order.placed_at, locale),
    locale === "vi" ? order.name_vi : order.name_en,
    count > 0 && (locale === "vi" ? `${count} sản phẩm` : `${count} ${count === 1 ? "item" : "items"}`),
  ].filter(Boolean).join(" · ") || orderCode(order.order_id);
}

/** What is paid; the state of the order already says it while a payment is awaited or checked. */
const paidStates: Record<string, Record<Locale, string>> = {
  unpaid: { en: "Not paid", vi: "Chưa trả" }, deposit_paid: { en: "Deposit paid", vi: "Đã đặt cọc" }, paid: { en: "Paid", vi: "Đã trả" },
  partly_refunded: { en: "Partly refunded", vi: "Đã hoàn một phần" }, refunded: { en: "Refunded", vi: "Đã hoàn tiền" },
};
const paidState = (order: AccountOrder, locale: Locale) => order.payment_status === "unpaid" && (order.state !== "kept" || order.cancelled) ? undefined
  : order.payment_status === "refund_due" || order.cancelled && (order.payment_status === "paid" || order.payment_status === "deposit_paid") ? refundStatus("due", locale)
  : paidStates[order.payment_status ?? ""]?.[locale];

export type AccountMode = "login" | "signup" | "verify" | "forgot" | "reset" | "order-access" | "claim";

const labels = {
  en: {
    account: "Your account", login: "Sign in", signup: "Create an account", verify: "Verify your email", forgot: "Forgot your password?",
    reset: "Set a new password", "order-access": "Find a guest order", claim: "Claim a guest order", email: "Email address", password: "Password",
    newPassword: "New password", order: "Order ID", fullOrder: "Full order ID", send: "Send email", open: "Open order", confirm: "Claim this order", next: "Continue",
    requested: "If these details match, a link will arrive by email. Open it in your browser to continue.",
    resetRequested: "If this address is eligible, we’ll try to email a reset link. Email can be delayed or expire before it is sent. Check your spam folder and request a new link if you haven’t received one after 30 minutes.",
    changed: "Password saved. You can now sign in.", error: "Could not complete this request. Check your details or request a new link.",
    wrongLogin: "The email address or password is not right. Try again, or choose “Forgot your password?” below.", failedLogin: "Could not sign you in. Try again in a few minutes.", tooMany: "Could not complete this request. Try again in a few minutes.",
    missing: "Open the link from your email to continue.", clear: "Remove guest access from this browser", cleared: "Guest access removed.",
    claimFirst: "Sign in first. Then enter the email address and the ID of the order. A link to confirm arrives at that address.",
    claimHelp: "Sign in to the account that requested this link before you confirm.", logout: "Sign out",
    logoutHelp: "When you sign out, or when your sign-in ends after 7 days, this browser forgets the orders, visits and cart made without an account, and a visit booked without an account cannot be opened online again. You can reopen an order with its full order ID and your email. For a visit, ask the store.",
    orders: "Your orders", none: "You have no orders yet.", pending: "Payment pending", checking: "Checking payment", kept: "Confirmed", closed: "Closed", cancelled: "Cancelled",
    socialHeading: "Or continue with", continueGoogle: "Continue with Google", continueFacebook: "Continue with Facebook",
    socialCheckTitle: "Check your email to continue",
    socialCheckBody: "We sent a link to your inbox. Open it in this browser to finish creating your account, or use your usual sign-in if this email already has an account.",
    socialConfirmTitle: "Confirm your email",
    socialConfirmPrompt: "Confirm only if you started this sign-up.",
    socialConfirmButton: "Confirm",
    socialConfirmFailed: "Could not confirm this link.",
    socialConfirmOtherBrowser: "Open this link in the browser where you started.",
    backToLogin: "Go to sign-in",
  },
  vi: {
    account: "Tài khoản của bạn", login: "Đăng nhập", signup: "Tạo tài khoản", verify: "Xác minh email", forgot: "Quên mật khẩu?",
    reset: "Đặt mật khẩu mới", "order-access": "Tìm đơn hàng mua không cần tài khoản", claim: "Thêm đơn hàng vào tài khoản", email: "Địa chỉ email", password: "Mật khẩu",
    newPassword: "Mật khẩu mới", order: "Mã đơn hàng", fullOrder: "Mã đơn hàng đầy đủ", send: "Gửi email", open: "Mở đơn hàng", confirm: "Thêm đơn hàng này", next: "Tiếp tục",
    requested: "Nếu thông tin khớp, bạn sẽ nhận được liên kết qua email. Hãy mở liên kết trong trình duyệt để tiếp tục.",
    resetRequested: "Nếu địa chỉ này có thể đặt lại mật khẩu, chúng tôi sẽ cố gắng gửi liên kết qua email. Email có thể đến chậm hoặc hết hạn trước khi được gửi. Hãy kiểm tra thư rác và yêu cầu liên kết mới nếu sau 30 phút bạn vẫn chưa nhận được.",
    changed: "Đã lưu mật khẩu. Bạn có thể đăng nhập ngay.", error: "Không thể hoàn tất yêu cầu. Hãy kiểm tra thông tin hoặc yêu cầu liên kết mới.",
    wrongLogin: "Email hoặc mật khẩu chưa đúng. Hãy thử lại, hoặc chọn “Quên mật khẩu?” bên dưới.", failedLogin: "Chưa đăng nhập được. Hãy thử lại sau ít phút.", tooMany: "Chưa thực hiện được yêu cầu. Hãy thử lại sau ít phút.",
    missing: "Hãy mở liên kết trong email để tiếp tục.", clear: "Xóa quyền xem đơn hàng trên trình duyệt này", cleared: "Đã xóa quyền xem đơn hàng.",
    claimFirst: "Hãy đăng nhập trước. Sau đó nhập email và mã của đơn hàng. Liên kết xác nhận sẽ được gửi đến email đó.",
    claimHelp: "Hãy đăng nhập vào tài khoản đã yêu cầu liên kết này trước khi xác nhận.", logout: "Đăng xuất",
    logoutHelp: "Khi bạn đăng xuất hoặc khi phiên đăng nhập hết hạn sau 7 ngày, trình duyệt này sẽ quên đơn hàng, lịch hẹn và giỏ hàng tạo khi chưa đăng nhập, và lịch hẹn đặt không cần tài khoản sẽ không mở lại được trên web. Đơn hàng mở lại được bằng mã đơn hàng đầy đủ và email đã đặt. Về lịch hẹn, bạn hãy liên hệ cửa hàng.",
    orders: "Đơn hàng của bạn", none: "Bạn chưa có đơn hàng nào.", pending: "Chờ thanh toán", checking: "Đang kiểm tra thanh toán", kept: "Đã xác nhận", closed: "Đã đóng", cancelled: "Đã hủy",
    socialHeading: "Hoặc tiếp tục bằng", continueGoogle: "Tiếp tục với Google", continueFacebook: "Tiếp tục với Facebook",
    socialCheckTitle: "Kiểm tra email để tiếp tục",
    socialCheckBody: "Chúng tôi đã gửi liên kết tới hộp thư của bạn. Hãy mở liên kết trong trình duyệt này để hoàn tất tạo tài khoản, hoặc đăng nhập bằng cách thông thường nếu email đã có tài khoản.",
    socialConfirmTitle: "Xác nhận email của bạn",
    socialConfirmPrompt: "Chỉ xác nhận nếu chính bạn đã bắt đầu đăng ký tài khoản này.",
    socialConfirmButton: "Xác nhận",
    socialConfirmFailed: "Không thể xác nhận liên kết này.",
    socialConfirmOtherBrowser: "Hãy mở liên kết này trên chính trình duyệt bạn đã dùng để bắt đầu đăng ký.",
    backToLogin: "Quay lại đăng nhập",
  },
};

const oauthErrors: Record<Locale, Record<string, string>> = {
  en: {
    declined: "You cancelled sign-in.",
    provider_unavailable: "This sign-in method is not enabled right now.",
    provider_error: "Google or Facebook returned an error. Please try again.",
    invalid_token: "Google or Facebook returned an invalid sign-in response. Please try again.",
    invalid_state: "Your sign-in session expired or did not match. Please try again.",
    rate_limited: "Too many attempts. Please wait a moment and try again.",
    email_missing: "This account did not share an email address, so sign-in could not continue.",
    account_unavailable: "This account is unavailable or has been disabled.",
  },
  vi: {
    declined: "Bạn đã hủy đăng nhập.",
    provider_unavailable: "Cửa hàng chưa bật cách đăng nhập này.",
    provider_error: "Google hoặc Facebook vừa trả lỗi. Vui lòng thử lại.",
    invalid_token: "Google hoặc Facebook trả về thông tin đăng nhập không hợp lệ. Vui lòng thử lại.",
    invalid_state: "Phiên đăng nhập đã hết hạn hoặc không khớp. Vui lòng thử lại.",
    rate_limited: "Bạn đã thử quá nhiều lần. Vui lòng chờ một lúc rồi thử lại.",
    email_missing: "Tài khoản này chưa cung cấp địa chỉ email nên không thể đăng nhập.",
    account_unavailable: "Tài khoản này hiện đã bị khóa hoặc không khả dụng.",
  },
};

const modes = ["login", "signup", "verify", "forgot", "reset", "order-access", "claim"] as const;
type OrderReference = { order_id: string };
type AccountProfile = { email: string; role: string; name: string | null; phone: string | null };
type AccountOrder = OrderReference & { state: "pending" | "checking" | "kept" | "closed"; cancelled?: boolean; payment_status?: string; has_bike?: boolean; placed_at?: string | null; name_en?: string | null; name_vi?: string | null; item_count?: number; currency: "VND" | "USD"; total_minor: number; card_hold_until?: string | null; revision: number };

async function api<T>(path: string, body?: Record<string, FormDataEntryValue | string>, method = body ? "POST" : "GET"): Promise<T> {
  const response = await fetch(`/api${path}`, {
    credentials: "same-origin", cache: "no-store", referrerPolicy: "no-referrer", method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body && JSON.stringify(body),
  });
  if (!response.ok) throw response.status;
  return (response.status === 204 || !response.headers.get("Content-Type")?.includes("application/json") ? undefined : await response.json()) as T;
}

/** After sign-up: where the email went. It reads the same for an address that already has an account, so nobody learns who has one. */
function SignupSent({ locale, email, change }: { locale: Locale; email: string; change: () => void }) {
  const vi = locale === "vi";
  const [sent, setSent] = useState(1);
  const [early, setEarly] = useState(true);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const status = useRef<HTMLParagraphElement>(null);

  // The button that was pressed is gone or locked by now.
  useEffect(() => { status.current?.focus(); }, []);
  useEffect(() => {
    if (!early) return;
    const timer = window.setTimeout(() => setEarly(false), 30_000);
    return () => window.clearTimeout(timer);
  }, [early]);

  async function again() {
    setBusy(true);
    setFailed(false);
    try {
      await api("/auth/email/signup", { email });
      setSent(sent + 1);
    } catch {
      setFailed(true);
    } finally {
      setEarly(true);
      setBusy(false);
      status.current?.focus();
    }
  }

  return <>
    <p role="status" ref={status} tabIndex={-1} className="notice [overflow-wrap:anywhere]" data-tone="info">{sent > 1 && (vi ? "Đã yêu cầu gửi lại. " : "Requested again. ")}{vi ? "Nếu địa chỉ này chưa có tài khoản, chúng tôi sẽ cố gắng gửi liên kết đến " : "If this address has no account yet, we’ll try to send a link to "}<strong>{email}</strong>{vi ? ". Hãy mở liên kết để đặt mật khẩu. Nếu đã có tài khoản, hãy đăng nhập hoặc đặt lại mật khẩu." : ". Open it to set your password. If it already has one, sign in or reset the password."}</p>
    <p>{vi ? "Email có thể đến chậm hoặc hết hạn trước khi được gửi. Hãy kiểm tra địa chỉ và thư rác. Nếu sau 30 phút vẫn chưa nhận được, hãy thử lại." : "Email can be delayed or expire before it is sent. Check the address and your spam folder. If it hasn’t arrived after 30 minutes, try again."}</p>
    {failed && <p role="alert">{labels[locale].tooMany}</p>}
    {/* The server sends one inbox three emails in half an hour. */}
    {sent < 3 ? <WaitButton type="button" busy={busy} disabled={early} onClick={() => void again()}>{early ? vi ? "Gửi lại được sau 30 giây" : "Send again in 30 seconds" : vi ? "Gửi lại email" : "Send the email again"}</WaitButton>
      : <p>{vi ? "Nếu vẫn chưa thấy, hãy thử lại sau 30 phút." : "If it still does not arrive, try again in 30 minutes."}</p>}
    <Button variant="outline" onClick={change}>{vi ? "Dùng địa chỉ khác" : "Use another address"}</Button>
  </>;
}

function rideReturn(id: unknown) {
  return typeof id === "string" && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id)
    ? `/rides?ride=${id}`
    : undefined;
}

function AccountForm({ locale, mode }: { locale: Locale; mode: AccountMode }) {
  const { invalidate } = useCart();
  const { forget } = useChat();
  const copy = labels[locale];
  const navigate = useNavigate();
  const location = useLocation();
  const fromTradeIn = mode === "login" && location.state?.fromTradeIn === true;
  const tradeInHeading = locale === "vi" ? "Đăng nhập để thu cũ đổi mới" : "Sign in to trade in your bike";
  const [token, setToken] = useState(() => new URLSearchParams(location.hash.slice(1)).get("token"));
  const [notice, setNotice] = useState<"requested" | "changed" | "cleared" | null>(null);
  const [sentTo, setSentTo] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<"error" | "tooMany" | "wrongLogin" | "failedLogin" | null>(null);
  const [providers, setProviders] = useState<string[]>([]);
  const [claimSignedIn, setClaimSignedIn] = useState<boolean>();
  useEffect(() => {
    if (mode !== "claim") return;
    let active = true;
    void api<AccountProfile>("/me").then((profile) => { if (active) setClaimSignedIn(profile.role === "customer"); }, () => { if (active) setClaimSignedIn(false); });
    return () => { active = false; };
  }, [mode]);
  const passwordProof = mode === "verify" || mode === "reset";
  const email = mode === "login" || mode === "signup" || mode === "forgot" || (!token && (mode === "order-access" || mode === "claim"));
  const order = !token && (mode === "order-access" || mode === "claim");
  const missing = passwordProof && !token;
  const oauthErrorCode = mode === "login" ? new URLSearchParams(location.search).get("oauth_error") : null;
  const oauthErrorMessage = oauthErrorCode
    ? (Object.hasOwn(oauthErrors[locale], oauthErrorCode) ? oauthErrors[locale][oauthErrorCode] : copy.error)
    : null;

  useEffect(() => {
    function readMailLink() {
      const nextToken = new URLSearchParams(window.location.hash.slice(1)).get("token");
      if (!nextToken) return;
      window.history.replaceState(window.history.state, "", location.pathname);
      setToken(nextToken);
      setNotice(null);
      setFailed(null);
    }
    readMailLink();
    window.addEventListener("hashchange", readMailLink);
    return () => window.removeEventListener("hashchange", readMailLink);
  }, [location.pathname]);

  useEffect(() => {
    // Without an answer the page keeps the password form only: a button that cannot work helps nobody.
    if (mode === "login") api<string[]>("/auth/providers").then(setProviders).catch(() => setProviders([]));
  }, [mode]);

  const refused = (status: unknown) => status === 429 || status === 503 ? "tooMany" : "error";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || missing) return;
    const body = Object.fromEntries(new FormData(event.currentTarget));
    if (token) body.token = token;
    setBusy(true);
    setFailed(null);
    try {
      if (mode === "login") {
        await pendingTwoStepSignOut();
        const result = await api<SignInResult>("/auth/login", body);
        if ("two_step_required" in result) {
          navigate("/account/two-step", { replace: true, state: location.state });
          return;
        }
        refreshShopSoundSession();
        forget(false); // The tab may still show the talk of somebody before them.
        invalidate();
        const { next, rideId, ...rest } = location.state ?? {};
        const toRide = rideReturn(rideId);
        // The way back to the staff chat keeps what the visitor wanted to send.
        if (next === "/support") navigate(next, { replace: true, state: rest });
        else if (toRide && result.role === "customer") navigate(toRide, { replace: true });
        // And back to the product or list where a heart was pressed.
        else if (next === "/account/security" || next === "/checkout" || /^\/(bikes|gear|riding-gear|parts-tools|search|favourites)([/?]|$)/.test(next)) navigate(next, { replace: true });
        else {
          // Signed in already: the account page reports it if this request fails.
          const role = await api<{ role: string }>("/me").then((user) => user.role, () => "customer");
          navigate(role === "customer" ? fromTradeIn ? "/account/trade-in" : "/account" : "/admin", { replace: true });
        }
      } else if (mode === "reset") {
        await pendingTwoStepSignOut();
        const result = await api<SignInResult | undefined>("/auth/email/reset", body);
        if (result && "two_step_required" in result) {
          navigate("/account/two-step", { replace: true, state: { next: "/account" } });
          return;
        }
        refreshShopSoundSession();
        forget(false);
        invalidate();
        navigate("/account", { replace: true });
      } else if ((mode === "claim" || mode === "order-access") && token) {
        const result = await api<OrderReference>(mode === "claim" ? "/order-claims" : "/order-access/redeem", body);
        navigate(`/orders/${result.order_id}`, { replace: true });
      } else {
        await api(mode === "claim" ? "/order-claims/request" : mode === "order-access" ? "/order-access" : `/auth/email/${mode}`, body);
        if (mode === "signup") setSentTo(String(body.email));
        else setNotice(passwordProof ? "changed" : "requested");
      }
    } catch (error) {
      // The same words for an unknown address and a wrong password.
      setFailed(mode !== "login" ? refused(error) : fromTradeIn && error === 429 ? "tooMany" : error === 401 ? "wrongLogin" : "failedLogin");
    } finally {
      setBusy(false);
    }
  }

  async function revoke() {
    setBusy(true);
    setFailed(null);
    try {
      await api("/order-access", undefined, "DELETE");
      setNotice("cleared");
    } catch (error) {
      setFailed(refused(error));
    } finally {
      setBusy(false);
    }
  }

  return <section className={fromTradeIn ? "trade-in-login" : "account-panel"} aria-label={fromTradeIn ? tradeInHeading : undefined} aria-labelledby={fromTradeIn ? undefined : "account-title"}>
    {fromTradeIn ? <div className="trade-in-login-intro">
      <PageHeader title={tradeInHeading} description={locale === "vi" ? "Gửi mô tả và 1–3 ảnh để cửa hàng xem xét." : "Send a description and 1–3 photos for review."} />
      <p>{locale === "vi" ? "Dùng khoản thu cũ để trừ vào giá xe mới khi nhận tại cửa hàng." : "Use your trade-in credit toward a new bike you pick up at the store."}</p>
    </div> : <h1 id="account-title">{copy[mode]}</h1>}
    <div className={fromTradeIn ? "account-panel" : undefined} style={fromTradeIn ? undefined : { display: "contents" }}>
    {mode === "login" && location.state?.reason === "recent_sign_in_required" && <p role="status">{locale === "vi" ? "Để tải dữ liệu hoặc xóa tài khoản, bạn cần đăng nhập lại bằng mật khẩu. Sau đó bạn sẽ quay về trang bảo mật. Nếu bạn đăng nhập bằng Google hoặc Facebook, hãy đặt mật khẩu ở trang bảo mật trước." : "To download your data or delete your account, sign in again with your password. You will then return to the security page. If you sign in with Google or Facebook, set a password on the security page first."}</p>}
    {mode === "login" && location.state?.reason === "two_step_setup" && <p role="status">{locale === "vi" ? "Hãy đăng nhập lại bằng mật khẩu để thiết lập xác minh hai bước. Nếu chưa có mật khẩu, hãy đặt mật khẩu ở trang bảo mật trước." : "Sign in again with your password to set up two-step verification. If you do not have a password yet, set one on the security page first."}</p>}
    {mode === "claim" && claimSignedIn === false && <p>{token ? copy.claimHelp : copy.claimFirst} <Link target="_blank" rel="noreferrer" to="/account/login">{copy.login}</Link></p>}
    {mode === "claim" && claimSignedIn && !notice && <p>{locale === "vi"
      ? token ? "Bấm xác nhận để thêm đơn hàng vào tài khoản." : "Nhập email đã đặt và mã đơn hàng. Sau đó mở liên kết xác nhận trong email."
      : token ? "Confirm to add the order to your account." : "Enter the email used to order and the order ID, then open the confirmation link in your email."}</p>}
    {notice && <p role="status" className="notice" data-tone={notice === "requested" ? "info" : "success"}>{notice === "requested" && mode === "forgot" ? copy.resetRequested : copy[notice]}</p>}
    {(failed || oauthErrorMessage) && <p role="alert">{failed ? copy[failed] : oauthErrorMessage}</p>}
    {missing && <p className="notice" data-tone="info">{copy.missing}</p>}
    {sentTo && <SignupSent locale={locale} email={sentTo} change={() => setSentTo("")} />}
    {!missing && !sentTo && notice !== "changed" && notice !== "requested" && <form onSubmit={submit}>
      {email && <label>{copy.email}<Input type="email" name="email" autoFocus={sentTo === ""} autoComplete="email" maxLength={254} required /></label>}
      {order && <label>{copy.fullOrder}<Input name="order_id" maxLength={36} required /></label>}
      {passwordProof && <p id="password-rule">{locale === "vi" ? "Mật khẩu cần ít nhất 12 ký tự." : "The password needs at least 12 characters."}</p>}
      {(passwordProof || mode === "login") && <label>{copy[passwordProof ? "newPassword" : "password"]}
        <Input type="password" name="password" autoComplete={passwordProof ? "new-password" : "current-password"} aria-describedby={passwordProof ? "password-rule" : undefined} required minLength={passwordProof ? 12 : 1} maxLength={256} />
      </label>}
      <WaitButton type="submit" busy={busy}>{token && mode === "claim" ? copy.confirm : token && mode === "order-access" ? copy.open : mode === "login" ? fromTradeIn ? busy ? (locale === "vi" ? "Đang đăng nhập…" : "Signing in…") : (locale === "vi" ? "Đăng nhập và tiếp tục" : "Sign in and continue") : copy.login : passwordProof ? copy.next : copy.send}</WaitButton>
    </form>}
    {mode === "login" && providers.length > 0 && <div className="social-login">
      <p className="social-login-heading">{copy.socialHeading}</p>
      {providers.includes("google") && <a className="button social-button" href={`/api/auth/google/start${location.state?.next === "/checkout" ? "?next=checkout" : ""}`}>
        <img className="social-logo social-logo-google" src="/google-g.svg" alt="" width={20} height={20} />
        <span>{copy.continueGoogle}</span>
      </a>}
      {providers.includes("facebook") && <a className="button social-button" href={`/api/auth/facebook/start${location.state?.next === "/checkout" ? "?next=checkout" : ""}`}>
        <img className="social-logo" src="/facebook-f.svg" alt="" width={20} height={20} />
        <span>{copy.continueFacebook}</span>
      </a>}
    </div>}
    {mode === "order-access" && !token && <WaitButton type="button" variant="outline" busy={busy} onClick={() => void revoke()}>{copy.clear}</WaitButton>}
    <nav aria-label={copy.account}>
      {(["login", "signup", "forgot", "order-access"] as const).filter((item) => item !== mode && !(mode === "claim" && item === "login") && !(fromTradeIn && item === "order-access")).map((item) => <Link key={item} to={`/account/${item}`}>{copy[item]}</Link>)}
      {fromTradeIn && <Link to="/terms">{locale === "vi" ? "Điều khoản" : "Terms"}</Link>}
    </nav>
    </div>
  </section>;
}

function PersonalSwitches({ offers: { offers, busy: offersBusy, failed: offersFailed, choose: chooseOffers }, locale }: { offers: OffersState; locale: Locale }) {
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
  // Not a word about offers while the shop runs none, unless there is a choice to take back.
  const offersShown = !offers || offers.enabled || offers.available;
  return <section aria-labelledby="personal-title">
    <h2 id="personal-title">{offersShown ? vi ? "Gợi ý và ưu đãi" : "Suggestions and offers" : vi ? "Gợi ý" : "Suggestions"}</h2>
    <p>{vi ? "Phần này tắt cho đến khi bạn bật. Khi bật, trang chủ dùng đơn hàng và xe của bạn để gợi ý đồ hợp xe và nhắc lịch bảo dưỡng, trang “Xe của tôi” ước tính ngày bảo dưỡng tới, và giỏ hàng dùng xe của bạn để gợi ý đồ lắp vừa. Chỉ bạn thấy phần này." : "This is off until you turn it on. Then the home page uses your orders and bikes to suggest gear that fits and to remind you of a service, “My bikes” estimates the next service date, and the cart uses your bikes to suggest items that fit them. Only you see it."}</p>
    {/* Until the answer is there the switch is hidden, not shown as off. */}
    <label className="account-switch"><span className={data ? "contents" : "invisible"}><Switch checked={!!data?.on} loading={busy} onCheckedChange={(on) => void choose(on)} /></span> {vi ? "Dùng đơn hàng và xe của tôi để gợi ý" : "Use my orders and bikes for suggestions"}</label>
    {offersShown && <div className={`grid w-full gap-4 ${offers ? "" : "invisible"}`}>
    <p>{vi ? "Ưu đãi điểm cũng tắt cho đến khi bạn bật. Ưu đãi dựa vào ngày bạn đặt đơn, nhận xe và đưa xe vào xưởng. Mỗi lúc có nhiều nhất một ưu đãi, ở phần Điểm thưởng bên dưới." : "Point offers are also off until you turn them on. They go by the dates of your orders, of receiving your bike and of your workshop visits. There is at most one at a time, under Reward points below."}</p>
    <label className="account-switch"><span className={offers ? "contents" : "invisible"}><Switch checked={!!offers?.enabled} loading={offersBusy} onCheckedChange={(on) => void chooseOffers(on)} /></span> {vi ? "Cho tôi xem ưu đãi điểm cá nhân" : "Show me personal point offers"}</label>
    </div>}
    {(failed || error || offersFailed) && <p role="alert">{vi ? "Không thể đọc hoặc lưu lựa chọn này. Hãy thử lại." : "Could not read or save this choice. Try again."}</p>}
  </section>;
}

type AccountTestRide = {
  id: string;
  store_name_en: string;
  store_name_vi: string;
  starts_at: string;
  ends_at: string;
  state: string;
  visit?: Record<string, string> | null;
};

const rideStates: Record<string, [string, string]> = {
  booked: ["Booked", "Đã đặt"],
  checked_in: ["Checked in", "Đã tiếp nhận"],
  completed: ["Completed", "Đã hoàn tất"],
  cancelled_by_customer: ["Cancelled", "Đã hủy"],
  cancelled_by_shop: ["Cancelled by shop", "Xưởng đã hủy"],
  no_show: ["Missed", "Vắng mặt"],
  corrected: ["Corrected", "Đã điều chỉnh"],
};

function rideClock(locale: Locale) {
  return new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", {
    timeZone: "Asia/Ho_Chi_Minh",
    dateStyle: "medium",
    timeStyle: "short",
  });
}

function AccountTestRides({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [rides, setRides] = useState<AccountTestRide[]>();
  useEffect(() => {
    let active = true;
    void api<AccountTestRide[]>("/me/test-rides").then(
      (data) => { if (active) setRides(data); },
      () => { if (active) setRides([]); },
    );
    return () => { active = false; };
  }, []);
  if (!rides?.length) return null;
  const format = rideClock(locale);
  return <>
    <h2>{vi ? "Lịch thử xe của bạn" : "Your test rides"}</h2>
    <ul className="account-orders">
      {rides.map((ride) => {
        const visit = ride.visit;
        const bike = visit
          ? [visit[`name_${locale}`] || visit.name, optionText({ size: visit.size ?? "", finish: visit.finish ?? "" }, locale)].filter(Boolean).join(" · ")
          : (vi ? "Thử xe" : "Test ride");
        const state = rideStates[ride.state];
        return <li key={ride.id}>
          <Link to={`/workshop/bookings/${ride.id}`}>{bike}</Link>
          <span>{vi ? ride.store_name_vi : ride.store_name_en} · {format.formatRange(new Date(ride.starts_at), new Date(ride.ends_at))}</span>
          <span>{state ? state[vi ? 1 : 0] : ride.state}</span>
        </li>;
      })}
    </ul>
    <Link to="/test-ride">{vi ? "Đặt lịch thử xe" : "Book a test ride"}</Link>
  </>;
}

const profileFields = ["name", "phone"] as const;
const profileCopy = {
  vi: {
    title: "Thông tin tài khoản", name: "Họ và tên", phone: "Số điện thoại", save: "Lưu thông tin",
    saved: "Đã lưu thông tin tài khoản.", failed: "Không thể lưu thông tin. Hãy thử lại.",
    expired: "Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại để lưu thông tin.",
    fix: { name: "Hãy nhập họ và tên.", phone: "Hãy nhập đúng một số điện thoại, ví dụ 0901234567. Số nước ngoài bắt đầu bằng dấu +." },
  },
  en: {
    title: "Account details", name: "Full name", phone: "Phone number", save: "Save details",
    saved: "Account details saved.", failed: "Could not save your details. Try again.",
    expired: "Your session has expired. Sign in again to save your details.",
    fix: { name: "Enter your full name.", phone: "Enter exactly one phone number, for example 0901234567. Start a number from abroad with +." },
  },
};

function ProfileForm({ profile, locale }: { profile: AccountProfile; locale: Locale }) {
  const text = profileCopy[locale];
  const [contact, setContact] = useState({ name: profile.name ?? "", phone: profile.phone ?? "" });
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "expired" | "failed">("idle");
  const [wrong, setWrong] = useState<(typeof profileFields)[number]>();

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (status === "saving") return;
    const details = { name: contact.name.trim(), phone: contact.phone.trim() };
    const field = !details.name ? "name" : !isOnePhone(details.phone) ? "phone" : undefined;
    setWrong(field);
    if (field) {
      event.currentTarget.querySelector<HTMLInputElement>(`input[name="${field}"]`)?.focus();
      return;
    }
    setStatus("saving");
    try {
      await api("/me/profile", details, "PUT");
      setContact(details);
      setStatus("saved");
    } catch (error) {
      setStatus(error === 401 ? "expired" : "failed");
    }
  }

  return <section aria-labelledby="profile-title">
    <h2 id="profile-title">{text.title}</h2>
    <form noValidate onSubmit={(event) => void save(event)}>
      {profileFields.map((field) => <div key={field}>
        <label>{text[field]}<Input name={field} autoComplete={field === "phone" ? "tel" : "name"}
          type={field === "phone" ? "tel" : "text"} required maxLength={field === "phone" ? 40 : 150}
          aria-invalid={wrong === field || undefined} aria-describedby={wrong === field ? `profile-${field}-error` : undefined}
          value={contact[field]} readOnly={status === "saving"} onChange={(event) => {
            setContact({ ...contact, [field]: event.target.value });
            if (wrong === field) setWrong(undefined);
            setStatus("idle");
          }} /></label>
        {wrong === field && <FieldError id={`profile-${field}-error`}>{text.fix[field]}</FieldError>}
      </div>)}
      <WaitButton type="submit" busy={status === "saving"}>{text.save}</WaitButton>
      {status === "saved" && <p role="status">{text.saved}</p>}
      {status === "failed" && <p role="alert">{text.failed}</p>}
      {status === "expired" && <p role="alert">{text.expired} <Link to="/account/login">{labels[locale].backToLogin}</Link></p>}
    </form>
  </section>;
}

function AccountHome({ locale }: { locale: Locale }) {
  const { invalidate } = useCart();
  const { forget } = useChat();
  const copy = labels[locale];
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [profile, setProfile] = useState<AccountProfile>();
  const [orders, setOrders] = useState<AccountOrder[]>();
  const [failed, setFailed] = useState(false);
  const offers = useOffers(profile?.role === "customer");

  useEffect(() => {
    let active = true;
    void api<AccountProfile>("/me").then(async (user) => {
      if (!active) return;
      setProfile(user);
      if (user.role === "customer") {
        const data = await api<AccountOrder[]>("/me/orders");
        if (active) setOrders(data);
      }
    }).catch((error: unknown) => {
      if (!active) return;
      if (error === 401) {
        clearRecentlyViewed();
        forget(false);
        navigate("/account/login", { replace: true, state: { fromTradeIn: pathname === "/account/trade-in" } });
      }
      else setFailed(true);
    });
    return () => { active = false; };
  }, [navigate, pathname]);

  async function logout() {
    try {
      await api("/logout", undefined, "POST");
      refreshShopSoundSession();
      clearDraft();
      clearRecentlyViewed();
      invalidate();
      forget(false); // Answers can hold their orders. The server has deleted its part.
      navigate("/account/login", { replace: true });
    } catch {
      setFailed(true);
    }
  }

  return <section className="account-panel" aria-labelledby="account-title">
    <h1 id="account-title">{copy.account}</h1>
    {failed ? <p role="alert">{copy.error}</p> : (!profile || profile.role === "customer" && !orders) && <Loading locale={locale} />}
    {profile && <><p>{profile.email}</p><p>{copy.logoutHelp}</p><Button variant="outline" onClick={() => void logout()}>{copy.logout}</Button></>}
    {profile?.role === "customer" && <ProfileForm profile={profile} locale={locale} />}
    {profile && profile.role !== "customer" && <Link to="/admin">{locale === "vi" ? "Mở trang quản lý" : "Open the staff pages"}</Link>}
    {profile && profile.role === "customer" && <Link to="/account/addresses">{locale === "vi" ? "Sổ địa chỉ" : "Address book"}</Link>}
    {profile?.role === "customer" && <Link to="/account/service-history">{historyTitle[locale]}</Link>}
    {profile && <Link to="/account/security">{locale === "vi" ? "Bảo mật và dữ liệu" : "Security and data"}</Link>}
    <Link to="/me/bikes">{locale === "vi" ? "Xe của tôi" : "My bikes"}</Link>
    {profile && profile.role === "customer" && <Link to="/favourites">{locale === "vi" ? "Sản phẩm yêu thích" : "Favourites"}</Link>}
    {orders && <Link to="/rides">{locale === "vi" ? "Chuyến đạp chung" : "Group rides"}</Link>}
    {orders && <><PersonalSwitches offers={offers} locale={locale} /><AssistantMemory locale={locale} /><h2>{copy.orders}</h2>{orders.length ? <ul className="account-orders">
      {orders.map((order) => <li key={order.order_id}>
        <Link to={`/orders/${order.order_id}`}>{orderName(order, locale)}</Link>
        {order.state === "kept" && !order.cancelled && order.has_bike !== false && <span><Link to={`/orders/${order.order_id}/handover`}>{locale === "vi" ? "Phiếu bàn giao" : "Handover Card"}</Link></span>}
        <span>{copy[order.cancelled ? "cancelled" : order.state]} · {new Intl.NumberFormat(locale, { style: "currency", currency: order.currency }).format(order.total_minor / (order.currency === "USD" ? 100 : 1))}{paidState(order, locale) && ` · ${paidState(order, locale)}`}</span>
        {orderName(order, locale) !== orderCode(order.order_id) && <span>{copy.order}: {orderCode(order.order_id)}</span>}
        <CardHold locale={locale} path={`/orders/${order.order_id}`} revision={order.revision} until={order.card_hold_until} reload={async () => setOrders(await api<AccountOrder[]>("/me/orders"))} />
      </li>)}
    </ul> : <Nothing next={<Link to="/bikes">{locale === "vi" ? "Xem xe đạp" : "Shop bikes"}</Link>}>{copy.none}</Nothing>}<Link to="/account/claim">{copy.claim}</Link><AccountTestRides locale={locale} /><StockAlertList locale={locale} /><RewardWallet offers={offers.offers} locale={locale} /><TradeIns locale={locale} focusHeading={pathname === "/account/trade-in"} /></>}
  </section>;
}

function SocialCheck({ locale }: { locale: Locale }) {
  const copy = labels[locale];
  return <section className="account-panel" aria-labelledby="account-title">
    <h1 id="account-title">{copy.socialCheckTitle}</h1>
    <p>{copy.socialCheckBody}</p>
    <nav aria-label={copy.account}><Link to="/account/login">{copy.backToLogin}</Link></nav>
  </section>;
}

function SocialConfirmation({ locale }: { locale: Locale }) {
  const copy = labels[locale];
  const location = useLocation();
  const navigate = useNavigate();
  const { invalidate } = useCart();
  const { forget } = useChat();
  const [token] = useState(() => new URLSearchParams(location.hash.slice(1)).get("token"));
  const destination = new URLSearchParams(location.search).get("next") === "checkout" ? "/checkout" : "/account";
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
      refreshShopSoundSession();
      forget(false);
      invalidate();
      navigate(destination, { replace: true });
    } catch (error) {
      setStatus(error === 409 ? "other-browser" : "failed");
    }
  }

  return <section className="account-panel" aria-labelledby="account-title">
    <h1 id="account-title">{copy.socialConfirmTitle}</h1>
    {!token ? <><p>{copy.missing}</p><nav aria-label={copy.account}><Link to="/account/login">{copy.backToLogin}</Link></nav></> :
      <form onSubmit={confirm}>
        <p>{copy.socialConfirmPrompt}</p>
        {status === "failed" && <p role="alert">{copy.socialConfirmFailed} <Link to="/account/login">{copy.backToLogin}</Link></p>}
        {status === "other-browser" && <p role="alert">{copy.socialConfirmOtherBrowser}</p>}
        <WaitButton type="submit" busy={status === "working"}>{copy.socialConfirmButton}</WaitButton>
      </form>}
  </section>;
}

const StaffInvite = lazy(() => import("./staff-invite"));

function AccountTwoStep({ locale }: { locale: Locale }) {
  const navigate = useNavigate();
  const location = useLocation();
  const { forget } = useChat();
  const { invalidate } = useCart();
  return <div className="account-panel"><TwoStepPrompt locale={locale}
    onBack={() => navigate("/account/login", { replace: true, state: location.state })}
    onVerified={(profile) => {
      refreshShopSoundSession();
      forget(false);
      invalidate();
      const { next, rideId, ...rest } = location.state ?? {};
      const toRide = rideReturn(rideId);
      if (rest.fromTradeIn === true) navigate(profile.role === "customer" ? "/account/trade-in" : "/admin", { replace: true });
      else if (next === "/support") navigate(next, { replace: true, state: rest });
      else if (toRide && profile.role === "customer") navigate(toRide, { replace: true });
      else if (next === "/account" || next === "/account/security" || next === "/checkout" || /^\/(bikes|gear|riding-gear|parts-tools|search|favourites)([/?]|$)/.test(next)) navigate(next, { replace: true });
      else navigate(new URLSearchParams(location.search).get("next") === "checkout" ? "/checkout" : "/admin", { replace: true });
    }} /></div>;
}

export function Account({ locale }: { locale: Locale }) {
  const location = useLocation();
  if (location.pathname === "/account/two-step") return <AccountTwoStep locale={locale} />;
  if (location.pathname === "/account/social-check") return <SocialCheck locale={locale} />;
  if (location.pathname === "/account/social-confirm") return <SocialConfirmation key={location.key} locale={locale} />;
  if (location.pathname === "/account/stock-alert") return <StockAlertConfirm key={location.key} locale={locale} />;
  if (location.pathname === "/account/staff-invite") return <Suspense fallback={<Loading locale={locale} />}><StaffInvite key={location.key} locale={locale} /></Suspense>;
  if (location.pathname === "/account/addresses") return <AccountAddresses locale={locale} />;
  if (location.pathname === "/account/service-history") return <AccountServiceHistory locale={locale} />;
  if (location.pathname === "/account/security") return <AccountSecurity locale={locale} />;
  const mode = modes.find((entry) => location.pathname === `/account/${entry}`);
  return mode ? <AccountForm key={location.key} locale={locale} mode={mode} /> : <AccountHome locale={locale} />;
}
