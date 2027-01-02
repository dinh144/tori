import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Navigate, Route, Routes } from "react-router";
import { ChevronDown } from "lucide-react";
import { CounterSales } from "./counter";
import { CounterReceipt } from "./counter-receipt";
import { BirdMark } from "./bird-mark";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { request, RequestError } from "./staff-request";
import { LoadStatus } from "./staff-desk-controls";
import { useTheme } from "./use-theme";
import { pendingTwoStepSignOut, TwoStepPrompt, type SignInResult } from "./two-step";
import "./staff-desk.css";
import "./tokens.css";
import "virtual:theme.css";
import "./motion.css";
import "./counter-desktop.css";

type Profile = { email: string; role: string };
const sessionKey = (profile: Profile) => JSON.stringify([profile.email, profile.role]);
const signInProblems = {
  credentials: ["Email hoặc mật khẩu không đúng.", "The email or password is incorrect."],
  network: ["Không kết nối được với cửa hàng. Kiểm tra mạng rồi thử lại.", "Could not reach the shop. Check your connection and try again."],
  server: ["Máy chủ gặp lỗi. Hãy thử lại sau.", "The shop server encountered an error. Try again later."],
  limited: ["Bạn đã thử quá nhiều lần. Hãy đợi rồi thử lại.", "Too many sign-in attempts. Wait a while and try again."],
  refused: ["Không thể đăng nhập. Hãy thử lại.", "Could not sign in. Try again."],
};

