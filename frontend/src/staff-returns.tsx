import { useState } from "react";
import { Link } from "react-router";
import { orderCode, type Locale } from "./api";
import { LoadStatus, PageButtons } from "./staff-desk-controls";
import { useAdminData } from "./staff-request";
import { statusLabel } from "./staff-status";
import { Nothing } from "./states";
import { storeName, type Store } from "./use-stores";
import { day } from "./warranty";

type OpenReturn = { id: string; order_id: string; customer_name: string | null; name: string; sku: string; status: string; exchange: boolean; requested_at: string; store_id: number };

// The server's page size, oldest request first.
const pageSize = 50;

export function StaffReturns({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [offset, setOffset] = useState(0);
  const { data, error } = useAdminData<OpenReturn[]>(`/admin/returns?offset=${offset}&locale=${locale}`);
  // Only an admin sees more than one store.
  const { data: stores } = useAdminData<Store[]>("/admin/desk-stores");
  const store = (id: number) => { const found = stores && stores.length > 1 && stores.find((row) => row.id === id); return found ? ` · ${storeName(found, locale)}` : ""; };
  return <>
    <h1>{vi ? "Trả và đổi hàng" : "Returns and exchanges"}</h1>
    {!data && <LoadStatus locale={locale} error={error} />}
    {data?.length === 0 && <Nothing next={vi ? "Yêu cầu mới của khách sẽ hiện ở đây." : "New requests from customers appear here."}>{vi ? "Không có yêu cầu nào đang mở." : "No open requests."}</Nothing>}
    {!!data?.length && <div className="desk-records">{data.map((row) => <article key={row.id} className="desk-record">
      <h2>{row.customer_name ?? (vi ? "Chưa có tên khách" : "No customer name")}</h2>
      <p>{row.exchange ? vi ? "Đổi hàng" : "Exchange" : vi ? "Trả hàng" : "Return"} · {statusLabel(row.status, locale)} · {day(row.requested_at, locale)}{store(row.store_id)}</p>
      <p className="wrap-anywhere"><strong>{row.name === row.sku ? vi ? "Sản phẩm" : "Item" : row.name}</strong> <small>{row.sku}</small></p>
      <Link to={`/admin/orders/${row.order_id}`} state={{ from: "/admin/returns" }}>{vi ? "Mở đơn hàng" : "Open order"} <span className="staff-id">{orderCode(row.order_id)}</span></Link>
    </article>)}</div>}
    {(offset > 0 || data?.length === pageSize) && <PageButtons locale={locale} offset={offset} go={setOffset} size={pageSize} more={data?.length === pageSize} />}
  </>;
}
