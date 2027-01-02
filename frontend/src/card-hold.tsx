import { useEffect, useRef, useState } from "react";
import { shopRequest, ShopApiError, type Locale } from "./api";
import { ConfirmButton } from "./confirm-button";

const copy = {
  vi: {
    until: "Giữ hàng đến", cancel: "Hủy đơn hàng", title: "Hủy đơn chưa thanh toán?",
    confirm: "Hệ thống sẽ đóng phiên thanh toán trước khi giải phóng hàng.", keep: "Giữ đơn hàng",
    sent: "Đã gửi yêu cầu hủy. Hãy cập nhật trang để xem kết quả.",
    failed: "Chưa xác nhận được yêu cầu hủy. Hãy cập nhật trang.",
  },
  en: {
    until: "Stock held until", cancel: "Cancel order", title: "Cancel this unpaid order?",
    confirm: "The payment session will close before the stock is released.", keep: "Keep order",
    sent: "Cancellation requested. Refresh the page to see the result.",
    failed: "Could not confirm cancellation. Refresh the page.",
  },
};

export function CardHold({ locale, path, revision, until, reload }: {
  locale: Locale; path: string; revision: number; until?: string | null; reload: () => Promise<void>;
}) {
  const text = copy[locale];
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<"sent" | "failed">();
  const status = useRef<HTMLParagraphElement>(null);
  const attempt = useRef<{ revision: number; key: string }>(null);
  useEffect(() => { if (notice) status.current?.focus(); }, [notice]);

  async function cancel() {
    if (busy) return;
    setBusy(true);
    setNotice(undefined);
    if (attempt.current?.revision !== revision) attempt.current = { revision, key: crypto.randomUUID() };
    try {
      await shopRequest(`${path}/cancel`, "POST", { revision, pending_card: true }, { "Idempotency-Key": attempt.current.key });
      await reload();
      setNotice("sent");
    } catch (error) {
      if (error instanceof ShopApiError && error.status < 500) {
        attempt.current = null;
        await reload().catch(() => undefined);
      }
      setNotice("failed");
    } finally {
      setBusy(false);
    }
  }

  return <>{until && <>
    <p>{text.until} <time dateTime={until}>{new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(until))}</time></p>
    <ConfirmButton locale={locale} label={text.cancel} title={text.title} text={text.confirm} keep={text.keep} disabled={busy || notice === "sent"} onConfirm={() => void cancel()} />
  </>}{notice && <p ref={status} tabIndex={-1} role={notice === "sent" ? "status" : "alert"}>{text[notice]}</p>}</>;
}
