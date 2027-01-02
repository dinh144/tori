import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { usePageTitle } from "./page-title";
import { refreshShopSoundSession } from "./shop-sound";
import { ErrorState, Loading, PageHeader, WaitButton } from "./states";

const words = {
  vi: {
    title: "Lời mời làm nhân viên", missing: "Mở email mời hoặc nhờ quản trị viên gửi lại.", unknown: "Không kiểm tra được bạn đã đăng nhập chưa.",
    shop: "Về cửa hàng", retry: "Thử lại",
    signedIn: (email: string) => `Bạn đang đăng nhập bằng ${email}. Tài khoản này sẽ có quyền nhân viên và các thiết bị khác của tài khoản sẽ bị đăng xuất.`,
    fresh: "Đặt mật khẩu để tạo tài khoản nhân viên với email đã nhận lời mời.", known: "Nếu email đó đã có tài khoản Tori, hãy đăng nhập trước rồi mở lại liên kết.",
    rule: "Mật khẩu cần ít nhất 12 ký tự.", password: "Mật khẩu mới", accept: "Nhận lời mời", login: "Đăng nhập", desk: "Mở trang quản lý",
    failed: "Không thể nhận lời mời. Hãy kiểm tra tài khoản và liên kết.",
    offline: "Chưa gửi được. Hãy thử lại sau một phút.", joined: "Bạn đã là nhân viên của Tori.", created: "Đã tạo tài khoản nhân viên. Hãy đăng nhập bằng email đã nhận lời mời.",
  },
  en: {
    title: "Staff invitation", missing: "Open your invitation email or ask the administrator to resend it.", unknown: "Could not check whether you are signed in.",
    shop: "Back to shop", retry: "Try again",
    signedIn: (email: string) => `You are signed in as ${email}. This account will get staff access, and its other devices will be signed out.`,
    fresh: "Set a password to create a staff account for the invited email address.", known: "If that address already has a Tori account, sign in first, then open the link again.",
    rule: "The password needs at least 12 characters.", password: "New password", accept: "Accept invitation", login: "Sign in", desk: "Open the staff pages",
    failed: "Could not accept. Check your account and invitation link.",
    offline: "Could not send this. Try again in a minute.", joined: "You are now on the Tori staff.", created: "The staff account is ready. Sign in with the invited email address.",
  },
};

const focus = (node: HTMLElement | null) => node?.focus();

export default function StaffInvite({ locale }: { locale: Locale }) {
  const copy = words[locale];
  usePageTitle(copy.title);
  const location = useLocation();
  const [token] = useState(() => new URLSearchParams(location.hash.slice(1)).get("token"));
  // Undefined while unknown, null for nobody.
  const [email, setEmail] = useState<string | null>();
  const [status, setStatus] = useState<"ready" | "working" | "failed" | "offline" | "unknown" | "done">("ready");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    window.history.replaceState(window.history.state, "", location.pathname);
  }, [location.pathname]);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    fetch("/api/me", { signal: controller.signal }).then(async (answer) => {
      if (!answer.ok && answer.status !== 401) throw new Error();
      const address = answer.ok ? (await answer.json() as { email?: string }).email : null;
      if (answer.ok && !address) throw new Error();
      if (!controller.signal.aborted) setEmail(address);
    }).catch(() => { if (!controller.signal.aborted) setStatus("unknown"); });
    return () => controller.abort();
  }, [token, attempt]);

  async function accept(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token || email === undefined || status === "working" || status === "done") return;
    const password = new FormData(event.currentTarget).get("password");
    setStatus("working");
    try {
      const answer = await fetch(`/api/auth/staff-invite/${email ? "join" : "new"}`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(email ? { token } : { token, password }),
      });
      if (answer.ok && email) refreshShopSoundSession();
      setStatus(answer.ok ? "done" : [400, 401, 403, 422].includes(answer.status) ? "failed" : "offline");
    } catch { setStatus("offline"); }
  }

  return <section className="account-panel account-mail" aria-label={copy.title}>
    <PageHeader title={copy.title} />
    {!token ? <><p>{copy.missing}</p><Button className="account-mail-action" render={<Link to="/" />}>{copy.shop}</Button></>
      : status === "unknown" ? <ErrorState title={copy.unknown} action={<Button type="button" variant="outline" onClick={() => { setStatus("ready"); setAttempt(attempt + 1); }}>{copy.retry}</Button>} />
      : status === "done" ? <p role="status" tabIndex={-1} ref={focus}>{email ? copy.joined : copy.created} {email ? <a href="/admin">{copy.desk}</a> : <Link to="/account/login">{copy.login}</Link>}</p>
      : email === undefined ? <Loading locale={locale} />
      : <form onSubmit={accept}>
        {email ? <p>{copy.signedIn(email)}</p> : <>
          <p>{copy.fresh}</p><p>{copy.known} <Link target="_blank" rel="noreferrer" to="/account/login">{copy.login}</Link></p>
          <p id="password-rule">{copy.rule}</p>
          <label>{copy.password}<Input type="password" name="password" autoComplete="new-password" aria-describedby="password-rule" required minLength={12} maxLength={256} /></label>
        </>}
        {(status === "failed" || status === "offline") && <p role="alert">{copy[status]}</p>}
        <WaitButton type="submit" busy={status === "working"}>{copy.accept}</WaitButton>
      </form>}
  </section>;
}
