import type { Locale } from "./api";

const held = { vi: "Chưa xác nhận đã hoàn tiền — cửa hàng đang kiểm tra", en: "Refund not confirmed — the store is checking it" };
const labels: Record<string, { vi: string; en: string }> = {
  due: { vi: "Chờ hoàn tiền — chưa hoàn", en: "Refund due — not yet refunded" },
  cash_due: { vi: "Chờ trả lại tiền mặt — chưa hoàn", en: "Cash refund due — not yet refunded" },
  checking: { vi: "Đang xác minh hoàn tiền", en: "Verifying refund — not yet confirmed" },
  blocked: held,
  needs_review: held,
  succeeded: { vi: "Đã hoàn tiền", en: "Refunded" },
};

export function refundStatus(status: string, locale: Locale) {
  return labels[status]?.[locale] ?? status;
}

/** What an order that ended owes the customer while money is on its way: how much, how and when. */
export function refundNote(refunds: { amount_minor: number; status: string }[], money: (amount: number) => string, locale: Locale, bank = false) {
  const sum = (...statuses: string[]) => refunds.reduce((total, refund) => total + (!statuses.length || statuses.includes(refund.status) ? refund.amount_minor : 0), 0);
  const [all, done, cash] = [sum(), sum("succeeded"), sum("cash_due")];
  if (all === done) return;
  const vi = locale === "vi";
  return {
    amount: vi ? `Bạn được hoàn ${money(all)}${done ? `, đã hoàn ${money(done)}` : ""}` : `You get ${money(all)} back${done ? `, ${money(done)} is already refunded` : ""}`,
    // A bank transfer has no card to go back to: the store sends it by hand.
    how: bank ? vi ? "Cửa hàng chuyển lại số tiền chưa hoàn vào tài khoản ngân hàng bạn đã dùng." : "The store sends what is not refunded yet back to the bank account you used." : [
      sum("due", "checking") > 0 && (vi ? `${done ? "Phần còn lại chưa hoàn" : "Chưa hoàn tiền"}. Tiền sẽ về thẻ bạn đã dùng; sau khi gửi, bao lâu tiền đến là tùy ngân hàng của bạn.` : `${done ? "The rest is not refunded yet" : "Not refunded yet"}. The money goes back to the card you used; once sent, how long it takes depends on your bank.`),
      cash > 0 && (vi ? `Cửa hàng trả lại ${money(cash)} bằng tiền mặt.` : `The store pays ${money(cash)} back in cash.`),
      sum("blocked", "needs_review") > 0 && (vi ? "Cửa hàng đang kiểm tra khoản hoàn này, rồi gửi lại hoặc trả bạn bằng cách khác." : "The store is checking this refund, then sends it again or pays you another way."),
    ].filter(Boolean).join(" "),
  };
}
