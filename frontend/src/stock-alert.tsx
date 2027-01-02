import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { request, RequestError, useAdminData } from "./staff-request";
import { PageHeader, WaitButton } from "./states";

type Alert = { id: string; sku: string; name_vi: string; name_en: string; options: Record<string, string>; path: string | null };

const alertName = (alert: Alert, locale: Locale) => [locale === "vi" ? alert.name_vi : alert.name_en, ...Object.values(alert.options)].join(" · ");

function failure(error: unknown, locale: Locale): string {
  const vi = locale === "vi";
  const { status, code } = error instanceof RequestError ? error : {};
  if (code === "in_stock") return vi ? "Phiên bản này vừa có hàng. Hãy tải lại trang để đặt." : "This version just came back. Reload the page to order.";
  if (code === "stock_alert_limit") return vi ? "Bạn đã nhờ báo tin cho 20 phiên bản. Hãy hủy bớt trong trang tài khoản." : "You already asked about 20 versions. Cancel some on your account page.";
  if (code === "stock_alert_on") return vi ? "Yêu cầu này đã được xác nhận và vẫn đang bật. Bạn không cần làm gì thêm." : "This request is already confirmed and still on. There is nothing more to do.";
  if (code === "invalid_mail_proof") return vi ? "Liên kết không còn hiệu lực. Hãy đăng ký lại ở trang sản phẩm." : "This link no longer works. Ask again on the product page.";
  if (status === 422) return vi ? "Hãy kiểm tra lại địa chỉ email." : "Check the email address.";
  if (status === 429) return vi ? "Bạn gửi quá nhiều lần. Hãy thử lại sau vài phút." : "Too many tries. Try again in a few minutes.";
  return vi ? "Chưa đăng ký được. Hãy thử lại." : "Could not save your request. Try again.";
}

/** Below a sold-out version: one click for a customer, an address to confirm for a guest. */
export function StockAlert({ sku, locale }: { sku: string; locale: Locale }) {
  const vi = locale === "vi";
  const own = useAdminData<Alert[] | null>("/me/stock-alerts");
  const [done, setDone] = useState<"asked" | "mailed">();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const status = useRef<HTMLParagraphElement>(null);
  // The button that was pressed is gone by now.
  useEffect(() => { if (done) status.current?.focus(); }, [done]);

  if (!own.data && own.data !== null && !own.error) return null;
  const customer = !!own.data;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const email = new FormData(event.currentTarget).get("email");
    setBusy(true);
    setError(undefined);
    try {
      await request(customer ? "/me/stock-alerts" : "/stock-alerts", { method: "POST", body: JSON.stringify(customer ? { sku, locale } : { sku, email }) });
      setDone(customer ? "asked" : "mailed");
    } catch (caught) {
      setError(failure(caught, locale));
    } finally {
      setBusy(false);
    }
  }

  if (done === "mailed") return <p role="status" ref={status} tabIndex={-1} className="notice" data-tone="info">{vi
    ? "Hãy mở liên kết trong email chúng tôi vừa gửi để xác nhận, trong vòng 30 phút. Chưa xác nhận thì chúng tôi không gửi gì thêm. Mỗi địa chỉ nhận tối đa 3 email xác nhận một ngày."
    : "Open the link in the email we just sent to confirm, within 30 minutes. Until you do, we send nothing more. One address gets at most 3 confirmation emails a day."}</p>;
  if (done || own.data?.some((alert) => alert.sku === sku)) return <p role="status" ref={status} tabIndex={-1} className="notice" data-tone="success">{vi
    ? "Chúng tôi sẽ gửi một email khi phiên bản này có hàng lại."
    : "We will send one email when this version is back."} <Link to="/account">{vi ? "Xem hoặc hủy" : "See or cancel"}</Link></p>;
  return <form className="stock-alert" onSubmit={submit}>
    {!customer && <label>{vi ? "Email nhận tin có hàng lại" : "Email for the back-in-stock message"}
      <Input type="email" name="email" autoComplete="email" maxLength={254} required /></label>}
    {error && <p role="alert">{error}</p>}
    <WaitButton type="submit" busy={busy}>{vi ? "Báo cho tôi khi có hàng" : "Tell me when it is back"}</WaitButton>
    <small>{vi ? "Một email duy nhất. Cửa hàng không giữ hàng trước cho bạn. Yêu cầu tự hết hạn sau 180 ngày." : "One email only. The shop does not reserve the item for you. The request ends after 180 days."}</small>
  </form>;
}

