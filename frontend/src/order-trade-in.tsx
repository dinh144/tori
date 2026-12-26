import type { Locale } from "./api";
import type { Order } from "./customer-order";

/** What a trade-in changes on the order page: why the store kept the new bike, or that the old one must come along. */
export function TradeInNotice({ order, money, time, locale }: { order: Order; money: (amount: number) => string; time: (value: string) => string; locale: Locale }) {
  const vi = locale === "vi";
  const refusal = order.trade_in_refusal;
  if (!refusal) return <p className="notice" data-tone="info">{vi ? "Mang xe cũ khi đến nhận xe mới. Cửa hàng kiểm tra xe cũ rồi mới giao xe." : "Bring the old bike when you come to collect the new one. The store checks it before handing over."}</p>;
  const why = refusal.problem === "not_brought"
    ? vi ? "Cửa hàng không giao xe mới vì bạn không mang xe cũ đến." : "The store did not hand over the new bike because you did not bring the old one."
    : vi ? "Cửa hàng không giao xe mới vì xe cũ không đúng như báo giá." : "The store did not hand over the new bike because the old one did not match its quote.";
  const refund = order.refunds.reduce((sum, row) => sum + row.amount_minor, 0);
  const visits = (...states: string[]) => order.workshop.filter((visit) => states.includes(visit.state)).map((visit) => `${visit.name} (${time(visit.starts_at)})`).join(", ");
  const ended = visits("cancelled_by_shop");
  const staying = visits("checked_in", "completed");
  return <div className="notice" data-tone="info">
    <p><strong>{vi ? "Cửa hàng đã hủy đơn hàng này khi bạn đến nhận xe." : "The store cancelled this order when you came to collect the bike."}</strong></p>
    <p>{why} {vi ? "Lý do" : "Reason"}: {refusal.reason}</p>
    <p>{refund
      ? vi ? `Bạn được hoàn tổng cộng ${money(refund)}. Trạng thái nằm ở mục Hoàn tiền của trang đơn hàng.` : `You get back ${money(refund)} in total. The status is under Refunds on the order page.`
      : vi ? "Không có khoản tiền nào phải hoàn." : "There is no money to refund."} {refusal.credit_kept
      ? vi ? "Bạn dùng lại được khoản thu cũ cho đơn khác khi báo giá còn hiệu lực." : "You can use the credit on another order while its quote is valid."
      : vi ? "Khoản thu cũ đã kết thúc." : "The trade-in credit has ended."}</p>
    {ended && <p>{vi ? "Lịch xưởng đã hủy và được hoàn tiền" : "Workshop visits cancelled and refunded"}: {ended}.</p>}
    {staying && <p>{vi ? "Lịch xưởng đã tiếp nhận hoặc đã xong, vẫn giữ và không hoàn tiền" : "Workshop visits already checked in or done, kept and not refunded"}: {staying}.</p>}
  </div>;
}
