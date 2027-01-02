import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { QRCodeSVG } from "qrcode.react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { request, RequestError, useAdminData } from "./staff-request";
import { WaitButton } from "./states";

export type SignInProfile = { email: string; role: string };
export type SignInResult = SignInProfile | { two_step_required: true };
type TwoStepProfile = SignInProfile & { recovery_codes_left?: number };

let leaving: Promise<unknown> | undefined;

// Let Back return immediately while keeping a new sign-in behind the old logout.
export function pendingTwoStepSignOut() {
  return leaving;
}

const twoStepWords = {
  vi: {
    title: "Xác minh hai bước",
    code: "Mã xác minh hoặc mã khôi phục",
    source: "Lấy mã trong ứng dụng xác thực, hoặc dùng một mã khôi phục đã lưu.",
    authenticator: "Mã từ ứng dụng xác thực",
    submit: "Xác minh",
    restart: "Quay lại đăng nhập",
    recoveryLeft: (count: number) => `Bạn còn ${count} mã khôi phục.`,
    continue: "Tiếp tục",
    invalid: "Mã không hợp lệ hoặc đã được dùng. Hãy thử mã mới.",
    expired: "Phiên xác minh đã hết hạn. Hãy đăng nhập lại.",
    limited: "Bạn đã thử quá nhiều lần. Hãy đợi rồi thử lại.",
    failed: "Không thể hoàn tất xác minh hai bước. Hãy thử lại.",
  },
  en: {
    title: "Two-step verification",
    code: "Verification or recovery code",
    source: "Get the code from your authenticator app, or use a recovery code you saved.",
    authenticator: "Code from your authenticator app",
    submit: "Verify",
    restart: "Back to sign-in",
    recoveryLeft: (count: number) => `Recovery codes left: ${count}.`,
    continue: "Continue",
    invalid: "That code is invalid or has already been used. Try a new code.",
    expired: "Your verification session expired. Sign in again.",
    limited: "Too many tries. Wait a while and try again.",
    failed: "Could not complete two-step verification. Try again.",
  },
};

export function TwoStepPrompt({ locale, onVerified, onBack }: {
  locale: Locale;
  onVerified: (profile: SignInProfile) => void;
  onBack: () => void;
}) {
  const copy = twoStepWords[locale];
  const heading = useId();
  const expired = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const status = useRef<HTMLParagraphElement>(null);
  const [recovered, setRecovered] = useState<TwoStepProfile>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<"expired" | "invalid" | "limited" | "failed">();
  useEffect(() => { field.current?.focus(); }, []);
  useEffect(() => {
    if (problem === "expired") expired.current?.focus();
  }, [problem]);
  useEffect(() => { if (recovered) status.current?.focus(); }, [recovered]);

  function back() {
    const logout = request("/logout", {
      method: "POST", keepalive: true, signal: AbortSignal.timeout(15_000),
    }, true).catch(() => undefined);
    leaving = logout;
    void logout.then(() => { if (leaving === logout) leaving = undefined; });
    onBack();
  }

  async function verify(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || problem === "expired") return;
    const form = event.currentTarget;
    const code = new FormData(form).get("code");
    setBusy(true);
    setProblem(undefined);
    try {
      const profile = await request<TwoStepProfile>("/auth/two-step", {
        method: "POST", body: JSON.stringify({ code }),
      });
      form.reset();
      if (profile.recovery_codes_left !== undefined) setRecovered(profile);
      else onVerified(profile);
    } catch (error) {
      form.reset();
      setProblem(error instanceof RequestError
        ? error.status === 401 ? "expired" : error.status === 429 ? "limited" : error.status === 400 ? "invalid" : "failed"
        : "failed");
      field.current?.focus();
    } finally {
      setBusy(false);
    }
  }

  if (recovered?.recovery_codes_left !== undefined) return <div className="grid min-w-0 gap-3">
    <p ref={status} tabIndex={-1} role="status" className="notice" data-tone="success">{copy.recoveryLeft(recovered.recovery_codes_left)}</p>
    <Button type="button" onClick={() => onVerified(recovered)}>{copy.continue}</Button>
  </div>;

  return <form method="post" className="grid min-w-0 gap-3" aria-labelledby={heading} onSubmit={(event) => void verify(event)}>
    <h1 id={heading}>{copy.title}</h1>
    {problem && <p role="alert">{copy[problem]}</p>}
    {problem !== "expired" && <>
      <p id={`${heading}-source`}>{copy.source}</p>
      <label>{copy.code}<Input ref={field} name="code" aria-describedby={`${heading}-source`} autoComplete="one-time-code" autoCapitalize="none" spellCheck={false} required maxLength={64} /></label>
      <WaitButton type="submit" busy={busy}>{copy.submit}</WaitButton>
    </>}
    <Button ref={expired} type="button" variant="outline" disabled={busy} onClick={back}>{copy.restart}</Button>
  </form>;
}

