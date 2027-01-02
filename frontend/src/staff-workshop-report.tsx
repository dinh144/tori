import { useState } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { RecordCell, RecordList, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./components/ui/table";
import { LoadStatus } from "./staff-desk-controls";
import { useAdminData } from "./staff-request";
import { ErrorState, Nothing, PageHeader } from "./states";
import { ViewTabs } from "./view-tabs";
import "./staff-revenue.css";
import "./staff-workshop-report.css";

type Period = "30d" | "12w" | "6m";
type Store = { id: number; name_vi: string; name_en: string };
type Counts = { started: number; finished: number; no_shows: number };
type Point = Counts & { first_day: string; last_day: string };
type Report = Counts & {
  first_day: string;
  last_day: string;
  average_ready_minutes: number | null;
  points: Point[];
  services: { name_vi: string; name_en: string; quantity: number }[];
  parts: { sku: string; quantity: number }[];
};

function UsageTable({ id, title, label, quantity, empty, rows, format }: {
  id: string; title: string; label: string; quantity: string; empty: string;
  rows: { name: string; quantity: number }[]; format: (value: number) => string;
}) {
  return <section>
    <h3 id={id}>{title}</h3>
    {rows.length ? <Table className="revenue-table" aria-labelledby={id}>
      <TableHeader><TableRow><TableHead>{label}</TableHead><TableHead>{quantity}</TableHead></TableRow></TableHeader>
      <TableBody>{rows.map((row, index) => <TableRow key={index}>
        <TableHead scope="row">{row.name}</TableHead><TableCell>{format(row.quantity)}</TableCell>
      </TableRow>)}</TableBody>
    </Table> : <Nothing>{empty}</Nothing>}
  </section>;
}

function WorkshopFigures({ locale, report }: { locale: Locale; report: Report }) {
  const vi = locale === "vi";
  const format = new Intl.NumberFormat(locale).format;
  const minutes = new Intl.NumberFormat(locale, { style: "unit", unit: "minute", unitDisplay: "long", maximumFractionDigits: 1 });
  const full = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });
  const short = new Intl.DateTimeFormat(locale, { day: "numeric", month: "numeric", timeZone: "UTC" });
  const range = (first: string, last: string, dates: Intl.DateTimeFormat) => dates.formatRange(new Date(first), new Date(last));
  const metrics = [
    ["started", vi ? "Đã bắt đầu" : "Started", vi ? "Ngày nhận xe" : "Check-in date"],
    ["finished", vi ? "Đã hoàn thành" : "Finished", vi ? "Ngày xe sẵn sàng" : "Date ready"],
    ["no_shows", vi ? "Không đến hẹn" : "No-shows", vi ? "Ngày đã đặt" : "Booked date"],
  ] as const;
  const maximum = Math.max(1, ...report.points.flatMap((row) => [row.started, row.finished]));
  const peak = report.points.find(row => row.started === maximum || row.finished === maximum);
  const hasActivity = report.started || report.finished || report.no_shows || report.average_ready_minutes !== null || report.services.length || report.parts.length;
  return <>
    <h2>{range(report.first_day, report.last_day, full)}</h2>
    {!hasActivity && <Nothing>{vi ? "Kỳ này không có hoạt động xưởng" : "No workshop activity this period"}</Nothing>}
    <section className="admin-panel revenue-report workshop-report-data">
      <dl className="revenue-figures workshop-report-figures">
        {metrics.map(([key, label, hint]) => <div key={key}><dt>{label}</dt><dd>{format(report[key])}<small>{hint}</small></dd></div>)}
        <div>
          <dt>{vi ? "Thời gian trung bình" : "Average time"}</dt>
          <dd>{report.average_ready_minutes === null
            ? (vi ? "Chưa đủ dữ liệu" : "Insufficient data")
            : minutes.format(report.average_ready_minutes)}<small>{vi ? "Từ nhận xe đến khi xe sẵn sàng" : "From drop-off to ready"}</small></dd>
        </div>
      </dl>
      <p>{vi ? "Xe hoàn thành trong kỳ có thể đã được nhận từ kỳ trước." : "Jobs finished this period may have started earlier."}</p>
      <div className="workshop-report-overview">
      <section>
        <h3 id="workshop-activity">{vi ? "Hoạt động theo thời gian" : "Activity over time"}</h3>
        <div className="workshop-report-legend" aria-hidden="true">
          <span>{metrics[0][1]}</span><span>{metrics[1][1]}</span>
        </div>
        <div className="workshop-report-chart" aria-hidden="true">
          {report.points.map((row) => <div key={row.first_day}>
            <span style={{ height: `${row.started / maximum * 100}%` }} />
            <span style={{ height: `${row.finished / maximum * 100}%` }} />
          </div>)}
        </div>
        <div className="workshop-report-axis" aria-hidden="true">
          <span>{short.format(new Date(report.first_day))}</span>
          <span>{short.format(new Date(report.last_day))}</span>
        </div>
        {peak && <p>{vi ? "Mức cao nhất" : "Peak"} · {range(peak.first_day, peak.last_day, full)} · {metrics[peak.finished === maximum ? 1 : 0][1]} {format(maximum)}</p>}
      </section>
      <div className="workshop-report-usage">
        <UsageTable id="workshop-services" title={vi ? "Dịch vụ được sử dụng nhiều nhất" : "Most used services"}
          label={vi ? "Dịch vụ" : "Service"} quantity={vi ? "Lượt hoàn thành" : "Completed jobs"}
          empty={vi ? "Chưa có dịch vụ hoàn thành trong kỳ này." : "No services were completed in this period."}
          rows={report.services.map((row) => ({ name: row[`name_${locale}`], quantity: row.quantity }))} format={format} />
        <UsageTable id="workshop-parts" title={vi ? "Phụ tùng đã sử dụng" : "Parts used"}
          label={vi ? "Mã hàng" : "SKU"} quantity={vi ? "Số lượng" : "Quantity"}
          empty={vi ? "Chưa ghi nhận phụ tùng đã sử dụng trong kỳ này." : "No parts were recorded as used in this period."}
          rows={report.parts.map((row) => ({ name: row.sku, quantity: row.quantity }))} format={format} />
      </div>
      </div>
      <details><summary>{vi ? "Xem chi tiết theo kỳ" : "View period details"}</summary>
        <RecordList aria-labelledby="workshop-activity">
          <TableHeader><TableRow>
            <TableHead>{vi ? "Ngày" : "Dates"}</TableHead>
            {metrics.map(([key, label]) => <TableHead key={key}>{label}</TableHead>)}
          </TableRow></TableHeader>
          <TableBody>{report.points.map((row) => <TableRow key={row.first_day}>
            <TableHead scope="row">{range(row.first_day, row.last_day, short)}</TableHead>
            {metrics.map(([key, label]) => <RecordCell key={key} label={label}>{format(row[key])}</RecordCell>)}
          </TableRow>)}</TableBody>
        </RecordList>
      </details>
    </section>
  </>;
}

