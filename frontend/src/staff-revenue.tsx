import { Suspense, useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Skeleton } from "./components/ui/skeleton";
import { Switch } from "./components/ui/switch";
import { RecordList, RecordCell, TableBody, TableFooter, TableHead, TableHeader, TableRow } from "./components/ui/table";
import { lazyPage } from "./lazy-page";
import { kinds, LoadStatus } from "./staff-desk-controls";
import { request, RequestError, useAdminData } from "./staff-request";
import { Loading, Nothing, PageHeader } from "./states";
import { ViewTabs } from "./view-tabs";
import "./staff-revenue.css";

type Takings = { captured_sales_minor: number; settled_sale_refunds_minor: number; net_minor: number };
type Totals = Takings & { orders: number; average_order_minor: number | null };
type CurrencyReport = {
  currency: string; current: Totals; previous: Totals;
  points: (Takings & { orders: number; first_day: string; last_day: string })[];
  stores: (Takings & { store_id: number | null; kind: string | null; name_vi: string | null; name_en: string | null })[];
  kinds: (Takings & { kind: string })[];
};
export type Report = {
  first_day: string; last_day: string; previous_first_day: string; previous_last_day: string;
  best_sellers: { sku: string; name: string; units: number }[];
  step_days: number; has_demo: boolean; currencies: CurrencyReport[];
};
type Period = "30d" | "12w" | "6m";

// Its own file, so that the chart library loads here and nowhere else.
const RevenueChart = lazyPage(async () => (await import("./revenue-chart")).RevenueChart);

const kindNames: Record<string, string[]> = { ...kinds, service: ["Dịch vụ xưởng", "Workshop services"], delivery: ["Phí giao hàng", "Delivery fees"], unexplained: ["Chưa rõ nguồn", "Unexplained"] };
export const moneyIn = (currency: string, locale: Locale) => {
  const format = new Intl.NumberFormat(locale, { style: "currency", currency });
  return (minor: number) => format.format(minor / (currency === "VND" ? 1 : 100));
};
/** Shop days come as dates without a time, so UTC keeps the day. */
const dayRange = (first: string, last: string, locale: Locale, options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat(locale, { ...options, timeZone: "UTC" }).formatRange(new Date(first), new Date(last));

const metricNames = {
  net_revenue: ["Doanh thu ròng", "Net revenue"],
  gross_sales: ["Đã thu", "Captured"],
  refunds: ["Đã hoàn tiền", "Refunded"],
  order_count: ["Số đơn hàng", "Orders"],
};
type RevenueAnswer = {
  metric: keyof typeof metricNames; first_day: string; last_day: string;
  currencies: { currency: string; value: number }[];
};

function RevenueQuestion({ locale, demo }: { locale: Locale; demo: boolean }) {
  const vi = locale === "vi";
  const [question, setQuestion] = useState("");
  const [state, setState] = useState<"idle" | "pending" | "refused" | "denied" | "unavailable">("idle");
  const [answer, setAnswer] = useState<RevenueAnswer | null>(null);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!question.trim() || state === "pending") return;
    setAnswer(null);
    setState("pending");
    try {
      const result = await request<{ understood: boolean; answer: RevenueAnswer | null }>("/admin/revenue/ask", {
        method: "POST", body: JSON.stringify({ question: question.trim(), demo }),
      });
      setAnswer(result.understood ? result.answer : null);
      setState(result.understood && result.answer ? "idle" : "refused");
    } catch (error) {
      setState(error instanceof RequestError && (error.status === 401 || error.status === 403) ? "denied" : "unavailable");
    }
  }
  return <form className="admin-panel revenue-question" onSubmit={submit}>
    <label htmlFor="revenue-question">{vi ? "Hỏi về doanh thu" : "Ask about revenue"}</label>
    <p id="revenue-question-hint">{vi ? "Chọn một chỉ số trong 30 ngày, 12 tuần hoặc 6 tháng qua. Ví dụ: Doanh thu ròng trong 30 ngày qua?" : "Ask for one metric over the last 30 days, 12 weeks or 6 months. For example: Net revenue in the last 30 days?"}</p>
    <div className="revenue-question-controls">
      <Input id="revenue-question" aria-describedby="revenue-question-hint" required maxLength={500} value={question} onChange={(event) => setQuestion(event.target.value)} />
      <Button type="submit" disabled={!question.trim() || state === "pending"}>{vi ? "Hỏi" : "Ask"}</Button>
    </div>
    <div role="status">
      {state === "pending" && (vi ? "Đang tra báo cáo…" : "Checking the report…")}
      {state === "refused" && (vi ? "Không thể trả lời câu hỏi này. Hãy hỏi về một chỉ số trong 30 ngày, 12 tuần hoặc 6 tháng qua." : "This question can’t be answered. Ask for one metric over the last 30 days, 12 weeks or 6 months.")}
      {state === "denied" && (vi ? "Cần đăng nhập bằng tài khoản quản trị để xem câu trả lời." : "Sign in as an administrator to see an answer.")}
      {state === "unavailable" && (vi ? "Chưa thể trả lời. Hãy thử lại hoặc xem báo cáo bên dưới." : "Answers are unavailable. Try again or use the report below.")}
      {answer && <>
        <p><strong>{metricNames[answer.metric][vi ? 0 : 1]}</strong>{" · "}{dayRange(answer.first_day, answer.last_day, locale, { dateStyle: "medium" })}</p>
        {answer.currencies.length ? <dl className="revenue-figures">{answer.currencies.map(({ currency, value }) => <div key={currency}>
          <dt>{currency}</dt><dd>{answer.metric === "order_count" ? new Intl.NumberFormat(locale).format(value) : moneyIn(currency, locale)(value)}</dd>
        </div>)}</dl> : <p>{vi ? "Kỳ này chưa có khoản thu." : "No money was taken in this period."}</p>}
      </>}
    </div>
  </form>;
}

