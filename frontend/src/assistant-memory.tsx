import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { Switch } from "./components/ui/switch";
import { WaitButton } from "./states";
import { request, RequestError, useAdminData } from "./staff-request";
import { readHeight, readPrice } from "./typed-numbers";

type Remembered = { on: boolean; height_cm: number | null; budget_vnd: number | null };
type Failure = "session" | "other" | "off";

/** The switch by which the assistant remembers a height and a budget, and the two numbers. */
export function AssistantMemory({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { data, error, setData } = useAdminData<Remembered>("/me/assistant");
  // What they typed; nothing until they type, so the fields show what is saved.
  const [typed, setTyped] = useState<{ height?: string; budget?: string }>({});
  const [wrong, setWrong] = useState<{ height?: boolean; budget?: boolean }>({});
  const [busy, setBusy] = useState<"switch" | "numbers">();
  const [failed, setFailed] = useState<Failure>();
  const [done, setDone] = useState(false);
  const money = (amount: number) => amount.toLocaleString(vi ? "vi-VN" : "en-US");
  const height = typed.height ?? String(data?.height_cm ?? "");
  const budget = typed.budget ?? (data?.budget_vnd ? money(data.budget_vnd) : "");

  async function put(what: "switch" | "numbers", body: Partial<Remembered> & { on: boolean }) {
    setBusy(what);
    setFailed(undefined);
    setDone(false);
    try {
      setData(await request<Remembered>("/me/assistant", { method: "PUT", body: JSON.stringify(body) }));
      setTyped({});
      setWrong({});
      setDone(what === "numbers");
    } catch (failure) {
      const status = failure instanceof RequestError ? failure.status : 0;
      if (status === 409) setData({ on: false, height_cm: null, budget_vnd: null });
      setFailed(status === 401 ? "session" : status === 409 ? "off" : "other");
    } finally {
      setBusy(undefined);
    }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    const cm = height.trim() ? Math.round(readHeight(height) ?? 0) : null;
    const amount = budget.trim() ? Number(readPrice(budget) ?? 0) : null;
    const bad = { height: cm !== null && (cm < 100 || cm > 250), budget: amount !== null && (amount < 100_000 || amount > 1_000_000_000) };
    setWrong(bad);
    setDone(false);
    if (!bad.height && !bad.budget) void put("numbers", { on: true, height_cm: cm, budget_vnd: amount });
  }

  const field = (name: "height" | "budget", value: string, label: string, problem: string) => <div><label>{label}
    <Input inputMode={name === "height" ? "decimal" : "text"} autoComplete="off" maxLength={20} value={value}
      aria-invalid={wrong[name] || undefined} aria-describedby={wrong[name] ? `memory-${name}` : undefined}
      onChange={(event) => { setTyped({ ...typed, [name]: event.target.value }); setDone(false); }} /></label>
    {wrong[name] && <span id={`memory-${name}`} role="alert">{problem}</span>}
  </div>;

  return <section aria-labelledby="memory-title">
    <h2 id="memory-title">{vi ? "Trợ lý" : "Assistant"}</h2>
    <p>{vi ? "Mặc định phần này tắt. Khi bật, trợ lý dùng chiều cao và ngân sách bạn lưu nếu phù hợp với câu hỏi. Điều bạn nói trong chat vẫn được ưu tiên. Tắt phần này sẽ xóa hai con số đã lưu trong tài khoản; câu trả lời cũ vẫn có thể nhắc đến chúng. Bấm “Chat mới” để xóa lịch sử phiên hiện tại."
      : "This is off by default. When enabled, the assistant uses your saved height and budget when relevant. What you say in chat still comes first. Turning it off deletes the numbers saved in your account; past replies may still quote them. Use “New chat” to clear the current session’s history."}</p>
    {/* Until the answer is there the switch is hidden, not shown as off. */}
    <label className="account-switch"><span className={data ? "contents" : "invisible"}><Switch checked={!!data?.on} loading={busy === "switch"} disabled={busy === "numbers"} onCheckedChange={(on) => void put("switch", { on })} /></span> {vi ? "Trợ lý nhớ chiều cao và ngân sách của bạn" : "The assistant remembers your height and budget"}</label>
    {data?.on && <form noValidate onSubmit={save}>
      {field("height", height, vi ? "Chiều cao (cm), có thể để trống" : "Height (cm), optional", vi ? "Hãy nhập chiều cao từ 100 đến 250 cm." : "Enter a height from 100 to 250 cm.")}
      {field("budget", budget, vi ? "Ngân sách (đồng), có thể để trống" : "Budget (dong), optional", vi ? "Hãy nhập số tiền từ 100.000 đến 1 tỷ đồng, ví dụ 15.000.000 hoặc 15tr." : "Enter an amount from 100,000 to 1 billion dong, for example 15,000,000 or 15tr.")}
      <WaitButton type="submit" variant="outline" busy={busy === "numbers"} disabled={busy === "switch"}>{vi ? "Lưu" : "Save"}</WaitButton>
      {done && <p role="status">{vi ? "Đã lưu." : "Saved."}</p>}
    </form>}
    {(failed || error) && <p role="alert">{failed === "session" ? <>{vi ? "Phiên đăng nhập đã hết. " : "Your sign-in has ended. "}<Link to="/account/login">{vi ? "Đăng nhập lại" : "Sign in again"}</Link></>
      : failed === "off" ? vi ? "Phần này đã được tắt ở nơi khác nên chưa lưu gì." : "This was turned off elsewhere, so nothing was saved."
      : vi ? "Không thể đọc hoặc lưu lựa chọn này. Hãy thử lại." : "Could not read or save this choice. Try again."}</p>}
  </section>;
}
