import { useState, type FormEvent, type ReactNode } from "react";
import { formatPrice, type Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./components/ui/table";
import { LoadStatus, type Store } from "./staff-desk-controls";
import { useAdminData } from "./staff-request";
import { statusLabel } from "./staff-status";
import { Nothing } from "./states";
import "./staff-revenue.css";

type Quotes = { quotes: number; total_vnd: number };
type Report = {
  first_day: string; last_day: string; visits: number; cancelled: number; missed: number; minutes_booked: number; minutes_open: number;
  states: { state: string; visits: number }[];
  services: { code: string; name_vi: string; name_en: string; visits: number; minutes: number }[];
  accepted: Quotes; refused: Quotes;
};

function CountTable({ title, columns, rows }: { title: string; columns: string[]; rows: { key: string; cells: ReactNode[] }[] }) {
  return <section><h3 id={rows[0].key}>{title}</h3>
    <Table className="revenue-table" aria-labelledby={rows[0].key}>
      <TableHeader><TableRow>{columns.map((name) => <TableHead key={name}>{name}</TableHead>)}</TableRow></TableHeader>
      <TableBody>{rows.map(({ key, cells: [first, ...rest] }) => <TableRow key={key}>
        <TableHead scope="row" className="first-letter:uppercase">{first}</TableHead>{rest.map((cell, index) => <TableCell key={index}>{cell}</TableCell>)}
      </TableRow>)}</TableBody>
    </Table>
  </section>;
}

export function StaffWorkshopReport({ locale, role }: { locale: Locale; role: string }) {
  const vi = locale === "vi";
  const [query, setQuery] = useState("");
  const [wrong, setWrong] = useState(false);
  const { data, error } = useAdminData<Report>(`/admin/workshop/report?${query}`);
  const stores = useAdminData<Store[]>(role === "admin" ? "/admin/desk-stores" : null).data;
  const count = new Intl.NumberFormat(locale).format;
  const percent = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 });
  const money = (amount: number) => formatPrice(amount, locale, "VND");
  // Shop days come as dates without a time, so UTC keeps the day.
  const days = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });

  function show(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const [start, end, store] = ["start", "end", "store_id"].map((name) => String(form.get(name) ?? ""));
    setWrong(start > end);
    if (start > end) return;
    setQuery(new URLSearchParams({ start, end, ...(store && { store_id: store }) }).toString());
  }

  const store = new URLSearchParams(query).get("store_id");
  const file = data && new URLSearchParams({ start: data.first_day, end: data.last_day, ...(store && { store_id: store }) });
  const figure = (name: string, value: string, more?: string) => <div><dt>{name}</dt><dd>{value}</dd>{more && <dd>{more}</dd>}</div>;
  const [visits, minutes] = vi ? ["Lượt hẹn", "Phút"] : ["Visits", "Minutes"];
  // The first answer brings the usual period, which fills the empty fields.
  const [usual, setUsual] = useState<Report>();
  if (data && !usual) setUsual(data);
  return <>
    <h1>{vi ? "Báo cáo xưởng" : "Workshop report"}</h1>
    <p>{vi ? "Lượt hẹn tính vào ngày hẹn, báo giá vào ngày khách trả lời, theo giờ Việt Nam." : "A visit counts on its day, a quote on the day the customer answered, in Vietnam time."}</p>
    <form className="staff-actions" key={usual?.first_day} onSubmit={show}>
      <label>{vi ? "Từ ngày" : "From date"}<Input type="date" name="start" required defaultValue={usual?.first_day} /></label>
      <label>{vi ? "Đến ngày" : "To date"}<Input type="date" name="end" required defaultValue={usual?.last_day} /></label>
      {!!stores?.length && <label>{vi ? "Cửa hàng" : "Store"}<NativeSelect name="store_id">
        <NativeSelectOption value="">{vi ? "Tất cả cửa hàng" : "All stores"}</NativeSelectOption>
        {stores.map((row) => <NativeSelectOption value={row.id} key={row.id}>{vi ? row.name_vi : row.name_en}</NativeSelectOption>)}
      </NativeSelect></label>}
      <Button type="submit">{vi ? "Xem" : "Show"}</Button>
    </form>
    {wrong && <p role="alert">{vi ? "Ngày kết thúc phải từ ngày bắt đầu trở đi." : "The end date must be on or after the start date."}</p>}
    {!data ? <LoadStatus locale={locale} error={error} /> : <section className="admin-panel revenue-report" aria-labelledby="report-days">
      <h2 id="report-days">{days.formatRange(new Date(data.first_day), new Date(data.last_day))}</h2>
      {!data.visits && !data.accepted.quotes && !data.refused.quotes ? <Nothing>{vi ? "Kỳ này không có lượt hẹn hay báo giá nào." : "There were no visits or quotes in this period."}</Nothing> : <>
        <dl className="revenue-figures">
          {figure(visits, count(data.visits))}
          {figure(vi ? "Đã hủy" : "Cancelled", count(data.cancelled))}
          {figure(vi ? "Khách vắng mặt" : "Missed", count(data.missed))}
          {figure(vi ? "Phút đã đặt" : "Minutes booked", count(data.minutes_booked), `${vi ? "trên" : "of"} ${count(data.minutes_open)} ${vi ? "phút mở cửa" : "minutes open"}${data.minutes_open ? ` · ${percent.format(data.minutes_booked / data.minutes_open)}` : ""}`)}
        </dl>
        <div className="revenue-splits">
          {!!data.states.length && <CountTable title={vi ? "Theo trạng thái" : "By state"} columns={[vi ? "Trạng thái" : "State", visits]}
            rows={data.states.map((row) => ({ key: `state-${row.state}`, cells: [statusLabel(row.state, locale), count(row.visits)] }))} />}
          {!!data.services.length && <CountTable title={vi ? "Dịch vụ nhiều nhất, không tính lượt đã hủy" : "Most frequent services, without cancelled visits"} columns={[vi ? "Dịch vụ" : "Service", visits, minutes]}
            rows={data.services.map((row) => ({ key: `service-${row.code}`, cells: [vi ? row.name_vi : row.name_en, count(row.visits), count(row.minutes)] }))} />}
          <CountTable title={vi ? "Báo giá sửa chữa" : "Repair quotes"} columns={[vi ? "Trả lời" : "Answer", vi ? "Báo giá" : "Quotes", vi ? "Tổng tiền" : "Total"]} rows={[
            { key: "quotes-accepted", cells: [vi ? "Khách đồng ý" : "Accepted", count(data.accepted.quotes), money(data.accepted.total_vnd)] },
            { key: "quotes-refused", cells: [vi ? "Khách từ chối" : "Refused", count(data.refused.quotes), money(data.refused.total_vnd)] },
          ]} />
        </div>
        <p>{vi ? "Báo giá được thay bằng bản mới mà khách cũng đồng ý thì chỉ tính bản mới." : "When a customer accepts a newer version of a quote, only the newer one counts."}</p>
      </>}
      <p><a href={`/api/admin/csv/export/workshop-report?${file}`} download>{vi ? "Tải CSV" : "Download CSV"}</a></p>
    </section>}
  </>;
}
