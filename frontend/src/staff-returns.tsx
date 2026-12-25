import { useState } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { LoadStatus, PageButtons } from "./staff-desk-controls";
import { statusLabel } from "./staff-orders";
import { useAdminData } from "./staff-request";
import { Nothing } from "./states";
import { storeName, type Store } from "./use-stores";

type OpenReturn = { id: string; order_id: string; customer_name: string | null; name: string; sku: string; status: string; exchange: boolean; requested_at: string; store_id: number };

// The server's page size, oldest request first.
const pageSize = 50;

export function StaffReturns({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [offset, setOffset] = useState(0);
  const { data, error } = useAdminData<OpenReturn[]>(`/admin/returns?offset=${offset}`);
  // Only an admin sees more than one store.
  const { data: stores } = useAdminData<Store[]>("/admin/desk-stores");
  const store = (id: number) => { const found = stores && stores.length > 1 && stores.find((row) => row.id === id); return found ? ` · ${storeName(found, locale)}` : ""; };
  const day = new Intl.DateTimeFormat(vi ? "vi-VN" : "en-GB", { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" });
  return <section className="grid gap-4">
    <h1>{vi ? "Trả và đổi hàng" : "Returns and exchanges"}</h1>
    {!data && <LoadStatus locale={locale} error={error} />}
    {data?.length === 0 && <Nothing next={vi ? "Yêu cầu mới của khách sẽ hiện ở đây." : "New requests from customers appear here."}>{vi ? "Không có yêu cầu nào đang mở." : "No open requests."}</Nothing>}
    {data?.map((row) => <article key={row.id} className="admin-panel">
      <h2>{row.customer_name ?? (vi ? "Chưa có tên khách" : "No customer name")}</h2>
      <p>{row.exchange ? vi ? "Đổi hàng" : "Exchange" : vi ? "Trả hàng" : "Return"} · {statusLabel(row.status, locale)} · {day.format(new Date(row.requested_at))}{store(row.store_id)}</p>
      <p>{row.name} · {row.sku}</p>
      <Link to={`/admin/orders/${row.order_id}`} state={{ from: "/admin/returns" }}>{vi ? "Mở đơn hàng" : "Open order"} <span className="staff-id">{row.order_id}</span></Link>
    </article>)}
    {(offset > 0 || data?.length === pageSize) && <PageButtons locale={locale} offset={offset} go={setOffset} size={pageSize} more={data?.length === pageSize} />}
  </section>;
}