/** The same three columns for the days, the stores and the kinds of goods, with their sum. */
function MoneyTable({ locale, title, first, rows, total, currency, shares }: {
  locale: Locale; title: string; first: string; rows: (Takings & { key: string; name: string })[]; total: Takings; currency: string; shares?: boolean;
}) {
  const vi = locale === "vi";
  const money = moneyIn(currency, locale);
  const taken = vi ? "Đã thu" : "Taken";
  const refunded = vi ? "Đã hoàn" : "Refunded";
  const id = `revenue-${currency}-${rows[0]?.key}`;
  const percent = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 });
  return <section><h3 id={id}>{title}</h3>
    <RecordList className="revenue-table" aria-labelledby={id}>
      <TableHeader role="rowgroup"><TableRow role="row"><TableHead>{first}</TableHead><TableHead>{taken}</TableHead><TableHead>{refunded}</TableHead></TableRow></TableHeader>
      <TableBody role="rowgroup">{rows.map((row) => {
        const share = shares && total.captured_sales_minor > 0 ? row.captured_sales_minor / total.captured_sales_minor : undefined;
        return <TableRow role="row" key={row.key}>
          <TableHead role="rowheader" scope="row">{row.name}{share !== undefined && <> <small>{percent.format(share)}</small><span className="revenue-share" style={{ width: `${share * 100}%` }} /></>}</TableHead>
          <RecordCell label={taken}>{money(row.captured_sales_minor)}</RecordCell><RecordCell label={refunded}>{money(row.settled_sale_refunds_minor)}</RecordCell>
        </TableRow>;
      })}</TableBody>
      <TableFooter role="rowgroup"><TableRow role="row"><TableHead role="rowheader" scope="row">{vi ? "Tổng" : "Total"}</TableHead><RecordCell label={taken}>{money(total.captured_sales_minor)}</RecordCell><RecordCell label={refunded}>{money(total.settled_sale_refunds_minor)}</RecordCell></TableRow></TableFooter>
    </RecordList>
  </section>;
}

