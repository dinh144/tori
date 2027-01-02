import { useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router";
import { orderCode, type Locale } from "./api";
import { StoreSelect, type Store } from "./staff-desk-controls";
import { statusLabel } from "./staff-status";
import { useAdminData } from "./staff-request";
import { ErrorState, Nothing, PageHeader, Rows, useNavCount, WaitButton } from "./states";

const steps = {
  pick: ["Chuẩn bị hàng", "Prepare items"],
  dispatch: ["Gửi hàng chuyển kho", "Dispatch transfer"],
  waiting_transfer: ["Chờ gửi hàng chuyển kho", "Awaiting dispatch"],
  receive: ["Nhận hàng chuyển kho", "Receive transfer"],
  collect: ["Xác nhận đã nhận hàng", "Mark collected"],
};

type Item = { order_id: string; customer_name?: string | null; step: keyof typeof steps; state: string; due_at: string | null; sku: string; name?: string; quantity: number; unpaid_vnd: number | null; pay_by: string | null };
type Queue = { day: string; items: Item[] };

export function StaffPickupQueue({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [storesVersion, setStoresVersion] = useState(0);
  const stores = useAdminData<Store[]>(`/admin/desk-stores?v=${storesVersion}`);
  const { pathname, search } = useLocation();
  const [params, setParams] = useSearchParams();
  const selected = Number(params.get("store")) || 0;
  const [version, setVersion] = useState(0);
  const store = selected || stores.data?.[0]?.id;
  const queue = useAdminData<Queue>(store ? `/admin/pickup-queue/${store}?v=${version}` : null);
  const format = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" });
  const dateFormat = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" });
  const vnd = new Intl.NumberFormat(locale, { style: "currency", currency: "VND" });
  const groups = new Map<string, Item[]>();
  for (const item of queue.data?.items ?? []) {
    const key = `${item.order_id}:${item.step}`;
    const group = groups.get(key);
    if (group) group.push(item);
    else groups.set(key, [item]);
  }
  useNavCount("pickup-queue", queue.data ? groups.size : undefined);
  const refresh = () => setVersion((value) => value + 1);

  return <>
    <PageHeader title={vi ? "Hàng chờ nhận tại cửa hàng" : "Pickup queue"} />
    {!stores.data ? stores.error && !stores.refreshing
      ? <ErrorState title={vi ? "Không tải được cửa hàng" : "Could not load stores"} action={<WaitButton variant="outline" busy={false} onClick={() => setStoresVersion((value) => value + 1)}>{vi ? "Thử lại" : "Retry"}</WaitButton>} />
      : <><p role="status">{vi ? "Đang tải cửa hàng…" : "Loading stores…"}</p><Rows count={2} /></> : !store ? <p>{vi ? "Không có cửa hàng." : "No stores available."}</p> : <>
      <div className="staff-actions">
        <StoreSelect stores={stores.data} locale={locale} value={store} setValue={(id) => setParams({ store: String(id) }, { replace: true })} />
        <WaitButton variant="outline" busy={queue.refreshing} onClick={refresh}>{vi ? "Tải lại" : "Refresh"}</WaitButton>
      </div>
      {!queue.data ? queue.error && !queue.refreshing
        ? <ErrorState title={vi ? "Không tải được hàng chờ" : "Could not load the pickup queue"} action={<WaitButton variant="outline" busy={false} onClick={refresh}>{vi ? "Thử lại" : "Retry"}</WaitButton>} />
        : <><p role="status">{vi ? "Đang tải hàng chờ…" : "Loading the pickup queue…"}</p><Rows count={3} /></> : <div className="staff-panels">
        <p>{vi ? "Ngày làm việc (giờ Việt Nam)" : "Queue date (Vietnam time)"}: <time dateTime={queue.data.day}>{dateFormat.format(new Date(`${queue.data.day}T00:00:00+07:00`))}</time></p>
        {groups.size === 0 && <Nothing next={vi ? "Bấm “Tải lại” để kiểm tra đơn mới." : "Press “Refresh” to check for new orders."}>{vi ? "Hôm nay không có việc nhận hàng đang chờ." : "No pickup work pending today."}</Nothing>}
        {Array.from(groups, ([key, items]) => {
          const first = items[0];
          return <section className="admin-panel" key={key}>
            <h2>{first.step === "collect" && first.unpaid_vnd !== null ? (vi ? "Thu tiền rồi giao hàng" : "Take payment, then hand over") : steps[first.step][vi ? 0 : 1]}</h2>
            {first.customer_name?.trim() && <p><strong>{first.customer_name}</strong></p>}
            <p>{first.due_at ? <time dateTime={first.due_at}>{format.format(new Date(first.due_at))}</time> : (vi ? "Chưa có giờ hẹn" : "No appointment time")}</p>
            {first.unpaid_vnd !== null && first.pay_by && <div className="notice">
              <p><strong>{vi ? "Chưa thanh toán" : "Unpaid"}</strong> · {vi ? "Cần thu" : "Collect"} {vnd.format(first.unpaid_vnd)} · {vi ? "Hạn" : "Deadline"} <time dateTime={first.pay_by}>{format.format(new Date(first.pay_by))}</time></p>
              <p>{vi ? "Phải thu tiền trước khi giao hàng." : "Take payment before handing over the items."}</p>
            </div>}
            <ul className="staff-list">{items.map((item) => <li key={`${item.sku}:${item.state}`}><strong>{item.name && item.name !== item.sku ? `${item.name} · ${item.sku}` : item.sku}</strong> × {item.quantity} · {statusLabel(item.state, locale)}</li>)}</ul>
            <Link to={`/admin/orders/${first.order_id}`} state={{ from: pathname + search }}>{vi ? "Mở đơn hàng" : "Open order"} <span className="staff-id">{orderCode(first.order_id)}</span></Link>
          </section>;
        })}
      </div>}
    </>}
  </>;
}
