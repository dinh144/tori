import { useState } from "react";
import { Link } from "react-router";
import { ArrowUpRight, Boxes, ClipboardCheck, MessagesSquare, RotateCcw, ShoppingBag } from "lucide-react";
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { ChartContainer, ChartTooltip } from "./components/ui/chart";
import { LoadStatus, StoreSelect, type Store } from "./staff-desk-controls";
import { Figures, moneyIn, type Report } from "./staff-revenue";
import { useAdminData } from "./staff-request";
import { Nothing, useNavCount } from "./states";

type Queue = { day: string; items: { order_id: string; due_at: string | null; step: string }[] };
export function pickupsToday(queue: Queue) {
  const date = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit" });
  return new Set(queue.items.filter(item => item.step === "collect" && item.due_at && date.format(new Date(item.due_at)) === queue.day).map(item => item.order_id)).size;
}

type Stock = { items: unknown[]; low_threshold: number };
/** Sold-out goods need attention too; the server lists them apart, at most 50 of each. */
export function lowStock(low: Stock | undefined, soldOut: Stock | undefined, vi: boolean) {
  return {
    name: low?.low_threshold === 0 ? vi ? "Đã hết hàng · Mức sắp hết: Chưa bật" : "Sold out · Low level: Off" : vi ? "Sắp hết hoặc đã hết hàng" : "Low or sold out",
    level: low?.items.length ? "low" : "zero",
    n: low && soldOut && low.items.length + soldOut.items.length,
    more: low?.items.length === 50 || soldOut?.items.length === 50,
  };
}

export function AdminOverview({ locale, admin }: { locale: Locale; admin: boolean }) {
  const vi = locale === "vi";
  const [selected, select] = useState(0);
  const stores = useAdminData<Store[]>("/admin/desk-stores");
  const store = stores.data?.find(row => row.id === selected) ?? stores.data?.[0];
  const checks = useAdminData<{ count: number }>("/admin/payment-reviews");
  const returns = useAdminData<unknown[]>("/admin/returns?offset=0");
  const community = useAdminData<{ questions: { answer: unknown; hidden: boolean }[] }>("/staff/community");
  const pickups = useAdminData<Queue>(store ? "/admin/pickup-queue/" + store.id : null);
  const low = useAdminData<Stock>(store ? "/admin/stock-balances/" + store.id + "?level=low" : null);
  const soldOut = useAdminData<Stock>(store ? "/admin/stock-balances/" + store.id + "?level=zero" : null);
  const stock = lowStock(low.data, soldOut.data, vi);
  const waiting = community.data?.questions.filter(row => row.answer === null && !row.hidden).length;
  const today = pickups.data && pickupsToday(pickups.data);
  useNavCount("orders", checks.data?.count);
  useNavCount("pickup-queue", today);
  useNavCount("community", waiting);
  useNavCount("stock", stock.n);
  useNavCount("returns", returns.data?.length);
  const tasks = [
    { icon: ClipboardCheck, name: vi ? "Đơn cần kiểm tra thanh toán" : "Payments to review", path: "orders?state=payment_review", n: checks.data?.count },
    { icon: ShoppingBag, name: vi ? "Nhận hàng hôm nay" : "Pickups today", path: "pickup-queue?store=" + (store?.id ?? ""), n: today },
    { icon: Boxes, name: stock.name, path: "stock?level=" + stock.level + "&store=" + (store?.id ?? ""), n: stock.n, more: stock.more },
    { icon: RotateCcw, name: vi ? "Đang chờ trả hoặc đổi" : "Open returns", path: "returns", n: returns.data?.length, more: returns.data?.length === 50 },
    { icon: MessagesSquare, name: vi ? "Câu hỏi chưa trả lời" : "Unanswered questions", path: "community", n: waiting },
  ];
  const active = tasks.filter(({ n }) => n !== undefined && n > 0);
  const quiet = tasks.filter(({ n }) => !n);
  return <>
    <h1>{vi ? "Tổng quan" : "Overview"}</h1>
    <div className="desk-heading">
      <h2>{vi ? "Việc cần làm" : "Needs attention"}</h2>
      {stores.data && store && (stores.data.length > 1
        ? <StoreSelect stores={stores.data} value={store.id} setValue={select} locale={locale} />
        : <span className="desk-data-note">{store[vi ? "name_vi" : "name_en"]}</span>)}
    </div>
    {!!active.length && <div className="desk-tasks">{active.map(({ icon: Icon, name, path, n, more }) =>
      <Link key={name} to={"/admin/" + path}>
        <Icon aria-hidden="true" /><ArrowUpRight aria-hidden="true" />
        <strong>{n}{more && "+"}</strong>
        <span>{name}</span>
      </Link>)}</div>}
    {!!quiet.length && <ul className="desk-quiet-tasks">{quiet.map(({ name, path, n }) =>
      <li key={path}><Link to={"/admin/" + path}><span>{name}</span><span>{n ?? "—"}</span></Link></li>)}</ul>}
    {(checks.error || pickups.error || low.error || soldOut.error || returns.error || community.error || stores.error) && <p role="alert">{vi ? "Không tải được một số số liệu. Mở từng mục để kiểm tra." : "Some counts are unavailable. Open each queue to check."}</p>}
    {admin && <Performance locale={locale} />}
  </>;
}