export function Figures({ locale, current, previous, money }: { locale: Locale; current: Totals; previous: Totals; money: (minor: number) => string }) {
  const vi = locale === "vi";
  const count = new Intl.NumberFormat(locale).format;
  const change = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0, signDisplay: "exceptZero" });
  const figure = (name: string, now: number | null, before: number | null, format: (value: number) => string) => <div>
    <dt>{name}</dt><dd>{now === null ? "—" : format(now)}</dd>
    <dd>{now !== null && before !== null && before > 0 && <><strong>{change.format((now - before) / before)}</strong> · </>}{vi ? "kỳ trước" : "before"} {before === null ? "—" : format(before)}</dd>
  </div>;
  return <dl className="revenue-figures">
    {figure(vi ? "Doanh thu ròng" : "Net revenue", current.net_minor, previous.net_minor, money)}
    {figure(vi ? "Đã thu" : "Taken", current.captured_sales_minor, previous.captured_sales_minor, money)}
    {figure(vi ? "Đã hoàn" : "Refunded", current.settled_sale_refunds_minor, previous.settled_sale_refunds_minor, money)}
    {figure(vi ? "Đơn đã thanh toán" : "Paid orders", current.orders, previous.orders, count)}
    {figure(vi ? "Trung bình mỗi đơn" : "Average order", current.average_order_minor, previous.average_order_minor, money)}
  </dl>;
}

function CurrencyPanel({ locale, row, weekly, heading }: { locale: Locale; row: CurrencyReport; weekly: boolean; heading?: string }) {
  const vi = locale === "vi";
  const money = moneyIn(row.currency, locale);
  const { current } = row;
  const points = row.points.map((point) => ({ ...point, key: point.first_day, name: dayRange(point.first_day, point.last_day, locale, { day: "numeric", month: vi ? "numeric" : "short" }) }));
  return <section className="admin-panel revenue-report" aria-label={heading}>
    {heading && <h3>{heading}</h3>}
    <Figures locale={locale} current={current} previous={row.previous} money={money} />
    {current.captured_sales_minor || current.settled_sale_refunds_minor ? <>
      <Suspense fallback={<Loading locale={locale}><Skeleton className="revenue-chart" /></Loading>}><RevenueChart locale={locale} currency={row.currency} money={money} points={points} /></Suspense>
      <div className="revenue-splits">
        <MoneyTable locale={locale} shares title={vi ? "Theo cửa hàng" : "By store"} first={vi ? "Cửa hàng" : "Store"} total={current} currency={row.currency}
          rows={row.stores.map((part) => ({ ...part, key: `store-${part.store_id ?? part.kind}`, name: (vi ? part.name_vi : part.name_en) ?? kindNames[part.kind ?? "unexplained"][vi ? 0 : 1] }))} />
        <MoneyTable locale={locale} shares title={vi ? "Theo loại hàng" : "By kind of goods"} first={vi ? "Loại hàng" : "Kind"} total={current} currency={row.currency}
          rows={row.kinds.map((part) => ({ ...part, key: part.kind, name: kindNames[part.kind]?.[vi ? 0 : 1] ?? part.kind }))} />
      </div>
      <MoneyTable locale={locale} title={weekly ? (vi ? "Từng tuần" : "Week by week") : (vi ? "Từng ngày" : "Day by day")} first={weekly ? (vi ? "Tuần" : "Week") : (vi ? "Ngày" : "Day")} rows={points} total={current} currency={row.currency} />
    </> : <Nothing>{vi ? "Kỳ này chưa có khoản thu." : "No money was taken in this period."}</Nothing>}
  </section>;
}

