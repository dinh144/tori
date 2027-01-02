import { ChevronLeft } from "lucide-react";
import { Link, useParams } from "react-router";
import { formatPrice, orderCode, type Locale } from "./api";
import { Button } from "./components/ui/button";
import { ConnectionLost, type Connection } from "./counter-connection";
import { useAdminData } from "./staff-request";
import { ErrorState, Loading } from "./states";
import { optionText } from "./variant-choices";
import "./counter.css";

type Receipt = {
  order_id: string; store_name_vi: string; store_name_en: string; sold_at: string; total_minor: number; received_minor: number; change_minor: number;
  repair_visit: string | null; discount_minor: number; discount_codes: string[];
  lines: { name: string; sku: string; options: Record<string, string>; quantity: number; unit_minor: number }[];
};

/** The slip of a counter sale. The browser prints it on paper or as a PDF, as often as it is needed. */
export function CounterReceipt({ locale, desktop = false, connection }: { locale: Locale; desktop?: boolean; connection?: Connection }) {
  const vi = locale === "vi";
  const { orderId } = useParams();
  const { data, error, retry } = useAdminData<Receipt>(`/admin/orders/${encodeURIComponent(orderId ?? "")}/receipt`);
  const money = (value: number) => formatPrice(value, locale, "VND");
  const repair = data?.repair_visit;
  return <>
    <div className="staff-actions counter-screen counter-receipt-actions">
      {repair && !desktop ? <Button variant="ghost" render={<Link to={`/admin/workshop/assessments?visit=${repair}`} />}><ChevronLeft aria-hidden="true" />{vi ? "Lịch sửa xe" : "Repair visit"}</Button>
        : <Button variant="ghost" render={<Link to="/admin/counter" />}><ChevronLeft aria-hidden="true" />{vi ? "Về quầy" : "Back to counter"}</Button>}
      {!desktop && <Button variant="outline" render={<Link to={`/admin/orders/${orderId}`} />}>{vi ? "Mở đơn hàng" : "Open the order"}</Button>}
      {data && <Button onClick={() => window.print()}>{vi ? "In hoặc lưu PDF" : "Print or save as PDF"}</Button>}
    </div>
    {!data ? connection?.lost ? <ConnectionLost locale={locale} {...connection} />
      : error ? <ErrorState title={vi ? "Không tải được phiếu." : "Receipt unavailable."} action={<Button variant="outline" onClick={retry}>{vi ? "Thử lại" : "Retry"}</Button>} />
      : <Loading locale={locale} rows={3} /> : <article className="admin-panel counter-receipt">
      <h1>{repair ? vi ? "Phiếu thu tiền sửa xe" : "Repair receipt" : vi ? "Phiếu bán hàng" : "Sales receipt"} <span>{orderCode(data.order_id)}</span></h1>
      <p><strong>Tori</strong> · {vi ? data.store_name_vi : data.store_name_en}<br />
        <time dateTime={data.sold_at}>{new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "long", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(data.sold_at))}</time></p>
      <ul>{data.lines.map((line, index) => <li key={index}>
        <strong>{line.name}</strong><small>{[line.sku, optionText(line.options, locale)].filter(Boolean).join(" · ")}</small>
        <span>{line.quantity} × {money(line.unit_minor)}</span><span>{money(line.quantity * line.unit_minor)}</span>
      </li>)}</ul>
      <dl>
        {!!data.discount_minor && <><dt>{vi ? "Giảm giá" : "Discount"} {data.discount_codes.join(", ")}</dt><dd>−{money(data.discount_minor)}</dd></>}
        <dt><strong>{vi ? "Tổng" : "Total"}</strong></dt><dd><strong>{money(data.total_minor)}</strong></dd>
        <dt>{vi ? "Tiền mặt khách đưa" : "Cash received"}</dt><dd>{money(data.received_minor)}</dd>
        <dt><strong>{vi ? "Thối lại" : "Change"}</strong></dt><dd><strong>{money(data.change_minor)}</strong></dd>
      </dl>
      <p>{repair ? vi ? "Hãy giữ phiếu này: cửa hàng tìm lần sửa xe theo mã đơn hàng. Phiếu này không phải là hóa đơn giá trị gia tăng." : "Keep this receipt: the store finds the repair by the order ID. This is not a VAT invoice." : vi ? "Hãy giữ phiếu này: cửa hàng tìm đơn theo mã đơn hàng khi trả hàng hoặc bảo hành. Phiếu này không phải là hóa đơn giá trị gia tăng." : "Keep this receipt: the store finds the order by its ID for a return or the warranty. This is not a VAT invoice."}</p>
    </article>}
  </>;
}