type TwoStepState = { available: boolean; enabled: boolean };
type Setup = { key: string; uri: string };

export function TwoStepSettings({ locale, eligible, onChanged, onSignIn }: {
  locale: Locale;
  eligible: boolean;
  onChanged: () => void;
  onSignIn: () => void;
}) {
  const vi = locale === "vi";
  const copy = twoStepWords[locale];
  const { data, setData } = useAdminData<TwoStepState>(eligible ? "/me/two-step" : null);
  const [setup, setSetup] = useState<Setup>();
  const [recovery, setRecovery] = useState<string[]>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const heading = useId();
  if (!data || !eligible || (!data.available && !data.enabled)) return null;

  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setProblem("");
    try {
      await action();
    } catch (error) {
      if (error instanceof RequestError && error.status === 401) {
        onSignIn();
        return;
      }
      setProblem(error instanceof RequestError
        ? error.status === 429 ? copy.limited : error.code === "two_step_invalid" ? copy.invalid
          : error.code === "two_step_disable_refused"
            ? (vi ? "Mật khẩu hoặc mã không hợp lệ." : "The password or code is invalid.")
            : copy.failed
        : copy.failed);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>, action: "confirm" | "disable") {
    event.preventDefault();
    if (!data || busy) return;
    const form = event.currentTarget;
    const body = JSON.stringify(Object.fromEntries(new FormData(form)));
    form.reset();
    void run(async () => {
      if (action === "confirm") {
        const answer = await request<{ recovery_codes: string[] }>("/me/two-step/confirm", { method: "POST", body });
        setRecovery(answer.recovery_codes);
        setSetup(undefined);
      } else {
        await request("/me/two-step/disable", { method: "POST", body });
        setRecovery(undefined);
      }
      setData({ ...data, enabled: action === "confirm" });
      onChanged();
    });
  }

  return <section className="grid min-w-0 gap-3" aria-labelledby={heading}>
    <h2 id={heading}>{copy.title}</h2>
    <p>{data.enabled ? (vi ? "Đang bật." : "On.") : (vi ? "Đang tắt." : "Off.")}</p>
    {problem && <p role="alert">{problem}</p>}
    {recovery && <div className="notice space-y-2">
      <p role="status">{vi ? "Hãy lưu các mã khôi phục ở nơi an toàn. Mỗi mã chỉ dùng được một lần và chỉ hiện ở đây." : "Save these recovery codes somewhere safe. Each works once and is shown only here."}</p>
      <ul className="[overflow-wrap:anywhere]">{recovery.map((code) => <li key={code}><code>{code}</code></li>)}</ul>
      <Button type="button" variant="outline" onClick={() => setRecovery(undefined)}>{vi ? "Tôi đã lưu mã" : "I saved the codes"}</Button>
    </div>}
    {setup && !data.enabled && <form method="post" className="grid min-w-0 gap-3" onSubmit={(event) => submit(event, "confirm")}>
      <p>{vi ? "Quét mã QR hoặc nhập khóa bên dưới vào ứng dụng xác thực. Sau đó nhập mã ứng dụng tạo." : "Scan the QR code or enter the key below in your authenticator app. Then enter the code from the app."}</p>
      <QRCodeSVG value={setup.uri} size={208} marginSize={4} level="M" className="h-auto max-w-full" title={vi ? "Mã QR thiết lập ứng dụng xác thực" : "Authenticator setup QR code"} />
      <p className="[overflow-wrap:anywhere]">{vi ? "Khóa thiết lập" : "Setup key"} <code>{setup.key}</code></p>
      <label>{copy.authenticator}<Input name="code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} required /></label>
      <WaitButton type="submit" busy={busy}>{vi ? "Xác minh và bật" : "Verify and turn on"}</WaitButton>
      <Button type="button" variant="outline" disabled={busy} onClick={() => setSetup(undefined)}>{vi ? "Hủy" : "Cancel"}</Button>
    </form>}
    {!setup && !data.enabled && <WaitButton type="button" busy={busy} onClick={() => void run(async () => {
      setSetup(await request<Setup>("/me/two-step/setup", { method: "POST" }));
    })}>{vi ? "Thiết lập xác minh hai bước" : "Set up two-step verification"}</WaitButton>}
    {data.enabled && <form method="post" className="grid min-w-0 gap-3" onSubmit={(event) => submit(event, "disable")}>
      <label>{vi ? "Mật khẩu hiện tại" : "Current password"}<Input name="password" type="password" autoComplete="current-password" maxLength={256} required /></label>
      <label>{copy.code}<Input name="code" autoComplete="one-time-code" autoCapitalize="none" spellCheck={false} maxLength={64} required /></label>
      <WaitButton type="submit" busy={busy} variant="outline">{vi ? "Tắt xác minh hai bước" : "Turn off two-step verification"}</WaitButton>
    </form>}
  </section>;
}
