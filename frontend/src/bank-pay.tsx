import { useEffect, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { formatPrice, shopRequest } from "./api";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import type { PaymentMethods } from "./sign-in-to-buy";

export interface BankPayment {
  state: "pending" | "captured" | "closed" | "reversal_due";
  amount_minor: number;
  content: string;
  account: { bank: string; number: string; holder: string; qr: string } | null;
  received: { amount_minor: number; outcome: string; received_at: string; returned?: boolean }[];
}

const outcomes: Record<string, { vi: string; en: string }> = {
  wrong_amount: { vi: "không đúng số tiền của đơn", en: "not the right amount for this order" },
  late: { vi: "đến sau khi hết giờ giữ hàng", en: "came after the hold ended" },
  second: { vi: "đơn đã được trả tiền trước đó", en: "the order was already paid" },
  not_kept: { vi: "hàng hoặc lịch hẹn không còn", en: "the items or the appointment are gone" },
};

/** Whether customers can choose bank transfer now; false until the shop answers. */
export function useBankOffered() {
  const [offered, setOffered] = useState(false);
  useEffect(() => {
    let active = true;
    void shopRequest<PaymentMethods>("/checkout/payment-methods").then((shop) => { if (active) setOffered(shop.bank_transfer); }, () => undefined);
    return () => { active = false; };
  }, []);
  return offered;
}

const testOnly = {
  vi: "Chế độ thử: đây không phải tài khoản nhận tiền thật. Đừng chuyển tiền thật.",
  en: "Test mode: this is not an account for real payments. Do not send real money.",
};

function Copy({ value, name, locale }: { value: string; name: string; locale: Locale }) {
  const [copied, setCopied] = useState(false);
  const label = copied ? locale === "vi" ? "Đã chép" : "Copied" : locale === "vi" ? "Chép" : "Copy";
  return <Button type="button" variant="outline" size="sm" aria-label={`${label}: ${name}`}
    onClick={() => void navigator.clipboard?.writeText(value).then(() => setCopied(true), () => undefined)}>{label}</Button>;
}

/** What to transfer, and what came in. It asks the server until the order is paid or closed. */
export function BankPay({ bank, deadline, path, locale, onChange }: { bank: BankPayment; deadline?: string; path: string; locale: Locale; onChange: () => void }) {
  const vi = locale === "vi";
  const money = (amount: number) => formatPrice(amount, locale, "VND");
  const { account, content } = bank;
  const seen = `${bank.state} ${!!account} ${bank.received.length}`;
  useEffect(() => {
    if (bank.state !== "pending") return;
    const timer = setInterval(() => {
      if (document.hidden) return;
      void shopRequest<{ bank: BankPayment }>(path).then(({ bank: now }) => {
        if (`${now.state} ${!!now.account} ${now.received.length}` !== seen) onChange();
      }, () => undefined);
    }, 5000);
    return () => clearInterval(timer);
  }, [bank.state, seen, path, onChange]);
  const back = bank.received.filter((row) => row.outcome in outcomes);
  return <section aria-labelledby="bank-pay" className="grid gap-3">
    <h2 id="bank-pay">{vi ? "Chuyển khoản để thanh toán" : "Pay by bank transfer"}</h2>
    {account && <>
      <p className="notice">{testOnly[locale]}</p>
      <p>{vi ? "Quét mã bằng ứng dụng ngân hàng, hoặc chuyển đúng số tiền và nội dung dưới đây." : "Scan the code with your banking app, or transfer exactly this amount with exactly this text."}</p>
      {/* Black on white in both themes, with the quiet edge that scanners need. */}
      <QRCodeSVG value={account.qr} size={240} marginSize={4} level="M" className="h-auto max-w-full" title={vi ? `Mã VietQR: ${money(bank.amount_minor)}, nội dung ${content}` : `VietQR code: ${money(bank.amount_minor)}, text ${content}`} />
      <dl className="checkout-totals">
        <dt>{vi ? "Ngân hàng" : "Bank"}</dt><dd>{account.bank}</dd>
        <dt>{vi ? "Chủ tài khoản" : "Account holder"}</dt><dd>{account.holder}</dd>
        <dt>{vi ? "Số tài khoản" : "Account number"}</dt><dd>{account.number} <Copy value={account.number} name={vi ? "số tài khoản" : "account number"} locale={locale} /></dd>
        <dt>{vi ? "Số tiền" : "Amount"}</dt><dd><strong>{money(bank.amount_minor)}</strong></dd>
        <dt>{vi ? "Nội dung" : "Text"}</dt><dd><strong className="wrap-anywhere">{content}</strong> <Copy value={content} name={vi ? "nội dung" : "text"} locale={locale} /></dd>
      </dl>
      {deadline && <p>{vi ? "Hàng được giữ đến " : "Your items are held until "}<time dateTime={deadline}>{new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(deadline))}</time>{vi ? ". Đừng chuyển sau giờ này." : ". Do not transfer after that."}</p>}
    </>}
    <p role="status">{bank.state === "captured" ? vi ? "Đã nhận đủ tiền." : "Payment received."
      : account ? vi ? "Đang chờ tiền đến. Trang này tự cập nhật." : "Waiting for your transfer. This page updates by itself."
        : bank.state === "pending" ? vi ? "Đừng chuyển tiền lúc này. Trang này tự cập nhật." : "Do not transfer now. This page updates by itself."
          : vi ? "Đơn này không còn nhận chuyển khoản. Đừng chuyển tiền nữa; nếu bạn đã chuyển, cửa hàng sẽ trả lại." : "This order no longer takes a transfer. Do not send money; if you already did, the shop will send it back."}</p>
    {back.length > 0 && <div className="notice" data-tone="info">
      {back.map((row) => <p key={row.received_at}>{vi ? `Đã nhận ${money(row.amount_minor)}: ${outcomes[row.outcome].vi}. ${row.returned ? "Khoản này đã được trả lại." : "Nhân viên sẽ trả lại khoản này."}` : `Received ${money(row.amount_minor)}: ${outcomes[row.outcome].en}. ${row.returned ? "This money was sent back." : "Staff will send this money back."}`}</p>)}
    </div>}
  </section>;
}