function Performance({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [days, setDays] = useState(7);
  const { data, error, status } = useAdminData<Report>("/admin/revenue/report?period=" + days + "d&demo=true");
  if (status === 403 || status === 401) return null;
  return <>
    <div className="desk-heading">
      <h2>{vi ? "Kết quả toàn hệ thống" : "All stores"}</h2>
      {data?.has_demo && <Badge variant="outline" className="desk-data-note">{vi ? "Có dữ liệu mẫu" : "Includes demo data"}</Badge>}
      <div className="desk-period" role="group" aria-label={vi ? "Kỳ báo cáo" : "Report period"}>
        {[7, 30].map(n => <button key={n} aria-pressed={days === n} onClick={() => setDays(n)}>{n}{vi ? " ngày" : " days"}</button>)}
      </div>
    </div>
    {!data ? <LoadStatus locale={locale} error={error} /> : !data.currencies.length ? <Nothing>{vi ? "Chưa có khoản thu." : "No captured sales."}</Nothing> : <>
      <p>{vi ? `Đến hiện tại, so với ${days} ngày trước đó.` : `Through today so far, compared with the preceding ${days} days.`}</p>
      <div className="desk-performance">
        <div>{data.currencies.map(row => {
          const money = moneyIn(row.currency, locale);
          const date = new Intl.DateTimeFormat(locale, { timeZone: "UTC", month: "numeric", day: "numeric" });
          const names = { net_minor: vi ? "Doanh thu ròng" : "Net revenue", orders: vi ? "Đơn đã thanh toán" : "Paid orders" };
          return <section key={row.currency} className="admin-panel revenue-report">
            <Figures locale={locale} current={row.current} previous={row.previous} money={money} />
            <div className="desk-charts">{(["net_minor", "orders"] as const).map(metric => {
              const format = metric === "orders" ? new Intl.NumberFormat(locale).format : money;
              return <div key={metric}><h3>{names[metric]}</h3>
                <ChartContainer config={{ [metric]: { label: names[metric] } }} className="revenue-chart">
                  <BarChart data={row.points} aria-label={names[metric]}>
                    <CartesianGrid vertical={false} />
                    <XAxis dataKey="first_day" tickFormatter={value => date.format(new Date(value))} minTickGap={15} />
                    <YAxis width="auto" allowDecimals={false} tickFormatter={value => new Intl.NumberFormat(locale, { notation: "compact" }).format(metric === "orders" || row.currency === "VND" ? value : value / 100)} />
                    <ChartTooltip isAnimationActive={false} content={({ active, payload }) => <div role="status" className="desk-tip">{active && payload?.length ? date.format(new Date(payload[0].payload.first_day)) + " · " + format(Number(payload[0].value)) : null}</div>} />
                    <Bar dataKey={metric} fill="var(--inverse)" maxBarSize={38} isAnimationActive={false} />
                  </BarChart>
                </ChartContainer>
              </div>;
            })}</div>
          </section>;
        })}</div>
        <section className="admin-panel"><h2>{vi ? "Bán chạy theo số lượng" : "Best sellers by units"}</h2>
          {data.best_sellers?.length ? <ol>{data.best_sellers.map(row => <li key={row.sku}><b>{row.units}</b>{row.name}<small>{row.sku}</small></li>)}</ol> : <p>{vi ? "Chưa bán sản phẩm nào." : "No products sold."}</p>}
          <Link to="/admin/revenue">{vi ? "Xem báo cáo" : "View report"} ↗</Link>
        </section>
      </div>
    </>}
  </>;
}