/** On the account page: what the customer still waits for. */
export function StockAlertList({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [version, setVersion] = useState(0);
  const [failed, setFailed] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const { data } = useAdminData<Alert[] | null>(`/me/stock-alerts?v=${version}`);
  if (!data?.length && !version) return null;

  async function cancel(id: string) {
    setFailed(false);
    try {
      await request(`/me/stock-alerts/${id}`, { method: "DELETE" });
      setVersion(version + 1);
      heading.current?.focus();
    } catch {
      setFailed(true);
    }
  }

  return <>
    <h2 ref={heading} tabIndex={-1}>{vi ? "Báo khi có hàng lại" : "Back-in-stock emails"}</h2>
    {failed && <p role="alert">{vi ? "Chưa hủy được. Hãy thử lại." : "Could not cancel. Try again."}</p>}
    {data?.length ? <ul className="account-orders">{data.map((alert) => {
      const name = alertName(alert, locale);
      return <li key={alert.id}>
        {alert.path ? <Link to={alert.path}>{name}</Link> : <span>{name}</span>}
        <span><Button type="button" variant="outline" aria-label={vi ? `Hủy báo tin: ${name}` : `Cancel the email: ${name}`} onClick={() => void cancel(alert.id)}>{vi ? "Hủy" : "Cancel"}</Button></span>
      </li>;
    })}</ul> : <p>{vi ? "Bạn không chờ tin nào." : "You are not waiting for any email."}</p>}
  </>;
}

/** Where the link in a guest's email leads. A press confirms, so a mail scanner that opens links does not. */
export function StockAlertConfirm({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const location = useLocation();
  const [token] = useState(() => new URLSearchParams(location.hash.slice(1)).get("token"));
  const [alert, setAlert] = useState<Alert>();
  const [cancelled, setCancelled] = useState(false);
  const [busy, setBusy] = useState<"confirm" | "cancel">();
  const [error, setError] = useState<string>();
  const [invalid, setInvalid] = useState(false);
  const heading = vi ? "Báo khi có hàng lại" : "Back-in-stock email";
  useEffect(() => { window.history.replaceState(window.history.state, "", location.pathname); }, [location.pathname]);

  async function send(cancel: boolean) {
    if (!token || busy || invalid) return;
    setBusy(cancel ? "cancel" : "confirm");
    setError(undefined);
    try {
      if (cancel) {
        await request("/stock-alerts/cancel", { method: "POST", body: JSON.stringify({ token }) });
        setCancelled(true);
      } else setAlert(await request<Alert>("/stock-alerts/confirm", { method: "POST", body: JSON.stringify({ token, locale }) }));
    } catch (caught) {
      if (caught instanceof RequestError && (caught.code === "invalid_mail_proof" || caught.status === 422)) setInvalid(true);
      else setError(failure(caught, locale));
    } finally {
      setBusy(undefined);
    }
  }

  return <section className="account-panel account-mail" aria-label={heading}>
    <PageHeader title={heading} />
    {cancelled ? <p role="status" className="notice" data-tone="success">{vi ? "Đã hủy. Chúng tôi đã xóa email của bạn khỏi yêu cầu này và sẽ không báo tin." : "Cancelled. We deleted your email address from this request and will not write about it."}</p> : alert ? <>
      <p role="status" className="notice" data-tone="success">{vi ? "Đã xác nhận. Chúng tôi sẽ gửi một email khi có hàng lại: " : "Confirmed. We will send one email when it is back: "}{alertName(alert, locale)}</p>
      <p>{vi ? "Muốn hủy, hãy mở lại liên kết trong email xác nhận." : "To cancel, open the link in the confirmation email again."}</p>
      {alert.path && <Link to={alert.path}>{vi ? "Về trang sản phẩm" : "Back to the product"}</Link>}
    </> : !token || invalid ? <>
      <p role={invalid ? "alert" : undefined}>{vi ? "Hãy tìm sản phẩm và đăng ký lại." : "Find the product and sign up again."}</p>
      <Button className="account-mail-action" render={<Link to="/search" />}>{vi ? "Tìm sản phẩm" : "Find a product"}</Button>
    </> : <form onSubmit={(event) => { event.preventDefault(); void send(false); }}>
      <p>{vi ? "Xác nhận để nhận một email khi sản phẩm bạn chọn có hàng lại. Đã xác nhận rồi mà không muốn nhận nữa thì bấm Hủy yêu cầu." : "Confirm to get one email when the product you chose is back. Already confirmed and changed your mind? Cancel the request."}</p>
      {error && <p role="alert">{error}</p>}
      <WaitButton type="submit" busy={busy === "confirm"} disabled={busy === "cancel"}>{busy === "confirm" ? vi ? "Đang xác nhận…" : "Confirming…" : vi ? "Xác nhận đăng ký" : "Confirm alert"}</WaitButton>
      <WaitButton type="button" variant="outline" busy={busy === "cancel"} disabled={busy === "confirm"} onClick={() => void send(true)}>{busy === "cancel" ? vi ? "Đang hủy…" : "Cancelling…" : vi ? "Hủy yêu cầu" : "Cancel the request"}</WaitButton>
    </form>}
  </section>;
}
