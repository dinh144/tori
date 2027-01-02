import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { ChevronRight } from "lucide-react";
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
import { formatPrice, orderCode, type Locale } from "./api";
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
import { ErrorState, Loading, Nothing, PageHeader, WaitButton } from "./states";
import { optionText } from "./variant-choices";
import { day } from "./warranty";
import "./account.css";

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
    account: "Your account", login: "Sign in", signup: "Create an account", verify: "Verify email", forgot: "Forgot your password?",
    reset: "Set a new password", "order-access": "Find a guest order", claim: "Claim a guest order", email: "Email address", password: "Password",
    newPassword: "New password", order: "Order ID", fullOrder: "Full order ID", open: "Open order",
    requested: "If these details match, a link will arrive by email. Open it in your browser to continue.",
    resetRequested: "If this address is eligible, we’ll try to email a reset link. Email can be delayed or expire before it is sent. Check your spam folder and request a new link if you haven’t received one after 30 minutes.",
    changed: "Password saved. You can now sign in.", error: "Could not complete this request. Check your details or request a new link.",
    wrongLogin: "Incorrect email or password.", failedLogin: "Could not sign you in. Try again in a few minutes.", tooMany: "Could not complete this request. Try again in a few minutes.",
    loginToCheckout: "You’ll return to checkout after signing in.", signingIn: "Signing in…",
    enterEmail: "Enter your email address.", enterPassword: "Enter your password.",
    clear: "Remove guest access from this browser", cleared: "Guest access removed.",
    logout: "Sign out",
    logoutSummary: "This browser clears guest access.",
    logoutMore: "Learn more",
    logoutHelp: "When you sign out, or when your sign-in ends after 7 days, this browser forgets the orders, visits and cart made without an account, and a visit booked without an account cannot be opened online again. You can reopen an order with its full order ID and your email. For a visit, ask the store.",
    orders: "Your orders", none: "You have no orders yet.", pending: "Payment pending", checking: "Checking payment", kept: "Confirmed", closed: "Closed", cancelled: "Cancelled",
    socialHeading: "Or continue with", continueGoogle: "Continue with Google", continueFacebook: "Continue with Facebook",
    socialCheckTitle: "Check your email to continue",
    socialCheckBody: "We sent a link to your inbox. Open it in this browser to finish creating your account, or use your usual sign-in if this email already has an account.",
    socialConfirmTitle: "Confirm email",
    socialConfirmPrompt: "Confirm only if you started this sign-up.",
    socialConfirmButton: "Confirm signup",
    socialConfirmBusy: "Confirming…",
    socialConfirmFailed: "Could not confirm this link.",
    socialConfirmOtherBrowser: "Open the link in the browser you used to sign up.",
    backToLogin: "Go to sign-in",
  },
  vi: {
    account: "Tài khoản của bạn", login: "Đăng nhập", signup: "Tạo tài khoản", verify: "Xác minh email", forgot: "Quên mật khẩu?",
    reset: "Đặt mật khẩu mới", "order-access": "Tìm đơn hàng mua không cần tài khoản", claim: "Thêm đơn hàng vào tài khoản", email: "Địa chỉ email", password: "Mật khẩu",
    newPassword: "Mật khẩu mới", order: "Mã đơn hàng", fullOrder: "Mã đơn hàng đầy đủ", open: "Mở đơn hàng",
    requested: "Nếu thông tin khớp, bạn sẽ nhận được liên kết qua email. Hãy mở liên kết trong trình duyệt để tiếp tục.",
    resetRequested: "Nếu địa chỉ này có thể đặt lại mật khẩu, chúng tôi sẽ cố gắng gửi liên kết qua email. Email có thể đến chậm hoặc hết hạn trước khi được gửi. Hãy kiểm tra thư rác và yêu cầu liên kết mới nếu sau 30 phút bạn vẫn chưa nhận được.",
    changed: "Đã lưu mật khẩu. Bạn có thể đăng nhập ngay.", error: "Không thể hoàn tất yêu cầu. Hãy kiểm tra thông tin hoặc yêu cầu liên kết mới.",
    wrongLogin: "Email hoặc mật khẩu chưa đúng.", failedLogin: "Chưa đăng nhập được. Hãy thử lại sau ít phút.", tooMany: "Chưa thực hiện được yêu cầu. Hãy thử lại sau ít phút.",
    loginToCheckout: "Đăng nhập xong, bạn sẽ quay lại thanh toán.", signingIn: "Đang đăng nhập…",
    enterEmail: "Nhập địa chỉ email.", enterPassword: "Nhập mật khẩu.",
    clear: "Xóa quyền xem đơn hàng trên trình duyệt này", cleared: "Đã xóa quyền xem đơn hàng.",
    logout: "Đăng xuất",
    logoutSummary: "Trình duyệt sẽ quên dữ liệu khách.",
    logoutMore: "Tìm hiểu thêm",
    logoutHelp: "Khi bạn đăng xuất hoặc khi phiên đăng nhập hết hạn sau 7 ngày, trình duyệt này sẽ quên đơn hàng, lịch hẹn và giỏ hàng tạo khi chưa đăng nhập, và lịch hẹn đặt không cần tài khoản sẽ không mở lại được trên web. Đơn hàng mở lại được bằng mã đơn hàng đầy đủ và email đã đặt. Về lịch hẹn, bạn hãy liên hệ cửa hàng.",
    orders: "Đơn hàng của bạn", none: "Bạn chưa có đơn hàng nào.", pending: "Chờ thanh toán", checking: "Đang kiểm tra thanh toán", kept: "Đã xác nhận", closed: "Đã đóng", cancelled: "Đã hủy",
    socialHeading: "Hoặc tiếp tục bằng", continueGoogle: "Tiếp tục với Google", continueFacebook: "Tiếp tục với Facebook",
    socialCheckTitle: "Kiểm tra email để tiếp tục",
    socialCheckBody: "Chúng tôi đã gửi liên kết tới hộp thư của bạn. Hãy mở liên kết trong trình duyệt này để hoàn tất tạo tài khoản, hoặc đăng nhập bằng cách thông thường nếu email đã có tài khoản.",
    socialConfirmTitle: "Xác nhận email",
    socialConfirmPrompt: "Chỉ xác nhận nếu chính bạn đã bắt đầu đăng ký tài khoản này.",
    socialConfirmButton: "Xác nhận đăng ký",
    socialConfirmBusy: "Đang xác nhận…",
    socialConfirmFailed: "Không thể xác nhận liên kết này.",
    socialConfirmOtherBrowser: "Mở liên kết trong trình duyệt đã dùng để đăng ký.",
    backToLogin: "Quay lại đăng nhập",
  },
};

