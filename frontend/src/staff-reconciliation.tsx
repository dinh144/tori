import { useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router";
import { formatPrice, orderCode, type Currency, type Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { NativeSelect } from "./components/ui/native-select";
import { Switch } from "./components/ui/switch";
import type { Store } from "./staff-desk-controls";
import { useAdminData } from "./staff-request";
import { ErrorState, Nothing, PageHeader } from "./states";
import "./staff-reconciliation.css";

const reasons = {
  order_stripe: ["Tiền thẻ lệch so với đơn hàng", "Card capture differs from the order"],
  order_cash: ["Tiền mặt lệch so với đơn hàng", "Cash collection differs from the order"],
  order_bank: ["Tiền chuyển khoản lệch so với đơn hàng", "Bank payment differs from the order"],
  card_reversal: ["Tiền thẻ đã thu nhưng không tính cho đơn hàng", "Card captured without a sale"],
  card_review: ["Cần kiểm tra giao dịch thẻ không khớp", "Card settlement mismatch needs review"],
  cash_record_missing: ["Thiếu biên bản nhận tiền mặt", "Cash handover record is missing"],
  cash_amount: ["Số tiền mặt khi bàn giao lệch với khoản đã ghi nhận", "Cash at handover differs from the recorded collection"],
  bank_record_missing: ["Thiếu giao dịch ngân hàng", "Bank transaction is missing"],
  bank_capture_missing: ["Chưa ghi nhận giao dịch ngân hàng cho đơn hàng", "Bank transfer has no matching capture for the order"],
  bank_amount: ["Số tiền ngân hàng báo lệch với khoản đã ghi nhận", "Bank amount differs from the recorded capture"],
  bank_status: ["Trạng thái giao dịch ngân hàng và khoản thu không khớp", "Bank and capture statuses disagree"],
  bank_unmatched: ["Chưa xác định được đơn hàng của khoản chuyển", "Unmatched bank transfer"],
  bank_wrong_amount: ["Chuyển khoản sai số tiền", "Bank transfer for the wrong amount"],
  bank_late: ["Chuyển khoản sau khi đơn đã đóng", "Bank transfer arrived after the order closed"],
  bank_second: ["Chuyển khoản thêm cho đơn đã thanh toán", "Additional transfer for an already paid order"],
  bank_not_kept: ["Đã nhận khoản chuyển nhưng không giữ được đơn", "Transfer received for an order that could not be kept"],
  payment_missing: ["Thiếu hồ sơ thanh toán của đơn", "Order has no payment record"],
  payment_currency: ["Đơn hàng và khoản thanh toán khác loại tiền", "Order and payment currencies disagree"],
  payment_amount: ["Số tiền dự kiến lệch với đơn hàng", "Expected payment amount differs from the order"],
  refund_outstanding: ["Khoản hoàn tiền chưa được trả", "Refund remains unpaid"],
  refund_evidence_missing: ["Thiếu xác nhận đã hoàn tiền", "Settled refund has no repayment evidence"],
  refund_amount: ["Số tiền trả lại lệch với khoản hoàn đã ghi nhận", "Repayment differs from the recorded refund"],
  refund_wrong_order: ["Khoản hoàn tiền gắn với giao dịch của đơn khác", "Refund points to another order’s capture"],
  refund_other_store: ["Khoản hoàn tiền gắn với khoản thanh toán của cửa hàng khác", "Refund points to a payment from another store"],
  refund_capture_currency: ["Khoản hoàn tiền và khoản đã thu khác loại tiền", "Refund and original capture use different currencies"],
  refund_allocation: ["Khoản hoàn tiền lệch so với hàng, phí giao hoặc dịch vụ được hoàn", "Refund differs from the refunded items, delivery fee or service"],
  refund_over_capture: ["Tổng tiền hoàn vượt khoản đã thu", "Total refunded exceeds the original capture"],
  refund_missing: ["Thiếu khoản hoàn cho giao dịch không tính vào đơn", "Capture without a sale is missing a refund"],
} as const;

type Amount = { currency: Currency; amount_minor: number };
type Difference = {
  order_id: string | null;
  amount_minor: number | null;
  reason: keyof typeof reasons;
  actual?: Amount | null;
  expected?: Amount | null;
};
type Balance = {
  currency: Currency;
  card_minor: number;
  cash_minor: number;
  bank_minor: number;
  refunded_minor: number;
  net_minor: number;
  differences: Difference[];
};
type Report = { first_day: string; last_day: string; has_demo: boolean; currencies: Balance[] };

export function StaffReconciliation({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [params, setParams] = useSearchParams();
  const { pathname, search } = useLocation();
  const period = params.get("period") || "30d";
  const savedStore = params.get("store_id") || "";
  const store = /^\d+$/.test(savedStore) ? String(Number(savedStore)) : savedStore;
  const demo = params.get("demo") !== "false";
  const [hasDemo, setHasDemo] = useState(false);
  const [retry, setRetry] = useState(0);
  const stores = useAdminData<Store[]>("/admin/desk-stores");
  const knownStore = stores.data?.some((row) => String(row.id) === store) ?? false;
  const query = new URLSearchParams({ period, demo: String(demo) });
  if (store) query.set("store_id", store);
  const { data, error, refreshing, status } = useAdminData<Report>(
    !store || knownStore ? `/admin/reconciliation?${query}&v=${retry}` : null,
  );
  const unavailableStore = Boolean(store && ((stores.data && !knownStore) || status === 404));
  if (data && hasDemo !== data.has_demo) setHasDemo(data.has_demo);
  function select(field: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(field, value);
    else next.delete(field);
    setParams(next, { replace: true });
  }
  const date = new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeZone: "UTC" });
  return <section className="reconciliation">
    <Link to="/admin/revenue">{vi ? "Về doanh thu" : "Back to revenue"}</Link>
    <PageHeader title={vi ? "Đối soát thanh toán" : "Payment reconciliation"} />
    <div className="staff-actions">
      <label>{vi ? "Kỳ" : "Period"}<NativeSelect value={period} onChange={(event) => select("period", event.target.value)}>
        <option value="30d">{vi ? "30 ngày" : "30 days"}</option>
        <option value="12w">{vi ? "12 tuần" : "12 weeks"}</option>
        <option value="6m">{vi ? "6 tháng" : "6 months"}</option>
      </NativeSelect></label>
      <label>{vi ? "Cửa hàng" : "Store"}<NativeSelect aria-describedby="reconciliation-store-note" value={store} disabled={!stores.data} onChange={(event) => select("store_id", event.target.value)}>
        <option value="">{vi ? "Tất cả cửa hàng" : "All stores"}</option>
        {store && !knownStore && <option value={store} disabled>{unavailableStore
          ? (vi ? "Cửa hàng không tồn tại" : "Store not found")
          : (vi ? "Cửa hàng đã chọn" : "Selected store")}</option>}
        {stores.data?.map((row) => <option value={row.id} key={row.id}>{row[vi ? "name_vi" : "name_en"]}</option>)}
      </NativeSelect></label>
      {(hasDemo || !demo) && <label className="service-checkbox"><Switch checked={demo} onCheckedChange={(checked) => select("demo", checked ? "" : "false")} />{vi ? "Tính cả đơn mẫu" : "Include demo orders"}</label>}
      {hasDemo && demo && <Badge variant="outline" className="desk-data-note">{vi ? "Có dữ liệu mẫu" : "Includes demo data"}</Badge>}
    </div>
    {stores.error && <p role="alert">{vi ? "Không tải được danh sách cửa hàng." : "Could not load the store list."}</p>}
    <p id="reconciliation-store-note">{vi
      ? "Khoản chuyển chưa rõ đơn chỉ hiện khi xem tất cả cửa hàng."
      : "Unmatched transfers appear under All stores."}</p>
    {unavailableStore ? <p role="alert">{vi
      ? "Không tìm thấy cửa hàng đã chọn. Hãy chọn một cửa hàng khác hoặc xem tất cả cửa hàng."
      : "The selected store could not be found. Choose another store or view all stores."}</p>
      : store && stores.error ? null
      : !data ? error && !refreshing
        ? <ErrorState title={vi ? "Không tải được dữ liệu đối soát" : "Couldn’t load reconciliation data"}
          action={<Button variant="outline" onClick={() => setRetry(retry + 1)}>{vi ? "Thử lại" : "Try again"}</Button>} />
        : <p role="status">{vi ? "Đang đối soát…" : "Reconciling…"}</p> : <>
      <p>{date.formatRange(new Date(data.first_day), new Date(data.last_day))} · {vi ? "Giờ Việt Nam" : "Vietnam time"}</p>
      <details className="reconciliation-notes">
        <summary>{vi ? "Cách tính theo kỳ và cửa hàng" : "How dates and stores are counted"}</summary>
        <p>{vi
          ? "Thẻ tính theo ngày đặt đơn, tiền mặt theo ngày nhận, chuyển khoản theo ngày giao dịch và khoản hoàn theo ngày trả."
          : "Card payments use order date, cash uses handover date, bank payments use transfer date and refunds use repayment date."}</p>
        <p>{vi ? "Mỗi cửa hàng xử lý đơn đều được tính toàn bộ giá trị đơn." : "Each store that handles an order includes its full value."}</p>
      </details>
      {data.currencies.length ? <div className="staff-panels">{data.currencies.map((row) => {
        const money = (amount: number) => formatPrice(amount, locale, row.currency);
        const sums = [
          [vi ? "Đã thu qua thẻ" : "Card captures", row.card_minor],
          [vi ? "Đã thu tiền mặt" : "Cash taken", row.cash_minor],
          [vi ? "Đã nhận chuyển khoản" : "Bank transfers", row.bank_minor],
          [vi ? "Đã hoàn tiền" : "Refunds paid", row.refunded_minor],
        ] as const;
        return <section className="admin-panel reconciliation-balance" key={row.currency} aria-labelledby={`reconcile-${row.currency}`}>
          <h2 id={`reconcile-${row.currency}`}>{row.currency}</h2>
          <p className="reconciliation-net"><span>{vi ? "Tiền thu ròng" : "Net received"}</span><strong>{money(row.net_minor)}</strong></p>
          {row.differences.length > 0 && <a className="reconciliation-jump" href={`#reconcile-differences-${row.currency}`}>{vi ? "Xem chênh lệch" : "View differences"}</a>}
          <div className="reconciliation-differences" id={`reconcile-differences-${row.currency}`} tabIndex={-1}>
          <h3>{vi ? "Chênh lệch" : "Differences"}</h3>
          {row.differences.length ? <ul className="grid list-none gap-3 p-0">
            {row.differences.map((item, index) => <li className="border-t border-sidebar-border pt-3" key={`${item.order_id}-${item.reason}-${index}`}>
              <p>{reasons[item.reason]?.[vi ? 0 : 1] ?? (vi ? "Cần kiểm tra hồ sơ" : "Check the records")}</p>
              <div className="flex flex-wrap justify-between gap-x-3">
                {item.order_id
                  ? <Link to={`/admin/orders/${item.order_id}`} state={{ from: pathname + search }}>{vi ? "Đơn" : "Order"} {orderCode(item.order_id)}</Link>
                  : <Link to="/admin/refunds">{vi ? "Chưa rõ đơn hàng" : "No matching order"}</Link>}
                {item.actual && item.expected ? <dl className="m-0 flex max-w-full flex-wrap gap-x-3 tabular-nums">
                  <div>
                    <dt>{vi ? "Thực tế" : "Actual"}</dt>
                    <dd className="m-0 font-semibold">{formatPrice(item.actual.amount_minor, locale, item.actual.currency)}</dd>
                  </div>
                  <div>
                    <dt>{vi ? "Dự kiến" : "Expected"}</dt>
                    <dd className="m-0 font-semibold">{formatPrice(item.expected.amount_minor, locale, item.expected.currency)}</dd>
                  </div>
                </dl> : item.amount_minor !== null && <strong className="tabular-nums">{money(item.amount_minor)}</strong>}
              </div>
            </li>)}
          </ul> : <p>{vi ? "Không có chênh lệch." : "No differences."}</p>}
          </div>
          <dl className="reconciliation-methods">
            {sums.map(([label, amount]) => <div key={label}><dt>{label}</dt><dd>{money(amount)}</dd></div>)}
          </dl>
        </section>;
      })}</div> : <Nothing>{vi ? "Không có giao dịch" : "No transactions"}</Nothing>}
    </>}
  </section>;
}
