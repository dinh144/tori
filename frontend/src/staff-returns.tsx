import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { orderCode, type Locale } from "./api";
import { PageButtons } from "./staff-desk-controls";
import { useAdminData } from "./staff-request";
import { statusLabel } from "./staff-status";
import { ErrorState, Nothing, PageHeader, Rows } from "./states";
import { Button } from "./components/ui/button";
import "./staff-returns.css";
import { storeName, type Store } from "./use-stores";
import { day } from "./warranty";

type OpenReturn = { id: string; order_id: string; customer_name: string | null; name: string; sku: string; status: string; exchange: boolean; requested_at: string; store_id: number };

// The server's page size, oldest request first.
const pageSize = 50;

export function StaffReturns({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [params, setParams] = useSearchParams();
  const requested = Number(params.get("offset"));
  const offset = Number.isSafeInteger(requested) && requested > 0 ? requested : 0;
  const [retry, setRetry] = useState(0);
  const { data, error, refreshing } = useAdminData<OpenReturn[]>(`/admin/returns?offset=${offset}&locale=${locale}&v=${retry}`);
  const { data: stores } = useAdminData<Store[]>("/admin/desk-stores");
  const from = offset ? `/admin/returns?offset=${offset}` : "/admin/returns";
  return <>
    <PageHeader title={vi ? "Trả và đổi hàng" : "Returns and exchanges"} />
    {!data && (error && !refreshing
      ? <ErrorState title={vi ? "Không tải được yêu cầu" : "Could not load requests"} action={<Button variant="outline" onClick={() => setRetry((value) => value + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
      : <><p role="status">{vi ? "Đang tải yêu cầu…" : "Loading requests…"}</p><Rows count={4} /></>)}
    {data?.length === 0 && <Nothing next={vi ? "Yêu cầu mới của khách sẽ hiện ở đây." : "New requests from customers appear here."}>{vi ? "Không có yêu cầu nào đang mở." : "No open requests."}</Nothing>}
    {!!data?.length && <div className="desk-records returns-list">
      <div className="returns-head" aria-hidden="true"><span>{vi ? "Yêu cầu" : "Request"}</span><span>{vi ? "Ngày yêu cầu" : "Requested"}</span><span>{vi ? "Khách hàng" : "Customer"}</span><span>{vi ? "Sản phẩm" : "Item"}</span><span>{vi ? "Đơn hàng" : "Order"}</span></div>
      {data.map((row) => {
        const store = stores && stores.length > 1 ? stores.find((item) => item.id === row.store_id) : undefined;
        return <article key={row.id} className="desk-record returns-row">
          <h2>{row.exchange ? vi ? "Đổi hàng" : "Exchange" : vi ? "Trả hàng" : "Return"} · <strong>{statusLabel(row.status, locale)}</strong></h2>
          <p>{day(row.requested_at, locale)}</p>
          <p>{row.customer_name ?? (vi ? "Chưa có tên khách" : "No customer name")}{store && <small>{storeName(store, locale)}</small>}</p>
          <p><strong>{row.name === row.sku ? vi ? "Sản phẩm" : "Item" : row.name}</strong><small>{row.sku}</small></p>
          <Link to={`/admin/orders/${row.order_id}`} state={{ from }}>{vi ? "Mở đơn hàng" : "Open order"} <span className="staff-id">{orderCode(row.order_id)}</span></Link>
        </article>;
      })}
    </div>}
    {data && (offset > 0 || data.length === pageSize) && <PageButtons locale={locale} offset={offset} go={(next) => setParams(next > 0 ? { offset: String(next) } : {}, { replace: true })} size={pageSize} more={data.length === pageSize} />}
  </>;
}