const mailCopy = {
  vi: {
    signup: { action: "Gửi liên kết xác minh", busy: "Đang gửi…", error: "Chưa gửi được yêu cầu xác minh. Hãy thử lại." },
    forgot: { action: "Gửi liên kết đặt lại mật khẩu", busy: "Đang gửi…", error: "Chưa gửi được yêu cầu đặt lại mật khẩu." },
    verify: { action: "Xác minh và đặt mật khẩu", busy: "Đang xác minh…", error: "Không kết nối được. Hãy thử lại." },
    reset: { action: "Lưu mật khẩu mới", busy: "Đang lưu…", error: "Không kết nối được. Hãy thử lại." },
    signupHelp: "Mở liên kết trong email để đặt mật khẩu.",
    verifyMissing: "Mở liên kết trong email đăng ký.",
    resetMissing: "Mở liên kết đặt lại mật khẩu trong email.",
    verifyRefused: "Không xác minh được email bằng liên kết này.",
    resetRefused: "Không đặt lại được mật khẩu bằng liên kết này.",
    freshLink: "Yêu cầu liên kết mới",
    rule: "Mật khẩu cần ít nhất 12 ký tự.",
    short: "Dùng ít nhất 12 ký tự.",
  },
  en: {
    signup: { action: "Send verification link", busy: "Sending…", error: "Could not request verification. Try again." },
    forgot: { action: "Send reset link", busy: "Sending…", error: "Could not request a password reset." },
    verify: { action: "Verify and set password", busy: "Verifying…", error: "Unable to connect. Try again." },
    reset: { action: "Save new password", busy: "Saving…", error: "Unable to connect. Try again." },
    signupHelp: "Open the email link to set your password.",
    verifyMissing: "Open the link in your registration email.",
    resetMissing: "Open the reset link in your email.",
    verifyRefused: "Could not verify your email with this link.",
    resetRefused: "Could not reset your password with this link.",
    freshLink: "Request a new link",
    rule: "The password needs at least 12 characters.",
    short: "Use at least 12 characters.",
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
const orderAccessText = {
  vi: {
    title: "Tra cứu đơn hàng",
    help: "Dùng email đặt hàng và mã đầy đủ trong email xác nhận.",
    send: "Gửi liên kết xem đơn",
    sending: "Đang gửi…",
    missingId: "Nhập mã đơn hàng đầy đủ.",
    failedRequest: "Không gửi được yêu cầu. Hãy kiểm tra email và mã đơn đầy đủ.",
    failedProof: "Không mở được đơn hàng bằng liên kết này. Hãy tra cứu lại để nhận liên kết mới.",
    failedOpen: "Chưa mở được đơn hàng. Hãy thử lại.",
    retry: "Tra cứu lại",
    browser: "Quyền xem trên trình duyệt này",
    browserHelp: "Quyền xem từ liên kết được lưu trên trình duyệt này.",
    failedClear: "Chưa xóa được quyền xem trên trình duyệt này. Hãy thử lại.",
  },
  en: {
    title: "Find an order",
    help: "Use the purchase email and full ID from the confirmation email.",
    send: "Send order link",
    sending: "Sending…",
    missingId: "Enter the full order ID.",
    failedRequest: "Request failed. Check the email and full order ID.",
    failedProof: "Could not open the order with this link. Look it up again to get a new link.",
    failedOpen: "Could not open the order. Try again.",
    retry: "Look up again",
    browser: "Access on this browser",
    browserHelp: "Access from an order link is saved on this browser.",
    failedClear: "Could not remove access on this browser. Try again.",
  },
};
const claimText = {
  vi: {
    title: "Thêm đơn vào tài khoản",
    signIn: "Đăng nhập vào tài khoản sẽ nhận đơn hàng này.",
    proofSignIn: "Đăng nhập vào tài khoản đã yêu cầu liên kết này.",
    returnHere: "Đăng nhập trong thẻ mới rồi quay lại đây.",
    lookup: "Chỉ xem đơn hàng",
    checking: "Đang kiểm tra tài khoản…",
    checkFailed: "Không kiểm tra được tài khoản.",
    retry: "Thử lại",
    help: "Thêm đơn đã mua vào lịch sử đơn hàng. Liên kết xác nhận sẽ được gửi đến email bạn dùng để đặt hàng.",
    send: "Gửi liên kết xác nhận",
    sending: "Đang gửi…",
    confirmHelp: "Đơn hàng sẽ xuất hiện trong tài khoản của bạn. Quyền xem đơn qua liên kết khách sẽ bị xóa.",
    confirm: "Thêm đơn vào tài khoản",
    confirming: "Đang thêm đơn…",
    failedRequest: "Chưa gửi được yêu cầu thêm đơn. Kiểm tra email và mã đơn đầy đủ.",
    failedConfirm: "Chưa thêm được đơn hàng. Hãy thử lại.",
    failedProof: "Không thêm được đơn hàng.",
    newProof: "Yêu cầu liên kết mới",
  },
  en: {
    title: "Link an order",
    signIn: "Sign in to the account that will receive this order.",
    proofSignIn: "Sign in to the account that requested this link.",
    returnHere: "Use the new tab to sign in, then come back here.",
    lookup: "Just look up an order",
    checking: "Checking your account…",
    checkFailed: "Could not check account.",
    retry: "Try again",
    help: "Add a past purchase to your order history. We’ll send a confirmation link to the email address you used to order.",
    send: "Send confirmation link",
    sending: "Sending…",
    confirmHelp: "The order will appear in your account. Guest links that opened the order will lose access.",
    confirm: "Link order",
    confirming: "Linking order…",
    failedRequest: "Could not request a link. Check your purchase email and full order ID.",
    failedConfirm: "Could not link the order. Try again.",
    failedProof: "Could not link order.",
    newProof: "Request a new link",
  },
};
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

function OrderMailboxFields({ locale, orderId, setOrderId, autoFocus }: {
  locale: Locale; orderId: string; setOrderId: (value: string) => void; autoFocus?: boolean;
}) {
  const copy = labels[locale];
  return <>
    <label>{copy.email}<Input type="email" name="email" autoFocus={autoFocus} autoComplete="email" maxLength={254} required /></label>
    <div className="order-access-id">
      <label>{copy.fullOrder}<Input name="order_id" value={orderId} maxLength={36} required spellCheck={false} autoCapitalize="none"
        onInvalid={(event) => event.currentTarget.setCustomValidity(orderAccessText[locale].missingId)}
        onChange={(event) => { event.currentTarget.setCustomValidity(""); setOrderId(event.currentTarget.value); }} /></label>
      {orderId.length > 24 && <p className="order-access-readback" aria-hidden="true">{orderId}</p>}
    </div>
  </>;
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
  const [notice, setNotice] = useState<"requested" | "changed" | null>(null);
  const [sentTo, setSentTo] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<"error" | "tooMany" | "wrongLogin" | "failedLogin" | "invalidOrderProof" | "invalidClaimProof" | "invalidPasswordProof" | null>(null);
  const [providers, setProviders] = useState<string[]>([]);
  const [claimStatus, setClaimStatus] = useState<"checking" | "customer" | "guest" | "error">("checking");
  const [claimCheck, setClaimCheck] = useState(0);
  const latestClaimCheck = useRef(0);
  const [orderId, setOrderId] = useState("");
  const [lookupAgain, setLookupAgain] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearResult, setClearResult] = useState<"done" | "error" | "tooMany" | null>(null);
  const orderStatus = useRef<HTMLParagraphElement>(null);
  const mailStatus = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (mode !== "claim") return;
    async function check() {
      if (document.visibilityState === "hidden") return;
      const attempt = ++latestClaimCheck.current;
      try {
        const profile = await api<AccountProfile>("/me");
        if (attempt === latestClaimCheck.current) setClaimStatus(profile.role === "customer" ? "customer" : "guest");
      } catch (error) {
        if (attempt === latestClaimCheck.current) setClaimStatus(error === 401 ? "guest" : "error");
      }
    }
    void check();
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    return () => {
      latestClaimCheck.current++;
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
    };
  }, [mode, claimCheck]);
  const passwordProof = mode === "verify" || mode === "reset";
  const email = mode === "login" || mode === "signup" || mode === "forgot";
  const missing = passwordProof && !token;
  const login = mode === "login";
  const fromCheckout = login && location.state?.next === "/checkout";
  const oauthErrorCode = login ? new URLSearchParams(location.search).get("oauth_error") : null;
  const oauthErrorMessage = oauthErrorCode
    ? (Object.hasOwn(oauthErrors[locale], oauthErrorCode) ? oauthErrors[locale][oauthErrorCode] : copy.error)
    : null;
  const mail = mailCopy[locale];
  const task = mode === "signup" || mode === "forgot" || mode === "verify" || mode === "reset" ? mail[mode] : undefined;
  const message = failed === "error" && task ? task.error :
    failed && failed !== "invalidOrderProof" && failed !== "invalidClaimProof" && failed !== "invalidPasswordProof" ? copy[failed] : oauthErrorMessage;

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

  useEffect(() => {
    if (((mode === "order-access" || mode === "claim") && notice === "requested") || failed === "invalidClaimProof") orderStatus.current?.focus();
  }, [mode, notice, failed]);
  useEffect(() => {
    if (notice || failed === "invalidPasswordProof") mailStatus.current?.focus();
  }, [notice, failed]);

  const refused = (status: unknown) => status === 429 || status === 503 ? "tooMany" : "error";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || clearing || missing || failed === "invalidPasswordProof" || (mode === "claim" && claimStatus !== "customer")) return;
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
        else if (next === "/account/security" || next === "/checkout" || next === "/me/bikes" || /^\/(bikes|gear|riding-gear|parts-tools|search|favourites)([/?]|$)/.test(next)) navigate(next, { replace: true });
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
      if (mode === "order-access" && token && (error === 400 || error === 422)) setFailed("invalidOrderProof");
      else if (mode === "claim" && error === 401) {
        latestClaimCheck.current++;
        setClaimStatus("guest");
      }
      else if (mode === "claim" && token && (error === 400 || error === 422)) setFailed("invalidClaimProof");
      else if (passwordProof && (error === 400 || error === 422 && token?.length !== 43)) setFailed("invalidPasswordProof");
      else setFailed(mode !== "login" ? refused(error) : fromTradeIn && error === 429 ? "tooMany" : error === 401 ? "wrongLogin" : "failedLogin");
    } finally {
      setBusy(false);
    }
  }

  async function revoke() {
    if (busy || clearing) return;
    setClearing(true);
    setClearResult(null);
    try {
      await api("/order-access", undefined, "DELETE");
      setClearResult("done");
    } catch (error) {
      setClearResult(refused(error));
    } finally {
      setClearing(false);
    }
  }

  if (mode === "claim") {
    const text = claimText[locale];
    const guest = claimStatus === "guest";
    const proofRefused = failed === "invalidClaimProof";
    const help = guest ? token ? text.proofSignIn : text.signIn
      : claimStatus === "customer" && !notice && !proofRefused ? token ? text.confirmHelp : text.help : undefined;
    return <section className="account-claim" aria-label={text.title}>
      <PageHeader title={text.title} description={help} />
      <div className="account-panel account-claim-card">
        {claimStatus === "checking" ? <p role="status">{text.checking}</p>
          : claimStatus === "error" ? <ErrorState title={text.checkFailed} action={<Button onClick={() => {
            setClaimStatus("checking");
            setClaimCheck((current) => current + 1);
          }}>{text.retry}</Button>} />
          : guest ? <>
            <Button aria-describedby="claim-return" render={<Link target="_blank" rel="noreferrer" to="/account/login" />}>{copy.login}</Button>
            <p id="claim-return">{text.returnHere}</p>
            {!token && <Link className="account-claim-lookup" to="/account/order-access">{text.lookup}</Link>}
          </> : notice === "requested" ? <p role="status" tabIndex={-1} ref={orderStatus} className="notice" data-tone="info">{copy.requested}</p>
            : proofRefused ? <>
              <p role="alert" tabIndex={-1} ref={orderStatus}>{text.failedProof}</p>
              <Button render={<Link replace to="/account/claim" />}>{text.newProof}</Button>
            </> : <form onSubmit={submit}>
              {failed && <p role="alert">{failed === "tooMany" ? copy.tooMany : token ? text.failedConfirm : text.failedRequest}</p>}
              {!token && <OrderMailboxFields locale={locale} orderId={orderId} setOrderId={setOrderId} />}
              <WaitButton type="submit" busy={busy}>{token ? busy ? text.confirming : text.confirm : busy ? text.sending : text.send}</WaitButton>
            </form>}
      </div>
    </section>;
  }

  if (mode === "order-access") {
    const text = orderAccessText[locale];
    const proofRefused = failed === "invalidOrderProof";
    const orderError = failed === "tooMany" ? copy.tooMany : proofRefused ? text.failedProof : token ? text.failedOpen : text.failedRequest;
    return <section className="account-order-access" aria-label={text.title}>
      <PageHeader title={text.title} description={token ? undefined : text.help} />
      <div className="account-panel order-access-card">
        {failed && <p role="alert">{orderError}</p>}
        {notice === "requested" ? <p role="status" tabIndex={-1} ref={orderStatus} className="notice" data-tone="info">{copy.requested}</p>
          : proofRefused ? <Button type="button" onClick={() => {
            setToken(null);
            setFailed(null);
            setLookupAgain(true);
          }}>{text.retry}</Button>
          : <form onSubmit={submit}>
            {!token && <OrderMailboxFields locale={locale} orderId={orderId} setOrderId={setOrderId} autoFocus={lookupAgain} />}
            <WaitButton type="submit" busy={busy} disabled={clearing}>{token ? copy.open : busy ? text.sending : text.send}</WaitButton>
          </form>}
        {!token && <section className="order-access-browser" aria-labelledby="order-access-browser-title">
          <h2 id="order-access-browser-title">{text.browser}</h2>
          <p>{text.browserHelp}</p>
          <WaitButton type="button" variant="ghost" busy={clearing} disabled={busy} onClick={() => void revoke()}>{copy.clear}</WaitButton>
          {clearResult === "done" ? <p role="status" className="notice" data-tone="success">{copy.cleared}</p>
            : clearResult && <p role="alert">{clearResult === "tooMany" ? copy.tooMany : text.failedClear}</p>}
        </section>}
        <nav aria-label={copy.account}>
          {(["login", "signup", "forgot"] as const).map((item) => <Link key={item} to={`/account/${item}`}>{copy[item]}</Link>)}
        </nav>
      </div>
    </section>;
  }

  const refusedProof = failed === "invalidPasswordProof";
  const freshLink = missing || refusedProof;
  return <section className={fromTradeIn ? "trade-in-login" : login ? "account-panel account-login" : "account-panel account-mail"} aria-label={fromTradeIn ? tradeInHeading : copy[mode]}>
    {fromTradeIn ? <div className="trade-in-login-intro">
      <PageHeader title={tradeInHeading} description={locale === "vi" ? "Gửi mô tả và 1–3 ảnh để cửa hàng xem xét." : "Send a description and 1–3 photos for review."} />
      <p>{locale === "vi" ? "Dùng khoản thu cũ để trừ vào giá xe mới khi nhận tại cửa hàng." : "Use your trade-in credit toward a new bike you pick up at the store."}</p>
    </div> : <PageHeader title={copy[mode]} description={fromCheckout ? copy.loginToCheckout : mode === "signup" && !sentTo ? mail.signupHelp : undefined} />}
    <div className={fromTradeIn ? "account-panel account-login" : undefined} style={fromTradeIn ? undefined : { display: "contents" }}>
    {mode === "login" && location.state?.reason === "recent_sign_in_required" && <p role="status">{locale === "vi" ? "Để tải dữ liệu hoặc xóa tài khoản, bạn cần đăng nhập lại bằng mật khẩu. Sau đó bạn sẽ quay về trang bảo mật. Nếu bạn đăng nhập bằng Google hoặc Facebook, hãy đặt mật khẩu ở trang bảo mật trước." : "To download your data or delete your account, sign in again with your password. You will then return to the security page. If you sign in with Google or Facebook, set a password on the security page first."}</p>}
    {mode === "login" && location.state?.reason === "two_step_setup" && <p role="status">{locale === "vi" ? "Hãy đăng nhập lại bằng mật khẩu để thiết lập xác minh hai bước. Nếu chưa có mật khẩu, hãy đặt mật khẩu ở trang bảo mật trước." : "Sign in again with your password to set up two-step verification. If you do not have a password yet, set one on the security page first."}</p>}
    {notice && <p ref={mailStatus} role="status" tabIndex={-1} className="notice" data-tone={notice === "requested" ? "info" : "success"}>{notice === "requested" && mode === "forgot" ? copy.resetRequested : copy[notice]}</p>}
    {!login && message && <p role="alert">{message}</p>}
    {freshLink && <>
      {refusedProof
        ? <p role="alert" tabIndex={-1} ref={mailStatus}>{mode === "verify" ? mail.verifyRefused : mail.resetRefused}</p>
        : <p>{mode === "verify" ? mail.verifyMissing : mail.resetMissing}</p>}
      <Button className="account-mail-action" render={<Link to={mode === "verify" ? "/account/signup" : "/account/forgot"} />}>{mail.freshLink}</Button>
    </>}
    {sentTo && <SignupSent locale={locale} email={sentTo} change={() => setSentTo("")} />}
    {!freshLink && !sentTo && !notice && <form onSubmit={submit}>
      {login && message && <p role="alert">{message}</p>}
      {email && <label>{copy.email}<Input type="email" name="email" autoFocus={sentTo === ""} autoComplete="email" maxLength={254} required
        onInvalid={(event) => { if (event.currentTarget.validity.valueMissing) event.currentTarget.setCustomValidity(copy.enterEmail); }}
        onInput={(event) => event.currentTarget.setCustomValidity("")} /></label>}
      {passwordProof && <p id="password-rule">{mail.rule}</p>}
      {login && <div className="login-password">
        <div className="login-password-heading">
          <label htmlFor="login-password">{copy.password}</label>
          <Link to="/account/forgot">{copy.forgot}</Link>
        </div>
        <Input id="login-password" type="password" name="password" autoComplete="current-password" required minLength={1} maxLength={256}
          onInvalid={(event) => { if (event.currentTarget.validity.valueMissing) event.currentTarget.setCustomValidity(copy.enterPassword); }}
          onInput={(event) => event.currentTarget.setCustomValidity("")} />
      </div>}
      {passwordProof && <label>{copy.newPassword}
        <Input type="password" name="password" autoComplete="new-password" aria-describedby="password-rule" required minLength={12} maxLength={256}
          onInvalid={(event) => {
            const { validity } = event.currentTarget;
            if (validity.valueMissing || validity.tooShort) event.currentTarget.setCustomValidity(validity.valueMissing ? copy.enterPassword : mail.short);
          }}
          onInput={(event) => event.currentTarget.setCustomValidity("")} />
      </label>}
      <WaitButton type="submit" busy={busy}>{login ? busy ? copy.signingIn : fromTradeIn ? locale === "vi" ? "Đăng nhập và tiếp tục" : "Sign in and continue" : copy.login : busy ? task?.busy : task?.action}</WaitButton>
    </form>}
    {login && providers.length > 0 && <div className="social-login">
      <p className="social-login-heading">{copy.socialHeading}</p>
      {providers.includes("google") && <a className="button button-line social-button" href={`/api/auth/google/start${fromCheckout ? "?next=checkout" : ""}`}>
        <img className="social-logo social-logo-google" src="/google-g.svg" alt="" width={20} height={20} />
        <span>{copy.continueGoogle}</span>
      </a>}
      {providers.includes("facebook") && <a className="button button-line social-button" href={`/api/auth/facebook/start${fromCheckout ? "?next=checkout" : ""}`}>
        <img className="social-logo" src="/facebook-f.svg" alt="" width={20} height={20} />
        <span>{copy.continueFacebook}</span>
      </a>}
    </div>}
    {login ? <nav className="login-links" aria-label={copy.account}>
      <Link to="/account/signup">{copy.signup}</Link>
      {fromTradeIn ? <Link to="/terms">{locale === "vi" ? "Điều khoản" : "Terms"}</Link>
        : <Link to="/account/order-access">{copy["order-access"]}</Link>}
    </nav> : !freshLink && (!passwordProof || notice === "changed") && <Link className="account-mail-link" to="/account/login">{copy.login}</Link>}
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

  return <section aria-label={text.title}>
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
  const vi = locale === "vi";
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const tradeIn = pathname === "/account/trade-in";
  const [profile, setProfile] = useState<AccountProfile>();
  const [failed, setFailed] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [logoutFailed, setLogoutFailed] = useState(false);
  const [orders, setOrders] = useState<AccountOrder[]>();
  const [ordersFailed, setOrdersFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const customer = profile?.role === "customer";
  const offers = useOffers(customer && !tradeIn);

  useEffect(() => {
    let active = true;
    void api<AccountProfile>("/me").then((user) => {
      if (active) setProfile(user);
    }, (error: unknown) => {
      if (!active) return;
      if (error === 401) {
        clearRecentlyViewed();
        forget(false);
        navigate("/account/login", { replace: true, state: { fromTradeIn: tradeIn } });
      } else setFailed(true);
    });
    return () => { active = false; };
  }, [navigate, tradeIn]);

  useEffect(() => {
    if (!customer || tradeIn) return;
    let active = true;
    void api<AccountOrder[]>("/me/orders").then((data) => {
      if (active) setOrders(data);
    }, (error: unknown) => {
      if (!active) return;
      if (error === 401) {
        clearRecentlyViewed();
        forget(false);
        navigate("/account/login", { replace: true });
      } else setOrdersFailed(true);
    });
    return () => { active = false; };
  }, [customer, navigate, retry, tradeIn]);

  async function logout() {
    if (signingOut) return;
    setSigningOut(true);
    setLogoutFailed(false);
    try {
      await api("/logout", undefined, "POST");
      refreshShopSoundSession();
      clearDraft();
      clearRecentlyViewed();
      invalidate();
      forget(false); // Answers can hold their orders. The server has deleted its part.
      navigate("/account/login", { replace: true });
    } catch {
      setLogoutFailed(true);
    } finally {
      setSigningOut(false);
    }
  }

  const tradeInTitle = vi ? "Thu cũ đổi mới" : "Trade in your bike";
  if (tradeIn) return <section className="trade-in-page" aria-label={tradeInTitle}>
    <nav aria-label={copy.account}><Link className="link" to="/account">{copy.account}</Link></nav>
    <PageHeader title={tradeInTitle} />
    {failed ? <p role="alert">{copy.error}</p> : !profile ? <Loading locale={locale} />
      : customer ? <TradeIns locale={locale} /> : <p role="alert">{vi ? "Hãy dùng tài khoản khách hàng để gửi yêu cầu." : "Use a customer account to request a quote."}</p>}
  </section>;

  const ordersTitle = vi ? "Đơn hàng" : "Orders";
  const destinations = [
    ...(customer && orders?.length !== 0 ? [["/account/claim", copy.claim]] : []),
    ["/me/bikes", vi ? "Xe của tôi" : "My bikes"],
    ...(customer ? [
      ["/account/service-history", historyTitle[locale]],
      ["/account/addresses", vi ? "Sổ địa chỉ" : "Address book"],
    ] : []),
    ...(profile ? [["/account/security", vi ? "Bảo mật và dữ liệu" : "Security and data"]] : []),
    ...(customer ? [
      ["/account/trade-in", tradeInTitle],
      ["/favourites", vi ? "Sản phẩm yêu thích" : "Favourites"],
      ["/rides", vi ? "Chuyến đạp chung" : "Group rides"],
      ...(orders?.length === 0 ? [["/bikes", vi ? "Xem xe đạp" : "Shop bikes"]] : []),
    ] : []),
    ...(profile && !customer ? [["/admin", vi ? "Mở trang quản lý" : "Open the staff pages"]] : []),
  ];
  return <div className="account-home">
    <header className="account-identity">
      <PageHeader title={vi ? "Tài khoản" : "Account"} />
      {failed ? <p role="alert">{copy.error}</p> : !profile ? <Loading locale={locale} rows={1} /> : <>
        <div className="account-sign-out">
          <p>{profile.email}</p>
          <WaitButton variant="ghost" busy={signingOut} aria-describedby="account-logout-help" onClick={() => void logout()}>{copy.logout}</WaitButton>
        </div>
        <div className="account-logout-disclosure">
          <p id="account-logout-help">{copy.logoutSummary}</p>
          <details>
            <summary>{copy.logoutMore}</summary>
            <p>{copy.logoutHelp}</p>
          </details>
        </div>
        {logoutFailed && <p role="alert">{vi ? "Chưa đăng xuất được. Hãy thử lại." : "Could not sign out. Try again."}</p>}
      </>}
    </header>
    {customer && <section className="account-purchases" aria-labelledby="orders-title">
      <h2 id="orders-title">{ordersTitle}</h2>
      {ordersFailed ? <ErrorState title={vi ? "Không tải được đơn hàng." : "Could not load orders."}
        action={<Button variant="outline" onClick={() => { setOrdersFailed(false); setRetry((value) => value + 1); }}>{vi ? "Thử lại" : "Try again"}</Button>} />
        : !orders ? <Loading locale={locale} rows={3} />
        : orders.length ? <ul className="account-orders">
          {orders.map((order, index) => {
            const path = `/orders/${order.order_id}`;
            const code = orderCode(order.order_id);
            const name = vi ? order.name_vi : order.name_en;
            const count = order.item_count ?? 0;
            const quantity = count > 0 && (vi ? `${count} sản phẩm` : `${count} ${count === 1 ? "item" : "items"}`);
            const description = [name, quantity].filter(Boolean).join(" · ");
            const orderLabel = [order.placed_at && day(order.placed_at, locale), description].filter(Boolean).join(" · ") || code;
            return <li key={order.order_id}>
              <div className="account-order-facts">
                <p className="account-order-ref"><strong>{code}</strong>{order.placed_at && <time dateTime={order.placed_at}>{day(order.placed_at, locale)}</time>}</p>
                {index === 0 ? description && <p>{description}</p> : <Link to={path} aria-label={orderLabel}>{description || code}</Link>}
                <p className="account-order-state">
                  <span>{copy[order.cancelled ? "cancelled" : order.state]}</span>
                  {paidState(order, locale) && <span>{paidState(order, locale)}</span>}
                </p>
              </div>
              <strong className="account-order-total">{formatPrice(order.total_minor, locale, order.currency)}</strong>
              <div className="account-order-actions">
                {index === 0 && <Button render={<Link to={path} />}>{vi ? "Xem đơn hàng" : "View order"}</Button>}
                {order.state === "kept" && !order.cancelled && order.has_bike !== false &&
                  <Link to={`${path}/handover`}>{vi ? "Phiếu bàn giao" : "Handover Card"}</Link>}
                <CardHold locale={locale} path={path} revision={order.revision} until={order.card_hold_until} reload={async () => setOrders(await api<AccountOrder[]>("/me/orders"))} />
              </div>
            </li>;
          })}
        </ul> : <Nothing next={<Button render={<Link to="/account/claim" />}>{vi ? "Thêm đơn đã mua" : "Link a past order"}</Button>}>{copy.none}</Nothing>}
    </section>}
    <nav className="account-destinations" aria-label={copy.account}>
      {destinations.map(([to, title]) => <Link key={to} to={to}>{title}<ChevronRight size={16} aria-hidden="true" /></Link>)}
    </nav>
    {customer && <div className="account-home-details">
      <AccountTestRides locale={locale} />
      <StockAlertList locale={locale} />
      <RewardWallet offers={offers.offers} locale={locale} />
      <details className="account-setting">
        <summary>{profileCopy[locale].title}</summary>
        <ProfileForm profile={profile} locale={locale} />
      </details>
      <details className="account-setting">
        <summary>{vi ? "Tùy chọn cá nhân" : "Personal preferences"}</summary>
        <PersonalSwitches offers={offers} locale={locale} />
        <AssistantMemory locale={locale} />
      </details>
    </div>}
  </div>;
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

  const back = <Link className="account-mail-link" to="/account/login">{locale === "vi" ? copy.backToLogin : "Back to sign in"}</Link>;
  return <section className="account-panel account-mail" aria-label={copy.socialConfirmTitle}>
    <PageHeader title={copy.socialConfirmTitle} />
    {!token ? <>
      <p>{copy.socialConfirmOtherBrowser}</p>
      <Button className="account-mail-action" render={back}>{locale === "vi" ? copy.backToLogin : "Back to sign in"}</Button>
    </> :
      <form onSubmit={confirm}>
        <p>{copy.socialConfirmPrompt}</p>
        {status === "failed" && <p role="alert">{copy.socialConfirmFailed}</p>}
        {status === "other-browser" && <p role="alert">{copy.socialConfirmOtherBrowser}</p>}
        <WaitButton type="submit" busy={status === "working"}>{status === "working" ? copy.socialConfirmBusy : copy.socialConfirmButton}</WaitButton>
        {(status === "failed" || status === "other-browser") && back}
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
      else if (next === "/account" || next === "/account/security" || next === "/checkout" || next === "/me/bikes" || /^\/(bikes|gear|riding-gear|parts-tools|search|favourites)([/?]|$)/.test(next)) navigate(next, { replace: true });
      else navigate(new URLSearchParams(location.search).get("next") === "checkout" ? "/checkout" : "/admin", { replace: true });
    }} /></div>;
}

