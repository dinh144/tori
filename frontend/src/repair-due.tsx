import { useEffect, useState } from "react";
import { Link } from "react-router";
import { formatPrice, shopRequest, type Locale } from "./api";

/** What the customer still owes for a finished repair, or that it is paid. */
export function RepairDue({ locale, payment, total, order }: { locale: Locale; payment: string; total: number; order?: string | null }) {
  const vi = locale === "vi";
  const [account, setAccount] = useState(false);
  useEffect(() => {
    let active = true;
    if (order) shopRequest("/me").then(() => { if (active) setAccount(true); }, () => {});
    return () => { active = false; };
  }, [order]);
  const sum = formatPrice(total, locale, "VND");
  return <>
    <p><strong>{{
      due: vi ? `Còn phải trả: ${sum}. Trả tiền mặt tại cửa hàng khi nhận xe.` : `Still to pay: ${sum}. Pay in cash at the store when you collect the bike.`,
      paid: vi ? `Đã thanh toán ${sum} tiền mặt tại cửa hàng.` : `Paid ${sum} in cash at the store.`,
      refund_due: vi ? `Cửa hàng sẽ trả lại bạn ${sum} tiền mặt.` : `The store will pay you back ${sum} in cash.`,
      refunded: vi ? `Cửa hàng đã trả lại bạn ${sum} tiền mặt.` : `The store paid you back ${sum} in cash.`,
    }[payment]}</strong></p>
    {order && account && <p><Link to={`/orders/${order}`}>{vi ? "Xem đơn sửa xe" : "View the repair order"}</Link></p>}
  </>;
}
