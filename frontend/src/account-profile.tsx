import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import type { Locale } from "./api";
import { FieldError } from "./components/ui/field";
import { Input } from "./components/ui/input";
import { isOnePhone } from "./one-phone";
import { usePageTitle } from "./page-title";
import { request, RequestError, useAdminData } from "./staff-request";
import { Loading, show, WaitButton } from "./states";

type Profile = { display_name: string | null; phone: string | null };

export function AccountProfile({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const title = vi ? "Tên và số điện thoại" : "Name and phone";
  usePageTitle(title);
  const navigate = useNavigate();
  const { data, error, status } = useAdminData<Profile>("/me/profile");
  const phone = useRef<HTMLInputElement>(null);
  const [wrong, setWrong] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<"saved" | "failed">();
  useEffect(() => { if (status === 401) navigate("/account/login", { replace: true }); }, [status, navigate]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name)).trim() || null;
    const body: Profile = { display_name: text("display_name"), phone: text("phone") };
    const bad = body.phone !== null && !isOnePhone(body.phone);
    setWrong(bad);
    setResult(undefined);
    if (bad) return phone.current?.focus();
    setBusy(true);
    try {
      await request<Profile>("/me/profile", { method: "PUT", body: JSON.stringify(body) });
      setResult("saved");
    } catch (caught) {
      if (caught instanceof RequestError && caught.status === 401) navigate("/account/login", { replace: true });
      else setResult("failed");
    } finally {
      setBusy(false);
    }
  }

  return <section className="account-panel" aria-labelledby="profile-title">
    <Link to="/account">← {vi ? "Quay lại tài khoản" : "Back to account"}</Link>
    <h1 id="profile-title">{title}</h1>
    <p>{vi ? "Không bắt buộc. Hai mục này được điền sẵn khi bạn thanh toán, bạn vẫn sửa được ở đó. Đơn hàng và hóa đơn đã có giữ nguyên tên và số điện thoại cũ." : "Both are optional. They fill in your details at checkout, where you can still change them. Past orders and invoices keep the name and phone number they were made with."}</p>
    {error ? <p role="alert">{vi ? "Không tải được phần này. Hãy tải lại trang." : "Could not load this part. Reload the page."}</p> : !data ? <Loading locale={locale} /> : <form onSubmit={(event) => void submit(event)} noValidate>
      <label>{vi ? "Tên hiển thị" : "Display name"}<Input name="display_name" autoComplete="name" maxLength={150} defaultValue={data.display_name ?? ""} /></label>
      <label>{vi ? "Số điện thoại" : "Phone number"}<Input ref={phone} type="tel" name="phone" autoComplete="tel" maxLength={40} defaultValue={data.phone ?? ""} onChange={() => setWrong(false)}
        {...(wrong ? { "aria-invalid": true, "aria-describedby": "profile-phone-error" } : {})} /></label>
      {wrong && <FieldError id="profile-phone-error" role={undefined}>{vi ? "Hãy nhập đúng một số điện thoại, ví dụ 0901234567. Số nước ngoài bắt đầu bằng dấu +." : "Enter exactly one phone number, for example 0901234567. Start a number from abroad with +."}</FieldError>}
      <WaitButton type="submit" busy={busy}>{vi ? "Lưu thay đổi" : "Save changes"}</WaitButton>
      <p role="status">{result === "saved" && (vi ? "Đã lưu." : "Saved.")}</p>
      {result === "failed" && <p role="alert" ref={show}>{vi ? "Không lưu được. Hãy thử lại." : "Could not save. Try again."}</p>}
    </form>}
  </section>;
}