export function Account({ locale }: { locale: Locale }) {
  const location = useLocation();
  if (location.pathname === "/account/two-step") return <AccountTwoStep locale={locale} />;
  if (location.pathname === "/account/social-check") return <SocialCheck locale={locale} />;
  if (location.pathname === "/account/social-confirm") return <SocialConfirmation key={location.key} locale={locale} />;
  if (location.pathname === "/account/stock-alert") return <StockAlertConfirm key={location.key} locale={locale} />;
  if (location.pathname === "/account/staff-invite") return <Suspense fallback={<Loading locale={locale} />}><StaffInvite key={location.key + location.hash} locale={locale} /></Suspense>;
  if (location.pathname === "/account/addresses") return <AccountAddresses locale={locale} />;
  if (location.pathname === "/account/service-history") return <AccountServiceHistory locale={locale} />;
  if (location.pathname === "/account/security") return <AccountSecurity locale={locale} />;
  const mode = modes.find((entry) => location.pathname === `/account/${entry}`);
  if (mode) return <AccountForm key={location.key} locale={locale} mode={mode} />;
  if (["/account", "/account/", "/account/trade-in"].includes(location.pathname)) return <AccountHome key={location.pathname} locale={locale} />;
  const vi = locale === "vi";
  const heading = vi ? "Không tìm thấy trang tài khoản" : "Account page not found";
  return <section className="account-panel account-mail" aria-label={heading}>
    <PageHeader title={heading} />
    <Button className="account-mail-action" render={<Link to="/account" />}>{vi ? "Về tài khoản" : "Back to account"}</Button>
    <Link className="account-mail-link" to="/">{vi ? "Về cửa hàng" : "Back to shop"}</Link>
  </section>;
}