export function StaffWorkshopReport({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [period, setPeriod] = useState<Period>("30d");
  const [store, setStore] = useState("");
  const [tries, setTries] = useState(0);
  const stores = useAdminData<Store[]>(`/stores?v=${tries}`);
  const report = useAdminData<Report>(`/admin/workshop/report?period=${period}${store ? `&store_id=${store}` : ""}&v=${tries}`);
  return <>
    <PageHeader title={vi ? "Báo cáo xưởng" : "Workshop report"} />
    <div className="workshop-report-controls">
    <div className="toolbar workshop-report-filters">
      {stores.data ? <label>{vi ? "Cửa hàng" : "Store"}
        <NativeSelect value={store} onChange={(event) => setStore(event.target.value)}>
          <NativeSelectOption value="">{vi ? "Tất cả cửa hàng" : "All stores"}</NativeSelectOption>
          {stores.data.map((row) => <NativeSelectOption key={row.id} value={row.id}>{row[`name_${locale}`]}</NativeSelectOption>)}
        </NativeSelect>
      </label> : <LoadStatus locale={locale} error={stores.error} />}
    </div>
    <ViewTabs label={vi ? "Kỳ" : "Period"} value={period} choose={setPeriod}
      views={[["30d", vi ? "30 ngày" : "30 days"], ["12w", vi ? "12 tuần" : "12 weeks"], ["6m", vi ? "6 tháng" : "6 months"]]}>
      {report.data ? <WorkshopFigures locale={locale} report={report.data} /> : report.error && !report.refreshing
        ? <ErrorState title={vi ? "Không tải được báo cáo xưởng" : "Couldn’t load workshop report"}
          action={<Button variant="outline" onClick={() => setTries(tries + 1)}>{vi ? "Thử lại" : "Try again"}</Button>} />
        : <p role="status">{vi ? "Đang tải báo cáo xưởng…" : "Loading workshop report…"}</p>}
      {stores.error && !report.error && <Button variant="outline" disabled={stores.refreshing || report.refreshing}
        onClick={() => setTries(tries + 1)}>{vi ? "Thử lại" : "Try again"}</Button>}
    </ViewTabs>
    </div>
  </>;
}
