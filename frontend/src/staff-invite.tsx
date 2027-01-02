import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router";
import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { usePageTitle } from "./page-title";
import { refreshShopSoundSession } from "./shop-sound";
import { Loading, WaitButton } from "./states";

const words = {
  vi: {
    title: "Nhận lời mời làm nhân viên", missing: "Hãy mở lại liên kết trong lời mời.", unknown: "Không kiểm tra được bạn đã đăng nhập chưa. Hãy tải lại trang.",
    signedIn: (email: string) => `Bạn đang đăng nhập bằng ${email}. Tài khoản này sẽ có quyền nhân viên và các thiết bị khác của tài khoản sẽ bị đăng xuất.`,
    fresh: "Đặt mật khẩu để tạo tài khoản nhân viên với email đã nhận lời mời.", known: "Nếu email đó đã có tài khoản Tori, hãy đăng nhập trước rồi mở lại liên kết.",
    rule: "Mật khẩu cần ít nhất 12 ký tự.", password: "Mật khẩu mới", accept: "Nhận lời mời", login: "Đăng nhập", desk: "Mở trang quản lý",
    failed: "Chưa nhận được lời mời. Liên kết có thể đã hết hạn, đã dùng, đã bị rút lại hoặc dành cho email khác. Nếu email của bạn đã có tài khoản, hãy đăng nhập bằng tài khoản đó rồi mở lại liên kết.",
    offline: "Chưa gửi được. Hãy thử lại sau một phút.", joined: "Bạn đã là nhân viên của Tori.", created: "Đã tạo tài khoản nhân viên. Hãy đăng nhập bằng email đã nhận lời mời.",
  },
  en: {
    title: "Accept the staff invitation", missing: "Open the link in the invitation again.", unknown: "Could not check whether you are signed in. Reload the page.",
    signedIn: (email: string) => `You are signed in as ${email}. This account will get staff access, and its other devices will be signed out.`,
    fresh: "Set a password to create a staff account for the invited email address.", known: "If that address already has a Tori account, sign in first, then open the link again.",
    rule: "The password needs at least 12 characters.", password: "New password", accept: "Accept invitation", login: "Sign in", desk: "Open the staff pages",
    failed: "The invitation was not accepted. The link may have expired, been used or withdrawn, or be for another address. If your address already has an account, sign in to it, then open the link again.",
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

  useEffect(() => {
    window.history.replaceState(window.history.state, "", location.pathname);
    fetch("/api/me").then(async (answer) => {
      if (!answer.ok && answer.status !== 401) throw new Error();
      setEmail(answer.ok ? (await answer.json() as { email: string }).email : null);
    }).catch(() => setStatus("unknown"));
  }, [location.pathname]);

  async function accept(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (status === "working") return;
    const password = new FormData(event.currentTarget).get("password");
    setStatus("working");
    try {
      const answer = await fetch(`/api/auth/staff-invite/${email ? "join" : "new"}`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(email ? { token } : { token, password }),
      });
      if (answer.ok && email) refreshShopSoundSession();
      setStatus(answer.ok ? "done" : answer.status === 400 || answer.status === 401 ? "failed" : "offline");
    } catch { setStatus("offline"); }
  }

  return <section className="account-panel" aria-labelledby="account-title">
    <h1 id="account-title">{copy.title}</h1>
    {!token ? <p>{copy.missing}</p>
      : status === "unknown" ? <p role="alert">{copy.unknown}</p>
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