function DeskApp() {
  const [locale, setLocale] = useState<"vi" | "en">("vi");
  const [profile, setProfile] = useState<Profile | null>();
  const [twoStep, setTwoStep] = useState(false);
  const [problem, setProblem] = useState<"connection" | "request" | keyof typeof signInProblems>();
  const [busy, setBusy] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [options, setOptions] = useState(false);
  const operation = useRef(false);
  const profileRead = useRef<AbortController>(null);
  const { dark, setDark } = useTheme(true);
  const vi = locale === "vi";
  const allowed = profile?.role === "admin" || profile?.role === "staff";

  useEffect(() => { document.documentElement.lang = locale; }, [locale]);
  useEffect(() => {
    const offline = () => setProblem("connection");
    window.addEventListener("counter-offline", offline);
    return () => window.removeEventListener("counter-offline", offline);
  }, []);
  const readProfile = useCallback(async (previous?: Profile | null) => {
    profileRead.current?.abort();
    const controller = new AbortController();
    profileRead.current = controller;
    try {
      const current = await request<Profile>("/me", { signal: controller.signal });
      if (controller.signal.aborted) return;
      setProfile(current);
      setProblem(undefined);
      if (previous && sessionKey(previous) === sessionKey(current)) window.dispatchEvent(new Event("counter-retry"));
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof RequestError && failure.status === 401) {
        setProfile(null);
        setProblem(undefined);
      } else {
        setProblem("connection");
        setProfile((current) => current ?? null);
      }
    } finally {
      if (profileRead.current === controller) profileRead.current = null;
    }
  }, []);
  useEffect(() => {
    void readProfile();
    return () => profileRead.current?.abort();
  }, [readProfile]);

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
      const modal = document.querySelector('[aria-modal="true"]');
      if (modal) return;
      if (event.key.toLowerCase() === "k") {
        event.preventDefault();
        document.querySelector<HTMLInputElement>('input[type="search"]:not(:disabled)')?.focus();
      }
      if (event.key.toLowerCase() === "p") {
        event.preventDefault();
        if (document.querySelector(".counter-receipt")) window.print();
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);

  async function run(action: () => Promise<void>) {
    if (operation.current) return;
    operation.current = true;
    profileRead.current?.abort();
    setBusy(true);
    try {
      await action();
    } finally {
      operation.current = false;
      setBusy(false);
    }
  }

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    void run(async () => {
      const fields = new FormData(form);
      const body = JSON.stringify({ email: fields.get("email"), password: fields.get("password") });
      form.reset();
      setProblem(undefined);
      try {
        await pendingTwoStepSignOut();
        const result = await request<SignInResult>("/auth/login", { method: "POST", body }, true);
        if ("two_step_required" in result) setTwoStep(true);
        else setProfile(result);
        setProblem(undefined);
      } catch (failure) {
        if (failure === "connection") setProblem("network");
        else if (failure instanceof RequestError && failure.status === 401) setProblem("credentials");
        else if (failure instanceof RequestError && failure.status === 429) setProblem("limited");
        else if (failure instanceof RequestError && failure.status >= 500 || failure === "response" || failure === "redirect") setProblem("server");
        else setProblem("refused");
      }
    });
  }

  function signOut() {
    void run(async () => {
      setSigningOut(true);
      setProblem(undefined);
      try {
        await request("/logout", { method: "POST" });
        setProfile(null);
        setProblem(undefined);
      } catch (failure) {
        setProblem(failure instanceof RequestError && failure.status < 500 ? "request" : "connection");
      } finally {
        setSigningOut(false);
      }
    });
  }

  const theme = <Button variant="ghost" onClick={() => setDark(!dark)}>{dark ? (vi ? "Giao diện sáng" : "Light theme") : (vi ? "Giao diện tối" : "Dark theme")}</Button>;
  const logout = profile && <Button variant="ghost" disabled={busy} onClick={signOut}>{vi ? "Đăng xuất" : "Sign out"}</Button>;
  const brand = <strong className="wordmark"><BirdMark logo />Tori</strong>;
  const language = <Button variant="ghost" lang={vi ? "en" : "vi"} onClick={() => setLocale(vi ? "en" : "vi")}>{vi ? "English" : "Tiếng Việt"}</Button>;
  const header = <header className="staff-actions counter-screen">{brand}{language}{theme}{logout}</header>;
  const chrome = <header className="counter-register-header">
    {brand}{language}
    <Button className="counter-options-toggle" variant="ghost" aria-expanded={options} aria-controls="counter-options" onClick={() => setOptions(!options)}>
      {vi ? "Tùy chọn" : "Options"} <ChevronDown aria-hidden="true" />
    </Button>
    <div id="counter-options" className="counter-options" data-open={options}>{theme}{logout}</div>
  </header>;

  return <div className="admin-shell counter-desktop" data-admin-theme={dark ? "dark" : "light"}>
    <main id="main" className="admin-main staff-panels">
      {(!allowed || signingOut) && header}
      {problem === "connection" ? <section className="admin-panel counter-screen">
        <p role="alert">{vi ? "Không kết nối được với cửa hàng. Kiểm tra mạng; không thu tiền khi chưa xác nhận giao dịch." : "Could not reach the shop. Check your connection; do not take payment until the sale is confirmed."}</p>
        <Button variant="outline" disabled={busy} onClick={() => void run(() => readProfile(profile))}>{vi ? "Thử kết nối lại" : "Retry connection"}</Button>
      </section> : problem === "request" && <p className="counter-screen" role="alert">{vi ? "Không thể hoàn tất yêu cầu." : "Could not complete the request."}</p>}
      {signingOut || profile === undefined ? <LoadStatus locale={locale} error={false} /> : profile === null ?
        problem !== "connection" && <section className="admin-panel counter-desktop-signin">
          {twoStep ? <TwoStepPrompt locale={locale} onBack={() => setTwoStep(false)} onVerified={(user) => {
            setTwoStep(false);
            setProfile(user);
          }} /> : <>
          <h1>{vi ? "Đăng nhập quầy bán hàng" : "Sign in to the counter"}</h1>
          {problem && problem !== "request" && <p role="alert">{signInProblems[problem][vi ? 0 : 1]}</p>}
          <form className="staff-panels" method="post" onSubmit={signIn}>
            <Label>Email<Input name="email" type="email" autoComplete="username" maxLength={254} required /></Label>
            <Label>{vi ? "Mật khẩu" : "Password"}<Input name="password" type="password" autoComplete="off" maxLength={256} required /></Label>
            <Button type="submit" disabled={busy}>{vi ? "Đăng nhập" : "Sign in"}</Button>
          </form>
          </>}
        </section> : allowed ? <MemoryRouter key={sessionKey(profile)} initialEntries={["/admin/counter"]}>
          <Routes>
            <Route path="/admin/counter" element={<CounterSales locale={locale} email={profile.email} admin={profile.role === "admin"} desktop chrome={chrome} />} />
            <Route path="/admin/orders/:orderId/receipt" element={<>{header}<CounterReceipt locale={locale} desktop /></>} />
            <Route path="*" element={<Navigate to="/admin/counter" replace />} />
          </Routes>
        </MemoryRouter> : <p role="alert">{vi ? "Chỉ nhân viên được dùng quầy bán hàng." : "The counter is for staff only."}</p>}
    </main>
  </div>;
}

createRoot(document.getElementById("root")!).render(<DeskApp />);