export function StaffRevenue({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [period, setPeriod] = useState<Period>("30d");
  const [demo, setDemo] = useState(true);
  const [hasDemo, setHasDemo] = useState(false);
  const [tries, setTries] = useState(0);
  const { data, error, refreshing } = useAdminData<Report>(`/admin/revenue/report?period=${period}&demo=${demo}&v=${tries}`);
  const all = useAdminData<(Takings & { currency: string })[]>(demo ? "/admin/revenue" : "/admin/revenue?demo=false");
  // Kept while another period loads, so that the switch stays where it is.
  if (data && data.has_demo !== hasDemo) setHasDemo(data.has_demo);
  const full = (first: string, last: string) => dayRange(first, last, locale, { dateStyle: "medium" });
  return <><PageHeader title={vi ? "Doanh thu" : "Revenue"}
    description={vi ? "Tiền mặt tính vào ngày trao hàng, thẻ vào ngày đặt hàng, tiền hoàn vào ngày trả lại khách." : "Cash counts on the day of handover, a card on the day of the order, a refund on the day it was paid back."} />
    {hasDemo && <div className="toolbar revenue-demo"><label><Switch checked={demo} onCheckedChange={setDemo} /> {vi ? "Tính cả đơn mẫu" : "Include demo orders"}</label>{demo && <Badge variant="outline" className="desk-data-note">{vi ? "Có dữ liệu mẫu" : "Includes demo data"}</Badge>}</div>}
    <ViewTabs label={vi ? "Kỳ" : "Period"} value={period} choose={setPeriod} views={[["30d", vi ? "30 ngày" : "30 days"], ["12w", vi ? "12 tuần" : "12 weeks"], ["6m", vi ? "6 tháng" : "6 months"]]}>
      {!data ? <><LoadStatus locale={locale} error={error} />{error && <Button variant="outline" disabled={refreshing} onClick={() => setTries(tries + 1)}>{vi ? "Thử lại" : "Try again"}</Button>}</> : <>
        <h2>{full(data.first_day, data.last_day)}</h2>
        <p>{vi ? "Tính đến lúc này, hôm nay chưa hết ngày. So với kỳ trước, đủ ngày:" : "Up to now, so today is not a full day yet. Compared with the period before, all full days:"} {full(data.previous_first_day, data.previous_last_day)}</p>
        {data.currencies.length ? <div className="staff-panels">{data.currencies.map((row) => <CurrencyPanel key={row.currency} locale={locale} row={row} weekly={data.step_days > 1} heading={data.currencies.length > 1 ? row.currency : undefined} />)}</div>
          : <Nothing>{vi ? "Kỳ này chưa có khoản thu." : "No money was taken in this period."}</Nothing>}
      </>}
    </ViewTabs>
    <h2 className="revenue-all">{vi ? "Từ trước đến nay" : "All time"}</h2>
    {!all.data ? <LoadStatus locale={locale} error={all.error} /> : !all.data.length ? <Nothing next={vi ? "Doanh thu hiện ở đây sau đơn đầu tiên đã thanh toán." : "Revenue appears here after the first paid order."}>{vi ? "Chưa có khoản thu." : "No captured sales."}</Nothing> : <div className="staff-panels">{all.data.map((row) => {
      const money = moneyIn(row.currency, locale);
      return <section className="admin-panel revenue-report" key={row.currency}><h3>{row.currency}</h3><dl className="revenue-figures">
        <div><dt>{vi ? "Doanh thu ròng" : "Net"}</dt><dd>{money(row.net_minor)}</dd></div>
        <div><dt>{vi ? "Đã thu" : "Captured"}</dt><dd>{money(row.captured_sales_minor)}</dd></div>
        <div><dt>{vi ? "Đã hoàn tiền" : "Refunded"}</dt><dd>{money(row.settled_sale_refunds_minor)}</dd></div>
      </dl></section>;
    })}</div>}
    <RevenueQuestion key={String(demo)} locale={locale} demo={demo} />
  </>;
}
